# -*- coding: utf-8 -*-
# netflixgc_spider.py  —  netflixgc.com（奈飞工厂）零依赖单文件 py 源
# Python 3.6+ / 仅标准库 / TVBox · 影视仓 · fongmi 内核通用
#
# 站点定性：苹果CMS(macCMS v10) + 魔改 AJAX 列表接口
#   列表/分类/首页 -> POST /index.php/ds_api/vod （返回 JSON，不用啃 HTML）
#   搜索           -> GET  /vodsearch/-------------.html?wd=关键词&page=N （HTML）
#   详情           -> GET  /voddetail/<id>.html （HTML，含线路 + 选集）
#   播放           -> GET  /vodplay/<id>-<sid>-<nid>.html
#                     页内 player_aaaa 变量，encrypt=2 → base64 → unescape
#                     解出的是直连 m3u8，parse=0 直接丢给播放器
#
# 换域名：只改下面常量区的 HOST 一行。

import os
import re
import sys
import json
import base64
from html import unescape
from urllib.parse import quote, unquote, urlencode, urljoin
from urllib.request import Request, urlopen, build_opener, ProxyHandler
from urllib.error import HTTPError, URLError

# ============================================================
# 常量区（换站只动这里）
# ============================================================
HOST = "https://www.netflixgc.com"
NAME = "奈飞工厂"
API = "/index.php/ds_api/vod"
SEARCH_PATH = "/vodsearch/-------------.html"
DETAIL_PATH = "/voddetail/%s.html"
PLAY_PATH = "/vodplay/%s-%s-%s.html"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
TIMEOUT = 12
PAGE_SIZE = 40           # 接口实测 limit=40
BY_DEFAULT = "time"      # time=最新 / hits=最热 / score=评分
DEFAULT_PROXY = ""       # 留空=直连；也可在 ext 里填 {"proxy":"http://192.168.1.2:7890"}

# 分类（实测取自站点导航，type_id 直接对应接口 type 参数）
CATS = [
    ("", "最新"),
    ("1", "电影"),
    ("2", "连续剧"),
    ("3", "漫剧"),
    ("23", "综艺"),
    ("24", "纪录片"),
    ("57", "直播"),
]

# 筛选维度（实测取自分类页筛选条，接口已验证全部生效）
F_CLASS = ["喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "犯罪", "奇幻", "悬疑",
           "惊悚", "家庭", "冒险", "同性", "运动", "战争", "灾难",
           "NETFLIX", "HBO", "BBC ONE", "HULU", "APPLE TV", "FOX"]
F_AREA = ["中国", "大陆", "香港", "台湾", "美国", "韩国", "日本", "泰国", "新加坡",
          "马来西亚", "印度", "英国", "法国", "瑞典", "瑞士", "乌克兰", "加拿大",
          "西班牙", "俄罗斯", "其它"]
F_YEAR = [str(y) for y in range(2026, 1989, -1)] + ["其他"]
F_LANG = ["中文", "粤语", "闽南语", "英语", "日语", "韩语", "法语", "俄语", "德语",
          "泰语", "瑞典语", "印度语"]
F_LETTER = [chr(c) for c in range(ord("A"), ord("Z") + 1)] + ["0-9"]

FILTER_DEFS = [
    ("class", "类型", F_CLASS),
    ("area", "地区", F_AREA),
    ("year", "年份", F_YEAR),
    ("lang", "语言", F_LANG),
    ("letter", "字母", F_LETTER),
]

# ============================================================
# 内核基类（找不到就退回内置兜底，本文件也能单跑）
# ============================================================
_KernelSpider = None
try:
    from base.spider import Spider as _KernelSpider
except Exception:
    try:
        sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from base.spider import Spider as _KernelSpider
    except Exception:
        _KernelSpider = None


class _FallbackSpider(object):
    """本机单跑 / 内核未提供基类时的兜底，签名与内核契约一致。"""

    def getName(self):
        return ""

    def init(self, extend=""):
        pass

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def homeContent(self, filter):
        return {}

    def homeVideoContent(self):
        return {}

    def categoryContent(self, tid, pg, filter, extend):
        return {}

    def detailContent(self, array):
        return {}

    def searchContent(self, key, quick, pg="1"):
        return {}

    def playerContent(self, flag, id, vipFlags):
        return {}

    def localProxy(self, param):
        return [404, "text/plain", ""]

    def getDependence(self):
        return []

    def destroy(self):
        pass


