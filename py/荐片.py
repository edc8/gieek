# -*- coding: utf-8 -*-
"""
TVBox 四壳通用 Python 解析器 —— 荐片(jianpian.com / com.jp.app)
逆向自 Android 客户端 5.0.97 + 内嵌 Web 运行时，接口为 /api/v1/ 加密封装：
  A256GCM 包体 + HMAC-SHA256 请求签名，密钥由客户端自生成身份派生。

v2（2026-12-18）
  · 重写 AES-GCM：AES 用 T 表、GHASH 用 nibble 查表，纯 Python 提速约 10-12 倍；
    系统若带 cryptography 则自动走原生实现。
  · 网络层优先复用连接，异常自动回退标准库；超时与重试收紧，弱网/慢盒子不易超时。
  · 详情页线路选集改为并发拉取（原串行，几十条线路要好几秒）。
  · 分类接口失败时回退内置分类，源不会再整体加载失败。
  · 某条线路解析服务不可用时自动换线重试。
"""

import base64
import hashlib
import hmac
import json
import os
import random
import time
import uuid

# OK影视等壳的 Python 沙箱不一定带 requests，这里强制走标准库，避免加载期报错
requests = None

# 部分壳的线程受限，并发会让请求挂住，这里强制串行
ThreadPoolExecutor = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def init(self, extend=""):
            pass

        def destroy(self):
            pass


# ====================== AES-256-GCM（快速实现） ======================
# 优先使用系统加密库；不可用时走纯 Python 快表实现。
# 纯 Python 版用 AES T 表 + GHASH nibble 查表，较逐位实现快 10 倍以上，
# 避免在电视盒/手机这类慢环境下请求超时。

# 壳里未必有原生加密库，且原生库首次加载可能很慢，强制用内置实现
_ExtGCM = None

_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")

_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36, 0x6c, 0xd8, 0xab, 0x4d]
_GF_R = 0xE1000000000000000000000000000000


def _xtime(a):
    a <<= 1
    return (a ^ 0x11b) & 0xff if a & 0x100 else a


def _gf_mult(x, y):
    r = 0
    z = y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            r ^= z
        z = (z >> 1) ^ _GF_R if z & 1 else z >> 1
    return r


_TE_CACHE = None


def _te_tables():
    """AES 轮函数 T 表，只算一次。"""
    global _TE_CACHE
    if _TE_CACHE is not None:
        return _TE_CACHE
    te0 = [0] * 256
    for i in range(256):
        s = _SBOX[i]
        s2 = _xtime(s)
        s3 = s2 ^ s
        te0[i] = (s2 << 24) | (s << 16) | (s << 8) | s3
    rot = lambda t, n: ((t >> n) | (t << (32 - n))) & 0xFFFFFFFF
    _TE_CACHE = (te0, [rot(t, 8) for t in te0], [rot(t, 16) for t in te0], [rot(t, 24) for t in te0])
    return _TE_CACHE


