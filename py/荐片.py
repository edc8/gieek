# -*- coding: utf-8 -*-
# FongMi / CatVod Python Spider — 荐片
# 契约：返回 dict（不是 JSON 字符串）；优先 self.net；域名从 init(extend) 取
#
# 站型：加密 API（A256GCM 请求体 + HMAC-SHA256 签名）
# 实测 2026-12-21：https://h5.jianpian.tv 可达
#   GET  /api/v1/catalog/categories|works  明文 JSON
#   GET  /api/v1/search|/works/{id}|playback-manifest  明文
#   POST /api/v1/media/access  需加密，返回 m3u8
#
# 配置：
# {
#   "key": "py_jianpian",
#   "name": "🏆荐片[py]",
#   "type": 3,
#   "api": "./py_jianpian.py",
#   "searchable": 1,
#   "quickSearch": 1,
#   "filterable": 1,
#   "changeable": 1,
#   "ext": "{\"site\":\"https://h5.jianpian.tv\"}"
# }

from urllib.parse import quote
import base64
import hashlib
import hmac
import json
import os
import time

from base.spider import Spider

DEFAULT_HOST = "https://h5.jianpian.tv"
APP_UA = "JP-Android/1 jianpian-android/101 (Android 13; mobile)"
DEVICE_ID = "6f1c2a94-6f3e-4d2b-9a17-2f3c5d8b7e01"
CREDENTIAL = base64.urlsafe_b64encode(
    hashlib.sha256(b"jianpian-tvbox-v1").digest()
).rstrip(b"=").decode()

SORTS = [
    {"n": "最新", "v": "latest"},
    {"n": "最热", "v": "popular"},
    {"n": "评分", "v": "score"},
]
DEFAULT_CLASSES = [
    ("movie", "电影"),
    ("series", "电视剧"),
    ("anime", "动漫"),
    ("variety", "综艺"),
    ("documentary", "纪录片"),
    ("short_drama", "短剧"),
    ("sports", "体育"),
]


# -------------------- AES-256-GCM（原生优先，纯 Python 兜底） --------------------

_ExtGCM = None
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM as _C_AESGCM

    class _ExtGCMWrap(object):
        def __init__(self, key):
            self._g = _C_AESGCM(key)

        def encrypt(self, iv, plaintext, aad=None):
            return self._g.encrypt(iv, plaintext, aad)

        def decrypt(self, iv, data, aad=None):
            return self._g.decrypt(iv, data, aad)

    _ExtGCM = _ExtGCMWrap
except Exception:
    _ExtGCM = None

_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16"
)
_GF_R = 0xE1000000000000000000000000000000
_TE_CACHE = None
_GT_CACHE = {}


def _xtime(a):
    a <<= 1
    return (a ^ 0x11b) & 0xFF if a & 0x100 else a


def _gf_mult(x, y):
    r = 0
    z = y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            r ^= z
        z = (z >> 1) ^ _GF_R if z & 1 else z >> 1
    return r


def _te_tables():
    global _TE_CACHE
    if _TE_CACHE is not None:
        return _TE_CACHE
    te0 = [0] * 256
    for i in range(256):
        s = _SBOX[i]
        s2 = _xtime(s)
        s3 = s2 ^ s
        te0[i] = (s2 << 24) | (s << 16) | (s << 8) | s3

    def rot(t, n):
        return ((t >> n) | (t << (32 - n))) & 0xFFFFFFFF

    _TE_CACHE = (te0, [rot(t, 8) for t in te0], [rot(t, 16) for t in te0], [rot(t, 24) for t in te0])
    return _TE_CACHE


def _unpack_words(key, nk):
    return [int.from_bytes(key[i * 4:i * 4 + 4], "big") for i in range(nk)]


class _AES(object):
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
                t = (
                    (sb[t >> 24] << 24)
                    | (sb[(t >> 16) & 255] << 16)
                    | (sb[(t >> 8) & 255] << 8)
                    | sb[t & 255]
                )
                t ^= rcon << 24
                rcon = _xtime(rcon)
            elif nk > 6 and i % nk == 4:
                t = (
                    (sb[t >> 24] << 24)
                    | (sb[(t >> 16) & 255] << 16)
                    | (sb[(t >> 8) & 255] << 8)
                    | sb[t & 255]
                )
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
        return (
            o0.to_bytes(4, "big")
            + o1.to_bytes(4, "big")
            + o2.to_bytes(4, "big")
            + o3.to_bytes(4, "big")
        )


