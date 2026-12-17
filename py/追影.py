# coding=utf-8
# //@name:追影
# //@id:zhuiying3
# //@version:1.0
# //@remark:zhuiying3.cc HTML+player_api 四壳 Spider

import base64
import hashlib
import json
import re
import time
from collections import defaultdict
from urllib.parse import quote, urljoin

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def getDependence(self):
            return ""
        def init(self, extend=""):
            pass
        def destroy(self):
            pass

import requests
from requests.adapters import HTTPAdapter
import ssl

try:
    from urllib3.poolmanager import PoolManager
    HAS_URLLIB3 = True
except Exception:
    PoolManager = None
    HAS_URLLIB3 = False

HOST = "https://zhuiying3.cc"
MIRRORS = ("https://zhuiying3.cc", "https://zhuiying1.cc")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# 主分类 slug
CATEGORIES = [
    {"type_id": "dianying", "type_name": "电影"},
    {"type_id": "dianshiju", "type_name": "电视剧"},
    {"type_id": "dongman", "type_name": "动漫"},
    {"type_id": "zongyi", "type_name": "综艺"},
    {"type_id": "duanju", "type_name": "短剧"},
]

FILTERS = {
    c["type_id"]: []
    for c in CATEGORIES
}

NAV_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "User-Agent": UA,
}


class TLSAdapter(HTTPAdapter):
    def init_poolmanager(self, connections, maxsize, block=False, **kwargs):
        ctx = ssl.create_default_context()
        try:
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        except Exception:
            pass
        if HAS_URLLIB3 and PoolManager is not None:
            kwargs["ssl_context"] = ctx
            self.poolmanager = PoolManager(
                num_pools=connections, maxsize=maxsize, block=block, **kwargs
            )
        else:
            super().init_poolmanager(connections, maxsize, block=block, **kwargs)


