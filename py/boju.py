# -*- coding: utf-8 -*-
# 播剧网 ysxq.cc —— OK影视 / TVBox 四壳通用解析器（纯标准库版）
import gzip
import json
import re
import time
from urllib.parse import urlencode, quote, unquote, urljoin

try:
    from urllib.request import Request, urlopen
except Exception:
    Request = None
    urlopen = None

try:
    import ssl

    _SSLCTX = ssl._create_unverified_context()
except Exception:
    _SSLCTX = None

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def init(self, extend=""):
            pass

        def destroy(self):
            pass

        def isVideoFormat(self, url):
            return False

        def manualVideoCheck(self):
            return False

        def action(self, action):
            return {}

        def localProxy(self, param):
            return [404, "text/plain", ""]


SITE = "https://www.ysxq.cc"
UA = "Mozilla/5.0 (Linux; Android 12; Pixel 6 Build/SD1A.210817.036; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.0.0 Mobile Safari/537.36"
PAGE_SIZE = 18
HDR = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
    "Accept-Encoding": "gzip, deflate",
    "Referer": SITE + "/",
    "Origin": SITE,
    "Connection": "keep-alive",
}
YEARS = [2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018, 2017, 2016, 2015, 2014, 2013]
CATS = [
    ("movie", "电影", [
        ("action", "动作片"),
        ("comedy", "喜剧片"),
        ("romance", "爱情片"),
        ("science-fiction", "科幻片"),
        ("horror", "恐怖片"),
        ("drama", "剧情片"),
        ("war", "战争片"),
        ("p-wsym3u8-62-6a17ab7b7cd83df5", "4K电影"),
        ("p-wsym3u8-70-e6149d187cd83d96", "邵氏电影"),
        ("p-wsym3u8-71-e7149eab7cd83d97", "Netflix电影"),
        ("animation", "动画电影"),
        ("documentary", "记录片"),
    ]),
    ("tv", "电视剧", [
        ("tv-mainland", "国产剧"),
        ("tv-hk-tw", "香港剧"),
        ("tv-jp-kr", "韩国剧"),
        ("tv-western", "欧美剧"),
        ("tv-overseas", "海外剧"),
        ("tv-thai", "泰国剧"),
        ("tv-netflix", "Netflix自制剧"),
    ]),
    ("variety", "综艺", [
        ("variety-documentary", "记录片"),
        ("variety-broadcast", "大陆综艺"),
        ("variety-hk-tw", "港台综艺"),
        ("variety-jp-kr", "日韩综艺"),
        ("variety-western", "欧美综艺"),
    ]),
    ("anime", "动漫", [
        ("anime-mainland", "国产动漫"),
        ("anime-jp-kr", "日韩动漫"),
        ("anime-western", "欧美动漫"),
        ("anime-hk-tw", "港台动漫"),
        ("anime-overseas", "海外动漫"),
        ("anime-voice", "有声动漫"),
    ]),
    ("short-drama", "短剧", [
        ("short-ceo-romance", "女恋总裁"),
        ("short-modern-city", "都市脑洞"),
        ("short-marriage", "闪婚离婚"),
        ("short-reversal", "反转爽文"),
        ("short-xianxia", "古装仙侠"),
        ("short-republican-rebirth", "重生民国"),
        ("short-time-travel", "穿越年代"),
        ("short-brain-mystery", "脑洞悬疑"),
        ("short-manga", "漫剧"),
        ("p-1080zyk-98-7df39a750e81f3ff", "女性成长"),
        ("p-1080zyk-99-7cf398e20e81f3fe", "权谋"),
        ("p-1080zyk-100-7364473fdec094ef", "豪门"),
        ("p-1080zyk-101-726445acdec094ee", "奇幻"),
        ("p-1080zyk-102-75644a65dec094ed", "宫斗"),
        ("p-yym3u8-54-9b3397f15868f6ed", "爽文短剧"),
        ("p-yym3u8-64-8935ba325868f6ce", "女频恋爱"),
        ("p-tym3u8-73-ec73d01d718e2265", "ai短剧"),
    ]),
]


def _txt(v):
    if v is None:
        return ""
    s = str(v)
    s = re.sub(r"<[^>]+>", " ", s)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"').replace("&#39;", "'")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _int(v, default=1):
    try:
        return int(str(v).strip())
    except Exception:
        return default


def _abs(u):
    u = str(u or "").strip()
    if not u:
        return ""
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("/"):
        return SITE + u
    return u


