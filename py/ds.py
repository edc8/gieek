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

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        """TVBox/OK影视环境外的最小兼容基类。"""
        pass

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