class Spider(BaseSpider):
    def __init__(self):
        self.host = HOST
        self.session = None
        self._cache = {}
        self._cache_ttl = 90

    def getName(self):
        return "追影"

    def getDependence(self):
        return ""

    def init(self, extend=""):
        self.host = HOST
        if extend:
            try:
                cfg = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(cfg, dict) and cfg.get("host"):
                    self.host = str(cfg["host"]).rstrip("/")
            except Exception:
                pass
        self.session = requests.Session()
        self.session.headers.update(NAV_HEADERS)
        try:
            self.session.mount("https://", TLSAdapter())
        except Exception:
            pass
        try:
            self.session.get(self.host + "/", timeout=8)
        except Exception:
            for m in MIRRORS:
                try:
                    self.session.get(m + "/", timeout=6)
                    self.host = m
                    break
                except Exception:
                    continue

    def _get(self, path, timeout=12):
        if path.startswith("http"):
            url = path
        else:
            url = self.host + path
        try:
            r = self.session.get(url, timeout=timeout)
            if r.status_code == 200 and r.text:
                return r
        except Exception:
            pass
        for m in MIRRORS:
            try:
                u = path if path.startswith("http") else (m + path)
                r = self.session.get(u, timeout=timeout)
                if r.status_code == 200 and r.text:
                    self.host = m
                    return r
            except Exception:
                continue
        return None

    def _cached_get(self, path):
        now = time.time()
        if path in self._cache and now - self._cache[path][0] < self._cache_ttl:
            return self._cache[path][1]
        r = self._get(path)
        text = r.text if r else ""
        self._cache[path] = (now, text)
        return text

    def _parse_list(self, html):
        """从列表/分类/首页提取视频条目。

        站点真实分类列表使用 class="card js-card-item"，
        顶部公共热搜区使用 title= 属性。必须优先解析 card，
        否则所有分类都会命中同一批热搜结果。
        """
        items = []
        seen = set()

        # 1) 主列表：card 结构（分类页 / 首页主体）
        for m in re.finditer(
            r'href="(/video/([A-Za-z0-9]+)\.html)"\s+class="card js-card-item"'
            r'([\s\S]{30,1200}?)<div class="card-title">([^<]+)</div>',
            html,
        ):
            vid = m.group(2)
            name = m.group(4).strip()
            if not vid or not name or vid in seen:
                continue
            seen.add(vid)
            block = m.group(3)
            pic_m = re.search(r'<img[^>]+src="(https?://[^"]+)"', block)
            pic = pic_m.group(1) if pic_m else ""
            remarks_m = re.search(r'class="card-status">([^<]+)</span>', block)
            remarks = remarks_m.group(1).strip() if remarks_m else ""
            items.append(
                {
                    "vod_id": vid,
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": remarks,
                }
            )

        # 2) 兜底：title= 属性（搜索页热搜 / 少量无 card 页面）
        if len(items) < 5:
            for m in re.finditer(
                r'href="(/video/([A-Za-z0-9]+)\.html)"[^>]*title="([^"]+)"',
                html,
            ):
                vid, name = m.group(2), m.group(3).strip()
                if not vid or not name or vid in seen:
                    continue
                seen.add(vid)
                tail = html[m.end() : m.end() + 800]
                imgs = re.findall(r'src="(https?://[^"]+)"', tail)
                pic = ""
                for im in imgs:
                    if any(k in im for k in ("zhuiying", "wework", "qpic", "/i/20")):
                        pic = im
                        break
                if not pic and imgs:
                    pic = imgs[-1]
                items.append(
                    {
                        "vod_id": vid,
                        "vod_name": name,
                        "vod_pic": pic,
                        "vod_remarks": "",
                    }
                )
        return items

    def homeContent(self, filter=None):
        html = self._cached_get("/")
        lst = self._parse_list(html)[:16]
        return {
            "class": [
                {"type_id": c["type_id"], "type_name": c["type_name"]}
                for c in CATEGORIES
            ],
            "filters": FILTERS,
            "list": lst,
        }

    def homeVideoContent(self):
        html = self._cached_get("/")
        return {"list": self._parse_list(html)[:20]}

    def categoryContent(self, tid, pg, filter=None, extend=None):
        pg = str(pg or "1")
        tid = str(tid or "dianying")
        # /vodtype/{slug}.html 首屏内容丰富（约 100 条），但 -2/-3 页返回相同 HTML。
        # 翻页改用 /vodshow/{slug}--------{pg}---.html（每页约 27 条，内容真正变化）。
        if pg == "1":
            path = f"/vodtype/{tid}.html"
        else:
            path = f"/vodshow/{tid}--------{pg}---.html"
        html = self._cached_get(path)
        if not html or len(html) < 500:
            # 兜底再试 vodtype 分页写法
            path2 = f"/vodtype/{tid}.html" if pg == "1" else f"/vodtype/{tid}-{pg}.html"
            html = self._cached_get(path2)
        lst = self._parse_list(html)
        # 页数：首屏用 vodtype 量大，后续 vodshow 约 27 条/页，保守给足够页数
        if pg == "1" and len(lst) >= 40:
            pagecount = 30
        elif len(lst) >= 10:
            pagecount = 50
        else:
            pagecount = 1 if lst else 1
        return {
            "page": int(pg),
            "pagecount": pagecount,
            "limit": max(len(lst), 20) if lst else 20,
            "total": pagecount * 24,
            "list": lst,
        }

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0]) if isinstance(ids, (list, tuple)) else str(ids)
        html = self._cached_get(f"/video/{vid}.html")
        if not html:
            return {"list": []}
        # 标题
        name = ""
        m = re.search(r"<title>([^<]+)", html)
        if m:
            name = re.sub(r"\s*[-|_].*$", "", m.group(1)).strip()
            name = re.sub(r"\s*免费在线观看.*$", "", name).strip()
        if not name:
            m = re.search(r'title="([^"]+)"', html)
            name = m.group(1) if m else vid
        # 封面
        pic = ""
        m = re.search(r'poster:\s*"([^"]+)"', html)
        if m:
            pic = m.group(1)
        if not pic:
            m = re.search(r'(https?://pic\.zhuiying[^"\']+\.(?:jpg|png|webp))', html, re.I)
            if m:
                pic = m.group(1)
        # 简介
        content = ""
        m = re.search(r'class="[^"]*(?:desc|content|plot|detail-info)[^"]*"[^>]*>([\s\S]{10,500}?)</', html)
        if m:
            content = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        # 线路与分集
        links = re.findall(
            r'href="(/play/([A-Za-z0-9]+)-(\d+)-(\d+)\.html)"[^>]*(?:data-name="([^"]*)")?[^>]*>([^<]*)',
            html,
        )
        by_sid = defaultdict(list)
        for href, _vid, sid, nid, data_name, text_label in links:
            label = (data_name or text_label or "").strip()
            if not label or label.isdigit():
                label = f"第{int(nid):02d}集"
            by_sid[sid].append((int(nid), label, f"{vid}${sid}${nid}"))
        # 排序每线路集数
        from_parts = []
        url_parts = []
        for i, sid in enumerate(sorted(by_sid.keys(), key=lambda x: int(x))):
            eps = sorted(by_sid[sid], key=lambda x: x[0])
            # 去重 nid
            seen_n = set()
            ep_strs = []
            for nid, label, flag in eps:
                if nid in seen_n:
                    continue
                seen_n.add(nid)
                ep_strs.append(f"{label}${flag}")
            if not ep_strs:
                continue
            from_parts.append(f"线路{sid}")
            url_parts.append("#".join(ep_strs))
        vod = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "type_name": "",
            "vod_year": "",
            "vod_area": "",
            "vod_remarks": "",
            "vod_actor": "",
            "vod_director": "",
            "vod_content": content,
            "vod_play_from": "$$$".join(from_parts),
            "vod_play_url": "$$$".join(url_parts),
        }
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        key = quote(key)
        # /index.php/vod/search/wd/{kw}.html
        path = f"/index.php/vod/search/wd/{key}.html"
        if str(pg) not in ("", "1"):
            path = f"/index.php/vod/search/page/{pg}/wd/{key}.html"
        html = self._cached_get(path)
        lst = self._parse_list(html)
        return {
            "page": int(pg or 1),
            "pagecount": 5 if len(lst) >= 10 else 1,
            "limit": 20,
            "total": len(lst),
            "list": lst,
        }

    def playerContent(self, flag, id, vipFlags=None):
        """id 格式: vid$sid$nid 或 直接 m3u8"""
        header = {
            "User-Agent": UA,
            "Referer": self.host + "/",
            "Origin": self.host,
            "Accept": "*/*",
        }
        raw = str(id or "")
        if raw.startswith("http") and (".m3u8" in raw or ".mp4" in raw):
            return {
                "parse": 0,
                "jx": 0,
                "url": raw,
                "header": header,
                "format": "application/x-mpegURL" if ".m3u8" in raw else "",
            }
        parts = raw.split("$")
        if len(parts) >= 3:
            vid, sid, nid = parts[0], parts[1], parts[2]
        elif len(parts) == 1 and "-" in parts[0]:
            # 兼容
            segs = parts[0].split("-")
            vid, sid, nid = segs[0], segs[1] if len(segs) > 1 else "1", segs[2] if len(segs) > 2 else "1"
        else:
            return {"parse": 0, "jx": 0, "url": "", "header": header}

        play_path = f"/play/{vid}-{sid}-{nid}.html"
        html = self._cached_get(play_path)
        if not html:
            return {"parse": 0, "jx": 0, "url": "", "header": header}

        # MAC_PLAY_CONFIG
        m = re.search(
            r"MAC_PLAY_CONFIG\s*=\s*(\{[\s\S]*?\})\s*;",
            html,
        )
        if not m:
            return {"parse": 0, "jx": 0, "url": "", "header": header}
        cfg_txt = m.group(1)
        # 简单解析字段
        def _field(name):
            mm = re.search(rf'{name}\s*:\s*"([^"]*)"', cfg_txt)
            return mm.group(1) if mm else ""

        base_key = _field("baseKey")
        request_url = _field("requestUrl")
        if not base_key or not request_url:
            return {"parse": 0, "jx": 0, "url": "", "header": header}

        ts = int(time.time())
        token = hashlib.md5(
            (base_key + str(ts) + UA).encode("utf-8")
        ).hexdigest()
        try:
            r = self.session.post(
                self.host + "/player_api.php",
                data={
                    "url": request_url,
                    "timestamp": ts,
                    "token": token,
                },
                headers={
                    "User-Agent": UA,
                    "Referer": self.host + play_path,
                    "X-Requested-With": "XMLHttpRequest",
                    "Origin": self.host,
                },
                timeout=15,
            )
            res = r.json()
            data = res.get("data") or ""
            if not data:
                return {"parse": 0, "jx": 0, "url": "", "header": header}
            # reverse + base64
            dec = base64.b64decode(data[::-1].encode("utf-8"))
            try:
                text = dec.decode("utf-8")
            except Exception:
                text = dec.decode("latin-1")
            parsed = json.loads(text)
            real = parsed.get("jmurl") or parsed.get("url") or ""
            return {
                "parse": 0,
                "jx": 0,
                "url": real,
                "header": header,
                "format": "application/x-mpegURL" if ".m3u8" in real else "",
            }
        except Exception:
            return {"parse": 0, "jx": 0, "url": "", "header": header}

    def localProxy(self, param):
        try:
            url = ""
            if isinstance(param, dict):
                url = param.get("url") or param.get("path") or ""
            if not url:
                return [404, "text/plain", ""]
            r = self.session.get(
                url,
                headers={
                    "User-Agent": UA,
                    "Referer": self.host + "/",
                },
                timeout=15,
                allow_redirects=True,
            )
            if r.status_code != 200:
                return [r.status_code, "text/plain", ""]
            ctype = (r.headers.get("Content-Type") or "").lower()
            if "mpegurl" in ctype or url.endswith(".m3u8") or r.text.lstrip().startswith("#EXTM3U"):
                # rewrite relative
                text = r.text
                out = []
                for line in text.splitlines():
                    s = line.strip()
                    if s and not s.startswith("#"):
                        out.append(urljoin(r.url, s))
                    else:
                        out.append(line)
                return [200, "application/vnd.apple.mpegurl", "\n".join(out)]
            return [200, r.headers.get("Content-Type") or "application/octet-stream", r.content]
        except Exception:
            return [404, "text/plain", ""]

    def isVideoFormat(self, url):
        if not url:
            return False
        u = url.lower()
        return any(x in u for x in (".m3u8", ".mp4", ".flv", ".ts"))

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return ""

    def destroy(self):
        if self.session:
            try:
                self.session.close()
            except Exception:
                pass
            self.session = None


