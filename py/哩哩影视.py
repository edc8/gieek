# -*- coding: utf-8 -*-
# 9tvs.com 哩哩影视 - TVBox / OK影视 Python Spider
# MacCMS-style HTML scraper; no third-party dependencies.
import base64
import html
import json
import re
import time
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlparse, parse_qs, unquote
from urllib.request import Request, urlopen

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def init(self, extend=""): pass
        def destroy(self): pass
        def isVideoFormat(self, url): return False
        def manualVideoCheck(self): return False
        def action(self, action): return {}
        def localProxy(self, param): return [404, "text/plain", ""]

SITE = "https://www.9tvs.com"
UA = "Mozilla/5.0 (Linux; Android 13; TVBox) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
HEADERS = {
    "User-Agent": UA,
    "Referer": SITE + "/",
    "Accept": "text/html,application/json,application/xhtml+xml,*/*",
    "Accept-Language": "zh-CN,zh;q=0.9",
}

def clean(v):
    v = html.unescape(str(v or ""))
    v = re.sub(r"<[^>]+>", " ", v)
    return re.sub(r"\s+", " ", v).strip()

def absurl(u, base=SITE):
    u = html.unescape(str(u or "")).strip()
    if not u or u.startswith(("javascript:", "data:")):
        return ""
    if u.startswith("//"):
        return "https:" + u
    return urljoin(base.rstrip("/") + "/", u)

class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.images = []
        self._a = None
        self._title = False
        self.title = ""
        self.texts = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self._a = {"href": a.get("href", ""), "title": a.get("title", ""), "text": ""}
        elif tag == "img":
            src = a.get("data-original") or a.get("data-src") or a.get("src") or ""
            if src:
                self.images.append((src, a.get("alt", ""), a.get("title", "")))
        elif tag == "title":
            self._title = True
    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            self.links.append(self._a)
            self._a = None
        elif tag == "title":
            self._title = False
    def handle_data(self, data):
        s = clean(data)
        if not s:
            return
        self.texts.append(s)
        if self._title:
            self.title += s
        if self._a is not None:
            self._a["text"] += (" " if self._a["text"] else "") + s

