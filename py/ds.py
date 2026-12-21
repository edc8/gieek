#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""搜剧AI / Souju AI - FongMi/CatVod Python Spider (best-effort adaptive edition)

目标入口: https://ai.souju11.com/s?i=AI4A47D33A9C
说明: 搜剧AI 当前是前端应用，运行构建环境无法直连站点验证其私有接口。
本源不伪造 API：优先提取服务端渲染/JSON-LD/常见 hydration 数据，其次解析页面
脚本、链接和播放器配置；如果站点改为纯 JS 接口且无可见数据，会返回明确空结果。

FongMi 约定：from base.spider import Spider；网络优先 self.net；业务方法返回 dict/list。
"""
import json
import re
import html as html_lib
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse, urlencode, parse_qs, urlunparse

from base.spider import Spider as BaseSpider

BASE = "https://ai.souju11.com"
ENTRY = "/s?i=AI4A47D33A9C"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
MEDIA_RE = re.compile(r"https?://[^\s\"'<>\\]+?\.(?:m3u8|mp4|mpd|flv|mp3)(?:\?[^\s\"'<>\\]*)?", re.I)

class Node:
    __slots__ = ("tag", "attrs", "children", "parts", "parent")
    def __init__(self, tag="", attrs=None, parent=None):
        self.tag, self.attrs = tag, dict(attrs or [])
        self.children, self.parts, self.parent = [], [], parent
    def text(self):
        return " ".join([x for x in self.parts + [c.text() for c in self.children] if x]).strip()
    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

class Tree(HTMLParser):
    VOID = {"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}
    def __init__(self, source=""):
        super().__init__(convert_charrefs=True)
        self.root, self.stack = Node("root"), []
        self.stack = [self.root]
        try: self.feed(source or "")
        except Exception: pass
    def handle_starttag(self, tag, attrs):
        n = Node(tag.lower(), attrs, self.stack[-1]); self.stack[-1].children.append(n)
        if tag.lower() not in self.VOID: self.stack.append(n)
    def handle_startendtag(self, tag, attrs): self.stack[-1].children.append(Node(tag.lower(), attrs, self.stack[-1]))
