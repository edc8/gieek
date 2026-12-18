# coding=utf-8
"""毒舌影视 m.xnhrsb.com - TVBox / 影视仓 / OK影视 Python Spider
纯 Python 标准库实现；按站点实际路由 dsshiyitp/dsshiyisw/dsshiyidt/dsshiyipy 解析。
"""
import base64
import gzip
import html
import json
import re
import time
import zlib
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urljoin, urlsplit, urlencode, parse_qs
from urllib.request import Request, build_opener, HTTPCookieProcessor, HTTPRedirectHandler
from http.cookiejar import CookieJar

# PeekPili 与部分 TVBox 壳的 base.spider.Spider 是抽象基类，
# 直接继承可能触发 Can't instantiate abstract class Spider。
# 使用普通 object，显式实现 TVBox Python Spider 接口以兼容不同壳。
_BaseSpider = object

SITE = "https://m.xnhrsb.com"
UA = ("Mozilla/5.0 (Linux; Android 13; Mobile) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
TIMEOUT = 15
PAGE_SIZE = 24
LETTERS = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ") + ["0~9"]

# 首页导航真实观察到的分类路由；type_id 对应 /dsshiyitp/{id}.html
MAIN_CATEGORIES = [
    ("1", "电影"), ("2", "电视剧"), ("3", "综艺"),
    ("4", "动漫"), ("5", "短剧"),
]

# 过滤选项按实际分类页中可见的导航字段整理。过滤 URL 由站点 dsshiyisw 路由生成。
FILTERS = {
    "1": {
        "class": ["全部", "喜剧", "爱情", "恐怖", "动作", "科幻", "剧情", "战争", "警匪", "犯罪", "动画", "奇幻", "武侠", "冒险", "枪战", "悬疑", "惊悚", "经典", "青春", "文艺", "微电影", "古装", "历史", "运动", "农村", "网络电影"],
        "year": ["全部"] + [str(y) for y in range(2026, 2009, -1)],
        "area": ["全部", "大陆", "香港", "台湾", "美国", "法国", "英国", "日本", "韩国", "德国", "泰国", "印度", "意大利", "西班牙", "加拿大", "其他"],
        "lang": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "法语", "德语", "其它"],
    },
    "2": {
        "class": ["全部", "古装", "战争", "青春偶像", "喜剧", "家庭", "犯罪", "动作", "奇幻", "剧情", "历史", "经典", "乡村", "情景", "商战", "网剧", "其他"],
        "year": ["全部"] + [str(y) for y in range(2026, 2003, -1)],
        "area": ["全部", "内地", "韩国", "香港", "台湾", "日本", "美国", "泰国", "英国", "新加坡", "其他"],
        "lang": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    },
    "3": {
        "class": ["全部", "选秀", "情感", "访谈", "播报", "旅游", "音乐", "美食", "纪实", "曲艺", "生活", "游戏互动", "财经", "求职"],
        "year": ["全部"] + [str(y) for y in range(2026, 2003, -1)],
        "area": ["全部", "内地", "港台", "日韩", "欧美"],
        "lang": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    },
    "4": {
        "class": ["全部", "情感", "科幻", "热血", "推理", "搞笑", "冒险", "校园", "动作", "机战", "运动", "战争", "社会", "原创", "益智", "励志", "其他"],
        "year": ["全部"] + [str(y) for y in range(2026, 2003, -1)],
        "area": ["全部", "国产", "日本", "欧美", "其他"],
        "lang": ["全部", "国语", "英语", "粤语", "闽南语", "韩语", "日语", "其它"],
    },
    "5": {
        "class": ["全部", "短剧"], "year": ["全部", "2026", "2025", "2024", "2023", "2022"],
        "area": ["全部", "大陆"], "lang": ["全部", "国语"],
    },
}


def _text(value):
    value = html.unescape(str(value or ""))
    return re.sub(r"\s+", " ", value).strip()


def _minor(value):
    # 避免把明显涉及未成年人的条目带入列表或详情。
    s = str(value or "").lower()
    return any(k in s for k in ("萝莉", "幼女", "少女", "未成年", "童", "schoolgirl", "loli", "teen"))


