# -*- coding: utf-8 -*-
"""
大马猴影视 TVBox / 影视仓 / OK影视 / PickTV Python Spider
根据用户提供的原始代码与 tvbox-dev 技能规范重写。

已知端点（来自用户原始代码，尚未全部完成远程验证）：
  首页分类/列表：/api.php/web/filter/vod
  详情：         /api.php/web/vod/get_detail
  聚合线路：     /api.php/web/internal/search_aggregate
  搜索：         /api.php/web/search/index
  播放解码：     /api.php/web/decode/url

认证说明：
  站点 API 对未认证请求返回过 HTTP 401。
  x-client / web-sign / Cookie 均支持通过 extend 显式配置；
  不伪造未知签名或认证值。
"""
import json
import re
import html
import time
from urllib.parse import urlencode, urlsplit, urljoin, quote
from urllib.request import Request, build_opener, HTTPCookieProcessor
from urllib.error import HTTPError, URLError
from http.cookiejar import CookieJar
from html.parser import HTMLParser

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider:
        def init(self, extend=""):
            pass


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        return " ".join(x.strip() for x in self.parts if x.strip())


class Spider(_BaseSpider):
    API = {