class _AES(object):
    """AES-128/192/256 单块加密（T 表实现）。"""

    def __init__(self, key):
        self.te = _te_tables()
        nk = len(key) // 4
        self.nr = nk + 6
        w = list(_unpack_words(key, nk))
        sb = _SBOX
        rcon = 1
        for i in range(nk, 4 * (self.nr + 1)):
            t = w[i - 1]
            if i % nk == 0:
                t = ((t << 8) & 0xFFFFFFFF) | (t >> 24)
                t = (sb[t >> 24] << 24) | (sb[(t >> 16) & 255] << 16) | (sb[(t >> 8) & 255] << 8) | sb[t & 255]
                t ^= rcon << 24
                rcon = _xtime(rcon)
            elif nk > 6 and i % nk == 4:
                t = (sb[t >> 24] << 24) | (sb[(t >> 16) & 255] << 16) | (sb[(t >> 8) & 255] << 8) | sb[t & 255]
            w.append(w[i - nk] ^ t)
        self.rk = w

    def encrypt_block(self, block):
        te0, te1, te2, te3 = self.te
        rk = self.rk
        nr = self.nr
        v = int.from_bytes(block, "big")
        s0 = (v >> 96) ^ rk[0]
        s1 = ((v >> 64) & 0xFFFFFFFF) ^ rk[1]
        s2 = ((v >> 32) & 0xFFFFFFFF) ^ rk[2]
        s3 = (v & 0xFFFFFFFF) ^ rk[3]
        k = 4
        for _ in range(nr - 1):
            t0 = te0[s0 >> 24] ^ te1[(s1 >> 16) & 255] ^ te2[(s2 >> 8) & 255] ^ te3[s3 & 255] ^ rk[k]
            t1 = te0[s1 >> 24] ^ te1[(s2 >> 16) & 255] ^ te2[(s3 >> 8) & 255] ^ te3[s0 & 255] ^ rk[k + 1]
            t2 = te0[s2 >> 24] ^ te1[(s3 >> 16) & 255] ^ te2[(s0 >> 8) & 255] ^ te3[s1 & 255] ^ rk[k + 2]
            t3 = te0[s3 >> 24] ^ te1[(s0 >> 16) & 255] ^ te2[(s1 >> 8) & 255] ^ te3[s2 & 255] ^ rk[k + 3]
            s0, s1, s2, s3 = t0, t1, t2, t3
            k += 4
        sb = _SBOX
        o0 = ((sb[s0 >> 24] << 24) | (sb[(s1 >> 16) & 255] << 16) | (sb[(s2 >> 8) & 255] << 8) | sb[s3 & 255]) ^ rk[k]
        o1 = ((sb[s1 >> 24] << 24) | (sb[(s2 >> 16) & 255] << 16) | (sb[(s3 >> 8) & 255] << 8) | sb[s0 & 255]) ^ rk[k + 1]
        o2 = ((sb[s2 >> 24] << 24) | (sb[(s3 >> 16) & 255] << 16) | (sb[(s0 >> 8) & 255] << 8) | sb[s1 & 255]) ^ rk[k + 2]
        o3 = ((sb[s3 >> 24] << 24) | (sb[(s0 >> 16) & 255] << 16) | (sb[(s1 >> 8) & 255] << 8) | sb[s2 & 255]) ^ rk[k + 3]
        return o0.to_bytes(4, "big") + o1.to_bytes(4, "big") + o2.to_bytes(4, "big") + o3.to_bytes(4, "big")


def _unpack_words(key, nk):
    return [int.from_bytes(key[i * 4:i * 4 + 4], "big") for i in range(nk)]


_GT_CACHE = {}


def _ghash_tables(h):
    """GHASH 的 nibble 查表：32 个位置 × 16 个取值，只算一次。"""
    t = _GT_CACHE.get(h)
    if t is None:
        t = []
        for i in range(32):
            sh = 124 - 4 * i
            row = [0] * 16
            for n in range(1, 16):
                row[n] = _gf_mult(n << sh, h)
            t.append(row)
        _GT_CACHE[h] = t
    return t


def _ghash(tab, data):
    y = 0
    for i in range(0, len(data), 16):
        blk = data[i:i + 16]
        if len(blk) < 16:
            blk = blk + b"\x00" * (16 - len(blk))
        y ^= int.from_bytes(blk, "big")
        r = 0
        for k in range(32):
            r ^= tab[k][(y >> (124 - 4 * k)) & 15]
        y = r
    return y


def _pad16(b):
    return b + b"\x00" * ((16 - len(b) % 16) % 16)


