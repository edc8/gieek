# -*- coding: utf-8 -*-
"""
量子资源网 TVBox / 影视仓 / OK影视 / PickTV 通用 Python Spider

站点帮助页：
https://lzizy.com/index.php/help.html

接口依据帮助页公开说明：
  JSON 主接口： https://lzzyapi.com/api.php/provide/vod/
  JSON 备用接口：https://cj.lziapi.com/api.php/provide/vod/
  播放器标识：lzm3u8

支持参数：ac、t、pg、pagesize、h、wd、ids、year、isend、sort_direction
说明：本文件按 MacCMS 常见 JSON 返回结构编写，首次运行会实际请求接口；
      若站点返回字段结构变化，可根据 _normalize_vod() 做针对性调整。
"""

import json
import re
import urllib.parse
import urllib.request
from typing import Any


try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider:
        def init(self, extend=""):
            pass


class Spider(_BaseSpider):
    def __init__(self):
        self.name = "量子资源网"
        self.rawSite = "https://lzzyapi.com"
        self.backupSite = "https://cj.lziapi.com"
        self.api_path = "/api.php/provide/vod/"
        self.siteUrl = self.rawSite
        self.HOST = self.siteUrl
        self.player_flag = "lzm3u8"
        self.page_size = 20
        self.timeout = 12
        self.headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json,text/plain,*/*",
            "Referer": "https://lzizy.com/",
        }
        self._class_cache = []
        self._last_error = ""

    # ---------- 基础请求与数据解析 ----------

    def getName(self):
        return self.name

    def getDependence(self):
        return ""

    def init(self, extend=""):
        """支持 JSON 字符串或 dict 扩展配置；可覆盖接口域名。"""
        try:
            if isinstance(extend, str) and extend.strip():
                cfg = json.loads(extend)
            elif isinstance(extend, dict):
                cfg = extend
            else:
                cfg = {}

            # 可选：{"api":"https://example.com/api.php/provide/vod/"}
            api = cfg.get("api") or cfg.get("api_url") or ""
            if api:
                parsed = urllib.parse.urlsplit(api)
                if parsed.scheme in ("http", "https") and parsed.netloc:
                    self.siteUrl = api.rstrip("/")
                    self.api_path = ""
            if cfg.get("siteUrl"):
                parsed = urllib.parse.urlsplit(str(cfg["siteUrl"]))
                if parsed.scheme in ("http", "https") and parsed.netloc:
                    self.siteUrl = str(cfg["siteUrl"]).rstrip("/")
                    self.api_path = cfg.get("api_path", self.api_path)
            if cfg.get("direct") is True:
                self.siteUrl = self.rawSite
                self.api_path = "/api.php/provide/vod/"
            if cfg.get("timeout"):
                self.timeout = max(3, min(int(cfg["timeout"]), 30))
            if cfg.get("page_size"):
                self.page_size = max(1, min(int(cfg["page_size"]), 100))
            self.HOST = self.siteUrl
        except Exception as exc:
            self._last_error = "配置解析失败: " + str(exc)

        # 预热接口；失败时不阻止壳加载。
        try:
            self._request({"ac": "list", "pg": 1, "pagesize": 1})
        except Exception:
            pass

    def _api_url(self, params=None, base=None):
        base = (base or self.siteUrl).rstrip("/")
        path = self.api_path or ""
        query = urllib.parse.urlencode(params or {}, doseq=True)
        return base + path + (("?" + query) if query else "")

    def _request_url(self, url):
        req = urllib.request.Request(url, headers=self.headers, method="GET")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
        text = raw.decode(charset, errors="replace")
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("接口返回不是 JSON 对象")
        return data

    def _request(self, params=None):
        """主接口失败时自动切换帮助页列出的备用接口。"""
        errors = []
        bases = [self.siteUrl]
        if self.siteUrl.rstrip("/") != self.backupSite:
            bases.append(self.backupSite)
        for base in bases:
            try:
                return self._request_url(self._api_url(params, base=base))
            except Exception as exc:
                errors.append(f"{base}: {exc}")
        self._last_error = "；".join(errors)
        return {}

    @staticmethod
    def _as_list(value):
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return list(value.values())
        return []

    @staticmethod
    def _first(item, *keys, default=""):
        if not isinstance(item, dict):
            return default
        for key in keys:
            value = item.get(key)
            if value is not None and value != "":
                return value
        return default

    def _normalize_vod(self, item):
        if not isinstance(item, dict):
            return None
        vod_id = self._first(item, "vod_id", "id", "ID")
        if vod_id == "":
            return None
        return {
            "vod_id": str(vod_id),
            "vod_name": str(self._first(item, "vod_name", "title", "name", default="未命名")),
            "vod_pic": str(self._first(item, "vod_pic", "pic", "cover", default="")),
            "vod_remarks": str(self._first(item, "vod_remarks", "remarks", "state", default="")),
            "vod_year": str(self._first(item, "vod_year", "year", default="")),
            "vod_area": str(self._first(item, "vod_area", "area", default="")),
            "vod_actor": str(self._first(item, "vod_actor", "actor", default="")),
            "vod_director": str(self._first(item, "vod_director", "director", default="")),
            "vod_content": str(self._first(item, "vod_content", "content", "description", default="")),
            "vod_time": str(self._first(item, "vod_time", "time", "vod_time_add", default="")),
            "type_name": str(self._first(item, "type_name", "category", default="")),
        }

    def _extract_list(self, data):
        return self._as_list(data.get("list") or data.get("data") or data.get("results"))

    def _extract_classes(self, data):
        classes = self._as_list(data.get("class") or data.get("classes") or data.get("type"))
        result = []
        for item in classes:
            if not isinstance(item, dict):
                continue
            type_id = self._first(item, "type_id", "typeId", "id")
            type_name = self._first(item, "type_name", "typeName", "name")
            if type_id == "" or type_name == "":
                continue
            result.append({"type_id": str(type_id), "type_name": str(type_name)})
        return result

    def _page_result(self, data, page, items=None):
        items = self._extract_list(data) if items is None else items
        videos = []
        for item in items:
            vod = self._normalize_vod(item)
            if vod:
                videos.append(vod)
        try:
            pagecount = int(data.get("pagecount") or data.get("page_count") or 1)
        except Exception:
            pagecount = 1
        try:
            total = int(data.get("total") or len(videos))
        except Exception:
            total = len(videos)
        try:
            limit = int(data.get("limit") or self.page_size)
        except Exception:
            limit = self.page_size
        return {
            "page": int(page),
            "pagecount": max(1, pagecount),
            "limit": limit,
            "total": total,
            "list": videos,
        }

    # ---------- 13 个标准接口 ----------

    def homeContent(self, *args):
        data = self._request({"ac": "list", "pg": 1, "pagesize": self.page_size})
        classes = self._extract_classes(data)
        if not classes:
            # 分类字段偶尔只在首页数据中出现；再次请求基础接口。
            data = self._request({})
            classes = self._extract_classes(data)
        self._class_cache = classes

        videos = []
        for item in self._extract_list(data):
            vod = self._normalize_vod(item)
            if vod:
                videos.append(vod)

        # filters 必须是 dict；接口未公开筛选项时返回空字典。
        return {"class": classes, "filters": {}, "list": videos}

    def homeVideoContent(self):
        data = self._request({"ac": "list", "pg": 1, "pagesize": self.page_size})
        return self._page_result(data, 1)

    def categoryContent(self, *args):
        # 兼容 (tid, page, filter, ext) 及 page/pg 参数名形式。
        tid = str(args[0]) if len(args) > 0 else ""
        page = args[1] if len(args) > 1 else 1
        try:
            page = int(page)
        except Exception:
            page = 1
        ext = args[3] if len(args) > 3 and isinstance(args[3], dict) else {}
        params = {
            "ac": "list",
            "pg": max(1, page),
            "pagesize": self.page_size,
        }
        if tid:
            params["t"] = tid
        for key in ("h", "year", "isend", "sort_direction"):
            if ext.get(key) not in (None, ""):
                params[key] = ext[key]
        data = self._request(params)
        return self._page_result(data, page)

    def detailContent(self, ids):
        if not isinstance(ids, (list, tuple)):
            ids = [ids]
        result = []
        # 文档说明 ids 可逗号分隔且单次最多 200 个；逐批处理并保留输入顺序。
        clean_ids = [str(x) for x in ids if x not in (None, "")]
        for start in range(0, len(clean_ids), 200):
            batch = clean_ids[start:start + 200]
            data = self._request({"ac": "detail", "ids": ",".join(batch)})
            for item in self._extract_list(data):
                vod = self._normalize_vod(item)
                if not vod:
                    continue
                vod.update(self._detail_fields(item))
                result.append(vod)
        return {"list": result}

    def _detail_fields(self, item):
        play_from = self._first(item, "vod_play_from", "play_from", default="")
        play_url = self._first(item, "vod_play_url", "play_url", default="")
        # 兼容接口把播放组作为数组返回的情况。
        if isinstance(play_from, list):
            play_from = "$$$".join(str(x) for x in play_from)
        if isinstance(play_url, list):
            play_url = "$$$".join(str(x) for x in play_url)
        return {
            "vod_play_from": str(play_from),
            "vod_play_url": str(play_url),
        }

    def searchContent(self, *args):
        # 兼容 (wd, page)、(key, quick)、(key, quick, pg)。
        keyword = str(args[0]) if len(args) > 0 else ""
        page = 1
        if len(args) > 2:
            try:
                page = int(args[2])
            except Exception:
                page = 1
        elif len(args) > 1 and isinstance(args[1], (int, str)):
            try:
                page = int(args[1])
            except Exception:
                page = 1
        data = self._request({
            "ac": "list",
            "wd": keyword,
            "pg": max(1, page),
            "pagesize": self.page_size,
        })
        return self._page_result(data, page)

    def playerContent(self, *args):
        # 常见调用：(flag, id, vipFlags)；id 可能是实际播放 URL 或 URL 编码。
        flag = str(args[0]) if len(args) > 0 else self.player_flag
        play_id = str(args[1]) if len(args) > 1 else ""
        url = play_id
        if "$" in url and not url.startswith(("http://", "https://")):
            url = url.split("$", 1)[-1]
        url = urllib.parse.unquote(url)
        if url.startswith("//"):
            url = "https:" + url
        if not url.startswith(("http://", "https://")):
            # 部分壳传入的 id 形如 base64；不猜测或执行未知编码内容。
            return {"parse": 1, "jx": 0, "url": url, "header": dict(self.headers)}
        return {
            "parse": 0,
            "jx": 0,
            "url": url,
            "header": {
                "User-Agent": self.headers["User-Agent"],
                "Referer": "https://lzizy.com/",
            },
            "format": "application/x-mpegURL" if ".m3u8" in url.lower() else "",
        }

    def localProxy(self, *args):
        # 本站帮助页未公布需要本地代理的加密/广告清洗协议；不伪造代理行为。
        return [404, "text/plain; charset=utf-8", "No local proxy route"]

    def isVideoFormat(self, url):
        value = str(url).lower().split("?", 1)[0]
        return value.endswith((".m3u8", ".mp4", ".m4v", ".flv", ".mpd"))

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {}

    def destroy(self):
        self._class_cache = []
        return None
