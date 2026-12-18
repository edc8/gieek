# -*- coding: utf-8 -*-
"""
播剧网 TVBox Python Spider
站点: https://www.ysxq.cc/
说明:
- 按站点公开页面结构抓取首页/分类/搜索/详情。
- 播放页若需要登录、会员或前端动态接口，Spider 不会伪造绕过；
  playerContent 会把可见播放地址交给 TVBox 默认解析器。
- 首次部署建议在 TVBox/影视仓的 Python Spider 环境内实测。
"""
import re
import json
import html
from urllib.parse import urljoin, urlparse, parse_qs, urlencode
from urllib.request import Request, build_opener, HTTPCookieProcessor
from http.cookiejar import CookieJar
from html.parser import HTMLParser

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider:
        pass


HOST = "https://www.ysxq.cc"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


class _AParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.cur = None
        self.depth = 0
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("href"):
            self.cur = {"href": a["href"], "text": "", "img": ""}
            self.depth = 1
        elif self.cur is not None:
            self.depth += 1
            if tag == "img":
                self.cur["img"] = a.get("src") or a.get("data-src") or a.get("data-lazy-src") or ""
    def handle_data(self, data):
        if self.cur is not None:
            self.cur["text"] += data
    def handle_endtag(self, tag):
        if self.cur is not None:
