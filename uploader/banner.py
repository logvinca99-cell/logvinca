"""다른 스토어 상하단·배너 잡기: 이미지 주소를 정규화한 열쇠 + 그림 내용(지각 해시)으로 '같은 이미지'를 묶는다.

- 주소 열쇠(url_key): 스킴(http·https·//) 통일, 호스트 소문자, 쿼리(?type=w860 등)·# 제거, URL 디코드.
  → 같은 열쇠면 같은 이미지.
- 그림 해시(dHash 64비트): 이미지를 내려받아 9×8 회색으로 줄여 옆 칸 밝기 비교. 해밍 거리 HAM_MAX 이하면 같은 그림
  (주소·경로가 달라도, 크기가 달라도). 한 번 받은 해시는 img_hash 표에 남겨 다시 받지 않는다.
  흰 바탕 글자 그림처럼 밝기 변화가 거의 없는 그림은 해시가 0에 가까워 서로 다른 그림도 같게 나오므로(정보 적은 해시)
  그림으로는 묶지 않고 주소로만 본다.
- 원본 상세에서는 어떤 이미지든 뺄 수 있다 (내 스토어 템플릿과 같아 보여도). 스토어 템플릿 상단·하단은 올릴 때
  원본 상세에서 빼고 난 뒤에 따로 붙이므로(convert.detail_html) 빼기가 템플릿을 지우는 일은 없다.
  '내 스토어 템플릿과 같은 그림일 수 있음' 표시는 주소가 정확히 같을 때만(템플릿 HTML·올린 템플릿 이미지 주소) 알려 주기만 한다.
- 기억한 배너(clean_rule image): 상세 정리 엑셀 올리기·판매 중 상품 연결·수집 상품 넣기(원본에서 뺌)와
  등록·최신화·다시 올리기·네이버 상세 바꾸기(보낼 HTML에서만 뺌 — 원본은 그대로) 때 뺀다. 등록 중엔 새로 내려받지 않고
  이미 받아 둔 해시만 쓴다.
"""

import base64
import io
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote, urlsplit

HAM_MAX = 6          # 그림 해시 해밍 거리 이 이하면 같은 그림
EDGE_N = 3           # 상하단 자리: 위 3장·아래 3장
FETCH_THREADS = 20
FETCH_TIMEOUT = 5
SAVE_EVERY = 100      # 이만큼 받을 때마다 캐시에 저장 (중지해도 받은 것은 남음)
THUMB = "type=w100"   # 네이버(pstatic) 이미지는 작은 썸네일로 받음 — 그림 해시는 9×8로 줄여 비교하므로 정확도는 같음
MAX_BYTES = 8 * 1024 * 1024

SCHEMA = """
CREATE TABLE IF NOT EXISTS img_hash (
    key TEXT PRIMARY KEY,            -- 정규화한 주소 열쇠
    hash TEXT NOT NULL DEFAULT '',   -- dHash 16자리(64비트), 못 받았으면 ''
    w INTEGER, h INTEGER,
    fail TEXT NOT NULL DEFAULT '',
    at REAL NOT NULL
);
"""

_IMG = re.compile(r"<img\b[^>]*>", re.I)
_SRC = re.compile(r"""\bsrc\s*=\s*(["'])(.*?)\1""", re.I | re.S)
_PAD = r"(?:\s|<br\s*/?>|&nbsp;)*"


def ensure(db):
    with db.tx() as c:
        c.executescript(SCHEMA)
        have = {r[1] for r in c.execute("PRAGMA table_info(clean_rule)").fetchall()}
        if have:
            if "key" not in have:
                c.execute("ALTER TABLE clean_rule ADD COLUMN key TEXT NOT NULL DEFAULT ''")
            if "hash" not in have:
                c.execute("ALTER TABLE clean_rule ADD COLUMN hash TEXT NOT NULL DEFAULT ''")
            if "grp" not in have:   # 같이 지운 같은 그림 묶음 (주소가 달라도 한 배너로 보여 줌)
                c.execute("ALTER TABLE clean_rule ADD COLUMN grp TEXT NOT NULL DEFAULT ''")
            for r in c.execute("SELECT id, value FROM clean_rule WHERE key=''").fetchall():
                c.execute("UPDATE clean_rule SET key=? WHERE id=?", (url_key(r[1]), r[0]))


