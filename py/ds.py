# -*- coding: utf-8 -*-
# 毒舌影视 · TVBox Python 爬虫源
# 本版基于原脚本逻辑改写:去掉 pyquery 依赖,改用标准库 html.parser,
# 任何带 python 运行时的内核都能直接跑,不用额外装库。

import re
import sys
from html.parser import HTMLParser
from urllib.parse import quote

try:
    sys.path.append('..')
    from base.spider import Spider
except ImportError:
    # 兜底:内核没提供 base 包时也能 import 成功
    class Spider(object):
        def init(self, extend=""):
            self.extend = extend

        def fetch(self, url, headers=None, timeout=12, **kw):
            import requests
            return requests.get(url, headers=headers, timeout=timeout, verify=False)


# ---------------------------------------------------------------- 迷你 DOM
VOID_TAGS = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
             'link', 'meta', 'param', 'source', 'track', 'wbr'}


def _squash(s):
    return re.sub(r'\s+', ' ', s or '').strip()


class Node(object):
    __slots__ = ('tag', 'attrs', 'children', 'parent')

    def __init__(self, tag, attrs, parent=None):
        self.tag = tag
        self.attrs = attrs
        self.children = []
        self.parent = parent

    @property
    def classes(self):
        return (self.attrs.get('class') or '').split()

    def attr(self, name):
        return self.attrs.get(name)

    def text(self):
        out = []
        for c in self.children:
            if c.tag == '#text':
                out.append(c.attrs.get('data', ''))
            else:
                out.append(c.text())
        return _squash(' '.join(out))


class _Builder(HTMLParser):

    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.root = Node('#root', {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs), self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, dict(attrs), self.stack[-1]))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if data and data.strip():
            self.stack[-1].children.append(Node('#text', {'data': data}))


def parse(html):
    b = _Builder()
    try:
        b.feed(html or '')
    except Exception:
        pass
    return b.root


def _descendants(node):
    for c in node.children:
        if c.tag == '#text':
            continue
        yield c
        for d in _descendants(c):
            yield d


def _match(node, spec):
    tag, _, cls = spec.partition('.')
    if tag and node.tag != tag:
        return False
    if cls and cls not in node.classes:
        return False
    return True


def select(root, *chain):
    """后代选择器。select(root, '.mrb', 'ul', 'li') 等价于 '.mrb ul li'"""
    current = [root]
    for spec in chain:
        out = []
        for n in current:
            for d in _descendants(n):
                if _match(d, spec) and d not in out:
                    out.append(d)
        current = out
        if not current:
            break
    return current


