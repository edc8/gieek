# -*- coding: utf-8 -*-
# FongMi / CatVod Python Spider — 毒舌电影
# 契约：返回 dict；优先 self.net；域名从 init(extend) 取
#
# 站点：https://www.dushe06.com
#   分类 /channel/{id}.html
#   筛选 /show/{tid}-{class}-{area}---{sort}-{page}.html
#   详情 /detail/{id}.html
#   播放 /play/{id}-{sid}-{nid}.html  → 页内 playSource.src = m3u8
#   搜索 /search?k=
#
# 配置：
# {
#   "key": "py_dushen",
#   "name": "毒舌电影[py]",
#   "type": 3,
#   "api": "./py_dushen.py",
#   "searchable": 1,
#   "quickSearch": 1,
#   "filterable": 1,
#   "ext": "{\"site\":\"https://www.dushe06.com\"}"
# }

import json
import re
from urllib.parse import quote, urljoin

from base.spider import Spider

UA = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
)

DEFAULT_SITE = "https://www.dushe06.com"

MAIN_CATEGORIES = [
    ("1", "电影"),
    ("2", "连续剧"),
    ("3", "动漫"),
    ("4", "综艺纪录"),
    ("6", "短剧"),
]

FILTERS = {
    "1": {
        "class": [
            "全部", "动作", "喜剧", "爱情", "科幻", "恐怖", "剧情", "战争", "犯罪",
            "动画", "奇幻", "冒险", "悬疑", "惊悚", "武侠", "古装", "历史", "传记",
            "家庭", "歌舞", "短片", "职场", "儿童",
        ],
        "area": [
            "全部", "中国大陆", "中国香港", "中国台湾", "美国", "日本", "韩国",
            "英国", "法国", "德国", "印度", "泰国", "其他",
        ],
    },
    "2": {
        "class": ["全部", "国产剧", "韩剧", "美剧", "日剧", "港剧", "台剧", "泰剧", "其他"],
        "area": ["全部", "中国大陆", "韩国", "美国", "日本", "中国香港", "中国台湾", "泰国", "其他"],
    },
    "3": {
        "class": ["全部", "国产动漫", "日本动漫", "欧美动漫", "其他"],
        "area": ["全部", "中国大陆", "日本", "欧美", "其他"],
    },
    "4": {
        "class": ["全部", "大陆综艺", "港台综艺", "日韩综艺", "欧美综艺", "纪录片"],
        "area": ["全部", "中国大陆", "中国香港", "中国台湾", "日本", "韩国", "欧美"],
    },
    "6": {
        "class": ["全部", "短剧"],
        "area": ["全部", "中国大陆"],
    },
}


