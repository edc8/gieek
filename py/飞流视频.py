# -*- coding: utf-8 -*-
"""飞流视频 flixflop.com — evidence-only CatVod Python spider."""

import json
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
        self.host = str(self.options.get("base_url") or "https://www.flixflop.com").rstrip("/")
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": self.host + "/",
            "Accept": "application/json, text/plain, */*",
        }

    def getName(self):
        return "飞流视频"

    def isVideoFormat(self, url):
        return bool(url and (".m3u8" in url or ".mp4" in url))

    def manualVideoCheck(self):
        return False

    def homeContent(self, filter):
        data = self._json(self.host + "/api/v1/categories")
        classes = []
        for c in (data.get("data") or []):
            cid = str(c.get("category_id") or "")
            name = c.get("name") or ""
            if cid and name:
                classes.append({"type_id": cid, "type_name": name})
        return {"class": classes}

    def homeVideoContent(self):
        data = self._json(self.host + "/api/v1/landing/recommendations/daily")
        items = self._map_list(data.get("data") or [])
        return {"list": items}

    def categoryContent(self, tid, pg, filter, extend):
        pg = str(pg or "1")
        page_size = 20
        url = "{}/api/v1/explore/{}?page={}&page_size={}".format(
            self.host, tid, pg, page_size
        )
        data = self._json(url)
        items = self._map_list(data.get("data") or [])
        meta = data.get("meta") or {}
        total = int(str(meta.get("count") or "0") or 0)
        pagecount = max(1, (total + page_size - 1) // page_size) if total else (1 if items else int(pg))
        return {
            "list": items,
            "page": int(pg),
            "pagecount": pagecount,
            "limit": page_size,
            "total": total or len(items),
        }

    def searchContent(self, key, quick, pg="1"):
        pg = str(pg or "1")
        url = "{}/api/v1/explore/search?query={}&page={}".format(
            self.host, quote(key), pg
        )
        data = self._json(url)
        items = self._map_list(data.get("data") or [])
        return self.page(items, pg, max(len(items), 1) or 20)

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        if not vid:
            return {"list": []}
        meta = self._json("{}/api/v1/videos/{}/metadata".format(self.host, vid))
        m = (meta.get("data") or {}) if isinstance(meta, dict) else {}
        src = self._json("{}/api/v1/videos/{}/sources".format(self.host, vid))
        sources = (src.get("data") or []) if isinstance(src, dict) else []

        play_from = []
        play_url = []
        for s in sources:
            name = s.get("name") or "线路"
            raw = s.get("url") or ""
            if not raw:
                continue
            # Evidence: already "名称$url#名称$url" — usable as vod_play_url line
            play_from.append(name)
            play_url.append(raw)

        actors = []
        for a in m.get("actors") or []:
            n = (a or {}).get("name")
            if n:
                actors.append(n)
        directors = []
        for d in m.get("directors") or []:
            n = (d or {}).get("name")
            if n:
                directors.append(n)

        vod = {
            "vod_id": vid,
            "vod_name": m.get("title") or vid,
            "vod_pic": m.get("cover_image") or "",
            "type_name": m.get("category") or m.get("genre") or "",
            "vod_year": str(m.get("published_year") or ""),
            "vod_area": m.get("area") or "",
            "vod_remarks": m.get("remarks") or "",
            "vod_actor": ",".join(actors),
            "vod_director": ",".join(directors),
            "vod_content": m.get("description") or "",
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags):
        # id is the direct play URL from detail assembly (m3u8/mp4)
        url = id or ""
        parse = 0
        if url and not (url.startswith("http://") or url.startswith("https://")):
            parse = 1
        header = {
            "User-Agent": self.headers["User-Agent"],
            "Referer": self.host + "/",
        }
        return {"parse": parse, "url": url, "header": header}

    # ---------- helpers ----------

    def _json(self, url):
        text = self._get(url)
        if not text:
            return {}
        try:
            return json.loads(text)
        except Exception:
            return {}

    def _get(self, url):
        try:
            r = self.net.get(url, headers=self.headers)
            if isinstance(r, bytes):
                return r.decode("utf-8", errors="ignore")
            if isinstance(r, dict) and "text" in r:
                return r["text"]
            return r if isinstance(r, str) else str(r)
        except Exception:
            try:
                import urllib.request
                import ssl
                import gzip

                req = urllib.request.Request(url, headers=self.headers)
                ctx = ssl.create_default_context()
                with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
                    raw = resp.read()
                    if raw[:2] == b"\x1f\x8b":
                        raw = gzip.decompress(raw)
                    return raw.decode("utf-8", errors="ignore")
            except Exception:
                return ""

    def _map_list(self, rows):
        items = []
        for r in rows or []:
            vid = str(r.get("video_id") or "")
            if not vid:
                continue
            items.append(
                {
                    "vod_id": vid,
                    "vod_name": r.get("title") or vid,
                    "vod_pic": r.get("cover_image") or "",
                    "vod_remarks": r.get("remarks") or str(r.get("published_year") or ""),
                }
            )
        return items