if __name__ == "__main__":
    sp = Spider()
    sp.init("")
    print("=== home ===")
    h = sp.homeContent(False)
    print("class", len(h["class"]), "list", len(h["list"]))
    if h["list"]:
        print(" sample", h["list"][0])
    print("=== category dianshiju ===")
    c = sp.categoryContent("dianshiju", "1", {}, {})
    print("list", len(c["list"]), "total", c.get("total"))
    if c["list"]:
        print(" sample", c["list"][0])
        vid = c["list"][0]["vod_id"]
        print("=== detail", vid, "===")
        d = sp.detailContent([vid])
        if d["list"]:
            print(" name", d["list"][0]["vod_name"])
            print(" from", d["list"][0]["vod_play_from"])
            print(" url sample", d["list"][0]["vod_play_url"][:120])
            # play first ep
            first = d["list"][0]["vod_play_url"].split("$$$")[0].split("#")[0]
            flag = first.split("$")[-1] if "$" in first else ""
            # flag is vid$sid$nid already in our format - actually ep is label$vid$sid$nid
            parts = first.split("$")
            play_id = "$".join(parts[1:]) if len(parts) >= 4 else "$".join(parts[1:])
            print(" play_id", play_id)
            p = sp.playerContent("线路1", play_id, [])
            print(" player", p.get("url", "")[:100], "parse", p.get("parse"))
    print("=== search ===")
    s = sp.searchContent("兰香", False, "1")
    print("search", len(s.get("list", [])))
    if s.get("list"):
        print(" sample", s["list"][0])
    print("DONE")
    sp.destroy()