class Spider(Spider):

    def init(self, extend=""):
        self.base = DEFAULT_SITE
        self.cookie = ""
        ext = (extend or "").strip()
        if not ext:
            self.log("init: 使用默认站 %s" % self.base)
            return
        site = ""
        if ext.startswith("{"):
            try:
                data = json.loads(ext)
                site = data.get("site") or data.get("url") or data.get("host") or ""
                self.cookie = data.get("cookie") or data.get("token") or ""
            except Exception as e:
                self.log("extend 解析失败: %r" % (e,))
        elif ext.startswith("http"):
            site = ext
        if site:
            self.base = site.rstrip("/")
        self.log("init: base=%s" % self.base)

    def _headers(self):
        h = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": self.base + "/",
        }
        if self.cookie:
            h["Cookie"] = self.cookie
        return h

    def _get_html(self, path_or_url):
        """优先 self.net，再 fetch。超时 12s。失败返回空串，不抛到壳层死转。"""
        url = path_or_url
        if not str(url).startswith("http"):
            url = urljoin(self.base + "/", str(path_or_url).lstrip("/"))
        headers = self._headers()
        # 1) self.net
        try:
            if hasattr(self, "net") and self.net is not None:
                opts = {"headers": headers, "timeout": 12000}
                if hasattr(self.net, "req"):
                    r = self.net.req(url, opts)
                    if isinstance(r, dict):
                        code = int(r.get("code") or r.get("status") or 0)
                        body = r.get("body") or r.get("content") or r.get("text") or ""
                        if isinstance(body, bytes):
                            body = body.decode("utf-8", "ignore")
                        if code and code >= 400:
                            self.log("net.req HTTP %s %s" % (code, url))
                            return ""
                        return body or ""
                if hasattr(self.net, "get"):
                    body = self.net.get(url, opts)
                    if isinstance(body, bytes):
                        body = body.decode("utf-8", "ignore")
                    return body or ""
        except Exception as e:
            self.log("net 失败 %s: %r" % (url, e))
        # 2) fetch
        try:
            if hasattr(self, "fetch"):
                r = self.fetch(url, headers=headers)
                code = int(getattr(r, "status_code", 0) or 0)
                if code and code >= 400:
                    self.log("fetch HTTP %s %s" % (code, url))
                    return ""
                text = getattr(r, "text", None)
                if text is None:
                    c = getattr(r, "content", b"")
                    text = c.decode("utf-8", "ignore") if isinstance(c, bytes) else str(c or "")
                return text or ""
        except Exception as e:
            self.log("fetch 失败 %s: %r" % (url, e))
        # 3) 标准库兜底（部分壳没有 net/fetch）
        try:
            from urllib.request import Request, urlopen
            import ssl
            ctx = ssl.create_default_context()
            try:
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            except Exception:
                pass
            req = Request(url, headers=headers)
            try:
                resp = urlopen(req, timeout=12, context=ctx)
            except TypeError:
                resp = urlopen(req, timeout=12)
            with resp:
                raw = resp.read()
            return raw.decode("utf-8", "ignore")
        except Exception as e:
            self.log("urllib 失败 %s: %r" % (url, e))
            return ""

    def _abs(self, u):
        u = (u or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("http"):
            return u
        return urljoin(self.base + "/", u)

    def _pic(self, u):
        # 干净绝对地址；防盗链由播放/图片组件自行处理，避免 @ 后缀在部分壳解析异常
        return self._abs(u)

    def _text(self, s):
        s = re.sub(r"<[^>]+>", " ", str(s or ""))
        return re.sub(r"\s+", " ", s).strip()

    def _filters_for(self, tid):
        data = FILTERS.get(str(tid), {})
        out = []
        for key, values in data.items():
            out.append({
                "key": key,
                "name": {"class": "类型", "area": "地区"}.get(key, key),
                "value": [{"n": v, "v": "" if v == "全部" else v} for v in values],
            })
        return out

    def _find_cards(self, html):
        cards = []
        seen = set()
        for m in re.finditer(
            r'<a[^>]+href=["\']/detail/(\d+)\.html["\'][^>]*class="[^"]*v-item[^"]*"[^>]*>(.*?)</a>',
            html or "",
            re.I | re.S,
        ):
            vid, block = m.group(1), m.group(2)
            if vid in seen:
                continue
            seen.add(vid)
            names = re.findall(r'class="v-item-title"[^>]*>([^<]+)', block)
            name = ""
            for n in names:
                n = self._text(n)
                if not n or "可可影视" in n or "kekys" in n.lower() or "毒舌" in n:
                    continue
                name = n
                break
            if not name:
                name = "影片%s" % vid
            pics = re.findall(r'(?:data-original|data-src|src)=["\']([^"\']+)["\']', block, re.I)
            pic = ""
            for p in pics:
                if any(x in p for x in ("/vod1/vod/cover", "/vod/cover", "/vod/upload", "/vod1/vod/upload")):
                    pic = p
                    break
            remarks = ""
            rm = re.search(r'class="v-item-bottom"[^>]*>(.*?)</div>', block, re.I | re.S)
            if rm:
                remarks = self._text(rm.group(1))
            cards.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": self._pic(pic),
                "vod_remarks": remarks,
            })
        return cards

    def _show_path(self, tid, page, extend):
        ext = extend if isinstance(extend, dict) else {}
        cls = str(ext.get("class") or "").strip()
        area = str(ext.get("area") or "").strip()
        if cls == "全部":
            cls = ""
        if area == "全部":
            area = ""
        try:
            page = max(1, int(page or 1))
        except Exception:
            page = 1
        # 实测：/show/1------3-1.html
        return "/show/%s-%s-%s---3-%s.html" % (
            quote(str(tid), safe=""),
            quote(cls, safe=""),
            quote(area, safe=""),
            page,
        )

    # ---------- 契约方法 ----------

    def homeContent(self, filter):
        classes = [{"type_id": k, "type_name": n} for k, n in MAIN_CATEGORIES]
        result = {"class": classes, "list": []}
        if filter:
            result["filters"] = {k: self._filters_for(k) for k, _ in MAIN_CATEGORIES}
        # 推荐列表：失败也不阻塞分类
        try:
            html = self._get_html("/")
            if html:
                result["list"] = self._find_cards(html)[:24]
        except Exception as e:
            self.log("home list: %r" % (e,))
        return result

    def homeVideoContent(self):
        try:
            html = self._get_html("/")
            return {"list": self._find_cards(html)[:24] if html else []}
        except Exception as e:
            self.log("homeVideoContent: %r" % (e,))
            return {"list": []}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        tid = str(tid or "1")
        ext = extend if isinstance(extend, dict) else {}
        if isinstance(filter, dict):
            ext = dict(ext)
            ext.update(filter)
        if not ext and page == 1:
            path = "/channel/%s.html" % quote(tid, safe="")
        else:
            path = self._show_path(tid, page, ext)
        html = self._get_html(path)
        items = self._find_cards(html) if html else []
        pagecount = page + 1 if len(items) >= 12 else page
        return {
            "list": items,
            "page": page,
            "pagecount": pagecount,
            "limit": 24,
            "total": pagecount * 24,
        }

    def searchContent(self, key, quick, pg="1"):
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        key = self._text(key)
        if not key:
            return {"list": [], "page": page, "pagecount": 1, "limit": 24, "total": 0}
        path = "/search?k=%s" % quote(key)
        if page > 1:
            path += "&page=%s" % page
        html = self._get_html(path)
        items = self._find_cards(html) if html else []
        return {
            "list": items,
            "page": page,
            "pagecount": page + 1 if items else page,
            "limit": 24,
            "total": 0,
        }

    def _play_groups(self, html):
        labels = [self._text(x) for x in re.findall(
            r'class="source-item-label"[^>]*>([^<]+)', html or ""
        )]
        labels = [x for x in labels if x]
        groups = []
        # 优先：按 episode-list 分块
        blocks = re.findall(
            r'<div class="episode-list"[^>]*>(.*?)</div>',
            html or "",
            re.I | re.S,
        )
        if blocks:
            for i, block in enumerate(blocks):
                segs = []
                for m in re.finditer(
                    r'href=["\'](/play/\d+-\d+-\d+\.html)["\'][^>]*class="[^"]*episode-item[^"]*"[^>]*>(.*?)</a>',
                    block,
                    re.I | re.S,
                ):
                    href, text = m.group(1), self._text(m.group(2)) or "正片"
                    text = text.replace("#", "＃").replace("$", "＄")
                    segs.append("%s$%s" % (text, href))
                if not segs:
                    continue
                label = labels[i] if i < len(labels) else ("线路%s" % (i + 1))
                label = label.replace("#", "＃").replace("$", "＄")
                groups.append((label, segs))
            return groups
        # 兜底：按 sid 分组
        bucket = {}
        for m in re.finditer(
            r'href=["\'](/play/(\d+)-(\d+)-(\d+)\.html)["\'][^>]*class="[^"]*episode-item[^"]*"[^>]*>(.*?)</a>',
            html or "",
            re.I | re.S,
        ):
            href, _vid, sid, _nid, text = m.groups()
            name = self._text(text) or ("第%s集" % _nid)
            name = name.replace("#", "＃").replace("$", "＄")
            bucket.setdefault(sid, []).append("%s$%s" % (name, href))
        for i, sid in enumerate(sorted(bucket, key=lambda x: int(x) if str(x).isdigit() else 0)):
            label = labels[i] if i < len(labels) else ("线路%s" % sid)
            groups.append((label.replace("#", "＃").replace("$", "＄"), bucket[sid]))
        return groups

    def detailContent(self, ids):
        if isinstance(ids, list):
            vid = str(ids[0]) if ids else ""
        else:
            vid = str(ids or "").split(",")[0]
        m = re.search(r"(\d+)", vid)
        if not m:
            return {"list": []}
        vid = m.group(1)
        html = self._get_html("/detail/%s.html" % vid)
        if not html:
            return {"list": []}
        # 标题
        title = ""
        for pat in [
            r'<img[^>]+alt=["\']([^"\']+)["\'][^>]*(?:data-original|src)=["\'][^"\']*cover',
            r'(?:data-original|src)=["\'][^"\']*cover[^"\']*["\'][^>]*alt=["\']([^"\']+)["\']',
            r"<title[^>]*>(.*?)</title>",
        ]:
            mm = re.search(pat, html, re.I | re.S)
            if mm:
                title = self._text(mm.group(1)).split("-")[0].split("_")[0].strip()
                if title and "毒舌" not in title:
                    break
        if not title:
            title = "影片%s" % vid
        # 封面
        pic = ""
        for mm in re.finditer(r'(?:data-original|data-src|src)=["\']([^"\']+)["\']', html, re.I):
            p = mm.group(1)
            if "/vod1/vod/cover" in p or "/vod/cover" in p:
                pic = p
                break
        content = ""
        mm = re.search(
            r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
            html,
            re.I,
        )
        if mm:
            content = self._text(mm.group(1))
        groups = self._play_groups(html)
        play_from = "$$$".join(g[0] for g in groups)
        play_url = "$$$".join("#".join(g[1]) for g in groups)
        return {
            "list": [{
                "vod_id": vid,
                "vod_name": title,
                "vod_pic": self._pic(pic),
                "type_name": "",
                "vod_year": "",
                "vod_area": "",
                "vod_actor": "",
                "vod_director": "",
                "vod_content": content,
                "vod_remarks": "",
                "vod_play_from": play_from,
                "vod_play_url": play_url,
            }]
        }

    def playerContent(self, flag, id, vipFlags):
        play = str(id or "").strip()
        if not play:
            return {"parse": 1, "url": "", "header": self._headers()}
        if not play.startswith("http"):
            play = urljoin(self.base + "/", play.lstrip("/"))
        html = self._get_html(play)
        real = ""
        if html:
            m = re.search(
                r'playSource\s*=\s*\{[^}]*?src\s*:\s*["\']([^"\']+)["\']',
                html,
                re.I | re.S,
            )
            if m:
                real = m.group(1).replace("\\/", "/")
            if not real:
                m = re.search(
                    r'https?://[^"\'\s<>]+?\.(?:m3u8|mp4)(?:\?[^"\'\s<>]*)?',
                    html,
                    re.I,
                )
                if m:
                    real = m.group(0).replace("\\/", "/")
        headers = {
            "User-Agent": UA,
            "Referer": self.base + "/",
        }
        if real:
            return {"parse": 0, "url": real, "header": headers}
        # 解不出直链时交给壳嗅探播放页
        return {"parse": 1, "url": play, "header": headers}

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return ".m3u8" in u or ".mp4" in u or ".flv" in u

    def manualVideoCheck(self):
        return False

    def proxy(self, params):
        return [404, "text/plain", "not support"]

    def destroy(self):
        pass
