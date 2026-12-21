# -*- coding: utf-8 -*-
"""荐片 Python Spider：按 base.spider.Spider / Chaquopy 宿主接口实现。"""
import json
import random
import string
from urllib.parse import urlencode

from base.spider import Spider as BaseSpider

DNS_URL = "https://dns.alidns.com/resolve?name=swrdsfeiujo25sw.cc&type=TXT"
UA = ("Mozilla/5.0 (Linux; Android 7.1.2; V2049A Build/UP1A.231005.007; wv) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/81.0.4044.117 "
      "Mobile Safari/537.36;webank/h5face;webank/1.0;netType:NETWORK_WIFI;"
      "appVersion:422;packageName:com.jp3.xg3")
CLASSES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "动漫"},
    {"type_id": "4", "type_name": "综艺"},
    {"type_id": "67", "type_name": "短剧"},
]
AREAS = [("0", "全部"), ("1", "国产"), ("3", "中国香港"), ("6", "中国台湾"),
         ("5", "美国"), ("18", "韩国"), ("2", "日本")]
YEARS = [("0", "全部")] + [(str(y), str(y)) for y in range(2026, 2015, -1)]
SORTS = [("hot", "热门"), ("update", "更新"), ("rating", "评分")]
SHORT_CATEGORIES = [("0", "全部"), ("1", "言情"), ("2", "爱情"), ("3", "古装"),
                    ("4", "穿越"), ("5", "神医"), ("6", "都市"), ("7", "逆袭"),
                    ("8", "总裁"), ("9", "家庭"), ("10", "悬疑"), ("11", "其他")]