class Spider(_BaseSpider):
    def __init__(self):
        self.host = SITE
        self.timeout = 12
        self.cache = {}
        self.classes = []

    def getName(self):
        return "哩哩影视"

    def getDependence(self):
        return ""

    def init(self, extend=""):
        cfg = {}
        if isinstance(extend, dict):
            cfg = extend
        elif isinstance(extend, str) and extend.strip().startswith("{"):
            try: cfg = json.loads(extend)
            except Exception: cfg = {}
        host = str(cfg.get("site") or cfg.get("host") or SITE).strip().rstrip("/")
        if not host.startswith("http"):
            host = "https://" + host
        self.host = host
        self.cache = {}
        self.classes = []
        return None

    def destroy(self):
        self.cache = {}
        return None

    def isVideoFormat(self, url):
        # OK影视用此方法区分媒体直链与普通网页，不能把所有 http(s) 页面判为视频。
        u = str(url or "").strip().lower()
        return bool(re.search(r"\.(?:m3u8|mp4|m4v|flv|mpd|ts)(?:[?#]|$)", u))

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {}

    def _get(self, url, referer=None):
        url = absurl(url, self.host)
        now = time.time()
        hit = self.cache.get(url)
        if hit and now - hit[0] < 20:
            return hit[1]
        headers = dict(HEADERS)
        headers["Referer"] = referer or self.host + "/"
        try:
            req = Request(url, headers=headers)
            try:
                import ssl
                ctx = ssl._create_unverified_context()
                resp = urlopen(req, timeout=self.timeout, context=ctx)
            except Exception:
                resp = urlopen(req, timeout=self.timeout)
            raw = resp.read()
            enc = ""
            try: enc = resp.headers.get_content_charset() or ""
            except Exception: pass
            try: resp.close()
            except Exception: pass
            text = raw.decode(enc or "utf-8", "ignore")
            if len(self.cache) > 120:
                self.cache = {}
            self.cache[url] = (now, text)
            return text
        except Exception:
            return ""

    def _parse(self, url):
        p = _PageParser()
        try: p.feed(self._get(url))
        except Exception: pass
        return p

    def _classes(self):
        if self.classes:
            return self.classes
        # 不再把“推荐”作为普通分类输出：客户端首页已自带推荐入口，避免重复显示。
        out = []
        page = self._parse(self.host + "/")
        seen = set()
        for a in page.links:
            href = absurl(a.get("href"), self.host)
            m = re.search(r"/(?:index\.php/)?vod/(?:type|show)/id/(\d+)", href)
            name = clean(a.get("text") or a.get("title"))
            if m and name and m.group(1) not in seen:
                seen.add(m.group(1))
                out.append({"type_id": m.group(1), "type_name": name[:20]})
        # Keep all known top-level sections available even when the menu is
        # rendered by JavaScript or its links use a non-standard URL.
        # The live site uses MacCMS type IDs 1-4 for the four main
        # sections. Short drama is a show filter (show/id/23), not type 5.
        # Netflix is a homepage collection without a verified standalone
        # category URL, so do not publish a fabricated tid for it.
        known = [
            ("1", "电影"), ("2", "连续剧"), ("3", "综艺"),
            ("4", "动漫"), ("23", "短剧"),
        ]
        names = {str(x.get("type_name", "")).replace(" ", "") for x in out}
        ids = {str(x.get("type_id", "")) for x in out}
        for tid, name in known:
            if tid not in ids and name.replace(" ", "") not in names:
                out.append({"type_id": tid, "type_name": name})
        self.classes = out
        return out

    def _cards(self, page, base):
        result, seen = [], set()
        for a in page.links:
            href = absurl(a.get("href"), base)
            m = re.search(r"/(?:index\.php/)?vod/detail/id/(\d+)", href)
            if not m or m.group(1) in seen:
                continue
            name = clean(a.get("title") or a.get("text"))
            if not name:
                continue
            seen.add(m.group(1))
            pic = ""
            # Match an image whose URL or alt/title is associated with the card.
            for src, alt, title in page.images:
                if name in (alt or "") or name in (title or ""):
                    pic = absurl(src, base)
                    break
            result.append({
                "vod_id": m.group(1), "vod_name": name,
                "vod_pic": pic, "vod_remarks": "",
                "vod_year": "", "vod_area": "", "vod_actor": "",
                "vod_director": "", "vod_content": "", "vod_tag": ""
            })
        return result

    def homeContent(self, filter):
        url = self.host + "/"
        page = self._parse(url)
        return {"class": self._classes(), "list": self._cards(page, url), "filters": {}}

    def homeVideoContent(self):
        return {"list": self.homeContent(False).get("list", [])[:20]}

    def categoryContent(self, tid, pg, filter, extend):
        page_no = max(1, int(pg or 1))
        tid = str(tid or "1")
        if tid == "home":
            return self.homeVideoContent()
        # Short drama is a show page (id=23). Trying type/23 first can
        # return unrelated recommended cards and suppress the correct fallback.
        routes = (
            ["/index.php/vod/show/id/%s/page/%s.html" % (tid, page_no),
             "/index.php/vod/show/id/%s.html" % tid]
            if tid == "23" else
            ["/index.php/vod/type/id/%s/page/%s.html" % (tid, page_no),
             "/index.php/vod/show/id/%s/page/%s.html" % (tid, page_no)]
        )
        items = []
        for route in routes:
            url = self.host + route
            page = self._parse(url)
            items = self._cards(page, url)
            if items:
                break
        return {"page": page_no, "pagecount": page_no + 1 if items else page_no,
                "limit": 30, "total": 9999 if items else 0, "list": items}

    def searchContent(self, key, quick, pg="1"):
        key = str(key or "").strip()
        if not key:
            return {"list": []}
        page_no = max(1, int(pg or 1))
        url = self.host + "/index.php/vod/search.html?" + urlencode({"wd": key, "page": page_no})
        page = self._parse(url)
        items = self._cards(page, url)
        if not items:
            url = self.host + "/index.php/vod/search/wd/%s/page/%s.html" % (urlencode({"x": key})[2:], page_no)
            page = self._parse(url)
            items = self._cards(page, url)
        return {"list": items, "page": page_no, "pagecount": page_no + 1 if items else page_no,
                "limit": 30, "total": 9999 if items else 0}

    def detailContent(self, ids):
        """Build one playlist per real MacCMS source (sid), not one per episode."""
        if isinstance(ids, (str, int)):
            ids = [ids]
        out = []
        for vid in list(ids or [])[:5]:
            url = self.host + "/index.php/vod/detail/id/%s.html" % str(vid)
            raw = self._get(url)
            page = _PageParser()
            try:
                page.feed(raw)
            except Exception:
                pass

            title = page.title.replace(" - 哩哩影视 - 影视在线观看", "").strip()
            if not title:
                title = str(vid)

            # MacCMS episode links encode both source (sid) and episode (nid).
            # Group by sid and preserve every distinct nid in the site's order.
            groups = {}
            play_re = re.compile(
                r"/(?:index\.php/)?vod/play/id/(\d+)/sid/(\d+)(?:/nid/(\d+))?(?:\.html)?",
                re.I
            )
            for a in page.links:
                href = absurl(a.get("href"), url)
                match = play_re.search(urlparse(href).path)
                if not match:
                    continue
                item_id, sid, nid = match.groups()
                if item_id != str(vid):
                    continue
                nid = nid or "1"
                label = clean(a.get("text") or a.get("title")) or ("第%s集" % nid)
                bucket = groups.setdefault(sid, {"episodes": [], "seen": set()})
                if nid in bucket["seen"]:
                    continue
                bucket["seen"].add(nid)
                bucket["episodes"].append((label, href))

            # Some templates place player links only in raw HTML attributes.
            if not groups and raw:
                for match in re.finditer(
                    r"""href=["']([^"']*/(?:index\.php/)?vod/play/id/\d+/sid/\d+/nid/\d+(?:\.html)?[^"']*)["'][^>]*>(.*?)</a>""",
                    raw, re.I | re.S
                ):
                    href = absurl(match.group(1), url)
                    parsed = play_re.search(urlparse(href).path)
                    if not parsed or parsed.group(1) != str(vid):
                        continue
                    _, sid, nid = parsed.groups()
                    nid = nid or "1"
                    bucket = groups.setdefault(sid, {"episodes": [], "seen": set()})
                    if nid not in bucket["seen"]:
                        bucket["seen"].add(nid)
                        bucket["episodes"].append((clean(match.group(2)) or ("第%s集" % nid), href))

            froms, urls = [], []
            for sid, bucket in groups.items():
                # The detail page may expose only the source tab, while its
                # episode anchors are rendered on the source's own play page.
                # Fetch nid=1 once per sid and merge every episode link found.
                first_url = self.host + "/index.php/vod/play/id/%s/sid/%s/nid/1.html" % (vid, sid)
                play_page = self._get(first_url, referer=url)
                if play_page:
                    pp = _PageParser()
                    try:
                        pp.feed(play_page)
                    except Exception:
                        pass
                    for a in pp.links:
                        href = absurl(a.get("href"), first_url)
                        match = play_re.search(urlparse(href).path)
                        if not match or match.group(1) != str(vid) or match.group(2) != sid:
                            continue
                        nid = match.group(3) or "1"
                        label = clean(a.get("text") or a.get("title")) or ("第%s集" % nid)
                        if nid not in bucket["seen"]:
                            bucket["seen"].add(nid)
                            bucket["episodes"].append((label, href))

                episodes = bucket["episodes"]
                if not episodes:
                    continue

                # The playback page title usually exposes the actual source name.
                source_name = ""
                if play_page:
                    pp = _PageParser()
                    try:
                        pp.feed(play_page)
                    except Exception:
                        pass
                    mtitle = clean(pp.title)
                    m = re.search(r"在线播放.*?-\s*(.+?)\s*-\s*哩哩影视", mtitle)
                    if m:
                        source_name = clean(m.group(1))
                if not source_name:
                    source_name = "线路" + str(sid)

                # Keep the site play route for each episode. playerContent resolves
                # that route at playback time, avoiding hundreds of slow requests
                # during detail loading and preserving multi-episode series.
                ep_items = []
                for ep_name, ep_url in episodes:
                    ep_name = ep_name.replace("$", "_").replace("#", "_")
                    ep_items.append(ep_name + "$" + ep_url)
                froms.append(source_name.replace("$", "_").replace("#", "_"))
                urls.append("#".join(ep_items))

            # Fallback for detail templates that expose a single play entry only.
            if not urls:
                fallback = self.host + "/index.php/vod/play/id/%s/sid/2/nid/1.html" % str(vid)
                body = self._get(fallback, referer=url)
                pp = _PageParser()
                try:
                    pp.feed(body)
                except Exception:
                    pass
                source_name = "默认线路"
                m = re.search(r"在线播放.*?-\s*(.+?)\s*-\s*哩哩影视", clean(pp.title))
                if m:
                    source_name = clean(m.group(1))
                froms.append(source_name)
                urls.append("第1集$" + fallback)

            pic = ""
            for src, alt, image_title in page.images:
                if src:
                    pic = absurl(src, url)
                    break
            vod = {
                "vod_id": str(vid), "vod_name": title, "vod_pic": pic,
                "vod_remarks": "", "vod_content": "来源：哩哩影视",
                "vod_play_from": "$$$".join(froms),
                "vod_play_url": "$$$".join(urls)
            }
            out.append(vod)
        return {"list": out}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        """
        OK影视播放入口：
        1. 已经是 m3u8/mp4 等媒体直链时直接播放；
        2. 如果传入的是站内播放器页，继续解析页面中的真实媒体地址；
        3. 如果仍是第三方解析页，交给 OK影视解析器处理，绝不把网页伪装成直链。
        """
        play_url = str(id or "").strip()
        empty = {"parse": 1, "jx": 0, "url": "", "header": {}}
        if not play_url:
            return empty

        if not re.match(r"^https?://", play_url, re.I):
            play_url = absurl(play_url, self.host)
        if not play_url:
            return empty

        def is_media(url):
            value = str(url or "").strip()
            return bool(re.search(
                r"\.(?:m3u8|mp4|m4v|flv|mpd)(?:[?#]|$)",
                value, re.I
            ))

        media_url = play_url
        referer = self.host.rstrip("/") + "/"

        # 传入的不是媒体直链时，尝试在播放器网页中提取真实地址。
        if not is_media(play_url):
            page = self._get(play_url, referer=referer)
            if page:
                resolved = self._extract_player(page, play_url)
                if resolved and is_media(resolved):
                    media_url = resolved
                    referer = play_url
                else:
                    # 保留播放器页面给 OK影视解析，不错误标记为直播放地址。
                    return {
                        "parse": 1,
                        "jx": 0,
                        "url": play_url,
                        "header": {
                            "User-Agent": UA,
                            "Referer": referer,
                        },
                    }
            else:
                # 页面暂时无法抓取时仍交由壳端解析，不返回空结果。
                return {
                    "parse": 1,
                    "jx": 0,
                    "url": play_url,
                    "header": {
                        "User-Agent": UA,
                        "Referer": referer,
                    },
                }

        headers = {
            "User-Agent": UA,
            "Referer": referer,
        }
        if is_media(media_url):
            lower = media_url.lower()
            fmt = "application/x-mpegURL" if ".m3u8" in lower else (
                "application/dash+xml" if ".mpd" in lower else "video/mp4"
            )
            return {
                "parse": 0,
                "jx": 0,
                "url": media_url,
                "header": headers,
                "format": fmt,
            }

        return {
            "parse": 1,
            "jx": 0,
            "url": play_url,
            "header": headers,
        }

    def _extract_player(self, page, referer, depth=0, visited=None):
        """Resolve the site's player page into a real media URL."""
        if not page or depth > 3:
            return ""
        if visited is None:
            visited = set()
        current = absurl(referer, self.host)
        if current in visited:
            return ""
        visited.add(current)

        media_re = re.compile(r"\.(?:m3u8|mp4|m4v|flv|mpd)(?:[?#]|$)", re.I)

        def normalize(value):
            value = html.unescape(str(value or "")).strip()
            value = value.replace("\\/", "/").replace("\\\\/", "/").replace("&amp;", "&")
            if value.startswith("//"):
                value = "https:" + value
            return absurl(value, referer) if value else ""

        # Direct HTML5 source tags and URLs embedded in scripts.
        patterns = (
            r"""<source[^>]+(?:src|data-src)=["']([^"']+)["']""",
            r"""<video[^>]+(?:src|data-src)=["']([^"']+)["']""",
            r"""["'](?:url|file|src)["']\s*[:=]\s*["']([^"']+)["']""",
            r"""(?:url|file|src)\s*[:=]\s*["']([^"']+)["']""",
            r"""(https?:\\?/\\?/[^"'\s<>]+)"""
        )
        candidates = []
        for pattern in patterns:
            for m in re.finditer(pattern, page, re.I | re.S):
                value = normalize(m.group(1))
                if value and value not in candidates:
                    candidates.append(value)
        for value in candidates:
            if media_re.search(value):
                return value

        # Decode MacCMS player objects. Their URL may be another parser page,
        # so follow it rather than discarding it merely because it lacks .m3u8.
        object_patterns = (
            r"""(?:var\s+)?player_aaaa\s*=\s*({.*?})\s*;?""",
            r"""(?:var\s+)?player_data\s*=\s*({.*?})\s*;?""",
            r"""(?:var\s+)?player\s*=\s*({.*?})\s*;?"""
        )
        for pattern in object_patterns:
            for m in re.finditer(pattern, page, re.I | re.S):
                raw = m.group(1).replace("\\/", "/").replace("&quot;", '"')
                try:
                    data = json.loads(raw)
                except Exception:
                    continue
                if not isinstance(data, dict):
                    continue
                value = str(data.get("url") or data.get("link") or data.get("file") or "").strip()
                try:
                    enc = int(data.get("encrypt") or 0)
                except Exception:
                    enc = 0
                if value and enc in (1, 2):
                    try:
                        value = base64.b64decode(unquote(value) + "===").decode("utf-8", "ignore")
                        if enc == 2:
                            value = unquote(value)
                    except Exception:
                        pass
                value = normalize(value)
                if not value:
                    continue
                if media_re.search(value):
                    return value
                if value.startswith(("http://", "https://")) and value not in visited:
                    nested = self._get(value, referer=referer)
                    found = self._extract_player(nested, value, depth + 1, visited)
                    if found:
                        return found

        # Follow iframes, including lazy-loaded variants.
        iframe_patterns = (
            r"""<iframe[^>]+(?:src|data-src)=["']([^"']+)["']""",
            r"""(?:iframe|player_url)\s*[:=]\s*["']([^"']+)["']"""
        )
        for pattern in iframe_patterns:
            for m in re.finditer(pattern, page, re.I | re.S):
                iframe = normalize(m.group(1))
                if iframe and iframe.startswith(("http://", "https://")) and iframe not in visited:
                    nested = self._get(iframe, referer=referer)
                    found = self._extract_player(nested, iframe, depth + 1, visited)
                    if found:
                        return found

        return ""
