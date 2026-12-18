# -*- coding: utf-8 -*-
"""
奶飞 APK API 适配版 TVBox Spider
静态分析来源：naifei-android-1.01.apk
已确认 API 主机与路径来自 APK 字符串；具体请求参数/响应结构仍需运行时抓包验证。
"""
import json
import re
import urllib.parse
import urllib.request
import urllib.error
from html import unescape

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider:
        pass


class Spider(_BaseSpider):
    def __init__(self):
        self.host = "https://app.nfys.pro"
        self.timeout = 15
        self.username = ""
        self.password = ""
        self.token = ""
        self.cookie = ""
        self.headers = {
            "User-Agent": "okhttp/4.12.0",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        self.last_error = ""
        self.last_status = 0
        self._login_attempted = False

    def getName(self):
        return "奶飞"

    def getDependence(self):
        return ""

    def init(self, extend=""):
        cfg = {}
        if isinstance(extend, dict):
            cfg = extend
        elif isinstance(extend, str) and extend.strip():
            try:
