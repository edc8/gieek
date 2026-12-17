# coding=utf-8
# //@name:播剧网
# //@id:ysxq
# //@version:1.1
# //@remark:ysxq.cc / boju.cc MacCMS 四壳协议 Spider（封面+线路排序修复）

import json
import re
import time
from urllib.parse import quote, urljoin

try:
    from base.spider import Spider as BaseSpider
    _HAS_BASE = True
except Exception:
    class BaseSpider(object):
        def getName(self):
            return ""
        def init(self, extend=""):
            pass
        def homeContent(self, filter):
            return {}
        def homeVideoContent(self):
            return {}
        def categoryContent(self, tid, pg, filter, extend):
            return {}
        def detailContent(self, ids):
            return {}
        def searchContent(self, key, quick, pg="1"):
            return {}
        def playerContent(self, flag, id, vipFlags):
            return {}
        def localProxy(self, param):
            return [404, "text/plain", ""]
        def isVideoFormat(self, url):
            return False
        def manualVideoCheck(self):
            return False
        def action(self, action):
            return ""
        def destroy(self):
            pass
        def getDependence(self):
            return ""
    _HAS_BASE = False

import requests
from requests.adapters import HTTPAdapter
import ssl

try:
    from urllib3.poolmanager import PoolManager
    HAS_URLLIB3 = True
except Exception:
    PoolManager = None
    HAS_URLLIB3 = False

HOST = "https://ysxq.cc"
MIRRORS = ("https://ysxq.cc", "https://www.boju.cc", "https://www.boju.me")
API = "/api.php/provide/vod/"
UA = (
    "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
)
PAGE_SIZE = 20

CATEGORIES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "6", "type_name": "电影-动作片"},
    {"type_id": "10", "type_name": "电影-恐怖片"},
    {"type_id": "11", "type_name": "电影-剧情片"},
    {"type_id": "24", "type_name": "电影-纪录片"},
    {"type_id": "2", "type_name": "连续剧"},
    {"type_id": "13", "type_name": "连续剧-国产剧"},
    {"type_id": "14", "type_name": "连续剧-港台剧"},
    {"type_id": "15", "type_name": "连续剧-日韩剧"},
    {"type_id": "16", "type_name": "连续剧-欧美剧"},
    {"type_id": "29", "type_name": "连续剧-泰国剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "30", "type_name": "综艺-国内综艺"},
    {"type_id": "31", "type_name": "综艺-日韩综艺"},
    {"type_id": "39", "type_name": "综艺-港台综艺"},
    {"type_id": "4", "type_name": "动漫"},
    {"type_id": "33", "type_name": "动漫-大陆动漫"},
    {"type_id": "34", "type_name": "动漫-日韩动漫"},
    {"type_id": "60", "type_name": "短剧"},
    {"type_id": "71", "type_name": "短剧-现代都市"},
    {"type_id": "72", "type_name": "短剧-反转爽文"},
    {"type_id": "74", "type_name": "短剧-闪婚离婚"},
    {"type_id": "76", "type_name": "短剧-古装仙侠"},
]

FILTERS = {
    c["type_id"]: [
        {
            "key": "by",
            "name": "排序",
            "init": "time",
            "value": [
                {"n": "最新", "v": "time"},
                {"n": "最热", "v": "hits"},
                {"n": "评分", "v": "score"},
            ],
        }
    ]
    for c in CATEGORIES
}

NAV_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
    "Accept-Encoding": "gzip, deflate",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-User": "?1",
    "User-Agent": UA,
}


