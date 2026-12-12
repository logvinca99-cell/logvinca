"""느림 기록: 화면 요청이 10초 넘게 걸리거나 프로그램 전체가 10초 넘게 멈추면, 그때 무엇이 돌고 있었는지 남긴다.

- 요청마다 시작 시각만 적어 둔다 (사전 넣고 빼기 · 부담 거의 없음).
- 감시 스레드가 1초마다 깨어 (1) 10초 넘은 요청이 있는지, (2) 자기가 늦게 깼는지(= 프로그램 전체가 멈췄었는지) 본다.
  파이썬 전체가 멈춘 동안(GIL을 한 곳이 쥐고 안 놓음)에도 faulthandler가 C 쪽에서 모든 스레드 스택을 파일에 적어 둔다.
- 남기는 것: 시각 · 느린 요청 주소 · 걸린 시간 · 그때 돌던 작업(종류·이름·진행) · 모든 스레드 스택.
  data/uploader.log에 적고 (60초에 한 번까지, 기록 파일이 너무 크면 짧게), 최근 50개는 data/slow_events.json에 → 작업 기록의 '느렸던 순간'.
- 시험용: 환경 변수 UPLOADER_SLOW_TEST=1이면 /api/_test/slow?sec=12(느린 요청) · /api/_test/stall?sec=12(전체 멈춤)를 연다.
  UPLOADER_SLOW_SEC로 기준 초를 바꿀 수 있음 (기본 10).
"""

import faulthandler
import json
import logging
import os
import sys
import threading
import time
import traceback

from . import config

LIMIT = float(os.environ.get("UPLOADER_SLOW_SEC") or 10)   # 이 초를 넘으면 느림
DUMP_EVERY = 60          # 스택 전체를 남기는 간격 (초)
KEEP = 50                # 화면에 보여 줄 최근 기록 수
LOG_MAX = 20 * 1024 ** 2   # uploader.log가 이보다 크면 스택은 적지 않음 (한 줄만)
STACK_MAX = 40000        # 기록 하나에 담는 스택 글자 수

log = logging.getLogger("uploader.slow")

# 파일 이름 → 쉬운 말 (스택 요약에)
PLACE = {
    "inventory.py": "원본·복사본 목록", "engine.py": "네이버 등록 실행", "naver.py": "네이버와 주고받기", "db.py": "기록 파일(DB) 읽기·쓰기",
    "web.py": "화면 요청 처리", "excel.py": "엑셀 읽기", "xlsxout.py": "엑셀 만들기", "clean.py": "상세 정리", "banner.py": "배너 검사",
    "srctags.py": "출처 태그", "ctxkw.py": "AI 키워드", "namegen.py": "상품명 만들기", "rename.py": "상품명 바꾸기", "adopt.py": "판매 중 상품 연결",
    "orders.py": "주문·판매 수", "dups.py": "중복 찾기", "chem.py": "생활화학 판정", "eye.py": "눈검수", "optimage.py": "이미지 줄이기",
    "watermark.py": "워터마크", "decor.py": "템플릿 꾸미기", "imgfix.py": "이미지 고치기", "videocheck.py": "동영상 확인", "lexicon.py": "사전",
    "convert.py": "엑셀 → 네이버 변환", "baseprice.py": "기준 가격", "bulkedit.py": "한꺼번에 고치기", "trash.py": "휴지통", "kipris.py": "상표 확인",
    "nvstate.py": "네이버 상태 확인", "nvgone.py": "네이버에서 지워진 것 확인", "storecheck.py": "스토어 확인", "custom.py": "맞춤 상품",
    "tasks.py": "뒤에서 도는 작업", "activity.py": "작업 기록",
}
LIB = (("sqlite3", "기록 파일(DB) 기다림"), ("socket.py", "인터넷 응답 기다림"), ("ssl.py", "인터넷 응답 기다림"), ("urllib3", "인터넷 응답 기다림"),
       ("requests", "인터넷 응답 기다림"), ("http/client.py", "인터넷 응답 기다림"), ("PIL", "이미지 처리"), ("openpyxl", "엑셀 읽기·쓰기"),
       ("json", "자료 바꾸기(JSON)"), ("zlib", "자료 압축"), ("re/", "글자 찾기(정규식)"), ("re.py", "글자 찾기(정규식)"))
