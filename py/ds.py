# coding=utf-8
# //@name:毒舌电影
# //@id:dushe06
# //@version:1
# //@remark:dushe06.com CMS站 | 分类channel | 播放页直出m3u8 | 个人研究

import json
import re
import time
from urllib.parse import quote, urljoin

import requests

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider:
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
        def detailContent(self, ids):
            return {}
        def searchContent(self, key, quick, pg="1"):
            return {}
        def playerContent(self, flag, id, vipFlags):
            return {}
        def localProxy(self, param):
            return [404, "text/plain", ""]
        def getDependence(self):
            return ""
        def getName(self):
            return ""

HOST = "https://www.dushe06.com"
MIRRORS = ("https://www.dushe06.com",)
PAGE_SIZE = 48
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)
NAV_HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Upgrade-Insecure-Requests": "1",
    "Referer": HOST + "/",
}

# 一级分类（与站点侧栏一致）
CATEGORIES = (
    ("1", "电影"),
    ("2", "连续剧"),
    ("3", "动漫"),
    ("4", "综艺纪录"),
    ("6", "短剧"),
    ("new", "今日更新"),
)

TITLE_RE = re.compile(r'<div class="v-item-title">([^<]+)</div>')
DETAIL_HREF_RE = re.compile(r'href="(/detail/(\d+)\.html)"')
COVER_RE = re.compile(
    r'data-original="((?:/vod1/|/vod/)[^"]+|https?://[^"]*vod[^"]*cover[^"]+)"'
)
SOURCE_LABEL_RE = re.compile(
    r'class="source-item[^"]*"[^>]*>.*?<span class="source-item-label">([^<]+)</span>',
    re.S,
)
EP_LINK_RE = re.compile(
    r'href="(/play/(\d+)-(\d+)-(\d+)\.html)"[^>]*class="episode-item"[^>]*>\s*<span>([^<]*)</span>',
    re.S,
)
M3U8_RE = re.compile(r'(https?://[^"\'>\s]+\.m3u8[^"\'>\s]*)')
DESC_RE = re.compile(r'class="detail-desc[^"]*"[^>]*>\s*([^<]+)', re.S)
NAME_RE = re.compile(r'<title>([^<\-]+)')


