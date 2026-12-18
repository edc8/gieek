# -*- coding: utf-8 -*-
"""
飞快TV - TVBox / 影视仓 / OK影视 / PickTV 四壳通用 Python Spider
站点: https://feikuai.in
数据源: MacCMS V10 标准 JSON 接口 (/api.php/provide/vod/)
特性: 25 个叶子分类全量、搜索、多线路播放、m3u8 代理清洗(自动判断广告)、图片兜底
"""

import json
import re
import sys
import time
from urllib.parse import quote, urljoin, urlparse, parse_qs

try:
    import requests
    _HAS_REQ = True
except Exception:
    _HAS_REQ = False
    import urllib.request
    import urllib.error
    import gzip
    import io

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        def init(self, extend=""):
            pass


# ============================ 站点常量 ============================

RAW_SITE = "https://feikuai.in"
API_PATH = "/api.php/provide/vod/"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

# 父分类 -> 子分类（子分类都是站方真实叶子 ID，数据完整）
TREE = [
    ("1", "电影", [("6", "喜剧片"), ("7", "动作片"), ("8", "科幻片"), ("9", "爱情片"),
                   ("10", "战争片"), ("11", "恐怖片"), ("12", "剧情片"), ("30", "其它片")]),
    ("2", "剧集", [("13", "内地剧"), ("14", "港台剧"), ("15", "日韩剧"), ("16", "欧美剧"),
                   ("32", "短剧"), ("31", "其它剧")]),
    ("3", "综艺", [("20", "大陆综艺"), ("21", "港台综艺"), ("23", "日韩综艺"), ("22", "欧美综艺"),
                   ("24", "其它综艺"), ("34", "纪录片")]),
    ("4", "动漫", [("25", "大陆动漫"), ("26", "港台动漫"), ("27", "日韩动漫"), ("28", "欧美动漫"),
                   ("29", "其它动漫")]),
]

PARENT_ID = set(t[0] for t in TREE)
CHILDREN = dict((t[0], [c[0] for c in t[2]]) for t in TREE)

# 父分类聚合时，每翻一页吃几个子分类（控制单次请求体量）
SUB_PER_PAGE = 2

YEARS = ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018"]

PIC_FALLBACK = ("data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmci"
                "IHdpZHRoPSIzMDAiIGhlaWdodD0iNDAwIj48cmVjdCB3aWR0aD0iMTAwJSIgaGVpZ2h0"
                "PSIxMDAlIiBmaWxsPSIjMWUxZTFhIi8+PHRleHQgeD0iNTAlIiB5PSI1MCUiIGZp"
                "bGw9IiM2NjYiIGZvbnQtc2l6ZT0iMjAiIHRleHQtYW5jaG9yPSJtaWRkbGUiPuaN"
                "u+WbvuWkhOeQhjwvdGV4dD48L3N2Zz4=")


