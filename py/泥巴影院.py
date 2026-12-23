# -*- coding: utf-8 -*-
# Fixed for CatVod / FongMi Pyramid: inherit base.spider.Spider when available
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider:
        def getName(self):
            return getattr(self, "name", "Spider")
        def init(self, extend=""):
            pass
        def homeContent(self, filter):
            return {}
        def homeVideoContent(self):
            return {}
        def categoryContent(self, tid, pg, filter, extend):
            return {}
        def detailContent(self, ids):
            return {}
        def searchContent(self, key, quick, pg="1"):
            return {}
        def playerContent(self, flag, id, vipFlags):
            return {"parse": 0, "url": "", "header": {}}
        def isVideoFormat(self, url):
            return False
        def manualVideoCheck(self):
            return False
        def getDependence(self):
            return []
        def localProxy(self, params):
            return None

import re, json
try:
    import requests as _requests
except Exception:
    _requests = None
try:
    from urllib.parse import quote as _quote
except Exception:
    _quote = None


def _html_unescape(s):
    import html as _h
    return _h.unescape(s) if s else s


def _q(v):
    if _quote is None:
        return str(v)
    return _quote(str(v), safe="")


class Spider(_BaseSpider):
    CATS = [("movie", "电影"), ("tv", "电视剧"), ("show", "综艺"), ("anime", "动漫")]
    REGIONS = {
        "movie": [("cn", "大陆"), ("hk", "香港"), ("tw", "台湾"), ("jp", "日本"), ("kr", "韩国"), ("west", "欧美"), ("sg-my-th", "新马泰"), ("other", "其它")],
        "tv": [("cn", "大陆"), ("hk", "香港"), ("tw", "台湾"), ("jp", "日本"), ("kr", "韩国"), ("west", "欧美"), ("sg-my-th", "新马泰"), ("other", "其它")],
        "show": [("cn", "大陆"), ("kr", "韩国"), ("west", "欧美"), ("other", "其它")],
        "anime": [("cn", "大陆"), ("jp", "日本"), ("west", "欧美")],
    }
    TYPES = {
        "movie": [("mao-xian", "冒险"), ("ju-qing", "剧情"), ("dong-zuo", "动作"), ("dong-hua", "动画电影"), ("tong-xing", "同性"), ("xi-ju", "喜剧"), ("qi-huan", "奇幻"), ("kong-bu", "恐怖"), ("xuan-yi", "悬疑"), ("jing-xiong", "惊悚"), ("zhan-zheng", "战争"), ("ge-wu", "歌舞"), ("zhai-nan", "灾难"), ("ai-qing", "爱情"), ("fan-zui", "犯罪"), ("ke-huan", "科幻"), ("jing-dian", "经典")],
        "tv": [("ju-qing", "剧情"), ("dong-zuo", "动作"), ("li-shi", "历史"), ("mao-xian", "历险"), ("gu-zhuang", "古装"), ("tong-xing", "同性"), ("xi-ju", "喜剧"), ("qi-huan", "奇幻"), ("jia-ting", "家庭"), ("xuan-yi", "悬疑"), ("jing-song", "惊悚"), ("zhan-zheng", "战争"), ("wu-xia", "武侠"), ("ai-qing", "爱情"), ("xuan-huan", "玄幻"), ("ke-huan", "科幻"), ("chuan-yue", "穿越"), ("zui-an", "罪案"), ("jing-fei", "警匪"), ("die-zhan", "谍战"), ("qing-chun", "青春")],
        "show": [("gao-xiao", "搞笑"), ("yin-yue", "音乐"), ("zhen-ren-xiu", "真人秀"), ("tuo-kou-xiu", "脱口秀")],
        "anime": [("mao-xian", "冒险"), ("movie", "动画电影"), ("tui-li", "推理"), ("zhi-yu", "治愈"), ("pao-mian", "泡面"), ("re-xue", "热血"), ("ke-huan", "科幻"), ("mo-huan", "魔幻")],
    }
    YEARS = ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", ("lt__2015", "更早")]
    LIMIT = 48
    PAGE_CAP = 5
    LINE_RANK = {"hn": 0, "md": 1, "yh": 2, "jy": 3, "ff": 4, "bf": 5, "sn": 6, "uk": 7, "wj": 8, "lz": 9, "xl": 10, "gs": 11, "js": 12}

    def __init__(self):
        self.site = "https://www.nbyy.cc"
        self.header = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.6099.230 Mobile Safari/537.36",
            "Referer": self.site + "/",
        }
        if _requests is not None:
            self.s = _requests.Session()
            self.s.headers.update(self.header)
        else:
            self.s = None
        self.session = self.s
        self.sess = self.s

    def getName(self):
        return "泥巴影院"

    def getDependence(self):
        return []

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return any(x in u for x in (".m3u8", ".mp4", ".flv", ".mkv"))

    def destroy(self):
        pass

    def action(self, action):
        return None

    def _u(self, u):
        u = str(u or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("http://") or u.startswith("https://"):
            return u
        if u.startswith("/"):
            return self.site + u
        return self.site + "/" + u

    def _get(self, url, referer=None):
        headers = dict(self.header)
        if referer:
            headers["Referer"] = referer
        for _ in range(3):
            try:
                if self.s is not None:
                    r = self.s.get(url, headers=headers, timeout=20)
                    if r.status_code == 200:
                        if not r.encoding or r.encoding.lower() in ("iso-8859-1", "latin-1"):
                            r.encoding = "utf-8"
                        return r.text
                else:
                    import urllib.request
                    req = urllib.request.Request(url, headers=headers)
                    with urllib.request.urlopen(req, timeout=20) as resp:
                        return resp.read().decode("utf-8", "ignore")
            except Exception:
                continue
        return ""

    def _filters(self):
        def grp(key, name, vals):
            return {"key": key, "name": name, "value": [{"n": "全部", "v": ""}] + [{"n": n, "v": v} for v, n in vals]}
        years = [(y, y) if isinstance(y, str) else y for y in self.YEARS]
        out = {}
        for tid, _ in self.CATS:
            out[tid] = [
                grp("showtype", "类型", self.TYPES.get(tid, [])),
                grp("region", "地区", self.REGIONS.get(tid, [])),
                grp("year", "年份", years),
            ]
        return out

    def _cards(self, html):
        out = []
        seen = set()
        for block in re.split(r'<li class="qy-mod-li', html or "")[1:]:
            m = re.search(r'href="/detail/(\d+)\.html"', block)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            tm = re.search(r'<a[^>]+title="([^"]+)"[^>]+href="/detail/' + vid + r'\.html"', block)
            if not tm:
                tm = re.search(r'<img[^>]+alt="([^"]+)"', block)
            name = _html_unescape(tm.group(1).strip()) if tm else ""
            if not name:
                continue
            pm = re.search(r'background-image:\s*url\(([^)]+)\)', block)
            if not pm:
                pm = re.search(r'<img[^>]+src="([^"]+)"', block)
            pic = self._u(pm.group(1).strip().strip("'\"")) if pm else ""
            rm = re.search(r'icon-br[^>]*>\s*<span class="qy-mod-label"[^>]*>([^<]*)</span>', block)
            remarks = rm.group(1).strip() if rm else ""
            if not remarks:
                sm = re.search(r'label-score"[^>]*>([^<]+)</span>', block)
                remarks = sm.group(1).strip() if sm else ""
            seen.add(vid)
            out.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": pic,
                "vod_remarks": _html_unescape(remarks),
            })
        return out

    def init(self, extend=""):
        try:
            if extend:
                cfg = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(cfg, dict):
                    host = cfg.get("host") or cfg.get("site") or ""
                    if host:
                        self.site = str(host).rstrip("/")
                        self.header["Referer"] = self.site + "/"
        except Exception:
            pass

    def homeContent(self, filter=None):
        return {
            "class": [{"type_id": tid, "type_name": name} for tid, name in self.CATS],
            "filters": self._filters(),
            "list": self.homeVideoContent().get("list", []),
        }

    def homeVideoContent(self):
        html = self._get(self.site + "/")
        return {"list": self._cards(html)[:36]}

    def categoryContent(self, tid, pg=1, filter=None, extend=None):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        ext = extend or {}
        url = self.site + "/filter.html?channel=" + _q(tid)
        for key in ("region", "showtype", "year"):
            v = str(ext.get(key) or "").strip()
            if v:
                url += "&" + key + "=" + _q(v)
        url += "&page=" + str(pg)
        cards = self._cards(self._get(url))
        if len(cards) >= self.LIMIT:
            pc = min(pg + 1, self.PAGE_CAP)
            if pc < pg:
                pc = pg
        else:
            pc = pg
        return {
            "page": pg,
            "pagecount": pc,
            "limit": self.LIMIT,
            "total": pc * self.LIMIT,
            "list": cards,
        }

    def _detail_id(self, ids):
        if isinstance(ids, (list, tuple)):
            ids = ids[0] if ids else ""
        m = re.search(r"(\d+)", str(ids or ""))
        return m.group(1) if m else ""

    def _aps(self, vid, slug):
        url = self.site + "/d0vod/" + vid + ("-" + slug if slug else "")
        referer = self.site + "/detail/" + vid + ".html"
        for _ in range(3):
            txt = self._get(url, referer=referer)
            try:
                data = json.loads(txt)
                aps = data.get("aps") or []
                aps = [a for a in aps if isinstance(a, dict) and a.get("pd")]
                if aps:
                    return aps
            except Exception:
                continue
        return []

    def detailContent(self, ids):
        vid = self._detail_id(ids)
        if not vid:
            return {"list": []}
        html = self._get(self.site + "/detail/" + vid + ".html")
        if not html:
            return {"list": []}
        tm = re.search(r"<h1[^>]*>([^<]+)</h1>", html)
        name = _html_unescape(tm.group(1).strip()) if tm else ""
        if not name:
            tm = re.search(r"<title>([^<]+?)\s*-\s*泥巴影院", html)
            name = _html_unescape(tm.group(1).strip()) if tm else vid
        cm = re.search(r'<img src="([^"]+)" class="show-small" id="cover"', html)
        pic = self._u(cm.group(1)) if cm else self.site + "/imgs/" + vid + ".jpg"
        tags = re.findall(r'class="tag-item"[^>]*>([^<]+)</span>', html)
        year = ""
        area = ""
        vtype = ""
        for t in tags:
            t = t.strip()
            if re.fullmatch(r"\d{4}", t):
                year = t
            elif not area:
                area = t
            elif not vtype:
                vtype = t
        meta = {}
        for label, val in re.findall(r'<em class="item-title">([^<:：]+)[:：]\s*</em>&nbsp;<span class="item-content"><span class="content-paragraph">(.*?)</span></span>', html, re.S):
            meta[label.strip()] = _html_unescape(re.sub(r"<[^>]+>", "", val)).strip()
        eps = []
        seen = set()
        for slug, ep_name in re.findall(r'<li class="select-item[^"]*"[^>]*slug="([^"]*)"[^>]*>\s*<a[^>]*>([^<]+)</a>', html):
            ep_name = _html_unescape(ep_name.strip()).replace("$", " ").replace("#", " ")
            if slug in seen or not ep_name:
                continue
            seen.add(slug)
            eps.append((slug, ep_name))
        def ep_num(item):
            m = re.search(r"(\d+)", item[0]) or re.search(r"(\d+)", item[1])
            return int(m.group(1)) if m else None
        if eps and all(ep_num(e) is not None for e in eps):
            eps.sort(key=ep_num)
        lines = []
        if eps:
            aps = []
            probe = eps if len(eps) <= 4 else eps[:1]
            for slug, _ in probe:
                aps.extend(self._aps(vid, slug))
            aps.sort(key=lambda a: self.LINE_RANK.get(str(a.get("ss") or "")[:2].lower(), 50))
            for a in aps:
                ss = str(a.get("ss") or "").strip()
                label = "线路" + ss[:2].upper() if ss else "线路"
                if label not in lines:
                    lines.append(label)
        if not lines:
            lines = ["泥巴影院"]
        play_url = "$$$".join(
            "#".join(ep_name + "$" + vid + "|" + slug for slug, ep_name in eps)
            for _ in lines
        )
        vod = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_year": year,
            "vod_area": area,
            "type_name": vtype,
            "vod_director": meta.get("导演", ""),
            "vod_actor": meta.get("主演", ""),
            "vod_content": meta.get("简介", ""),
            "vod_remarks": eps[-1][1] if eps else "",
            "vod_play_from": "$$$".join(lines),
            "vod_play_url": play_url,
        }
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            pg = int(pg)
        except Exception:
            pg = 1
        if pg < 1:
            pg = 1
        url = self.site + "/search.html?keyword=" + _q(key) + "&page=" + str(pg)
        cards = self._cards(self._get(url))
        pc = pg + 1 if len(cards) >= self.LIMIT else pg
        return {
            "page": pg,
            "pagecount": pc,
            "limit": self.LIMIT,
            "total": pc * self.LIMIT,
            "list": cards,
        }

    def playerContent(self, flag, ids, vipFlags=None):
        raw = str(ids or "")
        if "|" in raw:
            vid, slug = raw.split("|", 1)
        else:
            vid, slug = self._detail_id(raw), ""
        vid = self._detail_id(vid)
        if vid:
            aps = self._aps(vid, slug)
            want = str(flag or "").replace("线路", "").strip().upper()
            picked = ""
            for a in aps:
                if want and str(a.get("ss") or "")[:2].upper() == want:
                    picked = str(a.get("pd") or "")
                    break
            if not picked and aps:
                picked = str(aps[0].get("pd") or "")
            if picked:
                return {"parse": 0, "url": picked, "header": {"User-Agent": self.header["User-Agent"]}}
            return {"parse": 1, "url": self.site + "/detail/" + vid + ".html"}
        return {"parse": 0, "url": ""}
