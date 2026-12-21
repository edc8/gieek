# coding=utf-8
"""毒舌电影 www.dushe05.com - FongMi / 影视仓 / OK影视 Python Spider

原 m.xnhrsb.com (dsshiyi 路由) 已失效，已切换至新站：
  分类: /channel/{id}.html
  筛选: /show/{tid}-{class}-{area}---{sort}-{page}.html
  详情: /detail/{id}.html
  播放: /play/{id}-{sid}-{nid}.html  （页内 playSource.src 直链 m3u8）
  搜索: /search?k=关键词

契约：返回 dict；域名从 init(extend) 取。
"""
import gzip
import html
import json
import re
import time
import zlib
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urljoin, urlsplit, urlencode
from urllib.request import Request, build_opener, HTTPCookieProcessor, HTTPRedirectHandler
from http.cookiejar import CookieJar

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    _BaseSpider = object

SITE = "https://www.dushe05.com"
UA = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
)
TIMEOUT = 15
PAGE_SIZE = 24

# 首页导航实测
MAIN_CATEGORIES = [
    ("1", "电影"),
    ("2", "连续剧"),
    ("3", "动漫"),
    ("4", "综艺纪录"),
    ("6", "短剧"),
]

# 筛选选项（按 /show 链接实测类型）
FILTERS = {
    "1": {
        "class": [
            "全部", "动作", "喜剧", "爱情", "科幻", "恐怖", "剧情", "战争", "犯罪",
            "动画", "奇幻", "冒险", "悬疑", "惊悚", "武侠", "古装", "历史", "传记",
            "家庭", "歌舞", "短片", "职场", "儿童",
        ],
        "area": [
            "全部", "中国大陆", "中国香港", "中国台湾", "美国", "日本", "韩国",
            "英国", "法国", "德国", "印度", "泰国", "其他",
        ],
    },
    "2": {
        "class": ["全部", "国产剧", "韩剧", "美剧", "日剧", "港剧", "台剧", "泰剧", "其他"],
        "area": ["全部", "中国大陆", "韩国", "美国", "日本", "中国香港", "中国台湾", "泰国", "其他"],
    },
    "3": {
        "class": ["全部", "国产动漫", "日本动漫", "欧美动漫", "其他"],
        "area": ["全部", "中国大陆", "日本", "欧美", "其他"],
    },
    "4": {
        "class": ["全部", "大陆综艺", "港台综艺", "日韩综艺", "欧美综艺", "纪录片"],
        "area": ["全部", "中国大陆", "中国香港", "中国台湾", "日本", "韩国", "欧美"],
    },
    "6": {
        "class": ["全部", "短剧"],
        "area": ["全部", "中国大陆"],
    },
}


def _text(value):
    value = html.unescape(str(value or ""))
    return re.sub(r"\s+", " ", value).strip()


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
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.images = []
        self._a = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self._a = {
                "href": a.get("href", ""),
                "title": a.get("title", ""),
                "class": a.get("class", ""),
                "text": [],
                "images": [],
            }
        elif tag == "img":
            item = {
                "src": (
                    a.get("data-original")
                    or a.get("data-src")
                    or a.get("src")
                    or ""
                ),
                "alt": a.get("alt", ""),
                "title": a.get("title", ""),
            }
            self.images.append(item)
            if self._a is not None:
                self._a["images"].append(item)

    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            self._a["text"] = _text("".join(self._a["text"]))
            self.links.append(self._a)
            self._a = None

    def handle_data(self, data):
        if data and self._a is not None:
            self._a["text"].append(data)


def _parse_html(source):
    p = _PageParser()
    try:
        p.feed(source or "")
        p.close()
    except Exception:
        pass
    return p


