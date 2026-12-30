# -*- coding: utf-8 -*-
"""
可可影视 (kkys03.com) - FongMi type=3 Python
修复：self.net.get 返回正文 str 时不能再取 .text
"""
from base.spider import Spider as BaseSpider
import re
from html import unescape
from urllib.parse import urlparse


class Spider(BaseSpider):
    def getName(self):
        return "可可影视"
    def getDependence(self):
        return []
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

        # 可可影视的海报与网页主站分离，图片路径需要交给图床域名。
        # 优先使用已公开实现中记录的图床 IP，随后尝试站点动态下发的域名。
        self.image_hosts = [
            "https://103.39.111.180:51050",
            "https://103.39.111.184:51050",
        ]
        self._load_image_hosts()

    def _load_image_hosts(self):
        """读取站点图床配置脚本；失败时保留备用图床。"""
        js_url = "https://vf.esadj.com/vod_pc_static_kkdy/js/rdul.js"
        js = self._html(js_url)
        if not js:
            return
        found = re.findall(r"[\"'](https?://[^\"']+)[\"']", js, re.I)
        dynamic = []
        for host in found:
            host = host.rstrip("/")
            if "vres." in host.lower() or ":51050" in host:
                if host not in dynamic:
                    dynamic.append(host)
        # 保留静态备用地址，动态地址追加在后面，避免把失效域名放首位。
        for host in dynamic:
            if host not in self.image_hosts:
                self.image_hosts.append(host)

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

    def _quote(self, value):
        """不依赖 urllib 的 UTF-8 URL 参数编码。"""
        safe = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~"
        return "".join(chr(b) if b in safe else "%%%02X" % b for b in str(value or "").encode("utf-8"))

    def _abs(self, path):
        """把站点返回的图片路径转换成绝对地址。"""
        path = unescape((path or "").strip()).replace("\\/", "/")
        if not path or path.startswith(("data:", "javascript:")):
            return ""
        if path.startswith("//"):
            return "https:" + path
        if re.match(r"^https?://", path, re.I):
            return path
        if path.startswith("/"):
            return self.host.rstrip("/") + path
        return self.host.rstrip("/") + "/" + path.lstrip("./")

    def _valid_pic(self, value):
        value = self._abs(value)
        if not value or not re.match(r"^https?://", value, re.I):
            return ""
        low = value.lower()
        # kkys 页面会先显示 logo_placeholder_vertical.png 占位图。
        if any(x in low for x in ("placeholder", "loading.", "blank.", "default.jpg", "no-picture", "nopic")):
            return ""
        return value

    def _pic_url(self, value):
        """把站点返回的海报路径改写到独立图床，而不是主站域名。"""
        value = unescape((value or "").strip()).replace("\\/", "/")
        if not value or "logo_placeholder" in value.lower():
            return ""
        if value.startswith("//"):
            value = "https:" + value

        parsed = urlparse(value)
        if parsed.scheme in ("http", "https"):
            host = (parsed.hostname or "").lower()
            # 图床源地址也统一按路径重新选用图床候选项。
            if "vres." not in host and parsed.port != 51050:
                return self._valid_pic(value)
            path = parsed.path or ""
            query = ("?" + parsed.query) if parsed.query else ""
        else:
            path = parsed.path or value
            query = ("?" + parsed.query) if parsed.query else ""

        if not path:
            return ""
        for image_host in getattr(self, "image_hosts", []):
            if image_host:
                return image_host.rstrip("/") + path + query
        # 图床配置全部不可用时保留主站路径，至少不返回空值。
        return self._abs(path) + query

    def _image_url(self, block):
        """优先读取真实懒加载海报，排除页面 Logo 占位图。"""
        if not block:
            return ""
        tags = re.findall(r"<img\b[^>]*>", block, re.I | re.S)
        lazy_keys = ("data-original", "data-src", "data-lazy-src", "data-echo",
                     "data-url", "data-img", "data-srcset", "srcset")
        # 全部懒加载字段优先于 src，避免首个页面 Logo 抢先命中。
        for keys in (lazy_keys, ("src",)):
            for tag in tags:
                attrs = {}
                for key, value in re.findall(r"([\w:-]+)\s*=\s*[\"']([^\"']*)[\"']", tag, re.I | re.S):
                    attrs[key.lower()] = value.strip()
                for key in keys:
                    value = attrs.get(key, "")
                    if not value:
                        continue
                    if key in ("srcset", "data-srcset"):
                        value = value.split(",", 1)[0].strip().split()[0]
                    pic = self._pic_url(value)
                    if pic:
                        return pic

        # 兼容少数以 CSS background-image 放置封面的模板。
        for value in re.findall(r"background(?:-image)?\s*:\s*url\([\"']?(.*?)[\"']?\)", block, re.I | re.S):
            pic = self._pic_url(value)
            if pic:
                return pic

        # 详情页 Open Graph 图片兜底。
        m = re.search(r"<meta[^>]+property=[\"']og:image[\"'][^>]+content=[\"']([^\"']+)", block, re.I | re.S)
        if m:
            return self._pic_url(m.group(1))
        return ""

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
        url = "%s/search?os=pc&k=%s" % (self.host, self._quote(key or ""))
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

            detail_pic_block = ""
            dm = re.search(
                r"<div[^>]+class=['\"][^'\"]*detail-pic[^'\"]*['\"][^>]*>([\s\S]*?)</div>",
                html or "", re.I
            )
            if dm:
                detail_pic_block = dm.group(1)
            pic = self._image_url(detail_pic_block or html or "")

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
            pic = self._image_url(block)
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
