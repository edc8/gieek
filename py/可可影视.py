# -*- coding: utf-8 -*-
# 可可影视 kkys03.com - FongMi type=3 Python
from base.spider import Spider as BaseSpider
import re
from urllib.parse import quote


class Spider(BaseSpider):
    def init(self, extend=""):
        self.host = "https://www.kkys03.com"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": self.host + "/",
        }

    def homeContent(self, filter):
        return {
            "class": [
                {"type_id": "1", "type_name": "电影"},
                {"type_id": "2", "type_name": "连续剧"},
                {"type_id": "3", "type_name": "动漫"},
                {"type_id": "4", "type_name": "综艺纪录"},
                {"type_id": "6", "type_name": "短剧"},
            ]
        }

    def categoryContent(self, tid, pg, filter, extend):
        pg = str(pg or "1")
        if pg == "1":
            url = f"{self.host}/channel/{tid}.html"
        else:
            # 站点分页多为 channel/{tid}-{pg}.html，若无则回第1页
            url = f"{self.host}/channel/{tid}-{pg}.html"
        html = self.net.get(url, headers=self.headers).text
        return self._parse_list(html, pg)

    def searchContent(self, key, quick, pg="1"):
        # 搜索结果由前端 API 填充，静态页为空；后续可补 API
        url = f"{self.host}/search?os=pc&k={quote(key)}"
        html = self.net.get(url, headers=self.headers).text
        return self._parse_list(html, pg)

    def detailContent(self, ids):
        vod_id = ids[0]
        url = f"{self.host}/detail/{vod_id}.html"
        html = self.net.get(url, headers=self.headers).text

        name = ""
        m = re.search(r"<title>([^<\-]+)", html)
        if m:
            name = m.group(1).strip()

        pic = ""
        for p in re.findall(r'data-original="([^"]+)"', html):
            if "/vod1/" in p or p.startswith("http"):
                pic = p if p.startswith("http") else self.host + p
                break

        remarks = ""
        m = re.search(r'class="detail-tags[^"]*">([\s\S]*?)</div>', html)
        if m:
            tags = re.findall(r">([^<]+)</a>", m.group(1))
            remarks = " / ".join(t.strip() for t in tags if t.strip())[:80]

        # 线路名
        labels = re.findall(
            r'class="source-item[^"]*"[^>]*>[\s\S]*?<span class="source-item-label">([^<]+)</span>',
            html,
        )
        if not labels:
            labels = ["默认"]

        # 每个 episode-list 对应一条线路
        lists = re.findall(
            r'<div class="episode-list"[^>]*>([\s\S]*?)</div>',
            html,
        )
        play_from = []
        play_url = []
        for i, block in enumerate(lists):
            flag = labels[i] if i < len(labels) else f"线路{i+1}"
            eps = re.findall(
                r'href="(/play/\d+-\d+-\d+\.html)"[^>]*>\s*<span>([^<]+)</span>',
                block,
            )
            if not eps:
                eps = re.findall(
                    r'href="(/play/\d+-\d+-\d+\.html)"[^>]*>([^<]*)</a>',
                    block,
                )
            if not eps:
                continue
            parts = []
            for href, title in eps:
                title = (title or "正片").strip() or "正片"
                # 播放值：完整 path，player 里再拼 host
                parts.append(f"{title}${href}")
            play_from.append(flag)
            play_url.append("#".join(parts))

        vod = {
            "vod_id": vod_id,
            "vod_name": name or vod_id,
            "vod_pic": pic,
            "vod_remarks": remarks,
            "vod_play_from": "$$$".join(play_from) if play_from else "默认",
            "vod_play_url": "$$$".join(play_url) if play_url else f"正片$/play/{vod_id}-1-1.html",
        }
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        # id 为 /play/xxx-yy-zzz.html
        play_path = id if id.startswith("/") else f"/play/{id}"
        play_url = self.host + play_path
        # 真实 m3u8 需签名 API，暂交 App 嗅探
        return {
            "parse": 1,
            "url": play_url,
            "header": {
                "User-Agent": self.headers["User-Agent"],
                "Referer": self.host + "/",
            },
        }

    def _parse_list(self, html, pg):
        lst = []
        # 每个 module-item 一块
        for m in re.finditer(
            r'<div class="module-item">\s*<a href="(/detail/(\d+)\.html)"[\s\S]*?</a>\s*</div>',
            html,
        ):
            href, vid = m.group(1), m.group(2)
            block = m.group(0)
            name = ""
            for t in re.findall(r'class="v-item-title[^"]*"[^>]*>([^<]+)', block):
                t = t.strip()
                if t and "可可影视" not in t and "kekys" not in t:
                    name = t
                    break
            if not name:
                continue
            pic = ""
            for p in re.findall(r'data-original="([^"]+)"', block):
                if "/vod1/" in p:
                    pic = p if p.startswith("http") else self.host + p
                    break
            remarks = ""
            rm = re.search(r'v-item-bottom">\s*<span>\s*([^<]+)', block)
            if rm:
                remarks = rm.group(1).strip()
            lst.append(
                {
                    "vod_id": vid,
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": remarks,
                }
            )
        return {
            "list": lst,
            "page": int(pg or 1),
            "pagecount": 999 if lst else 1,
            "limit": len(lst) or 24,
            "total": 99999 if lst else 0,
        }