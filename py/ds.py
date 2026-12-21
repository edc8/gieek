#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FongMi / CatVod Python Spider for dushe06.com.

This is a generic HTML spider built around the publicly observed site routes.
The site's live HTML/API could not be fetched in the build environment, so
selectors and playback extraction are deliberately defensive and report
unverified site-specific behavior rather than assuming a JSON API.
"""

import json
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, urlencode, parse_qs

from base.spider import Spider as BaseSpider

BASE = "https://www.dushe06.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
MEDIA_RE = re.compile(r"https?://[^\s\"'<>\\]+?\.(?:m3u8|mp4|mpd|flv|mp3)(?:\?[^\s\"'<>\\]*)?", re.I)


class _Node:
    __slots__ = ("tag", "attrs", "children", "parts", "parent")
    def __init__(self, tag="", attrs=None, parent=None):
        self.tag = tag
        self.attrs = dict(attrs or [])
        self.children = []
        self.parts = []
        self.parent = parent

    def text(self):
        out = list(self.parts)
        for child in self.children:
            out.append(child.text())
        return " ".join(x for x in out if x).strip()

    def walk(self):
        yield self
        for child in self.children:
            for item in child.walk():
                yield item


class _Tree(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    def __init__(self, html=""):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self.stack = [self.root]
        try:
            self.feed(html or "")
        except Exception:
            pass

    def handle_starttag(self, tag, attrs):
        node = _Node(tag.lower(), attrs, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag.lower() not in self.VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(_Node(tag.lower(), attrs, self.stack[-1]))

    def handle_endtag(self, tag):
        tag = tag.lower()
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        value = re.sub(r"\s+", " ", data or "").strip()
        if value:
            self.stack[-1].parts.append(value)


def _clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _safe_name(value):
    return _clean(value).replace("$", "＄").replace("#", "＃").replace("$$$", "＄＄＄")


class Spider(BaseSpider):
    def init(self, extend=""):
        self.base = BASE
        self.cookie = ""
        self.timeout = 15000
        raw = (extend or "").strip()
        if raw:
            try:
                if raw.startswith("{"):
                    cfg = json.loads(raw)
                    self.base = (cfg.get("site") or cfg.get("url") or cfg.get("host") or BASE).rstrip("/")
                    self.cookie = cfg.get("cookie") or ""
                elif raw.startswith("http://") or raw.startswith("https://"):
                    self.base = raw.rstrip("/")
            except Exception as exc:
                self.log("extend 配置解析失败: %r" % (exc,))
                self.base = BASE
        self.headers = {"User-Agent": UA, "Referer": self.base + "/", "Accept-Language": "zh-CN,zh;q=0.9"}
        if self.cookie:
            self.headers["Cookie"] = self.cookie
        self._last_error = ""
        self.log("毒舌源初始化: %s" % self.base)

    def _get(self, url):
        try:
            if hasattr(self, "net") and self.net is not None:
                resp = self.net.req(url, {"headers": self.headers, "timeout": self.timeout})
                if isinstance(resp, dict):
                    body = resp.get("content") or resp.get("text") or resp.get("body") or ""
                    status = resp.get("status_code") or resp.get("status") or 200
                else:
                    body = getattr(resp, "text", "")
                    status = getattr(resp, "status_code", 200)
                if int(status or 0) >= 400:
                    self._last_error = "HTTP %s" % status
                    return ""
                if isinstance(body, bytes):
                    body = body.decode("utf-8", "replace")
                return str(body or "")
        except Exception as exc:
            self._last_error = str(exc)
            self.log("请求失败: %s (%r)" % (url, exc))
        return ""

    def _tree(self, url):
        html = self._get(url)
        if not html:
            return None, ""
        return _Tree(html), html

    def _abs(self, value):
        value = _clean(value)
        if not value or value.startswith(("javascript:", "data:", "#", "mailto:")):
            return ""
        if value.startswith("//"):
            return "https:" + value
        return urljoin(self.base + "/", value)

    def _anchors(self, tree):
        if not tree:
            return []
        return [n for n in tree.root.walk() if n.tag == "a" and n.attrs.get("href")]

    def _image(self, node):
        for n in node.walk():
            if n.tag == "img":
                src = n.attrs.get("data-original") or n.attrs.get("data-src") or n.attrs.get("data-lazy-src") or n.attrs.get("src") or ""
                if src and not src.startswith("data:"):
                    return self._abs(src)
            style = n.attrs.get("style", "")
            match = re.search(r"url\(['\"]?(.*?)['\"]?\)", style, re.I)
            if match:
                return self._abs(match.group(1))
        return ""

    def _card_items(self, tree):
        results, seen = [], set()
        if not tree:
            return results
        for a in self._anchors(tree):
            href = self._abs(a.attrs.get("href"))
            if not href or urlparse(href).netloc not in (urlparse(self.base).netloc, "www." + urlparse(self.base).netloc):
                continue
            path = urlparse(href).path.lower()
            if any(x in path for x in ("/play/", "/search", "/login", "/register", "/user/")):
                continue
            img = self._image(a)
            title = _clean(a.attrs.get("title") or a.text())
            if not title:
                for n in a.parent.walk() if a.parent else [a]:
                    if n.attrs.get("title"):
                        title = _clean(n.attrs.get("title")); break
                    if n.tag in ("h2", "h3", "h4") and n.text():
                        title = n.text(); break
            if not title or len(title) > 100:
                continue
            # Cards usually have a poster image; URL route is a secondary signal.
            if not img and not re.search(r"/(?:detail|vod|video|show|series)/|\.html(?:$|\?)", path, re.I):
                continue
            if href in seen:
                continue
            seen.add(href)
            remarks = ""
            if a.parent:
                remarks = _clean(a.parent.text())
                if len(remarks) > 100:
                    remarks = remarks[:100]
            results.append({"vod_id": href, "vod_name": title, "vod_pic": img, "vod_remarks": remarks})
            if len(results) >= 60:
                break
        return results

    def _classes(self, tree):
        classes, seen = [], set()
        skip = ("/play/", "/detail/", "/search", "/login", "/register", "javascript:", "#")
        for a in self._anchors(tree):
            href = self._abs(a.attrs.get("href"))
            name = _clean(a.text() or a.attrs.get("title"))
            if not href or not name or len(name) > 18 or any(x in href.lower() for x in skip):
                continue
            if urlparse(href).netloc != urlparse(self.base).netloc:
                continue
            if href in seen or name in ("首页", "首页推荐", "更多", "查看全部", "登录", "注册", "留言", "关于我们"):
                continue
            seen.add(href)
            classes.append({"type_id": href, "type_name": name})
            if len(classes) >= 30:
                break
        if not classes:
            classes = [{"type_id": self.base + "/", "type_name": "首页"}]
        return classes

    def _page(self, items, pg="1", total=None, limit=20):
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        count = len(items)
        return {"list": items, "page": page, "pagecount": page + (1 if count >= limit else 0), "limit": limit, "total": int(total if total is not None else count)}

    def homeContent(self, filter):
        tree, _ = self._tree(self.base + "/")
        return {"class": self._classes(tree), "filters": {}}

    def homeVideoContent(self):
        tree, _ = self._tree(self.base + "/")
        return {"list": self._card_items(tree)[:30]}

    def categoryContent(self, tid, pg, filter, extend):
        page = str(pg or "1")
        url = str(tid or self.base + "/")
        if not url.startswith("http"):
            url = self._abs(url)
        if int(page) > 1:
            parsed = urlparse(url)
            if re.search(r"/page/\d+", parsed.path):
                url = re.sub(r"/page/\d+", "/page/%s" % page, url)
            elif parsed.path.endswith("/"):
                url = url.rstrip("/") + "/page/%s/" % page
            else:
                url = url + ("&" if parsed.query else "?") + "page=%s" % page
        tree, _ = self._tree(url)
        items = self._card_items(tree)
        return self._page(items, page)

    def searchContent(self, key, quick, pg="1"):
        key = _clean(key)
        page = str(pg or "1")
        if not key:
            return self._page([], page)
        # Publicly observed search route: /search?t=...&k=keyword.
        url = self.base + "/search?" + urlencode({"t": "all", "k": key, "page": page})
        tree, html = self._tree(url)
        items = self._card_items(tree)
        if not items:
            # Compatibility fallback for common CMS search parameter names.
            fallback = self.base + "/search?" + urlencode({"wd": key, "page": page})
            tree2, html2 = self._tree(fallback)
            items = self._card_items(tree2)
            if not html:
                html = html2
        return self._page(items, page)

    def _detail(self, url):
        tree, html = self._tree(url)
        if not tree:
            return None
        title = ""
        for node in tree.root.walk():
            if node.tag in ("h1", "h2") and node.text() and len(node.text()) < 100:
                title = node.text(); break
        if not title:
            m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
            title = _clean(re.sub(r"<.*?>", "", m.group(1))) if m else ""
        pic = self._image(tree.root)
        text = _clean(tree.root.text())
        play_groups = {}
        for a in self._anchors(tree):
            href = self._abs(a.attrs.get("href"))
            if not href or "/play/" not in urlparse(href).path.lower():
                continue
            label = _safe_name(a.text() or a.attrs.get("title") or "播放")
            group = "默认线路"
            parent = a.parent
            for _ in range(4):
                if not parent:
                    break
                cls = " ".join(str(parent.attrs.get("class", "")).split())
                if any(x in cls.lower() for x in ("source", "line", "playfrom", "playlist", "tab")):
                    candidate = _clean(parent.text())
                    if candidate and len(candidate) < 40:
                        group = _safe_name(candidate.split()[0]); break
                parent = parent.parent
            play_groups.setdefault(group, [])
            if not any(x[1] == href for x in play_groups[group]):
                play_groups[group].append((label, href))
        if not play_groups:
            # Some layouts place player URLs in inline script/config.
            for match in re.finditer(r"(?:href|url|link)\s*[:=]\s*['\"]([^'\"]*/play/[^'\"]+)['\"]", html, re.I):
                href = self._abs(match.group(1))
                play_groups.setdefault("默认线路", []).append(("播放", href))
        if not play_groups:
            # Detail page may itself be a play page; keep a safe fallback entry.
            play_groups["网页播放"] = [("播放", url)]
        froms, urls = [], []
        for group, eps in play_groups.items():
            froms.append(_safe_name(group))
            urls.append("#".join("%s$%s" % (_safe_name(name), href) for name, href in eps))
        return {
            "vod_id": url, "vod_name": title or "毒舌影视", "vod_pic": pic,
            "type_name": "", "vod_year": "", "vod_area": "", "vod_actor": "",
            "vod_director": "", "vod_content": text[:1200],
            "vod_play_from": "$$$".join(froms), "vod_play_url": "$$$".join(urls),
        }

    def detailContent(self, ids):
        if isinstance(ids, (list, tuple)):
            values = [str(x) for x in ids]
        else:
            values = [x for x in str(ids or "").split(",") if x]
        items = []
        for value in values[:10]:
            url = value if value.startswith("http") else self._abs(value)
            item = self._detail(url)
            if item:
                items.append(item)
        return {"list": items}

    def playerContent(self, flag, id, vipFlags):
        url = str(id or "").strip()
        if not url:
            return {"parse": 1, "url": "", "header": self.headers}
        if url.startswith("//"):
            url = "https:" + url
        if not url.startswith("http"):
            url = self._abs(url)
        low = url.lower().split("?", 1)[0]
        if low.endswith((".m3u8", ".mp4", ".mpd", ".flv", ".mp3", ".ts")):
            return {"parse": 0, "url": url, "header": self.headers}
        tree, html = self._tree(url)
        if html:
            media = MEDIA_RE.search(html)
            if media:
                return {"parse": 0, "url": media.group(0).replace("&amp;", "&"), "header": self.headers}
            for node in tree.root.walk():
                if node.tag in ("iframe", "source", "video"):
                    src = node.attrs.get("src") or node.attrs.get("data-src") or node.attrs.get("data-url")
                    if src:
                        src = self._abs(src)
                        path = urlparse(src).path.lower()
                        if path.endswith((".m3u8", ".mp4", ".mpd", ".flv", ".ts")):
                            return {"parse": 0, "url": src, "header": self.headers}
                        if node.tag == "iframe":
                            return {"parse": 1, "url": src, "header": self.headers}
        # Site player may be JS-driven or embed a third-party player page.
        return {"parse": 1, "url": url, "header": self.headers}

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|mpd|flv|ts)(\?|$)", str(url or ""), re.I))

    def manualVideoCheck(self):
        return False

    def proxy(self, params):
        return [404, "text/plain", "not implemented"]

    def destroy(self):
        pass
