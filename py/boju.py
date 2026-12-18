import json
import re
import time
from urllib.parse import quote, urlencode, unquote, urljoin

try:
    import requests
except ImportError:
    requests = None

try:
    from base.spider import Spider as _BaseSpider
except ImportError:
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
DEFAULT_PROXY = "https://xsz-shared-proxy.97471201.workers.dev"
CLASSICAL_MAP = {}
MINOR_WORDS = ["萝莉", "幼女", "少女", "未成年", "小学生", "儿童", "loli", "teen", "schoolgirl"]


def desensitize(text):
    return text


def is_minor_item(item):
    if not isinstance(item, dict):
        return False
    blob = " ".join([str(item.get(k) or "") for k in ("title", "name", "remark", "overview", "type")])
    genres = item.get("genres") or []
    if isinstance(genres, list):
        blob += " " + " ".join([str(g) for g in genres])
    low = blob.lower()
    for w in MINOR_WORDS:
        if w in low:
            return True
    return False


def is_minor_class(text):
    low = str(text or "").lower()
    for w in MINOR_WORDS:
        if w in low:
            return True
    return False
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
PAGE_SIZE = 20
HDR = {
    "User-Agent": UA,
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
    "Accept-Encoding": "gzip, deflate",
    "Referer": SITE + "/",
    "Origin": SITE,
}
YEARS = [2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018, 2017, 2016, 2015]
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
        ("p-wsym3u8-47-5d1c14327cd83db2", "演唱会"),
        ("p-1080zyk-78-7202921b0e81f431", "搞笑"),
        ("variety-music", "音乐"),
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
        ("short-edge", "擦边短剧"),
        ("short-manga", "漫剧"),
        ("drama", "剧情"),
        ("p-1080zyk-98-7df39a750e81f3ff", "女性成长"),
        ("p-1080zyk-99-7cf398e20e81f3fe", "权谋"),
        ("p-1080zyk-100-7364473fdec094ef", "豪门"),
        ("p-1080zyk-101-726445acdec094ee", "奇幻"),
        ("p-1080zyk-102-75644a65dec094ed", "宫斗"),
        ("science-fiction", "科幻"),
        ("adventure", "冒险"),
        ("comedy", "喜剧"),
        ("action", "动作"),
        ("mystery", "悬疑"),
        ("p-1080zyk-110-6d61ff36dec0948e", "战神"),
        ("p-1080zyk-111-6e6200c9dec0948f", "刑侦"),
        ("p-1080zyk-112-6b61fc10dec0948c", "求生"),
        ("p-1080zyk-113-6c61fda3dec0948d", "商战"),
        ("horror", "恐怖"),
        ("p-1080zyk-115-72620715dec0948b", "武侠"),
        ("romance", "爱情"),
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


