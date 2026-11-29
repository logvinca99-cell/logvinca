"""상세 동영상 열림 확인: 수집처 서버에서 지워졌거나 막힌(403·404·410·S3 AccessDenied) 동영상만 올릴 때 뺀다.

- 확인 결과는 video_check 표에 주소별로 기억한다 (ok 열림 · dead 막힘 · unknown 모름).
- 막힘으로 판정하는 것은 403·404·410, 또는 본문이 S3 AccessDenied 일 때뿐. 시간 초과·연결 오류·5xx·그 밖은 모름 → 동영상은 그대로 둔다.
- 막힘 기록이 7일 안이면 바로 빼고, 7일이 지났으면 한 번 다시 확인해서 열리면 살린다.
- 네이버에 올라간 동영상(pstatic·naver)은 확인하지 않는다.
- 넣은 직후(수집 상품 넣기·이름 완성 상품 넣기·상세 정리) 뒤에서 미리 확인해 두므로 등록할 때는 거의 기다리지 않는다.
"""

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, urlunsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS video_check (
    key TEXT PRIMARY KEY,
    url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'unknown',
    code INTEGER NOT NULL DEFAULT 0,
    checked_at REAL NOT NULL DEFAULT 0
);
"""

TIMEOUT = 5
WORKERS = 16
DEAD_TTL = 7 * 86400       # 막힘: 7일 지나면 한 번 다시 확인
OK_TTL = 30 * 86400        # 열림: 30일 지나면 다시 확인
UNKNOWN_TTL = 86400        # 모름: 하루 지나면 다시 확인
DEAD_CODES = (403, 404, 410)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"

VIDEO_RE = re.compile(r"<video\b.*?(?:</video\s*>|/>)", re.I | re.S)
_SRC = re.compile(r"""\bsrc\s*=\s*(["']?)([^"'\s>]+)\1""", re.I)
_PAD = r"(?:\s|<br\s*/?>|&nbsp;)*"
_EMPTY = re.compile(rf"<(div|p|center|span)\b[^>]*>{_PAD}</\1>", re.I)
_WRAP = re.compile(rf"<(div|p|center|span)\b[^>]*>{_PAD}(<video\b.*?(?:</video\s*>|/>)){_PAD}</\1>", re.I | re.S)

_now = time.time   # 시험에서 시간을 옮길 수 있게
_local = threading.local()


def _session():
    """스레드마다 연결을 이어 씀 (같은 서버에 수천 번 물을 때 빠르게)."""
    import requests
    s = getattr(_local, "s", None)
    if s is None:
        s = _local.s = requests.Session()
    return s


def ensure(db):
    with db.tx() as c:
        c.executescript(SCHEMA)


def norm(url):
    """주소 열쇠: 앞뒤 공백·&amp;·// 앞머리·호스트 대소문자·# 뒤를 정리."""
    s = str(url or "").strip().replace("&amp;", "&")
    if s.startswith("//"):
        s = "https:" + s
    try:
        p = urlsplit(s)
    except ValueError:
        return s
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path, p.query, ""))


def is_external(url):
    """확인할 동영상: https/http 바깥 주소 (네이버에 올라간 pstatic·naver 는 뺌)."""
    k = norm(url)
    if not k.startswith(("http://", "https://")):
        return False
    host = urlsplit(k).netloc.split(":")[0]
    return not ("pstatic" in host or "naver" in host)


def video_srcs(tag):
    """<video> 하나 안의 주소들 (video src + <source src>)."""
    return [m.group(2) for m in _SRC.finditer(tag)]


def urls_in(html):
    """상세 HTML 안 확인할 동영상 주소 (겹침 없이, http:// 는 어차피 빠지므로 뺌)."""
    out = []
    for m in VIDEO_RE.finditer(str(html or "")):
        for u in video_srcs(m.group(0)):
            k = norm(u)
            if is_external(k) and k.startswith("https://") and k not in out:
                out.append(k)
    return out


