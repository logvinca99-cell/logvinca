"""스토어별 네이버 API 사용량·시간당 한도 멈춤.

- 네이버로 가는 요청마다 (스토어, 종류, 결과)를 시간 단위로 센다 (api_usage, 7일 보관).
  종류: 등록 · 지우기 · 이미지 · 상품 목록(네이버 상태 확인·연결 확인) · 반영(읽기·고치기 — 가격·상품명·상세·정보) · 기타 · 토큰.
- 한도(429 GW.QUOTA_LIMIT)에 걸리면 그 스토어는 한도가 풀릴 때까지(기본 60분) 어떤 요청도 보내지 않는다 (QuotaPaused).
  다른 스토어는 그대로. 풀리면 엔진이 그때 남은 그 스토어 작업을 한 번 이어서 한다 (설정 quota_auto_resume).
"""

import hashlib
import json
import threading
import time

PAUSE_SEC = 3600            # 한도에 걸리면 이만큼 그 스토어로 보내지 않음
KEEP_DAYS = 7
KINDS = ("등록", "지우기", "이미지", "상품 목록", "반영", "기타", "토큰")

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_usage (
    store_id INTEGER NOT NULL,
    hour INTEGER NOT NULL,          -- 시각(초) // 3600
    kind TEXT NOT NULL,
    n INTEGER NOT NULL DEFAULT 0,   -- 보낸 요청 수
    quota INTEGER NOT NULL DEFAULT 0,   -- 그중 한도 거절(429 QUOTA)
    PRIMARY KEY (store_id, hour, kind)
);
-- 토큰 발급 요청 기록 (비밀 값 없음: 주소·쿼리 유무·Content-Type·본문 항목 이름·결과·네이버 한도 머리글만)
CREATE TABLE IF NOT EXISTS token_log (
    id INTEGER PRIMARY KEY,
    store_id INTEGER,
    at REAL NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    has_query INTEGER NOT NULL DEFAULT 0,
    content_type TEXT NOT NULL DEFAULT '',
    body_keys TEXT NOT NULL DEFAULT '',       -- 본문 항목 이름 (쉼표)
    grant_type TEXT NOT NULL DEFAULT '',
    type TEXT NOT NULL DEFAULT '',
    has_account_id INTEGER NOT NULL DEFAULT 0,
    sign_ok INTEGER NOT NULL DEFAULT 0,       -- client_secret_sign이 bcrypt 해시의 base64 모양
    ts_ok INTEGER NOT NULL DEFAULT 0,         -- timestamp가 밀리초 (13자리, 지금 시각 근처)
    why TEXT NOT NULL DEFAULT '',             -- 왜 발급했나: 처음 · 만료 · 401 · 점검
    status INTEGER,
    quota_period TEXT NOT NULL DEFAULT '',
    quota_limit TEXT NOT NULL DEFAULT '',
    quota_remaining TEXT NOT NULL DEFAULT '',
    error_code TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS token_log_store ON token_log(store_id, at);
-- 앱(애플리케이션 ID)마다 하나 쓰는 토큰 (껐다 켜도 유효 시간 안이면 다시 씀 — 화면·기록에는 절대 안 보임)
CREATE TABLE IF NOT EXISTS token_cache (
    client_key TEXT PRIMARY KEY,   -- 애플리케이션 ID의 sha256
    token TEXT NOT NULL,
    until REAL NOT NULL
);
"""

_db = None
_lock = threading.Lock()
_quota = {}          # 스토어 번호 → 한도가 풀리는 시각
_paused = set()      # '이 스토어 자동 작업 멈춤'을 켠 스토어
_limited = {}        # 네이버가 앱을 시간당 몇 회로 묶은 스토어 → 마지막 한도 정보 {at, period, limit, …}
_last = {}           # 스토어 → 마지막 429 때 네이버 한도 머리글 {at, status, code, period, limit, remaining, headers, where}


class QuotaPaused(Exception):
    """이 스토어는 시간당 한도에 걸려 잠시 멈춤 (요청을 보내지 않음)."""

    def __init__(self, store_id, until):
        self.store_id, self.until = store_id, until
        if limited(store_id):
            msg = (f"네이버가 이 앱을 시간당 {limit_text(store_id)}로 제한 중 — {hm(until)}까지 보내지 않고, 자동으로 다시 하지 않음 "
                   f"(스토어 카드의 안내 확인 후 직접 다시)")
        else:
            msg = (f"이 스토어 API 애플리케이션의 시간당 요청 한도를 다 씀 — {hm(until)} 이후 자동으로 이어서 "
                   f"(그때까지 이 스토어로는 네이버에 요청을 보내지 않음)")
        super().__init__(msg)


PAUSE_MSG = "자동 작업 멈춤(스토어 설정)"


class StorePaused(QuotaPaused):
    """스토어 카드에서 '이 스토어 자동 작업 멈춤'을 켬 → 이 스토어로는 아무 요청도 보내지 않음 (남은 건은 대기)."""

    def __init__(self, store_id):
        self.store_id, self.until = store_id, None
        Exception.__init__(self, PAUSE_MSG + " — 스토어 카드에서 멈춤을 끄면 다시 보냄")


def pause_text(e):
    """QuotaPaused·StorePaused를 짧은 말로 (멈춘 까닭 + 언제)."""
    if isinstance(e, StorePaused):
        return PAUSE_MSG
    if limited(getattr(e, "store_id", None)):
        return f"시간당 한도 — 네이버가 이 앱을 시간당 {limit_text(e.store_id)}로 제한 중 (자동으로 다시 안 함)"
    return f"시간당 한도 — {hm(getattr(e, 'until', None))} 이후 다시"


def hm(ts):
    return time.strftime("%H:%M", time.localtime(ts or 0))


def ensure(db):
    global _db
    _db = db
    with db.tx() as c:
        c.executescript(SCHEMA)
        c.execute("DELETE FROM api_usage WHERE hour < ?", (int(time.time() // 3600) - KEEP_DAYS * 24,))
        c.execute("DELETE FROM token_log WHERE at < ?", (time.time() - 30 * 86400,))
    try:
        for r in db.q("SELECT id, quota_until FROM stores WHERE quota_until IS NOT NULL"):
            if r["quota_until"] and r["quota_until"] > time.time():
                _quota[r["id"]] = r["quota_until"]
    except Exception:  # noqa: BLE001 - 칸이 아직 없을 때
        pass
    try:
        for r in db.q("SELECT id, auto_paused, token_limited, nv_quota FROM stores"):
            if r["auto_paused"]:
                _paused.add(r["id"])
            info = {}
            try:
                info = json.loads(r["nv_quota"] or "{}")
            except ValueError:
                pass
            if info:
                _last[r["id"]] = info
            if r["token_limited"]:
                _limited[r["id"]] = info or {"at": r["token_limited"]}
    except Exception:  # noqa: BLE001 - 칸이 아직 없을 때
        pass


def kind_of(method, path):
    m, p = (method or "").upper(), path or ""
    if "/oauth2/token" in p:
        return "토큰"
    if "/product-images/upload" in p:
        return "이미지"
    if p.startswith("/v2/products") and m == "POST":
        return "등록"
    if "/origin-products/" in p and m == "DELETE":
        return "지우기"
    if "/products/search" in p:
        return "상품 목록"
    if "/origin-products/" in p:
        return "반영"
    return "기타"


def until(store_id):
    """한도가 풀리는 시각 (안 걸렸으면 None)."""
    u = _quota.get(store_id)
    if u and u > time.time():
        return u
    return None


def check(store_id, allow_paused=False):
    """보내기 전: 한도로 멈춘 스토어면 QuotaPaused, '자동 작업 멈춤'을 켠 스토어면 StorePaused (점검처럼 직접 누른 것은 allow_paused)."""
    if store_id is None:
        return
    if not allow_paused and store_id in _paused:
        raise StorePaused(store_id)
    u = until(store_id)
    if u:
        raise QuotaPaused(store_id, u)


# ── 스토어별 '자동 작업 멈춤' (스토어 카드·수정 창)

def auto_paused(store_id):
    return store_id is not None and int(store_id) in _paused


def set_auto_paused(store_id, on):
    sid = int(store_id)
    with _lock:
        (_paused.add if on else _paused.discard)(sid)
    if _db is not None:
        _db.x("UPDATE stores SET auto_paused=? WHERE id=?", (1 if on else 0, sid))


def blocked(store_id):
    """이 스토어로 지금 보내면 안 되는 까닭 (짧은 말) 또는 ''."""
    if auto_paused(store_id):
        return PAUSE_MSG
    u = until(store_id)
    if u:
        return f"시간당 한도 — {hm(u)}까지"
    return ""


# ── 네이버 한도 머리글 (429 때): gncp-gw-quota-period · limit · remaining 등

TOKEN_LIMIT_MAX = 10   # 시간당 이만큼 이하로 묶였으면 '앱 제한'(토큰 발급 규격 제한일 가능성)으로 봄


def gw_headers(headers):
    """응답 머리글 중 gncp-gw-* 만 (소문자 이름)."""
    out = {}
    for k, v in (headers or {}).items():
        if str(k).lower().startswith("gncp-gw-"):
            out[str(k).lower()] = str(v)[:200]
    return out


def note_429(store_id, headers, code="", where="API", status=429):
    """429를 받으면: 네이버 한도 머리글·오류 코드를 스토어별 마지막 값으로 남기고(DB에도),
    시간 단위(HOURS)로 묶였거나 시간당 10회 이하로 묶였으면 그 스토어를 '앱 제한'(token_limited)으로 표시. → 남긴 정보"""
    gw = gw_headers(headers)
    period = gw.get("gncp-gw-quota-period", "")
    lim = gw.get("gncp-gw-quota-limit", "")
    info = {"at": time.time(), "status": status, "code": str(code or "")[:80], "where": where, "period": period,
            "limit": lim, "remaining": gw.get("gncp-gw-quota-remaining", ""), "headers": gw}
    try:
        small = int(lim) <= TOKEN_LIMIT_MAX
    except (TypeError, ValueError):
        small = False
    quota = "QUOTA" in info["code"].upper() or bool(period)
    hit = quota and (period.upper() == "HOURS" or small)
    if store_id is None:
        return info
    sid = int(store_id)
    with _lock:
        _last[sid] = info
        if hit:
            _limited[sid] = info
    if _db is not None:
        try:
            if hit:
                _db.x("UPDATE stores SET nv_quota=?, token_limited=? WHERE id=?", (json.dumps(info, ensure_ascii=False), info["at"], sid))
            else:
                _db.x("UPDATE stores SET nv_quota=? WHERE id=?", (json.dumps(info, ensure_ascii=False), sid))
        except Exception:  # noqa: BLE001
            pass
    return info


def limited(store_id):
    """네이버가 이 앱을 시간당 몇 회로 묶었다고 본 스토어면 그때 한도 정보, 아니면 None."""
    if store_id is None:
        return None
    return _limited.get(int(store_id))


def limit_text(store_id):
    info = _limited.get(int(store_id)) if store_id is not None else None
    lim = (info or {}).get("limit") or ""
    return f"{lim}회" if str(lim).isdigit() else "몇 회"


def clear_limited(store_id):
    sid = int(store_id)
    with _lock:
        _limited.pop(sid, None)
    if _db is not None:
        _db.x("UPDATE stores SET token_limited=NULL WHERE id=?", (sid,))


def last_429(store_id):
    return _last.get(int(store_id)) if store_id is not None else None


def quota_view(store_id):
    """스토어 카드용: 마지막 429 한도 정보 + 앱 제한 여부 + 자동 작업 멈춤."""
    return {"last": last_429(store_id), "limited": bool(limited(store_id)), "auto_paused": auto_paused(store_id)}


# ── 앱 토큰: 애플리케이션 ID마다 하나를 여러 작업이 같이 씀 (껐다 켜도 유효 시간 안이면 그대로)

def client_key(client_id):
    return hashlib.sha256(str(client_id).encode()).hexdigest()


def token_load(client_id):
    """저장해 둔 (토큰, 유효 시각) 또는 None."""
    if _db is None:
        return None
    try:
        r = _db.one("SELECT token, until FROM token_cache WHERE client_key=?", (client_key(client_id),))
    except Exception:  # noqa: BLE001
        return None
    return (r["token"], r["until"]) if r else None


def token_save(client_id, token, until_ts):
    if _db is None:
        return
    try:
        _db.x("INSERT OR REPLACE INTO token_cache(client_key, token, until) VALUES(?,?,?)", (client_key(client_id), token, until_ts))
    except Exception:  # noqa: BLE001
        pass


def token_drop(client_id):
    if _db is None:
        return
    try:
        _db.x("DELETE FROM token_cache WHERE client_key=?", (client_key(client_id),))
    except Exception:  # noqa: BLE001
        pass


def token_log_add(store_id, audit, status=None, headers=None, code="", why=""):
    """토큰 발급 요청 하나를 남김 (비밀 값 없이). audit: naver.audit_token_request 결과."""
    gw = gw_headers(headers)
    row = (store_id, time.time(), audit.get("url", ""), int(bool(audit.get("has_query"))), audit.get("content_type", ""),
           ",".join(audit.get("body_keys") or []), audit.get("grant_type", ""), audit.get("type", ""),
           int(bool(audit.get("has_account_id"))), int(bool(audit.get("sign_ok"))), int(bool(audit.get("ts_ok"))), why,
           status, gw.get("gncp-gw-quota-period", ""), gw.get("gncp-gw-quota-limit", ""), gw.get("gncp-gw-quota-remaining", ""),
           str(code or "")[:80])
    if _db is None:
        return
    try:
        _db.x("""INSERT INTO token_log(store_id, at, url, has_query, content_type, body_keys, grant_type, type, has_account_id,
            sign_ok, ts_ok, why, status, quota_period, quota_limit, quota_remaining, error_code)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", row)
    except Exception:  # noqa: BLE001 - 기록 실패는 무시
        pass


def token_log_rows(db, store_id, n=20):
    return db.q("SELECT * FROM token_log WHERE store_id=? ORDER BY at DESC, id DESC LIMIT ?", (int(store_id), int(n)))


def hit_quota(store_id, sec=PAUSE_SEC):
    """한도에 걸림 → 그 스토어 멈춤 (DB에도 남김 — 껐다 켜도 이어서)."""
    if store_id is None:
        return None
    u = time.time() + sec
    with _lock:
        _quota[store_id] = max(_quota.get(store_id) or 0, u)
        u = _quota[store_id]
    if _db is not None:
        try:
            _db.x("UPDATE stores SET quota_until=? WHERE id=?", (u, store_id))
        except Exception:  # noqa: BLE001
            pass
    return u


def clear(store_id):
    with _lock:
        _quota.pop(store_id, None)
    if _db is not None:
        try:
            _db.x("UPDATE stores SET quota_until=NULL WHERE id=?", (store_id,))
        except Exception:  # noqa: BLE001
            pass


# ── 초당 속도 (내리기 여러 개를 함께 보낼 때): 스토어마다 초당 rps개 간격으로 보내고,
#    네이버가 '잠시 거절'(초당 한도 429 — 시간당 한도 QUOTA_LIMIT 말고)하면 그 스토어 속도를 반으로 (최소 초당 1개),
#    거절된 속도의 85%를 넘지 않게 기억해 두고 거절 없이 10건 보낼 때마다 0.5씩 그 선까지 되돌림
#    (거절 없이 300건 더 가면 선도 0.5씩 올려 다시 시험).
_pace = {}
_pace_lock = threading.Lock()


def _new(rps):
    return {"rps": rps, "next": 0.0, "ok": 0, "slow": 0, "max": rps, "ceil": rps, "calm": 0}


def pace_wait(store_id, rps):
    """보내기 전 차례 기다리기 (그 스토어 간격 유지). 지금 속도(초당)를 돌려줌."""
    rps = max(0.5, float(rps or 1))
    with _pace_lock:
        st = _pace.setdefault(store_id, _new(rps))
        if st["max"] != rps:   # 설정을 바꿈
            st.update(max=rps, ceil=min(st["ceil"], rps) if st["slow"] else rps, rps=min(st["rps"], rps) if st["slow"] else rps)
        now = time.time()
        at = max(now, st["next"])
        st["next"] = at + 1.0 / st["rps"]
        cur = st["rps"]
    if at > now:
        time.sleep(at - now)
    return cur


def pace_gate(store_id):
    """다시 보내기(잠시 거절 뒤) 전에도 그 스토어 간격을 지킴 — 속도를 맞추는 중인 스토어만 (아니면 바로)."""
    with _pace_lock:
        st = _pace.get(store_id)
        if not st:
            return
        now = time.time()
        at = max(now, st["next"])
        st["next"] = at + 1.0 / st["rps"]
    if at > now:
        time.sleep(at - now)


def pace_ok(store_id):
    with _pace_lock:
        st = _pace.get(store_id)
        if not st:
            return
        st["ok"] += 1
        st["calm"] += 1
        if st["calm"] >= 300 and st["ceil"] < st["max"]:
            st["ceil"], st["calm"] = min(st["max"], st["ceil"] + 0.5), 0
        if st["ok"] >= 10 and st["rps"] < st["ceil"]:
            st["rps"], st["ok"] = min(st["ceil"], st["rps"] + 0.5), 0


def pace_slow(store_id):
    """초당 한도로 잠시 거절됨 → 그 스토어 속도 반으로 (최소 초당 1개), 거절된 속도의 85%를 되돌릴 선으로."""
    if store_id is None:
        return None
    with _pace_lock:
        st = _pace.setdefault(store_id, _new(1.0))
        if time.time() - st.get("slow_at", 0) > 3.0:   # 함께 보낸 여러 건·그 다시 보내기가 거절돼도 한 번만 낮춤
            st["ceil"] = max(1.0, min(st["ceil"], st["rps"] * 0.85))
            st["rps"] = max(1.0, st["rps"] / 2)
            st["slow_at"] = time.time()
        st["ok"] = st["calm"] = 0
        st["slow"] += 1
        st["next"] = max(st["next"], time.time() + 1.0)
        return st["rps"]


def pace_info(store_id):
    with _pace_lock:
        st = _pace.get(store_id)
        return dict(st) if st else None


def pace_reset(store_id=None):
    with _pace_lock:
        if store_id is None:
            _pace.clear()
        else:
            _pace.pop(store_id, None)


def record(store_id, kind, status=200):
    """요청 하나를 센다 (보낸 뒤)."""
    if store_id is None or _db is None:
        return
    q = 1 if status == 429 else 0
    try:
        _db.x("""INSERT INTO api_usage(store_id, hour, kind, n, quota) VALUES(?,?,?,1,?)
            ON CONFLICT(store_id, hour, kind) DO UPDATE SET n=n+1, quota=quota+excluded.quota""",
              (int(store_id), int(time.time() // 3600), kind, q))
    except Exception:  # noqa: BLE001 - 세기 실패는 무시
        pass


def recent(db, store_id=None, hours=1):
    """최근 hours시간(지금 시간대 포함 — 1이면 지금과 바로 앞 시간대 중 60분 안쪽이 아니라, 지금 시간대와 앞 시간대 합)
    → {store_id: {"total", "quota", "by": {종류: n}}}. 토큰은 total에서 뺌(따로 by에만)."""
    h0 = int(time.time() // 3600) - max(1, int(hours)) + 1
    w, a = "hour >= ?", [h0]
    if store_id:
        w += " AND store_id=?"
        a.append(int(store_id))
    out = {}
    for r in db.q(f"SELECT store_id, kind, SUM(n) AS n, SUM(quota) AS q FROM api_usage WHERE {w} GROUP BY store_id, kind", a):
        s = out.setdefault(r["store_id"], {"total": 0, "quota": 0, "by": {}})
        s["by"][r["kind"]] = r["n"]
        if r["kind"] != "토큰":
            s["total"] += r["n"]
        s["quota"] += r["q"] or 0
    for sid, s in out.items():
        u = until(sid)
        s["quota_until"] = u
    return out


def hourly(db, store_id, hours=24):
    """그 스토어 시간대별 사용량 (최근 hours시간) → [{hour, label, total, quota, by}]"""
    h1 = int(time.time() // 3600)
    h0 = h1 - hours + 1
    rows = db.q("SELECT hour, kind, n, quota FROM api_usage WHERE store_id=? AND hour>=? ORDER BY hour", (int(store_id), h0))
    by = {}
    for r in rows:
        d = by.setdefault(r["hour"], {"hour": r["hour"], "label": time.strftime("%m/%d %H시", time.localtime(r["hour"] * 3600)),
                                      "total": 0, "quota": 0, "by": {}})
        d["by"][r["kind"]] = r["n"]
        if r["kind"] != "토큰":
            d["total"] += r["n"]
        d["quota"] += r["quota"] or 0
    return [by[h] for h in sorted(by, reverse=True)]
