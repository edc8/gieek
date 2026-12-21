# -*- coding: utf-8 -*-
# FongMi / CatVod Python Spider — 荐片 (对齐 csp_Jianpian)
# 返回 dict；播放源来自 btbo_downlist（FTP/迅雷，前缀 tvbox-xg:）
# 域名默认 http://api2.rinhome.com，可用 ext 覆盖
#
# 配置：
# {
#   "key": "py_jianpian",
#   "name": "🏆荐片[py]",
#   "type": 3,
#   "api": "./py_jianpian.py",
#   "searchable": 1,
#   "quickSearch": 1,
#   "filterable": 1,
#   "changeable": 1,
#   "ext": ""
# }
# 强制域名： "ext": "{\"site\":\"http://api2.rinhome.com\"}"

from urllib.parse import quote, urljoin
import json
import re

from base.spider import Spider

# 与官方 JAR 一致
UA = "jianpian-android/360"
JPAUTH = "y261ow7kF2dtzlxh1GS9EB8nbTxNmaK/QQIAjctlKiEv"
DEFAULT_HOST = "http://api2.rinhome.com"
# 图片防盗链后缀（官方 Data.getThumbnail）
PIC_SUFFIX = "@Referer=www.jianpianapp.com@User-Agent=jianpian-version362"