BaseSpider = _KernelSpider if _KernelSpider is not None else _FallbackSpider

# ============================================================
# 正则（全部对着实测 HTML / JSON 写）
# ============================================================
# --- 详情页元信息 ---
_RE_NAME = re.compile(r'<h3 class="slide-info-title[^"]*">(.*?)</h3>', re.S)
_RE_PIC = re.compile(r'<div class="detail-pic">.*?data-src="([^"]+)"', re.S)
_RE_REMARKS = re.compile(r'<span class="slide-info-remarks cor5">(.*?)</span>', re.S)
_RE_FIELD = r'<em class="cor4">%s：</em>(.*?)</li>'
_RE_CONTENT = re.compile(r'id="height_limit"[^>]*>(.*?)</div>', re.S)
_RE_KEYWORDS = re.compile(r'name="keywords"\s+content="([^"]*)"')
_RE_TITLE_TAG = re.compile(r'<title>(.*?)</title>', re.S)

# --- 播放层：线路 tab + 选集 box ---
_RE_TAB_LABEL = re.compile(r'&nbsp;([^<]+)')
_RE_PLAY_LINK = re.compile(
    r'href="(/vodplay/\d+-\d+-\d+\.html)"[^>]*>(.*?)</a>', re.S)
_RE_PLAYER_VAR = re.compile(r'player_aaaa\s*=\s*(\{.*?\})\s*</script>', re.S)
_RE_M3U8_ANY = re.compile(r'https?://[^\s"\'<>\\]+?\.m3u8[^\s"\'<>\\]*', re.I)
_RE_MP4_ANY = re.compile(r'https?://[^\s"\'<>\\]+?\.mp4[^\s"\'<>\\]*', re.I)

# --- 搜索页条目（HTML 型列表）---
_RE_S_ITEM = re.compile(
    r'href="(/voddetail/\d+\.html)"[^>]*>\s*'
    r'<h3 class="slide-info-title[^"]*">(.*?)</h3>', re.S)
_RE_S_REMARKS = re.compile(r'slide-info-remarks[^>]*>(.*?)</', re.S)

_RE_TAG = re.compile(r'<[^>]+>')
_RE_WS = re.compile(r'[ \t\r\n\u3000]+')
_RE_DIGITS = re.compile(r'^\d+$')


