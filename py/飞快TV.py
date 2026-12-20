# -*- coding: utf-8 -*-
"""
飞快TV - MacCMS V10 Python Spider
适配 TVBox / OK影视 Python Spider 接口。
仅展示电影、剧集、综艺、动漫四个主分类；支持分类、搜索、详情、多线路选集和播放地址识别。
requests 为可选依赖，缺失时自动回退 Python 标准库。
"""
import gzip
import json
import re
import time
from urllib.parse import urlencode, urljoin, urlparse, unquote
from urllib.request import Request, urlopen

try:
    import requests
except Exception:
    requests = None

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        pass

RAW_SITE = "https://feikuai.in"
TIMEOUT = 15
PAGE_SIZE = 20
UA = ("Mozilla/5.0 (Linux; Android 9; TVBox) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/100.0.4896.127 Safari/537.36")
MAIN_CATEGORIES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "剧集"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
]


def _text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", "ignore")
    return re.sub(r"\s+", " ", str(value)).strip()


def _absolute(url, base=RAW_SITE):
    value = _text(url).replace("\\/", "/").replace("&amp;", "&")
    if not value or value.startswith("data:"):
        return ""
    if value.startswith("//"):
        value = "https:" + value
    return urljoin(base.rstrip("/") + "/", value)


class Spider(_BaseSpider):
    name = "飞快TV"

    def __init__(self):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self.host = RAW_SITE.rstrip("/")
        self.api = self.host + "/api.php/provide/vod/"
        self.timeout = TIMEOUT
        self.headers = {
            "User-Agent": UA,
            "Accept": "application/json,text/plain,*/*",
            "Referer": self.host + "/",
        }
        self._cache = {}
        self._last_error = ""

    def init(self, extend=""):
        self._cache = {}
        cfg = {}
        if isinstance(extend, dict):
            cfg = extend
        elif isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                cfg = json.loads(extend)
            except Exception:
                cfg = {}
        host = _text(cfg.get("site") or cfg.get("host") or RAW_SITE).rstrip("/")
        if not host.startswith(("http://", "https://")):
            host = "https://" + host
        self.host = host
        self.api = _text(cfg.get("api") or (host + "/api.php/provide/vod/"))
        if not self.api.startswith(("http://", "https://")):
            self.api = urljoin(host + "/", self.api)
        try:
            self.timeout = max(5, min(30, int(cfg.get("timeout") or TIMEOUT)))
        except Exception:
            self.timeout = TIMEOUT
        self.headers["Referer"] = self.host + "/"
        return None

    def destroy(self):
        self._cache = {}
        return None

    def _request(self, url, referer=None):
        headers = dict(self.headers)
        if referer:
            headers["Referer"] = referer
        try:
            if requests is not None:
                response = requests.get(url, headers=headers, timeout=self.timeout,
                                        allow_redirects=True)
                response.raise_for_status()
                response.encoding = response.apparent_encoding or "utf-8"
                return response.text
            req = Request(url, headers=headers)
            response = urlopen(req, timeout=self.timeout)
            raw = response.read()
            try:
                if "gzip" in (response.headers.get("Content-Encoding") or "").lower():
                    raw = gzip.decompress(raw)
            except Exception:
                pass
            try:
                charset = response.headers.get_content_charset() or "utf-8"
            except Exception:
                charset = "utf-8"
            response.close()
            return raw.decode(charset, "ignore")
        except Exception as exc:
            self._last_error = _text(exc)
            return ""

    def _api(self, params):
        url = self.api + ("&" if "?" in self.api else "?") + urlencode(params)
        now = time.time()
        hit = self._cache.get(url)
        if hit and now - hit[0] < 15:
            return hit[1]
        raw = self._request(url)
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                self._cache[url] = (now, data)
                if len(self._cache) > 100:
                    self._cache = {}
                return data
        except Exception as exc:
            self._last_error = "JSON解析失败: " + _text(exc)
        return {}

    def _items(self, data):
        if not isinstance(data, dict):
            return []
        items = data.get("list")
        if not isinstance(items, list):
            items = data.get("data")
        return [x for x in items if isinstance(x, dict)] if isinstance(items, list) else []

    def _cover(self, item):
        for key in ("vod_pic", "vod_pic_thumb", "vod_pic_slide", "pic"):
            value = _absolute(item.get(key), self.host)
            if value:
                return value
        return ""

    def _vod_item(self, item):
        vid = _text(item.get("vod_id") or item.get("id"))
        name = _text(item.get("vod_name") or item.get("name"))
        if not vid or not name:
            return None
        return {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": self._cover(item),
            "vod_remarks": _text(item.get("vod_remarks") or item.get("vod_serial") or item.get("vod_continu")),
            "vod_year": _text(item.get("vod_year")),
            "vod_area": _text(item.get("vod_area")),
            "vod_actor": _text(item.get("vod_actor")),
            "vod_director": _text(item.get("vod_director")),
            "vod_content": _text(item.get("vod_content")),
            "vod_tag": _text(item.get("vod_tag")),
        }

    def homeContent(self, filter):
        data = self._api({"ac": "detail", "pg": 1, "pagesize": PAGE_SIZE})
        result = []
        for item in self._items(data):
            vod = self._vod_item(item)
            if vod:
                result.append(vod)
        return {"class": [dict(x) for x in MAIN_CATEGORIES],
                "list": result, "filters": {}}

    def homeVideoContent(self):
        return {"list": self.homeContent(False).get("list", [])[:20]}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        params = {"ac": "detail", "t": _text(tid) or "1",
                  "pg": page, "pagesize": PAGE_SIZE}
        ext = {}
        if isinstance(extend, dict):
            ext = extend
        elif isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                ext = json.loads(extend)
            except Exception:
                ext = {}
        for key in ("class", "area", "lang", "year", "letter", "by", "order"):
            value = _text(ext.get(key))
            if value and value not in ("全部", "不限"):
                params[key] = value
        data = self._api(params)
        result = []
        for item in self._items(data):
            vod = self._vod_item(item)
            if vod:
                result.append(vod)
        try:
            pagecount = max(page, int(data.get("pagecount") or page))
        except Exception:
            pagecount = page
        try:
            total = max(0, int(data.get("total") or 0))
        except Exception:
            total = 0
        return {"page": page, "pagecount": pagecount, "limit": PAGE_SIZE,
                "total": total, "list": result}

    def searchContent(self, key, quick, pg="1"):
        keyword = _text(key)
        if not keyword:
            return {"list": []}
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        data = self._api({"ac": "detail", "wd": keyword,
                          "pg": page, "pagesize": PAGE_SIZE})
        result = []
        for item in self._items(data):
            vod = self._vod_item(item)
            if vod:
                result.append(vod)
        try:
            pagecount = max(page, int(data.get("pagecount") or page))
        except Exception:
            pagecount = page
        return {"page": page, "pagecount": pagecount,
                "limit": PAGE_SIZE, "list": result}

    def detailContent(self, ids):
        values = ids if isinstance(ids, (list, tuple)) else [ids]
        clean_ids = []
        for value in values:
            value = _text(value)
            if value and value not in clean_ids:
                clean_ids.append(value)
        if not clean_ids:
            return {"list": []}
        data = self._api({"ac": "detail", "ids": ",".join(clean_ids)})
        result = []
        for item in self._items(data):
            vod = self._vod_item(item)
            if not vod:
                continue
            # MacCMS JSON 常把线路名的 $$ 转成逗号，但播放地址仍以 $$ 分组。
            raw_froms = _text(item.get("vod_play_from"))
            froms = re.split(r"\s*(?:\$\$\$|,)\s*", raw_froms)
            groups = _text(item.get("vod_play_url")).split("$$")
            play_from, play_url = [], []
            for index in range(min(len(froms), len(groups))):
                source = _text(froms[index]) or ("线路" + str(index + 1))
                episodes = []
                for episode in groups[index].split("#"):
                    if "$" not in episode:
                        continue
                    name, url = episode.split("$", 1)
                    name, url = _text(name), _text(url)
                    if name and url:
                        episodes.append(name.replace("$", "_").replace("#", "_") +
                                        "$" + url.replace("#", "%23"))
                if episodes:
                    play_from.append(source.replace("$", "_").replace("#", "_"))
                    play_url.append("#".join(episodes))
            vod.update({
                "vod_content": _text(item.get("vod_content") or item.get("vod_blurb")),
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_url),
            })
            result.append(vod)
        return {"list": result}

    def _extract_media(self, page, base_url):
        if not page:
            return ""
        page = page.replace("\\/", "/").replace("\\u0026", "&").replace("&amp;", "&")
        patterns = [
            r"""<source[^>]+src=["']([^"']+)["']""",
            r"""<video[^>]+src=["']([^"']+)["']""",
            r"""(?:url|file|src)\s*[:=]\s*["']([^"']+\.(?:m3u8|mp4|flv|mpd)(?:\?[^"']*)?)["']""",
            r"""["'](https?://[^"'\s]+\.(?:m3u8|mp4|flv|mpd)(?:\?[^"']*)?)["']""",
            r"""(//[^"'\s]+\.(?:m3u8|mp4|flv|mpd)(?:\?[^"'\s]*)?)""",
        ]
        for pattern in patterns:
            match = re.search(pattern, page, re.I)
            if match:
                media = _absolute(match.group(1), base_url)
                if media:
                    return media
        return ""

    def playerContent(self, flag, id, vipFlags=None):
        play_url = _text(id)
        if not play_url:
            return {"parse": 1, "jx": 0, "url": "", "header": {}}
        play_url = _absolute(unquote(play_url), self.host)
        parsed = urlparse(play_url)
        media_re = re.compile(r"\.(?:m3u8|mp4|m4v|flv|mpd|ts)(?:[?#]|$)", re.I)
        headers = {"User-Agent": UA, "Referer": self.host + "/"}
        if media_re.search(parsed.path + (("?" + parsed.query) if parsed.query else "")):
            return {"parse": 0, "jx": 0, "url": play_url, "header": headers}
        page = self._request(play_url, referer=self.host + "/")
        media = self._extract_media(page, play_url)
        if media:
            return {"parse": 0, "jx": 0, "url": media,
                    "header": {"User-Agent": UA, "Referer": play_url}}
        return {"parse": 1, "jx": 0, "url": play_url, "header": headers}

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(?:m3u8|mp4|m4v|flv|mpd|ts)(?:[?#]|$)",
                              _text(url), re.I))

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {}
