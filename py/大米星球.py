# -*- coding: utf-8 -*-
"""大米星球 (dmyy12.top) CatVod Python spider — evidence-only HTML reverse."""

import json
import re
from urllib.parse import quote

from base.spider import Spider as BaseSpider


class Spider(BaseSpider):
    def getDependence(self):
        return []
    def init(self, extend=""):
        options = {}
        if extend:
            try:
                options = json.loads(extend) if isinstance(extend, str) else dict(extend)
            except Exception:
                options = {}
        self.options = options if isinstance(options, dict) else {}
        self.host = str(self.options.get("base_url") or "https://dmyy12.top").rstrip("/")
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": self.host + "/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        # From site nav evidence
        self.classes = [
            {"type_id": "20", "type_name": "电影"},
            {"type_id": "21", "type_name": "电视剧"},
            {"type_id": "36", "type_name": "短剧"},
            {"type_id": "22", "type_name": "动漫"},
            {"type_id": "23", "type_name": "综艺"},
        ]

    def getName(self):
        return "大米星球"

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4)(\?|$)", url or "", re.I))

    def manualVideoCheck(self):
        return False

    def homeContent(self, filter):
        return {"class": self.classes}

    def homeVideoContent(self):
        return self._list_from_show("20", "1")

    def categoryContent(self, tid, pg, filter, extend):
        return self._list_from_show(str(tid), str(pg or "1"))

    def searchContent(self, key, quick, pg="1"):
        # Evidence: /vodsearch/{keyword}-------------.html (page1 form observed)
        path = "/vodsearch/{}-------------.html".format(quote(key))
        html = self._get(self.host + path)
        items = self._parse_list_items(html)
        # Search pages observed without stable pagecount; return one page
        return self.page(items, pg or "1", max(len(items), 1) or 20)

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        if not vid:
            return {"list": []}
        html = self._get("{}/voddetail/{}.html".format(self.host, vid))
        if not html:
            return {"list": []}

        name = self._meta(html, "vod_name") or self._title_name(html) or vid
        pic = self._meta(html, "vod_pic") or self._first_img(html)
        remarks = self._text_near(html, r'class="module-info-item-content"[^>]*>\s*([^<]+)', 0) or ""
        actor = self._meta(html, "vod_actor") or ""
        director = self._meta(html, "vod_director") or ""
        content = self._meta(html, "vod_content") or self._text_near(
            html, r'class="module-info-introduction-content[^"]*"[^>]*>([\s\S]*?)</div>', 0
        )
        content = re.sub(r"<[^>]+>", "", content or "").strip()

        # Play sources: tab labels in order, episodes grouped by sid
        # Evidence tabs e.g. 极速蓝光-b / 超清线路-dy ...
        tab_names = []
        for m in re.finditer(
            r'class="module-tab-item[^"]*"[^>]*>\s*(?:<[^>]+>\s*)*([^<]{1,40})\s*<',
            html,
        ):
            t = m.group(1).strip()
            if not t or "选择" in t or t in tab_names:
                continue
            tab_names.append(t)

        # /vodplay/{id}-{sid}-{nid}.html
        by_sid = {}
        sid_order = []
        for m in re.finditer(
            r'href="(/vodplay/(\d+)-(\d+)-(\d+)\.html)"[^>]*>([\s\S]*?)</a>',
            html,
        ):
            href, _vid, sid, nid, inner = m.groups()
            text = re.sub(r"<[^>]+>", "", inner).strip()
            if not text or text in ("立即播放", "详情"):
                continue
            if sid not in by_sid:
                by_sid[sid] = []
                sid_order.append(sid)
            by_sid[sid].append((int(nid), text, "{}-{}-{}".format(vid, sid, nid)))

        play_from = []
        play_url = []
        for i, sid in enumerate(sid_order):
            label = tab_names[i] if i < len(tab_names) else "线路{}".format(sid)
            eps = sorted(by_sid[sid], key=lambda x: x[0])
            # de-dup by nid keep first name
            seen = set()
            parts = []
            for nid, text, play_id in eps:
                if nid in seen:
                    continue
                seen.add(nid)
                parts.append("{}${}".format(text, play_id))
            if not parts:
                continue
            play_from.append(label)
            play_url.append("#".join(parts))

        vod = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "type_name": "",
            "vod_year": "",
            "vod_area": "",
            "vod_remarks": remarks,
            "vod_actor": actor,
            "vod_director": director,
            "vod_content": content,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        # id is "{vod_id}-{sid}-{nid}" from detail assembly
        play_path = "/vodplay/{}.html".format(id)
        html = self._get(self.host + play_path)
        url = ""
        parse = 0
        if html:
            m = re.search(r"player_aaaa\s*=\s*(\{[\s\S]*?\})\s*</script>", html)
            if m:
                try:
                    data = json.loads(m.group(1))
                    url = data.get("url") or ""
                    # evidence: encrypt 0 → direct; if 1/2 would need decode (not observed as required)
                    enc = data.get("encrypt")
                    if enc in (1, 2) and url:
                        # base64-ish common MacCMS — only if present
                        try:
                            import base64

                            url = base64.b64decode(url).decode("utf-8", errors="ignore")
                        except Exception:
                            pass
                    parse = 0 if url else 1
                except Exception:
                    parse = 1
            if not url:
                # fallback sniff page
                parse = 1
                url = self.host + play_path
        header = {
            "User-Agent": self.headers["User-Agent"],
            "Referer": self.host + "/",
        }
        return {"parse": parse, "url": url, "header": header}

    # ---------- helpers ----------

    def _get(self, url):
        try:
            r = self.net.get(url, headers=self.headers)
            if isinstance(r, bytes):
                return r.decode("utf-8", errors="ignore")
            if isinstance(r, dict) and "text" in r:
                return r["text"]
            return r if isinstance(r, str) else str(r)
        except Exception:
            # local validation fallback
            try:
                import urllib.request

                req = urllib.request.Request(url, headers=self.headers)
                with urllib.request.urlopen(req, timeout=20) as resp:
                    raw = resp.read()
                    if raw[:2] == b"\x1f\x8b":
                        import gzip

                        raw = gzip.decompress(raw)
                    return raw.decode("utf-8", errors="ignore")
            except Exception:
                return ""

    def _list_from_show(self, tid, pg):
        # Evidence: /vodshow/{tid}--------{page}---.html returns distinct pages
        pg = str(pg or "1")
        path = "/vodshow/{}--------{}---.html".format(tid, pg)
        html = self._get(self.host + path)
        items = self._parse_list_items(html)
        # pagecount not reliably in HTML; use soft large count so clients can keep paging until empty
        limit = 40
        pagecount = 999 if items else int(pg)
        return {
            "list": items,
            "page": int(pg),
            "pagecount": pagecount,
            "limit": limit,
            "total": pagecount * limit,
        }

    def _parse_list_items(self, html):
        if not html:
            return []
        items = []
        seen = set()
        for m in re.finditer(
            r'href="(/voddetail/(\d+)\.html)"[^>]*?(?:title="([^"]*)")?[^>]*>',
            html,
        ):
            href, vid, title = m.group(1), m.group(2), (m.group(3) or "").strip()
            if vid in seen:
                continue
            start = m.start()
            chunk = html[max(0, start - 200) : start + 1200]
            if not title:
                for pat in (
                    r'class="module-poster-item-title"[^>]*>([^<]+)',
                    r'class="module-item-title"[^>]*>([^<]+)',
                    r'class="module-card-item-title"[^>]*>[\s\S]*?<a[^>]*>([\s\S]*?)</a>',
                    r'alt="([^"]+)"',
                ):
                    t2 = re.search(pat, chunk)
                    if t2:
                        title = re.sub(r"<[^>]+>", "", t2.group(1)).strip()
                        if title:
                            break
                title = title or vid
            pic = ""
            im = re.search(
                r'(?:data-original|data-src|src)="(https?://[^"]+)"',
                chunk,
            )
            if im:
                pic = im.group(1).replace("&amp;", "&")
            remarks = ""
            rm = re.search(
                r'class="module-item-note"[^>]*>([^<]+)|class="module-item-text"[^>]*>([^<]+)',
                chunk,
            )
            if rm:
                remarks = (rm.group(1) or rm.group(2) or "").strip()
            seen.add(vid)
            items.append(
                {
                    "vod_id": vid,
                    "vod_name": title,
                    "vod_pic": pic,
                    "vod_remarks": remarks,
                }
            )
        if items:
            return items
        for m in re.finditer(r"/voddetail/(\d+)\.html", html):
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            items.append({"vod_id": vid, "vod_name": vid, "vod_pic": "", "vod_remarks": ""})
        return items

    def _meta(self, html, key):
        # MacCMS style meta sometimes in player or og
        patterns = [
            r'property="og:{}[^"]*"[^>]*content="([^"]+)"'.format(key.replace("vod_", "")),
            r'name="{}"[^>]*content="([^"]+)"'.format(key),
            r'"{}"\s*:\s*"([^"]*)"'.format(key),
        ]
        if key == "vod_pic":
            patterns.insert(0, r'property="og:image"[^>]*content="([^"]+)"')
        if key == "vod_name":
            patterns.insert(0, r'property="og:title"[^>]*content="([^"]+)"')
        for p in patterns:
            m = re.search(p, html, re.I)
            if m and m.group(1).strip():
                return m.group(1).strip()
        return ""

    def _title_name(self, html):
        m = re.search(r"<title>([^<]+)</title>", html, re.I)
        if not m:
            return ""
        t = m.group(1)
        t = re.split(r"高清|完整|免费|在线|-\s*大米", t)[0].strip()
        return t

    def _first_img(self, html):
        m = re.search(r'property="og:image"[^>]*content="([^"]+)"', html, re.I)
        if m:
            return m.group(1)
        m = re.search(r'data-original="(https?://[^"]+)"', html)
        return m.group(1) if m else ""

    def _text_near(self, html, pattern, idx):
        ms = re.findall(pattern, html)
        if not ms:
            return ""
        v = ms[idx] if idx < len(ms) else ms[0]
        if isinstance(v, tuple):
            v = next((x for x in v if x), "")
        return re.sub(r"\s+", " ", str(v)).strip()