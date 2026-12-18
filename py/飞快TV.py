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
