# -*- coding: utf-8 -*-
# 飞快TV feikuai.in - TVBox / OK影视 Python Spider
import base64, html, json, re, time
from html.parser import HTMLParser
from urllib.parse import urljoin, quote, unquote
from urllib.request import Request, urlopen

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def init(self, extend=""): pass
        def destroy(self): pass
        def isVideoFormat(self, url): return False
        def manualVideoCheck(self): return False
        def action(self, action): return {}
        def localProxy(self, param): return [404, "text/plain", ""]

SITE = "https://feikuai.in"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(str(s or "")))).strip()

def absurl(u, base=SITE):
    u = html.unescape(str(u or "")).strip().replace("\\/", "/")
    if not u or u.startswith(("javascript:", "data:", "#")): return ""
    if u.startswith("//"): return "https:" + u
    return urljoin(base.rstrip("/") + "/", u)

class Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.images, self.iframes, self.media = [], [], [], []
        self.anchor, self.title_mode, self.title = None, False, ""
        self.meta = {}
        self.raw = {}
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self.anchor = {"href": a.get("href", ""), "title": a.get("title", ""), "text": "", "images": []}
        elif tag == "img":
            # Feikuai uses lazy loading: src may only be a tiny GIF placeholder.
            src = (a.get("data-original") or a.get("data-src") or
                   a.get("data-lazy-src") or a.get("data-echo") or
                   a.get("data-url") or a.get("data-ks-lazyload") or "")
            if not src and a.get("srcset"):
                src = a.get("srcset").split(",")[0].strip().split(" ")[0]
            if not src: src = a.get("src") or ""
            if src:
                item = (src, a.get("alt", ""), a.get("title", ""))
                self.images.append(item)
                if self.anchor is not None: self.anchor["images"].append(item)
        elif tag == "title": self.title_mode = True
        elif tag == "meta":
            k = a.get("property") or a.get("name") or ""
            if k: self.meta[k.lower()] = a.get("content", "")
        elif tag == "iframe":
            src = a.get("data-src") or a.get("src") or ""
            if src: self.iframes.append(src)
        elif tag in ("video", "source"):
            if a.get("src"): self.media.append(a["src"])
    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            self.links.append(self.anchor); self.anchor = None
        elif tag == "title": self.title_mode = False
    def handle_data(self, data):
        s = clean(data)
        if not s: return
        if self.title_mode: self.title += s
        if self.anchor is not None: self.anchor["text"] += (" " if self.anchor["text"] else "") + s