# ───────────────────────── 주소 열쇠

def _url_key_slow(s):
    try:
        p = urlsplit(s)
    except ValueError:
        return s
    if not p.netloc:
        return unquote(s.split("?")[0].split("#")[0])
    return f"{p.netloc.lower()}{unquote(p.path)}"


_SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")


def url_key(src):
    s = str(src or "").strip().replace("&amp;", "&")
    if not s:
        return ""
    if s.startswith("data:"):
        import hashlib
        return "data:" + hashlib.md5(s.encode("utf-8", "ignore")).hexdigest()
    if s.startswith("//"):
        s = "https:" + s
    # 빠른 길 (1만 상품 전체 이미지 20만 장도 금방): 보통 주소 'scheme://host/path?q' — urlsplit과 같은 결과
    m = _SCHEME.match(s)
    if not m or "\t" in s or "\n" in s or "\r" in s or "[" in s:
        return _url_key_slow(s)
    rest = s[m.end():]
    cut = len(rest)
    for ch in "/?#":
        i = rest.find(ch)
        if 0 <= i < cut:
            cut = i
    host, path = rest[:cut], rest[cut:]
    if not host:
        return _url_key_slow(s)
    for ch in "?#":
        i = path.find(ch)
        if i >= 0:
            path = path[:i]
    return host.lower() + (unquote(path) if "%" in path else path)


def img_srcs(html):
    out = []
    for t in _IMG.findall(str(html or "")):
        m = _SRC.search(t)
        if m and m.group(2).strip():
            out.append(m.group(2).strip())
    return out


def edge_srcs(html, n=EDGE_N):
    """(위 n장, 아래 n장) — 겹치지 않게 (이미지가 적으면 위에만)."""
    srcs = img_srcs(html)
    top = srcs[:n]
    bottom = srcs[max(n, len(srcs) - n):]
    return top, bottom


_MARK = "\x00"
_MARKED = re.compile(rf"<(div|p|center|span|a|figure|section)\b[^>]*>(?:{_PAD}\x00)+{_PAD}</\1>", re.I)


def remove_where(html, pred):
    """pred(src)=True인 <img>를 상세에서 뺀다 — 뺀 이미지만 들어 있던 칸(겹겹이 싼 div·p도)은 같이 빼고,
    원래부터 있던 빈 줄·빈 칸은 그대로 둔다. (새 HTML, 뺀 수)"""
    html = str(html or "")
    if _MARK in html:
        html = html.replace(_MARK, "")
    n = [0]

    def one(m):
        s = _SRC.search(m.group(0))
        if s and pred(s.group(2).strip()):
            n[0] += 1
            return _MARK
        return m.group(0)

    html = _IMG.sub(one, html)
    if n[0]:
        for _ in range(12):   # 안쪽 칸부터 바깥 칸으로 (뺀 이미지만 남은 칸 → 그 칸도 뺀 것으로)
            html, k = _MARKED.subn(_MARK, html)
            if not k:
                break
        html = html.replace(_MARK, "")
    return html, n[0]


# ───────────────────────── 그림 해시

def dhash(data):
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    w, h = im.size
    if getattr(im, "is_animated", False):
        im.seek(0)
    g = im.convert("L").resize((9, 8))
    px = list(g.getdata())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (1 if px[y * 9 + x] > px[y * 9 + x + 1] else 0)
    return f"{bits:016x}", w, h


def ham(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def informative(h):
    """그림으로 비교해도 되는 해시인가: 흰 바탕에 글자만 있는 안내 그림·단색 그림은 9×8로 줄이면 밝기 변화가 거의 없어
    해시가 '8080808080c0c0c0'처럼 줄마다 같은 모양(왼쪽 여백 한두 칸만 1)이 된다 → 서로 다른 그림도 해밍 거리 3~5로
    같게 나온다. 이런 해시(1인 비트가 너무 적거나 많음, 줄 모양이 2가지 이하)는 그림으로 묶지 않는다 (주소가 같을 때만 같음)."""
    if not h:
        return False
    try:
        v = int(h, 16)
    except ValueError:
        return False
    n = bin(v).count("1")
    if n < 14 or n > 50:
        return False
    return len({(v >> (8 * i)) & 0xFF for i in range(8)}) >= 3


def _download(src):
    s = str(src or "").strip().replace("&amp;", "&")
    if s.startswith("data:"):
        head, _, body = s.partition(",")
        return base64.b64decode(body) if ";base64" in head else unquote(body).encode("latin-1", "ignore")
    if s.startswith("//"):
        s = "https:" + s
    if os.path.isfile(s):
        with open(s, "rb") as f:
            return f.read()
    import requests
    host = (urlsplit(s).netloc or "").lower()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
               "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"}
    if "pstatic.net" in host or "naver" in host:
        headers["Referer"] = "https://smartstore.naver.com/"
    r = None
    if "pstatic.net" in host:   # 작은 썸네일 먼저 (안 되면 원래 크기)
        try:
            r = requests.get(s.split("?")[0] + "?" + THUMB, headers=headers, timeout=FETCH_TIMEOUT, stream=True)
            if r.status_code >= 400 or "image" not in (r.headers.get("Content-Type") or "image"):
                r = None
        except Exception:  # noqa: BLE001
            r = None
    if r is None:
        r = requests.get(s, headers=headers, timeout=FETCH_TIMEOUT, stream=True)
    r.raise_for_status()
    buf = io.BytesIO()
    for chunk in r.iter_content(65536):
        buf.write(chunk)
        if buf.tell() > MAX_BYTES:
            break
    return buf.getvalue()


def cached(db, keys):
    """{열쇠: 해시} — 받아 둔 것만 (못 받은 것은 빠짐)."""
    out, keys = {}, [k for k in dict.fromkeys(keys) if k]
    for i in range(0, len(keys), 500):
        ch = keys[i:i + 500]
        for r in db.q(f"SELECT key, hash FROM img_hash WHERE hash!='' AND key IN ({','.join('?' * len(ch))})", ch):
            out[r["key"]] = r["hash"]
    return out


def fetch_hashes(db, srcs, progress=None, should_stop=None):
    """주소들의 그림 해시를 받아 캐시에 넣는다 (이미 받은 것·실패한 것은 다시 받지 않음). {got, fail, cached}
    srcs 순서대로 받는다(앞에 둔 것 먼저 — 위1·아래1). SAVE_EVERY장마다 저장해 중지해도 받은 것은 남는다."""
    by_key = {}
    for s in srcs:
        k = url_key(s)
        if k and k not in by_key:
            by_key[k] = s
    done = set()
    keys = list(by_key)
    for i in range(0, len(keys), 500):
        ch = keys[i:i + 500]
        done |= {r["key"] for r in db.q(f"SELECT key FROM img_hash WHERE key IN ({','.join('?' * len(ch))})", ch)}
    todo = [(k, by_key[k]) for k in keys if k not in done]
    st = {"got": 0, "fail": 0, "cached": len(done), "total": len(keys)}
    if not todo:
        return st
    lock = threading.Lock()
    rows, unsaved = [], []

    def save():
        with lock:
            batch = list(unsaved)
            unsaved.clear()
        if batch:
            now_ = time.time()
            with db.tx() as c:
                c.executemany("INSERT OR REPLACE INTO img_hash(key, hash, w, h, fail, at) VALUES(?,?,?,?,?,?)",
                              [(k, h, w, hh, f, now_) for k, h, w, hh, f in batch])

    def one(item):
        k, s = item
        if should_stop and should_stop():
            return
        try:
            h, w, hh = dhash(_download(s))
            res = (k, h, w, hh, "")
        except Exception as e:  # noqa: BLE001 - 못 받은 그림은 주소로만 판단
            res = (k, "", None, None, str(e)[:200])
        with lock:
            rows.append(res)
            unsaved.append(res)
            st["got" if res[1] else "fail"] += 1
            n_ = len(rows)
            if progress and n_ % 10 == 0:
                progress(n_, len(todo), f"그림 비교용으로 이미지 받는 중 {n_:,}/{len(todo):,}")
        if n_ % SAVE_EVERY == 0:
            save()

    with ThreadPoolExecutor(FETCH_THREADS) as pool:
        list(pool.map(one, todo))
    save()
    return st