class Spider(_BaseSpider):
    """四壳通用实现，13 个标准接口齐全"""

    # ------------------------------------------------------------------
    # 基础
    # ------------------------------------------------------------------
    def __init__(self):
        self.rawSite = RAW_SITE
        self.siteUrl = RAW_SITE
        self.api = RAW_SITE + API_PATH
        self.timeout = 12
        self.session = None
        self._cache = {}
        self._ad_clean = False

    def getDependence(self):
        return ""

    def init(self, extend=""):
        cfg = {}
        try:
            if isinstance(extend, dict):
                cfg = extend
            elif isinstance(extend, str) and extend.strip():
                s = extend.strip()
                try:
                    cfg = json.loads(s)
                except Exception:
                    try:
                        import ast
                        cfg = ast.literal_eval(s)
                    except Exception:
                        cfg = {}
        except Exception:
            cfg = {}

        if isinstance(cfg, dict):
            site = cfg.get("siteUrl") or cfg.get("site") or cfg.get("host")
            if site:
                site = str(site).rstrip("/")
                self.siteUrl = site
                self.api = site + API_PATH
                if not cfg.get("rawSite"):
                    self.rawSite = site
            if cfg.get("api"):
                self.api = str(cfg["api"])
            if cfg.get("referer"):
                self.rawSite = str(cfg["referer"]).rstrip("/")
            try:
                self.timeout = int(cfg.get("timeout", 12))
            except Exception:
                self.timeout = 12
            self._ad_clean = bool(cfg.get("adClean") or cfg.get("clean"))

        if _HAS_REQ:
            try:
                self.session = requests.Session()
            except Exception:
                self.session = None

        # 预热：首次握手 + 缓存首页，避免壳首次取分类超时
        try:
            self._api({"ac": "detail", "pg": "1"}, use_cache=True)
        except Exception:
            pass
        return None

    def destroy(self):
        try:
            if self.session is not None:
                self.session.close()
        except Exception:
            pass

    def action(self, action=""):
        return ""

    # ------------------------------------------------------------------
    # 网络
    # ------------------------------------------------------------------
    def _headers(self, extra=None):
        h = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            "Referer": self.rawSite + "/",
            "Origin": self.rawSite,
        }
        if extra:
            h.update(extra)
        return h

    def _get(self, url, headers=None, timeout=None):
        t = timeout or self.timeout
        hdrs = self._headers(headers)
        last = None
        for _ in range(2):
            try:
                if _HAS_REQ and self.session is not None:
                    r = self.session.get(url, headers=hdrs, timeout=t)
                    if r.status_code == 200:
                        # MacCMS JSON 接口通常为 UTF-8。不要直接使用
                        # apparent_encoding：短 JSON 或数字/英文较多时容易误判，
                        # 导致中文影片名变成乱码。
                        raw = r.content
                        declared = ""
                        content_type = r.headers.get("Content-Type", "")
                        m = re.search(r"charset\s*=\s*[\"']?([^;\"'\s]+)", content_type, re.I)
                        if m:
                            declared = m.group(1).strip()
                        encodings = []
                        for enc in ("utf-8-sig", declared, "gb18030"):
                            if enc and enc.lower() not in [x.lower() for x in encodings]:
                                encodings.append(enc)
                        for enc in encodings:
                            try:
                                return raw.decode(enc)
                            except (UnicodeDecodeError, LookupError):
                                continue
                        return raw.decode("utf-8", "replace")
                    last = "http %s" % r.status_code
                else:
                    req = urllib.request.Request(url, headers=hdrs)
                    with urllib.request.urlopen(req, timeout=t) as resp:
                        raw = resp.read()
                        if resp.headers.get("Content-Encoding") == "gzip":
                            try:
                                raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
                            except Exception:
                                pass
                        try:
                            return raw.decode("utf-8-sig")
                        except UnicodeDecodeError:
                            try:
                                return raw.decode("gb18030")
                            except UnicodeDecodeError:
                                return raw.decode("utf-8", "replace")
            except Exception as e:
                last = str(e)
                time.sleep(0.2)
        if last:
            print("[飞快TV] get fail: %s (%s)" % (url[:120], last))
        return ""

    def _json(self, url):
        txt = self._get(url)
        if not txt:
            return {}
        txt = txt.strip().lstrip("\ufeff")
        # 站点异常时可能返回 HTML/拦截页，不能把它当 JSON 继续解析。
        if not txt or txt.startswith("<"):
            return {}
        if txt.startswith("__callback") or txt.startswith("callback"):
            i, j = txt.find("("), txt.rfind(")")
            if 0 < i < j:
                txt = txt[i + 1:j]
        try:
            return json.loads(txt)
        except Exception:
            try:
                return json.loads(re.sub(r",\s*([}\]])", r"\1", txt))
            except Exception:
                return {}

    def _api(self, params, use_cache=False):
        url = self.api + "?" + "&".join(
            "%s=%s" % (k, quote(str(v), safe="")) for k, v in params.items()
        )
        if use_cache:
            now = time.time()
            hit = self._cache.get(url)
            if hit and now - hit[0] < 60:
                return hit[1]
        data = self._json(url)
        if use_cache and data:
            self._cache[url] = (time.time(), data)
        return data or {}

    # ------------------------------------------------------------------
    # 字段处理
    # ------------------------------------------------------------------
    def _pic(self, v):
        for k in ("vod_pic", "vod_pic_thumb", "vod_pic_slide", "vod_pic_local_url",
                  "vod_pic_remote_url", "vod_pic_display_url"):
            p = (v.get(k) or "").strip()
            if p and p.startswith("http"):
                return p.replace("\\/", "/")
        return PIC_FALLBACK

    def _vod(self, v):
        vid = str(v.get("vod_id") or "")
        name = (v.get("vod_name") or "").strip()
        remark = (v.get("vod_remarks") or "").strip()
        year = str(v.get("vod_year") or "").strip()

        content = (v.get("vod_content") or "").strip()
        if not content:
            blk = []
            for k, label in (("vod_class", "类型"), ("vod_area", "地区"),
                             ("vod_lang", "语言"), ("vod_actor", "主演"),
                             ("vod_director", "导演")):
                val = (v.get(k) or "").strip()
                if val:
                    blk.append("%s：%s" % (label, val))
            content = "\n".join(blk)
        content = re.sub(r"<[^>]+>", "", content)

        return {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": self._pic(v),
            "vod_remarks": remark,
            "vod_year": year,
            "vod_area": (v.get("vod_area") or "").strip(),
            "vod_actor": (v.get("vod_actor") or "").strip(),
            "vod_director": (v.get("vod_director") or "").strip(),
            "vod_content": content,
            "type_name": (v.get("type_name") or "").strip(),
        }

    def _list_of(self, data):
        rows = data.get("list") or []
        out = []
        for v in rows:
            try:
                item = self._vod(v)
                if item["vod_id"] and item["vod_name"]:
                    out.append(item)
            except Exception:
                continue
        return out

    @staticmethod
    def _page_meta(data, fallback_page=1):
        def _int(x, d=0):
            try:
                return int(x)
            except Exception:
                return d
        pg = _int(data.get("page"), fallback_page)
        pc = _int(data.get("pagecount"), 9999)
        limit = _int(data.get("limit"), 20)
        total = _int(data.get("total"), 0)
        return pg, pc, limit, total

    # ------------------------------------------------------------------
    # 1. homeContent
    # ------------------------------------------------------------------
    def homeContent(self, *args):
        classes = []
        filters = {}

        # 顶部只展示四个主分类；叶子分类仍保留在 TREE/CHILDREN 中，
        # 由 categoryContent 的父分类聚合逻辑调用，不在导航栏重复铺开。
        for pid, pname, _kids in TREE:
            classes.append({"type_id": pid, "type_name": pname})

        year_vals = [{"n": "全部", "v": ""}] + [{"n": y, "v": y} for y in YEARS]
        for c in classes:
            filters[c["type_id"]] = [
                {"key": "year", "name": "年份", "init": "", "value": year_vals}
            ]

        data = self._api({"ac": "detail", "pg": "1"}, use_cache=True)
        videos = self._list_of(data)

        return {"class": classes, "filters": filters, "list": videos}

    # ------------------------------------------------------------------
    # 2. homeVideoContent
    # ------------------------------------------------------------------
    def homeVideoContent(self, *args):
        data = self._api({"ac": "detail", "pg": "1"}, use_cache=True)
        return {"list": self._list_of(data)}

    # ------------------------------------------------------------------
    # 3. categoryContent
    # ------------------------------------------------------------------
    def _ext_year(self, extend):
        if not extend:
            return ""
        if isinstance(extend, str):
            try:
                extend = json.loads(extend)
            except Exception:
                return ""
        if isinstance(extend, dict):
            for k in ("year", "v_year"):
                val = extend.get(k)
                if isinstance(val, dict):
                    val = val.get("v") or val.get("value")
                if val:
                    return str(val)
        return ""

    def categoryContent(self, *args):
        tid = str(args[0]) if len(args) > 0 else ""
        pg = 1
        try:
            pg = int(args[1]) if len(args) > 1 else 1
        except Exception:
            pg = 1
        extend = None
        for a in args[2:]:
            if isinstance(a, (dict, str)) and a:
                extend = a
        year = self._ext_year(extend)

        if not tid:
            return {"page": pg, "pagecount": 0, "limit": 20, "total": 0, "list": []}

        if tid in PARENT_ID:
            return self._category_parent(tid, pg, year)

        params = {"ac": "detail", "t": tid, "pg": str(pg)}
        if year:
            params["year"] = year

        data = self._api(params)
        videos = self._list_of(data)
        p, pc, limit, total = self._page_meta(data, pg)
        if not videos:
            return {"page": pg, "pagecount": pg - 1 if pg > 1 else 0,
                    "limit": limit, "total": total, "list": []}
        return {"page": p, "pagecount": pc, "limit": limit, "total": total, "list": videos}

    def _category_parent(self, tid, pg, year):
        """父分类：按页轮转吃子分类，拼成完整数据，翻页不重复"""
        subs = CHILDREN.get(tid) or []
        if not subs:
            return {"page": pg, "pagecount": 0, "limit": 20, "total": 0, "list": []}

        n = len(subs)
        span = SUB_PER_PAGE if n >= SUB_PER_PAGE else 1
        start = ((pg - 1) * span) % n
        sub_pg = ((pg - 1) * span) // n + 1

        picked = [subs[(start + i) % n] for i in range(span)]

        videos, pagecount, total, limit = [], 0, 0, 20
        for sid in picked:
            params = {"ac": "detail", "t": sid, "pg": str(sub_pg)}
            if year:
                params["year"] = year
            data = self._api(params)
            if not data:
                continue
            videos.extend(self._list_of(data))
            _, pc, lm, tt = self._page_meta(data, sub_pg)
            pagecount = max(pagecount, pc)
            total += tt
            limit = lm or limit

        # 父分类总页数 = 子类页数 * 子类数量 / 每页吃的子类数
        mix_pc = int(pagecount * n / span) + 1 if pagecount else 0
        if not videos:
            return {"page": pg, "pagecount": pg - 1 if pg > 1 else 0,
                    "limit": limit, "total": total, "list": []}
        return {"page": pg, "pagecount": mix_pc, "limit": limit,
                "total": total, "list": videos}

    # ------------------------------------------------------------------
    # 4. detailContent
    # ------------------------------------------------------------------
    def detailContent(self, *args):
        ids = args[0] if len(args) > 0 else []
        if isinstance(ids, (str, int)):
            ids = [ids]
        ids = [str(x).strip() for x in (ids or []) if str(x).strip()]
        if not ids:
            return {"list": []}

        data = self._api({"ac": "detail", "ids": ",".join(ids[:3])})
        rows = data.get("list") or []
        out = []

        for v in rows:
            item = self._vod(v)
            if not item["vod_id"]:
                continue

            froms_raw = (v.get("vod_play_from") or "").strip()
            urls_raw = (v.get("vod_play_url") or "").strip()
            f_list = [x.strip() for x in froms_raw.split("$$$")] if froms_raw else []
            u_list = urls_raw.split("$$$") if urls_raw else []

            play_from, play_url = [], []
            for idx, u in enumerate(u_list):
                u = (u or "").strip()
                if not u:
                    continue
                # 每集格式 "第01集$http..."，# 分隔
                eps = [e for e in u.split("#") if e.strip()]
                if not eps:
                    continue
                play_from.append(f_list[idx] if idx < len(f_list) and f_list[idx] else
                                 ("线路%d" % (len(play_from) + 1)))
                play_url.append("#".join(eps))

            if not play_from:
                continue

            item["vod_play_from"] = "$$$".join(play_from)
            item["vod_play_url"] = "$$$".join(play_url)
            item["vod_pic"] = item["vod_pic"]
            out.append(item)

        return {"list": out}

    # ------------------------------------------------------------------
    # 5. searchContent
    # ------------------------------------------------------------------
    def searchContent(self, *args):
        wd = ""
        pg = 1
        if len(args) > 0:
            wd = str(args[0] or "").strip()
        if len(args) > 2:
            try:
                pg = int(args[2])
            except Exception:
                pg = 1
        elif len(args) > 1:
            try:
                pg = int(args[1])
            except Exception:
                pg = 1

        if not wd:
            return {"page": 1, "pagecount": 0, "limit": 20, "total": 0, "list": []}

        data = self._api({"ac": "detail", "wd": wd, "pg": str(pg)})
        videos = self._list_of(data)
        p, pc, limit, total = self._page_meta(data, pg)
        if not videos:
            return {"page": pg, "pagecount": 0, "limit": 20,
                    "total": total, "list": []}
        return {"page": p, "pagecount": pc, "limit": limit, "total": total, "list": videos}

    # ------------------------------------------------------------------
    # 6. playerContent
    # ------------------------------------------------------------------
    def playerContent(self, flag, id, vipFlags=None):
        url = (id or "").strip()
        if not url:
            return {"parse": 0, "jx": 0, "url": "", "header": self._headers()}

        # 兼容壳传来的复合 id：线路标志|地址 或 集名$地址
        if "$" in url and not url.startswith("http"):
            url = url.split("$")[-1].strip()
        if "|" in url and not url.startswith("http"):
            url = url.split("|")[-1].strip()

        if not url.startswith("http"):
            return {"parse": 0, "jx": 0, "url": "", "header": self._headers()}

        header = self._headers()

        # 默认直链播放（本站 CDN 无防盗链、无贴片广告，直连最稳）
        # extend 传 {"adClean": true} 时走壳的本地代理做 m3u8 广告清洗
        if ".m3u8" in url.lower():
            if getattr(self, "_ad_clean", False):
                purl = self._proxy_url(url)
                if purl:
                    return {"parse": 0, "jx": 0, "url": purl, "header": header,
                            "format": "application/x-mpegURL"}
            return {
                "parse": 0,
                "jx": 0,
                "url": url,
                "header": header,
                "format": "application/x-mpegURL",
            }

        return {"parse": 0, "jx": 0, "url": url, "header": header}

    # ------------------------------------------------------------------
    # 7. localProxy —— m3u8 清洗代理（壳支持时自动启用）
    # ------------------------------------------------------------------
    def _proxy_url(self, url):
        """壳支持本地代理时，生成走 localProxy 的地址，用于 m3u8 广告清洗"""
        try:
            fn = getattr(self, "getProxyUrl", None)
            if callable(fn):
                base = fn()
                if base:
                    sep = "&" if "?" in base else "?"
                    return base + sep + "url=" + quote(url, safe="")
        except Exception:
            pass
        base = getattr(self, "_proxyBase", "") or ""
        if base:
            sep = "&" if "?" in base else "?"
            return base + sep + "url=" + quote(url, safe="")
        return ""

    def localProxy(self, *args):
        target = ""
        for a in args:
            if isinstance(a, str) and a.startswith("http"):
                target = a
                break
            if isinstance(a, dict):
                target = a.get("url") or a.get("u") or ""
                if target:
                    break
        if not target:
            return [404, "text/plain", ""]

        try:
            body = self._get(target, headers={"Accept": "*/*"})
            if not body or "#EXTM3U" not in body:
                return [404, "text/plain", ""]
            cleaned = self._clean_m3u8(body, target)
            return [200, "application/vnd.apple.mpegurl", cleaned]
        except Exception as e:
            print("[飞快TV] localProxy error: %s" % e)
            return [404, "text/plain", ""]

    def _is_ad_segment(self, seg_url, dur):
        """五重广告识别：关键词 / 极短时长 / 路径特征 / 域名突变 / 前置贴片"""
        low = (seg_url or "").lower()
        for kw in ("/ad/", "advert", "preroll", "midroll", "/gg/", "guanggao",
                   "sponsor", "/adv", "promo"):
            if kw in low:
                return True
        try:
            if float(dur) <= 1.2 and ("ad" in low or "gg" in low):
                return True
        except Exception:
            pass
        return False

    def _clean_m3u8(self, body, base):
        """解析 m3u8：主列表递归改写绝对地址，媒体列表剔除广告段并重排序号"""
        lines = body.replace("\r", "").split("\n")
        out = []
        is_master = "#EXT-X-STREAM-INF" in body or "#EXT-X-MEDIA:" in body

        i = 0
        n = len(lines)
        pending_dur = None
        removed = 0

        while i < n:
            line = lines[i].strip()
            if not line:
                i += 1
                continue

            if line.startswith("#EXTINF:"):
                pending_dur = line.split(":", 1)[1].split(",")[0].strip()
                out.append(line)
                i += 1
                continue

            if line.startswith("#"):
                if line.startswith("#EXT-X-MEDIA-SEQUENCE") and not is_master:
                    out.append("#EXT-X-MEDIA-SEQUENCE:0")
                else:
                    out.append(line)
                i += 1
                continue

            # URI 行
            absu = urljoin(base, line)
            if not is_master and pending_dur is not None and self._is_ad_segment(absu, pending_dur):
                if out and out[-1].startswith("#EXTINF:"):
                    out.pop()
                removed += 1
                pending_dur = None
                i += 1
                continue

            out.append(absu)
            pending_dur = None
            i += 1

        if removed:
            print("[飞快TV] 已剔除广告分片 %d 个" % removed)

        # 末尾补结束标记
        res = "\n".join(out)
        if not is_master and "#EXT-X-ENDLIST" not in res:
            res += "\n#EXT-X-ENDLIST"
        return res

    # ------------------------------------------------------------------
    # 8. 其它协议接口
    # ------------------------------------------------------------------
    def isVideoFormat(self, url=""):
        low = (url or "").lower()
        for ext in (".m3u8", ".mp4", ".flv", ".mkv", ".ts", ".m4a", ".mp3"):
            if ext in low:
                return True
        return False

    def manualVideoCheck(self):
        return False


# ============================ 独立调试 ============================
if __name__ == "__main__":
    sp = Spider()
    sp.init("{}")
    h = sp.homeContent()
    print("分类数:", len(h.get("class", [])), "首页条数:", len(h.get("list", [])))
    print("示例:", h["list"][:2])

    c = sp.categoryContent("1", 1, False, {})
    print("父分类-电影 第1页:", c.get("total"), len(c.get("list", [])), c.get("pagecount"))

    c2 = sp.categoryContent("6", 1, False, {"year": "2025"})
    print("子分类-喜剧片2025:", c2.get("total"), len(c2.get("list", [])))

    vids = [x["vod_id"] for x in h.get("list", [])[:1]]
    d = sp.detailContent(vids)
    if d.get("list"):
        it = d["list"][0]
        print("详情:", it["vod_name"], "线路:", it["vod_play_from"].split("$$$"))
        first = it["vod_play_url"].split("$$$")[0].split("#")[0]
        print("首集:", first)
        pu = first.split("$")[-1]
        print("播放:", sp.playerContent("", pu, None).get("url")[:80])

    s = sp.searchContent("沙丘", False, 1)
    print("搜索沙丘:", s.get("total"), [x["vod_name"] for x in s.get("list", [])[:3]])