def _decode_bytes(data, headers):
    enc = (headers.get("Content-Encoding") or "").lower()
    try:
        if "gzip" in enc:
            return gzip.decompress(data)
        if "deflate" in enc:
            try:
                return zlib.decompress(data)
            except Exception:
                return zlib.decompress(data, -zlib.MAX_WBITS)
    except Exception:
        pass
    return data


class _PageParser(HTMLParser):
    """收集链接、图片、表单和纯文本，不依赖 bs4/lxml。"""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.images = []
        self.forms = []
        self.text_parts = []
        self._a = None
        self._form = None
        self._select = None
        self._option = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self._a = {"href": a.get("href", ""), "title": a.get("title", ""), "text": [], "images": []}
        elif tag == "img":
            item = {"src": a.get("data-original") or a.get("data-src") or a.get("src") or "", "alt": a.get("alt", ""), "title": a.get("title", "")}
            self.images.append(item)
            if self._a is not None:
                self._a["images"].append(item)
        elif tag == "form":
            self._form = {"action": a.get("action", ""), "method": (a.get("method") or "get").lower(), "inputs": []}
        elif tag == "input" and self._form is not None:
            self._form["inputs"].append({"name": a.get("name", ""), "type": a.get("type", "text"), "placeholder": a.get("placeholder", ""), "value": a.get("value", "")})
        elif tag == "select" and self._form is not None:
            self._select = {"name": a.get("name", ""), "options": []}
        elif tag == "option" and self._select is not None:
            self._option = {"value": a.get("value", ""), "text": []}

    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            self._a["text"] = _text("".join(self._a["text"]))
            self.links.append(self._a)
            self._a = None
        elif tag == "option" and self._option is not None and self._select is not None:
            self._option["text"] = _text("".join(self._option["text"]))
            self._select["options"].append(self._option)
            self._option = None
        elif tag == "select" and self._select is not None and self._form is not None:
            self._form["inputs"].append(self._select)
            self._select = None
        elif tag == "form" and self._form is not None:
            self.forms.append(self._form)
            self._form = None

    def handle_data(self, data):
        if data:
            self.text_parts.append(data)
            if self._a is not None:
                self._a["text"].append(data)
            if self._option is not None:
                self._option["text"].append(data)


def _parse_html(source):
    p = _PageParser()
    try:
        p.feed(source or "")
        p.close()
    except Exception:
        pass
    return p


