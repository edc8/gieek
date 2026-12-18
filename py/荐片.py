# -*- coding: utf-8 -*-
"""
TVBox 四壳通用 Python 解析器 —— 荐片(jianpian.com / com.jp.app)
逆向自 Android 客户端 5.0.97 + 内嵌 Web 运行时，接口为 /api/v1/ 加密封装：
  A256GCM 包体 + HMAC-SHA256 请求签名，密钥由客户端自生成身份派生。
本文件自包含纯 Python AES-GCM，不依赖 cryptography/pycryptodome。
"""

import base64
import hashlib
import hmac
import json
import os
import random
import time
import uuid

try:
    import requests
except Exception:  # pragma: no cover
    requests = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def init(self, extend=""):
            pass

        def destroy(self):
            pass


# ============================ 纯 Python AES-256-GCM ============================

_SBOX = [
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
]

_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]


def _xtime(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11b
    return a & 0xff


def _gmul(a, b):
    r = 0
    for _ in range(8):
        if b & 1:
            r ^= a
        b >>= 1
        a = _xtime(a)
    return r


class _AES(object):
    def __init__(self, key):
        self.nk = len(key) // 4
        self.nr = self.nk + 6
        self.rk = self._expand(key)

    def _expand(self, key):
        w = [list(key[4 * i:4 * i + 4]) for i in range(self.nk)]
        for i in range(self.nk, 4 * (self.nr + 1)):
            t = list(w[i - 1])
            if i % self.nk == 0:
                t = t[1:] + t[:1]
                t = [_SBOX[b] for b in t]
                t[0] ^= _RCON[i // self.nk - 1]
            elif self.nk > 6 and i % self.nk == 4:
                t = [_SBOX[b] for b in t]
            w.append([w[i - self.nk][j] ^ t[j] for j in range(4)])
        return w

    def encrypt_block(self, block):
        s = [[block[r + 4 * c] for c in range(4)] for r in range(4)]
        self._ark(s, 0)
        for rnd in range(1, self.nr):
            self._sub(s)
            self._shift(s)
            self._mix(s)
            self._ark(s, rnd)
        self._sub(s)
        self._shift(s)
        self._ark(s, self.nr)
        return bytes(s[r][c] for c in range(4) for r in range(4))

    def _ark(self, s, rnd):
        for c in range(4):
            w = self.rk[rnd * 4 + c]
            for r in range(4):
                s[r][c] ^= w[r]

    @staticmethod
    def _sub(s):
        for r in range(4):
            for c in range(4):
                s[r][c] = _SBOX[s[r][c]]

    @staticmethod
    def _shift(s):
        for r in range(1, 4):
            s[r] = s[r][r:] + s[r][:r]

    @staticmethod
    def _mix(s):
        for c in range(4):
            a = [s[r][c] for r in range(4)]
            s[0][c] = _gmul(a[0], 2) ^ _gmul(a[1], 3) ^ a[2] ^ a[3]
            s[1][c] = a[0] ^ _gmul(a[1], 2) ^ _gmul(a[2], 3) ^ a[3]
            s[2][c] = a[0] ^ a[1] ^ _gmul(a[2], 2) ^ _gmul(a[3], 3)
            s[3][c] = _gmul(a[0], 3) ^ a[1] ^ a[2] ^ _gmul(a[3], 2)


def _gf_mult(x, y):
    r = 0
    z = y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            r ^= z
        if z & 1:
            z = (z >> 1) ^ 0xE1000000000000000000000000000000
        else:
            z >>= 1
    return r


def _ghash(h, data):
    y = 0
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        if len(blk) < 16:
            blk = blk + b"\x00" * (16 - len(blk))
        y ^= int.from_bytes(blk, "big")
        y = _gf_mult(y, h)
    return y


def _pad16(b):
    return b + b"\x00" * ((16 - len(b) % 16) % 16)


class AESGCM(object):
    def __init__(self, key):
        self.aes = _AES(key)
        self.h = int.from_bytes(self.aes.encrypt_block(b"\x00" * 16), "big")

    def _j0(self, iv):
        if len(iv) == 12:
            return int.from_bytes(iv + b"\x00\x00\x00\x01", "big")
        return int.from_bytes(
            _ghash(self.h, _pad16(iv) + b"\x00" * 8 + (len(iv) * 8).to_bytes(8, "big")).to_bytes(16, "big"),
            "big")

    def _ctr(self, iv, data):
        base = self._j0(iv)
        out = bytearray()
        for i in range(0, len(data), 16):
            ctr = (base & ~0xFFFFFFFF) | ((base + 1 + i // 16) & 0xFFFFFFFF)
            ks = self.aes.encrypt_block(ctr.to_bytes(16, "big"))
            out += bytes(a ^ b for a, b in zip(data[i:i + 16], ks))
        return bytes(out)

    def _tag(self, iv, ct, aad):
        j0 = self._j0(iv).to_bytes(16, "big")
        s = _ghash(self.h, _pad16(aad) + _pad16(ct) +
                   (len(aad) * 8).to_bytes(8, "big") + (len(ct) * 8).to_bytes(8, "big"))
        return bytes(a ^ b for a, b in zip(s.to_bytes(16, "big"), self.aes.encrypt_block(j0)))

    def encrypt(self, iv, plaintext, aad=b""):
        ct = self._ctr(iv, plaintext)
        return ct + self._tag(iv, ct, aad)

    def decrypt(self, iv, data, aad=b""):
        ct, tag = data[:-16], data[-16:]
        if self._tag(iv, ct, aad) != tag:
            raise ValueError("gcm tag mismatch")
        return self._ctr(iv, ct)


# ============================ 接口客户端 ============================

def _b64e(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class JpApi(object):
    HOST = "https://h5.jianpian.tv"
    APP_UA = "JP-Android/1 jianpian-android/101 (Android 13; mobile)"

    # 客户端身份：安装标识 + 凭据。服务端由此派生同一套密钥，无需注册。
    DEVICE_ID = "6f1c2a94-6f3e-4d2b-9a17-2f3c5d8b7e01"
    CREDENTIAL = _b64e(hashlib.sha256(b"jianpian-tvbox-v1").digest())

    def __init__(self, host=None):
        self.host = (host or self.HOST).rstrip("/")
        self.device_id = self.DEVICE_ID
        self.credential = self.CREDENTIAL
        base = hashlib.sha256(("jp-api-v1\x00" + self.device_id).encode()).digest()
        master = hmac.new(base, self.credential.encode(), hashlib.sha256).digest()
        self.k_auth = hmac.new(master, b"jp-api-request-auth-v1\x01", hashlib.sha256).digest()
        self.k_body = hmac.new(master, b"jp-api-request-body-v1\x01", hashlib.sha256).digest()
        self.k_resp = hmac.new(master, b"jp-api-response-body-v1\x01", hashlib.sha256).digest()
        self.session = requests.Session() if requests else None
        self.headers = {
            "User-Agent": self.APP_UA,
            "Accept": "application/json, application/problem+json",
            "Accept-Language": "zh-CN",
            "X-Client-App": "jp",
            "X-Client-Platform": "android",
            "X-Client-Version": "3.49.0",
            "X-Client-Build": "1",
            "X-Device-Model": "Pixel 7",
            "X-OS-Version": "Android 13",
            "X-Adult-Content": "false",
        }

    # ---- 底层请求 ----
    def _http(self, method, url, body, headers, timeout=20):
        if self.session is not None:
            r = self.session.request(method, url, data=body if body else None,
                                     headers=headers, timeout=timeout)
            return r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.content
        import urllib.request
        import urllib.error
        req = urllib.request.Request(url, data=body if body else None, method=method, headers=headers)
        try:
            r = urllib.request.urlopen(req, timeout=timeout)
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
        except urllib.error.HTTPError as e:
            return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()

    def call(self, method, path, payload=None, retries=2):
        """path 必须自带查询串，签名对象就是它。"""
        url = self.host + path
        for attempt in range(retries + 1):
            try:
                return self._call_once(method, path, url, payload)
            except Exception:
                if attempt >= retries:
                    raise
                time.sleep(0.6 * (attempt + 1))

    def _call_once(self, method, path, url, payload):
        ts = str(int(time.time()))
        nonce = os.urandom(12)
        nonce_b64 = _b64e(nonce)
        body = b""
        headers = dict(self.headers)
        headers["X-Device-ID"] = self.device_id
        headers["X-JP-Runtime-Authorization"] = "Bearer " + self.credential
        headers["X-JP-Crypto-Version"] = "1"
        headers["X-JP-Accept-Business-Status"] = "body"
        headers["X-JP-Timestamp"] = ts
        headers["X-JP-Nonce"] = nonce_b64
        if payload is not None:
            aad = ("jp-api-request-v1\n%s\n%s\n%s\n%s\n%s" % (
                method, path, ts, nonce_b64, self.device_id)).encode()
            plain = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
            ct = AESGCM(self.k_body).encrypt(nonce, plain, aad)
            body = json.dumps({"v": 1, "alg": "A256GCM", "ts": int(ts), "data": _b64e(ct)},
                              separators=(",", ":")).encode()
            headers["Content-Type"] = "application/vnd.jp.encrypted+json"
        sig = hmac.new(self.k_auth,
                       ("%s\n%s\n%s\n%s\n%s" % (method, path, ts, nonce_b64,
                                                hashlib.sha256(body).hexdigest())).encode(),
                       hashlib.sha256).digest()
        headers["X-JP-Signature"] = _b64e(sig)

        code, rh, data = self._http(method, url, body, headers)
        if rh.get("x-jp-crypto-version") == "1" and data:
            env = json.loads(data.decode("utf-8"))
            if env.get("v") == 1 and env.get("alg") == "A256GCM":
                aad = ("jp-api-response-v1\n%s\n%s\n%s\n%s\n%s\n%s" % (
                    method, path, code, ts, nonce_b64, self.device_id)).encode()
                data = AESGCM(self.k_resp).decrypt(_b64d(env["nonce"]), _b64d(env["data"]), aad)
        try:
            return code, json.loads(data.decode("utf-8"))
        except Exception:
            return code, {}

    def get(self, path):
        return self.call("GET", path)[1]

    def post(self, path, payload):
        return self.call("POST", path, payload)[1]


# ============================ Spider ============================

SORTS = [{"n": "最新", "v": "latest"}, {"n": "最热", "v": "popular"}, {"n": "评分", "v": "score"}]


class Spider(BaseSpider):
    def __init__(self):
        self.api = JpApi()
        self._cursor = {}

    def init(self, extend=""):
        return

    def getName(self):
        return "荐片"

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return ".m3u8" in u or ".mp4" in u or ".flv" in u

    def manualVideoCheck(self):
        return False

    def getDependence(self):
        return ""

    def action(self, action):
        return ""

    def destroy(self):
        return

    # ---------- 首页 ----------
    def homeContent(self, filter=None):
        try:
            cats = self.api.get("/api/v1/catalog/categories").get("items") or []
        except Exception:
            cats = []
        classes = []
        filters = {}
        for c in cats:
            key = c.get("category_key") or ""
            if not key:
                continue
            classes.append({"type_id": key, "type_name": c.get("name") or key})
            groups = (c.get("filter_schema") or {}).get("groups") or []
            fl = []
            for g in groups:
                if g.get("key") in ("language", "class"):
                    continue
                vals = [{"n": "全部", "v": ""}]
                for o in g.get("options") or []:
                    vals.append({"n": o.get("label") or o.get("value"), "v": str(o.get("value"))})
                fl.append({"key": g.get("key"), "name": g.get("label") or g.get("key"), "value": vals})
            fl.append({"key": "sort", "name": "排序", "value": [{"n": "默认", "v": ""}] + SORTS})
            filters[key] = fl
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        try:
            data = self._works("movie", {}, 1)
        except Exception:
            data = []
        return {"list": data}

    # ---------- 列表 ----------
    def _work_item(self, it):
        return {
            "vod_id": str(it.get("id")),
            "vod_name": it.get("title") or "",
            "vod_pic": it.get("poster_url") or "",
            "vod_remarks": it.get("remarks") or "",
            "vod_year": str(it.get("year") or ""),
            "vod_area": it.get("area") or "",
            "vod_lang": it.get("language") or "",
            "vod_actor": ",".join(it.get("actors") or []) if isinstance(it.get("actors"), list) else "",
            "vod_content": it.get("synopsis") or "",
        }

    def _cursor_page(self, key, tid, query, page):
        """cursor 分页：缓存各页游标，向前逐页推进。"""
        cache = self._cursor.setdefault(key, {1: None})
        if page not in cache:
            start = max([p for p in cache if p < page], default=None)
            if start is None:
                return []
            cur = cache[start]
            p = start
            while p < page:
                q = dict(query)
                q["page_size"] = 30
                if cur:
                    q["cursor"] = cur
                data = self.api.get("/api/v1/catalog/works?" + _qs(q))
                nxt = data.get("next_cursor")
                p += 1
                if not nxt:
                    return []
                cache[p] = nxt
                cur = nxt
        cur = cache[page]
        q = dict(query)
        q["page_size"] = 30
        if cur:
            q["cursor"] = cur
        data = self.api.get("/api/v1/catalog/works?" + _qs(q))
        nxt = data.get("next_cursor")
        if nxt:
            cache[page + 1] = nxt
        return data.get("items") or []

    def _works(self, tid, ext, page):
        query = {"kind": tid, "category": tid, "page_size": 30}
        for k in ("area", "year", "tag", "sort", "language", "class"):
            v = (ext or {}).get(k)
            if v:
                query[k] = v
        if tid == "movie":
            query["content_scope"] = "long"
        key = (tid, tuple(sorted([(k, str(v)) for k, v in query.items()])))
        items = self._cursor_page(key, tid, query, page)
        return [self._work_item(x) for x in items]

    def categoryContent(self, tid, pg, filter=None, extend=None):
        page = int(pg) if str(pg).isdigit() else 1
        try:
            vlist = self._works(tid, extend or {}, page)
        except Exception:
            vlist = []
        return {"list": vlist, "page": page, "pagecount": 9999, "limit": 30, "total": 9999 * 30}

    # ---------- 详情 ----------
    def detailContent(self, ids):
        wid = str(ids[0] if isinstance(ids, (list, tuple)) else ids)
        d = self.api.get("/api/v1/works/" + wid)
        if not d or d.get("status") == 404:
            return {"list": []}
        actors, directors = [], []
        for c in d.get("credits") or []:
            nm = c.get("name") or ""
            if not nm:
                continue
            if c.get("role") == "director":
                directors.append(nm)
            else:
                actors.append(nm)
        play_from, play_url = [], []
        try:
            mf = self.api.get("/api/v1/works/%s/playback-manifest" % wid)
            for ln in mf.get("lines") or []:
                lk = ln.get("key")
                cnt = int(ln.get("episode_count") or 0)
                if not lk or cnt <= 0:
                    continue
                eps = self._episodes(wid, lk, cnt)
                if not eps:
                    continue
                parts = []
                for e in eps:
                    name = e.get("name") or ("第%s集" % (int(e.get("index") or 0) + 1))
                    pid = "%s@@%s@@%s@@%s" % (wid, lk, e.get("index"), e.get("key"))
                    parts.append("%s$%s" % (name.replace("$", " "), pid))
                play_from.append(ln.get("name") or lk)
                play_url.append("#".join(parts))
        except Exception:
            pass
        vod = {
            "vod_id": wid,
            "vod_name": d.get("title") or "",
            "vod_pic": d.get("poster_url") or "",
            "type_name": d.get("kind") or "",
            "vod_year": str(d.get("year") or ""),
            "vod_area": d.get("area") or "",
            "vod_lang": d.get("language") or "",
            "vod_remarks": d.get("remarks") or "",
            "vod_actor": ",".join(actors),
            "vod_director": ",".join(directors),
            "vod_content": d.get("summary") or d.get("remarks") or "",
        }
        if play_from:
            vod["vod_play_from"] = "$$$".join(play_from)
            vod["vod_play_url"] = "$$$".join(play_url)
        return {"list": [vod]}

    def _episodes(self, wid, line_key, total):
        out, page = [], 1
        while len(out) < total and page <= 20:
            try:
                data = self.api.get("/api/v1/works/%s/episodes?line_key=%s&page=%d&page_size=100"
                                    % (wid, line_key, page))
            except Exception:
                break
            items = data.get("items") or []
            if not items:
                break
            out.extend(items)
            if len(items) < 100:
                break
            page += 1
        return out

    # ---------- 搜索 ----------
    def searchContent(self, key, quick=False, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        try:
            data = self.api.get("/api/v1/search?" + _qs({"q": key, "page": page, "page_size": 20}))
            vlist = [self._work_item(x) for x in data.get("items") or []]
        except Exception:
            vlist = []
        return {"list": vlist, "page": page, "pagecount": 9999, "limit": 20, "total": 9999 * 20}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags=None):
        try:
            wid, line, idx, ekey = str(id).split("@@")
            body = {
                "work_id": int(wid),
                "episode_key": ekey,
                "episode_index": int(idx) if idx.isdigit() else 0,
                "preferred_line_key": line,
                "delivery_type": "playback",
                "force_refresh": True,
            }
            data = self.api.post("/api/v1/media/access", body)
            url = data.get("url") or ""
            if not url:
                return {"parse": 1, "playUrl": "", "url": "", "header": {}}
            return {
                "parse": 0,
                "playUrl": "",
                "url": url,
                "header": {"User-Agent": JpApi.APP_UA, "Referer": "https://h5.jianpian.tv/"},
            }
        except Exception:
            return {"parse": 1, "playUrl": "", "url": "", "header": {}}

    # ---------- 本地代理 ----------
    def localProxy(self, param):
        return [404, "text/plain", "not supported"]


def _qs(d):
    from urllib.parse import urlencode, quote
    pairs = []
    for k, v in d.items():
        if v is None or v == "":
            continue
        pairs.append("%s=%s" % (quote(str(k), safe=""), quote(str(v), safe="")))
    return "&".join(pairs)