class Spider(_BaseSpider):
    def __init__(self):
        self.session = None
        self.rawSite = SITE
        self.host = SITE
        self.api = SITE + "/api/v1"
        self._cache = {}
        self._seen = {}

    def getDependence(self):
        return ""

    def init(self, extend=""):
        cfg = {}
        try:
            if isinstance(extend, dict):
                cfg = extend
            elif isinstance(extend, str) and extend.strip():
                try:
                    cfg = json.loads(extend)
                except Exception:
                    try:
                        import ast
                        cfg = ast.literal_eval(extend)
                    except Exception:
                        cfg = {}
        except Exception:
            cfg = {}
        if not isinstance(cfg, dict):
            cfg = {}
        host = str(cfg.get("site") or cfg.get("host") or cfg.get("siteUrl") or SITE).strip().rstrip("/")
        if host and not host.startswith("http"):
            host = "https://" + host
        self.rawSite = SITE
        self.host = host or SITE
        self.proxy = ""
        cfg_proxy = str(cfg.get("proxy") or cfg.get("siteUrl") or "").strip()
        if cfg_proxy:
            self.proxy = cfg_proxy.rstrip("/")
        elif not cfg.get("direct"):
            try:
                import os
                pj = os.path.join(os.path.dirname(os.path.abspath(__file__)), "proxy_config.json")
                if os.path.exists(pj):
                    with open(pj, "r", encoding="utf-8") as fp:
                        self.proxy = str((json.load(fp) or {}).get("default_proxy") or "").rstrip("/")
            except Exception:
                self.proxy = ""
        if self.proxy:
            self.host = self.proxy
        self.api = self.host + "/api/v1"
        if requests is not None:
            self.session = requests.Session()
            self.session.headers.update(HDR)
        self._cache = {}
        self._seen = {}
        try:
            self._get_json("/catalog/home")
        except Exception:
            pass
        return None

    def destroy(self):
        try:
            if self.session is not None:
                self.session.close()
        except Exception:
            pass
        self.session = None
        self._seen = {}
        return None

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return u.endswith(".m3u8") or u.endswith(".mp4") or ".m3u8?" in u

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {}

    def _get_json(self, path, params=None, timeout=15):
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
        key = url
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < 90:
            return hit[1]
        for attempt in range(3):
            try:
                if self.session is not None:
                    r = self.session.get(url, timeout=timeout)
                else:
                    r = requests.get(url, headers=HDR, timeout=timeout)
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, dict) and (data.get("data") or data.get("error") is None):
                        if len(self._cache) > 120:
                            self._cache = {}
                        self._cache[key] = (time.time(), data)
                        return data
                elif r.status_code in (404, 400):
                    return None
            except Exception:
                pass
            time.sleep(0.4 * (attempt + 1))
        return None

    def _post_json(self, path, payload, timeout=20):
        url = self.api + path
        for _ in range(2):
            try:
                if self.session is not None:
                    r = self.session.post(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}, timeout=timeout)
                else:
                    h = dict(HDR)
                    h["Content-Type"] = "application/json"
                    r = requests.post(url, data=json.dumps(payload).encode("utf-8"), headers=h, timeout=timeout)
                if r.status_code == 200:
                    return r.json()
            except Exception:
                pass
            time.sleep(0.5)
        return None

    def _classes(self):
        out = []
        for ch, cn, subs in CATS:
            if not is_minor_class(cn):
                out.append({"type_id": ch, "type_name": cn})
            for slug, label in subs:
                if is_minor_class(label):
                    continue
                out.append({"type_id": ch + "__" + slug, "type_name": cn + "-" + label})
        return out

    def _year_filter(self):
        vals = [{"n": "全部", "v": ""}]
        for y in YEARS:
            vals.append({"n": str(y), "v": str(y)})
        return {"key": "year", "name": "年份", "init": "", "value": vals}

    def _filters(self):
        out = {}
        for ch, cn, subs in CATS:
            gvals = [{"n": "全部", "v": ""}]
            for slug, label in subs:
                gvals.append({"n": label, "v": slug})
            out[ch] = [{"key": "genre", "name": "类型", "init": "", "value": gvals}, self._year_filter()]
            for slug, label in subs:
                out[ch + "__" + slug] = [self._year_filter()]
        return out

    def _vod(self, item):
        vid = str(item.get("id") or "").strip()
        if not vid:
            return None
        if is_minor_item(item):
            return None
        name = desensitize(_txt(item.get("title") or item.get("name")))
        if not name:
            return None
        poster = str(item.get("poster") or item.get("backdrop") or "").strip()
        remark = _txt(item.get("remark") or "")
        genres = item.get("genres") or []
        gname = ""
        if isinstance(genres, list) and genres:
            gname = ""
        return {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": poster,
            "vod_remarks": remark,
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
            if not isinstance(it, dict):
                continue
            v = self._vod(it)
            if not v:
                continue
            if v["vod_id"] in seen:
                continue
            seen.add(v["vod_id"])
            out.append(v)
        return out

    def homeContent(self, *args):
        result = {"class": self._classes(), "filters": self._filters(), "list": []}
        data = self._get_json("/catalog/home")
        items = []
        if data:
            payload = data.get("data") or {}
            hero = payload.get("hero") or []
            if isinstance(hero, list):
                items.extend(hero)
            sections = payload.get("sections") or []
            if isinstance(sections, list):
                for sec in sections:
                    if not isinstance(sec, dict):
                        continue
                    its = sec.get("items") or []
                    if isinstance(its, list):
                        items.extend(its)
        result["list"] = self._fill(items)[:60]
        return result

    def homeVideoContent(self):
        return {"list": self.homeContent().get("list") or []}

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


    def _dedup_fetch(self, key, page, fetch):
        state = self._seen.get(key)
        if page <= 1 or not isinstance(state, dict):
            state = {"ids": set(), "pages": set()}
            self._seen[key] = state
        if len(self._seen) > 60:
            self._seen = {key: state}
        ids = state["ids"]
        pages = state["pages"]
        out = []
        has_more = True
        cur = page
        rounds = 0
        while rounds < 3:
            items, more = fetch(cur)
            has_more = more
            for it in items:
                vid = str((it or {}).get("id") or "").strip()
                if not vid or vid in ids:
                    continue
                ids.add(vid)
                out.append(it)
            pages.add(cur)
            if len(out) >= PAGE_SIZE or not has_more:
                break
            cur += 1
            rounds += 1
            while cur in pages and rounds < 6:
                cur += 1
                rounds += 1
        if has_more and cur >= page:
            has_more = True
        return out, has_more

    def categoryContent(self, *args):
        args = list(args)
        tid = str(args[0] or "") if args else ""
        page = _int(args[1], 1) if len(args) > 1 else 1
        ext = self._extend(args[2:])
        ch, slug = self._parse_tid(tid)
        genre = str(ext.get("genre") or slug or "").strip()
        year = str(ext.get("year") or "").strip()
        base = {"type": ch, "pageSize": PAGE_SIZE}
        if genre:
            base["genre"] = genre
        if year:
            base["year"] = year

        def fetch(p):
            params = dict(base)
            params["page"] = p
            data = self._get_json("/catalog/category", params)
            items = []
            more = False
            if data:
                payload = data.get("data") or {}
                items = payload.get("items") or []
                more = bool((payload.get("pagination") or {}).get("hasMore"))
            return items, more

        key = "cat|" + ch + "|" + genre + "|" + year
        items, has_more = self._dedup_fetch(key, page, fetch)
        lst = self._fill(items)
        pagecount = page + 1 if has_more else page
        return {
            "page": page,
            "pagecount": pagecount,
            "limit": PAGE_SIZE,
            "total": pagecount * PAGE_SIZE if has_more else len(lst),
            "list": lst,
        }

    def detailContent(self, *args):
        ids = args[0] if args else []
        if isinstance(ids, (str, int)):
            ids = [ids]
        if not isinstance(ids, (list, tuple)):
            ids = [ids]
        out = []
        for raw in list(ids)[:8]:
            vid = str(raw or "").strip()
            if not vid:
                continue
            detail = self._get_json("/media/" + quote(vid, safe=""))
            src = self._get_json("/media/" + quote(vid, safe="") + "/sources")
            d = (detail or {}).get("data") or {}
            if not d:
                d = {}
            srcs = ((src or {}).get("data") or {}).get("sources") or []
            froms = []
            urls = []
            used = {}
            for s in srcs:
                if not isinstance(s, dict):
                    continue
                skey = str(s.get("key") or "").strip()
                if not skey:
                    continue
                eps = s.get("episodes") or []
                if not isinstance(eps, list) or not eps:
                    continue
                flag = _txt(s.get("providerName") or s.get("label") or "线路")
                if not flag:
                    flag = "线路"
                used[flag] = used.get(flag, 0) + 1
                if used[flag] > 1:
                    flag = flag + "(" + str(used[flag]) + ")"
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
                if not parts:
                    continue
                froms.append(flag)
                urls.append("#".join(parts))
            cast = d.get("cast") or []
            actors = []
            if isinstance(cast, list):
                for c in cast[:10]:
                    if isinstance(c, dict) and c.get("name"):
                        actors.append(_txt(c.get("name")))
            director = _txt(d.get("director") or "")
            area = _txt(d.get("region") or "")
            for c in d.get("countries") or []:
                t = _txt(c)
                if t and t not in area:
                    area = (area + "/" + t) if area else t
            genres = d.get("genres") or []
            type_name = ""
            if isinstance(genres, list):
                type_name = " ".join([_txt(g) for g in genres if _txt(g) and not str(g).startswith("p-")])
            overview = _txt(d.get("overview") or d.get("description") or "")
            remark = _txt(d.get("remark") or "")
            vod = {
                "vod_id": vid,
                "vod_name": desensitize(_txt(d.get("title") or "")),
                "vod_pic": str(d.get("poster") or d.get("backdrop") or ""),
                "vod_year": str(d.get("year") or ""),
                "vod_area": area,
                "vod_lang": "",
                "vod_actor": " / ".join(actors),
                "vod_director": director,
                "vod_type": type_name,
                "vod_remarks": remark,
                "vod_content": overview,
                "vod_play_from": "$$$".join(froms) if froms else "暂无线路",
                "vod_play_url": "$$$".join(urls) if urls else "",
            }
            if not vod["vod_name"]:
                continue
            out.append(vod)
        return {"list": out}

    def searchContent(self, *args):
        args = list(args)
        wd = _txt(args[0]) if args else ""
        page = 1
        if len(args) >= 3:
            page = _int(args[2], 1)
        elif len(args) == 2:
            page = _int(args[1], 1)
        if not wd:
            return {"page": 1, "pagecount": 1, "limit": PAGE_SIZE, "total": 0, "list": []}
        def fetch(p):
            data = self._get_json("/search", {"q": wd, "page": p, "pageSize": PAGE_SIZE})
            items = []
            more = False
            if data:
                payload = data.get("data") or {}
                items = payload.get("items") or []
                more = bool((payload.get("pagination") or {}).get("hasMore"))
            return items, more

        items, has_more = self._dedup_fetch("search|" + wd, page, fetch)
        lst = self._fill(items)
        pagecount = page + 1 if has_more else page
        return {
            "page": page,
            "pagecount": pagecount,
            "limit": PAGE_SIZE,
            "total": pagecount * PAGE_SIZE if has_more else len(lst),
            "list": lst,
        }

    def playerContent(self, *args):
        args = list(args)
        pid = str(args[1] or "") if len(args) > 1 else ""
        header = {"User-Agent": UA, "Referer": self.rawSite + "/", "Origin": self.rawSite}
        if pid.startswith("http"):
            return {"parse": 0, "jx": 0, "url": pid, "header": header, "format": "application/x-mpegURL"}
        seg = pid.split("|")
        if len(seg) < 3:
            return {"parse": 0, "jx": 0, "url": "", "header": header, "format": "application/x-mpegURL"}
        mid, skey, ekey = seg[0].strip(), seg[1].strip(), seg[2].strip()
        if not mid or not skey or not ekey:
            return {"parse": 0, "jx": 0, "url": "", "header": header, "format": "application/x-mpegURL"}
        data = self._post_json("/playback/resolve", {"mediaId": mid, "sourceKey": skey, "episodeKey": ekey})
        d = (data or {}).get("data") or {}
        url = str(d.get("streamUrl") or d.get("url") or "").strip()
        fmt = str(d.get("format") or "")
        if not url:
            return {"parse": 0, "jx": 0, "url": "", "header": header, "format": "application/x-mpegURL"}
        if url.startswith("//"):
            url = "https:" + url
        ctype = "application/x-mpegURL" if (".m3u8" in url.lower() or fmt == "hls") else "video/mp4"
        return {"parse": 0, "jx": 0, "url": url, "header": header, "format": ctype}

    def localProxy(self, *args):
        params = {}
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
        url = params.get("url") or params.get("u") or params.get("key") or ""
        if isinstance(url, list):
            url = url[0] if url else ""
        url = unquote(str(url or "")).strip()
        if not url.startswith("http"):
            return [404, "text/plain", ""]
        header = {"User-Agent": UA, "Referer": self.rawSite + "/", "Origin": self.rawSite, "Accept": "*/*"}
        try:
            if self.session is not None:
                r = self.session.get(url, headers=header, timeout=15)
            else:
                r = requests.get(url, headers=header, timeout=15)
            if r.status_code != 200:
                return [404, "text/plain", ""]
            ctype = r.headers.get("Content-Type") or "application/octet-stream"
            body = r.content
            if ".m3u8" in url.lower() or "mpegurl" in ctype.lower():
                try:
                    text = body.decode("utf-8", "ignore")
                    cleaned = self._clean_m3u8(text, url)
                    if cleaned:
                        body = cleaned.encode("utf-8")
                    ctype = "application/vnd.apple.mpegurl"
                except Exception:
                    pass
            return [200, ctype, body]
        except Exception:
            return [404, "text/plain", ""]


    def _is_ad_segment(self, uri, dur=0):
        u = str(uri or "").lower()
        if not u:
            return False
        if dur and dur <= 1.2:
            return True
        for w in ("/ad/", "/ads/", "/adv/", "/gg/", "advert", "preroll", "sponsor", "banner", "promo"):
            if w in u:
                return True
        return False

    def _clean_m3u8(self, text, m3u8_url):
        if not text:
            return text
        base = m3u8_url.rsplit("/", 1)[0] + "/"
        lines = text.splitlines()
        out = []
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if line.startswith("#EXTINF"):
                dur = 0.0
                try:
                    dur = float(line.split(":", 1)[1].split(",", 1)[0])
                except Exception:
                    dur = 0.0
                nxt = ""
                j = i + 1
                while j < len(lines) and lines[j].strip().startswith("#"):
                    j += 1
                if j < len(lines):
                    nxt = lines[j].strip()
                if nxt and self._is_ad_segment(nxt, dur):
                    i = j + 1
                    continue
                out.append(line)
                if j < len(lines):
                    u = nxt if nxt.startswith("http") else urljoin(base, nxt)
                    out.append(u)
                    i = j + 1
                    continue
                i += 1
                continue
            if line and not line.startswith("#"):
                if self._is_ad_segment(line, 0):
                    i += 1
                    continue
                out.append(line if line.startswith("http") else urljoin(base, line))
                i += 1
                continue
            out.append(line)
            i += 1
        if out and out[0].startswith("#EXTM3U"):
            pass
        return "\n".join(out) + "\n"
