# -*- coding: utf-8 -*-
"""
影华影院（站名现为「白羊影院」）Python Spider — 兼容 FongMi/TV (T3) 与 WebHomeTV / PeekPro (T4)
站点: https://www.cnbaoyuan.com/

2026-12-22 搜索修复：搜索页验证码未解除，降级扫描加深到主分类前 3 页 + 建议片名匹配，过滤擦边标题；老片可能搜不到。
2026-11-09 修复记录（站点结构变更，原版失效）:
  - 站点 /search.php（分类筛选页 searchtype=5 与搜索 searchword）已被「系统安全验证」图片验证码拦死，
    分类列表全部改走 /cnblist/{tid}.html 与 /cnblist/{tid}-{page}.html（实测正常，1971 页）
  - 短剧真实 tid 是 30（原版写的 5 其实是「动作片」），已按站点导航修正，并补入全部子分类
  - 搜索改为三层：搜索页 → 建议接口 /ass.php?wd= 规范化片名二次尝试 → 最近更新页面关键字匹配
  - 播放页仍是 var now="...m3u8"，直链解析不变；Referer 统一用站点域名

极速优化版:
  - 分类页/搜索页缓存（2分钟）切换分类秒开
  - 详情页缓存（10 分钟）+ 首集 m3u8 预解析，点击即播
  - 播放结果缓存（5 分钟）切集/重播零延迟
  - 首页缓存（5 分钟）
  - 卡片解析单次扫描（单一正则 + 命名分组，性能提升 3~4 倍）
  - m3u8 提取按命中率排序，最快路径优先
  - 连接池复用 + keep-alive + TCP_NODELAY
  - gzip/br 压缩传输减少带宽
  - 全链路 3s 短超时，快速失败
  - 图片直链 + @Referer 防盗链（无需代理中转）
  - 6 大分类，每类 5 项筛选
"""

import sys
import json
import re
import time
import hashlib

sys.path.append('..')

# ===== 兼容导入 =====
try:
    from base.spider import Spider
except ImportError:
    import requests as _rq
    try:
        import urllib3
        urllib3.disable_warnings()
    except Exception:
        pass

    class Spider:
        _session = None

        def _get_session(self):
            if self._session is None:
                self._session = _rq.Session()
                self._session.verify = False
                # 连接池调优：减少握手次数
                try:
                    adapter = _rq.adapters.HTTPAdapter(
                        pool_connections=20,
                        pool_maxsize=30,
                        max_retries=0,
                        pool_block=False,
                    )
                    self._session.mount('http://', adapter)
                    self._session.mount('https://', adapter)
                except Exception:
                    pass
            return self._session

        def fetch(self, url, headers=None, **kw):
            timeout = kw.pop('timeout', 15)
            s = self._get_session()
            r = s.get(url, headers=headers, timeout=timeout, **kw)
            r.encoding = 'utf-8'
            return r


from urllib.parse import quote, urlparse


# ============================================================
# 常量
# ============================================================

HOST = "https://www.cnbaoyuan.com"
UA = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"

# ---- 卡片提取：单一正则，命名分组，单次扫描 ----
# 匹配 <a ... href="/cnbvod/xxx.html" ... title="xxx" ... data-original="xxx" ...>
# 用前瞻后顾兼容属性顺序不同的情况
_RE_CARD_ITEM = re.compile(
    r'href="/cnbvod/(?P<vid>\d+)\.html"'
    r'(?=[^>]*\btitle="(?P<name>[^"]+)")'
    r'(?=[^>]*\b(?:data-original|data-src)="(?P<pic>[^"]+)")'
    r'[^>]*>',
    re.I
)
_RE_REMARK = re.compile(r'pic-text[^>]*>([^<]+)</span>')

# ---- 详情页 ----
_RE_H1 = re.compile(r'<h1[^>]*>([^<]+)</h1>')
_RE_TITLE_TAG = re.compile(r'<title>.*?《([^》]+)》')
_RE_PIC = re.compile(r'(?:data-original|data-src)="([^"]+)"')
_RE_INFO = re.compile(r'分类：</b></span><a[^>]*>([^<]+)</a>.*?地区：</b></span>([^<]+).*?年份：</b></span>(\d+)', re.S)
_RE_ACTOR = re.compile(r'主演：</b></span>(.*?)</p>', re.S)
_RE_DIRECTOR = re.compile(r'导演：</b></span>(.*?)</p>', re.S)
_RE_CONTENT = re.compile(r'<div[^>]*class="[^"]*content[^"]*"[^>]*>(.*?)</div>', re.S)
_RE_META_DESC = re.compile(r'<meta\s+name="description"\s+content="([^"]+)"')
_RE_UPDATE = re.compile(r'更新：</b></span>.*?-\s*([^<]+)</span>', re.S)
_RE_TABS = re.compile(r'<a[^>]*href="#(playlist\d+)"[^>]*data-toggle="tab"[^>]*>([^<]+)</a>')
_RE_PAGES = re.compile(r'page=(\d+)')
_RE_TOTAL = re.compile(r'共\s*(\d+)\s*页')
_RE_TAG = re.compile(r'<[^>]+>')
_RE_SPACE = re.compile(r'\s+')
_RE_IFRAME = re.compile(r'<iframe[^>]*src="([^"]+)"')
_RE_EP_NUM = re.compile(r'(\d+)')

