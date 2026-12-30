# -*- coding: utf-8 -*-
"""独播库 Python Spider，按 FongMi/CatVodSpider Python 接口实现。

数据接口来自用户提供的独播库 JS：api.dbokutv.com。
所有 HTTP 请求统一通过宿主 self.net 发出，适配蜜蜂/FongMi 运行环境。
"""

import base64
import json
import random
import string
import time
from urllib.parse import quote

from base.spider import Spider as BaseSpider


API_HOST = "https://api.dbokutv.com"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.duboku.tv/",
}
PLAY_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Origin": "https://w.duboku.io",
    "Referer": "https://w.duboku.io/",
}
CLASSES = [
    {"type_id": "2", "type_name": "连续剧"},
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
]


def _b64_encode(text):
    raw = str(text).encode("utf-8")
    return base64.b64encode(raw).decode("ascii").replace("=", ".")


def _b64_decode(text):
    value = str(text or "").replace(".", "=").replace("=", "")
    if not value:
        return ""
    value += "=" * ((4 - len(value) % 4) % 4)
    try:
        raw = base64.b64decode(value, validate=False)
        return raw.decode("latin-1")
    except Exception:
        return ""


def decode_data(data):
    """还原 JS decodeData：每 10 字符分段倒序，再做 Base64 解码。"""
    if not isinstance(data, str) or not data:
        return ""
    source = data.replace("'", "").replace('"', "").strip()
    if not source:
        return ""
    chunks = [source[i:i + 10][::-1] for i in range(0, len(source), 10)]
    return _b64_decode("".join(chunks))


class Spider(BaseSpider):
    def getName(self):
        return "独播库"
    def getDependence(self):
        return []
    def __init__(self):
        super().__init__()
        self.extend = {}

    def init(self, extend=""):
        if isinstance(extend, str) and extend.strip():
            try:
                self.extend = json.loads(extend)
            except Exception:
                self.extend = {}
        elif isinstance(extend, dict):
            self.extend = extend
        return None

    @staticmethod
    def _random_text(length):
        alphabet = string.ascii_letters + string.digits
        return "".join(random.choice(alphabet) for _ in range(length))

    def _signed_url(self, path):
        timestamp = str(int(time.time()))
        number = random.randint(0, 800000000)
        combined = str(number + 100000000) + str(900000000 - number)
        interleaved = "".join(
            combined[i] + timestamp[i]
            for i in range(min(len(combined), len(timestamp)))
        )
        interleaved += combined[min(len(combined), len(timestamp)):]
        interleaved += timestamp[min(len(combined), len(timestamp)):]
        ssid = _b64_encode(interleaved)
        connector = "&" if "?" in path else "?"
        return (
            API_HOST + path + connector
            + "sign=" + self._random_text(60)
            + "&token=" + self._random_text(38)
            + "&ssid=" + ssid
        )

    def _request_json(self, path, extra_query=None):
        url = self._signed_url(path)
        if extra_query:
            url += "&" + extra_query
        response = self.net.req(url, {
            "headers": HEADERS,
            "timeout": 15000,
            "callTimeout": 15000,
        })
        if not isinstance(response, dict):
            raise RuntimeError("独播库接口返回格式异常")
        if response.get("error"):
            raise RuntimeError(str(response["error"]))
        code = response.get("code", 200)
        if code and not (200 <= int(code) < 300):
            raise RuntimeError("独播库接口 HTTP " + str(code))
        content = response.get("content", "")
        if isinstance(content, bytes):
            content = content.decode("utf-8", "replace")
        if not content:
            raise RuntimeError("独播库接口返回空数据")
        try:
            return json.loads(content)
        except Exception as exc:
            raise RuntimeError("独播库接口 JSON 解析失败: " + str(exc))

    @staticmethod
    def _video(item):
        if not isinstance(item, dict):
            return None
        video_id = decode_data(item.get("DId") or item.get("DuId"))
        name = item.get("Name") or ""
        if not video_id or not name:
            return None
        return {
            "vod_id": video_id,
            "vod_name": name,
            "vod_pic": decode_data(item.get("TnId")),
            "vod_remarks": item.get("Tag") or "",
        }

    def homeContent(self, filter):
        return {"class": CLASSES, "filters": {}}

    def homeVideoContent(self):
        data = self._request_json("/home")
        videos = []
        groups = data if isinstance(data, list) else data.get("List", data.get("list", []))
        if isinstance(groups, list):
            for group in groups:
                if not isinstance(group, dict):
                    continue
                for item in group.get("VodList") or []:
                    video = self._video(item)
                    if video:
                        videos.append(video)
        return {"list": videos}

    def categoryContent(self, tid, pg, filter, extend):
        page = max(1, int(pg or 1))
        page_part = "" if page == 1 else str(page)
        path = "/vodshow/{}--------{}---".format(tid, page_part)
        data = self._request_json(path)
        raw_list = data.get("VodList", []) if isinstance(data, dict) else []
        videos = [v for v in (self._video(x) for x in raw_list) if v]
        page_count = page
        try:
            for item in data.get("PaginationList", []) or []:
                if item.get("Type") == "StartEnd":
                    parts = decode_data(item.get("PId") or item.get("PuId")).split("-")
                    if len(parts) > 8:
                        page_count = int(parts[8])
                elif item.get("Type") == "ShortPage":
                    page_count = int(str(item.get("Name", "")).split("/")[1])
        except (ValueError, IndexError, TypeError):
            pass
        return {
            "page": page,
            "pagecount": max(page, page_count),
            "limit": len(videos),
            "total": len(videos) if page_count <= page else page_count * max(1, len(videos)),
            "list": videos,
        }

    def detailContent(self, ids):
        video_id = ids[0] if isinstance(ids, (list, tuple)) else ids
        data = self._request_json(str(video_id))
        playlist = []
        for item in data.get("Playlist", []) or []:
            episode_name = item.get("EpisodeName") or "正片"
            episode_url = decode_data(item.get("VId"))
            if episode_url:
                playlist.append(episode_name + "$" + episode_url)
        vod = {
            "vod_id": str(video_id),
            "vod_name": data.get("Name") or "",
            "vod_pic": decode_data(data.get("TnId")),
            "vod_remarks": "评分：" + str(data.get("Rating") or "未知"),
            "vod_year": str(data.get("ReleaseYear") or ""),
            "vod_area": data.get("Region") or "",
            "vod_actor": ",".join(data.get("Actor", [])) if isinstance(data.get("Actor"), list) else (data.get("Actor") or ""),
            "vod_director": data.get("Director") or "",
            "vod_content": data.get("Description") or "",
            "type_name": ",".join(x for x in [data.get("Genre"), data.get("Scenario")] if x),
            "vod_play_from": "独播库",
            "vod_play_url": "#".join(playlist),
        }
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        keyword = quote(str(key or ""), safe="")
        data = self._request_json("/vodsearch", "wd=" + keyword)
        if isinstance(data, dict):
            data = data.get("list", data.get("VodList", []))
        videos = [v for v in (self._video(x) for x in (data or [])) if v]
        return {"page": int(pg or 1), "pagecount": 1, "limit": len(videos), "list": videos}

    def playerContent(self, flag, id, vipFlags):
        data = self._request_json(str(id))
        play_url = decode_data(data.get("HId"))
        if not play_url:
            raise RuntimeError("独播库未返回有效播放地址")
        return {"parse": 0, "url": play_url, "header": PLAY_HEADERS}

    def isVideoFormat(self, url):
        value = str(url or "").lower()
        return any(ext in value for ext in (".m3u8", ".mp4", ".mpd"))

    def manualVideoCheck(self):
        return False