def _text(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _page(value):
    try:
        return max(1, int(value or 1))
    except Exception:
        return 1


class Spider(BaseSpider):
    def __init__(self):
        super(Spider, self).__init__()
        self.host = ""
        self.image_host = ""
        self.extend = {}
        self.timeout = 12
        self.last_error = ""

    def getName(self):
        return "荐片"

    def getDependence(self):
        return []

    def init(self, extend=""):
        # 初始化阶段不联网；避免动态 DNS 超时被宿主误判为加载失败。
        if isinstance(extend, dict):
            self.extend = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                value = json.loads(extend)
                self.extend = value if isinstance(value, dict) else {}
            except Exception:
                self.extend = {}
        else:
            self.extend = {}
        self.timeout = _page(self.extend.get("timeout", 12))
        return None

    def destroy(self):
        self.host = ""
        self.image_host = ""
        self.last_error = ""
        return None

    def action(self, action):
        return "{}"

    def isVideoFormat(self, url):
        value = _text(url).lower()
        return any(ext in value for ext in (".m3u8", ".mp4", ".flv", ".mpd"))

    def manualVideoCheck(self):
        return False

    def _log_error(self, message):
        self.last_error = _text(message)
        try:
            self.log("荐片: " + self.last_error)
        except Exception:
            pass

    def _request_raw(self, url, timeout=None):
        headers = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://www.jianpianapp.com/",
        }
        # 蜜蜂/FongMi Python Spider 的标准网络入口是基类 fetch，
        # 不依赖未公开的 self.net.req，也不使用 urllib 另开网络栈。
        response = self.fetch(url, headers=headers, timeout=timeout or self.timeout)
        if response is None:
            raise RuntimeError("fetch 返回空响应")
        if isinstance(response, (dict, list)):
            return response
        if not isinstance(response, (str, bytes)):
            response = getattr(response, "text", response)
        raw = _text(response).strip()
        if not raw:
            raise RuntimeError("接口返回空内容")
        try:
            return json.loads(raw)
        except Exception:
            return raw

    def _json_url(self, url, timeout=None):
        data = self._request_raw(url, timeout)
        if isinstance(data, str):
            raise RuntimeError("接口返回非 JSON: " + data[:160])
        if not isinstance(data, dict):
            raise RuntimeError("接口 JSON 结构异常")
        status = data.get("status")
        if status not in (None, 0, 1, 200, "0", "1", "200", "success"):
            raise RuntimeError(_text(data.get("msg") or data.get("message") or status))
        return data

    @staticmethod
    def _random_subdomain():
        alphabet = string.ascii_lowercase + string.digits
        return "".join(random.choice(alphabet) for _ in range(6))

    def _init_hosts(self):
        if self.host:
            return
        dns = self._request_raw(DNS_URL, 8)
        answers = dns.get("Answer", []) if isinstance(dns, dict) else []
        domains = []
        for answer in answers:
            if not isinstance(answer, dict):
                continue
            value = _text(answer.get("data")).strip().strip('"').strip("'")
            for domain in value.split(","):
                domain = domain.strip().strip(".")
                if domain and "." in domain and domain not in domains:
                    domains.append(domain)
        if not domains:
            raise RuntimeError("DNS TXT 未返回可用域名")

        last_error = ""
        for domain in domains:
            candidate = "https://" + self._random_subdomain() + "." + domain
            try:
                cfg = self._json_url(
                    candidate + "/api/v2/settings/resourceDomainConfig", 8)
                self.host = candidate
                data = cfg.get("data") or {}
                if isinstance(data, dict):
                    images = _text(data.get("imgDomain")).split(",")
                    image = (images[1] if len(images) > 1 else images[0]).strip() if images else ""
                    if image.startswith(("http://", "https://")):
                        self.image_host = image.rstrip("/")
                    elif image:
                        self.image_host = "https://" + image.strip("/")
                return
            except Exception as exc:
                last_error = _text(exc)
        raise RuntimeError("动态 API 域名不可用: " + (last_error or "无可用域名"))

    def _json(self, path, params=None):
        if not self.host:
            self._init_hosts()
        url = self.host.rstrip("/") + path
        if params:
            url += ("&" if "?" in url else "?") + urlencode(params)
        return self._json_url(url, self.timeout)

    def _image(self, path):
        value = _text(path).strip()
        if not value:
            return ""
        if value.startswith(("http://", "https://")):
            return value
        if value.startswith("/") and self.image_host:
            return self.image_host.rstrip("/") + value
        return value

    @staticmethod
    def _data_list(data):
        value = data.get("data", []) if isinstance(data, dict) else []
        return value if isinstance(value, list) else []

    def _vod(self, item, tid=None):
        if not isinstance(item, dict):
            return None
        vid = item.get("id") or item.get("vid") or item.get("jump_id")
        name = item.get("title") or item.get("name")
        if vid is None or not name:
            return None
        pic = self._image(item.get("path") or item.get("cover_image") or
                          item.get("thumbnail") or item.get("cover"))
        top = item.get("top_category") or {}
        cat = tid if tid is not None else (
            top.get("id", "1") if isinstance(top, dict) else "1")
        return {
            "vod_id": "%s$$$%s$$$%s$$$%s" % (vid, name, pic, cat),
            "vod_name": _text(name),
            "vod_pic": pic,
            "vod_remarks": _text(item.get("mask") or item.get("score") or ""),
            "vod_content": _text(item.get("description") or ""),
        }

    @staticmethod
    def _values(items):
        return [{"n": name, "v": value} for value, name in items]

    def _filters(self, tid):
        if str(tid) == "67":
            return [{"key": "category_id", "name": "短剧类型",
                     "value": self._values(SHORT_CATEGORIES)}]
        return [
            {"key": "area", "name": "地区", "value": self._values(AREAS)},
            {"key": "year", "name": "年代", "value": self._values(YEARS)},
            {"key": "sort", "name": "排序", "value": self._values(SORTS)},
        ]

    @staticmethod
    def _dump(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def _empty_list():
        return {"list": []}

    def homeContent(self, filter):
        return self._dump({
            "class": CLASSES,
            "filters": {x["type_id"]: self._filters(x["type_id"]) for x in CLASSES},
        })

    def homeVideoContent(self):
        try:
            data = self._json("/api/dyTag/list", {"category_id": 88})
            videos = []
            for group in self._data_list(data):
                if isinstance(group, dict):
                    for item in group.get("dataList") or []:
                        vod = self._vod(item, "1")
                        if vod:
                            videos.append(vod)
            return self._dump({"list": videos})
        except Exception as exc:
            self._log_error(exc)
            return self._dump(self._empty_list())

    def categoryContent(self, tid, pg, filter, extend):
        page = _page(pg)
        ext = extend if isinstance(extend, dict) else {}
        try:
            if str(tid) == "67":
                params = {
                    "fcate_pid": ext.get("fcate_pid") or tid,
                    "category_id": ext.get("category_id") or "0",
                    "sort": ext.get("sort") or "update",
                    "page": page,
                }
                data = self._json("/api/crumb/shortList", params)
            else:
                params = {
                    "fcate_pid": ext.get("fcate_pid") or tid,
                    "category_id": ext.get("category_id") or "0",
                    "area": ext.get("area") or "0",
                    "year": ext.get("year") or "0",
                    "type": ext.get("type") or "0",
                    "sort": ext.get("sort") or "update",
                    "page": page,
                }
                data = self._json("/api/crumb/list", params)
            result = []
            for item in self._data_list(data):
                vod = self._vod(item, tid)
                if vod:
                    result.append(vod)
            return self._dump({
                "list": result, "page": page, "pagecount": 9999,
                "limit": len(result), "total": 9999 * max(1, len(result)),
            })
        except Exception as exc:
            self._log_error(exc)
            return self._dump({
                "list": [], "page": page, "pagecount": 0, "limit": 0, "total": 0,
            })

    def searchContent(self, key, quick, pg="1"):
        page = _page(pg)
        try:
            data = self._json("/api/v2/search/videoV2", {
                "key": _text(key), "category_id": 88,
                "page": page, "pageSize": 20,
            })
            result = []
            for item in self._data_list(data):
                vod = self._vod(item)
                if vod:
                    result.append(vod)
            return self._dump({
                "list": result, "page": page, "pagecount": 9999,
                "limit": len(result), "total": 9999 * max(1, len(result)),
            })
        except Exception as exc:
            self._log_error(exc)
            return self._dump({"list": [], "page": page, "pagecount": 0,
                                "limit": 0, "total": 0})

    @staticmethod
    def _decode_id(value):
        raw = _text(value)
        parts = raw.split("$$$")
        if len(parts) >= 4:
            return parts[0], parts[1], parts[2], parts[3]
        return raw, "", "", "1"

    @staticmethod
    def _as_text(value):
        if isinstance(value, list):
            result = []
            for item in value:
                if isinstance(item, dict):
                    result.append(_text(item.get("name") or item.get("title") or ""))
                elif item:
                    result.append(_text(item))
            return ",".join(x for x in result if x)
        if isinstance(value, dict):
            return _text(value.get("title") or value.get("name") or "")
        return _text(value)

    def detailContent(self, ids):
        raw_id = ids[0] if isinstance(ids, (list, tuple)) and ids else ids
        vid, saved_name, saved_pic, tid = self._decode_id(raw_id)
        try:
            if str(tid) == "67":
                response = self._json("/api/detail", {"vid": vid})
                node = response.get("data") or {}
                if isinstance(node, list):
                    node = node[0] if node else {}
                episodes = []
                for index, ep in enumerate(node.get("playlist") or []):
                    if isinstance(ep, dict) and ep.get("url"):
                        title = _text(ep.get("title") or ("第%d集" % (index + 1)))
                        episodes.append(title.replace("$", " ") + "$" + _text(ep["url"]))
                sources = [("常规线路", "#".join(episodes))] if episodes else []
            else:
                response = self._json("/api/video/detailv2", {"id": vid})
                node = response.get("data") or {}
                if isinstance(node, list):
                    node = node[0] if node else {}
                sources = []
                groups = node.get("source_list_source") or [] if isinstance(node, dict) else []
                for group in groups:
                    if not isinstance(group, dict):
                        continue
                    episodes = []
                    for index, ep in enumerate(group.get("source_list") or []):
                        if not isinstance(ep, dict) or not ep.get("url"):
                            continue
                        url = _text(ep["url"])
                        if url.lower().startswith("ftp"):
                            url = "tvbox-xg:" + url
                        title = _text(ep.get("source_name") or ("第%d集" % (index + 1)))
                        episodes.append(title.replace("$", " ") + "$" + url)
                    if episodes:
                        sources.append((_text(group.get("name") or "线路"), "#".join(episodes)))

            if not isinstance(node, dict) or not node:
                return self._dump(self._empty_list())
            vod = {
                "vod_id": _text(raw_id),
                "vod_name": _text(node.get("title") or saved_name),
                "vod_pic": self._image(node.get("path") or node.get("cover_image") or
                                       node.get("thumbnail") or saved_pic),
                "vod_content": _text(node.get("description") or ""),
                "vod_year": self._as_text(node.get("year")),
                "vod_area": self._as_text(node.get("area")),
                "vod_actor": self._as_text(node.get("actors")),
                "vod_director": self._as_text(node.get("directors")),
                "type_name": self._as_text(node.get("types")),
            }
            if sources:
                vod["vod_play_from"] = "$$$".join(x[0] for x in sources)
                vod["vod_play_url"] = "$$$".join(x[1] for x in sources)
            return self._dump({"list": [vod]})
        except Exception as exc:
            self._log_error(exc)
            return self._dump(self._empty_list())

    def playerContent(self, flag, id, vipFlags):
        url = _text(id)
        if url.startswith("tvbox-xg:"):
            result = {"parse": 0, "playUrl": "", "url": url,
                      "header": {"User-Agent": UA}}
        elif url.startswith(("http://", "https://")):
            result = {"parse": 0, "playUrl": "", "url": url,
                      "header": {"User-Agent": UA}}
        else:
            result = {"parse": 1, "playUrl": "", "url": url,
                      "header": {"User-Agent": UA}}
        return self._dump(result)

    def localProxy(self, param):
        return [404, "text/plain", "not supported"]