def _ghash_tables(h):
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
    def __init__(self, key):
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
            out[off:off + m] = (
                int.from_bytes(chunk, "big") ^ int.from_bytes(ks[:m], "big")
            ).to_bytes(m, "big")
        return bytes(out)

    def _tag(self, iv, ct, aad):
        j0 = self._j0(iv).to_bytes(16, "big")
        s = _ghash(
            self.tab,
            _pad16(aad)
            + _pad16(ct)
            + (len(aad) * 8).to_bytes(8, "big")
            + (len(ct) * 8).to_bytes(8, "big"),
        )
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


def _b64e(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _qs(d):
    pairs = []
    for k, v in d.items():
        if v is None or v == "":
            continue
        pairs.append("%s=%s" % (quote(str(k), safe=""), quote(str(v), safe="")))
    return "&".join(pairs)


# -------------------- Spider --------------------

class Spider(Spider):
    def getName(self):
        return "荐片"
    def getDependence(self):
        return []

    def init(self, extend=""):
        self.base = DEFAULT_HOST
        self._cursor = {}
        self._cat_cache = None
        self._down_until = 0.0
        ext = (extend or "").strip()
        if ext.startswith("{"):
            try:
                data = json.loads(ext)
                site = (data.get("site") or data.get("url") or data.get("host") or "").rstrip("/")
                if site:
                    self.base = site
            except Exception as e:
                self.log("extend 解析失败: %r" % (e,))
        elif ext.startswith("http"):
            self.base = ext.rstrip("/")

        # 密钥派生（与客户端一致，无需登录）
        base_key = hashlib.sha256(("jp-api-v1\x00" + DEVICE_ID).encode()).digest()
        master = hmac.new(base_key, CREDENTIAL.encode(), hashlib.sha256).digest()
        self.k_auth = hmac.new(master, b"jp-api-request-auth-v1\x01", hashlib.sha256).digest()
        self.k_body = hmac.new(master, b"jp-api-request-body-v1\x01", hashlib.sha256).digest()
        self.k_resp = hmac.new(master, b"jp-api-response-body-v1\x01", hashlib.sha256).digest()
        self.log("init: base=%s" % self.base)

    def _headers_base(self):
        return {
            "User-Agent": APP_UA,
            "Accept": "application/json, application/problem+json",
            "Accept-Language": "zh-CN",
            "X-Client-App": "jp",
            "X-Client-Platform": "android",
            "X-Client-Version": "3.49.0",
            "X-Client-Build": "1",
            "X-Device-Model": "Pixel 7",
            "X-OS-Version": "Android 13",
            "X-Adult-Content": "false",
            "Referer": self.base.rstrip("/") + "/",
        }

    def _http_raw(self, method, url, body=None, headers=None, timeout=12):
        """优先 self.net；否则 fetch；再退 urllib。返回 (status, headers_dict, body_bytes)。"""
        headers = headers or {}
        try:
            if hasattr(self, "net") and self.net is not None:
                opts = {"headers": headers, "timeout": int(timeout * 1000)}
                if body is not None:
                    opts["data"] = body
                # net.req 若存在优先拿状态与正文
                if hasattr(self.net, "req"):
                    r = self.net.req(url, opts) if method == "GET" else self.net.req(url, opts)
                    # 兼容多种返回形态
                    if isinstance(r, dict):
                        code = int(r.get("code") or r.get("status") or 0)
                        text = r.get("body") or r.get("content") or r.get("text") or b""
                        if isinstance(text, str):
                            text = text.encode("utf-8", "ignore")
                        rh = {str(k).lower(): v for k, v in (r.get("headers") or {}).items()}
                        return code, rh, text
                if method == "GET" and body is None and hasattr(self.net, "json"):
                    # 仅明文 JSON 场景
                    data = self.net.json(url, opts)
                    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                    return 200, {}, raw
        except Exception as e:
            self.log("net fail %s: %r" % (url, e))

        try:
            if hasattr(self, "fetch"):
                if method == "GET" and body is None:
                    r = self.fetch(url, headers=headers)
                else:
                    # 部分宿主 fetch 只支持 GET；失败走 urllib
                    raise RuntimeError("fetch method unsupported")
                code = int(getattr(r, "status_code", 0) or 0)
                text = getattr(r, "content", None)
                if text is None:
                    t = getattr(r, "text", "") or ""
                    text = t.encode("utf-8", "ignore") if isinstance(t, str) else b""
                rh = {}
                return code, rh, text
        except Exception as e:
            self.log("fetch fail %s: %r" % (url, e))

        import urllib.request
        import urllib.error
        import ssl

        ctx = ssl.create_default_context()
        try:
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        except Exception:
            pass
        req = urllib.request.Request(
            url, data=body if body else None, method=method, headers=headers
        )
        try:
            try:
                r = urllib.request.urlopen(req, timeout=timeout, context=ctx)
            except TypeError:
                r = urllib.request.urlopen(req, timeout=timeout)
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
        except urllib.error.HTTPError as e:
            return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()

    def _call(self, method, path, payload=None, retries=1):
        """path 含查询串；payload 非空时走 A256GCM 加密 POST。返回 dict。"""
        if time.time() < self._down_until:
            self.log("api cooldown")
            return {}
        url = self.base.rstrip("/") + path
        last_err = None
        for attempt in range(retries + 1):
            try:
                data = self._call_once(method, path, url, payload)
                self._down_until = 0.0
                return data
            except Exception as e:
                last_err = e
                self.log("call fail %s attempt=%s: %r" % (path, attempt, e))
                if attempt >= retries:
                    self._down_until = time.time() + 15
                    break
                time.sleep(0.5 * (attempt + 1))
        if last_err:
            self.log("call give up %s: %r" % (path, last_err))
        return {}

    def _call_once(self, method, path, url, payload):
        ts = str(int(time.time()))
        nonce = os.urandom(12)
        nonce_b64 = _b64e(nonce)
        body = b""
        headers = self._headers_base()
        headers["X-Device-ID"] = DEVICE_ID
        headers["X-JP-Runtime-Authorization"] = "Bearer " + CREDENTIAL
        headers["X-JP-Crypto-Version"] = "1"
        headers["X-JP-Accept-Business-Status"] = "body"
        headers["X-JP-Timestamp"] = ts
        headers["X-JP-Nonce"] = nonce_b64

        if payload is not None:
            aad = (
                "jp-api-request-v1\n%s\n%s\n%s\n%s\n%s"
                % (method, path, ts, nonce_b64, DEVICE_ID)
            ).encode()
            plain = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
            ct = AESGCM(self.k_body).encrypt(nonce, plain, aad)
            body = json.dumps(
                {"v": 1, "alg": "A256GCM", "ts": int(ts), "data": _b64e(ct)},
                separators=(",", ":"),
            ).encode()
            headers["Content-Type"] = "application/vnd.jp.encrypted+json"

        sig = hmac.new(
            self.k_auth,
            (
                "%s\n%s\n%s\n%s\n%s"
                % (method, path, ts, nonce_b64, hashlib.sha256(body).hexdigest())
            ).encode(),
            hashlib.sha256,
        ).digest()
        headers["X-JP-Signature"] = _b64e(sig)

        code, rh, data = self._http_raw(method, url, body if body else None, headers, timeout=12)
        if rh.get("x-jp-crypto-version") == "1" and data:
            env = json.loads(data.decode("utf-8"))
            if env.get("v") == 1 and env.get("alg") == "A256GCM":
                aad = (
                    "jp-api-response-v1\n%s\n%s\n%s\n%s\n%s\n%s"
                    % (method, path, code, ts, nonce_b64, DEVICE_ID)
                ).encode()
                data = AESGCM(self.k_resp).decrypt(
                    _b64d(env["nonce"]), _b64d(env["data"]), aad
                )
        try:
            return json.loads(data.decode("utf-8"))
        except Exception:
            return {}

    def _get(self, path):
        return self._call("GET", path)

    def _post(self, path, payload):
        return self._call("POST", path, payload)

    def _work_item(self, it):
        if not isinstance(it, dict):
            return None
        vid = it.get("id")
        if vid is None or str(vid) == "":
            return None
        actors = it.get("actors")
        if isinstance(actors, list):
            actor = ",".join([str(x) for x in actors if x])
        else:
            actor = ""
        return {
            "vod_id": str(vid),
            "vod_name": it.get("title") or "",
            "vod_pic": it.get("poster_url") or "",
            "vod_remarks": it.get("remarks") or "",
            "vod_year": str(it.get("year") or ""),
            "vod_area": it.get("area") or "",
            "vod_lang": it.get("language") or "",
            "vod_actor": actor,
            "vod_content": it.get("synopsis") or "",
        }

    # -------------------- 契约方法 --------------------

    def homeContent(self, filter):
        if self._cat_cache:
            return self._cat_cache
        classes = []
        filters = {}
        try:
            cats = (self._get("/api/v1/catalog/categories") or {}).get("items") or []
        except Exception:
            cats = []
        for c in cats:
            if not isinstance(c, dict):
                continue
            key = c.get("category_key") or ""
            if not key:
                continue
            classes.append({"type_id": key, "type_name": c.get("name") or key})
            groups = ((c.get("filter_schema") or {}).get("groups") or [])
            fl = []
            for g in groups:
                if not isinstance(g, dict):
                    continue
                if g.get("key") in ("language", "class"):
                    continue
                vals = [{"n": "全部", "v": ""}]
                for o in g.get("options") or []:
                    if not isinstance(o, dict):
                        continue
                    vals.append(
                        {
                            "n": str(o.get("label") or o.get("value") or ""),
                            "v": str(o.get("value") or ""),
                        }
                    )
                fl.append(
                    {
                        "key": g.get("key"),
                        "name": g.get("label") or g.get("key"),
                        "value": vals,
                    }
                )
            fl.append(
                {
                    "key": "sort",
                    "name": "排序",
                    "value": [{"n": "默认", "v": ""}] + SORTS,
                }
            )
            filters[key] = fl
        if not classes:
            classes = [{"type_id": k, "type_name": n} for k, n in DEFAULT_CLASSES]
        result = {"class": classes, "list": []}
        if filter:
            result["filters"] = filters
        if classes and filters:
            self._cat_cache = result
        return result

    def homeVideoContent(self):
        try:
            items = self._works("movie", {}, 1)
        except Exception as e:
            self.log("homeVideoContent: %r" % (e,))
            items = []
        return {"list": items}

    def _cursor_page(self, key, query, page):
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
                data = self._get("/api/v1/catalog/works?" + _qs(q)) or {}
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
        data = self._get("/api/v1/catalog/works?" + _qs(q)) or {}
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
        rows = self._cursor_page(key, query, page)
        out = []
        for x in rows:
            v = self._work_item(x)
            if v:
                out.append(v)
        return out

    def categoryContent(self, tid, pg, filter, extend):
        page = int(pg) if str(pg).isdigit() else 1
        try:
            vlist = self._works(str(tid or "movie"), extend or {}, page)
        except Exception as e:
            self.log("categoryContent: %r" % (e,))
            vlist = []
        return {
            "list": vlist,
            "page": page,
            "pagecount": page + 1 if vlist else page,
            "limit": 30,
            "total": 0,
        }

    def _episodes(self, wid, line_key, total):
        out = []
        page = 1
        while len(out) < int(total or 0) and page <= 20:
            data = self._get(
                "/api/v1/works/%s/episodes?line_key=%s&page=%d&page_size=100"
                % (wid, line_key, page)
            ) or {}
            items = data.get("items") or []
            if not items:
                break
            out.extend(items)
            if len(items) < 100:
                break
            page += 1
        return out

    def detailContent(self, ids):
        if isinstance(ids, list):
            wid = str(ids[0]) if ids else ""
        else:
            wid = str(ids or "").split(",")[0]
        if not wid:
            return {"list": []}
        d = self._get("/api/v1/works/" + wid) or {}
        if not d or d.get("status") == 404:
            return {"list": []}

        actors, directors = [], []
        for c in d.get("credits") or []:
            if not isinstance(c, dict):
                continue
            nm = c.get("name") or ""
            if not nm:
                continue
            if c.get("role") == "director":
                directors.append(nm)
            else:
                actors.append(nm)

        play_from, play_url = [], []
        try:
            mf = self._get("/api/v1/works/%s/playback-manifest" % wid) or {}
            todo = []
            for ln in mf.get("lines") or []:
                if not isinstance(ln, dict):
                    continue
                lk = ln.get("key")
                try:
                    cnt = int(ln.get("episode_count") or 0)
                except Exception:
                    cnt = 0
                if lk and cnt > 0:
                    todo.append((lk, cnt, ln.get("name") or lk))
            todo = todo[:8]
            deadline = time.time() + 6.0
            for lk, cnt, lname in todo:
                if time.time() > deadline:
                    break
                try:
                    eps = self._episodes(wid, lk, cnt)
                except Exception:
                    eps = []
                if not eps:
                    continue
                parts = []
                for e in eps:
                    if not isinstance(e, dict):
                        continue
                    try:
                        idx = int(e.get("index") or 0)
                    except Exception:
                        idx = 0
                    name = e.get("name") or ("第%s集" % (idx + 1))
                    name = str(name).replace("#", "＃").replace("$", "＄")
                    pid = "%s@@%s@@%s@@%s" % (wid, lk, e.get("index"), e.get("key"))
                    parts.append("%s$%s" % (name, pid))
                if parts:
                    play_from.append(str(lname).replace("#", "＃").replace("$", "＄"))
                    play_url.append("#".join(parts))
        except Exception as e:
            self.log("detail play build: %r" % (e,))

        item = {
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
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }
        return {"list": [item]}

    def searchContent(self, key, quick, pg="1"):
        page = int(pg) if str(pg).isdigit() else 1
        try:
            data = self._get(
                "/api/v1/search?" + _qs({"q": key, "page": page, "page_size": 20})
            ) or {}
            vlist = []
            for x in data.get("items") or []:
                v = self._work_item(x)
                if v:
                    vlist.append(v)
        except Exception as e:
            self.log("searchContent: %r" % (e,))
            vlist = []
        return {
            "list": vlist,
            "page": page,
            "pagecount": page + 1 if vlist else page,
            "limit": 20,
            "total": 0,
        }

    def _access(self, wid, line, ekey, idx):
        body = {
            "work_id": int(wid),
            "episode_key": ekey,
            "episode_index": int(idx) if str(idx).isdigit() else 0,
            "preferred_line_key": line,
            "delivery_type": "playback",
            "force_refresh": False,
        }
        data = self._post("/api/v1/media/access", body) or {}
        return data.get("url") or ""

    def playerContent(self, flag, id, vipFlags):
        try:
            parts = str(id).split("@@")
            if len(parts) < 4:
                return {"parse": 1, "url": "", "header": {}}
            wid, line, idx, ekey = parts[0], parts[1], parts[2], parts[3]
            url = self._access(wid, line, ekey, idx)
            if not url:
                # 换线重试同一集
                mf = self._get("/api/v1/works/%s/playback-manifest" % wid) or {}
                for ln in (mf.get("lines") or [])[:4]:
                    if not isinstance(ln, dict):
                        continue
                    lk = ln.get("key")
                    if not lk or lk == line:
                        continue
                    try:
                        cnt = int(ln.get("episode_count") or 0)
                    except Exception:
                        cnt = 0
                    if cnt <= 0:
                        continue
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
                    url = self._access(wid, lk, target.get("key"), target.get("index"))
                    if url:
                        break
            if url:
                return {
                    "parse": 0,
                    "url": url,
                    "header": {
                        "User-Agent": APP_UA,
                        "Referer": self.base.rstrip("/") + "/",
                    },
                }
        except Exception as e:
            self.log("playerContent: %r" % (e,))
        return {"parse": 1, "url": "", "header": {}}

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return ".m3u8" in u or ".mp4" in u or ".flv" in u

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass
