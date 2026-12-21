# -*- coding: utf-8 -*-
"""荐片 Python Spider：基于公开荐片 Android/TVBox 旧接口，适配 FongMi/Mifeng NetAdapter。"""
import json
from urllib.parse import urlencode, quote

try:
    from base.spider import Spider as BaseSpider
except Exception as exc:
    raise ImportError("荐片源需要宿主提供 base.spider.Spider，不能使用伪造父类") from exc


class Spider(BaseSpider):
    host = "http://api2.rinhome.com"
    ua = "jianpian-android/350"
    auth = "y261ow7kF2dtzlxh1GS9EB8nbTxNmaK/QQIAjctlKiEv"
    classes = [
        ("0", "全部"), ("1", "电影"), ("2", "电视剧"),
        ("3", "动漫"), ("4", "综艺")
    ]
    areas = [
        ("0", "全部"), ("1", "国产"), ("3", "中国香港"),
        ("6", "中国台湾"), ("5", "美国"), ("18", "韩国"), ("2", "日本")
    ]
    years = [("0", "全部")] + [(str(y), str(y)) for y in range(2026, 2015, -1)]
    sorts = [("hot", "热门"), ("rating", "评分"), ("update", "更新")]

    def __init__(self):
        try:
            BaseSpider.__init__(self)
        except TypeError:
            pass
        self.extend = ""

    def init(self, extend=""):
        self.extend = extend or ""

    def getName(self):
        return "荐片"

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return any(x in u for x in (".m3u8", ".mp4", ".flv"))

    def manualVideoCheck(self):
        return False

    def _request(self, path):
        url = self.host + path
        headers = {
            "User-Agent": self.ua,
            "JPAUTH": self.auth,
            "Accept": "application/json, text/plain, */*",
            "Referer": "http://www.jianpianapp.com/"
        }
        net = getattr(self, "net", None)
        if net is None or not hasattr(net, "req"):
            raise RuntimeError("宿主 NetAdapter 不可用；请检查蜜蜂 Python 网络模块")
        try:
            r = net.req(url, {
                "method": "GET",
                "headers": headers,
                "timeout": 8,
                "callTimeout": 10
            })
        except TypeError:
            r = net.req(url, {"headers": headers, "timeout": 8})
        if not isinstance(r, dict):
            raise RuntimeError("NetAdapter 返回格式异常")
        if r.get("error"):
            raise RuntimeError("荐片网络请求失败: " + str(r.get("error")))
        code = int(r.get("code") or 0)
        raw = r.get("content", "")
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        if code and code >= 400:
            raise RuntimeError("荐片 HTTP %s" % code)
        if isinstance(raw, (dict, list)):
            return raw
        if not raw:
            raise RuntimeError("荐片接口返回空内容")
        try:
            data = json.loads(raw)
        except Exception as exc:
            raise RuntimeError("荐片接口不是有效 JSON: " + str(exc))
        if isinstance(data, dict):
            # 业务错误不能伪装成空列表
            status = data.get("status")
            if status not in (None, 0, 1, 200, "0", "1", "200", "success"):
                msg = data.get("msg") or data.get("message") or str(status)
                raise RuntimeError("荐片业务错误: " + str(msg))
        return data

    @staticmethod
    def _items(data):
        if isinstance(data, list):
            return data
        if not isinstance(data, dict):
            return []
        val = data.get("data", [])
        if isinstance(val, list):
            return val
        if isinstance(val, dict):
            for key in ("video", "list", "items", "data"):
                if isinstance(val.get(key), list):
                    return val[key]
        return []

    @staticmethod
    def _first(data):
        if isinstance(data, dict):
            val = data.get("data")
            if isinstance(val, list) and val:
                return val[0] if isinstance(val[0], dict) else {}
            if isinstance(val, dict):
                return val
        return {}

    def _vod(self, it):
        if not isinstance(it, dict):
            return None
        vid = it.get("id") or it.get("video_id") or it.get("node_id")
        name = it.get("title") or it.get("name")
        if vid is None or not name:
            return None
        playlist = it.get("playlist") or {}
        if not isinstance(playlist, dict):
            playlist = {}
        return {
            "vod_id": str(vid),
            "vod_name": str(name),
            "vod_pic": it.get("thumbnail") or it.get("path") or it.get("cover") or "",
            "vod_remarks": str(it.get("mask") or playlist.get("title") or it.get("score") or ""),
            "vod_content": it.get("description") or it.get("intro") or ""
        }

    def _filter_list(self, tid):
        def values(items):
            return [{"n": n, "v": v} for v, n in items]
        out = []
        if str(tid) in ("1", "2", "3", "4"):
            out.append({"key": "cateId", "name": "分类", "value": [{"n": "全部", "v": str(tid)}]})
        out.extend([
            {"key": "area", "name": "地区", "value": values(self.areas)},
            {"key": "year", "name": "年代", "value": values(self.years)},
            {"key": "sort", "name": "排序", "value": values(self.sorts)}
        ])
        return out

    def homeContent(self, filter=None):
        return {
            "class": [{"type_id": k, "type_name": n} for k, n in self.classes],
            "filters": {k: self._filter_list(k) for k, _ in self.classes}
        }

    def homeVideoContent(self):
        data = self._request("/api/tag/hand?code=unknown601193cf375db73d&channel=wandoujia")
        root = self._first(data)
        videos = root.get("video") or []
        result = [v for v in (self._vod(x) for x in videos) if v]
        return {"list": result}

    def categoryContent(self, tid, pg, filter=None, extend=None):
        page = int(pg) if str(pg).isdigit() else 1
        ext = extend or {}
        if not isinstance(ext, dict):
            ext = {}
        cate = ext.get("cateId") or str(tid)
        params = {
            "category_id": cate,
            "area": ext.get("area") or "0",
            "year": ext.get("year") or "0",
            "sort": ext.get("sort") or "update",
            "type": "0",
            "page": page,
            "limit": 24
        }
        data = self._request("/api/crumb/list?" + urlencode(params))
        result = [v for v in (self._vod(x) for x in self._items(data)) if v]
        return {"list": result, "page": page, "pagecount": 9999, "limit": 24, "total": 9999 * 24}

    def searchContent(self, key, quick=False, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        params = {"key": key, "page": page}
        data = self._request("/api/video/search?" + urlencode(params))
        result = [v for v in (self._vod(x) for x in self._items(data)) if v]
        return {"list": result, "page": page, "pagecount": 9999, "limit": 24, "total": 9999 * 24}

    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, (list, tuple)) else ids)
        data = self._request("/api/node/detail?" + urlencode({
            "channel": "wandoujia", "token": "", "id": vid
        }))
        node = self._first(data)
        if not node:
            return {"list": []}
        vod = {
            "vod_id": vid,
            "vod_name": str(node.get("title") or node.get("name") or ""),
            "vod_pic": node.get("thumbnail") or node.get("path") or node.get("cover") or "",
            "type_name": node.get("category") or node.get("type") or "",
            "vod_year": str(node.get("year") or ""),
            "vod_area": str(node.get("area") or ""),
            "vod_actor": str(node.get("actor") or node.get("actors") or ""),
            "vod_director": str(node.get("director") or ""),
            "vod_content": str(node.get("content") or node.get("description") or node.get("intro") or "")
        }
        sources = []
        if node.get("have_ftp_ur") == 1 or node.get("new_ftp_list"):
            eps = node.get("new_ftp_list") or []
            lines = self._episode_lines(eps)
            if lines:
                sources.append(("边下边播超清版", lines))
        if node.get("have_m3u8_ur") == 1 or node.get("new_m3u8_list"):
            eps = node.get("new_m3u8_list") or []
            lines = self._episode_lines(eps)
            if lines:
                sources.append(("在线点播普清版", lines))
        if sources:
            vod["vod_play_from"] = "$$$".join(x[0] for x in sources)
            vod["vod_play_url"] = "$$$".join(x[1] for x in sources)
        return {"list": [vod]}

    @staticmethod
    def _episode_lines(items):
        result = []
        if not isinstance(items, list):
            return ""
        for i, ep in enumerate(items):
            if not isinstance(ep, dict):
                continue
            url = ep.get("url") or ep.get("play_url") or ep.get("link")
            if not url:
                continue
            title = str(ep.get("title") or ep.get("name") or ("第%d集" % (i + 1)))
            # tvbox-xg 是旧荐片客户端专用下载协议，不作为普通 HTTP 地址返回
            if str(url).startswith(("http://", "https://")):
                result.append(title.replace("$", " ") + "$" + str(url))
        return "#".join(result)

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id or "")
        if not url.startswith(("http://", "https://")):
            return {"parse": 1, "playUrl": "", "url": "", "header": {}}
        return {
            "parse": 0,
            "playUrl": "",
            "url": url,
            "header": {"User-Agent": self.ua, "JPAUTH": self.auth, "Referer": "http://www.jianpianapp.com/"}
        }

    def localProxy(self, param):
        return [404, "text/plain", "not supported"]
