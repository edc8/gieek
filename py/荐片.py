# -*- coding: utf-8 -*-
"""荐片 Spider - csp_Jianpian 动态域名版，适配蜜蜂/FongMi Python Spider。"""
import json
import random
import string
from urllib.parse import urlencode
from urllib.request import Request, urlopen

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            self.net = None

        def init(self, extend=""):
            return None

        def destroy(self):
            return None

        def isVideoFormat(self, url):
            return False

        def manualVideoCheck(self):
            return False

        def action(self, action):
            return {}

        def localProxy(self, param):
            return [404, "text/plain", ""]

DNS_URL = "https://dns.alidns.com/resolve?name=swrdsfeiujo25sw.cc&type=TXT"
UA = ("Mozilla/5.0 (Linux; Android 7.1.2; V2049A Build/UP1A.231005.007; wv) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/81.0.4044.117 "
      "Mobile Safari/537.36;webank/h5face;webank/1.0;netType:NETWORK_WIFI;"
      "appVersion:422;packageName:com.jp3.xg3")
CLASSES = [{"type_id": "1", "type_name": "电影"},
           {"type_id": "2", "type_name": "电视剧"},
           {"type_id": "3", "type_name": "动漫"},
           {"type_id": "4", "type_name": "综艺"},
           {"type_id": "67", "type_name": "短剧"}]
AREAS = [("0", "全部"), ("1", "国产"), ("3", "中国香港"), ("6", "中国台湾"),
         ("5", "美国"), ("18", "韩国"), ("2", "日本")]
YEARS = [("0", "全部")] + [(str(y), str(y)) for y in range(2026, 2015, -1)]
SORTS = [("hot", "热门"), ("update", "更新"), ("rating", "评分")]
SHORT_CATEGORIES = [("0", "全部"), ("1", "言情"), ("2", "爱情"), ("3", "古装"),
                    ("4", "穿越"), ("5", "神医"), ("6", "都市"), ("7", "逆袭"),
                    ("8", "总裁"), ("9", "家庭"), ("10", "悬疑"), ("11", "其他")]