# ============================================================
# Spider
# ============================================================
class Spider(BaseSpider):

    def __init__(self):
        self.host = HOST.rstrip("/")
        self.name = NAME
        self._proxy = DEFAULT_PROXY
        self._opener = None
        self.header = {
            "User-Agent": UA,
            "Referer": self.host + "/",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        self._apply_proxy()

    def _apply_proxy(self):
        """配了代理就走代理，没配就走直连。"""
        proxy = (self._proxy or "").strip()
        if not proxy:
            self._opener = None
            return
        try:
            self._opener = build_opener(ProxyHandler({"http": proxy, "https": proxy}))
        except Exception as exc:
            self._log("代理配置无效，退回直连：%s" % exc)
            self._proxy = ""
            self._opener = None

    # ---------- 内核契约 ----------
    def getName(self):
        return self.name

    def getDependence(self):
        return []

    def init(self, extend=""):
        ext = extend
        if isinstance(ext, bytes):
            try:
                ext = ext.decode("utf-8")
            except Exception:
                ext = ""
        if not ext:
            return

        if isinstance(ext, dict):
            cfg = ext
        else:
            text = str(ext).strip()
            cfg = None
            if text.startswith("{"):
                try:
                    cfg = json.loads(text)
                except Exception:
                    try:
                        cfg = json.loads(text.replace("'", '"'))
                    except Exception:
                        cfg = None
            if cfg is None:
                if text.startswith("http"):
                    self.host = text.rstrip("/")
                    self.header["Referer"] = self.host + "/"
                return

        if not isinstance(cfg, dict):
            return
        h = cfg.get("host") or cfg.get("url") or cfg.get("site")
        if h and str(h).startswith("http"):
            self.host = str(h).rstrip("/")
        n = cfg.get("name")
        if n:
            self.name = str(n)
        px = cfg.get("proxy")
        if px is not None:
            self._proxy = str(px).strip()
            self._apply_proxy()
        self.header["Referer"] = self.host + "/"

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return (".m3u8" in u) or (".mp4" in u) or (".flv" in u)

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        return [404, "text/plain", ""]

    def destroy(self):
        pass

    # ---------- 工具 ----------
    def _log(self, msg):
        try:
            sys.stdout.write("[netflixgc] " + str(msg) + "\n")
        except Exception:
            pass

    def _open(self, req, timeout=None):
        if self._opener is not None:
            return self._opener.open(req, timeout=timeout or TIMEOUT)
        return urlopen(req, timeout=timeout or TIMEOUT)

    def _decode(self, raw):
        for enc in ("utf-8", "gbk", "big5"):
            try:
                return raw.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
        return raw.decode("utf-8", "replace")

    def _http(self, url, referer=None, timeout=None):
        """GET 取文本，失败返回空串，不把异常抛给内核。"""
        if not url:
            return ""
        try:
            headers = dict(self.header)
            if referer:
                headers["Referer"] = referer
            headers["Accept"] = ("text/html,application/xhtml+xml,application/xml;"
                                 "q=0.9,image/webp,*/*;q=0.8")
            resp = self._open(Request(url, headers=headers), timeout)
            raw = resp.read()
        except (HTTPError, URLError, OSError, ValueError) as exc:
            self._log("请求失败 %s : %s" % (url, exc))
            return ""
        return self._decode(raw)

    def _post(self, path, data, referer=None):
        """POST 表单，返回解析好的 JSON（失败给 None）。"""
        url = self.host + path
        try:
            body = urlencode(data).encode("utf-8")
            headers = dict(self.header)
            headers["Referer"] = referer or (self.host + "/")
            headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
            headers["X-Requested-With"] = "XMLHttpRequest"
            headers["Accept"] = "application/json, text/javascript, */*; q=0.01"
            resp = self._open(Request(url, data=body, headers=headers))
            raw = resp.read()
        except (HTTPError, URLError, OSError, ValueError) as exc:
            self._log("接口失败 %s : %s" % (url, exc))
            return None
        try:
            return json.loads(self._decode(raw))
        except Exception as exc:
            self._log("接口返回不是 JSON：%s" % exc)
            return None

    def _abs(self, url):
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        if url.startswith("http"):
            return url
        if url.startswith("/"):
            return self.host + url
        return urljoin(self.host + "/", url)

    def _clean(self, text):
        if not text:
            return ""
        text = _RE_TAG.sub("", text)
        text = unescape(text)
        text = text.replace("\u2026", "").replace("\xa0", " ")
        return _RE_WS.sub(" ", text).strip()

    def _plain(self, name):
        """把片名里的 $$$ / # / $ 洗掉，免得播放串被拆错。"""
        return (name or "").replace("$", "").replace("#", "").strip()

    # ---------- 接口层 ----------
    def _api(self, tid, pg, extend):
        data = {"by": BY_DEFAULT, "page": pg}
        if tid and _RE_DIGITS.match(str(tid)):
            data["type"] = str(tid)
        if isinstance(extend, dict):
            for k in ("class", "area", "year", "lang", "letter", "by"):
                v = extend.get(k)
                if v not in (None, "", "全部"):
                    data[k] = str(v)
        if str(data.get("by") or "") not in ("time", "hits", "score"):
            data["by"] = BY_DEFAULT
        return self._post(API, data)

    def _api_parse(self, j):
        """统一把接口返回拆成 6 元组，失败也返回完整结构，不让调用方解包炸掉。
        返回: (items, page, pagecount, total, limit, code)
        code: 1=有数据  2=没数据了(翻到尾)  其它=失败
        """
        if not isinstance(j, dict):
            return [], 1, 0, 0, PAGE_SIZE, -1
        try:
            code = int(j.get("code") or 0)
        except Exception:
            code = -1

        items = []
        if code == 1:
            for v in (j.get("list") or []):
                if not isinstance(v, dict):
                    continue
                vid = v.get("vod_id")
                if vid in (None, ""):
                    continue
                items.append({
                    "vod_id": self.host + (DETAIL_PATH % vid),
                    "vod_name": self._plain(self._clean(str(v.get("vod_name") or ""))),
                    "vod_pic": str(v.get("vod_pic") or "").strip(),
                    "vod_remarks": self._clean(str(v.get("vod_remarks") or "")),
                })

        def _int(key, dflt):
            try:
                return int(j.get(key) or dflt)
            except Exception:
                return dflt

        return (items, _int("page", 1), _int("pagecount", 0),
                _int("total", 0), _int("limit", PAGE_SIZE) or PAGE_SIZE, code)

    # ---------- 首页 ----------
    def homeContent(self, filter):
        try:
            clazz = [{"type_id": t, "type_name": n} for t, n in CATS]
            filters = {}
            for tid, _n in CATS:
                if tid in ("", "57"):
                    continue
                filters[tid] = [
                    {
                        "key": key,
                        "name": label,
                        "value": [{"n": "全部", "v": ""}] +
                                 [{"n": x, "v": x} for x in vals],
                    }
                    for key, label, vals in FILTER_DEFS
                ]
        except Exception as exc:
            self._log("homeContent 异常：%s" % exc)
            return {"class": [], "filters": {}, "list": []}
        return {"class": clazz, "filters": filters}

    def homeVideoContent(self):
        try:
            j = self._api("", 1, None)
            items = self._api_parse(j)[0]
        except Exception as exc:
            self._log("homeVideoContent 异常：%s" % exc)
            items = []
        return {"list": items}

    # ---------- 分类 / 翻页 ----------
    def categoryContent(self, tid, pg, filter, extend):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        tid = str(tid or "").strip()

        items, pcount, total, limit, code = [], 0, 0, PAGE_SIZE, -1
        try:
            j = self._api(tid, pg, extend)
            items, _page, pcount, total, limit, code = self._api_parse(j)
        except Exception as exc:
            self._log("categoryContent 异常：%s" % exc)

        if code == 2:
            # 站点明确回「没有数据了」→ 停在本页，别让内核无限往下翻
            pcount = pg
            total = (pg - 1) * (limit or PAGE_SIZE)
        elif code != 1 and pcount <= 0:
            pcount = pg

        return {
            "list": items,
            "page": pg,
            "pagecount": pcount if pcount > 0 else pg,
            "limit": limit or PAGE_SIZE,
            "total": total or (pcount * (limit or PAGE_SIZE)),
        }

    # ---------- 详情 ----------
    def _play_groups(self, html):
        """抠出 (线路名, [[集名, 播放页URL] 列表] 列表) —— 顺序即站点 DOM 顺序。"""
        ti = html.find("anthology-tab")
        li = html.find("anthology-list ", ti if ti >= 0 else 0)

        tabs = []
        if ti >= 0 and li > ti:
            tabs = [self._clean(x) for x in _RE_TAB_LABEL.findall(html[ti:li])]

        area = html[li:] if li > 0 else html
        groups = []
        for box in re.split(r"anthology-list-box", area)[1:]:
            links = _RE_PLAY_LINK.findall(box)
            if not links:
                continue
            eps = []
            seen = set()
            for idx, (u, nm) in enumerate(links):
                u = self._abs(unescape(u).strip())
                if not u or u in seen:
                    continue
                seen.add(u)
                nm = self._plain(self._clean(nm)) or ("第%d集" % (idx + 1))
                eps.append("%s$%s" % (nm, u))
            if eps:
                groups.append(eps)

        labels = []
        # 只有 tab 数与实际线路组数一致才敢用站点线路名，否则宁可给通用名，避免错标
        use_tabs = (len(tabs) == len(groups))
        if tabs and not use_tabs:
            self._log("线路名与线路组数不一致(%d/%d)，改用通用线路名"
                      % (len(tabs), len(groups)))
        for i in range(len(groups)):
            labels.append(tabs[i] if use_tabs and tabs[i] else
                          ("线路%d" % (i + 1)))
        # 线路名去重，重复的加序号（同名的两条线路在站点上确实存在）
        fixed, used = [], {}
        for lb in labels:
            used[lb] = used.get(lb, 0) + 1
            fixed.append(lb if used[lb] == 1 else "%s(%d)" % (lb, used[lb]))
        return fixed, groups

    def detailContent(self, array):
        if not array:
            return {"list": []}
        vid = array[0] if isinstance(array, (list, tuple)) else array
        if isinstance(vid, dict):
            vid = vid.get("vod_id") or vid.get("id") or ""
        vid = str(vid).strip()
        if not vid:
            return {"list": []}

        if not vid.startswith("http"):
            if _RE_DIGITS.match(vid):
                vid = self.host + (DETAIL_PATH % vid)
            else:
                vid = self._abs(vid)

        html = self._http(vid)
        if not html:
            return {"list": []}

        m = _RE_NAME.search(html)
        name = self._plain(self._clean(m.group(1))) if m else ""
        if not name:
            t = _RE_TITLE_TAG.search(html)
            name = self._clean(t.group(1)).split("_")[0].strip() if t else self.name

        pm = _RE_PIC.search(html)
        pic = self._abs(unescape(pm.group(1)).strip()) if pm else ""

        rm = _RE_REMARKS.search(html)
        remarks = self._clean(rm.group(1)) if rm else ""

        def field(label):
            fm = re.search(_RE_FIELD % label, html, re.S)
            return self._clean(fm.group(1)) if fm else ""

        year = field("年份")
        area_txt = field("地区")
        type_txt = field("类型") or field("频道")
        actor = field("主演")
        director = field("导演")
        lang = field("语言")
        updated = field("更新")

        cm = _RE_CONTENT.search(html)
        content = self._clean(cm.group(1)) if cm else ""
        if not content:
            km = _RE_KEYWORDS.search(html)
            content = "标签：" + unescape(km.group(1)).strip().strip(",") if km else ""

        labels, groups = self._play_groups(html)

        play_from = "$$$".join(labels) if labels else self.name
        play_url = "$$$".join("#".join(eps) for eps in groups) if groups else ""

        meta = []
        if type_txt:
            meta.append("类型：" + type_txt)
        if area_txt:
            meta.append("地区：" + area_txt)
        if lang:
            meta.append("语言：" + lang)
        if updated:
            meta.append("更新：" + updated)
        if labels:
            meta.append("线路：%d 条（直连 m3u8）" % len(labels))
        if meta:
            content = (content + "\n" if content else "") + " | ".join(meta)

        vod = {
            "vod_id": vid,
            "vod_name": name or self.name,
            "vod_pic": pic,
            "type_name": type_txt or self.name,
            "vod_year": year,
            "vod_area": area_txt,
            "vod_remarks": remarks,
            "vod_actor": actor,
            "vod_director": director,
            "vod_content": content,
            "vod_play_from": play_from,
            "vod_play_url": play_url,
        }
        return {"list": [vod]}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick, pg="1"):
        try:
            pg = int(pg or 1)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        key = (key or "").strip()
        if not key:
            return {"list": [], "page": 1, "pagecount": 0,
                    "limit": PAGE_SIZE, "total": 0}

        url = "%s%s?wd=%s&page=%d" % (self.host, SEARCH_PATH, quote(key), pg)
        html = self._http(url, referer=self.host + "/")

        items = []
        seen = set()
        if html:
            for m in _RE_S_ITEM.finditer(html):
                link = self._abs(unescape(m.group(1)).strip())
                name = self._plain(self._clean(m.group(2)))
                if not link or not name or link in seen:
                    continue
                seen.add(link)
                window = html[max(0, m.start() - 900):m.start()]
                pics = re.findall(r'data-src="([^"]+)"', window)
                pic = self._abs(unescape(pics[-1]).strip()) if pics else ""
                rm = _RE_S_REMARKS.search(html[m.start():m.start() + 700])
                items.append({
                    "vod_id": link,
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": self._clean(rm.group(1)) if rm else "",
                })

        total = 0
        tm = re.search(r'共(\d+)条数据,当前(\d+)/(\d+)页', html or "")
        if tm:
            try:
                total = int(tm.group(1))
                pcount = int(tm.group(3))
            except Exception:
                pcount = 0
        else:
            pcount = pg + 1 if len(items) >= 10 else pg

        return {
            "list": items,
            "page": pg,
            "pagecount": pcount if pcount > 0 else pg,
            "limit": 10,
            "total": total,
        }

    # ---------- 播放（核心） ----------
    def _decode_play_url(self, encrypt, url):
        """player_aaaa 的解码：encrypt=1 → unescape；encrypt=2 → base64 → unescape。"""
        u = (url or "").strip()
        if not u:
            return ""
        enc = str(encrypt if encrypt is not None else "").strip()
        if enc == "1":
            return unquote(u)
        if enc == "2":
            raw = None
            for cand in (u, re.sub(r"[^A-Za-z0-9+/=]", "", u)):
                if not cand:
                    continue
                try:
                    pad = "=" * (-len(cand) % 4)
                    raw = base64.b64decode((cand + pad).encode("ascii"))
                    if raw:
                        break
                except Exception:
                    raw = None
            if not raw:
                return ""
            return unquote(raw.decode("utf-8", "replace"))
        # encrypt 为空 / 0：原样就是地址（个别线路会带百分号转义）
        return unquote(u)

    def playerContent(self, flag, id, vipFlags):
        target = str(id or "").strip()
        if not target:
            return {"parse": 1, "playUrl": "", "url": "", "header": ""}

        # 已经是直链 → 直接用
        if target.startswith("http") and (".m3u8" in target or ".mp4" in target):
            return {"parse": 0, "playUrl": "", "url": target, "header": ""}

        # 支持三种入参：播放页地址 / 详情页地址 / <id>-<sid>-<nid>
        if not target.startswith("http"):
            tm = re.match(r"^(\d+)-(\d+)-(\d+)$", target)
            if tm:
                target = self.host + (PLAY_PATH % (tm.group(1), tm.group(2),
                                                   tm.group(3)))
            else:
                target = self._abs(target)

        html = self._http(target, referer=self.host + "/")
        if not html:
            self._log("播放页取不到：%s" % target)
            return {"parse": 1, "playUrl": "", "url": target, "header": ""}

        # 主路径：解 player_aaaa
        pm = _RE_PLAYER_VAR.search(html)
        if pm:
            try:
                data = json.loads(pm.group(1))
            except Exception:
                data = None
            if isinstance(data, dict):
                real = self._decode_play_url(data.get("encrypt"), data.get("url"))
                if real and real.startswith("http"):
                    # 部分线路地址带 HTML 实体残留，清一下再用
                    real = real.replace("&amp;", "&").strip()
                    if self._playable(real):
                        return {"parse": 0, "playUrl": "", "url": real,
                                "header": ""}
                    self._log("解出的地址不是播放格式：%s" % real[:80])

        # 兜底 1：页面里直接躺着 m3u8 / mp4
        for rx in (_RE_M3U8_ANY, _RE_MP4_ANY):
            mm = rx.search(html)
            if mm:
                return {"parse": 0, "playUrl": "", "url": mm.group(0),
                        "header": ""}

        # 兜底 2：交给内核自己嗅探
        self._log("没解出直链，退回嗅探：%s" % target)
        return {"parse": 1, "playUrl": "", "url": target, "header": ""}

    def _playable(self, url):
        u = (url or "").lower()
        if not u.startswith("http"):
            return False
        if u.endswith(".m3u8") or ".m3u8?" in u or ".m3u8" in u:
            return True
        if ".mp4" in u or ".flv" in u:
            return True
        # 站点偶尔给的是跳转/播放器地址，格式对不上就别硬塞
        return False


