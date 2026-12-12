"""오래 걸리는 일(엑셀 불러오기, 상품명 만들기, 계획 만들기)을 뒤에서 돌리고 진행률을 알려준다."""

import itertools
import logging
import threading
import time

# 네이버로 보내는 작업 → 화면 위 진행 상자에도 (스토어별 n/전체 · 성공·실패·한도로 남음)
NAVER_KINDS = {"baseprice", "leftover", "custom"}


def _int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def outcome(kind, result, stores=None):
    """끝난 작업의 결과 수 {ok, fail, held} — 작업 기록·한눈에 보기의 '모두 성공 / 일부 실패 n / 한도로 남음 n'.
    스토어별 집계(stores)가 있으면 그것을, 없으면 작업 종류마다 결과 값에서. 셀 수 없는 작업이면 None."""
    if stores:
        return {k: sum(int(s.get(k) or 0) for s in stores.values()) for k in ("ok", "fail", "held")}
    r = result if isinstance(result, dict) else {}
    if not r:
        return None
    ok = fail = held = None
    if kind == "rename":
        ok, fail = _int(r.get("renamed")), _int(r.get("short"))
    elif kind in ("import", "clean_send"):
        ok, fail = _int(r.get("added")), _int(r.get("invalid"))
        if r.get("detail_ok") is not None:   # 상세 정리 → 원본에 반영 (+ 판매 중 네이버 상세 바꿈)
            ok, fail = _int(r.get("applied")), _int(r.get("detail_fail"))
    elif kind == "names":
        ok, fail = _int(r.get("added")), _int(r.get("failed"))
    elif kind == "ctxkw":
        ok, fail = _int(r.get("ok")), _int(r.get("failed"))
    else:
        ok = _int(r.get("ok"))
        if ok is None and any(k in r for k in ("price_ok", "name_ok", "detail_ok")):
            ok = sum(_int(r.get(k)) or 0 for k in ("price_ok", "name_ok", "detail_ok"))
        fail = _int(r.get("fail"))
        if fail is None:
            fail = _int(r.get("failed"))
    held = _int(r.get("held"))
    if held is None:
        held = _int(r.get("quota"))
    if ok is None and fail is None and held is None:
        return None
    return {"ok": ok or 0, "fail": fail or 0, "held": held or 0}


class Tasks:
    def __init__(self, on_start=None, on_end=None):
        self.on_start, self.on_end = on_start, on_end   # 작업 기록 (activity)
        self.lock = threading.Lock()
        self.items = {}
        self._ids = itertools.count(1)

    def start(self, kind, title, fn, *args, **kwargs):
        """fn(*args, progress=..., should_stop=..., **kwargs) 를 스레드에서 실행."""
        with self.lock:
            if any(t["status"] == "running" and t["kind"] == kind for t in self.items.values()):
                raise RuntimeError("같은 종류의 작업이 이미 진행 중입니다. 끝난 뒤에 다시 시도하세요.")
            tid = next(self._ids)
            stop = threading.Event()
            t = {"id": tid, "kind": kind, "title": title, "status": "running", "done": 0, "total": None,
                 "message": "", "result": None, "error": "", "started_at": time.time(), "ended_at": None,
                 "naver": kind in NAVER_KINDS, "stores": {}, "sum": None, "_stop": stop}
            self.items[tid] = t
        if self.on_start:
            self.on_start(t)

        def progress(done, total, message=""):
            t.update(done=done, total=total, message=message)

        def store(sid, name="", total=0, ok=0, fail=0, held=0, skip=0):
            """스토어별 진행: total은 보낼 몫을 더함, ok·fail·held·skip은 끝난 건 (한 작업 안의 여러 단계가 같은 칸에 더함)."""
            with self.lock:
                s = t["stores"].get(str(sid))
                if s is None:
                    s = t["stores"][str(sid)] = {"id": sid, "name": name or f"#{sid}", "total": 0, "done": 0, "ok": 0, "fail": 0, "held": 0}
                    t["naver"] = True
                s["total"] += total
                s["ok"] += ok
                s["fail"] += fail
                s["held"] += held
                s["done"] += ok + fail + held + skip
        progress.store = store

        def run():
            try:
                t["result"] = fn(*args, progress=progress, should_stop=stop.is_set, **kwargs)
                t["status"] = "stopped" if stop.is_set() else "done"
                try:
                    t["sum"] = outcome(kind, t["result"], t["stores"])
                except Exception:  # noqa: BLE001 - 세지 못해도 작업은 끝
                    t["sum"] = None
            except Exception as e:  # noqa: BLE001 - 화면에 보여준다
                t["status"] = "error"
                t["error"] = str(e)
                logging.getLogger("uploader").exception("작업 실패: %s", title)
            t["ended_at"] = time.time()
            if self.on_end:
                self.on_end(t)

        threading.Thread(target=run, daemon=True, name=f"task-{tid}-{kind}").start()   # 느림 기록에서 어떤 작업인지 보이게
        return tid

    def stop(self, tid):
        t = self.items.get(tid)
        if t:
            t["_stop"].set()

    def list(self):
        now = time.time()
        with self.lock:
            # 끝난 지 10분 넘은 작업은 목록에서 뺀다
            for tid in [k for k, v in self.items.items() if v["ended_at"] and now - v["ended_at"] > 600]:
                self.items.pop(tid)
            return [{**{k: v for k, v in t.items() if not k.startswith("_")}, "stores": [dict(x) for x in t["stores"].values()]}
                    for t in sorted(self.items.values(), key=lambda x: -x["id"])]


def store_tally(progress, db):
    """네이버로 보내는 함수가 스토어별 진행을 적는 도구. tally(sid, ok=1) · tally.plan([sid, sid, …]) (보낼 몫).
    progress가 작업(Tasks)의 것이 아니면 아무것도 안 함."""
    f = getattr(progress, "store", None)
    names = {}

    def hit(sid, **kw):
        if f is None or not sid:
            return
        if sid not in names:
            r = db.one("SELECT name FROM stores WHERE id=?", (sid,))
            names[sid] = (r or {}).get("name") or f"#{sid}"
        f(sid, names[sid], **kw)

    def plan(sids):
        n = {}
        for s in sids:
            n[s] = n.get(s, 0) + 1
        for s, k in n.items():
            hit(s, total=k)
    hit.plan = plan
    return hit
