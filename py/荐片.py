# -*- coding: utf-8 -*-
# FongMi / CatVod Python Spider — 荐片
# 对齐用户提供的 drpy rule：
#   host = http://api2.rinhome.com
#   详情 new_ftp_list / new_m3u8_list
#   边下边播 → tvbox-xg: + ftp
#   在线点播 → m3u8 直链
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

UA = "jianpian-android/350"
JPAUTH = "y261ow7kF2dtzlxh1GS9EB8nbTxNmaK/QQIAjctlKiEv"
DEFAULT_HOST = "http://api2.rinhome.com"
# rule 里首页推荐用的备用域
HOME_TAG_URL = (
    "https://yjpapipxblwdohpakljwg.hxhzs.com/api/tag/hand"
    "?code=unknown601193cf375db73d&channel=wandoujia"
)
PIC_SUFFIX = "@Referer=www.jianpianapp.com@User-Agent=jianpian-version353"


class Spider(Spider):

    def init(self, extend=""):
        self.base = DEFAULT_HOST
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
            "Referer": "www.jianpianapp.com",
        }

    def _get(self, path, params=None):
        if path.startswith("http"):
            url = path
        else:
            url = self.base.rstrip("/") + path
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
            p = urljoin(self.base + "/", p.lstrip("/"))
        if "@Referer=" not in p:
            p = p + PIC_SUFFIX
        return p

    def _title_of(self, obj):
        if obj is None:
            return ""
        if isinstance(obj, dict):
            return str(obj.get("title") or obj.get("name") or "").strip()
        return str(obj).strip()

    def _vod_item(self, row):
        if not isinstance(row, dict):
            return None
        vid = row.get("id") or row.get("jump_id") or row.get("video_id") or ""
        if vid is None or str(vid) == "":
            return None
        name = (row.get("title") or row.get("name") or "").strip()
        pic = row.get("path") or row.get("thumbnail") or row.get("pic") or ""
        remarks = ""
        pl = row.get("playlist")
        if isinstance(pl, dict):
            remarks = self._title_of(pl)
        elif pl:
            remarks = str(pl)
        if not remarks:
            remarks = str(row.get("mask") or row.get("score") or "").strip()
        return {
            "vod_id": str(vid),
            "vod_name": name,
            "vod_pic": self._pic(pic),
            "vod_remarks": remarks,
        }

    def _play_url_fix(self, url):
        """
        rule lists:
          m3u8 → 原样（可加 play_url 前缀，这里直链）
          非 m3u8 → tvbox-xg: + url
        """
        u = str(url or "").strip()
        if not u:
            return ""
        if "m3u8" in u.lower():
            return u
        if u.startswith("tvbox-xg:"):
            return u
        if u.startswith("ftp://") or u.startswith("FTP://"):
            return "tvbox-xg:" + u
        # 其它直链仍加 xg 前缀（与 rule 一致）
        return "tvbox-xg:" + u

    def _build_play(self, data):
        """
        rule 二级 tabs/lists：
          have_ftp_ur == 1 → 边下边播超清版 ← new_ftp_list
          have_m3u8_ur == 1 → 在线点播普清版 ← new_m3u8_list
        兼容旧字段 btbo_downlist / source_list
        """
        froms = []
        groups = []

        def pack_list(items, name):
            segs = []
            for it in items or []:
                if not isinstance(it, dict):
                    continue
                title = str(it.get("title") or it.get("name") or "播放").strip() or "播放"
                title = title.replace("#", "＃").replace("$", "＄")
                raw = it.get("url") or it.get("val") or it.get("path") or ""
                if not raw:
                    continue
                segs.append("%s$%s" % (title, self._play_url_fix(raw)))
            if segs:
                froms.append(name)
                groups.append("#".join(segs))

        # 官方 rule 主路径
        try:
            have_ftp = int(data.get("have_ftp_ur") or 0)
        except Exception:
            have_ftp = 1 if data.get("have_ftp_ur") else 0
        try:
            have_m3u8 = int(data.get("have_m3u8_ur") or 0)
        except Exception:
            have_m3u8 = 1 if data.get("have_m3u8_ur") else 0

        ftp_list = data.get("new_ftp_list") or data.get("ftp_list") or []
        m3u_list = data.get("new_m3u8_list") or data.get("m3u8_list") or []

        if have_ftp and ftp_list:
            pack_list(ftp_list, "边下边播超清版")
        if have_m3u8 and m3u_list:
            pack_list(m3u_list, "在线点播普清版")

        # 无标志时仍尝试列表
        if not froms:
            if ftp_list:
                pack_list(ftp_list, "边下边播超清版")
            if m3u_list:
                pack_list(m3u_list, "在线点播普清版")

        # 兼容旧 btbo_downlist
        if not froms:
            btbo = data.get("btbo_downlist") or []
            segs = []
            for it in btbo:
                if isinstance(it, dict):
                    val = it.get("val") or it.get("url") or ""
                else:
                    val = str(it or "")
                val = str(val).strip()
                if not val:
                    continue
                if "$" in val:
                    name, _, link = val.partition("$")
                    segs.append("%s$%s" % (name.replace("#", "＃"), self._play_url_fix(link)))
                else:
                    segs.append("播放$%s" % self._play_url_fix(val))
            if segs:
                froms.append("荐片")
                groups.append("#".join(segs))

        if not froms:
            return "", ""
        return "$$$".join(froms), "$$$".join(groups)

    def _detail_item(self, data):
        item = self._vod_item(data) or {
            "vod_id": str(data.get("id") or data.get("jump_id") or ""),
            "vod_name": (data.get("title") or "").strip(),
            "vod_pic": self._pic(data.get("thumbnail") or data.get("path") or ""),
            "vod_remarks": str(data.get("mask") or "").strip(),
        }
        desc = data.get("description") or data.get("desc") or ""
        desc = str(desc).replace("　", "").strip()
        desc = re.sub(r"<[^>]+>", "", desc)

        play_from, play_url = self._build_play(data)
        item.update({
            "type_name": "",
            "vod_year": self._title_of(data.get("year")),
            "vod_area": self._title_of(data.get("area")),
            "vod_actor": "",
            "vod_director": "",
            "vod_content": desc,
            "vod_play_from": play_from or "荐片",
            "vod_play_url": play_url,
        })
        return item

    # -------------------- 契约 --------------------

    def homeContent(self, filter):
        # rule: 电影&电视剧&动漫&综艺&全部 → 1&2&3&4&0
        classes = [
            {"type_id": "1", "type_name": "电影"},
            {"type_id": "2", "type_name": "电视剧"},
            {"type_id": "3", "type_name": "动漫"},
            {"type_id": "4", "type_name": "综艺"},
            {"type_id": "0", "type_name": "全部"},
        ]
        result = {"class": classes, "list": []}
        if filter:
            # 与 rule filter 一致（年代用站点内部 id）
            year = [
                {"n": "全部", "v": "0"},
                {"n": "2023", "v": "153"},
                {"n": "2022", "v": "101"},
                {"n": "2021", "v": "118"},
                {"n": "2020", "v": "16"},
                {"n": "2019", "v": "7"},
                {"n": "2018", "v": "2"},
                {"n": "2017", "v": "3"},
                {"n": "2016", "v": "22"},
            ]
            sort = [
                {"n": "热门", "v": "hot"},
                {"n": "评分", "v": "rating"},
                {"n": "更新", "v": "update"},
            ]
            filters = {}
            for c in classes:
                filters[c["type_id"]] = [
                    {"key": "year", "name": "年代", "value": year},
                    {"key": "sort", "name": "排序", "value": sort},
                ]
            result["filters"] = filters
        return result

    def homeVideoContent(self):
        # 优先 rule homeUrl，失败回退 host 下 slide
        data = self._get(HOME_TAG_URL)
        items = []
        if isinstance(data, dict):
            # rule 推荐: json:.video;*;*;*;*
            rows = data.get("video") or data.get("data") or []
            if isinstance(rows, dict):
                rows = rows.get("video") or rows.get("list") or []
            for r in rows or []:
                v = self._vod_item(r)
                if v:
                    items.append(v)
        if not items:
            data = self._get(
                "/api/slide/list",
                {
                    "code": "unknown9039b6856c3a3306",
                    "pos_id": "888",
                    "channel": "wandoujia",
                },
            )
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
        year = str(extend.get("year") or "0")
        # rule filter_url: sort={{fl.sort or "hot"}}&year=...
        sort = str(extend.get("sort") or extend.get("by") or "hot")
        data = self._get(
            "/api/crumb/list",
            {
                "area": "0",
                "category_id": tid,
                "page": pg,
                "type": "0",
                "limit": "24",
                "sort": sort,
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

        # rule detailUrl
        data = self._get(
            "/api/node/detail",
            {"channel": "wandoujia", "token": "", "id": vid},
        )
        node = None
        if isinstance(data, dict):
            node = data.get("data") if isinstance(data.get("data"), dict) else data

        if not node:
            data2 = self._get("/api/video/detailv2", {"id": vid})
            if isinstance(data2, dict) and isinstance(data2.get("data"), dict):
                node = data2["data"]

        if not node:
            return {"list": []}
        item = self._detail_item(node)
        return {"list": [item] if item else []}

    def searchContent(self, key, quick, pg="1"):
        pg = str(pg or "1")
        data = self._get("/api/video/search", {"key": key, "page": pg})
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
        # rule play_json: parse:0, jx:0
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