class TLSAdapter(HTTPAdapter):
    def init_poolmanager(self, connections, maxsize, block=False, **kwargs):
        ctx = ssl.create_default_context()
        try:
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        except Exception:
            pass
        try:
            ctx.set_alpn_protocols(["h2", "http/1.1"])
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
        self._cache_ttl = 120

    def getName(self):
        return "播剧网"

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
            self.session.mount("http://", TLSAdapter())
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

    def _get(self, path, params=None, timeout=12):
        url = self.host + path if path.startswith("/") else path
        try:
            r = self.session.get(url, params=params, timeout=timeout)
            if r.status_code == 200 and r.text:
                return r
        except Exception:
            pass
        for m in MIRRORS:
            if m == self.host:
                continue
            try:
                alt = m + path if path.startswith("/") else path
                r = self.session.get(alt, params=params, timeout=timeout)
                if r.status_code == 200 and r.text:
                    self.host = m
                    return r
            except Exception:
                continue
        return None

    def _api(self, params):
        key = json.dumps(params, sort_keys=True)
        now = time.time()
        if key in self._cache and now - self._cache[key][0] < self._cache_ttl:
            return self._cache[key][1]
        r = self._get(API, params=params)
        if not r:
            return {}
        try:
            data = r.json()
            self._cache[key] = (now, data)
            return data
        except Exception:
            return {}

    def _proxy_pic(self, pic):
        """封面走本地代理，避免部分壳/系统加载外链图失败"""
        pic = (pic or "").strip()
        if not pic.startswith("http"):
            return pic
        try:
            if hasattr(self, "getProxyUrl"):
                proxy = self.getProxyUrl()
                if proxy:
                    return proxy + "&url=" + quote(pic) + "&type=img"
        except Exception:
            pass
        return pic

    def _vod_item(self, item):
        pic = item.get("vod_pic", "") or item.get("vod_pic_thumb", "") or ""
        return {
            "vod_id": str(item.get("vod_id", "")),
            "vod_name": item.get("vod_name", ""),
            "vod_pic": self._proxy_pic(pic),
            "vod_remarks": item.get("vod_remarks", "") or item.get("vod_time", ""),
            "vod_year": str(item.get("vod_year", "") or ""),
            "vod_area": item.get("vod_area", "") or "",
            "type_name": item.get("type_name", "") or "",
        }

    def _reorder_play(self, play_from, play_url):
        """稳定线路靠前，减少首线 403 导致起播慢"""
        if not play_from or not play_url:
            return play_from or "", play_url or ""
        froms = str(play_from).split("$$$")
        urls = str(play_url).split("$$$")
        n = min(len(froms), len(urls))
        froms, urls = froms[:n], urls[:n]

        def prio(name):
            n = (name or "").lower()
            if any(k in n for k in ("wsym", "xigua", "bfzy")):
                return 0
            if any(k in n for k in ("ffm3u8", "ry", "lzm3u8")):
                return 1
            if any(k in n for k in ("dytt", "1080zyk", "1080")):
                return 3
            return 2

        pairs = sorted(zip(froms, urls), key=lambda x: prio(x[0]))
        if not pairs:
            return play_from, play_url
        nf, nu = zip(*pairs)
        return "$$$".join(nf), "$$$".join(nu)

    def homeContent(self, filter=None):
        result = {
            "class": [{"type_id": c["type_id"], "type_name": c["type_name"]} for c in CATEGORIES],
            "filters": FILTERS,
            "list": [],
        }
        data = self._api({"ac": "videolist", "pg": 1})
        for item in data.get("list", [])[:12]:
            result["list"].append(self._vod_item(item))
        return result

    def homeVideoContent(self):
        data = self._api({"ac": "videolist", "pg": 1})
        return {"list": [self._vod_item(x) for x in data.get("list", [])[:20]]}

    def categoryContent(self, tid, pg, filter=None, extend=None):
        pg = str(pg or "1")
        params = {"ac": "videolist", "t": str(tid), "pg": pg}
        if isinstance(extend, dict) and extend.get("by"):
            params["by"] = extend["by"]
        elif isinstance(filter, dict) and filter.get("by"):
            params["by"] = filter["by"]
        data = self._api(params)
        total = int(data.get("total") or 0)
        pagecount = int(data.get("pagecount") or 1)
        return {
            "page": int(pg),
            "pagecount": pagecount,
            "limit": PAGE_SIZE,
            "total": total,
            "list": [self._vod_item(x) for x in data.get("list", [])],
        }

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0]) if isinstance(ids, (list, tuple)) else str(ids)
        data = self._api({"ac": "detail", "ids": vid})
        items = data.get("list") or []
        if not items:
            return {"list": []}
        item = items[0]
        pf, pu = self._reorder_play(
            item.get("vod_play_from", "") or "",
            item.get("vod_play_url", "") or "",
        )
        vod = {
            "vod_id": str(item.get("vod_id", vid)),
            "vod_name": item.get("vod_name", ""),
            "vod_pic": self._proxy_pic(item.get("vod_pic", "")),
            "type_name": item.get("type_name", ""),
            "vod_year": str(item.get("vod_year", "") or ""),
            "vod_area": item.get("vod_area", "") or "",
            "vod_remarks": item.get("vod_remarks", "") or "",
            "vod_actor": item.get("vod_actor", "") or "",
            "vod_director": item.get("vod_director", "") or "",
            "vod_content": item.get("vod_content", "") or item.get("vod_blurb", "") or "",
            "vod_play_from": pf,
            "vod_play_url": pu,
        }
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        pg = str(pg or "1")
        data = self._api({"ac": "videolist", "wd": key, "pg": pg})
        if not data.get("list"):
            try:
                r = self._get("/index.php/ajax/suggest", params={"mid": 1, "wd": key, "limit": 20})
                if r:
                    js = r.json()
                    lst = []
                    for x in js.get("list", []):
                        lst.append({
                            "vod_id": str(x.get("id", "")),
                            "vod_name": x.get("name", ""),
                            "vod_pic": x.get("pic", ""),
                            "vod_remarks": "",
                        })
                    return {
                        "page": 1,
                        "pagecount": 1,
                        "limit": 20,
                        "total": len(lst),
                        "list": lst,
                    }
            except Exception:
                pass
        total = int(data.get("total") or 0)
        pagecount = int(data.get("pagecount") or 1)
        return {
            "page": int(pg),
            "pagecount": pagecount,
            "limit": PAGE_SIZE,
            "total": total,
            "list": [self._vod_item(x) for x in data.get("list", [])],
        }

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id or "")
        header = {
            "User-Agent": UA,
            "Referer": self.host + "/",
            "Origin": self.host,
            "Accept": "*/*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Connection": "keep-alive",
        }
        if url.startswith("http") and (".m3u8" in url or ".mp4" in url):
            proxy_url = self._proxy_m3u8_url(url)
            return {
                "parse": 0,
                "jx": 0,
                "url": proxy_url,
                "header": header,
                "format": "application/x-mpegURL" if ".m3u8" in url else "",
            }
        return {
            "parse": 0,
            "jx": 0,
            "url": url,
            "header": header,
        }

    def _proxy_m3u8_url(self, url):
        try:
            if hasattr(self, "getProxyUrl"):
                proxy = self.getProxyUrl()
                if proxy:
                    return proxy + "&url=" + quote(url) + "&type=m3u8"
        except Exception:
            pass
        return url

    def localProxy(self, param):
        try:
            url = ""
            if isinstance(param, dict):
                url = param.get("url") or param.get("path") or ""
            if not url:
                return [404, "text/plain", ""]
            headers = {
                "User-Agent": UA,
                "Referer": self.host + "/",
                "Origin": self.host,
                "Accept": "*/*",
            }
            r = self.session.get(url, headers=headers, timeout=15, allow_redirects=True)
            if r.status_code != 200:
                return [r.status_code, "text/plain", ""]
            ctype = (r.headers.get("Content-Type") or "").lower()
            # 图片代理
            ptype = ""
            if isinstance(param, dict):
                ptype = str(param.get("type") or param.get("t") or "")
            if ptype == "img" or any(url.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")):
                return [200, r.headers.get("Content-Type") or "image/jpeg", r.content]
            text = r.text
            if ".m3u8" in url or "mpegurl" in ctype or text.lstrip().startswith("#EXTM3U"):
                text = self._rewrite_m3u8(text, r.url)
                text = self._clean_m3u8(text, r.url)
                return [200, "application/vnd.apple.mpegurl", text]
            return [200, r.headers.get("Content-Type", "application/octet-stream"), r.content]
        except Exception:
            return [404, "text/plain", ""]

    def _rewrite_m3u8(self, text, base_url):
        out = []
        for line in text.splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                out.append(urljoin(base_url, s))
            else:
                out.append(line)
        return "\n".join(out)

    def _clean_m3u8(self, text, base_url=""):
        lines = text.splitlines()
        out = []
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if not line:
                i += 1
                continue
            if line.startswith("#EXTINF"):
                duration = 0.0
                try:
                    duration = float(line.split(":")[1].split(",")[0])
                except Exception:
                    pass
                next_line = lines[i + 1].strip() if i + 1 < len(lines) else ""
                if self._is_ad_segment(next_line, duration):
                    i += 2
                    continue
                out.append(line)
                if next_line and not next_line.startswith("#"):
                    out.append(next_line)
                    i += 2
                else:
                    i += 1
                continue
            if line.startswith("#EXT-X-MEDIA-SEQUENCE"):
                out.append("#EXT-X-MEDIA-SEQUENCE:0")
                i += 1
                continue
            out.append(line)
            i += 1
        return "\n".join(out)

    def _is_ad_segment(self, path, duration):
        if not path:
            return False
        lower = path.lower()
        if any(k in lower for k in ("ad", "gg", "adv", "preroll", "/ad/", "ads.", "广告")):
            return True
        if duration > 0 and duration <= 1.2:
            return True
        return False

    def isVideoFormat(self, url):
        if not url:
            return False
        u = url.lower()
        return any(x in u for x in (".m3u8", ".mp4", ".flv", ".mkv", ".ts"))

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
    print("classes", len(h["class"]), "list", len(h["list"]), "pic", (h["list"][0].get("vod_pic") or "")[:60] if h["list"] else "")
    print("=== detail reorder ===")
    d = sp.detailContent(["255768"])
    print("from:", d["list"][0]["vod_play_from"])
    print("OK")
    sp.destroy()