class Spider(object):
    name = "毒舌影视"

    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self.site = SITE
        self.host = SITE
        self.rawSite = SITE
        self.siteUrl = SITE
        self.HOST = SITE
        self.timeout = TIMEOUT
        self.cookie = ""
        self._opener = None
        self._cache = {}
        self._categories = list(MAIN_CATEGORIES)
        self._last_error = ""
        self._search_form = None
        self._build_opener()

    def _build_opener(self):
        jar = CookieJar()
        self._opener = build_opener(HTTPCookieProcessor(jar), HTTPRedirectHandler())

    def getName(self):
        return self.name

    def getDependence(self):
        return ""

    def init(self, extend="", *args, **kwargs):
        cfg = {}
        if isinstance(extend, dict):
            cfg = extend
        elif isinstance(extend, str) and extend.strip():
            try:
                cfg = json.loads(extend)
            except Exception:
                pass
        host = str(cfg.get("host") or cfg.get("site") or SITE).strip().rstrip("/")
        if not host.startswith(("http://", "https://")):
            host = "https://" + host
        self.site = host
        self.host = host
        self.rawSite = host
        self.siteUrl = host
        self.HOST = host
        self.timeout = max(5, min(int(cfg.get("timeout", TIMEOUT)), 40))
        self.cookie = str(cfg.get("cookie") or "")
        self._cache.clear()
        self._search_form = None
        self._build_opener()
        return ""

    def _request(self, url, referer=None, data=None, timeout=None):
        headers = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }
        if referer:
            headers["Referer"] = referer
        if self.cookie:
            headers["Cookie"] = self.cookie
        payload = None
        if data is not None:
            payload = urlencode(data).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = Request(url, data=payload, headers=headers)
        try:
            with self._opener.open(req, timeout=timeout or self.timeout) as resp:
                raw = resp.read()
                raw = _decode_bytes(raw, resp.headers)
                charset = resp.headers.get_content_charset() or "utf-8"
                try:
                    body = raw.decode(charset, "replace")
                except Exception:
                    body = raw.decode("utf-8", "replace")
                final_url = resp.geturl()
                self._last_error = ""
                return body, final_url
        except HTTPError as e:
            self._last_error = "HTTP %s" % e.code
            raise
        except (URLError, TimeoutError, OSError) as e:
            self._last_error = str(e)
            raise

    def _get(self, path_or_url, referer=None):
        url = path_or_url if str(path_or_url).startswith("http") else urljoin(self.site + "/", str(path_or_url).lstrip("/"))
        cached = self._cache.get(url)
        if cached and time.time() - cached[0] < 25:
            return cached[1], cached[2]
        body, final = self._request(url, referer=referer or self.site + "/")
        self._cache[url] = (time.time(), body, final)
        if len(self._cache) > 32:
            self._cache.pop(next(iter(self._cache)))
        return body, final

    def isVideoFormat(self, url, *args, **kwargs):
        return bool(re.search(r"\.(m3u8|mp4|mpd|flv|ts)(\?|#|$)", str(url or ""), re.I))

    def manualVideoCheck(self, *args, **kwargs):
        return False

    def action(self, action, *args, **kwargs):
        return ""

    def destroy(self, *args, **kwargs):
        self._cache.clear()
        return ""

    def _discover_search_form(self, source):
        parser = _parse_html(source)
        for form in parser.forms:
            for field in form.get("inputs", []):
                name = field.get("name", "")
                hint = (field.get("placeholder", "") + " " + name).lower()
                if name and (field.get("type") in ("text", "search") or any(x in hint for x in ("wd", "keyword", "search", "key", "q"))):
                    self._search_form = (form.get("action") or "/", form.get("method") or "get", name)
                    return self._search_form
        return None

    def _find_cards(self, source):
        parser = _parse_html(source)
        cards = {}
        for link in parser.links:
            href = html.unescape(link.get("href", ""))
            m = re.search(r"/dsshiyidt/(\d+)\.html", href)
            if not m:
                continue
            vid = m.group(1)
            card = cards.setdefault(vid, {"vod_id": vid, "vod_name": "", "vod_pic": "", "vod_remarks": ""})
            label = _text(link.get("title") or link.get("text"))
            if label and (not card["vod_name"] or len(label) > len(card["vod_name"])):
                card["vod_name"] = label
            for img in link.get("images", []):
                src = img.get("src", "")
                if src and not card["vod_pic"]:
                    card["vod_pic"] = urljoin(self.site + "/", src)
                alt = _text(img.get("alt") or img.get("title"))
                if alt and not card["vod_name"]:
                    card["vod_name"] = alt
            # 备注通常位于卡片标题附近，按详情链接周围的局部片段提取。
            pos = source.find(href)
            if pos >= 0 and not card["vod_remarks"]:
                nearby = source[max(0, pos - 500):pos + 900]
                rm = re.search(r"(更新至[^<]{1,30}|更新[^<]{0,20}|全\s*\d+\s*集|全集|已完结|HD(?:国语|中字|粤语)?|正片|抢先版|TC中字)", nearby, re.I)
                if rm:
                    card["vod_remarks"] = _text(rm.group(1))
        # 页面中部分海报链接和标题链接分离，按全页图片 alt/title 补齐。
        for vid, card in cards.items():
            if not card["vod_name"]:
                card["vod_name"] = "影片 " + vid
            if _minor(card["vod_name"]):
                card["_skip"] = True
        return [v for v in cards.values() if not v.get("_skip")]

    def _page_info(self, source, current):
        parser = _parse_html(source)
        pages = [int(current or 1)]
        for a in parser.links:
            href = a.get("href", "")
            m = re.search(r"/dsshiyisw/(\d+)-([^?#]+)\.html", href)
            if m:
                fields = m.group(2).split("-")
                # 分页槽位是第9段；年份槽位是末段，避免把年份误判为页数。
                if len(fields) > 8 and fields[8].isdigit():
                    try: pages.append(int(fields[8]))
                    except Exception: pass
        return max(pages or [1])

    def _make_category_url(self, tid, page=1, ext=None):
        tid = str(tid or "1")
        ext = ext if isinstance(ext, dict) else {}
        # dsshiyisw 路由有11个筛选槽；以下槽位来自真实页面链接：地区=1、类型=3、页码=9、年份=末槽。
        slots = [""] * 11
        aliases = {
            "area": 0, "by": 1, "class": 2, "type": 2,
            "lang": 3, "letter": 4, "state": 5, "order": 6,
            "page": 7, "year": 10,
        }
        for key, value in ext.items():
            k = str(key).lower()
            if k not in aliases or value in (None, "", "全部"):
                continue
            slots[aliases[k]] = str(value)
        slots[7] = str(page or 1) if int(page or 1) > 1 else ""
        # 生成完整固定槽位格式，避免过滤参数位置错乱。
        return "/dsshiyisw/%s-%s.html" % (tid, "-".join(quote(x, safe="") for x in slots))

    def _filters_for(self, tid):
        data = FILTERS.get(str(tid), {})
        result = []
        for key, values in data.items():
            result.append({"name": {"class": "类型", "year": "年份", "area": "地区", "lang": "语言"}.get(key, key),
                           "key": key,
                           "value": [{"n": v, "v": "" if v == "全部" else v} for v in values]})
        result.append({"name": "字母", "key": "letter",
                       "value": [{"n": "全部", "v": ""}] + [{"n": x, "v": x} for x in LETTERS]})
        result.append({"name": "排序", "key": "by",
                       "value": [{"n": "按时间", "v": "time"}, {"n": "按人气", "v": "hits"}, {"n": "按评分", "v": "score"}]})
        return result

    def homeContent(self, filter=False, *args, **kwargs):
        classes = [{"type_id": cid, "type_name": name} for cid, name in MAIN_CATEGORIES]
        # 同步抓取首页真实推荐列表，并从首页提取搜索表单。
        try:
            source, _ = self._get("/")
            self._discover_search_form(source)
            videos = self._find_cards(source)
        except Exception:
            videos = []
        filters = {cid: self._filters_for(cid) for cid, _ in MAIN_CATEGORIES} if filter else {}
        return {"class": classes, "filters": filters, "list": videos}

    def homeVideoContent(self, *args, **kwargs):
        try:
            source, _ = self._get("/")
            return {"list": self._find_cards(source)}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg="1", filter=False, extend=None, *args, **kwargs):
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        ext = extend if isinstance(extend, dict) else {}
        # 某些壳将筛选值放在 filter 参数中。
        if isinstance(filter, dict):
            ext.update(filter)
        if not ext and page == 1:
            path = "/dsshiyitp/%s.html" % quote(str(tid), safe="")
        else:
            path = self._make_category_url(tid, page, ext)
        try:
            source, _ = self._get(path)
            items = self._find_cards(source)
            pagecount = self._page_info(source, page)
            actual_limit = len(items) or PAGE_SIZE
            return {"page": page, "pagecount": max(page, pagecount), "limit": actual_limit,
                    "total": actual_limit * max(page, pagecount), "list": items}
        except Exception as e:
            return {"page": page, "pagecount": page, "limit": PAGE_SIZE, "total": 0, "list": [], "msg": _text(e)}

    def searchContent(self, key, *args, **kwargs):
        # 兼容 (key, quick, pg) 与 (key, pg, quick) 两类壳签名。
        quick = kwargs.get("quick", False)
        pg = kwargs.get("pg", kwargs.get("page", "1"))
        if len(args) == 1:
            if isinstance(args[0], (int, str)) and str(args[0]).isdigit():
                pg = args[0]
            else:
                quick = args[0]
        elif len(args) >= 2:
            if isinstance(args[0], (int, str)) and str(args[0]).isdigit():
                pg, quick = args[0], args[1]
            else:
                quick, pg = args[0], args[1]
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        keyword = _text(key)
        if not keyword:
            return {"page": page, "pagecount": 1, "limit": PAGE_SIZE, "total": 0, "list": []}
        try:
            if self._search_form is None:
                home, _ = self._get("/")
                self._discover_search_form(home)
            if not self._search_form:
                return {"page": page, "pagecount": 1, "limit": PAGE_SIZE, "total": 0, "list": [],
                        "msg": "未能从首页表单确认搜索 action/name，避免猜测搜索接口"}
            action, method, field = self._search_form
            url = urljoin(self.site + "/", action)
            payload = {field: keyword}
            if page > 1:
                payload["page"] = str(page)
            if method == "post":
                source, _ = self._request(url, referer=self.site + "/", data=payload)
            else:
                sep = "&" if "?" in url else "?"
                source, _ = self._get(url + sep + urlencode(payload))
            items = self._find_cards(source)
            actual_limit = len(items) or PAGE_SIZE
            pagecount = self._page_info(source, page)
            return {"page": page, "pagecount": pagecount, "limit": actual_limit,
                    "total": actual_limit * pagecount, "list": items}
        except Exception as e:
            return {"page": page, "pagecount": 1, "limit": PAGE_SIZE, "total": 0, "list": [], "msg": _text(e)}

    def _extract_meta(self, source):
        def pick(pattern, default=""):
            m = re.search(pattern, source, re.I | re.S)
            return _text(m.group(1)) if m else default
        title = pick(r"<h1[^>]*>(.*?)</h1>") or pick(r"<title[^>]*>(.*?)</title>").split("-")[0]
        pic = pick(r'<img[^>]+(?:data-original|data-src|src)=["\']([^"\']+)["\'][^>]*class=["\'][^"\']*(?:lazy|detail|poster)', "")
        if not pic:
            m = re.search(r'<img[^>]+(?:data-original|data-src|src)=["\']([^"\']+)', source, re.I)
            pic = m.group(1) if m else ""
        return title, urljoin(self.site + "/", pic) if pic else ""

    def _parse_play_items(self, source):
        parser = _parse_html(source)
        groups = {}
        for link in parser.links:
            href = html.unescape(link.get("href", ""))
            m = re.search(r"/dsshiyipy/(\d+)-(\d+)-(\d+)\.html", href)
            if not m:
                continue
            source_id = m.group(2)
            ep_no = m.group(3)
            ep_name = _text(link.get("title") or link.get("text")) or ("第%s集" % ep_no)
            groups.setdefault(source_id, []).append((int(ep_no), ep_name, urljoin(self.site + "/", href)))
        # 站点详情页可见的线路标题（如“光速-在线播放”）按出现顺序对应线路ID。
        names = re.findall(r">([^<>\r\n]{1,20}?)[\s\-—]*在线播放(?:<|$)", source)
        result = []
        for idx, sid in enumerate(sorted(groups, key=lambda x: int(x))):
            eps = sorted(groups[sid], key=lambda x: x[0])
            label = _text(names[idx]) if idx < len(names) else "线路%s" % sid
            result.append((label, ["%s$%s" % (n, u) for _, n, u in eps]))
        return result

    def detailContent(self, ids, *args, **kwargs):
        id_list = list(ids) if isinstance(ids, (list, tuple)) else re.split(r"[,|]", str(ids or ""))
        result = []
        for raw_id in id_list:
            vid = str(raw_id or "").strip()
            m = re.search(r"(\d+)", vid)
            if not m:
                continue
            vid = m.group(1)
            try:
                source, _ = self._get("/dsshiyidt/%s.html" % vid)
                title, pic = self._extract_meta(source)
                if not title:
                    title = "影片%s" % vid
                if _minor(title):
                    continue
                # 详情字段以站点页面原文为准，不虚构缺失的演员/导演信息。
                text_all = _text(" ".join(_parse_html(source).text_parts))
                def field(label):
                    mm = re.search(r"%s\s*[:：]\s*([^\s]{1,100})" % re.escape(label), text_all)
                    return mm.group(1) if mm else ""
                year = field("年份") or (re.search(r"\b(?:19|20)\d{2}\b", source).group(0) if re.search(r"\b(?:19|20)\d{2}\b", source) else "")
                area = field("地区")
                actor = ""
                mm = re.search(r"主演\s*[:：]\s*(.*?)(?:导演\s*[:：]|编剧\s*[:：]|语言\s*[:：]|更新\s*[:：]|豆瓣\s*[:：])", text_all)
                if mm: actor = _text(mm.group(1))
                director = field("导演")
                lang = field("语言")
                intro = ""
                mm = re.search(r"影片介绍.*?(?:Movie Details)?\s*(.*?)(?:光速[-—]在线播放|极速[-—]在线播放|索尼[-—]在线播放|猜您还喜欢)", source, re.I | re.S)
                if mm:
                    intro = _text(re.sub(r"<[^>]+>", " ", mm.group(1)))
                play_groups = self._parse_play_items(source)
                play_from = "$$$".join(x[0] for x in play_groups) if play_groups else ""
                play_url = "$$$".join("#".join(x[1]) for x in play_groups) if play_groups else ""
                result.append({
                    "vod_id": vid, "vod_name": title, "vod_pic": pic,
                    "vod_year": year, "vod_area": area, "vod_lang": lang,
                    "vod_actor": actor, "vod_director": director,
                    "vod_type": "", "vod_remarks": "",
                    "vod_content": intro, "vod_play_from": play_from,
                    "vod_play_url": play_url,
                })
            except Exception as e:
                result.append({"vod_id": vid, "vod_name": "详情加载失败", "vod_pic": "", "vod_remarks": _text(e),
                               "vod_content": _text(e), "vod_play_from": "", "vod_play_url": ""})
        return {"list": result}

    def _decode_player_url(self, data):
        url = str(data.get("url") or data.get("link") or "").strip()
        enc = str(data.get("encrypt") or "0")
        try:
            if enc == "1":
                url = unquote(url)
            elif enc == "2":
                raw = base64.b64decode(url + "=" * (-len(url) % 4))
                url = raw.decode("utf-8", "replace")
        except Exception:
            pass
        return url.replace("\\/", "/").strip()

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        play_page = str(id or "").strip()
        if not play_page:
            return {"parse": 1, "jx": 0, "url": "", "header": {}}
        if not play_page.startswith("http"):
            play_page = urljoin(self.site + "/", play_page)
        try:
            source, final_url = self._get(play_page, referer=self.site + "/")
            real = ""
            # MacCMS 风格 player_aaaa 数据对象；只解码页面公开给浏览器的 url 字段。
            m = re.search(r"player_aaaa\s*=\s*(\{.*?\})\s*;", source, re.I | re.S)
            if m:
                try:
                    pdata = json.loads(m.group(1))
                    real = self._decode_player_url(pdata)
                except Exception:
                    u = re.search(r'["\']url["\']\s*:\s*["\']([^"\']+)', m.group(1))
                    if u: real = u.group(1).replace("\\/", "/")
            if not real:
                m = re.search(r'<iframe[^>]+src=["\']([^"\']+)', source, re.I)
                if m: real = urljoin(final_url, html.unescape(m.group(1)))
            if not real:
                m = re.search(r'https?:\\?/\\?/[^\s"\'<>]+?\.(?:m3u8|mp4)(?:\?[^\s"\'<>]*)?', source, re.I)
                if m: real = m.group(0).replace("\\/", "/")
            if not real:
                return {"parse": 1, "jx": 0, "url": final_url, "header": {"User-Agent": UA, "Referer": self.site + "/", "Origin": self.site}}
            direct = self.isVideoFormat(real)
            return {"parse": 0 if direct else 1, "jx": 0, "url": real,
                    "header": {"User-Agent": UA, "Referer": final_url, "Origin": urlsplit(final_url).scheme + "://" + urlsplit(final_url).netloc},
                    "format": "application/x-mpegURL" if ".m3u8" in real.lower() else ""}
        except Exception as e:
            return {"parse": 1, "jx": 0, "url": play_page, "header": {"User-Agent": UA, "Referer": self.site + "/"}, "msg": _text(e)}

    def localProxy(self, params, *args, **kwargs):
        """标准 localProxy 三元组；对传入的公开 m3u8 做透传，不尝试绕过鉴权。"""
        if not isinstance(params, dict):
            params = {}
        url = params.get("url", "")
        if isinstance(url, (list, tuple)):
            url = url[0] if url else ""
        url = unquote(str(url or ""))
        if not url.startswith(("http://", "https://")):
            return [400, "text/plain", "missing url"]
        try:
            body, _ = self._request(url, referer=params.get("referer") or self.site + "/")
            return [200, "application/vnd.apple.mpegurl", body]
        except Exception as e:
            return [502, "text/plain", "upstream error: " + _text(e)]


# 兼容部分壳将 Spider 类名以外的模块属性作为入口。
__all__ = ["Spider"]