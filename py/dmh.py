# -*- coding: utf-8 -*-
"""
大马猴影视 TVBox / 影视仓 / OK影视 Python Spider（修复版）

接口依据用户提供的原始代码：
  分类：/api.php/web/filter/vod
  详情：/api.php/web/vod/get_detail
  聚合线路：/api.php/web/internal/search_aggregate
  搜索：/api.php/web/search/index
  播放解码：/api.php/web/decode/url

默认站点：https://skykb.com/
可在 init 扩展参数中传入 {"site":"https://你的站点域名"} 覆盖。

注意：本文件已做语法编译和接口结构自测；未对远程站点进行实时连通性验证。
"""

import json
import re
from html.parser import HTMLParser
from urllib.parse import urlencode, quote, urlsplit
from urllib.request import Request, urlopen


try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider:
        """脱离 TVBox 运行时的最小兼容基类。"""
        def init(self, extend=""):
            pass

        def fetch(self, url, headers=None, timeout=12):
            req = Request(url, headers=headers or {})
            with urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"

            class _Response:
                def __init__(self, content, encoding):
                    self.content = content
                    self.text = content.decode(encoding, errors="replace")

            return _Response(raw, charset)


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._text = []

    def handle_data(self, data):
        self._text.append(data)

    def get_text(self):
        return "".join(self._text)


