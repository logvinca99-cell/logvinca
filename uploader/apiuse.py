"""스토어별 네이버 API 사용량·시간당 한도 멈춤.

- 네이버로 가는 요청마다 (스토어, 종류, 결과)를 시간 단위로 센다 (api_usage, 7일 보관).
  종류: 등록 · 지우기 · 이미지 · 상품 목록(네이버 상태 확인·연결 확인) · 반영(읽기·고치기 — 가격·상품명·상세·정보) · 기타 · 토큰.
- 한도(429 GW.QUOTA_LIMIT)에 걸리면 그 스토어는 한도가 풀릴 때까지(기본 60분) 어떤 요청도 보내지 않는다 (QuotaPaused).
  다른 스토어는 그대로. 풀리면 엔진이 그때 남은 그 스토어 작업을 한 번 이어서 한다 (설정 quota_auto_resume).
"""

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
"""

_db = None
_lock = threading.Lock()
_quota = {}          # 스토어 번호 → 한도가 풀리는 시각


class QuotaPaused(Exception):
    """이 스토어는 시간당 한도에 걸려 잠시 멈춤 (요청을 보내지 않음)."""

    def __init__(self, store_id, until):
        self.store_id, self.until = store_id, until
        super().__init__(f"이 스토어 API 애플리케이션의 시간당 요청 한도를 다 씀 — {hm(until)} 이후 자동으로 이어서 "
                         f"(그때까지 이 스토어로는 네이버에 요청을 보내지 않음)")


def hm(ts):
    return time.strftime("%H:%M", time.localtime(ts or 0))


def ensure(db):
    global _db
    _db = db
    with db.tx() as c:
        c.executescript(SCHEMA)
        c.execute("DELETE FROM api_usage WHERE hour < ?", (int(time.time() // 3600) - KEEP_DAYS * 24,))
    try:
        for r in db.q("SELECT id, quota_until FROM stores WHERE quota_until IS NOT NULL"):
            if r["quota_until"] and r["quota_until"] > time.time():
                _quota[r["id"]] = r["quota_until"]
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


def check(store_id):
    """보내기 전: 한도로 멈춘 스토어면 QuotaPaused."""
    if store_id is None:
        return
    u = until(store_id)
    if u:
        raise QuotaPaused(store_id, u)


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