def edge_order(htmls):
    """상세들의 상하단 자리 이미지를 받을 순서로: 위1·아래1 먼저, 그다음 위2·아래2 …"""
    tiers = [[] for _ in range(EDGE_N)]
    for html in htmls:
        srcs = img_srcs(html)
        n = len(srcs)
        for j in range(min(EDGE_N, n)):
            tiers[j].append(srcs[j])
            if n - 1 - j > j:
                tiers[j].append(srcs[n - 1 - j])
    return [s for t in tiers for s in t]


_pre = {"lock": threading.Lock(), "q": [], "busy": False}


def prefetch_async(db, htmls):
    """넣은 직후 뒤에서 상하단 자리 그림 해시를 미리 받아 둔다 (한 번에 하나씩, 겹쳐 부르면 이어서)."""
    srcs = edge_order(list(htmls))
    if not srcs:
        return
    with _pre["lock"]:
        _pre["q"].extend(srcs)
        if _pre["busy"]:
            return
        _pre["busy"] = True

    def run():
        try:
            while True:
                with _pre["lock"]:
                    batch, _pre["q"] = _pre["q"], []
                    if not batch:
                        _pre["busy"] = False
                        return
                try:
                    fetch_hashes(db, batch)
                    refresh_rule_hashes(db)
                except Exception:  # noqa: BLE001 - 미리 받기는 실패해도 그만
                    pass
        finally:
            with _pre["lock"]:
                _pre["busy"] = False
    threading.Thread(target=run, daemon=True).start()


# ───────────────────────── 묶기

def group_keys(keys, hashes):
    """열쇠들을 같은 그림끼리 묶음 → {열쇠: 묶음 대표 열쇠}. 해시가 없는 열쇠는 혼자."""
    parent = {k: k for k in keys}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    hk = [(k, int(hashes[k], 16)) for k in keys if informative(hashes.get(k))]
    # 8칸(8비트씩)으로 나눠 한 칸이라도 같은 것끼리만 비교 (해밍 7 이하면 반드시 한 칸은 같음)
    for band in range(8):
        buckets = {}
        for k, v in hk:
            buckets.setdefault((v >> (band * 8)) & 0xFF, []).append((k, v))
        for items in buckets.values():
            if len(items) < 2 or len(items) > 400:
                if len(items) > 400:   # 너무 흔한 칸(단색 등)은 정확히 같은 해시끼리만
                    ex = {}
                    for k, v in items:
                        if v in ex:
                            union(k, ex[v])
                        else:
                            ex[v] = k
                continue
            for i in range(len(items)):
                for j in range(i + 1, len(items)):
                    if bin(items[i][1] ^ items[j][1]).count("1") <= HAM_MAX:
                        union(items[i][0], items[j][0])
    return {k: find(k) for k in keys}


# ───────────────────────── 내 스토어 템플릿 (알려 주기만)

def template_keys(db):
    """모든 스토어 템플릿 상단·하단의 이미지 주소 열쇠 (템플릿 HTML 안 이미지 + 네이버에 올린 템플릿 이미지 주소).
    알려 주기만 한다('내 스토어 템플릿과 같은 그림일 수 있음') — 고르기·빼기를 막지 않음. 그림 해시로는 판단하지 않음
    (흰 바탕 글자 그림끼리 해시가 비슷해 다른 스토어 배너를 내 템플릿으로 잘못 보던 일)."""
    keys = set()
    for s in db.q("SELECT tpl_top_html, tpl_bottom_html FROM stores"):
        for part in ("top", "bottom"):
            for src in img_srcs(s[f"tpl_{part}_html"]):
                keys.add(url_key(src))
    for r in db.q("SELECT naver_url FROM images WHERE src LIKE 'tpl:%' AND naver_url!=''"):
        keys.add(url_key(r["naver_url"]))
    keys.discard("")
    return keys