class Spider(_BaseSpider):
    def __init__(self):
        self.host = SITE
        self.rawSite = SITE
        self.api = SITE + "/api/v1"
        self._cache = {}
        self._pages = {}
        self._fails = 0
        self._cool = 0.0
        self._conn = None
        self._conn_key = None

    # ---------- 基础 ----------
    def getName(self):
        return "播剧网"

    def getDependence(self):
        return []

    def init(self, extend=""):
        host = SITE
        try:
            cfg = {}
            if isinstance(extend, dict):
                cfg = extend
            elif isinstance(extend, str) and extend.strip():
                try:
                    cfg = json.loads(extend)
                except Exception:
                    cfg = {}
            if isinstance(cfg, dict):
                h = str(cfg.get("site") or cfg.get("host") or "").strip().rstrip("/")
                if h:
                    if not h.startswith("http"):
                        h = "https://" + h
                    host = h
        except Exception:
            host = SITE
        self.host = host or SITE
        self.api = self.host + "/api/v1"
        self._cache = {}
        self._pages = {}
        self._fails = 0
        self._cool = 0.0
        self._close()
        return None

    def destroy(self):
        self._cache = {}
        self._pages = {}
        self._close()
        return None

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return u.endswith(".m3u8") or u.endswith(".mp4") or ".m3u8?" in u

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {}

    # ---------- 网络：纯标准库 ----------
    def _close(self):
        try:
            if self._conn is not None:
                self._conn.close()
        except Exception:
            pass
        self._conn = None
        self._conn_key = None

    def _request(self, url, body=None, timeout=8):
        if Request is None or urlopen is None:
            return None
        if self._cool and time.time() < self._cool:
            return None
        method = "POST" if body is not None else "GET"
        for attempt in range(2):
            try:
                req = Request(url, data=body, method=method)
                for k, v in HDR.items():
                    req.add_header(k, v)
                if body is not None:
                    req.add_header("Content-Type", "application/json;charset=UTF-8")
                if _SSLCTX is not None:
                    resp = urlopen(req, timeout=timeout, context=_SSLCTX)
                else:
                    resp = urlopen(req, timeout=timeout)
                code = getattr(resp, "status", None) or resp.getcode()
                raw = resp.read()
                enc = ""
                try:
                    enc = str(resp.headers.get("Content-Encoding") or "").lower()
                except Exception:
                    enc = ""
                try:
                    resp.close()
                except Exception:
                    pass
                if code != 200:
                    self._mark_fail()
                    return None
                if "gzip" in enc and raw[:2] == b"\x1f\x8b":
                    try:
                        raw = gzip.decompress(raw)
                    except Exception:
                        pass
                self._fails = 0
                return raw
            except Exception:
                if attempt == 0 and body is None:
                    time.sleep(0.15)
                    continue
                self._mark_fail()
                return None
        return None

    def _mark_fail(self):
        self._fails += 1
        if self._fails >= 3:
            self._cool = time.time() + 12

    def _get_json(self, path, params=None, timeout=8):
        qs = ""
        if params:
            clean = {}
            for k, v in params.items():
                if v is None:
                    continue
                v = str(v).strip()
                if v == "" or v == "0":
                    continue
                clean[k] = v
            if clean:
                qs = "?" + urlencode(clean, quote_via=quote)
        url = self.api + path + qs
        hit = self._cache.get(url)
        if hit and time.time() - hit[0] < 90:
            return hit[1]
        raw = self._request(url, None, timeout)
        if raw is None:
            return None
        try:
            data = json.loads(raw.decode("utf-8", "ignore"))
        except Exception:
            return None
        if isinstance(data, dict):
            if data.get("error") not in (None, "", False):
                return None
            if len(self._cache) > 150:
                self._cache = {}
            self._cache[url] = (time.time(), data)
            return data
        return None

    def _post_json(self, path, payload, timeout=8):
        raw = self._request(self.api + path, json.dumps(payload).encode("utf-8"), timeout)
        if raw is None:
            return None
        try:
            data = json.loads(raw.decode("utf-8", "ignore"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    # ---------- 数据组装 ----------
    def _classes(self):
        out = [{"type_id": "home", "type_name": "推荐"}]
        for ch, cn, subs in CATS:
            out.append({"type_id": ch, "type_name": cn})
            for slug, label in subs:
                out.append({"type_id": ch + "__" + slug, "type_name": cn + "-" + label})
        return out

    def _filters(self):
        out = {}
        for ch, cn, subs in CATS:
            gvals = [{"n": "全部", "v": ""}]
            for slug, label in subs:
                gvals.append({"n": label, "v": slug})
            yvals = [{"n": "全部", "v": ""}] + [{"n": str(y), "v": str(y)} for y in YEARS]
            out[ch] = [
                {"key": "genre", "name": "类型", "init": "", "value": gvals},
                {"key": "year", "name": "年份", "init": "", "value": yvals},
            ]
            for slug, label in subs:
                out[ch + "__" + slug] = [{"key": "year", "name": "年份", "init": "", "value": yvals}]
        return out

    def _vod(self, item):
        if not isinstance(item, dict):
            return None
        vid = str(item.get("id") or "").strip()
        if not vid:
            return None
        name = _txt(item.get("title") or item.get("name"))
        if not name:
            return None
        return {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": _abs(item.get("poster") or item.get("backdrop") or ""),
            "vod_remarks": _txt(item.get("remark") or ""),
            "vod_year": str(item.get("year") or ""),
            "vod_area": _txt(item.get("region") or ""),
            "vod_type": "",
            "vod_actor": "",
            "vod_director": "",
            "vod_content": "",
        }

    def _fill(self, items):
        out = []
        seen = set()
        for it in items or []:
            v = self._vod(it)
            if not v:
                continue
            if v["vod_id"] in seen:
                continue
            seen.add(v["vod_id"])
            out.append(v)
        return out

    # ---------- 列表 ----------
    def homeContent(self, filter=False):
        data = self._get_json("/catalog/home", timeout=10)
        items = []
        if data:
            payload = data.get("data") or {}
            hero = payload.get("hero") or []
            if isinstance(hero, list):
                items.extend(hero)
            for sec in payload.get("sections") or []:
                if isinstance(sec, dict):
                    its = sec.get("items") or []
                    if isinstance(its, list):
                        items.extend(its)
        lst = self._fill(items)[:60]
        if not lst:
            try:
                fb = self._get_json("/catalog/category",
                                    {"type": "movie", "pageSize": PAGE_SIZE, "page": 1}, timeout=10)
                payload = (fb or {}).get("data") or {}
                lst = self._fill(payload.get("items") or [])[:60]
            except Exception:
                lst = []
        return {"class": self._classes(), "filters": self._filters(), "list": lst}

    def homeVideoContent(self):
        try:
            return {"list": self.homeContent().get("list") or []}
        except Exception:
            return {"list": []}

    def _parse_tid(self, tid):
        tid = str(tid or "").strip()
        if "__" in tid:
            ch, slug = tid.split("__", 1)
            return ch, slug
        return tid, ""

    def _extend(self, args):
        ext = {}
        for a in args:
            if isinstance(a, dict):
                ext = a
                break
            if isinstance(a, str) and a.strip().startswith("{"):
                try:
                    d = json.loads(a)
                    if isinstance(d, dict):
                        ext = d
                        break
                except Exception:
                    pass
        out = {}
        for k, v in (ext or {}).items():
            if isinstance(v, list):
                v = v[0] if v else ""
            out[str(k)] = str(v)
        return out

    def _page(self, key, page, fetch):
        """按页取数：页内缓存 + 跨页去重补足，不做多请求堆叠。"""
        book = self._pages.get(key)
        if not isinstance(book, dict):
            book = {}
            self._pages[key] = book
        if len(self._pages) > 40:
            self._pages = {key: book}
        got = book.get(page)
        if isinstance(got, tuple):
            return list(got[0]), got[1]
        items, more = fetch(page)
        ids = set()
        for p in range(1, page):
            old = book.get(p)
            if isinstance(old, tuple):
                for it in old[0]:
                    ids.add(str((it or {}).get("id") or ""))
        kept = []
        cur = page
        rounds = 0
        total_more = more
        while True:
            for it in items or []:
                sid = str((it or {}).get("id") or "").strip()
                if not sid or sid in ids:
                    continue
                ids.add(sid)
                kept.append(it)
            if len(kept) >= PAGE_SIZE or not total_more or rounds >= 2:
                break
            if self._cool and time.time() < self._cool:
                break
            rounds += 1
            cur += 1
            items, total_more = fetch(cur)
        result = (kept[:PAGE_SIZE], bool(total_more))
        if result[0]:
            book[page] = result
        return list(result[0]), result[1]

    def categoryContent(self, tid="", pg=1, filter=False, extend=None):
        args = [tid, pg, filter, extend]
        tid = str(args[0] or "") if args else ""
        page = _int(args[1], 1) if len(args) > 1 else 1
        ext = self._extend(args[2:])
        ch, slug = self._parse_tid(tid)
        if ch == "home":
            return self.homeVideoContent()

        def fetch(p):
            params = {"type": ch or "movie", "pageSize": PAGE_SIZE, "page": p}
            genre = str(ext.get("genre") or slug or "").strip()
            year = str(ext.get("year") or "").strip()
            if genre:
                params["genre"] = genre
            if year:
                params["year"] = year
            data = self._get_json("/catalog/category", params, timeout=9)
            if not data:
                return [], False
            payload = data.get("data") or {}
            return (payload.get("items") or []), bool((payload.get("pagination") or {}).get("hasMore"))

        key = "c|" + ch + "|" + str(ext.get("genre") or slug) + "|" + str(ext.get("year") or "")
        items, has_more = self._page(key, page, fetch)
        lst = self._fill(items)
        pagecount = page + 1 if has_more else page
        return {
            "page": page,
            "pagecount": pagecount,
            "limit": PAGE_SIZE,
            "total": 999999 if has_more else page,
            "list": lst,
        }

    # ---------- 详情 ----------
    def detailContent(self, ids=None):
        ids = ids if ids is not None else []
        if isinstance(ids, (str, int)):
            ids = [ids]
        if not isinstance(ids, (list, tuple)):
            ids = [ids]
        out = []
        for raw in list(ids)[:3]:
            vid = str(raw or "").strip()
            if not vid:
                continue
            srcs = []
            try:
                ss = self._get_json("/media/" + quote(vid, safe="") + "/sources", timeout=9)
                srcs = ((ss or {}).get("data") or {}).get("sources") or []
            except Exception:
                srcs = []
            d = {}
            try:
                dd = self._get_json("/media/" + quote(vid, safe=""), timeout=7)
                d = (dd or {}).get("data") or {}
            except Exception:
                d = {}
            if not d and not srcs:
                continue
            if not d and srcs:
                s0 = srcs[0] if isinstance(srcs[0], dict) else {}
                d = {
                    "title": s0.get("matchedTitle") or "",
                    "poster": s0.get("poster") or "",
                    "year": s0.get("matchedYear") or "",
                    "region": s0.get("region") or "",
                    "genres": [s0.get("category")] if s0.get("category") else [],
                }
            froms = []
            urls = []
            used = {}
            for s in srcs:
                if not isinstance(s, dict):
                    continue
                skey = str(s.get("key") or "").strip()
                eps = s.get("episodes") or []
                if not skey or not isinstance(eps, list) or not eps:
                    continue
                flag = _txt(s.get("providerName") or s.get("label") or "线路") or "线路"
                used[flag] = used.get(flag, 0) + 1
                if used[flag] > 1:
                    flag = flag + str(used[flag])
                parts = []
                for ep in eps:
                    if not isinstance(ep, dict):
                        continue
                    ekey = str(ep.get("key") or "").strip()
                    if not ekey:
                        continue
                    label = _txt(ep.get("label") or ("第" + str(ep.get("number") or "") + "集"))
                    if not label:
                        label = "正片"
                    parts.append(label + "$" + vid + "|" + skey + "|" + ekey)
                if parts:
                    froms.append(flag)
                    urls.append("#".join(parts))
            actors = []
            cast = d.get("cast") or []
            if isinstance(cast, list):
                for c in cast[:10]:
                    if isinstance(c, dict) and c.get("name"):
                        actors.append(_txt(c.get("name")))
            area = _txt(d.get("region") or "")
            for c in d.get("countries") or []:
                t = _txt(c)
                if t and t not in area:
                    area = (area + "/" + t) if area else t
            type_name = ""
            genres = d.get("genres") or []
            if isinstance(genres, list):
                type_name = " ".join([_txt(g) for g in genres if _txt(g) and not str(g).startswith("p-")])
            name = _txt(d.get("title") or "")
            if not name:
                continue
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": _abs(d.get("poster") or d.get("backdrop") or ""),
                "vod_year": str(d.get("year") or ""),
                "vod_area": area,
                "vod_lang": "",
                "vod_actor": " / ".join(actors),
                "vod_director": _txt(d.get("director") or ""),
                "vod_type": type_name,
                "vod_remarks": _txt(d.get("remark") or ""),
                "vod_content": _txt(d.get("overview") or d.get("description") or ""),
                "vod_play_from": "$$$".join(froms) if froms else "暂无线路",
                "vod_play_url": "$$$".join(urls) if urls else "",
            })
        return {"list": out}

    # ---------- 搜索 ----------
    def searchContent(self, key="", quick=False, pg=1):
        args = [key, quick, pg]
        wd = _txt(args[0]) if args else ""
        page = 1
        if len(args) >= 3:
            page = _int(args[2], 1)
        elif len(args) == 2:
            page = _int(args[1], 1)
        if not wd:
            return {"page": 1, "pagecount": 1, "limit": PAGE_SIZE, "total": 0, "list": []}

        def fetch(p):
            data = self._get_json("/search", {"q": wd, "page": p, "pageSize": PAGE_SIZE}, timeout=9)
            if not data:
                return [], False
            payload = data.get("data") or {}
            return (payload.get("items") or []), bool((payload.get("pagination") or {}).get("hasMore"))

        items, has_more = self._page("s|" + wd, page, fetch)
        lst = self._fill(items)
        pagecount = page + 1 if has_more else page
        return {
            "page": page,
            "pagecount": pagecount,
            "limit": PAGE_SIZE,
            "total": 999999 if has_more else len(lst),
            "list": lst,
        }

    # ---------- 播放 ----------
    def playerContent(self, flag="", id="", vipFlags=None):
        args = [flag, id, vipFlags]
        pid = ""
        if len(args) > 1:
            pid = str(args[1] or "")
        elif args:
            pid = str(args[0] or "")
        header = {"User-Agent": UA, "Referer": SITE + "/", "Origin": SITE}
        empty = {"parse": 0, "jx": 0, "url": "", "header": header, "format": "application/x-mpegURL"}
        if pid.startswith("http"):
            return {"parse": 0, "jx": 0, "url": pid, "header": header, "format": self._fmt(pid)}
        seg = pid.split("|")
        if len(seg) < 3:
            return empty
        mid, skey, ekey = seg[0].strip(), seg[1].strip(), seg[2].strip()
        candidates = [(skey, ekey)]
        if not mid or not skey or not ekey:
            return empty
        for sk, ek in candidates:
            data = self._post_json("/playback/resolve",
                                   {"mediaId": mid, "sourceKey": sk, "episodeKey": ek}, timeout=10)
            d = (data or {}).get("data") or {}
            url = str(d.get("streamUrl") or d.get("url") or "").strip()
            if url:
                if url.startswith("//"):
                    url = "https:" + url
                return {"parse": 0, "jx": 0, "url": url, "header": header, "format": self._fmt(url, d.get("format"))}
        return empty

    def _fmt(self, url, fmt=""):
        u = str(url or "").lower()
        if fmt == "hls" or ".m3u8" in u or "mpegurl" in u:
            return "application/x-mpegURL"
        return "video/mp4"

    # ---------- 本地代理（部分壳会调用） ----------
    def localProxy(self, *args):
        params = {}
        try:
            if args:
                p = args[0]
                if isinstance(p, dict):
                    params = p
                elif isinstance(p, str):
                    s = p.split("?", 1)[1] if "?" in p else p
                    for kv in s.split("&"):
                        if "=" in kv:
                            k, v = kv.split("=", 1)
                            params[k] = unquote(v)
        except Exception:
            params = {}
        url = params.get("url") or params.get("u") or params.get("key") or ""
        if isinstance(url, list):
            url = url[0] if url else ""
        url = unquote(str(url or "")).strip()
        if not url.startswith("http"):
            return [404, "text/plain", ""]
        hdr = {"User-Agent": UA, "Referer": SITE + "/", "Origin": SITE, "Accept": "*/*"}
        try:
            req = Request(url)
            for k, v in hdr.items():
                req.add_header(k, v)
            if _SSLCTX is not None:
                resp = urlopen(req, timeout=10, context=_SSLCTX)
            else:
                resp = urlopen(req, timeout=10)
            body = resp.read()
            ctype = "application/octet-stream"
            try:
                ctype = str(resp.headers.get("Content-Type") or ctype)
            except Exception:
                pass
            try:
                resp.close()
            except Exception:
                pass
            return [200, ctype, body]
        except Exception:
            return [404, "text/plain", ""]