class Spider(BaseSpider):
    def __init__(self):
        self.host, self.cache, self.classes = SITE, {}, []
        self.timeout = 15
    def getName(self): return "飞快TV"
    def getDependence(self): return ""
    def init(self, extend=""):
        cfg = {}
        if isinstance(extend, dict): cfg = extend
        elif isinstance(extend, str) and extend.strip().startswith("{"):
            try: cfg = json.loads(extend)
            except Exception: pass
        self.host = str(cfg.get("site") or cfg.get("host") or SITE).rstrip("/")
        if not self.host.startswith("http"): self.host = "https://" + self.host
        self.cache, self.classes = {}, []
    def destroy(self): self.cache = {}
    def isVideoFormat(self, url):
        return any(x in str(url or "").lower() for x in (".m3u8", ".mp4", ".m4v", ".flv", ".mpd"))
    def manualVideoCheck(self): return False
    def action(self, action): return {}
    def _get(self, url, referer=None):
        url = absurl(url, self.host)
        if not url: return ""
        now = time.time()
        if url in self.cache and now-self.cache[url][0] < 15: return self.cache[url][1]
        headers = {"User-Agent": UA, "Referer": referer or self.host+"/", "Accept": "text/html,application/json,*/*"}
        try:
            req = Request(url, headers=headers)
            try:
                import ssl
                res = urlopen(req, timeout=self.timeout, context=ssl._create_unverified_context())
            except Exception: res = urlopen(req, timeout=self.timeout)
            raw = res.read()
            try: enc = res.headers.get_content_charset() or "utf-8"
            except Exception: enc = "utf-8"
            res.close()
            body = raw.decode(enc, "ignore")
            if len(self.cache) > 100: self.cache = {}
            self.cache[url] = (now, body)
            return body
        except Exception: return ""
    def _parse(self, url, referer=None):
        p = Parser()
        p.raw = self._get(url, referer)
        try: p.feed(p.raw)
        except Exception: pass
        return p
    def _classes(self):
        if self.classes: return self.classes
        p = self._parse(self.host+"/")
        out, seen = [{"type_id":"home","type_name":"推荐"}], set()
        for a in p.links:
            u = absurl(a["href"], self.host)
            m = re.search(r"/vodtype/(\d+)\.html", u)
            n = clean(a["text"] or a["title"])
            if m and n and m.group(1) not in seen:
                seen.add(m.group(1)); out.append({"type_id":m.group(1),"type_name":n[:18]})
        if len(out)==1:
            out += [{"type_id":"1","type_name":"电影"},{"type_id":"2","type_name":"剧集"},{"type_id":"3","type_name":"综艺"},{"type_id":"4","type_name":"动漫"}]
        self.classes = out
        return out
    def _cards(self, p, base):
        raw = getattr(p, "raw", "") or ""
        out, seen = [], set()

        def attr(tag, key):
            m = re.search(r"\b" + re.escape(key) + r"\s*=\s*(['\"])(.*?)\1", tag or "", re.I | re.S)
            return html.unescape(m.group(2)).strip() if m else ""

        def image_from(block):
            for im in re.finditer(r"(?is)<img\b[^>]*>", block or ""):
                tag = im.group(0)
                for key in ("data-original", "data-remote", "data-local", "data-src",
                            "data-lazy-src", "data-echo", "data-url", "src"):
                    value = attr(tag, key)
                    candidate = absurl(value, base)
                    if candidate and not re.search(
                        r"(?:placeholder|loading|blank|\.gif(?:[?#]|$))", candidate, re.I
                    ):
                        return candidate
            return ""

        def add(vid, tag, body):
            if not vid or vid in seen:
                return
            # Ignore hot-search/recommendation links; only actual poster cards.
            cls = attr(tag, "class").lower()
            if cls and not any(x in cls for x in ("poster-item", "module-item", "video-item", "vod-item", "stui-vodlist__item")):
                return
            title = attr(tag, "title")
            if not title:
                m = re.search(
                    r"""(?is)<[^>]+class=["'][^"']*(?:poster-item-title|card-item-title|item-title|module-item-title)[^"']*["'][^>]*>(.*?)</[^>]+>""",
                    body or ""
                )
                if m:
                    title = clean(m.group(1))
            if not title:
                m = re.search(r"""(?is)\balt=["']([^"']+)["']""", body or "")
                if m:
                    title = clean(m.group(1))
            if not title:
                title = clean(re.sub(r"(?is)<[^>]+>", " ", body or ""))[:100]
            title = clean(title)
            if not title or len(title) > 100:
                return
            pic = image_from(body)
            seen.add(vid)
            out.append({
                "vod_id": str(vid), "vod_name": title, "vod_pic": pic,
                "vod_remarks": "", "vod_year": "", "vod_area": "",
                "vod_actor": "", "vod_director": "", "vod_content": ""
            })

        # First parse normal poster anchors directly from raw HTML. This avoids
        # HTMLParser losing the rest of the document when the site emits broken markup.
        anchor_re = re.compile(
            r"""(?is)<a\b(?=[^>]*\bhref\s*=\s*["'][^"']*/voddetail/(\d+)\.html[^"']*["'])[^>]*>"""
        )
        for am in anchor_re.finditer(raw):
            vid = am.group(1)
            tag = am.group(0)
            close = re.search(r"(?is)</a\s*>", raw[am.end():])
            body_end = am.end() + close.start() if close else min(len(raw), am.end() + 8000)
            add(vid, tag, raw[am.end():body_end])

        # Fallback: locate detail URLs even if an anchor's opening tag is malformed.
        if not out and raw:
            for hm in re.finditer(r"""(?is)/voddetail/(\d+)\.html""", raw):
                vid = hm.group(1)
                if vid in seen:
                    continue
                left = max(0, raw.rfind("<a", 0, hm.start()))
                tag_end = raw.find(">", hm.start())
                if tag_end < 0:
                    continue
                tag = raw[left:tag_end + 1] if left < hm.start() else ""
                if not tag.lower().startswith("<a"):
                    continue
                close = re.search(r"(?is)</a\s*>", raw[tag_end + 1:])
                body_end = tag_end + 1 + close.start() if close else min(len(raw), tag_end + 8000)
                add(vid, tag, raw[tag_end + 1:body_end])

        # Last fallback for hosts whose HTMLParser did successfully collect links.
        for a in getattr(p, "links", []) or []:
            u = absurl(a.get("href", ""), base)
            m = re.search(r"/voddetail/(\d+)\.html", u, re.I)
            if not m or m.group(1) in seen:
                continue
            body = " ".join(str(x[0]) for x in (a.get("images") or []))
            title = a.get("title") or a.get("text") or ""
            pic = ""
            for src, alt, imgtitle in a.get("images") or []:
                candidate = absurl(src, base)
                if candidate and not re.search(r"(?:placeholder|loading|blank|\.gif(?:[?#]|$))", candidate, re.I):
                    pic = candidate
                    break
            name = clean(title)
            if name:
                seen.add(m.group(1))
                out.append({
                    "vod_id": m.group(1), "vod_name": name, "vod_pic": pic,
                    "vod_remarks": "", "vod_year": "", "vod_area": "",
                    "vod_actor": "", "vod_director": "", "vod_content": ""
                })
        return out
    def homeContent(self, filter):
        p = self._parse(self.host+"/")
        items = self._cards(p, self.host+"/")
        # Some edge responses return the shell without server-rendered cards.
        # Fall back to real category pages so the OK影视 home screen is not empty.
        if not items:
            seen = set()
            for tid in ("1", "2", "3", "4"):
                url = self.host + "/vodtype/%s.html" % tid
                found = self._cards(self._parse(url), url)
                for item in found:
                    if item.get("vod_id") not in seen:
                        seen.add(item.get("vod_id"))
                        items.append(item)
                if len(items) >= 48:
                    break
        return {"class":self._classes(),"list":items[:48],"filters":{}}
    def homeVideoContent(self): return {"list":self.homeContent(False).get("list",[])[:24]}
    def categoryContent(self, tid, pg, filter, extend):
        page, tid = max(1,int(pg or 1)), str(tid or "1")
        if tid=="home": return self.homeVideoContent()
        urls = [self.host+("/vodtype/%s.html"%tid if page==1 else "/vodtype/%s-%s.html"%(tid,page)), self.host+"/vodshow/%s--------%s---.html"%(tid,page)]
        items=[]
        for u in urls:
            items=self._cards(self._parse(u),u)
            if items: break
        return {"page":page,"pagecount":page+1 if items else page,"limit":30,"total":9999 if items else 0,"list":items}
    def searchContent(self, key, quick, pg="1"):
        key=str(key or "").strip()
        if not key: return {"list":[]}
        page=max(1,int(pg or 1)); q=quote(key,safe="")
        urls=[self.host+"/vodsearch/-------------.html?wd="+q, self.host+"/vodsearch/"+q+"----------.html"]
        items=[]
        for u in urls:
            items=self._cards(self._parse(u),u)
            if items: break
        return {"list":items,"page":page,"pagecount":page+1 if items else page,"limit":30,"total":9999 if items else 0}
    def detailContent(self, ids):
        if isinstance(ids,(str,int)): ids=[ids]
        out=[]
        for vid in list(ids or [])[:5]:
            detail=self.host+"/voddetail/%s.html"%str(vid)
            raw=self._get(detail); p=Parser()
            try: p.feed(raw)
            except Exception: pass
            title=clean(p.meta.get("og:title") or p.title)
            title=re.sub(r"\s*[-_|]\s*飞快TV.*$","",title).strip() or str(vid)
            pic = absurl(p.meta.get("og:image") or "", detail)
            if not pic:
                poster = re.search(r"(?is)module-info-poster.{0,6000}?<img\b([^>]*)>", raw)
                attrs = poster.group(1) if poster else ""
                for attr in ("data-original", "data-remote", "data-local", "data-src", "data-lazy-src", "src"):
                    pm = re.search(r"\b"+attr+r"""\s*=\s*["']([^"']+)["']""", attrs, re.I)
                    if pm:
                        candidate = absurl(pm.group(1), detail)
                        if candidate and not re.search(r"(?:placeholder|loading|blank|\.gif(?:[?#]|$))", candidate, re.I):
                            pic = candidate
                            break
            if not pic:
                for src, alt, title_attr in p.images:
                    candidate = absurl(src, detail)
                    if candidate and "/upload/vod/" in candidate and not re.search(r"\.gif(?:[?#]|$)", candidate, re.I):
                        pic = candidate
                        break
            desc=clean(p.meta.get("description") or p.meta.get("og:description") or "")
            links={}
            for a in p.links:
                u=absurl(a["href"],detail)
                if re.search(r"/vodplay/\d+-\d+-\d+\.html",u):
                    label=clean(a["text"] or a["title"]) or "播放"
                    links.setdefault(label,u)
            for m in re.finditer(r"""href\s*=\s*["']([^"']*/vodplay/\d+-\d+-\d+\.html[^"']*)["']""",raw,re.I):
                u=absurl(m.group(1),detail); links.setdefault("线路%d"%(len(links)+1),u)
            sources, urls=[],[]
            for label, playpage in links.items():
                body=self._get(playpage,detail)
                target=self._extract(body,playpage) or playpage
                sources.append(label.replace("$","_")); urls.append(label+"$"+target)
            if not urls:
                playpage=self.host+"/vodplay/%s-1-1.html"%str(vid)
                urls=["第1集$"+(self._extract(self._get(playpage,detail),playpage) or playpage)]
                sources=["默认"]
            out.append({"vod_id":str(vid),"vod_name":title,"vod_pic":pic,"vod_remarks":"","vod_content":desc or "来源：飞快TV","vod_play_from":"$$$".join(sources),"vod_play_url":"$$$".join(urls)})
        return {"list":out}
    def _extract(self, body, referer):
        if not body: return ""
        p=Parser()
        try: p.feed(body)
        except Exception: pass
        for src in p.media:
            u=absurl(src,referer)
            if u: return u
        patterns=[r"(?:player_aaaa|player_data|player_data_1)\s*=\s*({.*?})\s*;",r"""(?:var\s+)?player\s*=\s*({.*?})\s*;"""]
        for pat in patterns:
            m=re.search(pat,body,re.S)
            if not m: continue
            try: data=json.loads(m.group(1).replace("\\/","/").replace("&quot;",'"'))
            except Exception: continue
            if not isinstance(data,dict): continue
            value=str(data.get("url") or data.get("src") or data.get("link") or "").strip()
            enc=int(data.get("encrypt") or 0)
            if value and enc in (1,2):
                try:
                    value=base64.b64decode(unquote(value)).decode("utf-8","ignore")
                    if enc==2: value=unquote(value)
                except Exception: pass
            if value: return absurl(value,referer)
        m=re.search(r"""https?://[^"'\s<>]+?\.(?:m3u8|mp4|flv|mpd)(?:\?[^"'\s<>]*)?""",body,re.I)
        if m: return m.group(0).replace("\\/","/")
        if p.iframes: return absurl(p.iframes[0],referer)
        return ""
