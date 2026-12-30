#coding=utf-8
#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
TVBox / Pyramid Spider for 金牌影院 (hellorlgzf7sn.com / jpyyz)
文件名: py_jpyyz.py
严格符合 Pyramid 规范。
签名算法: sha1(md5(sorted_params + key + t))
播放: 实时请求 episode/url，优先返回免登录的标清 m3u8。
"""

import hashlib
import sys
import time
import uuid
from urllib.parse import quote

sys.path.append('../../')
try:
    from base.spider import Spider as BaseSpider
except ImportError:
    class BaseSpider(object):
        def init(self, extend=""):
            pass


class Spider(BaseSpider):
    def getDependence(self):
        return []
    def __init__(self):
        self.siteUrl = 'https://www.hellorlgzf7sn.com'
        self.signKey = 'cb808529bae6b6be45ecfab29a4889bc'
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Referer': self.siteUrl + '/',
        }
        # type1 对应首页分类
        self.typeMap = {
            '1': '电影',
            '2': '电视剧',
            '3': '综艺',
            '4': '动漫',
            '88': '短剧',
        }

    def getName(self):
        return "金牌影院"

    def init(self, extend=""):
        self.extend = extend or ""
        return

    def isVideoFormat(self, url):
        return '.m3u8' in str(url) or '.mp4' in str(url)

    def manualVideoCheck(self):
        return False

    # ---------- 签名 ----------
    def _sign(self, params):
        t = str(int(time.time() * 1000))
        if params:
            g = '&'.join('{}={}'.format(k, params[k]) for k in sorted(params.keys()))
            h = '{}&key={}&t={}'.format(g, self.signKey, t)
        else:
            h = 'key={}&t={}'.format(self.signKey, t)
        # sha1(md5(h))
        md5_hex = hashlib.md5(h.encode('utf-8')).hexdigest()
        sign = hashlib.sha1(md5_hex.encode('utf-8')).hexdigest()
        return sign, t

    def _api(self, path, params=None):
        params = dict(params or {})
        sign, t = self._sign(params)
        headers = dict(self.headers)
        headers.update({
            'sign': sign,
            't': t,
            'deviceId': str(uuid.uuid4()),
            'authorization': '',
        })
        qs = '&'.join('{}={}'.format(k, v) for k, v in params.items())
        url = self.siteUrl + path + (('?' + qs) if qs else '')
        import requests
        rsp = requests.get(url, headers=headers, timeout=15, verify=False)
        try:
            return rsp.json()
        except Exception:
            return {'code': -1, 'msg': 'json error', 'data': None}

    # ---------- 必须方法 ----------
    def homeContent(self, filter):
        classes = [
            {'type_id': '1', 'type_name': '电影'},
            {'type_id': '2', 'type_name': '电视剧'},
            {'type_id': '3', 'type_name': '综艺'},
            {'type_id': '4', 'type_name': '动漫'},
            {'type_id': '88', 'type_name': '短剧'},
        ]
        return {'class': classes}

    def homeVideoContent(self):
        # 热搜作为首页推荐
        j = self._api('/api/mw-movie/anonymous/home/hotSearch')
        videos = []
        if j.get('code') == 200 and isinstance(j.get('data'), list):
            for item in j['data'][:20]:
                videos.append(self._item(item))
        return {'list': videos}

    def categoryContent(self, tid, pg, filter, extend):
        page = 1
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        tid = str(tid or '1')
        j = self._api('/api/mw-movie/anonymous/video/list', {
            'pageNum': page,
            'pageSize': 24,
            'sort': 1,
            'type1': tid,
        })
        videos = []
        total = 0
        pagecount = 1
        if j.get('code') == 200 and isinstance(j.get('data'), dict):
            data = j['data']
            total = data.get('totalCount') or 0
            pagecount = data.get('totalPage') or 1
            for item in data.get('list') or []:
                videos.append(self._item(item))
        return {
            'list': videos,
            'page': page,
            'pagecount': pagecount,
            'limit': 24,
            'total': total,
        }

    def _item(self, item):
        vod_id = str(item.get('vodId') or item.get('id') or '')
        return {
            'vod_id': vod_id,
            'vod_name': item.get('vodName') or item.get('name') or '',
            'vod_pic': item.get('vodPic') or item.get('pic') or '',
            'vod_remarks': item.get('vodRemarks') or item.get('remarks') or '',
        }

    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, list) else ids)
        j = self._api('/api/mw-movie/anonymous/video/detail', {'id': vid})
        if j.get('code') != 200 or not j.get('data'):
            return {'list': []}
        d = j['data']
        name = d.get('vodName') or ''
        pic = d.get('vodPic') or ''
        content = d.get('vodContent') or ''
        remarks = d.get('vodRemarks') or ''
        actor = d.get('vodActor') or ''
        director = d.get('vodDirector') or ''
        area = d.get('vodArea') or ''
        year = d.get('vodYear') or ''

        # 选集：episodeList = [{nid, name, ...}, ...]
        play_from = ['金牌影院']
        episode_list = d.get('episodeList') or []
        parts = []
        if isinstance(episode_list, list) and episode_list:
            for ep in episode_list:
                nid = ep.get('nid') or ep.get('id') or ''
                ep_name = ep.get('name') or ep.get('title') or str(nid)
                if nid:
                    parts.append('{}${}${}'.format(ep_name, vid, nid))
        if not parts:
            parts.append('正片${}'.format(vid))
        play_url = ['#'.join(parts)]

        vod = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': pic,
            'vod_remarks': remarks,
            'vod_content': content,
            'vod_actor': actor,
            'vod_director': director,
            'vod_area': area,
            'vod_year': year,
            'vod_play_from': '$$$'.join(play_from) if play_from else '金牌影院',
            'vod_play_url': '$$$'.join(play_url) if play_url else '正片${}'.format(vid),
        }
        return {'list': [vod]}

    def searchContent(self, key, quick, pg='1'):
        return self.searchContentPage(key, quick, pg)

    def searchContentPage(self, key, quick, page):
        page = page or '1'
        try:
            page = max(1, int(page))
        except Exception:
            page = 1
        j = self._api('/api/mw-movie/anonymous/video/searchByWordPageable', {
            'keyword': key,
            'pageNum': page,
            'pageSize': 24,
        })
        videos = []
        if j.get('code') == 200:
            data = j.get('data')
            if isinstance(data, dict):
                items = data.get('list') or []
            elif isinstance(data, list):
                items = data
            else:
                items = []
            for item in items:
                videos.append(self._item(item))
        return {'list': videos}

    def playerContent(self, flag, id, vipFlags):
        """
        id 格式:
          - "vid$nid"
          - 或仅 "vid"
        实时请求播放地址，优先免登录标清。
        """
        parts = str(id).split('$')
        vid = parts[0]
        nid = parts[1] if len(parts) > 1 else ''

        if not nid:
            # 从详情里找第一个 nid
            j = self._api('/api/mw-movie/anonymous/video/detail', {'id': vid})
            d = j.get('data') or {}
            nid = str(d.get('nid') or d.get('defaultNid') or '')
            eps = d.get('episodeList') or d.get('vodPlayList') or []
            if not nid and isinstance(eps, list) and eps:
                nid = str(eps[0].get('nid') or eps[0].get('id') or '')
            if not nid and isinstance(eps, dict):
                for _, lst in eps.items():
                    if lst:
                        nid = str(lst[0].get('nid') or lst[0].get('id') or '')
                        break

        if not nid:
            return {'parse': 0, 'url': '', 'header': self.headers}

        j = self._api('/api/mw-movie/anonymous/v2/video/episode/url', {
            'clientType': '1',
            'id': vid,
            'nid': nid,
        })
        play_url = ''
        if j.get('code') == 200 and j.get('data'):
            lst = j['data'].get('list') or []
            # 优先 needLogin=False
            free = [x for x in lst if not x.get('needLogin')]
            pick = free[0] if free else (lst[0] if lst else None)
            if pick:
                play_url = pick.get('url') or ''

        return {
            'parse': 0,
            'url': play_url,
            'header': {
                'User-Agent': self.headers['User-Agent'],
                'Referer': self.siteUrl + '/',
            },
        }

    def localProxy(self, param):
        return None