IDLE = ("serve_forever", "_watch", "_resume_loop", "poll_loop", "loop")   # 할 일 없이 기다리는 스레드 (요약에서 뺌)

_req = {}          # 스레드 번호 → {"path", "method", "t", "ev"}
_events = []       # 최근 기록 (오래된 것 먼저)
_lock = threading.Lock()
_state = {"last_dump": 0.0, "started": False, "file": None, "dumpf": None, "tasks": None, "runner": None}


def _path():
    return os.path.join(config.DATA_DIR, "slow_events.json")


def _load():
    try:
        with open(_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d[-KEEP:] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def _save():
    try:
        tmp = _path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(_events[-KEEP:], fh, ensure_ascii=False)
        os.replace(tmp, _path())
    except OSError:
        pass


# ───────────────────────── 지금 돌고 있는 것

def active():
    """돌고 있는 작업·등록 실행 (잠금 없이 읽음 — 멈춘 스레드가 잠금을 쥐고 있어도 감시가 같이 멈추지 않게)."""
    out = []
    tk = _state.get("tasks")
    for t in list(getattr(tk, "items", {}).values()) if tk else []:
        if t.get("status") == "running":
            out.append({"kind": t.get("kind"), "title": t.get("title"), "done": t.get("done"), "total": t.get("total"),
                        "message": str(t.get("message") or "")[:120], "sec": round(time.time() - (t.get("started_at") or time.time()))})
    rn = _state.get("runner")
    st = getattr(rn, "state", None) if rn else None
    if isinstance(st, dict) and st.get("running"):
        out.append({"kind": "upload", "title": "네이버 등록 실행", "done": st.get("done"), "total": st.get("total"), "message": "",
                    "sec": round(time.time() - (st.get("started_at") or time.time()))})
    return out


def _frames_of(frame):
    return traceback.extract_stack(frame)


def _plain(stack):
    """스택 하나 → 쉬운 말 한 줄 (가장 안쪽 우리 코드 + 그 안에서 기다리는 것)."""
    ours = [f for f in stack if os.sep + "uploader" + os.sep in f.filename or "/uploader/" in f.filename]
    ours = [f for f in ours if f.name not in ("_watch", "record", "stacks", "check_requests")]
    if not ours:   # 우리 코드 밖 (웹 서버·파이썬 안쪽)
        return f"프로그램 바깥쪽 ({os.path.basename(stack[-1].filename)} · {stack[-1].name})" if stack else ""
    last = ours[-1]
    name = os.path.basename(last.filename)
    idx = stack.index(last)
    deeper = " ".join(f.filename.replace("\\", "/") for f in stack[idx + 1:])
    lib = next((w for k, w in LIB if k in deeper), "")
    if not lib and "threading.py" in deeper:
        lib = "기다리는 중"
    return f"{PLACE.get(name, name)} ({name} · {last.name} · {last.lineno}줄)" + (f" → {lib}" if lib else "")


def plain_cdump(text):
    """faulthandler 글(멈춘 동안의 스택) → 쉬운 말 목록. 할 일 없이 기다리던 스레드는 뺌."""
    import re
    out = []
    for block in re.split(r"\n\s*\n", text or ""):
        fr = re.findall(r'File "([^"]+)", line (\d+) in (\S+)', block)   # 안쪽(최근) 것 먼저
        if not fr or fr[0][2] in IDLE or any(f[2] in IDLE for f in fr[:3]):
            continue
        st = [traceback.FrameSummary(f, int(n), nm, line="") for f, n, nm in reversed(fr)]
        p = _plain(st)
        if p and not p.startswith("프로그램 바깥쪽") and not p.endswith("기다리는 중"):
            out.append(f"멈춘 동안 하던 일: {p}")
    return out[:8]


def stacks(focus_ident=None):
    """(원문 스택 글, 쉬운 말 요약 목록). focus_ident 스레드는 맨 앞에."""
    names = {t.ident: t.name for t in threading.enumerate()}
    me = threading.get_ident()
    frames = sys._current_frames()
    order = sorted(frames, key=lambda i: (i != focus_ident, i))
    raw, plain = [], []
    for ident in order:
        if ident == me:
            continue
        st = _frames_of(frames[ident])
        nm = names.get(ident, "?")
        raw.append(f"--- 스레드 {nm} ({ident}){' ← 느린 요청' if ident == focus_ident else ''}\n" + "".join(traceback.format_list(st)))
        if ident != focus_ident and (not st or st[-1].name in IDLE or any(f.name in IDLE for f in st[-3:])):
            continue
        p = _plain(st)
        if ident != focus_ident and p.startswith("프로그램 바깥쪽"):
            continue
        task = nm.startswith("task-")
        if p and (ident == focus_ident or task or not p.endswith("기다리는 중")):
            who = "느린 요청" if ident == focus_ident else (f"작업({nm.split('-', 2)[-1]})" if task else "다른 일")
            plain.append(f"{who}: {p}")
    return "".join(raw)[:STACK_MAX], plain[:8]


# ───────────────────────── 기록

def _log_size():
    try:
        return os.path.getsize(os.path.join(config.DATA_DIR, "uploader.log"))
    except OSError:
        return 0


def record(kind, sec, path="", focus=None, cdump=""):
    """느린 순간 하나를 남긴다. 스택은 60초에 한 번까지."""
    now = time.time()
    ev = {"at": now, "kind": kind, "path": path, "sec": round(sec, 1), "active": active(), "plain": [], "raw": "", "done": kind == "stall"}
    full = now - _state["last_dump"] >= DUMP_EVERY
    if full:
        _state["last_dump"] = now
        raw, plain = stacks(focus)
        ev["plain"], ev["raw"] = (plain_cdump(cdump) or plain) if cdump.strip() else plain, ((cdump.strip() + "\n\n=== 다시 움직인 뒤 ===\n") if cdump.strip() else "") + raw
        ev["raw"] = ev["raw"][:STACK_MAX]
    what = f"요청 {path} {sec:.0f}초 넘게 걸림" if kind == "request" else f"프로그램 전체가 {sec:.0f}초 멈췄었음"
    acts = ", ".join(f"{a['title']} ({a.get('done') or 0}/{a.get('total') or '?'})" for a in ev["active"]) or "없음"
    try:
        if full and _log_size() < LOG_MAX:
            log.warning("느림: %s · 돌던 작업: %s\n%s\n%s", what, acts, "\n".join(ev["plain"]), ev["raw"])
        else:
            log.warning("느림: %s · 돌던 작업: %s", what, acts)
    except Exception:  # noqa: BLE001 - 기록 실패로 프로그램을 멈추지 않음
        pass
    with _lock:
        _events.append(ev)
        del _events[:-KEEP]
        _save()
    return ev


def events():
    with _lock:
        return [dict(e) for e in _events]


# ───────────────────────── 요청 시간 재기

def begin(path, method="GET"):
    _req[threading.get_ident()] = {"path": path, "method": method, "t": time.monotonic(), "ev": None}


def end():
    r = _req.pop(threading.get_ident(), None)
    if r and r["ev"] is not None:   # 이미 '느림'으로 적은 요청: 끝난 시간으로 고침
        with _lock:
            r["ev"]["sec"] = round(time.monotonic() - r["t"], 1)
            r["ev"]["done"] = True
            _save()


def check_requests():
    now = time.monotonic()
    for ident, r in list(_req.items()):
        if r["ev"] is None and now - r["t"] > LIMIT:
            r["ev"] = record("request", now - r["t"], f"{r['method']} {r['path']}", focus=ident)


def _read_cdump():
    """faulthandler가 C 쪽에서 적어 둔 스택 (멈춘 동안의 것) 읽고 비움."""
    f = _state.get("dumpf")
    if not f:
        return ""
    try:
        faulthandler.cancel_dump_traceback_later()
        f.seek(0)
        s = f.read()
        f.seek(0)
        f.truncate()
        return s[-STACK_MAX:]
    except (OSError, ValueError):
        return ""


def _arm():
    f = _state.get("dumpf")
    if f:
        try:
            faulthandler.dump_traceback_later(LIMIT, repeat=False, file=f)
        except (OSError, ValueError, RuntimeError):
            pass


def _watch():
    _arm()
    while True:
        t0 = time.monotonic()
        time.sleep(1)
        gap = time.monotonic() - t0
        try:
            if gap > 2:   # 늦게 깸: C 쪽에서 적어 둔 스택을 읽어 비움 (기준을 넘었으면 기록)
                cd = _read_cdump()
                if gap >= LIMIT:
                    record("stall", gap, cdump=cd)
            _arm()   # 다음 1초 안에 다시 못 오면(=전체 멈춤) C 쪽에서 스택을 적음
            check_requests()
        except Exception:  # noqa: BLE001 - 감시가 죽지 않게
            pass


def start(tasks=None, runner=None):
    """감시 스레드를 한 번만 띄운다 (python -m uploader로 켤 때)."""
    if tasks is not None:
        _state["tasks"], _state["runner"] = tasks, runner
    if _state["started"]:
        return
    _state["started"] = True
    _events[:] = _load()
    try:
        _state["dumpf"] = open(os.path.join(config.DATA_DIR, "slow_stack.tmp"), "w+", encoding="utf-8")
    except OSError:
        _state["dumpf"] = None
    threading.Thread(target=_watch, daemon=True, name="slow-watch").start()


def install(app, tasks, runner, watch=False):
    """Flask 앱에 요청 시간 재기·/api/slow를 붙인다."""
    from flask import jsonify, request

    _state["tasks"], _state["runner"] = tasks, runner
    if not _state["started"]:
        _events[:] = _load()

    @app.before_request
    def _slow_begin():
        begin(request.path, request.method)

    @app.teardown_request
    def _slow_end(_exc=None):
        end()

    @app.get("/api/slow")
    def slow_list():
        ev = events()
        return jsonify({"count": len(ev), "limit": LIMIT, "events": ev[::-1]})

    if os.environ.get("UPLOADER_SLOW_TEST") == "1":
        @app.get("/api/_test/slow")
        def _test_slow():
            sec = float(request.args.get("sec") or LIMIT + 2)
            if request.args.get("task") and tasks:   # 뒤에서 도는 작업도 하나 (느림 기록에 '돌던 작업'으로 보이는지)
                def dummy(progress=None, should_stop=None):
                    for i in range(int(sec * 2)):
                        progress(i, int(sec * 2), "시험으로 기다리는 중")
                        time.sleep(0.5)
                    return {"ok": 1}
                tasks.start("slowtest", "시험 작업 (느림 기록)", dummy)
            time.sleep(sec)
            return jsonify({"ok": True})

        @app.get("/api/_test/stall")
        def _test_stall():
            """GIL을 쥐고 안 놓음 → 다른 스레드가 모두 멈춤."""
            sec = float(request.args.get("sec") or LIMIT + 2)
            old = sys.getswitchinterval()
            sys.setswitchinterval(sec + 5)
            try:
                t = time.monotonic()
                n = 0
                while time.monotonic() - t < sec:
                    n += 1
            finally:
                sys.setswitchinterval(old)
            return jsonify({"ok": True, "n": n})

    if watch:
        start(tasks, runner)
