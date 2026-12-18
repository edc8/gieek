# -*- coding: utf-8 -*-
"""fys.lyyytv.cn TVBox/影视仓 Python Spider

Login-aware adapter. The site requires an account; credentials/Cookie are supplied
locally through init(extend), never embedded in this source. This implementation
uses a standard HTML login form when discoverable and can also accept a session
Cookie. Site-specific API paths are discovered from authenticated HTML/JS where
possible; unknown endpoints are not fabricated.
"""
import re, json, html, os, urllib.parse, urllib.request, urllib.error, http.cookiejar
from html.parser import HTMLParser

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider:
        pass

HOST = 'https://fys.lyyytv.cn'
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36'

class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.links=[]; self.forms=[]; self._form=None; self._a=None; self._text=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag == 'form':
            self._form={'action':a.get('action',''), 'method':a.get('method','get').lower(), 'inputs':[]}
            self.forms.append(self._form)
        elif tag == 'input' and self._form is not None:
            self._form['inputs'].append({'name':a.get('name',''), 'value':a.get('value',''), 'type':a.get('type','text')})
        elif tag == 'a': self._a={'href':a.get('href',''), 'text':''}
        elif tag == 'img':
            src=a.get('data-src') or a.get('data-original') or a.get('src') or ''
            if src: self.links.append({'href':src,'text':a.get('alt',''),'kind':'image'})
    def handle_data(self, data):
        s=data.strip()
        if s and self._a is not None: self._a['text'] += s+' '
    def handle_endtag(self, tag):
        if tag=='a' and self._a is not None:
            self._a['text']=self._a['text'].strip(); self._a['kind']='anchor'; self.links.append(self._a); self._a=None
        elif tag=='form': self._form=None

class Spider(_BaseSpider):
    def __init__(self):
        self.host=HOST; self.timeout=18; self.headers={'User-Agent':UA,'Referer':HOST+'/'}
        self.jar=http.cookiejar.CookieJar(); self.opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.last_status=0; self.last_error=''; self.login_ok=False; self.extend={}; self._cache={}; self._classes=[]
        self.username=''; self.password=''; self.cookie=''; self.login_url=''; self.login_user_field=''; self.login_pass_field=''