# ============================================================
# 本机自测入口（内核里不会走到这里）
# ============================================================
if __name__ == "__main__":
    sp = Spider()
    sp.init("")

    hc = sp.homeContent(False)
    print("== 分类 %d 个，带筛选 %d 个 ==" % (len(hc["class"]), len(hc["filters"])))
    for c in hc["class"]:
        print("   ", c["type_id"] or "(全部)", c["type_name"])

    hv = sp.homeVideoContent()["list"]
    print("== 首页条目 %d ==" % len(hv))
    if hv:
        print("   首条：", hv[0]["vod_name"], "|", hv[0]["vod_remarks"])

    cc = sp.categoryContent("2", 1, False, {"class": "喜剧"})
    print("== 分类[连续剧+喜剧] %d 条 pagecount=%s ==" % (len(cc["list"]), cc["pagecount"]))
    if cc["list"]:
        print("   首条：", cc["list"][0]["vod_name"])

    if hv:
        det = sp.detailContent([hv[0]["vod_id"]])["list"][0]
        print("== 详情 ==")
        print("   片名：", det["vod_name"], "|", det["vod_remarks"],
              "|", det["vod_year"], det["vod_area"])
        print("   线路：", det["vod_play_from"])
        print("   选集：", det["vod_play_url"][:120])

    s = sp.searchContent("假日", False, "1")["list"]
    print("== 搜索[假日] %d 条 ==" % len(s))
    if s:
        print("   首条：", s[0]["vod_name"], "|", s[0]["vod_remarks"])