class Spider(_BaseSpider):
    def __init__(self):
        super().__init__()
        self.host = "https://skykb.com"
        self.classes = [
            {"type_id": "23", "type_name": "电影"},
            {"type_id": "22", "type_name": "剧集"},
            {"type_id": "24", "type_name": "动漫"},
            {"type_id": "25", "type_name": "综艺"},
        ]
        self.web_sign = ""
        self.timeout = 12
        self.last_error = ""

    # ---------- 基础信息与初始化 ----------

    def getName(self):
        return "大马猴影视"

    def getDependence(self):
        return ""

    def init(self, extend=""):
        try:
            if isinstance(extend, dict):
                ext = extend
            elif isinstance(extend, str) and extend.strip():
                raw = extend.strip()
                ext = json.loads(raw) if raw.startswith("{") else {"site": raw}
            else:
                ext = {}

            site = ext.get("site") or ext.get("host") or ""
            if site:
                site = str(site).split(",")[0].strip().rstrip("/")
                parsed = urlsplit(site)
                if parsed.scheme in ("http", "https") and parsed.netloc:
                    self.host = site

            self.web_sign = (
                ext.get("web-sign")
                or ext.get("web_sign")
                or self.web_sign
            )
            if ext.get("timeout"):
                self.timeout = max(3, min(int(ext["timeout"]), 30))
        except Exception as exc:
            self.last_error = "init: " + str(exc)

        self._ensure_ready()
        return None

    def _ensure_ready(self):
        if not getattr(self, "host", ""):
            self.host = "https://skykb.com"
        self.host = self.host.rstrip("/")

    def destroy(self):
        return None

    def isVideoFormat(self, url):
        return bool(
            re.search(
                r"\.(m3u8|mp4|flv|mkv|avi|mpd)(\?|#|$|\s)",
                str(url or ""),
                re.I,
            )
        )

    def manualVideoCheck(self):
        return False

    def localProxy(self, *args):
        # 原始代码没有定义需要本地代理的请求协议，不能伪造代理逻辑。
        return [404, "text/plain; charset=utf-8", "Not Found"]

    def action(self, action):
        return {}

    # ---------- 请求与数据工具 ----------

    def _headers(self, referer=""):
        self._ensure_ready()
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/149.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": referer or (self.host + "/"),
            "x-platform": "web",
            "x-requested-with": "XMLHttpRequest",
        }
        if self.web_sign:
            headers["web-sign"] = self.web_sign
        return headers

    def _api_get(self, path, params=None, referer=""):
        self._ensure_ready()
        query = urlencode(params or {}, doseq=True)
        url = self.host + path + (("?" + query) if query else "")
        try:
            response = self.fetch(
                url,
                headers=self._headers(referer),
                timeout=self.timeout,
            )
            body = getattr(response, "text", "")
            if not body:
                content = getattr(response, "content", b"")
                if isinstance(content, bytes):
                    body = content.decode("utf-8", errors="replace")
                else:
                    body = str(content or "")
            if not body:
                self.last_error = "接口返回空内容：" + url
                return {}
            data = json.loads(body)
            if isinstance(data, (dict, list)):
                return data
            self.last_error = "接口返回不是 JSON 对象或数组：" + url
        except Exception as exc:
            self.last_error = str(exc)
        return {}

    @staticmethod
    def _unwrap(data):
        """兼容 data/result/list 多层包装，不改变原始记录。"""
        current = data
        for _ in range(4):
            if isinstance(current, list):
                return current
            if not isinstance(current, dict):
                return []
            found = None
            for key in ("data", "list", "items", "records", "rows", "vod_list", "result"):
                value = current.get(key)
                if isinstance(value, list):
                    return value
                if isinstance(value, dict):
                    found = value
                    break
            if found is None:
                return [current] if any(
                    k in current for k in ("vod_id", "id", "vodId")
                ) else []
            current = found
        return []

    def _as_list(self, data):
        return self._unwrap(data)

    @staticmethod
    def _clean_text(value):
        text = str(value or "")
        text = re.sub(r"<[^>]+>", " ", text)
        text = text.replace("&nbsp;", " ").replace("&#39;", "'")
        return re.sub(r"\s+", " ", text).strip()

    def _html2text(self, html):
        try:
            parser = _HTMLTextExtractor()
            parser.feed(str(html or ""))
            return self._clean_text(parser.get_text())
        except Exception:
            return self._clean_text(html)

    @staticmethod
    def _to_text(value):
        if isinstance(value, list):
            return ",".join(str(x) for x in value if x)
        if isinstance(value, dict):
            return json.dumps(value, ensure_ascii=False)
        return str(value or "")

    def _vod_item(self, item):
        if not isinstance(item, dict):
            return None
        vid = item.get("vod_id") or item.get("id") or item.get("vodId")
        name = item.get("vod_name") or item.get("name") or item.get("title")
        if vid in (None, "") or not name:
            return None

        area = self._to_text(item.get("vod_area", ""))
        cls = self._to_text(item.get("vod_class", ""))
        return {
            "vod_id": str(vid),
            "vod_name": self._clean_text(name),
            "vod_pic": str(
                item.get("vod_pic") or item.get("pic")
                or item.get("cover") or ""
            ),
            "vod_remarks": str(
                item.get("vod_remarks") or item.get("remarks")
                or item.get("vod_douban_score") or item.get("vod_year") or ""
            ),
            "vod_year": str(item.get("vod_year") or ""),
            "type_name": self._clean_text(item.get("type_name") or cls),
            "vod_area": self._clean_text(area),
        }

    def _vod_list(self, data):
        output = []
        seen = set()
        for item in self._as_list(data):
            vod = self._vod_item(item)
            if not vod or vod["vod_id"] in seen:
                continue
            seen.add(vod["vod_id"])
            output.append(vod)
        return output

    # ---------- 分类 ----------

    def _category_match(self, item, real_tid):
        if not isinstance(item, dict):
            return False
        real_tid = str(real_tid)
        item_tid = str(
            item.get("type_id") or item.get("typeId")
            or item.get("tid") or ""
        )
        if item_tid:
            return item_tid == real_tid

        name = str(item.get("type_name") or "")
        class_value = item.get("vod_class") or []
        cls = self._to_text(class_value)
        text = name + "," + cls

        if real_tid == "23":
            return (
                any(k in text for k in ("电影", "动作片", "剧情片", "喜剧片"))
                and "电视剧" not in text
            )
        if real_tid == "22":
            return any(
                k in text
                for k in ("剧集", "电视剧", "国产剧", "连续剧", "韩剧", "陆剧", "欧美剧", "日剧")
            )
        if real_tid == "24":
            return any(k in text for k in ("动漫", "动画", "国产动漫", "日韩动漫"))
        if real_tid == "25":
            return any(k in text for k in ("综艺", "真人秀"))
        return True

    def _filter_items_by_category(self, data, real_tid):
        return [
            item for item in self._as_list(data)
            if self._category_match(item, real_tid)
        ]

    def homeContent(self, *args):
        return {
            "class": self.classes,
            "filters": {},
        }

    def homeVideoContent(self):
        data = self._api_get(
            "/api.php/web/filter/vod",
            {"type_id": "23", "page": "1", "sort": "hits"},
            self.host + "/type/23",
        )
        return {"list": self._vod_list(data)}

    def categoryContent(self, *args):
        self._ensure_ready()
        tid = str(args[0]) if len(args) > 0 else "23"
        page_value = args[1] if len(args) > 1 else 1
        ext = args[3] if len(args) > 3 and isinstance(args[3], dict) else {}
        try:
            page = max(1, int(page_value or 1))
        except Exception:
            page = 1

        tid_map = {"1": "23", "2": "22", "3": "24", "4": "25"}
        real_tid = tid_map.get(tid, tid)
        sort = "hits"
        if isinstance(ext, dict):
            sort = ext.get("sort") or ext.get("by") or sort

        data = self._api_get(
            "/api.php/web/filter/vod",
            {"type_id": real_tid, "page": str(page), "sort": sort},
            self.host + "/type/" + real_tid,
        )
        filtered = self._filter_items_by_category(data, real_tid)

        # 原代码的补页策略保留：当前页不足 8 条时最多补抓后续两页。
        if len(filtered) < 8:
            seen = {
                str(x.get("vod_id") or x.get("id") or "")
                for x in filtered if isinstance(x, dict)
            }
            for extra_page in range(page + 1, page + 3):
                extra = self._api_get(
                    "/api.php/web/filter/vod",
                    {
                        "type_id": real_tid,
                        "page": str(extra_page),
                        "sort": sort,
                    },
                    self.host + "/type/" + real_tid,
                )
                for item in self._filter_items_by_category(extra, real_tid):
                    vid = str(item.get("vod_id") or item.get("id") or "")
                    if vid and vid not in seen:
                        seen.add(vid)
                        filtered.append(item)
                if len(filtered) >= 24:
                    break

        videos = self._vod_list(filtered)
        pagecount = 1
        total = len(videos)
        limit = 24
        if isinstance(data, dict):
            try:
                pagecount = int(
                    data.get("pageCount") or data.get("pagecount") or pagecount
                )
            except Exception:
                pass
            try:
                total = int(data.get("total") or total)
            except Exception:
                pass
            try:
                limit = int(data.get("limit") or limit)
            except Exception:
                pass

        return {
            "list": videos,
            "page": page,
            "pagecount": max(page, pagecount),
            "limit": limit,
            "total": total,
        }

    # ---------- 搜索 ----------

    def searchContent(self, *args):
        self._ensure_ready()
        keyword = str(args[0] or "").strip() if args else ""
        page_value = args[2] if len(args) > 2 else (
            args[1] if len(args) > 1 and str(args[1]).isdigit() else "1"
        )
        try:
            page = max(1, int(page_value or 1))
        except Exception:
            page = 1
        if not keyword:
            return {
                "list": [], "page": page, "pagecount": 1,
                "limit": 24, "total": 0,
            }

        data = self._api_get(
            "/api.php/web/search/index",
            {"wd": keyword, "page": str(page)},
            self.host + "/search?keyword=" + quote(keyword),
        )
        videos = self._vod_list(data)
        return {
            "list": videos,
            "page": page,
            "pagecount": 1,
            "limit": 24,
            "total": len(videos),
        }

    # ---------- 详情与播放线路 ----------

    def _first_detail(self, vid):
        data = self._api_get(
            "/api.php/web/vod/get_detail",
            {"vod_id": str(vid)},
            self.host + "/play/" + str(vid),
        )
        records = self._as_list(data)
        if records:
            return records[0], data
        if isinstance(data, dict):
            inner = data.get("data")
            if isinstance(inner, dict) and (
                inner.get("vod_id") or inner.get("id")
            ):
                return inner, data
            if data.get("vod_id") or data.get("id"):
                return data, data
        return {}, data

    def _aggregate_sources(self, vid):
        paths = (
            "/api.php/web/internal/search_aggregate",
            "/api.php/web/search_aggregate",
        )
        for path in paths:
            data = self._api_get(
                path,
                {"vod_id": str(vid)},
                self.host + "/play/" + str(vid),
            )
            records = self._as_list(data)
            if records:
                return records
        return []

    def _line_rank(self, source):
        name = str(
            source.get("site_name")
            or source.get("external_display_name")
            or source.get("vod_play_from") or ""
        ).lower()
        from_code = str(
            source.get("vod_play_from")
            or source.get("external_play_from") or ""
        ).lower()
        url = str(
            source.get("vod_play_url") or source.get("url") or ""
        )
        if re.search(r"\.(m3u8|mp4|flv)(\?|#|$|\s)", url, re.I):
            for index, keywords in enumerate(
                (
                    ("暴风", "bfzy"),
                    ("爱坤", "ikm3u8"),
                    ("极速", "jsm3u8"),
                    ("如意", "rym3u8"),
                    ("量子", "lzm3u8"),
                ),
                start=1,
            ):
                if any(k in name or k in from_code for k in keywords):
                    return index
            return 10
        try:
            if int(source.get("decode_status") or 0) == 0:
                return 50
        except Exception:
            pass
        return 99

    def _build_sources(self, vid, detail):
        sources = []
        seen = set()

        def add_source(name, play_url):
            name = self._clean_text(name)
            play_url = str(play_url or "").strip()
            if not name or not play_url:
                return
            key = name + "|" + play_url
            if key not in seen:
                seen.add(key)
                sources.append((name, play_url))

        aggregate = self._aggregate_sources(vid)
        if aggregate:
            for source in sorted(aggregate, key=self._line_rank):
                if not isinstance(source, dict):
                    continue
                play_url = str(
                    source.get("vod_play_url") or source.get("url") or ""
                ).strip()
                if not re.search(r"\.(m3u8|mp4|flv)(\?|#|$|\s)", play_url, re.I):
                    continue
                line_name = (
                    source.get("site_name")
                    or source.get("external_display_name")
                    or source.get("external_play_from")
                    or source.get("vod_play_from")
                    or "直连线路"
                )
                add_source(line_name, play_url)
                if len(sources) >= 4:
                    break

        play_from = str(detail.get("vod_play_from") or "")
        play_url = str(detail.get("vod_play_url") or "")
        if play_from and play_url and len(sources) < 2:
            froms = play_from.split("$$$")
            urls = play_url.split("$$$")
            for index, line in enumerate(froms):
                line_url = urls[index] if index < len(urls) else ""
                if re.search(r"\.(m3u8|mp4|flv)(\?|#|$|\s)", line_url, re.I):
                    add_source(line, line_url)
                if len(sources) >= 4:
                    break

        # 仅当没有找到直链时，保留少量原始站内线路交给播放器/壳处理。
        if not sources and play_from and play_url:
            froms = play_from.split("$$$")
            urls = play_url.split("$$$")
            for index, line in enumerate(froms[:3]):
                line_url = urls[index] if index < len(urls) else ""
                add_source(line, line_url)

        return sources

    def detailContent(self, ids):
        if not isinstance(ids, (list, tuple)):
            ids = [ids]
        output = []

        for raw_id in ids:
            if raw_id in (None, ""):
                continue
            vid = str(raw_id)
            detail, _raw = self._first_detail(vid)

            if not detail:
                aggregate = self._aggregate_sources(vid)
                if aggregate and isinstance(aggregate[0], dict):
                    detail = aggregate[0]
                else:
                    continue

            area = self._to_text(detail.get("vod_area", ""))
            vod_class = self._to_text(detail.get("vod_class", ""))
            sources = self._build_sources(vid, detail)

            vod = {
                "vod_id": vid,
                "vod_name": self._clean_text(detail.get("vod_name") or detail.get("name") or ""),
                "vod_pic": str(detail.get("vod_pic") or detail.get("pic") or ""),
                "vod_remarks": str(detail.get("vod_remarks") or ""),
                "type_name": self._clean_text(detail.get("type_name") or vod_class),
                "vod_year": str(detail.get("vod_year") or ""),
                "vod_area": self._clean_text(area),
                "vod_actor": self._clean_text(detail.get("vod_actor") or ""),
                "vod_director": self._clean_text(detail.get("vod_director") or ""),
                "vod_content": self._html2text(detail.get("vod_content") or ""),
                "vod_play_from": "$$$".join(x[0] for x in sources),
                "vod_play_url": "$$$".join(x[1] for x in sources),
            }
            output.append(vod)

        return {"list": output}

    # ---------- 播放器 ----------

    def playerContent(self, *args):
        self._ensure_ready()
        play_url = str(args[1] if len(args) > 1 else "").strip()
        if not play_url:
            return {
                "parse": 1, "jx": 1, "url": "",
                "header": {"User-Agent": self._headers()["User-Agent"]},
            }

        if play_url.startswith("//"):
            play_url = "https:" + play_url

        # 直链直接返回。
        if play_url.startswith(("http://", "https://")) and self.isVideoFormat(play_url):
            return {
                "parse": 0,
                "jx": 0,
                "url": play_url,
                "header": {
                    "User-Agent": self._headers()["User-Agent"],
                    "Referer": self.host + "/",
                },
            }

        # 尝试站点公开的解码接口；只解析返回字段，不执行远程脚本。
        for params in (
            {"url": play_url},
            {"play_url": play_url},
            {"vod_url": play_url},
        ):
            data = self._api_get(
                "/api.php/web/decode/url",
                params,
                self.host + "/play",
            )
            inner = data.get("data") if isinstance(data, dict) else None
            final_url = ""
            headers = {}

            if isinstance(inner, str):
                final_url = inner
            elif isinstance(inner, dict):
                final_url = (
                    inner.get("url") or inner.get("play_url")
                    or inner.get("playUrl") or inner.get("video") or ""
                )
                headers = inner.get("header") or inner.get("headers") or {}
            elif isinstance(data, dict):
                final_url = data.get("url") or data.get("play_url") or ""
                headers = data.get("header") or data.get("headers") or {}

            if final_url:
                is_direct = self.isVideoFormat(final_url)
                if not isinstance(headers, dict):
                    headers = {}
                headers.setdefault("User-Agent", self._headers()["User-Agent"])
                headers.setdefault("Referer", self.host + "/")
                return {
                    "parse": 0 if is_direct else 1,
                    "jx": 0 if is_direct else 1,
                    "url": final_url,
                    "header": headers,
                }

        # 常见第三方网页播放地址交给壳解析。
        if re.search(
            r"(v\.qq\.com|youku\.com|iqiyi\.com|mgtv\.com|bilibili\.com)",
            play_url,
            re.I,
        ):
            return {"parse": 1, "jx": 1, "url": play_url, "header": {}}

        return {"parse": 1, "jx": 1, "url": play_url, "header": {}}