# ───────────────────────── 기억한 배너 (자동 빼기)

class Remover:
    """기억한 배너를 상세에서 빼는 함수 묶음. 주소 열쇠는 늘, 그림 해시는 캐시에 있는 것만(fetch=False면 새로 안 받음).
    원본 상세에서 빼므로 내 템플릿과 같아 보이는 그림도 뺀다 (스토어 템플릿 상단·하단은 올릴 때 뺀 뒤에 따로 붙음).
    그림 해시는 정보가 충분한 것(informative)만 쓴다 — 흰 바탕 글자 그림은 주소가 같을 때만.
    기억 규칙은 같은 그림끼리(같이 지운 묶음 grp·그림 해시) 한 배너 묶음으로 본다. track()을 부르면 넣는 동안
    배너 묶음마다 뺀 상품 수·이미지 수·자리·주소 변형을 센다 (report())."""

    def __init__(self, db, fetch=False):
        self.db = db
        self.fetch = fetch
        rs = db.q("SELECT * FROM clean_rule WHERE kind='image'")
        rs = [dict(r, key=r["key"] or url_key(r["value"])) for r in rs]
        rs = [r for r in rs if r["key"]]
        for r in rs:   # 정보 적은 해시(흰 바탕 글자 그림 등)는 그림으로 비교하지 않음 (주소 열쇠로만)
            if not informative(r["hash"]):
                r["hash"] = ""
        # 배너 묶음: 같이 지운 묶음(grp) 또는 그림 해시가 같은 규칙끼리
        keys = [r["key"] for r in rs]
        rep = group_keys(keys, {r["key"]: r["hash"] for r in rs if r["hash"]}) if keys else {}
        parent = {}

        def find(x):
            while parent.get(x, x) != x:
                x = parent[x]
            return x
        first = {}
        for r in rs:
            g = r.get("grp") or ""
            if g:
                a, b = find(rep[r["key"]]), find(first.setdefault(g, rep[r["key"]]))
                if a != b:
                    parent[max(a, b)] = min(a, b)

        def gid(k):
            return find(rep[k])
        self.key_grp = {r["key"]: gid(r["key"]) for r in rs}
        self.hash_grp = [(r["hash"], self.key_grp[r["key"]]) for r in rs if r["hash"]]
        self.groups = {}
        for r in sorted(rs, key=lambda r: r["id"]):
            g = self.groups.setdefault(self.key_grp[r["key"]], {"rule_keys": [], "value": r["value"], "hash": r["hash"]})
            g["rule_keys"].append(r["key"])
            g["hash"] = g["hash"] or r["hash"]
        self.keys = set(self.key_grp)
        self.hashes = [h for h, _ in self.hash_grp]
        self.active = bool(self.keys or self.hashes)
        self.tally = None

    def track(self):
        """이제부터 배너 묶음마다 뺀 것을 센다."""
        self.tally = {}
        return self

    def _match(self, k, h):
        g = self.key_grp.get(k)
        if g:
            return g
        if h and informative(h):
            for rh, g in self.hash_grp:
                if ham(h, rh) <= HAM_MAX:
                    return g
        return None

    def __call__(self, html):
        if not self.active or not html:
            return str(html or ""), 0
        srcs = img_srcs(html)
        if not srcs:
            return str(html), 0
        ks = {s: url_key(s) for s in srcs}
        hs = {}
        if self.hashes:
            if self.fetch:
                fetch_hashes(self.db, srcs)
            hs = cached(self.db, ks.values())
        hit = {}
        for s, k in ks.items():
            g = self._match(k, hs.get(k))
            if g:
                hit[s] = g
        if not hit:
            return str(html), 0
        out, n = remove_where(html, lambda s: s in hit)
        if n and self.tally is not None:
            self._count(srcs, ks, hit)
        return out, n

    def _count(self, srcs, ks, hit):
        last = len(srcs) - EDGE_N
        seen = set()
        for j, s in enumerate(srcs):
            g = hit.get(s)
            if not g:
                continue
            t = self.tally.get(g)
            if t is None:
                t = self.tally[g] = {"items": 0, "imgs": 0, "top": 0, "bottom": 0, "mid": 0, "urls": {}, "src": s}
            t["imgs"] += 1
            t["urls"][ks[s]] = t["urls"].get(ks[s], 0) + 1
            if g not in seen:
                seen.add(g)
                t["items"] += 1
                t["top" if j < EDGE_N else "bottom" if j >= last else "mid"] += 1

    def report(self):
        """배너 묶음마다 [{id, label, pos, items, imgs, n_urls, urls:[[열쇠, 수]], src 이 파일 주소, value 기억한 주소, rule_keys, hash}] (상품 많은 순)."""
        out = []
        for g, t in (self.tally or {}).items():
            meta = self.groups.get(g, {})
            pos = "상단" if t["top"] >= t["bottom"] and t["top"] >= t["mid"] else "하단" if t["bottom"] >= t["mid"] else "가운데"
            urls = sorted(t["urls"].items(), key=lambda x: -x[1])
            out.append({"id": g, "label": pos + (" 배너" if pos != "가운데" else " 이미지"), "pos": pos,
                        "items": t["items"], "imgs": t["imgs"], "n_urls": len(urls), "urls": [list(u) for u in urls[:20]],
                        "src": t["src"], "value": meta.get("value", ""), "rule_keys": meta.get("rule_keys", [])[:50],
                        "hash": meta.get("hash", "")})
        out.sort(key=lambda x: -x["items"])
        return out

    def strip_row(self, row):
        """row의 상세설명에서 뺀 새 row와 뺀 수 (원본 row는 안 바꿈)."""
        if not self.active or not row:
            return row, 0
        html, n = self(row.get("상세설명"))
        if not n:
            return row, 0
        return {**row, "상세설명": html}, n