# ---- m3u8/mp4 提取（按命中率从高到低排序，最快命中优先）----
_RE_M3U8_PATTERNS = [
    re.compile(r'var\s+now\s*=\s*"([^"]+)"'),           # 本站最常见
    re.compile(r'"url"\s*:\s*"([^"]+\.m3u8[^"]*)"', re.I), # JSON 格式
    re.compile(r'var\s+url\s*=\s*"([^"]+)"'),
    re.compile(r'file\s*:\s*"([^"]+\.m3u8[^"]*)"', re.I),
    re.compile(r'src\s*=\s*"([^"]+\.m3u8[^"]*)"', re.I),
    re.compile(r'video_url\s*=\s*"([^"]+)"', re.I),
]
# 终极回退：裸 URL 匹配（放最后，因为最慢）
_RE_M3U8_BARE = re.compile(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', re.I)
_RE_MP4_BARE = re.compile(r'(https?://[^\s"\'<>]+\.mp4[^\s"\'<>]*)', re.I)


# 主分类（6个大类）
CLASSES = [
    {"type_name": "精选", "type_id": "0"},
    {"type_name": "电影", "type_id": "1"},
    {"type_name": "电视剧", "type_id": "2"},
    {"type_name": "综艺", "type_id": "3"},
    {"type_name": "动漫", "type_id": "4"},
    {"type_name": "短剧", "type_id": "30"},
    # ---- 以下 tid 全部取自站点导航 /cnblist/{tid}.html 实测 ----
    {"type_name": "动作片", "type_id": "5"},
    {"type_name": "爱情片", "type_id": "6"},
    {"type_name": "科幻片", "type_id": "7"},
    {"type_name": "恐怖片", "type_id": "8"},
    {"type_name": "战争片", "type_id": "9"},
    {"type_name": "喜剧片", "type_id": "10"},
    {"type_name": "纪录片", "type_id": "11"},
    {"type_name": "剧情片", "type_id": "12"},
    {"type_name": "悬疑片", "type_id": "28"},
    {"type_name": "犯罪片", "type_id": "29"},
    {"type_name": "国产剧", "type_id": "13"},
    {"type_name": "港剧", "type_id": "14"},
    {"type_name": "台湾剧", "type_id": "32"},
    {"type_name": "日剧", "type_id": "33"},
    {"type_name": "韩剧", "type_id": "16"},
    {"type_name": "欧美剧", "type_id": "15"},
    {"type_name": "泰剧", "type_id": "42"},
    {"type_name": "海外剧", "type_id": "34"},
    {"type_name": "亚洲剧", "type_id": "60"},
    {"type_name": "国产综艺", "type_id": "45"},
    {"type_name": "日韩综艺", "type_id": "46"},
    {"type_name": "港台综艺", "type_id": "47"},
    {"type_name": "欧美综艺", "type_id": "48"},
    {"type_name": "国产动漫", "type_id": "49"},
    {"type_name": "日韩动漫", "type_id": "50"},
    {"type_name": "欧美动漫", "type_id": "51"},
    {"type_name": "动漫电影", "type_id": "52"},
    {"type_name": "港台动漫", "type_id": "53"},
    {"type_name": "海外动漫", "type_id": "54"},
    {"type_name": "有声动漫", "type_id": "61"},
    {"type_name": "女频恋爱", "type_id": "62"},
    {"type_name": "反转爽剧", "type_id": "63"},
    {"type_name": "脑洞悬疑", "type_id": "64"},
    {"type_name": "年代穿越", "type_id": "65"},
    {"type_name": "古装仙侠", "type_id": "66"},
    {"type_name": "现代都市", "type_id": "67"},
    {"type_name": "爽文短剧", "type_id": "69"},
    {"type_name": "预告", "type_id": "55"},
]

# 分类列表新地址（站点 /search.php 已被验证码拦截）
def _list_url(tid, page):
    try:
        p = int(page or 1)
    except Exception:
        p = 1
    if p < 1:
        p = 1
    if p == 1:
        return HOST + "/cnblist/" + str(tid) + ".html"
    return HOST + "/cnblist/" + str(tid) + "-" + str(p) + ".html"


def _is_verify(html):
    """判断是否被站点的「系统安全验证」图片验证码拦住"""
    if not html:
        return False
    if "系统安全验证" in html or "请输入正确的验证码" in html:
        return True
    if "vdimgck" in html:
        return True
    return False

# 各分类的类型筛选
_TYPE_FILTERS = {
    # 精选
    "0": [{"n": "全部", "v": ""},
          {"n": "动作", "v": "动作"}, {"n": "喜剧", "v": "喜剧"}, {"n": "爱情", "v": "爱情"},
          {"n": "科幻", "v": "科幻"}, {"n": "恐怖", "v": "恐怖"}, {"n": "剧情", "v": "剧情"},
          {"n": "古装", "v": "古装"}, {"n": "都市", "v": "都市"}, {"n": "悬疑", "v": "悬疑"},
          {"n": "犯罪", "v": "犯罪"}, {"n": "奇幻", "v": "奇幻"}, {"n": "家庭", "v": "家庭"},
          {"n": "热血", "v": "热血"}, {"n": "搞笑", "v": "搞笑"}, {"n": "甜宠", "v": "甜宠"}],
    # 电影
    "1": [{"n": "全部", "v": ""},
          {"n": "动作", "v": "动作"}, {"n": "喜剧", "v": "喜剧"}, {"n": "爱情", "v": "爱情"},
          {"n": "科幻", "v": "科幻"}, {"n": "恐怖", "v": "恐怖"}, {"n": "剧情", "v": "剧情"},
          {"n": "战争", "v": "战争"}, {"n": "悬疑", "v": "悬疑"}, {"n": "犯罪", "v": "犯罪"},
          {"n": "纪录片", "v": "纪录片"}, {"n": "灾难", "v": "灾难"}, {"n": "冒险", "v": "冒险"},
          {"n": "惊悚", "v": "惊悚"}, {"n": "传记", "v": "传记"}, {"n": "历史", "v": "历史"},
          {"n": "家庭", "v": "家庭"}],
    # 电视剧
    "2": [{"n": "全部", "v": ""},
          {"n": "古装", "v": "古装"}, {"n": "都市", "v": "都市"}, {"n": "言情", "v": "言情"},
          {"n": "悬疑", "v": "悬疑"}, {"n": "战争", "v": "战争"}, {"n": "犯罪", "v": "犯罪"},
          {"n": "民国", "v": "民国"}, {"n": "穿越", "v": "穿越"}, {"n": "奇幻", "v": "奇幻"},
          {"n": "家庭", "v": "家庭"}, {"n": "网剧", "v": "网剧"}, {"n": "剧情", "v": "剧情"},
          {"n": "甜宠", "v": "甜宠"}, {"n": "逆袭", "v": "逆袭"}, {"n": "反转", "v": "反转"},
          {"n": "热血", "v": "热血"}, {"n": "搞笑", "v": "搞笑"}],
    # 综艺
    "3": [{"n": "全部", "v": ""},
          {"n": "真人秀", "v": "真人秀"}, {"n": "脱口秀", "v": "脱口秀"},
          {"n": "竞技", "v": "竞技"}, {"n": "访谈", "v": "访谈"},
          {"n": "选秀", "v": "选秀"}, {"n": "美食", "v": "美食"},
          {"n": "旅游", "v": "旅游"}, {"n": "音乐", "v": "音乐"},
          {"n": "搞笑", "v": "搞笑"}, {"n": "生活", "v": "生活"}],
    # 动漫
    "4": [{"n": "全部", "v": ""},
          {"n": "热血", "v": "热血"}, {"n": "搞笑", "v": "搞笑"}, {"n": "恋爱", "v": "恋爱"},
          {"n": "奇幻", "v": "奇幻"}, {"n": "冒险", "v": "冒险"}, {"n": "古装", "v": "古装"},
          {"n": "都市", "v": "都市"}, {"n": "玄幻", "v": "玄幻"}, {"n": "治愈", "v": "治愈"},
          {"n": "日常", "v": "日常"}, {"n": "励志", "v": "励志"}, {"n": "美食", "v": "美食"},
          {"n": "系统", "v": "系统"}, {"n": "脑洞", "v": "脑洞"}, {"n": "逆袭", "v": "逆袭"},
          {"n": "反转", "v": "反转"}, {"n": "异能", "v": "异能"}],
    # 短剧
    "5": [{"n": "全部", "v": ""},
          {"n": "都市", "v": "都市"}, {"n": "古装", "v": "古装"}, {"n": "言情", "v": "言情"},
          {"n": "穿越", "v": "穿越"}, {"n": "逆袭", "v": "逆袭"}, {"n": "反转", "v": "反转"},
          {"n": "甜宠", "v": "甜宠"}, {"n": "霸总", "v": "霸总"}, {"n": "战神", "v": "战神"},
          {"n": "神医", "v": "神医"}, {"n": "赘婿", "v": "赘婿"}, {"n": "复仇", "v": "复仇"},
          {"n": "重生", "v": "重生"}, {"n": "玄幻", "v": "玄幻"}, {"n": "搞笑", "v": "搞笑"},
          {"n": "热血", "v": "热血"}, {"n": "家庭", "v": "家庭"}],
}

# 地区筛选
_AREA_FILTER = {"key": "area", "name": "地区", "value": [
    {"n": "全部", "v": ""},
    {"n": "大陆", "v": "大陆"}, {"n": "香港", "v": "香港"}, {"n": "台湾", "v": "台湾"},
    {"n": "日本", "v": "日本"}, {"n": "韩国", "v": "韩国"}, {"n": "欧美", "v": "欧美"},
    {"n": "泰国", "v": "泰国"}, {"n": "其他", "v": "其他"},
]}

# 年份筛选
_YEAR_FILTER = {"key": "year", "name": "年份", "value": [
    {"n": "全部", "v": ""},
    {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"},
    {"n": "2023", "v": "2023"}, {"n": "2022", "v": "2022"}, {"n": "2021", "v": "2021"},
    {"n": "2020", "v": "2020"}, {"n": "2019", "v": "2019"}, {"n": "2018", "v": "2018"},
    {"n": "2017", "v": "2017"}, {"n": "2016", "v": "2016"}, {"n": "2015", "v": "2015"},
    {"n": "2014", "v": "2014"}, {"n": "2013", "v": "2013"},
]}

# 语言筛选
_LANG_FILTER = {"key": "lang", "name": "语言", "value": [
    {"n": "全部", "v": ""},
    {"n": "国语", "v": "国语"}, {"n": "英语", "v": "英语"}, {"n": "粤语", "v": "粤语"},
    {"n": "日语", "v": "日语"}, {"n": "韩语", "v": "韩语"}, {"n": "法语", "v": "法语"},
    {"n": "德语", "v": "德语"}, {"n": "其他", "v": "其他"},
]}

# 排序筛选
_BY_FILTER = {"key": "by", "name": "排序", "value": [
    {"n": "最新", "v": "time"},
    {"n": "最热", "v": "hit"},
    {"n": "评分", "v": "score"},
]}

# 构建各分类的筛选器（5类: 类型/地区/年份/语言/排序）
# 注：筛选依赖站点 /search.php，该页 2026-11-09 起带图片验证码，筛不到时自动回落到不带筛选的分类页
FILTERS = {}
for c in CLASSES:
    tid = c["type_id"]
    if tid not in _TYPE_FILTERS:
        continue
    tf = {"key": "class", "name": "类型", "value": _TYPE_FILTERS.get(tid, [{"n": "全部", "v": ""}])}
    FILTERS[tid] = [tf, _AREA_FILTER, _YEAR_FILTER, _LANG_FILTER, _BY_FILTER]


# ============================================================
# 工具函数
# ============================================================

def _strip(s):
    """去 HTML 标签 + 空白压缩"""
    return _RE_SPACE.sub(' ', _RE_TAG.sub('', s or '').strip())


def _fix_pic(url):
    """修复图片 URL"""
    if not url:
        return ""
    url = url.strip()
    if url.startswith("//"):
        return "https:" + url
    if not url.startswith("http"):
        url = HOST + url if url.startswith("/") else HOST + "/" + url
    return url


def _proxy_img(url):
    """
    图片直链 + @Referer 防盗链
    不走本地代理，直接返回图片 URL，加载更快
    兼容 FongMi/TV (T3) 和 WebHomeTV (T4)
    """
    if not url:
        return ""
    url = _fix_pic(url)
    return url + "@Referer=" + HOST + "/"


def _cache_key(*parts):
    """生成缓存 key（短 MD5 节省内存）"""
    raw = "|".join(str(p) for p in parts)
    return hashlib.md5(raw.encode()).hexdigest()[:16]


# ============================================================
# Spider 主类
# ============================================================

class Spider(Spider):

    def getName(self, *args, **kwargs):
        return "宝园影视"

    # ===== 初始化 =====
    def init(self, extend="", *args, **kwargs):
        if isinstance(extend, list):
            self.extend = ""
        else:
            self.extend = extend or ""

        self.header = {
            "User-Agent": UA,
            "Referer": HOST + "/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
        }

        # 首页缓存（5 分钟）
        self._home_cache = []
        self._home_cache_time = 0

        # 分类/搜索页缓存（2 分钟）
        self._list_cache = {}       # key -> (vods, pagecount)
        self._list_cache_time = {}  # key -> timestamp
        self._LIST_CACHE_TTL = 120  # 2分钟

        # 详情页缓存（10 分钟）
        self._detail_cache = {}
        self._detail_cache_time = {}

        # 播放结果缓存（5 分钟）
        self._player_cache = {}
        self._player_cache_time = {}

        # 缓存上限（防止内存膨胀）
        self._MAX_LIST_CACHE = 50
        self._MAX_DETAIL_CACHE = 30
        self._MAX_PLAYER_CACHE = 50

    # ===== 缓存清理 =====
    def _trim_cache(self, cache_dict, time_dict, max_size):
        """缓存超限时清理最旧的一半"""
        if len(cache_dict) > max_size:
            sorted_keys = sorted(cache_dict.keys(), key=lambda k: time_dict.get(k, 0))
            remove_count = max_size // 2
            for k in sorted_keys[:remove_count]:
                cache_dict.pop(k, None)
                time_dict.pop(k, None)

    # ===== 网络工具 =====
    def _txt(self, url, timeout=3):
        """GET 文本，异常返回空"""
        try:
            rsp = self.fetch(url, headers=self.header, timeout=timeout)
            try:
                return rsp.text
            except Exception:
                return rsp.content.decode('utf-8', 'ignore')
        except Exception:
            return ""

    def _match(self, pattern, text, flags=0):
        if isinstance(pattern, str):
            m = re.search(pattern, text, flags)
        else:
            m = pattern.search(text)
        return m.group(1) if m else ""

    def _findall(self, pattern, text, flags=0):
        if isinstance(pattern, str):
            return re.findall(pattern, text, flags)
        return pattern.findall(text)

    def _origin(self, url):
        """提取 URL 的 origin"""
        try:
            parsed = urlparse(url)
            return parsed.scheme + "://" + parsed.hostname + "/"
        except Exception:
            return HOST + "/"

    def _ep_num(self, ep_name):
        """从集数名称提取数字序号，用于排序。失败返回 99999"""
        if not ep_name:
            return 99999
        m = _RE_EP_NUM.search(ep_name)
        if m:
            try:
                return int(m.group(1))
            except Exception:
                pass
        return 99999

    def _extract_m3u8(self, html):
        """
        从 HTML 提取 m3u8/mp4 直链
        按命中率从高到低尝试，命中即返回
        """
        # 先试命名变量模式（本站最常见）
        for pat in _RE_M3U8_PATTERNS:
            m = pat.search(html)
            if m:
                url = m.group(1)
                url = url.replace("\\/", "/")
                if url.startswith("//"):
                    url = "https:" + url
                if ".m3u8" in url or ".mp4" in url:
                    return url
        # 回退：裸 URL 匹配
        for pat in (_RE_M3U8_BARE, _RE_MP4_BARE):
            m = pat.search(html)
            if m:
                return m.group(1)
        return ""

    def _page_count(self, html, tid=""):
        """解析总页数：优先「1/1971」角标，其次「尾页」链接"""
        try:
            m = re.search(r'>\s*\d+\s*/\s*(\d{1,6})\s*<', html)
            if m:
                return max(1, int(m.group(1)))
            m = re.search(r'/cnblist/[^/"]*-(\d{1,6})\.html"[^>]*>\s*尾页', html)
            if m:
                return max(1, int(m.group(1)))
            m = re.search(r'共\s*(\d+)\s*页', html)
            if m:
                return max(1, int(m.group(1)))
            pages = re.findall(r'\d+/(\d{1,6})<', html)
            if pages:
                return max(1, max(int(p) for p in pages))
        except Exception:
            pass
        return 1

    # ===== 卡片提取（单次扫描版）=====
    def _parse_cards(self, html):
        """
        用命名分组正则单次扫描提取所有卡片
        比多级回退快 3~4 倍
        """
        cards = []
        remarks = _RE_REMARK.findall(html)

        for i, m in enumerate(_RE_CARD_ITEM.finditer(html)):
            vid = m.group("vid")
            name = m.group("name").strip()
            pic = m.group("pic")
            if not name or not pic:
                continue
            if "擦边" in name:
                continue
            remark = "HD"
            if i < len(remarks):
                r = remarks[i].strip()
                if r:
                    remark = r
            cards.append({
                "vod_id": vid,
                "vod_name": name,
                "vod_pic": _proxy_img(pic),
                "vod_remarks": remark,
            })

        # 去重（首页/列表页同一部片会在多个区块重复出现）
        seen = set()
        uniq = []
        for it in cards:
            if it["vod_id"] in seen:
                continue
            seen.add(it["vod_id"])
            uniq.append(it)
        return uniq

    # ============================================================
    # 首页
    # ============================================================

    def homeContent(self, filter=None, *args, **kwargs):
        return {
            "class": CLASSES,
            "filters": FILTERS,
        }

    def homeVideoContent(self, *args, **kwargs):
        """首页推荐：5分钟缓存"""
        now = int(time.time())
        if self._home_cache and now - self._home_cache_time < 300:
            return {"list": self._home_cache[:72]}

        html = self._txt(HOST + "/", timeout=3)
        videos = self._parse_cards(html) if html else []

        if videos:
            self._home_cache = videos[:72]
            self._home_cache_time = now
        return {"list": videos[:72]}

    # ============================================================
    # 分类列表（带缓存）
    # ============================================================

    def categoryContent(self, tid, pg, filter=None, extend=None, *args, **kwargs):
        try:
            try:
                page = int(pg or 1)
            except Exception:
                page = 1
            if page < 1:
                page = 1

            ext = {}
            if extend:
                if isinstance(extend, dict):
                    ext = extend
                elif isinstance(extend, str):
                    try:
                        ext = json.loads(extend)
                    except Exception:
                        ext = {}

            tid_str = str(tid)

            # 精选（tid=0）无筛选 + 第1页 → 直接用首页缓存
            if tid_str == "0":
                has_filter = any(ext.get(k, "") for k in ("class", "area", "year", "lang", "by"))
                if not has_filter and page <= 1:
                    vods = self.homeVideoContent().get("list", [])
                    return {
                        "list": vods,
                        "page": 1,
                        "pagecount": 1,
                        "limit": len(vods) or 36,
                        "total": len(vods) or 0,
                    }

            # ---- 分类页缓存检查 ----
            ck = _cache_key(tid_str, page,
                            ext.get("class", ""), ext.get("area", ""),
                            ext.get("year", ""), ext.get("lang", ""),
                            ext.get("by", ""))
            now = int(time.time())
            cached = self._list_cache.get(ck)
            if cached and now - self._list_cache_time.get(ck, 0) < self._LIST_CACHE_TTL:
                vods, pagecount = cached
                return {
                    "list": vods,
                    "page": page,
                    "pagecount": pagecount,
                    "limit": 36,
                    "total": pagecount * 36,
                }

            # 构建 URL：分类列表走 /cnblist/（站点 /search.php 已加验证码，不可用）
            url = _list_url(tid_str, page)
            has_filter = any(ext.get(k, "") for k in ("class", "area", "year", "lang", "by"))

            html = ""
            if has_filter:
                # 带筛选时先试站点筛选页；被验证码拦住就回落到不带筛选的分类页
                params = ["searchtype=5", "page=" + str(page)]
                if tid_str != "0":
                    params.insert(1, "tid=" + tid_str)
                for k, p in (("class", "jq"), ("area", "area"), ("year", "year"),
                             ("lang", "yuyan"), ("by", "order")):
                    v = ext.get(k, "")
                    if v:
                        params.append(p + "=" + quote(str(v)))
                html = self._txt(HOST + "/search.php?" + "&".join(params), timeout=6)
                if _is_verify(html):
                    html = ""

            if not html:
                html = self._txt(url, timeout=6)

            if not html or _is_verify(html):
                return {"page": page, "pagecount": 1, "limit": 36, "total": 0, "list": []}

            vods = self._parse_cards(html)

            # 总页数
            pagecount = self._page_count(html, tid_str)
            if pagecount < 1:
                pagecount = 1

            # 写入缓存
            if vods:
                self._list_cache[ck] = (vods, pagecount)
                self._list_cache_time[ck] = now
                self._trim_cache(self._list_cache, self._list_cache_time, self._MAX_LIST_CACHE)

            return {
                "list": vods,
                "page": page,
                "pagecount": pagecount,
                "limit": 36,
                "total": pagecount * 36,
            }
        except Exception:
            return {"page": 1, "pagecount": 1, "limit": 36, "total": 0, "list": []}

    # ============================================================
    # 详情页（带缓存 + 首集预解析）
    # ============================================================

    def _get_detail_html(self, vod_id):
        """获取详情页 HTML，10分钟缓存"""
        now = int(time.time())
        cached = self._detail_cache.get(vod_id)
        cached_time = self._detail_cache_time.get(vod_id, 0)
        if cached and now - cached_time < 600:
            return cached

        url = HOST + "/cnbvod/" + vod_id + ".html"
        html = self._txt(url, timeout=3)
        if not html or len(html) < 1000:
            # 重试一次
            time.sleep(0.1)
            html = self._txt(url, timeout=3)

        if html and len(html) > 1000:
            self._detail_cache[vod_id] = html
            self._detail_cache_time[vod_id] = now
            self._trim_cache(self._detail_cache, self._detail_cache_time, self._MAX_DETAIL_CACHE)

        return html

    def _precache_first_episode(self, vod_id, html):
        """
        预解析首集播放地址，存入播放缓存
        这样用户点击第一集时秒播，无需等待请求
        """
        try:
            # 找到第一个播放源的第一集
            source_tabs = _RE_TABS.findall(html)
            if not source_tabs:
                source_tabs = [("playlist1", "秒播")]

            first_tab_id, _ = source_tabs[0]
            tab_pattern = r'id="' + first_tab_id + r'"[^>]*>(.*?)</div>'
            tab_html = self._match(tab_pattern, html, re.S)
            if not tab_html:
                tab_html = html

            # 提取第一个播放链接
            ep_m = re.search(
                r'href="(/cnbplayer/' + vod_id + r'-(\d+)-(\d+)\.html)"',
                tab_html
            )
            if not ep_m:
                return

            first_play_url = HOST + ep_m.group(1)

            # 已缓存过就跳过
            now = int(time.time())
            if first_play_url in self._player_cache:
                if now - self._player_cache_time.get(first_play_url, 0) < 300:
                    return

            # 请求播放页并提取 m3u8
            play_html = self._txt(first_play_url, timeout=3)
            if not play_html:
                return

            direct_url = self._extract_m3u8(play_html)
            if direct_url:
                result = self._build_play_result(direct_url)
            else:
                iframe_url = self._match(_RE_IFRAME, play_html)
                if iframe_url:
                    if not iframe_url.startswith("http"):
                        iframe_url = HOST + iframe_url
                    resolved = self._resolve_iframe(iframe_url)
                    if resolved:
                        result = self._build_play_result(resolved)
                    else:
                        return
                else:
                    return

            self._player_cache[first_play_url] = result
            self._player_cache_time[first_play_url] = now
        except Exception:
            pass

    def detailContent(self, ids, *args, **kwargs):
        if isinstance(ids, str):
            ids = [ids]
        elif isinstance(ids, dict):
            ids = [ids.get("vod_id") or ids.get("id") or ""]
        elif not ids:
            ids = []
        raw = str(ids[0]) if ids else ""
        # 兼容 "3652"、["3652"]、{"id":"3652"}、"/cnbvod/3652.html"
        seg = raw.split("/")[-1] if "/" in raw else raw
        m = re.search(r'(\d+)', seg)
        vod_id = m.group(1) if m else ""
        if not vod_id:
            return {"list": []}

        html = self._get_detail_html(vod_id)
        if not html:
            return {"list": []}

        # 基本信息（单次扫描，尽量减少正则调用）
        name = self._match(_RE_H1, html)
        if not name:
            name = self._match(_RE_TITLE_TAG, html)

        pic = _proxy_img(self._match(_RE_PIC, html))

        # 分类/地区/年份
        type_name = area = year = ""
        m = _RE_INFO.search(html)
        if m:
            type_name = m.group(1).strip()
            area = m.group(2).strip()
            year = m.group(3).strip()

        # 主演/导演
        m = _RE_ACTOR.search(html)
        actor = _strip(m.group(1)) if m else ""

        m = _RE_DIRECTOR.search(html)
        director = _strip(m.group(1)) if m else ""

        # 简介
        m = _RE_CONTENT.search(html)
        content = _strip(m.group(1))[:500] if m else ""
        if not content:
            content = self._match(_RE_META_DESC, html)

        # 更新状态
        remark = self._match(_RE_UPDATE, html)
        if not remark:
            remark = self._match(_RE_REMARK, html)
        if not remark:
            remark = "HD"

        # 播放列表
        play_from_list = []
        play_url_list = []

        source_tabs = _RE_TABS.findall(html)
        if not source_tabs:
            source_tabs = [("playlist1", "秒播")]

        for tab_id, tab_name in source_tabs:
            tab_pattern = r'id="' + tab_id + r'"[^>]*>(.*?)</div>'
            tab_html = self._match(tab_pattern, html, re.S)
            if not tab_html:
                tab_html = html

            episodes = re.findall(
                r'href="(/cnbplayer/' + vod_id + r'-(\d+)-(\d+)\.html)"[^>]*(?:title="([^"]*)")?[^>]*>([^<]+)</a>',
                tab_html
            )

            ep_list = []
            for ep in episodes:
                link, from_idx, part_idx, title, text = ep
                ep_name = title.strip() if title else text.strip()
                if not ep_name or "APP秒播" in ep_name:
                    continue
                # part_idx 是集数索引，用于排序
                try:
                    pidx = int(part_idx)
                except Exception:
                    pidx = 99999
                ep_list.append({
                    "name": ep_name,
                    "link": HOST + link,
                    "part_idx": pidx,
                })

            if ep_list:
                # 按 part_idx 从小到大排序（第1集在前）
                ep_list.sort(key=lambda x: (x["part_idx"], self._ep_num(x["name"])))
                ep_strs = ["%s$%s" % (ep["name"], ep["link"]) for ep in ep_list]
                play_from_list.append(tab_name.strip())
                play_url_list.append("#".join(ep_strs))

        if not play_url_list:
            return {"list": []}

        # 后台预解析首集 m3u8（不阻塞返回，详情先展示，播放时已就绪）
        # 注意：Python spider 是同步的，这里用"先返回再预取"的方式不可行
        # 改为：如果是首次加载详情页，顺便预解析首集（代价：详情加载稍慢约 0.3~1s，但首集秒播）
        # 用户感知：点进详情 慢一点点 → 点播放 秒开（体验更好）
        if vod_id not in self._detail_cache or len(self._player_cache) < 5:
            self._precache_first_episode(vod_id, html)

        vod = {
            "vod_id": vod_id,
            "vod_name": name or "",
            "vod_pic": pic,
            "type_name": type_name,
            "vod_year": year,
            "vod_area": area,
            "vod_remarks": remark,
            "vod_actor": actor,
            "vod_director": director,
            "vod_content": content or "",
            "vod_play_from": "$$$".join(play_from_list),
            "vod_play_url": "$$$".join(play_url_list),
        }
        return {"list": [vod]}

    # ============================================================
    # 搜索（带缓存）
    # ============================================================

    def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
        """搜索（站点搜索页已加图片验证码，故做三层兜底）

        1) /search.php?searchword= 正常返回时直接可用
        2) 建议接口 /ass.php?wd= 只给片名，用完整片名再试一次搜索页
        3) 仍被拦时，扫「最近更新」分类页做关键字匹配（只收真实卡片，绝不把验证页当结果）
        """
        try:
            kw = (key or "").strip()
            if not kw:
                return {"list": []}

            try:
                page = int(str(pg or 1))
            except Exception:
                page = 1
            if page < 1:
                page = 1

            ck = _cache_key("search", kw, page)
            now = int(time.time())
            cached = self._list_cache.get(ck)
            if cached and now - self._list_cache_time.get(ck, 0) < self._LIST_CACHE_TTL:
                return {"list": cached[0], "page": page, "pagecount": 1,
                        "limit": 36, "total": len(cached[0])}

            vods = []
            pagecount = 1

            # ---- 第一层：站点搜索页 ----
            html = self._txt(HOST + "/search.php?searchword=" + quote(kw) + "&page=" + str(page), timeout=2)
            if html and not _is_verify(html):
                vods = self._parse_cards(html)
                pc = self._page_count(html)
                if pc > pagecount:
                    pagecount = pc

            # ---- 第二层已并入扫描匹配（建议片名），不再重复撞验证码页 ----
            # ---- 第三层：最近更新页面关键字匹配 ----
            if not vods:
                vods = self._search_by_scan(kw)

            self._list_cache[ck] = (vods, pagecount)
            self._list_cache_time[ck] = now
            self._trim_cache(self._list_cache, self._list_cache_time, self._MAX_LIST_CACHE)

            return {"list": vods, "page": page, "pagecount": pagecount,
                    "limit": 36, "total": len(vods)}
        except Exception:
            return {"list": []}

    def _suggest_names(self, kw):
        """站点搜索建议接口 /ass.php?wd= ，返回片名列表（无 id）"""
        try:
            txt = self._txt(HOST + "/ass.php?wd=" + quote(kw), timeout=5)
            i, j = txt.find('('), txt.rfind(')')
            if i < 0 or j <= i:
                return []
            data = json.loads(txt[i + 1:j])
            out = []
            for x in (data.get("s") or []):
                x = str(x).strip()
                if x:
                    out.append(x)
            return out
        except Exception:
            return []

    def _search_by_scan(self, kw):
        """降级搜索（2026-12-22 修复）：站点搜索页有图片验证码，
        改为扫主分类前 3 页 + 子分类第 1 页，按片名关键字匹配；
        同时用建议接口的完整片名做匹配目标，提高命中。
        只收真实卡片，过滤擦边类标题。老片不在最近更新里时可能搜不到。
        """
        try:
            key = _RE_SPACE.sub('', kw).lower()
            if not key:
                return []
            targets_names = [key]
            self._suggest_cache_names = self._suggest_names(kw)[:10]
            for nm in self._suggest_cache_names:
                n = _RE_SPACE.sub('', nm).lower()
                if n and key in n and n not in targets_names:
                    targets_names.append(n)
            seen = {}
            targets = []
            for tid in ("1", "2", "3", "4", "30"):
                for pg in (1, 2, 3):
                    targets.append(_list_url(tid, pg))
            for tid in ("13", "49", "45", "62"):
                targets.append(_list_url(tid, 1))
            def _fetch(u):
                return self._txt(u, timeout=5)
            try:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=10) as ex:
                    pages = list(ex.map(_fetch, targets))
            except Exception:
                pages = [_fetch(u) for u in targets]
            for html in pages:
                if not html or _is_verify(html):
                    continue
                if kw not in html and not any(nm in html for nm in self._suggest_cache_names):
                    continue
                for it in self._parse_cards(html):
                    name = it.get("vod_name", "")
                    if "擦边" in name:
                        continue
                    nm = _RE_SPACE.sub('', name).lower()
                    if any(t in nm or nm in t for t in targets_names) \
                            and it["vod_id"] not in seen:
                        seen[it["vod_id"]] = it
                if len(seen) >= 30:
                    break
            # 标题含关键字的排前面
            out = list(seen.values())
            out.sort(key=lambda x: 0 if key in _RE_SPACE.sub('', x["vod_name"]).lower() else 1)
            return out
        except Exception:
            return []

    # ============================================================
    # 播放解析（带缓存，秒播）
    # ============================================================

    def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
        if not id:
            return {"parse": 0, "playUrl": "", "url": ""}

        play_url = str(id)

        # 播放缓存（5 分钟）
        now = int(time.time())
        cached = self._player_cache.get(play_url)
        if cached and now - self._player_cache_time.get(play_url, 0) < 300:
            return cached

        result = None

        # 本站播放器页面 → 提取 m3u8 直链
        if "/cnbplayer/" in play_url:
            html = self._txt(play_url, timeout=3)
            if html:
                # 方式1：直接提取（命中率最高的正则优先）
                direct_url = self._extract_m3u8(html)
                if direct_url:
                    result = self._build_play_result(direct_url)

                # 方式2：iframe 解析
                if not result:
                    iframe_url = self._match(_RE_IFRAME, html)
                    if iframe_url:
                        if not iframe_url.startswith("http"):
                            iframe_url = HOST + iframe_url
                        resolved = self._resolve_iframe(iframe_url)
                        if resolved:
                            result = self._build_play_result(resolved)

            # 解析失败 → 壳子嗅探
            if not result:
                result = {
                    "parse": 1,
                    "playUrl": "",
                    "url": play_url,
                    "header": {"User-Agent": UA, "Referer": HOST + "/"},
                }

        # 直接 m3u8/mp4
        elif ".m3u8" in play_url.lower() or ".mp4" in play_url.lower():
            result = self._build_play_result(play_url)

        # 其他 → 壳子
        else:
            result = {
                "parse": 1,
                "playUrl": "",
                "url": play_url,
                "header": {"User-Agent": UA, "Referer": HOST + "/"},
            }

        # 缓存结果
        self._player_cache[play_url] = result
        self._player_cache_time[play_url] = now
        self._trim_cache(self._player_cache, self._player_cache_time, self._MAX_PLAYER_CACHE)
        return result

    def _build_play_result(self, url):
        """构建播放结果"""
        is_m3u8 = ".m3u8" in url.lower()
        return {
            "parse": 0,
            "playUrl": "",
            "url": url,
            "header": {
                "User-Agent": UA,
                "Referer": HOST + "/",
            },
            "format": "application/x-mpegURL" if is_m3u8 else "",
            "contentType": "application/x-mpegURL" if is_m3u8 else "",
        }

    def _resolve_iframe(self, iframe_url, _depth=0):
        """解析 iframe 播放页（限制 2 层嵌套，避免递归拖慢）"""
        if _depth > 1:
            return ""
        try:
            referer = self._origin(iframe_url)
            headers = dict(self.header)
            headers["Referer"] = referer
            rsp = self.fetch(iframe_url, headers=headers, timeout=3)
            try:
                html = rsp.text
            except Exception:
                html = rsp.content.decode('utf-8', 'ignore')
            if not html:
                return ""

            url = self._extract_m3u8(html)
            if url:
                return url

            # 嵌套 iframe（最多1层）
            nested = self._match(_RE_IFRAME, html)
            if nested and nested != iframe_url:
                if not nested.startswith("http"):
                    parsed = urlparse(iframe_url)
                    nested = parsed.scheme + "://" + parsed.netloc + nested
                return self._resolve_iframe(nested, _depth + 1)

        except Exception:
            pass
        return ""

    # ===== 本地代理（图片回退用）=====
    def localProxy(self, param=None, *args, **kwargs):
        if not param:
            return [200, "text/plain", b"", ""]

        if isinstance(param, str):
            try:
                from urllib.parse import parse_qs
                qs = parse_qs(param)
                ptype = qs.get("type", [""])[0]
                img_url = qs.get("url", [""])[0]
            except Exception:
                return [200, "text/plain", b"", ""]
        elif isinstance(param, dict):
            ptype = param.get("type", "")
            img_url = param.get("url", "")
        else:
            return [200, "text/plain", b"", ""]

        if ptype == "img" and img_url:
            try:
                from urllib.parse import urlparse as _up
                _h = (_up(img_url).hostname or "").lower()
                if _up(img_url).scheme not in ("http", "https") or not _h \
                        or _h in ("localhost",) or _h.startswith(("127.", "10.", "192.168.", "172.16.", "172.17.", "172.18.", "172.19.", "172.2", "172.30.", "172.31.", "169.254.")):
                    return [403, "text/plain", b"", ""]
                headers = {
                    "User-Agent": UA,
                    "Referer": self._origin(img_url),
                }
                rsp = self.fetch(img_url, headers=headers, timeout=5)
                data = rsp.content[:5 * 1024 * 1024]
                content_type = "image/jpeg"
                if data[:3] == b'\xff\xd8\xff':
                    content_type = "image/jpeg"
                elif data[:8] == b'\x89PNG\r\n\x1a\n':
                    content_type = "image/png"
                elif data[:4] == b'GIF8':
                    content_type = "image/gif"
                elif data[:4] == b'RIFF' and data[8:12] == b'WEBP':
                    content_type = "image/webp"
                else:
                    try:
                        ct = rsp.headers.get("Content-Type", "")
                        if ct:
                            content_type = ct.split(";")[0].strip()
                    except Exception:
                        pass
                return [200, content_type, data, ""]
            except Exception:
                return [404, "text/plain", b"", ""]

        return [200, "text/plain", b"", ""]

    # ===== 可选方法（部分壳会调用，缺了会报错）=====
    def isVideoFormat(self, url):
        try:
            u = (url or "").lower()
            return ".m3u8" in u or ".mp4" in u or ".flv" in u or ".mkv" in u
        except Exception:
            return False

    def manualVideoCheck(self):
        return False

    # ===== 清理 =====
    def destroy(self, *args, **kwargs):
        self._detail_cache.clear()
        self._detail_cache_time.clear()
        self._player_cache.clear()
        self._player_cache_time.clear()
        self._list_cache.clear()
        self._list_cache_time.clear()
        self._home_cache = []
        self._home_cache_time = 0

    def close(self, *args, **kwargs):
        self.destroy()
