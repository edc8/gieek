# -*- coding: utf-8 -*-
"""
可可影视 (kkys03.com) - FongMi type=3 Python
修复：self.net.get 返回正文 str 时不能再取 .text
"""
from base.spider import Spider as BaseSpider
import re
from urllib.parse import quote


class Spider(BaseSpider):
    def init(self, extend=""):
        self.host = "https://www.kkys03.com"
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": self.host + "/",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }

    # ------------------------------------------------------------------ #
    def _html(self, url):
        """兼容 net.get 返回 str / 带 text 的对象 / req 结果。"""
        try:
            r = self.net.get(url, self.headers)
        except TypeError:
            # 部分版本签名为 get(url, headers=...)
            try:
                r = self.net.get(url, headers=self.headers)
            except Exception:
                r = None
        except Exception:
            r = None

        if r is None:
            try:
                r = self.net.req(url, {"headers": self.headers, "timeout": 15000})
            except Exception:
                return ""

        if isinstance(r, str):
            return r
        if isinstance(r, (bytes, bytearray)):
            return r.decode("utf-8", "ignore")
        if isinstance(r, dict):
            body = r.get("body") or r.get("content") or r.get("text") or ""
            if isinstance(body, bytes):
                body = body.decode("utf-8", "ignore")
            return str(body)
        text = getattr(r, "text", None)
        if text is not None:
            return text if isinstance(text, str) else str(text)
        content = getattr(r, "content", None)
        if content is not None:
            if isinstance(content, bytes):
                return content.decode("utf-8", "ignore")
            return str(content)
        return str(r or "")

    def _abs(self, path):
        if not path:
            return ""
        if path.startswith("http"):
            return path
        return self.host + path

    # ------------------------------------------------------------------ #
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

    def homeVideoContent(self):
        html = self._html(self.host + "/label/new.html")
        if not html or "/detail/" not in html:
            html = self._html(self.host + "/channel/1.html")
        return self._parse_list(html, "1")

    def categoryContent(self, tid, pg, filter, extend):
        tid = str(tid or "1")
        pg = str(pg or "1")
        if pg == "1":
            url = "%s/channel/%s.html" % (self.host, tid)
        else:
            url = "%s/channel/%s-%s.html" % (self.host, tid, pg)
        html = self._html(url)
        # 分页 URL 无效时回退首页
        if not html or "/detail/" not in html:
            html = self._html("%s/channel/%s.html" % (self.host, tid))
        return self._parse_list(html, pg)

    def searchContent(self, key, quick, pg="1"):
        # 搜索结果前端异步加载，静态页常为空；仍尝试
        url = "%s/search?os=pc&k=%s" % (self.host, quote(key or ""))
        html = self._html(url)
        data = self._parse_list(html, pg or "1")
        # 若空，不伪装成功
        return data

    def detailContent(self, ids):
        out = []
        for vod_id in ids:
            vod_id = str(vod_id).strip()
            if vod_id.startswith("http"):
                url = vod_id
                # 从 URL 抽数字 id
                m = re.search(r"/detail/(\d+)", vod_id)
                vod_id = m.group(1) if m else vod_id
            else:
                url = "%s/detail/%s.html" % (self.host, vod_id)

            html = self._html(url)
            name = ""
            m = re.search(r"<title>([^<\-]+)", html or "")
            if m:
                name = m.group(1).strip()

            pic = ""
            for p in re.findall(r'data-original="([^"]+)"', html or ""):
                if "/vod1/" in p or "cover" in p:
                    pic = self._abs(p)
                    break

            remarks = ""
            m = re.search(r'class="detail-tags[^"]*">([\s\S]*?)</div>', html or "")
            if m:
                tags = re.findall(r">([^<]+)</a>", m.group(1))
                remarks = " / ".join(t.strip() for t in tags if t.strip())[:80]

            labels = re.findall(
                r'class="source-item[^"]*"[\s\S]*?<span class="source-item-label">([^<]+)</span>',
                html or "",
            )
            if not labels:
                labels = ["默认"]

            lists = re.findall(
                r'<div class="episode-list"[^>]*>([\s\S]*?)</div>',
                html or "",
            )
            play_from, play_url = [], []
            for i, block in enumerate(lists):
                flag = labels[i] if i < len(labels) else "线路%d" % (i + 1)
                eps = re.findall(
                    r'href="(/play/\d+-\d+-\d+\.html)"[^>]*>\s*<span>([^<]*)</span>',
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
                    parts.append("%s$%s" % (title, href))
                play_from.append(flag)
                play_url.append("#".join(parts))

            out.append(
                {
                    "vod_id": vod_id,
                    "vod_name": name or vod_id,
                    "vod_pic": pic,
                    "vod_remarks": remarks,
                    "vod_play_from": "$$$".join(play_from) if play_from else "默认",
                    "vod_play_url": (
                        "$$$".join(play_url)
                        if play_url
                        else "正片$/play/%s-1-1.html" % vod_id
                    ),
                }
            )
        return {"list": out}

    def playerContent(self, flag, id, vipFlags):
        play_path = id if str(id).startswith("/") else "/play/%s" % id
        play_url = self.host + play_path
        # 真实 m3u8 需签名 API，交 App 嗅探
        return {
            "parse": 1,
            "url": play_url,
            "header": {
                "User-Agent": self.headers["User-Agent"],
                "Referer": self.host + "/",
            },
        }

    # ------------------------------------------------------------------ #
    def _parse_list(self, html, pg):
        lst = []
        if not html:
            return {
                "list": [],
                "page": int(pg or 1),
                "pagecount": 1,
                "limit": 0,
                "total": 0,
            }

        # 按 module-item 切块
        for m in re.finditer(
            r'<div class="module-item">\s*<a href="(/detail/(\d+)\.html)"([\s\S]*?)</a>\s*</div>',
            html,
        ):
            href, vid, block = m.group(1), m.group(2), m.group(0)
            name = ""
            for t in re.findall(r'class="v-item-title[^"]*"[^>]*>([^<]+)', block):
                t = t.strip()
                if t and "可可影视" not in t and "kekys" not in t.lower():
                    name = t
                    break
            if not name:
                continue
            pic = ""
            for p in re.findall(r'data-original="([^"]+)"', block):
                if "/vod1/" in p:
                    pic = self._abs(p)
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

        # 兜底：只拿 detail 链接
        if not lst:
            seen = set()
            for href, vid in re.findall(r'href="(/detail/(\d+)\.html)"', html):
                if vid in seen:
                    continue
                seen.add(vid)
                lst.append(
                    {
                        "vod_id": vid,
                        "vod_name": vid,
                        "vod_pic": "",
                        "vod_remarks": "",
                    }
                )

        return {
            "list": lst,
            "page": int(pg or 1),
            "pagecount": 999 if lst else 1,
            "limit": len(lst) or 24,
            "total": 99999 if lst else 0,
        }
