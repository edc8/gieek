#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""搜剧AI / Souju AI - FongMi/CatVod Python Spider (best-effort adaptive edition)

目标入口: https://ai.souju11.com/s?i=AI4A47D33A9C
说明: 搜剧AI 当前是前端应用，运行构建环境无法直连站点验证其私有接口。
本源不伪造 API：优先提取服务端渲染/JSON-LD/常见 hydration 数据，其次解析页面
脚本、链接和播放器配置；如果站点改为纯 JS 接口且无可见数据，会返回明确空结果。

FongMi 约定：from base.spider import Spider；网络优先 self.net；业务方法返回 dict/list。
"""
import json
import re
import html as html_lib
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, urlencode, parse_qs, urlunparse

from base.spider import Spider as BaseSpider

BASE = "https://ai.souju11.com"
ENTRY = "/s?i=AI4A47D33A9C"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
MEDIA_RE = re.compile(r"https?://[^\s\"'<>\\]+?\.(?:m3u8|mp4|mpd|flv|mp3)(?:\?[^\s\"'<>\\]*)?", re.I)

class Node:
    __slots__ = ("tag", "attrs", "children", "parts", "parent")
    def __init__(self, tag="", attrs=None, parent=None):
        self.tag, self.attrs = tag, dict(attrs or [])
        self.children, self.parts, self.parent = [], [], parent
    def text(self):
        return " ".join([x for x in self.parts + [c.text() for c in self.children] if x]).strip()
    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

class Tree(HTMLParser):
    VOID = {"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}
    def __init__(self, source=""):
        super().__init__(convert_charrefs=True)
        self.root, self.stack = Node("root"), []
        self.stack = [self.root]
        try: self.feed(source or "")
        except Exception: pass
    def handle_starttag(self, tag, attrs):
        n = Node(tag.lower(), attrs, self.stack[-1]); self.stack[-1].children.append(n)
        if tag.lower() not in self.VOID: self.stack.append(n)
    def handle_startendtag(self, tag, attrs): self.stack[-1].children.append(Node(tag.lower(), attrs, self.stack[-1]))
    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, 0, -1):
            if self.stack[i].tag == tag.lower(): del self.stack[i:]; break
    def handle_data(self, data):
        s = re.sub(r"\s+", " ", data or "").strip()
        if s: self.stack[-1].parts.append(s)

def clean(v):
    if v is None: return ""
    if isinstance(v, (dict,list)): return ""
    return re.sub(r"\s+", " ", html_lib.unescape(str(v))).strip()

def first(d, keys, default=""):
    if not isinstance(d, dict): return default
    for k in keys:
        v = d.get(k)
        if v not in (None, "", [], {}): return v
    return default

class Spider(BaseSpider):
    def init(self, extend=""):
        self.base, self.entry, self.cookie = BASE, ENTRY, ""
        self.timeout, self._last_error = 18000, ""
        cfg = {}
        try:
            if isinstance(extend, dict): cfg = extend
            elif isinstance(extend, str) and extend.strip().startswith("{"): cfg = json.loads(extend)
            elif isinstance(extend, str) and extend.strip().startswith(("http://", "https://")):
                cfg = {"url": extend.strip()}
        except Exception: cfg = {}
        if isinstance(cfg, dict):
            self.base = str(cfg.get("site") or cfg.get("url") or cfg.get("host") or BASE).rstrip("/")
            self.entry = str(cfg.get("entry") or ENTRY)
            self.cookie = str(cfg.get("cookie") or "")
            try: self.timeout = int(cfg.get("timeout") or self.timeout)
            except Exception: pass
        self.headers = {"User-Agent": UA, "Referer": self.base + "/", "Accept": "text/html,application/json, text/plain,*/*", "Accept-Language": "zh-CN,zh;q=0.9"}
        if self.cookie: self.headers["Cookie"] = self.cookie
        self._script_cache = []

    def _request(self, url, headers=None):
        h = dict(self.headers); h.update(headers or {})
        net = getattr(self, "net", None)
        if net is not None:
            try:
                r = net.req(url, {"headers": h, "timeout": self.timeout})
                if isinstance(r, dict):
                    status = r.get("status_code", r.get("status", 200))
                    body = first(r, ["content", "text", "body"], "")
                else:
                    status, body = getattr(r, "status_code", 200), getattr(r, "text", "")
                if int(status or 0) >= 400:
                    self._last_error = "HTTP %s" % status; return ""
                if isinstance(body, bytes): body = body.decode("utf-8", "replace")
                return str(body or "")
            except Exception as e: self._last_error = str(e)
        # Host environments occasionally expose only standard Python networking.
        try:
            from urllib.request import Request, urlopen
            req = Request(url, headers=h)
            with urlopen(req, timeout=max(4, self.timeout/1000.0)) as resp:
                return resp.read().decode("utf-8-sig", "replace")
        except Exception as e:
            self._last_error = str(e)
            try: self.log("[搜剧AI] 请求失败: %s" % self._last_error)
            except Exception: pass
            return ""

    def _get_json(self, url, headers=None):
        raw = self._request(url, headers)
        if not raw: return None
        try: return json.loads(raw)
        except Exception:
            m = re.search(r"(?:^|\n)\s*\{.*\}\s*$", raw, re.S)
            if m:
                try: return json.loads(m.group(0))
                except Exception: pass
        return None

    def _abs(self, value):
        value = clean(value)
        if not value or value.startswith(("javascript:", "data:", "#", "mailto:")): return ""
        if value.startswith("//"): return "https:" + value
        return urljoin(self.base + "/", value)

    def _entry_url(self, query=None, page=1):
        p = parse_qs(urlparse(self.entry).query, keep_blank_values=True)
        if query is not None:
            # Keep original invite/source token; add common search parameter names.
            p.update({"q": [query], "wd": [query], "keyword": [query], "page": [str(page)]})
        elif page and int(page) > 1: p["page"] = [str(page)]
        q = urlencode([(k, v) for k, vals in p.items() for v in vals])
        return urlunparse(urlparse(self.base + self.entry)._replace(query=q))

    def _scripts(self, tree, source):
        out = []
        if tree:
            for n in tree.root.walk():
                if n.tag == "script":
                    src = n.attrs.get("src")
                    if src:
                        u = self._abs(src)
                        if u and u not in out: out.append(u)
        # Inline script text is kept as part of source; external script resources are cached.
        for u in out[:18]:
            if u not in self._script_cache:
                js = self._request(u, {"Referer": self.base + "/"})
                if js: self._script_cache.append(js[:1500000])
        return out

    def _walk_json(self, obj):
        if isinstance(obj, dict):
            yield obj
            for v in obj.values(): yield from self._walk_json(v)
        elif isinstance(obj, list):
            for v in obj: yield from self._walk_json(v)

    def _json_objects(self, source):
        vals = []
        # JSON-LD and common SPA hydration globals.
        for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', source, re.I|re.S):
            try: vals.append(json.loads(html_lib.unescape(m.group(1))))
            except Exception: pass
        for pat in (r'__NEXT_DATA__\s*"?\s*>\s*(\{.*?\})\s*</script>', r'__NUXT__\s*=\s*(\{.*?\})\s*;', r'__INITIAL_STATE__\s*=\s*(\{.*?\})\s*;'):
            for m in re.finditer(pat, source, re.I|re.S):
                try: vals.append(json.loads(html_lib.unescape(m.group(1))))
                except Exception: pass
        # Balanced JSON extraction for common embedded state assignment.
        for m in re.finditer(r'(?:window\.)?(?:__INITIAL_STATE__|__APP_STATE__|__DATA__|INITIAL_STATE)\s*=\s*', source):
            start = source.find('{', m.end())
            if start < 0: continue
            depth, quote, esc = 0, None, False
            for i in range(start, min(len(source), start+2000000)):
                c = source[i]
                if quote:
                    if esc: esc=False
                    elif c=='\\': esc=True
                    elif c==quote: quote=None
                elif c in ('"', "'"): quote=c
                elif c=='{': depth+=1
                elif c=='}':
                    depth-=1
                    if depth==0:
                        try: vals.append(json.loads(source[start:i+1]))
                        except Exception: pass
                        break
        return vals

    def _normal_item(self, d):
        if not isinstance(d, dict): return None
        name = clean(first(d, ["vod_name","name","title","videoName","movieName","showName","text"]))
        if not name or len(name)>150: return None
        pic = first(d, ["vod_pic","pic","cover","poster","image","thumb","thumbnail","coverUrl","posterUrl"], "")
        if isinstance(pic, dict): pic = first(pic,["url","src"],"")
        vid = first(d, ["vod_id","id","videoId","movieId","detailId","url","href","link","path"], "")
        if isinstance(vid, (dict,list)): vid = ""
        remarks = clean(first(d,["vod_remarks","remarks","updateInfo","episode","year","desc","subtitle"],""))
        if isinstance(vid, str) and vid and not vid.startswith(("http://","https://","/")) and not re.match(r"^[\w.-]+$",vid): vid=""
        return {"vod_id": self._abs(vid) if str(vid).startswith("/") else (str(vid) if str(vid).startswith("http") else str(vid or name)), "vod_name":name,"vod_pic":self._abs(pic) if pic else "","vod_remarks":remarks}

    def _items_from_data(self, data):
        out, seen = [], set()
        for obj in self._walk_json(data):
            # A likely video object should have a title/name and poster or id.
            item = self._normal_item(obj)
            if item and (item["vod_pic"] or item["vod_id"] != item["vod_name"]):
                k=(item["vod_name"],item["vod_id"])
                if k not in seen: seen.add(k); out.append(item)
        return out

    def _html_items(self, tree):
        out, seen = [], set()
        if not tree: return out
        for a in [n for n in tree.root.walk() if n.tag=="a" and n.attrs.get("href")]:
            href=self._abs(a.attrs.get("href")); title=clean(a.attrs.get("title") or a.text())
            if not href or not title or len(title)>100 or urlparse(href).netloc!=urlparse(self.base).netloc: continue
            img=""
            for n in a.walk():
                if n.tag=="img":
                    img=self._abs(first(n.attrs,["data-src","data-original","data-lazy-src","src"],"")); break
                st=n.attrs.get("style","")
                m=re.search(r"url\(['\"]?(.*?)['\"]?\)",st,re.I)
                if m: img=self._abs(m.group(1)); break
            if not img and not re.search(r"/(?:detail|movie|video|subject|vod)/|\.html",href,re.I): continue
            if href not in seen:
                seen.add(href); out.append({"vod_id":href,"vod_name":title,"vod_pic":img,"vod_remarks":clean(a.parent.text() if a.parent else "")[:80]})
        return out

    def _fetch_page(self, url):
        raw=self._request(url)
        tree=Tree(raw) if raw else None
        self._scripts(tree,raw)
        return tree,raw

    def _discover_items(self, raw, tree):
        items=[]
        for data in self._json_objects(raw): items.extend(self._items_from_data(data))
        for js in self._script_cache:
            for data in self._json_objects(js): items.extend(self._items_from_data(data))
        if not items: items=self._html_items(tree)
        # stable de-duplication
        out=[]; seen=set()
        for x in items:
            k=(x.get("vod_name"),x.get("vod_id"))
            if k not in seen: seen.add(k); out.append(x)
            if len(out)>=80: break
        return out

    def _classes(self, tree):
        # Search-oriented service: avoid fabricating genre/category links.
        names=[("search","影视搜索"),("movie","电影"),("tv","电视剧"),("anime","动漫"),("variety","综艺")]
        found=[]
        if tree:
            for a in [n for n in tree.root.walk() if n.tag=="a" and n.attrs.get("href")]:
                label=clean(a.text() or a.attrs.get("title")); href=self._abs(a.attrs.get("href"))
                if label and href and len(label)<=12 and any(k in label for k in ("电影","电视剧","动漫","综艺","短剧")):
                    if not any(x["type_name"]==label for x in found): found.append({"type_id":href,"type_name":label})
        return found or [{"type_id":"search","type_name":"影视搜索"}]

    def homeContent(self, filter):
        tree,raw=self._fetch_page(self.base + "/")
        if not raw: tree,raw=self._fetch_page(self._entry_url())
        return {"class":self._classes(tree),"filters":{}}

    def homeVideoContent(self):
        tree,raw=self._fetch_page(self.base + "/")
        if not raw: tree,raw=self._fetch_page(self._entry_url())
        return {"list":self._discover_items(raw,tree)[:30]}

    def categoryContent(self, tid, pg, filter, extend):
        page=max(1,int(pg or 1)); target=str(tid or "search")
        if target.startswith("http"):
            url=target
            p=parse_qs(urlparse(url).query,keep_blank_values=True); p["page"]=[str(page)]
            url=urlunparse(urlparse(url)._replace(query=urlencode([(k,v) for k,vs in p.items() for v in vs])))
        else: url=self._entry_url(page=page)
        tree,raw=self._fetch_page(url)
        items=self._discover_items(raw,tree)
        return {"list":items,"page":page,"pagecount":page+(1 if len(items)>=20 else 0),"limit":20,"total":len(items)}

    def searchContent(self, key, quick, pg="1"):
        key=clean(key); page=max(1,int(pg or 1))
        if not key: return {"list":[],"page":page,"pagecount":1,"limit":20,"total":0}
        # Preserve source token and submit common search query names. The page parser
        # extracts any server-rendered/hydrated results without assuming a private API.
        attempts=[]
        for param in ("q","wd","keyword","search","query","s"):
            p=parse_qs(urlparse(self.entry).query,keep_blank_values=True); p[param]=[key]; p["page"]=[str(page)]
            attempts.append(urlunparse(urlparse(self.base+self.entry)._replace(query=urlencode([(k,v) for k,vs in p.items() for v in vs]))))
        merged=[]
        for url in attempts:
            tree,raw=self._fetch_page(url)
            got=self._discover_items(raw,tree)
            if got:
                merged.extend(got); break
        seen=set(); items=[]
        for x in merged:
            k=(x["vod_name"],x["vod_id"])
            if k not in seen: seen.add(k); items.append(x)
        return {"list":items,"page":page,"pagecount":page+(1 if len(items)>=20 else 0),"limit":20,"total":len(items)}

    def _detail_from_page(self, url):
        tree,raw=self._fetch_page(url)
        if not raw: return None
        title=""
        if tree:
            for n in tree.root.walk():
                if n.tag in ("h1","h2") and n.text() and len(n.text())<120: title=n.text(); break
        if not title:
            m=re.search(r"<title[^>]*>(.*?)</title>",raw,re.I|re.S); title=clean(re.sub(r"<.*?>","",m.group(1))) if m else ""
        pic=""
        if tree:
            for n in tree.root.walk():
                if n.tag=="img":
                    pic=self._abs(first(n.attrs,["data-src","data-original","src"],""))
                    if pic: break
        text=clean(tree.root.text() if tree else "")[:1500]
        sources={}
        if tree:
            for a in [n for n in tree.root.walk() if n.tag=="a" and n.attrs.get("href")]:
                href=self._abs(a.attrs.get("href")); label=clean(a.text() or a.attrs.get("title") or "播放")
                if href and (re.search(r"/(?:play|player|watch)/",urlparse(href).path,re.I) or re.search(r"\.m3u8?(?:$|\?)|\.mp4(?:$|\?)",href,re.I)):
                    sources.setdefault("搜剧AI",[]).append((label,href))
        # Player URLs embedded in hydration/script data.
        for src in [raw]+self._script_cache:
            for m in MEDIA_RE.finditer(src or ""):
                u=html_lib.unescape(m.group(0))
                sources.setdefault("搜剧AI",[]).append(("播放%d"%(len(sources.get("搜剧AI",[]))+1),u))
        # Remove duplicates and avoid fake episode entries.
        eps=[]
        for label,u in sources.get("搜剧AI",[]):
            if (label,u) not in eps: eps.append((label,u))
        play_from="搜剧AI" if eps else "网页播放"
        play_url="#".join("%s$%s"%(label.replace("$","＄"),u) for label,u in eps) if eps else "播放$"+url
        return {"vod_id":url,"vod_name":title or "搜剧AI","vod_pic":pic,"type_name":"","vod_year":"","vod_area":"","vod_actor":"","vod_director":"","vod_content":text,"vod_play_from":play_from,"vod_play_url":play_url}

    def detailContent(self, ids):
        vals=ids if isinstance(ids,(list,tuple)) else [x for x in str(ids or "").split(",") if x]
        out=[]
        for v in vals[:10]:
            u=str(v); u=self._abs(u) if not u.startswith("http") else u
            d=self._detail_from_page(u)
            if d: out.append(d)
        return {"list":out}

    def playerContent(self, flag, id, vipFlags):
        url=str(id or "").strip()
        if not url: return {"parse":1,"url":"","header":self.headers}
        url=self._abs(url) if not url.startswith("http") else url
        if MEDIA_RE.search(url): return {"parse":0,"url":url,"header":self.headers}
        tree,raw=self._fetch_page(url)
        m=MEDIA_RE.search(raw or "")
        if m: return {"parse":0,"url":html_lib.unescape(m.group(0)),"header":self.headers}
        if tree:
            for n in tree.root.walk():
                if n.tag in ("video","source","iframe"):
                    src=self._abs(first(n.attrs,["src","data-src","data-url","data-original"],""))
                    if src:
                        if MEDIA_RE.search(src): return {"parse":0,"url":src,"header":self.headers}
                        if n.tag=="iframe": return {"parse":1,"url":src,"header":self.headers}
        return {"parse":1,"url":url,"header":self.headers}

    def isVideoFormat(self, url): return bool(re.search(r"\.(?:m3u8|mp4|mpd|flv|ts)(?:\?|$)",str(url or ""),re.I))
    def manualVideoCheck(self): return False
    def localProxy(self, param): return [404,"text/plain","not implemented"]
    def proxy(self, params): return [404,"text/plain","not implemented"]
    def destroy(self): pass