def check(url):
    """(status, code): HEAD → (안 되면) GET Range 0-0. 막힘은 403·404·410·AccessDenied 본문뿐."""
    import requests
    k = norm(url)
    headers = {"User-Agent": UA, "Accept": "*/*"}
    try:
        r = _session().head(k, headers=headers, timeout=TIMEOUT, allow_redirects=True)
        code = r.status_code
        r.close()
        if 200 <= code < 400:
            return "ok", code
        if code in DEAD_CODES:
            return "dead", code
    except requests.Timeout:
        return "unknown", 0
    except Exception:  # noqa: BLE001 - 연결 오류 → GET 으로 한 번 더
        code = 0
    try:
        r = _session().get(k, headers={**headers, "Range": "bytes=0-0"}, timeout=TIMEOUT, stream=True, allow_redirects=True)
        code = r.status_code
        head = b""
        try:
            for chunk in r.iter_content(2048):
                head += chunk
                if len(head) >= 2048:
                    break
        except Exception:  # noqa: BLE001
            pass
        r.close()
        if b"<Code>AccessDenied</Code>" in head or b"AccessDenied" in head[:600] and b"<Error>" in head[:600]:
            return "dead", code or 403
        if code in DEAD_CODES:
            return "dead", code
        if 200 <= code < 400:
            return "ok", code
        return "unknown", code
    except Exception:  # noqa: BLE001 - 시간 초과·연결 오류 → 모름 (동영상은 그대로)
        return "unknown", code


def lookup(db, keys):
    """{key: {status, code, checked_at}} — 저장된 것만."""
    keys = list(dict.fromkeys(keys))
    out = {}
    for i in range(0, len(keys), 500):
        part = keys[i:i + 500]
        for r in db.q(f"SELECT key, status, code, checked_at FROM video_check WHERE key IN ({','.join('?' * len(part))})", part):
            out[r["key"]] = dict(r)
    return out


def _stale(rec, now):
    if not rec:
        return True
    ttl = {"dead": DEAD_TTL, "ok": OK_TTL}.get(rec["status"], UNKNOWN_TTL)
    return now - (rec["checked_at"] or 0) >= ttl


def ensure_checked(db, urls, force=False, progress=None, should_stop=None, checker=None):
    """확인 안 했거나 기한이 지난 주소만 확인해서 저장. 확인한 수를 돌려준다."""
    keys = [k for k in dict.fromkeys(norm(u) for u in urls) if is_external(k)]
    if not keys:
        return 0
    now = _now()
    have = lookup(db, keys)
    todo = [k for k in keys if force or _stale(have.get(k), now)]
    if not todo:
        return 0
    checker = checker or check
    done = [0]
    lock = threading.Lock()
    pending = []

    def save():
        with lock:
            rows, pending[:] = list(pending), []
        if rows:
            with db.tx() as c:
                c.executemany("""INSERT INTO video_check(key, url, status, code, checked_at) VALUES(?,?,?,?,?)
                    ON CONFLICT(key) DO UPDATE SET status=excluded.status, code=excluded.code, checked_at=excluded.checked_at""", rows)

    def one(k):
        if should_stop and should_stop():
            return
        st, code = checker(k)
        with lock:
            pending.append((k, k, st, int(code or 0), _now()))
            done[0] += 1
            n, flush = done[0], len(pending) >= 200
        if flush:
            save()
        if progress and (n % 20 == 0 or n == len(todo)):
            progress(n, len(todo), f"동영상 {n:,}/{len(todo):,}개 확인")

    with ThreadPoolExecutor(min(WORKERS, len(todo))) as pool:
        list(pool.map(one, todo))
    save()
    return done[0]


def enabled(cfg):
    return bool(cfg.get("video_check", True)) and cfg.get("detail_video") != "remove"


def strip_html(db, html, cfg, check=True):
    """막힌 동영상(과 그것만 감싸던 칸)을 뺀 HTML, 뺀 수. check=False 면 저장된 기록만 봄 (미리보기)."""
    html = str(html or "")
    if not enabled(cfg) or "<video" not in html.lower():
        return html, 0
    urls = urls_in(html)
    if not urls:
        return html, 0
    if check:
        try:
            ensure_checked(db, urls)
        except Exception:  # noqa: BLE001 - 확인 실패 → 기록만으로 판단 (모르면 그대로)
            pass
    recs = lookup(db, urls)

    def dead(tag):
        ext = [norm(u) for u in video_srcs(tag) if is_external(u) and norm(u).startswith("https://")]
        return bool(ext) and all((recs.get(k) or {}).get("status") == "dead" for k in ext)

    n = [0]

    def wrap(m):
        if dead(m.group(2)):
            n[0] += 1
            return ""
        return m.group(0)

    def one(m):
        if dead(m.group(0)):
            n[0] += 1
            return ""
        return m.group(0)

    html = _WRAP.sub(wrap, html)
    html = VIDEO_RE.sub(one, html)
    if n[0]:
        for _ in range(3):
            html, k = _EMPTY.subn("", html)
            if not k:
                break
    return html, n[0]