class Spider(BaseSpider):
    def __init__(self):
        self.host = HOST
        self.session = requests.Session()
        self.session.headers.update(NAV_HEADERS)
        self._cache = {}
        self._cache_ttl = 120

    def getName(self, *args):
        return "毒舌电影"

    def init(self, extend="", *args):
        extend = extend or ""
        if extend.startswith("http"):
            self.host = extend.rstrip("/")
        self.session.headers["Referer"] = self.host + "/"
        # 预热
        try:
            self.session.get(self.host + "/", timeout=10)
        except Exception:
            pass
        return "ok"

    def getDependence(self, *args):
        return ""

    def isVideoFormat(self, url, *args):
        if not url:
            return False
        u = url.lower()
        return any(x in u for x in (".m3u8", ".mp4", ".flv", ".mkv"))

    def manualVideoCheck(self, *args):
        return False

    # ---------- helpers ----------
    def _get(self, path, timeout=12):
        url = path if path.startswith("http") else (self.host + path)
        key = url
        now = time.time()
        if key in self._cache and now - self._cache[key][0] < self._cache_ttl:
            return self._cache[key][1]
        last_err = None
        for base in (self.host,) + tuple(m for m in MIRRORS if m != self.host):
            try:
                full = url if url.startswith("http") else (base + path)
                r = self.session.get(full, timeout=timeout, allow_redirects=True)
                if r.status_code == 200 and r.text:
                    self._cache[key] = (now, r.text)
                    return r.text
            except Exception as e:
                last_err = e
                continue
        if last_err:
            raise last_err
        return ""

    def _abs(self, u):
        if not u:
            return ""
        if u.startswith("//"):
            return "https:" + u
        if u.startswith("http"):
            return u
        return urljoin(self.host + "/", u)

    def _parse_list(self, html):
        """从列表页提取视频卡片（按 module-item 切块，保证 id/标题对齐）"""
        items = []
        blocks = re.split(r'class="module-item"', html)
        if len(blocks) < 2:
            blocks = re.split(r'class="v-item"', html)
        for blk in blocks[1:]:
            m_id = re.search(r'href="/detail/(\d+)\.html"', blk)
            if not m_id:
                continue
            vod_id = m_id.group(1)
            titles = TITLE_RE.findall(blk)
            name = ""
            for t in titles:
                t = t.strip()
                if t and "可可影视" not in t and "kekys" not in t.lower():
                    name = t
                    break
            if not name and titles:
                name = titles[-1].strip()
            covers = COVER_RE.findall(blk)
            pic = ""
            for c in covers:
                if "placeholder" in c:
                    continue
                pic = self._abs(c)
                break
            if not pic and covers:
                pic = self._abs(covers[-1])
            remarks = ""
            m_rm = re.search(r'v-item-bottom[^>]*>.*?<span>\s*([^<]+)', blk, re.S)
            if m_rm:
                remarks = m_rm.group(1).strip()
            items.append(
                {
                    "vod_id": vod_id,
                    "vod_name": name or vod_id,
                    "vod_pic": pic,
                    "vod_remarks": remarks,
                }
            )
        seen = set()
        out = []
        for it in items:
            if it["vod_id"] in seen:
                continue
            seen.add(it["vod_id"])
            out.append(it)
        return out

    # ---------- 13 interfaces ----------
    def homeContent(self, filter=False, *args):
        classes = [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES]
        # filters 必须是 dict
        filters = {}
        for tid, _ in CATEGORIES:
            filters[tid] = []
        # 首页推荐
        try:
            html = self._get("/")
            videos = self._parse_list(html)[:24]
        except Exception:
            videos = []
        return {
            "class": classes,
            "filters": filters,
            "list": videos,
        }

    def homeVideoContent(self, *args):
        try:
            html = self._get("/")
            return {"list": self._parse_list(html)[:30]}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter=False, extend=None, *args):
        pg = str(pg or "1")
        tid = str(tid or "1")
        try:
            if tid == "new":
                path = "/label/new.html"
            else:
                # 站点分页实测 /channel/{id}.html 首屏约48条；多页模式尝试 -{pg}
                if pg == "1":
                    path = f"/channel/{tid}.html"
                else:
                    path = f"/channel/{tid}-{pg}.html"
            html = self._get(path)
            videos = self._parse_list(html)
            # 若第二页与第一页相同则视为无更多
            pagecount = 1 if (pg != "1" and not videos) else (10 if videos else 1)
            if pg != "1" and videos:
                pagecount = max(int(pg) + 1, 2)
            return {
                "page": int(pg),
                "pagecount": pagecount,
                "limit": PAGE_SIZE,
                "total": pagecount * PAGE_SIZE,
                "list": videos,
            }
        except Exception:
            return {
                "page": int(pg),
                "pagecount": 1,
                "limit": PAGE_SIZE,
                "total": 0,
                "list": [],
            }

    def detailContent(self, ids, *args):
        if isinstance(ids, list):
            vod_id = str(ids[0])
        else:
            vod_id = str(ids)
        html = self._get(f"/detail/{vod_id}.html")
        name = ""
        m = re.search(r"<title>([^<\-－]+)", html)
        if m:
            name = m.group(1).strip()
        m2 = re.search(
            r'class="(?:detail-title|vod-title|title)[^"]*"[^>]*>\s*([^<]{1,80})',
            html,
        )
        if m2 and m2.group(1).strip() and "推荐" not in m2.group(1):
            name = m2.group(1).strip()
        covers = COVER_RE.findall(html)
        pic = self._abs(covers[0]) if covers else ""
        desc = ""
        md = DESC_RE.search(html)
        if md:
            desc = re.sub(r"\s+", " ", md.group(1)).strip()

        # 线路名
        source_labels = SOURCE_LABEL_RE.findall(html)
        source_labels = [s.strip() for s in source_labels if s.strip()]

        # 每个 episode-list 对应一条线路
        ep_blocks = re.findall(
            r'<div class="episode-list"[^>]*>(.*?)</div>\s*(?=<div class="episode-list"|</div>\s*</div>\s*<div class=")',
            html,
            re.S,
        )
        if not ep_blocks:
            # 宽松回退：整页抓 play 链接
            ep_blocks = [html]

        play_from = []
        play_url = []
        for idx, blk in enumerate(ep_blocks):
            label = source_labels[idx] if idx < len(source_labels) else f"线路{idx+1}"
            eps = []
            for m in re.finditer(
                r'href="(/play/(\d+)-(\d+)-(\d+)\.html)"[^>]*>\s*<span>([^<]*)</span>',
                blk,
            ):
                path, vid, sid, eid, ename = m.groups()
                ename = (ename or "").strip() or f"{sid}-{eid}"
                # id 编码：path 方便 playerContent 直接打开
                eps.append(f"{ename}${path}")
            if not eps:
                continue
            play_from.append(label)
            play_url.append("#".join(eps))

        if not play_from:
            # 最后兜底：任意 play 链接
            links = re.findall(r'href="(/play/\d+-\d+-\d+\.html)"', html)
            links = list(dict.fromkeys(links))
            if links:
                play_from = ["默认"]
                play_url = ["#".join(f"第{i+1}集${p}" for i, p in enumerate(links))]

        vod = {
            "vod_id": vod_id,
            "vod_name": name or vod_id,
            "vod_pic": pic,
            "vod_content": desc,
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1", *args):
        """
        站点搜索结果由前端 JS + 签名 API 渲染，纯 HTML 无列表。
        降级策略：用关键词在今日更新/首页中过滤（弱搜索），并提示。
        后续可补签名 API。
        """
        key = (key or "").strip()
        if not key:
            return {"list": [], "page": 1, "pagecount": 1, "limit": PAGE_SIZE, "total": 0}
        results = []
        seen = set()
        for path in ("/label/new.html", "/", "/channel/1.html", "/channel/2.html"):
            try:
                html = self._get(path)
                for it in self._parse_list(html):
                    if key.lower() in (it.get("vod_name") or "").lower():
                        if it["vod_id"] not in seen:
                            seen.add(it["vod_id"])
                            results.append(it)
            except Exception:
                continue
        return {
            "list": results,
            "page": 1,
            "pagecount": 1,
            "limit": PAGE_SIZE,
            "total": len(results),
        }

    def playerContent(self, flag, id, vipFlags=None, *args):
        """
        id 为 /play/{vod}-{sid}-{eid}.html 路径
        """
        path = id if str(id).startswith("/") else f"/play/{id}.html"
        try:
            html = self._get(path)
        except Exception:
            return {"parse": 0, "jx": 0, "url": "", "header": {}}

        m3u8s = M3U8_RE.findall(html)
        url = ""
        for u in m3u8s:
            if "index.m3u8" in u or ".m3u8" in u:
                url = u.replace("\\u0026", "&").replace("\\/", "/")
                break
        if not url and m3u8s:
            url = m3u8s[0]

        headers = {
            "User-Agent": UA,
            "Referer": self.host + "/",
            "Origin": self.host,
        }
        # 走本地代理清洗（壳支持时）
        if url and hasattr(self, "getProxyUrl"):
            try:
                proxy = self.getProxyUrl()
                if proxy:
                    url = self._proxy_m3u8_url(url)
            except Exception:
                pass

        return {
            "parse": 0,
            "jx": 0,
            "url": url,
            "header": headers,
        }

    def _proxy_m3u8_url(self, url):
        try:
            proxy = self.getProxyUrl()
            if not proxy:
                return url
            return f"{proxy}&url={quote(url, safe='')}"
        except Exception:
            return url

    def _is_ad_segment(self, line, uri=""):
        low = (line + " " + uri).lower()
        keys = ("/ad/", "/ads/", "advert", "preroll", "/gg/", "splash", "promot")
        if any(k in low for k in keys):
            return True
        # 极短分片启发式在清洗时结合 EXTINF
        return False

    def _clean_m3u8(self, text, base_url=""):
        if not text or "#EXTM3U" not in text:
            return text
        lines = text.splitlines()
        out = []
        i = 0
        while i < len(lines):
            line = lines[i].rstrip()
            if line.startswith("#EXTINF"):
                dur = 0.0
                try:
                    dur = float(line.split(":")[1].split(",")[0])
                except Exception:
                    pass
                uri = lines[i + 1].strip() if i + 1 < len(lines) else ""
                if dur <= 1.2 and self._is_ad_segment(line, uri):
                    i += 2
                    continue
                if self._is_ad_segment(line, uri):
                    i += 2
                    continue
                out.append(line)
                if uri:
                    out.append(uri)
                    i += 2
                    continue
            elif line.startswith("#EXT-X-STREAM-INF"):
                out.append(line)
                if i + 1 < len(lines):
                    out.append(lines[i + 1])
                    i += 2
                    continue
            else:
                if not self._is_ad_segment(line):
                    out.append(line)
            i += 1
        # 重写 MEDIA-SEQUENCE
        cleaned = []
        seq_done = False
        for line in out:
            if line.startswith("#EXT-X-MEDIA-SEQUENCE") and not seq_done:
                cleaned.append("#EXT-X-MEDIA-SEQUENCE:0")
                seq_done = True
            else:
                cleaned.append(line)
        return "\n".join(cleaned)

    def localProxy(self, param, *args):
        """
        壳 m3u8 代理入口：下载 → 清洗 → 返回
        param 通常含 url
        """
        try:
            if isinstance(param, dict):
                url = param.get("url") or param.get("path") or ""
            else:
                url = str(param or "")
            if not url:
                return [400, "text/plain", "missing url"]
            if url.startswith("http") is False:
                # 可能是 query 解码后的
                from urllib.parse import unquote, parse_qs

                if "url=" in url:
                    qs = parse_qs(url.split("?", 1)[-1] if "?" in url else url)
                    url = (qs.get("url") or [""])[0]
                url = unquote(url)
            r = self.session.get(
                url,
                timeout=15,
                headers={
                    "User-Agent": UA,
                    "Referer": self.host + "/",
                    "Origin": self.host,
                },
            )
            content = r.text
            if "m3u8" in (r.headers.get("Content-Type") or "") or "#EXTM3U" in content:
                content = self._clean_m3u8(content, url)
                return [200, "application/vnd.apple.mpegurl", content]
            return [200, r.headers.get("Content-Type") or "application/octet-stream", r.content]
        except Exception as e:
            return [502, "text/plain", str(e)]


# 本地快速自测
if __name__ == "__main__":
    sp = Spider()
    sp.init()
    print("=== home ===")
    home = sp.homeContent(False)
    print("classes:", [c["type_name"] for c in home.get("class", [])])
    print("list sample:", home.get("list", [])[:3])
    print("=== category 电影 ===")
    cat = sp.categoryContent("1", "1", False, {})
    print("count:", len(cat.get("list", [])), "sample:", cat.get("list", [])[:2])
    if cat.get("list"):
        vid = cat["list"][0]["vod_id"]
        print("=== detail", vid, "===")
        det = sp.detailContent([vid])
        print(json.dumps(det, ensure_ascii=False, indent=2)[:800])
        vod = det["list"][0]
        if vod.get("vod_play_url"):
            first = vod["vod_play_url"].split("$$$")[0].split("#")[0]
            if "$" in first:
                path = first.split("$", 1)[1]
                print("=== play", path, "===")
                play = sp.playerContent(vod["vod_play_from"].split("$$$")[0], path, [])
                print(play)