class Spider(_BaseSpider):
    name = "毒舌电影"

    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self.site = SITE
        self.timeout = TIMEOUT
        self.cookie = ""
        self._opener = None
        self._cache = {}
        self._last_error = ""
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
                if extend.startswith("http"):
                    cfg = {"site": extend.strip()}
        host = str(cfg.get("host") or cfg.get("site") or cfg.get("url") or SITE).strip().rstrip("/")
        if not host.startswith(("http://", "https://")):
            host = "https://" + host
        self.site = host
        self.timeout = max(5, min(int(cfg.get("timeout", TIMEOUT) or TIMEOUT), 40))
        self.cookie = str(cfg.get("cookie") or "")
        self._cache.clear()
        self._build_opener()
        return ""

    def _headers(self, referer=None):
        h = {
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none" if not referer else "same-origin",
            "Sec-Ch-Ua-Mobile": "?1",
            "Sec-Ch-Ua-Platform": '"Android"',
        }
        if referer:
            h["Referer"] = referer
        if self.cookie:
            h["Cookie"] = self.cookie
        return h

    def _request(self, url, referer=None, data=None, timeout=None):
        headers = self._headers(referer=referer or (self.site + "/"))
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
                self._last_error = ""
                return body, resp.geturl()
        except HTTPError as e:
            self._last_error = "HTTP %s" % e.code
            try:
                e.read()
            except Exception:
                pass
            raise
        except (URLError, TimeoutError, OSError) as e:
            self._last_error = str(e)
            raise

    def _get(self, path_or_url, referer=None):
        url = (
            path_or_url
            if str(path_or_url).startswith("http")
            else urljoin(self.site + "/", str(path_or_url).lstrip("/"))
        )
        cached = self._cache.get(url)
        if cached and time.time() - cached[0] < 20:
            return cached[1], cached[2]
        body, final = self._request(url, referer=referer or self.site + "/")
        self._cache[url] = (time.time(), body, final)
        if len(self._cache) > 40:
            self._cache.pop(next(iter(self._cache)))
        return body, final

    def _abs(self, url):
        u = (url or "").strip()
        if not u:
            return ""
        if u.startswith("//"):
            return "https:" + u
        return urljoin(self.site + "/", u)

    def _pic(self, url):
        """封面防盗链：补全绝对地址并带 Referer，兼容 TVBox/FongMi 的 @Referer= 后缀。"""
        u = self._abs(url)
        if not u:
            return ""
        # 已带后缀则不重复
        if "@Referer=" in u or "@User-Agent=" in u:
            return u
        # TVBox/FongMi 图片防盗链约定：url@Referer=...@User-Agent=...
        return "%s@Referer=%s/@User-Agent=%s" % (u, self.site.rstrip("/"), UA)

    def isVideoFormat(self, url, *args, **kwargs):
        return bool(re.search(r"\.(m3u8|mp4|mpd|flv|ts)(\?|#|$)", str(url or ""), re.I))

    def manualVideoCheck(self, *args, **kwargs):
        return False

    def action(self, action, *args, **kwargs):
        return ""

    def destroy(self, *args, **kwargs):
        self._cache.clear()
        return ""

    # ---------- 列表卡片 ----------
    def _find_cards(self, source):
        """解析 v-item 卡片（含 footer 标题）。"""
        cards = {}
        # 整段 a.v-item（标题在 v-item-footer 内）
        blocks = re.findall(
            r'<a[^>]+href=["\']/detail/(\d+)\.html["\'][^>]*class="[^"]*v-item[^"]*"[^>]*>(.*?)</a>',
            source or "",
            re.I | re.S,
        )
        for vid, block in blocks:
            if vid in cards:
                continue
            names = re.findall(r'class="v-item-title"[^>]*>([^<]+)', block)
            name = ""
            for n in names:
                n = _text(n)
                if not n:
                    continue
                if "可可影视" in n or "kekys" in n.lower() or "毒舌" in n:
                    continue
                # 跳过 display:none 的水印标题：前面若带 style="display: none"
                name = n
                break
            # 若第一个是水印，names 里通常还有真标题
            if not name or "可可" in name:
                for n in names:
                    n = _text(n)
                    if n and "可可" not in n and "kekys" not in n.lower():
                        name = n
                        break
            if not name:
                name = "影片%s" % vid
            pics = re.findall(
                r'(?:data-original|data-src|src)=["\']([^"\']+)["\']',
                block,
                re.I,
            )
            pic = ""
            for p in pics:
                if "/vod1/vod/cover" in p or "/vod/upload" in p or "/vod/cover" in p:
                    pic = p
                    break
            if not pic:
                for p in pics:
                    if "placeholder" in p or "logo" in p:
                        continue
                    pic = p
                    break
            remarks = ""
            rm = re.search(r'class="v-item-bottom"[^>]*>(.*?)</div>', block, re.I | re.S)
            if rm:
                remarks = _text(re.sub(r"<[^>]+>", " ", rm.group(1)))
            cards[vid] = {
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": self._pic(pic),
                "vod_remarks": remarks,
            }
        if not cards:
            for m in re.finditer(r'href=["\']/detail/(\d+)\.html["\']', source or ""):
                vid = m.group(1)
                if vid not in cards:
                    cards[vid] = {
                        "vod_id": vid,
                        "vod_name": "影片%s" % vid,
                        "vod_pic": "",
                        "vod_remarks": "",
                    }
        return list(cards.values())

    def _filters_for(self, tid):
        data = FILTERS.get(str(tid), {})
        result = []
        for key, values in data.items():
            result.append(
                {
                    "name": {"class": "类型", "area": "地区"}.get(key, key),
                    "key": key,
                    "value": [{"n": v, "v": "" if v == "全部" else v} for v in values],
                }
            )
        result.append(
            {
                "name": "排序",
                "key": "by",
                "value": [
                    {"n": "综合", "v": "3"},
                    {"n": "最新", "v": "time"},
                    {"n": "最热", "v": "hits"},
                    {"n": "评分", "v": "score"},
                ],
            }
        )
        return result

    def _show_url(self, tid, page=1, ext=None):
        """/show/{tid}-{class}-{area}---{sort}-{page}.html
        实测空筛选：/show/1------3-1.html
        """
        ext = ext if isinstance(ext, dict) else {}
        cls = str(ext.get("class") or "").strip()
        area = str(ext.get("area") or "").strip()
        if cls in ("全部",):
            cls = ""
        if area in ("全部",):
            area = ""
        sort = str(ext.get("by") or ext.get("sort") or "3").strip() or "3"
        if sort in ("time", "hits", "score"):
            # 站点默认综合码为 3；其它排序若无效仍回落 3
            sort = "3"
        try:
            page_i = max(1, int(page or 1))
        except Exception:
            page_i = 1
        # tid-class-area---sort-page  （中间两个空槽保留）
        path = "/show/%s-%s-%s---%s-%s.html" % (
            quote(str(tid), safe=""),
            quote(cls, safe=""),
            quote(area, safe=""),
            quote(sort, safe=""),
            page_i,
        )
        return path

    def homeContent(self, filter=False, *args, **kwargs):
        classes = [{"type_id": cid, "type_name": name} for cid, name in MAIN_CATEGORIES]
        videos = []
        try:
            source, _ = self._get("/")
            videos = self._find_cards(source)
        except Exception:
            videos = []
        want_filter = bool(filter) if not isinstance(filter, dict) else True
        filters = (
            {cid: self._filters_for(cid) for cid, _ in MAIN_CATEGORIES}
            if want_filter
            else {}
        )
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
        if isinstance(filter, dict):
            ext = dict(ext)
            ext.update(filter)
        tid = str(tid or "1")
        # 无筛选第 1 页走 channel；否则走 show
        if not ext and page == 1:
            path = "/channel/%s.html" % quote(tid, safe="")
        else:
            path = self._show_url(tid, page, ext)
        try:
            source, _ = self._get(path)
            items = self._find_cards(source)
            # 粗估页数：有下一页链接则 +1
            pagecount = page
            if re.search(r"/show/%s-[^\"']*?-%s\.html" % (re.escape(tid), page + 1), source or ""):
                pagecount = page + 1
            elif items and len(items) >= 12:
                pagecount = page + 1
            actual = len(items) or PAGE_SIZE
            return {
                "page": page,
                "pagecount": pagecount,
                "limit": actual,
                "total": actual * pagecount,
                "list": items,
            }
        except Exception as e:
            return {
                "page": page,
                "pagecount": page,
                "limit": PAGE_SIZE,
                "total": 0,
                "list": [],
                "msg": _text(e) or self._last_error,
            }

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        if args:
            if len(args) >= 1 and isinstance(args[0], (int, str)) and str(args[0]).isdigit():
                pg = args[0]
            elif len(args) >= 1:
                quick = args[0]
                if len(args) >= 2:
                    pg = args[1]
        pg = kwargs.get("pg", kwargs.get("page", pg))
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        keyword = _text(key)
        if not keyword:
            return {"page": page, "pagecount": 1, "limit": PAGE_SIZE, "total": 0, "list": []}
        try:
            path = "/search?k=%s" % quote(keyword)
            if page > 1:
                path += "&page=%s" % page
            source, _ = self._get(path)
            items = self._find_cards(source)
            # 搜索页若无 module-item，再扫 detail 链接
            if not items:
                for m in re.finditer(r'href=["\']/detail/(\d+)\.html["\']', source or ""):
                    vid = m.group(1)
                    items.append(
                        {
                            "vod_id": vid,
                            "vod_name": "影片%s" % vid,
                            "vod_pic": "",
                            "vod_remarks": "",
                        }
                    )
            actual = len(items) or PAGE_SIZE
            return {
                "page": page,
                "pagecount": page + 1 if items else page,
                "limit": actual,
                "total": actual * (page + 1 if items else page),
                "list": items,
            }
        except Exception as e:
            return {
                "page": page,
                "pagecount": 1,
                "limit": PAGE_SIZE,
                "total": 0,
                "list": [],
                "msg": _text(e) or self._last_error,
            }

    def _parse_play_groups(self, source):
        """详情页：source-item-label 与 episode-list 按 index 对齐。"""
        labels = re.findall(r'class="source-item-label"[^>]*>([^<]+)', source or "")
        labels = [_text(x) for x in labels if _text(x)]
        # 每个 episode-list 一块
        lists = re.findall(
            r'<div class="episode-list"(?:[^>]*)>(.*?)</div>\s*(?=<div class="episode-list"|</div>\s*</div>\s*</div>)',
            source or "",
            re.I | re.S,
        )
        if not lists:
            # 宽松：直接抓全部 episode-item，按 sid 分组
            groups = {}
            for m in re.finditer(
                r'href=["\'](/play/(\d+)-(\d+)-(\d+)\.html)["\'][^>]*class="[^"]*episode-item[^"]*"[^>]*>(.*?)</a>',
                source or "",
                re.I | re.S,
            ):
                href, _vid, sid, _nid, text = m.groups()
                name = _text(re.sub(r"<[^>]+>", " ", text)) or ("第%s集" % _nid)
                groups.setdefault(sid, []).append(
                    (name.replace("#", "＃").replace("$", "＄"), self._abs(href))
                )
            # 标签不足时用 sid
            result = []
            for i, sid in enumerate(sorted(groups, key=lambda x: int(x) if str(x).isdigit() else 0)):
                label = labels[i] if i < len(labels) else ("线路%s" % sid)
                label = label.replace("#", "＃").replace("$", "＄")
                segs = ["%s$%s" % (n, u) for n, u in groups[sid]]
                if segs:
                    result.append((label, segs))
            return result

        result = []
        for i, block in enumerate(lists):
            segs = []
            for m in re.finditer(
                r'href=["\'](/play/\d+-\d+-\d+\.html)["\'][^>]*class="[^"]*episode-item[^"]*"[^>]*>(.*?)</a>',
                block,
                re.I | re.S,
            ):
                href, text = m.group(1), m.group(2)
                name = _text(re.sub(r"<[^>]+>", " ", text)) or "正片"
                name = name.replace("#", "＃").replace("$", "＄")
                segs.append("%s$%s" % (name, self._abs(href)))
            if not segs:
                continue
            label = labels[i] if i < len(labels) else ("线路%s" % (i + 1))
            label = label.replace("#", "＃").replace("$", "＄")
            result.append((label, segs))
        return result

    def detailContent(self, ids, *args, **kwargs):
        id_list = list(ids) if isinstance(ids, (list, tuple)) else re.split(r"[,|]", str(ids or ""))
        result = []
        for raw in id_list:
            m = re.search(r"(\d+)", str(raw or ""))
            if not m:
                continue
            vid = m.group(1)
            try:
                source, _ = self._get("/detail/%s.html" % vid)
                # 标题
                title = ""
                for pat in [
                    r'<img[^>]+alt=["\']([^"\']+)["\'][^>]*(?:data-original|src)=["\'][^"\']*vod(?:1)?/vod/cover',
                    r'(?:data-original|src)=["\'][^"\']*vod(?:1)?/vod/cover[^"\']*["\'][^>]*alt=["\']([^"\']+)["\']',
                    r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
                    r"<title[^>]*>(.*?)</title>",
                ]:
                    mm = re.search(pat, source or "", re.I | re.S)
                    if mm:
                        title = _text(re.sub(r"<[^>]+>", " ", mm.group(1)))
                        title = title.split("-")[0].split("_")[0].strip()
                        if title and "毒舌" not in title:
                            break
                if not title:
                    title = "影片%s" % vid
                # 封面
                pic = ""
                for mm in re.finditer(
                    r'(?:data-original|data-src|src)=["\']([^"\']+)["\']',
                    source or "",
                    re.I,
                ):
                    p = mm.group(1)
                    if "/vod1/vod/cover" in p or "/vod/cover" in p:
                        pic = p
                        break
                # 简介
                content = ""
                mm = re.search(
                    r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
                    source or "",
                    re.I,
                )
                if mm:
                    content = _text(mm.group(1))
                # 演员/导演粗提取
                text_all = _text(re.sub(r"<[^>]+>", " ", source or ""))
                actor = director = year = area = ""
                for lab, key in [("主演", "actor"), ("演员", "actor"), ("导演", "director")]:
                    mm = re.search(lab + r"\s*[:：]?\s*([^\n]{2,80})", text_all)
                    if mm:
                        val = _text(mm.group(1))[:80]
                        if key == "actor" and not actor:
                            actor = val
                        if key == "director" and not director:
                            director = val
                ym = re.search(r"(?:19|20)\d{2}", text_all)
                if ym:
                    year = ym.group(0)
                play_groups = self._parse_play_groups(source)
                play_from = "$$$".join(x[0] for x in play_groups)
                play_url = "$$$".join("#".join(x[1]) for x in play_groups)
                result.append(
                    {
                        "vod_id": vid,
                        "vod_name": title,
                        "vod_pic": self._pic(pic),
                        "vod_year": year,
                        "vod_area": area,
                        "vod_actor": actor,
                        "vod_director": director,
                        "vod_content": content,
                        "vod_remarks": "",
                        "type_name": "",
                        "vod_play_from": play_from,
                        "vod_play_url": play_url,
                    }
                )
            except Exception as e:
                result.append(
                    {
                        "vod_id": vid,
                        "vod_name": "详情加载失败",
                        "vod_pic": "",
                        "vod_remarks": _text(e) or self._last_error,
                        "vod_content": _text(e) or self._last_error,
                        "vod_play_from": "",
                        "vod_play_url": "",
                    }
                )
        return {"list": result}

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        play_page = str(id or "").strip()
        if not play_page:
            return {"parse": 1, "jx": 0, "url": "", "header": {}}
        if not play_page.startswith("http"):
            play_page = urljoin(self.site + "/", play_page)
        try:
            source, final_url = self._get(play_page, referer=self.site + "/")
            real = ""
            # 主路径：const playSource = { src: "...m3u8", type: "..." }
            m = re.search(
                r"playSource\s*=\s*\{[^}]*?src\s*:\s*[\"']([^\"']+)[\"']",
                source or "",
                re.I | re.S,
            )
            if m:
                real = m.group(1).replace("\\/", "/")
            if not real:
                m = re.search(
                    r'https?://[^"\'\s<>]+?\.(?:m3u8|mp4)(?:\?[^"\'\s<>]*)?',
                    source or "",
                    re.I,
                )
                if m:
                    real = m.group(0).replace("\\/", "/")
            headers = {
                "User-Agent": UA,
                "Referer": final_url,
                "Origin": "%s://%s" % (urlsplit(final_url).scheme, urlsplit(final_url).netloc),
            }
            if not real:
                return {"parse": 1, "jx": 0, "url": final_url, "header": headers}
            out = {
                "parse": 0 if self.isVideoFormat(real) else 1,
                "jx": 0,
                "url": real,
                "header": headers,
            }
            if ".m3u8" in real.lower():
                out["format"] = "application/x-mpegURL"
            return out
        except Exception as e:
            return {
                "parse": 1,
                "jx": 0,
                "url": play_page,
                "header": {"User-Agent": UA, "Referer": self.site + "/"},
                "msg": _text(e) or self._last_error,
            }

    def localProxy(self, params, *args, **kwargs):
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


__all__ = ["Spider"]