def strip_row(db, row, cfg, check=True):
    """row의 상세설명에서 막힌 동영상을 뺀 새 row와 뺀 수 (원본 row는 안 바꿈)."""
    if not row:
        return row, 0
    html, n = strip_html(db, row.get("상세설명"), cfg, check)
    return ({**row, "상세설명": html}, n) if n else (row, 0)


_pre = {"lock": threading.Lock(), "q": [], "busy": False, "runs": 0}


def prefetch_async(db, htmls, cfg=None):
    """넣은 직후 뒤에서 동영상 열림을 미리 확인 (한 번에 하나씩, 겹쳐 부르면 이어서 — 같은 일을 두 번 돌리지 않음)."""
    from . import config
    if not enabled(cfg if cfg is not None else config.load()):
        return False
    urls = []
    seen = set()
    for h in htmls:
        for k in urls_in(h):
            if k not in seen:
                seen.add(k)
                urls.append(k)
    if not urls:
        return False
    with _pre["lock"]:
        _pre["q"].extend(urls)
        if _pre["busy"]:
            return True
        _pre["busy"] = True

    def run():
        try:
            while True:
                with _pre["lock"]:
                    batch, _pre["q"] = list(dict.fromkeys(_pre["q"])), []
                    if not batch:
                        _pre["busy"] = False
                        return
                    _pre["runs"] += 1
                try:
                    ensure_checked(db, batch)
                except Exception:  # noqa: BLE001 - 미리 확인은 실패해도 그만 (올릴 때 다시)
                    pass
        finally:
            with _pre["lock"]:
                _pre["busy"] = False
    threading.Thread(target=run, daemon=True).start()
    return True


def busy():
    return _pre["busy"]


def day_of(url):
    """주소 경로 첫 칸의 날짜 — 언제 수집한 동영상인지 묶어 보기.
    /2025041570687591/files/… → 2025-04-15 (앞 8자리), /ver-250524/taobao/… → 2025-05-24, 그 밖은 ''."""
    seg = urlsplit(norm(url)).path.lstrip("/").split("/", 1)[0]
    m = re.fullmatch(r"((?:19|20)\d{2})(\d{2})(\d{2})\d*", seg)
    if not m:
        v = re.fullmatch(r"ver-(\d{2})(\d{2})(\d{2})", seg, re.I)
        m = v and re.match(r"(\d{4})(\d{2})(\d{2})", "20" + "".join(v.groups()))
    if not m:
        return ""
    y, mo, d = m.groups()
    return f"{y}-{mo}-{d}" if 1 <= int(mo) <= 12 and 1 <= int(d) <= 31 else ""


def stats(db, urls):
    """주소들의 열림·막힘·모름·확인 전 수와 막힌 것의 날짜별 수."""
    keys = [k for k in dict.fromkeys(norm(u) for u in urls) if is_external(k)]
    recs = lookup(db, keys)
    out = {"total": len(keys), "ok": 0, "dead": 0, "unknown": 0, "unchecked": 0, "dead_days": {}, "busy": busy(), "last": 0}
    for k in keys:
        r = recs.get(k)
        if not r:
            out["unchecked"] += 1
            continue
        out[r["status"] if r["status"] in ("ok", "dead") else "unknown"] += 1
        out["last"] = max(out["last"], r["checked_at"] or 0)
        if r["status"] == "dead":
            d = day_of(k) or "날짜 모름"
            out["dead_days"][d] = out["dead_days"].get(d, 0) + 1
    out["dead_days"] = sorted(out["dead_days"].items(), key=lambda x: x[0], reverse=True)
    return out
