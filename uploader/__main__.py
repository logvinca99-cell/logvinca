"""python -m uploader  → 조작 화면을 브라우저로 연다."""

import argparse
import faulthandler
import logging
import os
import sys
import threading
import time
import webbrowser


def _setup_log():
    """오류를 data/uploader.log에 남긴다 (창이 닫혀도 원인을 볼 수 있게). 파이썬 자체가 죽어도 crash.log에."""
    from . import config
    os.makedirs(config.DATA_DIR, exist_ok=True)
    path = os.path.join(config.DATA_DIR, "uploader.log")
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=[logging.FileHandler(path, encoding="utf-8"), logging.StreamHandler()])
    faulthandler.enable(open(os.path.join(config.DATA_DIR, "crash.log"), "a", encoding="utf-8"))

    def hook(exc_type, exc, tb):
        logging.getLogger("uploader").error("처리하지 못한 오류", exc_info=(exc_type, exc, tb))
    sys.excepthook = hook
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)
    logging.getLogger("uploader").warning("시작 %s · 파이썬 %s · %s", time.strftime("%Y-%m-%d %H:%M"),
                                          sys.version.split()[0], sys.platform)


ENABLE_INSERT_MODE, ENABLE_QUICK_EDIT_MODE, ENABLE_EXTENDED_FLAGS = 0x0020, 0x0040, 0x0080


def quickedit_off(kernel32=None):
    """윈도우 검은 창의 '빠른 편집'(QuickEdit)·삽입 모드를 끈다.
    켜져 있으면 검은 창을 마우스로 누르는 순간 글 고르기 상태가 되어 프로그램이 멈춘다(Enter·Esc를 눌러야 다시 감).
    윈도우가 아니거나 검은 창이 없으면 아무것도 안 함. 어떤 경우에도 오류로 멈추지 않음.
    돌려주는 값: 'off'(껐음) · 'already'(이미 꺼짐) · 'skip'(윈도우 아님) · 'no-console' · 'fail' · 'error'."""
    try:
        import ctypes
        if kernel32 is None:
            if sys.platform != "win32":
                return "skip"
            from ctypes import wintypes
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetStdHandle.restype = wintypes.HANDLE
            kernel32.GetStdHandle.argtypes = (wintypes.DWORD,)
            kernel32.GetConsoleMode.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
            kernel32.SetConsoleMode.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        h = kernel32.GetStdHandle(ctypes.c_uint32(-10 & 0xFFFFFFFF).value)   # STD_INPUT_HANDLE
        if h in (None, 0, -1) or h == ctypes.c_void_p(-1).value:
            return "no-console"
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(h, ctypes.byref(mode)):
            return "no-console"   # 입력이 파일·파이프 (검은 창 아님)
        new = (mode.value | ENABLE_EXTENDED_FLAGS) & ~(ENABLE_QUICK_EDIT_MODE | ENABLE_INSERT_MODE) & 0xFFFFFFFF
        if new == mode.value:
            return "already"
        return "off" if kernel32.SetConsoleMode(h, new) else "fail"
    except Exception:  # noqa: BLE001 - 창 설정 때문에 켜지지 않으면 안 됨
        return "error"


def main():
    p = argparse.ArgumentParser(description="업스타 — 여러 스마트스토어 상품 등록기")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="브라우저를 자동으로 열지 않음")
    p.add_argument("--fake-api", action="store_true", help="네이버에 접속하지 않고 등록을 흉내 냄 (시연·개발용)")
    a = p.parse_args()
    if a.fake_api:
        os.environ["UPLOADER_FAKE_API"] = "1"
    from . import config
    moved = config.migrate_legacy_data()
    _setup_log()
    qe = quickedit_off()
    if qe != "skip":
        logging.getLogger("uploader").warning("검은 창 빠른 편집 끄기: %s", {"off": "껐음 (검은 창을 눌러도 멈추지 않음)", "already": "이미 꺼져 있음",
                                              "no-console": "검은 창 없음"}.get(qe, qe))
    if moved:
        print(f"예전 기록을 옮겨 왔습니다: {moved} → {config.DATA_DIR}")
    from . import VERSION
    print(f"업스타 버전 {VERSION} · 프로그램 폴더: {config.ROOT}")
    print(f"기록·설정 폴더: {config.DATA_DIR}")

    from .web import create_app
    app = create_app()
    from . import slowlog
    slowlog.start()   # 10초 넘는 요청·전체 멈춤 → data/uploader.log와 작업 기록 '느렸던 순간'
    url = f"http://127.0.0.1:{a.port}"
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    print(f"업스타: {url}")
    print("이 창을 닫으면 업스타가 꺼집니다.")
    if not a.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=a.port, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