# ---------------------------------------------------------------- 源本体
class Spider(Spider):

    def init(self, extend=""):
        self.extend = extend

    def getName(self):
        return "毒舌影视"

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass

    # 源站换域名只改这一行
    host = 'https://www.xnhrsb.com/'

    headers = {
        'User-Agent': 'Mozilla/5.0 (Linux; Android 10; Mobile) '
                      'AppleWebKit/537.36 (KHTML, like Gecko) '
                      'Chrome/114.0.0.0 Mobile Safari/537.36',
        'Referer': host,
    }

    classes_config = [
        ("电影", "1"),
        ("电视剧", "2"),
        ("综艺", "3"),
        ("动漫", "4"),
        ("短剧", "5"),
        ("豆瓣", "duoban"),
    ]

    # ------------------------------------------------------------ 工具
    def full_url(self, href):
        if not href:
            return ''
        if href.startswith('http'):
            return href
        return self.host.rstrip('/') + ('' if href.startswith('/') else '/') + href

    def get_html(self, url):
        try:
            rsp = self.fetch(url, headers=self.headers, timeout=12)
        except TypeError:
            try:
                rsp = self.fetch(url, headers=self.headers)
            except Exception:
                return ''
        except Exception:
            return ''
        if rsp is None:
            return ''
        try:
            return rsp.text or ''
        except Exception:
            return ''

    def getlist(self, nodes):
        vlist = []
        for j in nodes:
            a = select(j, 'a')
            name = ''
            for n in select(j, '.dytit'):
                name = n.text()
                break
            pic = ''
            for n in select(j, '.lazy'):
                pic = n.attr('data-original') or n.attr('src') or ''
                break
            remark = ''
            for n in select(j, '.hdinfo'):
                remark = n.text()
                break
            href = (a[0].attr('href') or '') if a else ''
            vlist.append({
                'vod_id': href,
                'vod_name': name,
                'vod_pic': self.full_url(pic),
                'vod_remarks': remark,
            })
        return vlist

    # ------------------------------------------------------------ 接口
    def homeContent(self, filter):
        result = {'class': [], 'list': []}
        for name, tid in self.classes_config:
            result['class'].append({'type_name': name, 'type_id': tid})

        html = self.get_html(self.host)
        if html:
            root = parse(html)
            result['list'] = self.getlist(select(root, '.mrb', 'ul', 'li'))
        return result

    def homeVideoContent(self):
        return {}

    def categoryContent(self, tid, pg, filter, extend):
        url = f'{self.host}dsshiyisw/{tid}--------{pg}---.html'
        html = self.get_html(url)
        videos = []
        if html:
            videos = self.getlist(select(parse(html), '.mrb', 'ul', 'li'))
        return {
            'list': videos,
            'page': pg,
            'pagecount': 9999,
            'limit': 90,
            'total': 999999,
        }

    def detailContent(self, ids):
        vid = ids[0]
        url = self.full_url(vid)

        html = self.get_html(url)
        if not html:
            return {'list': []}
        root = parse(html)

        h1 = select(root, 'h1')
        name = h1[0].text() if h1 else ''

        info_list = select(root, '.moviedteail_list', 'li')

        def li_text(idx):
            return info_list[idx].text() if idx < len(info_list) else ''

        img = select(root, 'div.dyimg', 'img') or select(root, '.dyimg', 'img')
        pic = (img[0].attr('src') or '') if img else ''

        yp = select(root, '.yp_context')
        content = yp[0].text() if yp else ''

        vod = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': self.full_url(pic),
            'type_name': li_text(3),
            'vod_year': li_text(4),
            'vod_area': '',
            'vod_remarks': li_text(6),
            'vod_actor': li_text(1),
            'vod_director': li_text(2),
            'vod_content': content,
            'vod_play_from': '',
            'vod_play_url': '',
        }

        tabs = [i.text() for i in select(root, '.mi_paly_box', '.ypxingq_t')]
        if not tabs:
            tabs = [i.text() for i in select(root, '.ypxingq_t')]

        play_lists = []
        play_uls = select(root, '.paly_list_btn')
        for ul in play_uls:
            items = []
            for i, a in enumerate(select(ul, 'a')):
                if i == 0:          # 原规则 a:gt(0),跳过第一个
                    continue
                title = a.text()
                href = self.full_url(a.attr('href') or '')
                if href:
                    items.append(f'{title}${href}')
            play_lists.append('#'.join(items))

        if play_lists and len(tabs) != len(play_lists):
            # 线路名和线路组数量对不上时补齐,否则客户端会错位/空播
            if len(tabs) < len(play_lists):
                tabs = tabs + [f'线路{i + 1}' for i in range(len(tabs), len(play_lists))]
            else:
                tabs = tabs[:len(play_lists)]

        vod['vod_play_from'] = '$$$'.join(tabs)
        vod['vod_play_url'] = '$$$'.join(play_lists)
        return {'list': [vod]}

    def searchContent(self, key, quick, pg="1"):
        url = f'{self.host}dsshiyisc/{quote(key)}----------{pg}---.html'
        html = self.get_html(url)
        videos = []
        if html:
            videos = self.getlist(select(parse(html), '.mrb', 'ul', 'li'))
        return {'list': videos, 'page': pg}

    def playerContent(self, flag, id, vipFlags):
        play_url = self.full_url(id)
        p = 0
        if '.m3u8' in play_url:
            return {'parse': p, 'url': play_url, 'header': self.headers}

        html = self.get_html(play_url)
        m = re.search(r'"url"\s*:\s*"([^"]+\.m3u8[^"]*)"', html)
        if m:
            real = m.group(1).replace('\\/', '/')
            return {'parse': p, 'url': real, 'header': self.headers}
        return {'parse': p, 'url': play_url, 'header': self.headers}

    def localProxy(self, param):
        return None