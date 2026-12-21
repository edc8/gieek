from urllib.parse import quote, urljoin
import json
import re

from base.spider import Spider

UA = (
    "Mozilla/5.0 (Linux; Android 9; V2196A Build/PQ3A.190705.08211809; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/91.0.4472.114 "
    "Mobile Safari/537.36;webank/h5face;webank/1.0;netType:NETWORK_WIFI;"
    "appVersion:416;packageName:com.jp3.xg3"
)

# DNS TXT 种子（与官方 Java csp_Jianpian 一致）
DNS_TXT_URL = "https://dns.alidns.com/resolve?name=swrdsfeiujo25sw.cc&type=TXT"
FALLBACK_HOSTS = [
    "https://ev5356.970xw.com",
]


class Spider(Spider):

    def init(self, extend=""):
        self.base = ""
        self.img_domain = ""
        self.extend_raw = (extend or "").strip()

        # 1) extend 强制站点
        site = ""
        if self.extend_raw.startswith("{"):
            try:
                data = json.loads(self.extend_raw)
                site = (data.get("site") or data.get("url") or data.get("host") or "").rstrip("/")
            except Exception as e:
                self.log("extend 解析失败: %r" % (e,))
        elif self.extend_raw.startswith("http"):
            site = self.extend_raw.rstrip("/")

        if site:
            self.base = site
            self._load_img_domain()
            self.log("init: forced site=%s img=%s" % (self.base, self.img_domain))
            return

        # 2) DNS TXT 动态域名（官方逻辑）
        domains = self._resolve_domains()
        for d in domains:
            d = d.strip().strip('"').strip()
            if not d:
                continue
            candidate = "https://wangerniu." + d
            if self._try_host(candidate):
                self.base = candidate
                self.log("init: site=%s img=%s" % (self.base, self.img_domain))
                return

        # 3) 历史兜底
        for h in FALLBACK_HOSTS:
            if self._try_host(h):
                self.base = h
                self.log("init: fallback site=%s img=%s" % (self.base, self.img_domain))
                return

        self.log("init: 所有域名均不可达，请用 ext 指定 site")

    # ------------------------------------------------------------------
    # 网络 / 域名
    # ------------------------------------------------------------------

    def _headers(self):
        h = {"User-Agent": UA}
        if self.base:
            h["Referer"] = self.base + "/"
        return h

    def _get(self, url, params=None):
        if not url:
            return None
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
                if code and code != 200:
                    self.log("status %s: %s" % (code, url))
                    return None
                if hasattr(r, "json"):
                    return r.json()
                text = getattr(r, "text", "") or ""
                return json.loads(text) if text else None
        except Exception as e:
            self.log("fetch fail %s: %r" % (url, e))
        return None

    def _get_text(self, url):
        headers = self._headers()
        try:
            if hasattr(self, "net") and self.net is not None:
                r = self.net.req(url, {"headers": headers, "timeout": 12000})
                if isinstance(r, dict):
                    return r.get("body") or r.get("content") or ""
                return str(r or "")
        except Exception:
            pass
        try:
            if hasattr(self, "fetch"):
                r = self.fetch(url, headers=headers)
                return getattr(r, "text", "") or ""
        except Exception:
            pass
        return ""

    def _resolve_domains(self):
        """解析阿里 DNS TXT，返回候选二级域名列表。"""
        try:
            raw = self._get_text(DNS_TXT_URL)
            if not raw:
                # 无 net 时用标准库兜底（仅本地/调试）
                try:
                    import urllib.request
                    req = urllib.request.Request(DNS_TXT_URL, headers={"User-Agent": UA})
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        raw = resp.read().decode("utf-8", "replace")
                except Exception as e:
                    self.log("dns txt fail: %r" % (e,))
                    return []
            data = json.loads(raw) if isinstance(raw, str) else raw
            answers = data.get("Answer") or []
            if not answers:
                return []
            txt = answers[0].get("data") or ""
            txt = txt.replace('"', "").strip()
            return [x.strip() for x in txt.split(",") if x.strip()]
        except Exception as e:
            self.log("resolve domains: %r" % (e,))
            return []

    def _try_host(self, host):
        try:
            data = self._get(host + "/api/appAuthConfig")
            if not data or not isinstance(data, dict):
                return False
            d = data.get("data") or {}
            img = d.get("imgDomain") or d.get("img_domain") or ""
            if img:
                if not str(img).startswith("http"):
                    img = "https://" + str(img).lstrip("/")
                self.img_domain = img.rstrip("/")
            return True
        except Exception:
            return False

    def _load_img_domain(self):
        if not self.base:
            return
        data = self._get(self.base + "/api/appAuthConfig")
        if data and isinstance(data, dict):
            d = data.get("data") or {}
            img = d.get("imgDomain") or d.get("img_domain") or ""
            if img:
                if not str(img).startswith("http"):
                    img = "https://" + str(img).lstrip("/")
                self.img_domain = img.rstrip("/")

    def _pic(self, path):
        p = (path or "").strip()
        if not p:
            return ""
        if p.startswith("//"):
            p = "https:" + p
        if p.startswith("http"):
            return p
        base = self.img_domain or self.base or ""
        if base:
            return urljoin(base + "/", p.lstrip("/"))
        return p

    # ------------------------------------------------------------------
    # 字段映射
    # ------------------------------------------------------------------

    def _vod_item(self, row):
        if not isinstance(row, dict):
            return None
        vid = row.get("id") or row.get("video_id") or row.get("vod_id") or ""
        if not vid:
            return None
        name = (row.get("title") or row.get("name") or row.get("vod_name") or "").strip()
        pic = row.get("path") or row.get("thumbnail") or row.get("pic") or row.get("cover") or row.get("vod_pic") or ""
        remarks = (
            row.get("score")
            or row.get("mask")
            or row.get("rating")
            or row.get("remark")
            or row.get("vod_remarks")
            or ""
        )
        return {
            "vod_id": str(vid),
            "vod_name": name,
            "vod_pic": self._pic(pic),
            "vod_remarks": str(remarks).strip(),
        }

    def _detail_from_data(self, data):
        """detailv2 的 data 节点 → 详情 dict。"""
        if not isinstance(data, dict):
            return None
        item = self._vod_item(data) or {
            "vod_id": str(data.get("id") or ""),
            "vod_name": (data.get("title") or "").strip(),
            "vod_pic": self._pic(data.get("path") or data.get("thumbnail") or ""),
            "vod_remarks": str(data.get("score") or data.get("mask") or "").strip(),
        }

        # 简介 / 元数据（兼容多种字段名）
        content = data.get("description") or data.get("desc") or data.get("content") or data.get("vod_content") or ""
        if hasattr(self, "removeHtmlTags"):
            try:
                content = self.removeHtmlTags(content)
            except Exception:
                content = re.sub(r"<[^>]+>", "", str(content))
        else:
            content = re.sub(r"<[^>]+>", "", str(content))

        item.update({
            "type_name": data.get("types") or data.get("type_name") or data.get("category") or "",
            "vod_year": str(data.get("year") or data.get("vod_year") or ""),
            "vod_area": data.get("area") or data.get("vod_area") or "",
            "vod_actor": data.get("actors") or data.get("actor") or data.get("vod_actor") or "",
            "vod_director": data.get("directors") or data.get("director") or data.get("vod_director") or "",
            "vod_content": content,
        })

        # 播放线路：优先官方 getVodFrom / getVodUrl 对应字段
        play_from, play_url = self._build_play(data)
        item["vod_play_from"] = play_from
        item["vod_play_url"] = play_url
        return item

    def _build_play(self, data):
        """
        从详情 data 拼 $$$ / # / $ 播放串。
        常见结构：
          - source_list / playlist / video_list / source
          - 每线路: name + list[{name/title, url/play_url/bturl}]
        若拿不到线路，尝试直接取 bt 磁力 / 直链。
        """
        sources = (
            data.get("source_list")
            or data.get("playlist")
            or data.get("play_list")
            or data.get("video_list")
            or data.get("source")
            or data.get("sources")
            or []
        )
        if isinstance(sources, dict):
            sources = [sources]

        from_names = []
        url_groups = []

        for src in sources:
            if not isinstance(src, dict):
                continue
            name = (src.get("name") or src.get("source_name") or src.get("line") or "线路").strip() or "线路"
            eps = (
                src.get("list")
                or src.get("episodes")
                or src.get("urls")
                or src.get("items")
                or []
            )
            if isinstance(eps, dict):
                eps = list(eps.values()) if eps else []
            parts = []
            for i, ep in enumerate(eps or []):
                if isinstance(ep, str):
                    # 可能是 "集名$url"
                    if "$" in ep:
                        parts.append(ep.replace("#", "＃"))
                    else:
                        parts.append("第%d集$%s" % (i + 1, ep))
                    continue
                if not isinstance(ep, dict):
                    continue
                ep_name = (
                    ep.get("name")
                    or ep.get("title")
                    or ep.get("ep")
                    or ("第%d集" % (i + 1))
                )
                ep_name = str(ep_name).replace("#", "＃").replace("$", "＄")
                ep_url = (
                    ep.get("url")
                    or ep.get("play_url")
                    or ep.get("bturl")
                    or ep.get("magnet")
                    or ep.get("path")
                    or ep.get("id")
                    or ""
                )
                if not ep_url:
                    continue
                parts.append("%s$%s" % (ep_name, ep_url))
            if parts:
                from_names.append(name)
                url_groups.append("#".join(parts))

        # 兜底：单条磁力 / 直链字段
        if not from_names:
            single = (
                data.get("bturl")
                or data.get("magnet")
                or data.get("url")
                or data.get("play_url")
                or data.get("download_url")
                or ""
            )
            if single:
                from_names = ["边下边播"]
                url_groups = ["正片$%s" % single]

        if not from_names:
            return "", ""
        return "$$$".join(from_names), "$$$".join(url_groups)

    # ------------------------------------------------------------------
    # 契约方法（返回 dict）
    # ------------------------------------------------------------------

    def homeContent(self, filter):
        classes = [
            {"type_id": "1", "type_name": "电影"},
            {"type_id": "2", "type_name": "电视剧"},
            {"type_id": "3", "type_name": "动漫"},
            {"type_id": "4", "type_name": "综艺"},
            {"type_id": "50", "type_name": "纪录片"},
            {"type_id": "99", "type_name": "Netflix"},
        ]
        result = {"class": classes, "list": []}

        # 筛选（与官方 JAR 对齐）
        if filter:
            area_vals = [
                {"n": "全部", "v": "0"},
                {"n": "国产", "v": "1"},
                {"n": "香港", "v": "2"},
                {"n": "台湾", "v": "3"},
                {"n": "美国", "v": "4"},
                {"n": "韩国", "v": "5"},
                {"n": "日本", "v": "6"},
                {"n": "其他", "v": "7"},
            ]
            year_vals = [{"n": "全部", "v": "0"}] + [
                {"n": str(y), "v": str(y)} for y in range(2026, 1999, -1)
            ]
            sort_vals = [
                {"n": "最新", "v": "updata"},
                {"n": "最热", "v": "hot"},
                {"n": "评分", "v": "rating"},
            ]
            filters = {}
            for c in classes:
                tid = c["type_id"]
                if tid in ("50", "99"):
                    continue
                filters[tid] = [
                    {"key": "area", "name": "地区", "value": area_vals},
                    {"key": "year", "name": "年份", "value": year_vals},
                    {"key": "by", "name": "排序", "value": sort_vals},
                ]
            result["filters"] = filters
        return result

    def homeVideoContent(self):
        if not self.base:
            return {"list": []}
        data = self._get(self.base + "/api/slide/list", {"pos_id": "88"})
        items = []
        rows = []
        if isinstance(data, dict):
            rows = data.get("data") or data.get("list") or []
        if isinstance(rows, list):
            for r in rows:
                # 部分接口 data 里再嵌 dataList
                if isinstance(r, dict) and r.get("dataList"):
                    for sub in r["dataList"]:
                        v = self._vod_item(sub)
                        if v:
                            items.append(v)
                else:
                    v = self._vod_item(r)
                    if v:
                        items.append(v)
        return {"list": items[:30]}

    def categoryContent(self, tid, pg, filter, extend):
        if not self.base:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 20, "total": 0}
        pg = str(pg or "1")
        tid = str(tid or "1")
        extend = extend or {}
        items = []

        # 纪录片 / Netflix 走 dyTag
        if tid in ("50", "99", "111"):
            data = self._get(
                self.base + "/api/dyTag/list",
                {"category_id": tid, "page": pg},
            )
            rows = []
            if isinstance(data, dict):
                rows = data.get("data") or []
            for r in rows or []:
                if isinstance(r, dict) and r.get("dataList"):
                    for sub in r["dataList"]:
                        v = self._vod_item(sub)
                        if v:
                            items.append(v)
                else:
                    v = self._vod_item(r)
                    if v:
                        items.append(v)
        else:
            area = str(extend.get("area") or "0")
            year = str(extend.get("year") or "0")
            by = str(extend.get("by") or "updata")
            data = self._get(
                self.base + "/api/crumb/list",
                {
                    "fcate_pid": tid,
                    "area": area,
                    "year": year,
                    "type": "0",
                    "sort": by,
                    "page": pg,
                    "category_id": "",
                },
            )
            rows = []
            if isinstance(data, dict):
                rows = data.get("data") or data.get("list") or []
            for r in rows or []:
                v = self._vod_item(r)
                if v:
                    items.append(v)

        page = int(pg) if str(pg).isdigit() else 1
        # 荐片接口常不给总数，有下一页就 +1
        pagecount = page + 1 if items else page
        return {
            "list": items,
            "page": page,
            "pagecount": pagecount,
            "limit": 24,
            "total": 0,
        }

    def detailContent(self, ids):
        if not self.base:
            return {"list": []}
        if isinstance(ids, list):
            vid = str(ids[0]) if ids else ""
        else:
            vid = str(ids or "").split(",")[0]
        if not vid:
            return {"list": []}
        data = self._get(self.base + "/api/video/detailv2", {"id": vid})
        if not data or not isinstance(data, dict):
            return {"list": []}
        node = data.get("data") if isinstance(data.get("data"), dict) else data
        item = self._detail_from_data(node)
        return {"list": [item] if item else []}

    def searchContent(self, key, quick, pg="1"):
        if not self.base:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 20, "total": 0}
        pg = str(pg or "1")
        data = self._get(
            self.base + "/api/v2/search/videoV2",
            {
                "key": key,
                "category_id": "88",
                "page": pg,
                "pageSize": "20",
            },
        )
        items = []
        rows = []
        if isinstance(data, dict):
            rows = data.get("data") or data.get("list") or []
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
        """
        荐片播放值通常是：
          - 磁力 magnet:?xt=...
          - http(s) 直链 / m3u8
        直接 parse=0 交宿主；header 带 UA+Referer 防盗链。
        """
        url = str(id or "").strip()
        if url.startswith("//"):
            url = "https:" + url
        parse = 0
        # 非媒体后缀且像网页 → 嗅探
        if url and not url.lower().startswith("magnet:") and not any(
            url.lower().endswith(ext) for ext in (".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".m4a")
        ):
            if "http" in url and ("play" in url or "video" in url or "?" in url):
                # 仍优先直链；宿主播不了再改 parse=1
                parse = 0
        return {
            "parse": parse,
            "url": url,
            "header": self._headers(),
        }

    def destroy(self):
        pass