def hits_brief(report):
    """작업 기록용 짧은 요약 [{label, items, imgs, n_urls}]."""
    return [{"label": x["label"], "items": x["items"], "imgs": x["imgs"], "n_urls": x["n_urls"]} for x in report or []][:20]


def hits_text(report):
    """'상단 배너 9,858개 상품 · 하단 배너 9,813개 상품'"""
    return " · ".join(f"{x['label']} {x['items']:,}개 상품" + (f"(주소 {x['n_urls']}개)" if x.get("n_urls", 1) > 1 else "")
                      for x in report or [])


def remember(db, items):
    """기억 규칙 더하기: [(대표 주소, 열쇠)] 또는 [(대표 주소, 열쇠, 묶음)] — 같이 지운 같은 그림 묶음은 묶음 값이 같음
    (다음 엑셀에서 '이미 지우기로 한 이미지' 한 묶음으로 보여 줌). 넣은 수."""
    hs = cached(db, [it[1] for it in items])
    n = 0
    now = time.time()
    with db.tx() as c:
        for it in items:
            src, k = it[0], it[1]
            g = it[2] if len(it) > 2 else ""
            k = k or url_key(src)
            if not k:
                continue
            if c.execute("SELECT 1 FROM clean_rule WHERE kind='image' AND key=?", (k,)).fetchone():
                if g:
                    c.execute("UPDATE clean_rule SET grp=? WHERE kind='image' AND key=? AND grp=''", (g, k))
                continue
            c.execute("INSERT OR IGNORE INTO clean_rule(kind, value, created_at, key, hash, grp) VALUES('image', ?, ?, ?, ?, ?)",
                      (src, now, k, hs.get(k, ""), g or ""))
            n += 1
    return n


def refresh_rule_hashes(db):
    """해시가 비어 있는 기억 규칙에 캐시 해시를 채움."""
    with db.tx() as c:
        for r in c.execute("SELECT id, key FROM clean_rule WHERE kind='image' AND hash=''").fetchall():
            h = c.execute("SELECT hash FROM img_hash WHERE key=? AND hash!=''", (r[1],)).fetchone()
            if h:
                c.execute("UPDATE clean_rule SET hash=? WHERE id=?", (h[0], r[0]))