class Spider(BaseSpider):
    def __init__(self):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self.host, self.image_host, self.extend = "", "", ""

    def init(self, extend=""):
        # 初始化阶段不发网络请求，避免 DNS 超时导致宿主判定加载失败。
        if isinstance(extend, dict):
            self.extend = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                self.extend = json.loads(extend)
            except Exception:
                self.extend = extend
        else:
            self.extend = {}
        return None

    def getDependence(self):
        return ""

    def destroy(self):
        self.host, self.image_host = "", ""
        return None

    def action(self, action):
        return {}

    def getName(self):
        return "荐片"

    def isVideoFormat(self, url):
        value = str(url or "").lower()
        return any(x in value for x in (".m3u8", ".mp4", ".flv", ".mpd"))

    def manualVideoCheck(self):
        return False

    @staticmethod
    def _random_subdomain():
        alphabet = string.ascii_lowercase + string.digits
        return "".join(random.choice(alphabet) for _ in range(6))

    def _request_raw(self, url, timeout=10):
        headers = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
        net = getattr(self, "net", None)
        if net is not None and hasattr(net, "req"):
            response = net.req(url, {"headers": headers,
                                     "timeout": timeout * 1000,
                                     "callTimeout": (timeout + 2) * 1000})
            if not isinstance(response, dict):
                raise RuntimeError("网络模块返回格式异常")
            if response.get("error"):
                raise RuntimeError(str(response.get("error")))
            code = response.get("code")
            try:
                if code is not None and int(code) >= 400:
                    raise RuntimeError("HTTP " + str(code))
            except (TypeError, ValueError):
                pass
            raw = response.get("content", "")
        else:
            request = Request(url, headers=headers)
            with urlopen(request, timeout=timeout) as response:
                raw = response.read()
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        if isinstance(raw, (dict, list)):
            return raw
        if not raw:
            raise RuntimeError("接口返回空内容")
        try:
            return json.loads(raw)
        except Exception:
            return raw

    def _json(self, path, params=None):
        if not self.host:
            self._init_hosts()
        url = self.host.rstrip("/") + path
        if params:
            url += ("&" if "?" in url else "?") + urlencode(params)
        data = self._request_raw(url, 12)
        if isinstance(data, str):
            raise RuntimeError("荐片接口返回非 JSON 数据")
        if isinstance(data, dict):
            status = data.get("status")
            if status not in (None, 0, 1, 200, "0", "1", "200", "success"):
                raise RuntimeError(str(data.get("msg") or data.get("message") or status))
        return data

    def _init_hosts(self):
        if self.host:
            return
        try:
            dns = self._request_raw(DNS_URL, 8)
            answers = dns.get("Answer", []) if isinstance(dns, dict) else []
            domains = []
            for answer in answers:
                value = str(answer.get("data", "")).strip().strip('"').strip("'")
                for domain in value.split(","):
                    domain = domain.strip().strip(".")
                    if domain and "." in domain:
                        domains.append(domain)
            if not domains:
                raise RuntimeError("DNS TXT 未返回可用域名")
            candidates = ["https://" + self._random_subdomain() + "." + d for d in domains]
            for candidate in candidates:
                try:
                    self._request_raw(candidate, 5)
                    self.host = candidate
                    break
                except Exception:
                    continue
            if not self.host:
                self.host = candidates[0]
        except Exception as exc:
            raise RuntimeError("荐片动态域名初始化失败: " + str(exc))
        try:
            config = self._json("/api/v2/settings/resourceDomainConfig")
            data = config.get("data", {}) if isinstance(config, dict) else {}
            image_domains = str(data.get("imgDomain") or "").split(",")
            image = image_domains[1] if len(image_domains) > 1 else image_domains[0]
            image = image.strip()
            if image.startswith(("http://", "https://")):
                self.image_host = image.rstrip("/")
            elif image:
                self.image_host = "https://" + image.strip("/")
        except Exception:
            self.image_host = ""

    def _image(self, path):
        value = str(path or "").strip()
        if not value:
            return ""
        if value.startswith(("http://", "https://")):
            return value
        if value.startswith("/") and self.image_host:
            return self.image_host.rstrip("/") + value
        return value

    @staticmethod
    def _data_list(data):
        if not isinstance(data, dict):
            return []
        value = data.get("data", [])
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
        remarks = item.get("mask") or item.get("score") or ""
        top = item.get("top_category") or {}
        category = str(tid if tid is not None else (top.get("id", "1") if isinstance(top, dict) else "1"))
        return {"vod_id": "%s$$$%s$$$%s$$$%s" % (vid, name, pic, category),
                "vod_name": str(name), "vod_pic": pic, "vod_remarks": str(remarks),
                "vod_content": str(item.get("description") or "")}

    @staticmethod
    def _values(items):
        return [{"n": name, "v": value} for value, name in items]

    def _filters(self, tid):
        if str(tid) == "67":
            return [{"key": "category_id", "name": "短剧类型",
                     "value": self._values(SHORT_CATEGORIES)}]
        return [{"key": "area", "name": "地区", "value": self._values(AREAS)},
                {"key": "year", "name": "年代", "value": self._values(YEARS)},
                {"key": "sort", "name": "排序", "value": self._values(SORTS)}]

    def homeContent(self, filter):
        return {"class": CLASSES,
                "filters": {x["type_id"]: self._filters(x["type_id"]) for x in CLASSES}}

    def homeVideoContent(self):
        data = self._json("/api/dyTag/list", {"category_id": 88})
        videos = []
        for group in self._data_list(data):
            if isinstance(group, dict):
                for item in group.get("dataList") or []:
                    vod = self._vod(item, "1")
                    if vod:
                        videos.append(vod)
        return {"list": videos}

    def categoryContent(self, tid, pg, filter, extend):
        page = max(1, int(pg or 1))
        ext = extend if isinstance(extend, dict) else {}
        if str(tid) == "67":
            params = {"fcate_pid": ext.get("fcate_pid") or tid,
                      "category_id": ext.get("category_id") or "0",
                      "sort": ext.get("sort") or "update", "page": page}
            data = self._json("/api/crumb/shortList", params)
        else:
            params = {"fcate_pid": ext.get("fcate_pid") or tid,
                      "category_id": ext.get("category_id") or "0",
                      "area": ext.get("area") or "0", "year": ext.get("year") or "0",
                      "type": ext.get("type") or "0", "sort": ext.get("sort") or "update",
                      "page": page}
            data = self._json("/api/crumb/list", params)
        result = []
        for item in self._data_list(data):
            vod = self._vod(item, tid)
            if vod:
                result.append(vod)
        return {"list": result, "page": page, "pagecount": 9999,
                "limit": len(result), "total": 9999 * max(1, len(result))}

    def searchContent(self, key, quick, pg="1"):
        page = max(1, int(pg or 1))
        data = self._json("/api/v2/search/videoV2",
                          {"key": str(key or ""), "category_id": 88,
                           "page": page, "pageSize": 20})
        result = []
        for item in self._data_list(data):
            vod = self._vod(item)
            if vod:
                result.append(vod)
        return {"list": result, "page": page, "pagecount": 9999,
                "limit": len(result), "total": 9999 * max(1, len(result))}

    @staticmethod
    def _decode_id(value):
        raw = str(value or "")
        parts = raw.split("$$$")
        return (parts[0], parts[1], parts[2], parts[3]) if len(parts) >= 4 else (raw, "", "", "1")

    @staticmethod
    def _as_text(value):
        if isinstance(value, list):
            names = []
            for item in value:
                if isinstance(item, dict):
                    names.append(str(item.get("name") or item.get("title") or ""))
                elif item:
                    names.append(str(item))
            return ",".join(x for x in names if x)
        if isinstance(value, dict):
            return str(value.get("title") or value.get("name") or "")
        return str(value or "")

    def detailContent(self, ids):
        raw_id = ids[0] if isinstance(ids, (list, tuple)) else ids
        vid, saved_name, saved_pic, tid = self._decode_id(raw_id)
        if str(tid) == "67":
            response = self._json("/api/detail", {"vid": vid})
            node = response.get("data", {}) if isinstance(response, dict) else {}
            if isinstance(node, list):
                node = node[0] if node else {}
            episodes = []
            for index, ep in enumerate(node.get("playlist") or []):
                if isinstance(ep, dict) and ep.get("url"):
                    title = str(ep.get("title") or ("第%d集" % (index + 1)))
                    episodes.append(title.replace("$", " ") + "$" + str(ep["url"]))
            sources = [("常规线路", "#".join(episodes))] if episodes else []
        else:
            response = self._json("/api/video/detailv2", {"id": vid})
            node = response.get("data", {}) if isinstance(response, dict) else {}
            if isinstance(node, list):
                node = node[0] if node else {}
            sources = []
            for group in (node.get("source_list_source") or []) if isinstance(node, dict) else []:
                if not isinstance(group, dict):
                    continue
                episodes = []
                for index, ep in enumerate(group.get("source_list") or []):
                    if not isinstance(ep, dict) or not ep.get("url"):
                        continue
                    url = str(ep["url"])
                    if url.lower().startswith("ftp"):
                        url = "tvbox-xg:" + url
                    title = str(ep.get("source_name") or ("第%d集" % (index + 1)))
                    episodes.append(title.replace("$", " ") + "$" + url)
                if episodes:
                    sources.append((str(group.get("name") or "线路"), "#".join(episodes)))
        if not isinstance(node, dict) or not node:
            return {"list": []}
        vod = {"vod_id": str(raw_id),
               "vod_name": str(node.get("title") or saved_name or ""),
               "vod_pic": self._image(node.get("path") or node.get("cover_image") or
                                      node.get("thumbnail") or saved_pic),
               "vod_content": str(node.get("description") or ""),
               "vod_year": self._as_text(node.get("year")),
               "vod_area": self._as_text(node.get("area")),
               "vod_actor": self._as_text(node.get("actors")),
               "vod_director": self._as_text(node.get("directors")),
               "type_name": self._as_text(node.get("types"))}
        if sources:
            vod["vod_play_from"] = "$$$".join(x[0] for x in sources)
            vod["vod_play_url"] = "$$$".join(x[1] for x in sources)
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id or "")
        if url.startswith("tvbox-xg:"):
            return {"parse": 0, "playUrl": "", "url": url, "header": {"User-Agent": UA}}
        if url.startswith(("http://", "https://")):
            return {"parse": 0, "playUrl": "", "url": url, "header": {"User-Agent": UA}}
        return {"parse": 1, "playUrl": "", "url": url, "header": {"User-Agent": UA}}

    def localProxy(self, param):
        return [404, "text/plain", "not supported"]