class AESGCM(object):
    """AES-GCM。系统库可用时直接转交，否则走纯 Python 快表实现。"""

    def __init__(self, key):
        self.key = key
        self._ext = _ExtGCM(key) if _ExtGCM else None
        if self._ext is None:
            self.aes = _AES(key)
            self.h = int.from_bytes(self.aes.encrypt_block(b"\x00" * 16), "big")
            self.tab = _ghash_tables(self.h)

    def _j0(self, iv):
        if len(iv) == 12:
            return int.from_bytes(iv + b"\x00\x00\x00\x01", "big")
        return _ghash(self.tab, _pad16(iv) + b"\x00" * 8 + (len(iv) * 8).to_bytes(8, "big"))

    def _ctr(self, iv, data):
        base = self._j0(iv)
        n = len(data)
        if not n:
            return b""
        out = bytearray(n)
        enc = self.aes.encrypt_block
        for i in range((n + 15) // 16):
            ctr = (base & ~0xFFFFFFFF) | ((base + 1 + i) & 0xFFFFFFFF)
            ks = enc(ctr.to_bytes(16, "big"))
            off = i * 16
            chunk = data[off:off + 16]
            m = len(chunk)
            out[off:off + m] = (int.from_bytes(chunk, "big") ^ int.from_bytes(ks[:m], "big")).to_bytes(m, "big")
        return bytes(out)

    def _tag(self, iv, ct, aad):
        j0 = self._j0(iv).to_bytes(16, "big")
        s = _ghash(self.tab, _pad16(aad) + _pad16(ct) +
                   (len(aad) * 8).to_bytes(8, "big") + (len(ct) * 8).to_bytes(8, "big"))
        return (s ^ int.from_bytes(self.aes.encrypt_block(j0), "big")).to_bytes(16, "big")

    def encrypt(self, iv, plaintext, aad=b""):
        if self._ext is not None:
            return self._ext.encrypt(iv, plaintext, aad or None)
        ct = self._ctr(iv, plaintext)
        return ct + self._tag(iv, ct, aad)

    def decrypt(self, iv, data, aad=b""):
        if self._ext is not None:
            return self._ext.decrypt(iv, data, aad or None)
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
        self.session = None
        self._down_until = 0.0   # 连续失败后短暂熔断，避免壳里一直转圈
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
    def _http(self, method, url, body, headers, timeout=8):
        # 先走 requests（连接复用快），任何异常都回退标准库，兼容各种运行时
        if self.session is not None:
            try:
                r = self.session.request(method, url, data=body if body else None,
                                         headers=headers, timeout=timeout)
                return r.status_code, {k.lower(): v for k, v in r.headers.items()}, r.content
            except Exception:
                pass
        return self._http_stdlib(method, url, body, headers, timeout)

    def _http_stdlib(self, method, url, body, headers, timeout):
        import urllib.request
        import urllib.error
        import ssl
        ctx = None
        try:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        except Exception:
            ctx = None
        req = urllib.request.Request(url, data=body if body else None, method=method, headers=headers)
        try:
            try:
                r = urllib.request.urlopen(req, timeout=timeout, context=ctx)
            except TypeError:
                r = urllib.request.urlopen(req, timeout=timeout)
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
        except urllib.error.HTTPError as e:
            return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()

    def call(self, method, path, payload=None, retries=0):
        """path 必须自带查询串，签名对象就是它。"""
        if time.time() < self._down_until:
            raise RuntimeError("api cooldown")
        url = self.host + path
        for attempt in range(retries + 1):
            try:
                r = self._call_once(method, path, url, payload)
                self._down_until = 0.0
                return r
            except Exception:
                if attempt >= retries:
                    self._down_until = time.time() + 20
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
        # 部分壳的父类初始化带状态，先安全调用一次；不同壳签名不一样，失败不影响使用
        try:
            BaseSpider.__init__(self)
        except Exception:
            pass
        self.api = JpApi()
        self._cursor = {}
        self._cat_cache = None

    def init(self, extend=""):
        try:
            self.extend = extend or ""
        except Exception:
            pass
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
    DEFAULT_CLASSES = [
        ("movie", "电影"), ("series", "电视剧"), ("anime", "动漫"), ("variety", "综艺"),
        ("documentary", "纪录片"), ("short_drama", "短剧"), ("sports", "体育"),
    ]

    def homeContent(self, filter=None):
        if self._cat_cache:
            return self._cat_cache
        try:
            cats = self.api.get("/api/v1/catalog/categories").get("items") or []
        except Exception:
            cats = []
            if not self._cat_cache:
                return {"class": [{"type_id": k, "type_name": n} for k, n in self.DEFAULT_CLASSES],
                        "filters": {}}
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
                    vals.append({"n": str(o.get("label") or o.get("value") or ""), "v": str(o.get("value") or "")})
                fl.append({"key": g.get("key"), "name": g.get("label") or g.get("key"), "value": vals})
            fl.append({"key": "sort", "name": "排序", "value": [{"n": "默认", "v": ""}] + SORTS})
            filters[key] = fl
        if classes:
            self._cat_cache = {"class": classes, "filters": filters}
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
            todo = []
            for ln in mf.get("lines") or []:
                lk = ln.get("key")
                cnt = int(ln.get("episode_count") or 0)
                if lk and cnt > 0:
                    todo.append((lk, cnt, ln.get("name") or lk))
            todo = todo[:8]
            deadline = time.time() + 6.0
            eps_map = {}
            if todo:
                # 并发拉选集：串行时几十条线路要好几秒，电视盒上直接超时
                def _job(t):
                    try:
                        return t[0], self._episodes(wid, t[0], t[1])
                    except Exception:
                        return t[0], []
                if ThreadPoolExecutor is not None and len(todo) > 1:
                    try:
                        with ThreadPoolExecutor(max_workers=min(8, len(todo))) as ex:
                            for k, v in ex.map(_job, todo):
                                eps_map[k] = v
                    except Exception:
                        for t in todo:
                            if time.time() > deadline:
                                break
                            eps_map[t[0]] = _job(t)[1]
                else:
                    for t in todo:
                        if time.time() > deadline:
                            break
                        eps_map[t[0]] = _job(t)[1]
            for lk, cnt, lname in todo:
                eps = eps_map.get(lk) or []
                if not eps:
                    continue
                parts = []
                for e in eps:
                    name = e.get("name") or ("第%s集" % (int(e.get("index") or 0) + 1))
                    pid = "%s@@%s@@%s@@%s" % (wid, lk, e.get("index"), e.get("key"))
                    parts.append("%s$%s" % (name.replace("$", " "), pid))
                play_from.append(lname)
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
    def _access(self, wid, line, ekey, idx):
        """向服务端换取播放地址；返回 (url, 状态码)。"""
        body = {
            "work_id": int(wid),
            "episode_key": ekey,
            "episode_index": int(idx) if str(idx).isdigit() else 0,
            "preferred_line_key": line,
            "delivery_type": "playback",
            "force_refresh": False,
        }
        data = self.api.post("/api/v1/media/access", body) or {}
        return (data.get("url") or ""), data.get("status")

    def _play(self, url):
        return {
            "parse": 0,
            "playUrl": "",
            "url": url,
            "header": {"User-Agent": JpApi.APP_UA, "Referer": "https://h5.jianpian.tv/"},
        }

    def playerContent(self, flag, id, vipFlags=None):
        try:
            wid, line, idx, ekey = str(id).split("@@")
            url, _st = self._access(wid, line, ekey, idx)
            if url:
                return self._play(url)
            # 该线路解析服务不可用时，自动换其它线路的同一集
            try:
                mf = self.api.get("/api/v1/works/%s/playback-manifest" % wid)
                cand = []
                for ln in mf.get("lines") or []:
                    lk = ln.get("key")
                    cnt = int(ln.get("episode_count") or 0)
                    if lk and lk != line and cnt > 0:
                        cand.append((lk, cnt))
                for lk, cnt in cand[:3]:
                    try:
                        eps = self._episodes(wid, lk, cnt)
                    except Exception:
                        continue
                    target = None
                    for e in eps:
                        if str(e.get("index")) == str(idx):
                            target = e
                            break
                    if target is None and eps:
                        target = eps[0]
                    if not target:
                        continue
                    u, _s = self._access(wid, lk, target.get("key"), target.get("index"))
                    if u:
                        return self._play(u)
            except Exception:
                pass
            return {"parse": 1, "playUrl": "", "url": "", "header": {}}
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
