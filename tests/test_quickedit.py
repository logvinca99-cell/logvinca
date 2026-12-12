"""윈도우 검은 창 빠른 편집 끄기 시험 (kernel32를 흉내 — 어느 운영체제에서나 돎).

    python3 -m unittest tests.test_quickedit -v
"""

import unittest

from uploader.__main__ import quickedit_off


class FakeKernel32:
    def __init__(self, mode=0x1F7, handle=5, set_ok=1, mode_ok=1):
        self.mode, self.handle, self.set_ok, self.mode_ok = mode, handle, set_ok, mode_ok
        self.asked = self.set_to = None

    def GetStdHandle(self, n):  # noqa: N802 - 윈도우 이름 그대로
        self.asked = n
        return self.handle

    def GetConsoleMode(self, h, ref):  # noqa: N802
        ref._obj.value = self.mode
        return self.mode_ok

    def SetConsoleMode(self, h, mode):  # noqa: N802
        self.set_to = mode
        return self.set_ok


class QuickEditTest(unittest.TestCase):
    def test_turns_off_quickedit_and_insert(self):
        k = FakeKernel32(0x1F7)   # 윈도우 기본: 빠른 편집·삽입·확장 플래그 켜짐
        self.assertEqual(quickedit_off(k), "off")
        self.assertEqual(k.asked, 0xFFFFFFF6)   # STD_INPUT_HANDLE (-10)
        self.assertEqual(k.set_to & 0x40, 0)    # 빠른 편집 꺼짐
        self.assertEqual(k.set_to & 0x20, 0)    # 삽입 꺼짐
        self.assertEqual(k.set_to & 0x80, 0x80)  # 확장 플래그 켜짐 (없으면 빠른 편집 끄기가 안 먹음)
        self.assertEqual(k.set_to | 0x60, 0x1F7)  # 나머지(마우스·줄 입력 등)는 그대로

    def test_already_off(self):
        k = FakeKernel32(0x197)
        self.assertEqual(quickedit_off(k), "already")
        self.assertIsNone(k.set_to)

    def test_no_console(self):
        self.assertEqual(quickedit_off(FakeKernel32(handle=0)), "no-console")
        self.assertEqual(quickedit_off(FakeKernel32(handle=-1)), "no-console")
        self.assertEqual(quickedit_off(FakeKernel32(mode_ok=0)), "no-console")

    def test_never_crashes(self):
        self.assertEqual(quickedit_off(FakeKernel32(set_ok=0)), "fail")
        self.assertEqual(quickedit_off(object()), "error")   # 함수가 없어도 오류로 멈추지 않음

    def test_not_windows(self):
        import sys
        if sys.platform != "win32":
            self.assertEqual(quickedit_off(), "skip")


if __name__ == "__main__":
    unittest.main()