class Spider(Spider):

    def init(self, extend=""):
        self.base = DEFAULT_HOST
        self.img_domain = ""
        ext = (extend or "").strip()
        if ext.startswith("{"):
            try:
                data = json.loads(ext)
                site = (data.get("site") or data.get("url") or data.get("host") or "").rstrip("/")
                if site:
                    self.base = site
            except Exception as e:
                self.log("extend 解析失败: %r" % (e,))
        elif ext.startswith("http"):
            self.base = ext.rstrip("/")
        self.log("init: base=%s" % self.base)

    def _headers(self):
        return {
            "User-Agent": UA,
            "JPAUTH": JPAUTH,
            "Referer": self.base + "/",
        }

    def _get(self, path, params=None):
        url = path if path.startswith("http") else (self.base.rstrip("/") + path)
        if params:
            qs = "&".join("%s=%s" % (k, quote(str(v), safe="")) for k, v in params.items())
            url = url + ("&" if "?" in url else "?") + qs
        headers = self._headers()
        try:
            if hasattr(self, "net") and self.net is not None:
                return self.net.json(url, {"headers": headers, "timeout": 15000})
        except Exception as e:
            self.log("net.json fail %s: %r" % (url, e))
        try:
            if hasattr(self, "fetch"):
                r = self.fetch(url, headers=headers)
                code = getattr(r, "status_code", 0)
                if code and int(code) != 200:
                    self.log("HTTP %s %s" % (code, url))
                    return None
                if hasattr(r, "json"):
                    return r.json()
                text = getattr(r, "text", "") or ""
                return json.loads(text) if text else None
        except Exception as e:
            self.log("fetch fail %s: %r" % (url, e))
        return None

    def _pic(self, path):
        p = (path or "").strip()
        if not p:
            return ""
        if p.startswith("//"):
            p = "https:" + p
        if not p.startswith("http"):
            p = urljoin((self.img_domain or self.base) + "/", p.lstrip("/"))
        if "@Referer=" not in p:
            p = p + PIC_SUFFIX
        return p

    def _title_of(self, obj):
        if obj is None:
            return ""
        if isinstance(obj, dict):
            return str(obj.get("title") or obj.get("name") or "").strip()
        return str(obj).strip()

    def _join_values(self, items):
        if not items:
            return ""
        parts = []
        for it in items:
            if isinstance(it, dict):
                t = it.get("title") or it.get("name") or ""
            else:
                t = str(it or "")
            t = t.strip()
            if t:
                parts.append(t)
        return " ".join(parts)

    def _vod_item(self, row):
        if not isinstance(row, dict):
            return None
        vid = row.get("jump_id") or row.get("id") or row.get("video_id") or ""
        if vid is None or str(vid) == "":
            return None
        name = (row.get("title") or row.get("name") or "").strip()
        pic = row.get("thumbnail") or row.get("path") or row.get("pic") or ""
        remarks = row.get("mask") or self._title_of(row.get("playlist")) or row.get("score") or ""
        return {
            "vod_id": str(vid),
            "vod_name": name,
            "vod_pic": self._pic(pic),
            "vod_remarks": str(remarks).strip(),
        }

    def _play_from_btbo(self, data):
        """
        官方 Data.getPlayUrl()：
          btbo_downlist[].val ，并把 ftp 换成 tvbox-xg:ftp
        val 常已是「清晰度$ftp://...」
        """
        lst = data.get("btbo_downlist") or data.get("btboDownlist") or []
        if not isinstance(lst, list):
            return "", ""
        parts = []
        for item in lst:
            if isinstance(item, dict):
                val = item.get("val") or item.get("url") or item.get("path") or ""
            else:
                val = str(item or "")
            val = str(val).strip()
            if not val:
                continue
            val = val.replace("ftp://", "tvbox-xg:ftp://").replace("FTP://", "tvbox-xg:ftp://")
            if "$" not in val:
                val = "播放$%s" % val
            val = val.replace("#", "＃")
            parts.append(val)
        if not parts:
            return "", ""
        return "荐片", "#".join(parts)

    def _play_from_sources(self, data):
        sources = (
            data.get("source_list")
            or data.get("playlist")
            or data.get("play_list")
            or data.get("video_list")
            or []
        )
        if isinstance(sources, dict):
            sources = [sources]
        if not isinstance(sources, list) or not sources:
            single = data.get("bturl") or data.get("magnet") or data.get("url") or ""
            if single:
                s = str(single).replace("ftp://", "tvbox-xg:ftp://")
                return "荐片", "播放$%s" % s
            return "", ""
        froms, groups = [], []
        for src in sources:
            if not isinstance(src, dict):
                continue
            name = (src.get("name") or src.get("source_name") or "线路").strip() or "线路"
            eps = src.get("list") or src.get("episodes") or src.get("urls") or []
            if isinstance(eps, dict):
                eps = list(eps.values())
            segs = []
            for i, ep in enumerate(eps or []):
                if isinstance(ep, str):
                    v = ep.replace("ftp://", "tvbox-xg:ftp://")
                    if "$" not in v:
                        v = "第%d集$%s" % (i + 1, v)
                    segs.append(v.replace("#", "＃"))
                    continue
                if not isinstance(ep, dict):
                    continue
                en = str(ep.get("name") or ep.get("title") or ("第%d集" % (i + 1)))
                en = en.replace("#", "＃").replace("$", "＄")
                eu = str(
                    ep.get("url")
                    or ep.get("play_url")
                    or ep.get("bturl")
                    or ep.get("val")
                    or ep.get("path")
                    or ""
                )
                if not eu:
                    continue
                eu = eu.replace("ftp://", "tvbox-xg:ftp://")
                segs.append("%s$%s" % (en, eu))
            if segs:
                froms.append(name)
                groups.append("#".join(segs))
        if not froms:
            return "", ""
        return "$$$".join(froms), "$$$".join(groups)

    def _detail_item(self, data):
        item = self._vod_item(data) or {
            "vod_id": str(data.get("jump_id") or data.get("id") or ""),
            "vod_name": (data.get("title") or "").strip(),
            "vod_pic": self._pic(data.get("thumbnail") or data.get("path") or ""),
            "vod_remarks": str(data.get("mask") or "").strip(),
        }
        desc = data.get("description") or data.get("desc") or ""
        desc = str(desc).replace("　", "").strip()
        if hasattr(self, "removeHtmlTags"):
            try:
                desc = self.removeHtmlTags(desc)
            except Exception:
                desc = re.sub(r"<[^>]+>", "", desc)
        else:
            desc = re.sub(r"<[^>]+>", "", desc)

        play_from, play_url = self._play_from_btbo(data)
        if not play_url:
            play_from, play_url = self._play_from_sources(data)

        item.update({
            "type_name": self._join_values(data.get("types")),
            "vod_year": self._title_of(data.get("year")),
            "vod_area": self._title_of(data.get("area")),
            "vod_actor": self._join_values(data.get("actors")),
            "vod_director": self._join_values(data.get("directors")),
            "vod_content": desc,
            "vod_play_from": play_from or "荐片",
            "vod_play_url": play_url,
        })
        return item

    def homeContent(self, filter):
        classes = [
            {"type_id": "0", "type_name": "全部"},
            {"type_id": "1", "type_name": "电影"},
            {"type_id": "2", "type_name": "电视剧"},
            {"type_id": "3", "type_name": "动漫"},
            {"type_id": "4", "type_name": "综艺"},
        ]
        result = {"class": classes, "list": []}
        if filter:
            area = [
                {"n": "全部", "v": "0"},
                {"n": "国产", "v": "1"},
                {"n": "香港", "v": "2"},
                {"n": "台湾", "v": "3"},
                {"n": "美国", "v": "4"},
                {"n": "韩国", "v": "5"},
                {"n": "日本", "v": "6"},
            ]
            year = [{"n": "全部", "v": "0"}] + [
                {"n": str(y), "v": str(y)} for y in range(2026, 1999, -1)
            ]
            sort = [
                {"n": "最热", "v": "hot"},
                {"n": "最新", "v": "updata"},
                {"n": "评分", "v": "rating"},
            ]
            filters = {}
            for c in classes:
                filters[c["type_id"]] = [
                    {"key": "area", "name": "地区", "value": area},
                    {"key": "year", "name": "年份", "value": year},
                    {"key": "by", "name": "排序", "value": sort},
                ]
            result["filters"] = filters
        return result

    def homeVideoContent(self):
        data = self._get(
            "/api/slide/list",
            {"code": "unknown9039b6856c3a3306", "pos_id": "888", "channel": "wandoujia"},
        )
        items = []
        rows = (data or {}).get("data") if isinstance(data, dict) else None
        for r in rows or []:
            v = self._vod_item(r)
            if v:
                items.append(v)
        return {"list": items}

    def categoryContent(self, tid, pg, filter, extend):
        pg = str(pg or "1")
        tid = str(tid or "0")
        extend = extend or {}
        area = str(extend.get("area") or "0")
        year = str(extend.get("year") or "0")
        by = str(extend.get("by") or "hot")
        data = self._get(
            "/api/crumb/list",
            {
                "area": area,
                "category_id": tid,
                "page": pg,
                "type": "0",
                "limit": "24",
                "sort": by,
                "year": year,
            },
        )
        items = []
        rows = (data or {}).get("data") if isinstance(data, dict) else None
        for r in rows or []:
            v = self._vod_item(r)
            if v:
                items.append(v)
        page = int(pg) if str(pg).isdigit() else 1
        pagecount = page + 1 if items else page
        return {
            "list": items,
            "page": page,
            "pagecount": pagecount,
            "limit": 24,
            "total": 0,
        }

    def detailContent(self, ids):
        if isinstance(ids, list):
            vid = str(ids[0]) if ids else ""
        else:
            vid = str(ids or "").split(",")[0]
        if not vid:
            return {"list": []}

        data = self._get(
            "/api/node/detail",
            {"channel": "wandoujia", "token": "", "id": vid},
        )
        node = None
        if isinstance(data, dict):
            node = data.get("data") if isinstance(data.get("data"), dict) else data

        if not node or not (node.get("btbo_downlist") or node.get("title")):
            data2 = self._get("/api/video/detailv2", {"id": vid})
            if isinstance(data2, dict) and isinstance(data2.get("data"), dict):
                node = data2["data"]

        if not node:
            return {"list": []}
        item = self._detail_item(node)
        return {"list": [item] if item else []}

    def searchContent(self, key, quick, pg="1"):
        pg = str(pg or "1")
        data = self._get("/api/video/search", {"page": pg, "key": key})
        if not data or not (isinstance(data, dict) and data.get("data")):
            data = self._get(
                "/api/v2/search/videoV2",
                {"key": key, "category_id": "88", "page": pg, "pageSize": "20"},
            )
        items = []
        rows = (data or {}).get("data") if isinstance(data, dict) else None
        for r in rows or []:
            v = self._vod_item(r)
            if v:
                items.append(v)
        page = int(pg) if str(pg).isdigit() else 1
        pagecount = page + 1 if items else page
        return {
            "list": items,
            "page": page,
            "pagecount": pagecount,
            "limit": 20,
            "total": 0,
        }

    def playerContent(self, flag, id, vipFlags):
        url = str(id or "").strip()
        if url.startswith("//"):
            url = "https:" + url
        if url.startswith("ftp://"):
            url = "tvbox-xg:" + url
        return {
            "parse": 0,
            "url": url,
            "header": self._headers(),
            "jx": 0,
        }

    def destroy(self):
        pass
