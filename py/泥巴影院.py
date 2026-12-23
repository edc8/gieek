# -*- coding: utf-8 -*-
# 可可影视 Spider — 兼容 FongMi/TV & WebHomeTV
# 基于 python-spider-guide 新规范编写
# 注意: 该站有 cdndefend 反爬, 需求解 SHA1 PoW 挑战
import re
import json
import time
import hashlib
import hmac
import base64
import html
from urllib.parse import quote, unquote, urljoin

from base.spider import Spider as BaseSpider


class Spider(BaseSpider):

    # ===== 站点配置 =====
    DOMAINS = [
        'https://www.kkys03.com',
    ]

    # 图片 CDN 域名（主站 /vod1/ 路径有 cdndefend，CDN 可直接访问）
    PIC_CDN = 'https://vres.cyscyy.com'

    host = ''

    UA = ('Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36')

    # 搜索引擎线路过滤关键词
    SKIP_KEYWORDS = ('搜索', '百度', '搜狗', '神马', '360', 'baidu', 'google',
                     'sogou', 'kuaishou', '快手')

    # 水印文本（需从标题中过滤）
    WATERMARKS = ('可可影视-kekys.com', '可可影视 kekys.com', '可可影视',
                  'kkys01.com', 'kkys', 'kekys.com')

    # ===== 4K API 配置 =====
    # APP API 域名
    API_VCACHE = 'https://vcache.mjrlin.cn'
    # AES-256-CBC 解密密钥和 IV (从 kkys.min.js KKYS.Settings.KEYS 提取)
    API_AES_KEY = b'ayt5wy5afwmwrpb19k9s3psx3dymyd0n'
    API_AES_IV = b'b3t069ijy7pirw0j'
    # HMAC-SHA1 签名密钥 (从 kkys.min.js KKYS.Settings.HASH 提取)
    API_HASH = 'te@9fs#5tbf8#dx7zw8nx'
    # 设备信息
    API_APP_ID = 'kkdy'
    API_DEVICE_ID = 'd2c2f3345d9b2b12'
