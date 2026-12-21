#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""荐片（csp_Jianpian）FongMi / CatVod Python Spider。

接口依据：公开 Jianpian 旧版 csp_Jianpian 实现及荐片 JS 规则：
  GET /api/tag/hand?code=unknown601193cf375db73d&channel=wandoujia
  GET /api/crumb/list?area=...&category_id=...&page=...&type=0&limit=24&sort=...&year=...
  GET /api/node/detail?channel=wandoujia&token=&id=...
  GET /api/video/search?key=...&page=...

FongMi 约定：入口返回 dict/list，不返回 JSON 字符串，遵循 FongMi 的 dict/list 返回约定。
"""

import json
import re
from urllib.parse import urlencode, urljoin, urlparse, unquote

from base.spider import Spider as BaseSpider


DEFAULT_API = "http://api2.rinhome.com"
CHANNEL = "wandoujia"
UA = "jianpian-android/360"
JPAUTH = "y261ow7kF2dtzlxh1GS9EB8nbTxNmaK/QQIAjctlKiEv"
PAGE_SIZE = 24

CLASSES = [
    {"type_id": "0", "type_name": "全部"},
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "动漫"},
    {"type_id": "4", "type_name": "综艺"},
]

AREA_VALUES = [
    {"n": "全部", "v": "0"}, {"n": "国产", "v": "1"},
    {"n": "中国香港", "v": "3"}, {"n": "中国台湾", "v": "6"},
    {"n": "美国", "v": "5"}, {"n": "韩国", "v": "18"},
    {"n": "日本", "v": "2"},
]
YEAR_VALUES = [
    {"n": "全部", "v": "0"}, {"n": "2026", "v": "2026"},
    {"n": "2025", "v": "2025"}, {"n": "2024", "v": "2024"},
    {"n": "2023", "v": "153"}, {"n": "2022", "v": "101"},
    {"n": "2021", "v": "118"}, {"n": "2020", "v": "16"},
    {"n": "2019", "v": "7"}, {"n": "2018", "v": "2"},
    {"n": "2017", "v": "3"}, {"n": "2016", "v": "22"},
]
