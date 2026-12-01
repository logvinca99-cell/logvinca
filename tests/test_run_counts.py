"""등록 실행 진행 숫자와 중단 뒤 상태 시험 (시연 모드 — 네이버에 보내지 않음, 한 건 처리는 흉내).

    python3 -m unittest tests.test_run_counts -v

- 스토어·작업 종류·전체 모두: 이번 실행 수 = 성공 + 실패 + 건너뜀 + 남은 것 + 한도·멈춤 대기 + 중단 (복사본 하나는 한 칸에만)
- 실행 중에 [시작]을 또 눌러도(새로 생긴 것만 더함)·멈춤으로 대기로 남겼다가 이어서 해도 수가 늘지 않음
- 스토어 중단·모두 중단: 처리 안 한 건은 넣기 전 상태 (최신화로 걸었던 판매 중은 판매 중, 실패는 실패+안내 글, 새로 올릴 건은 대기),
  멈춤으로 대기로 남긴 것도 같게, 그 실행에서 queued·running으로 남는 것 없음, 끝난 건은 새 상태 그대로
"""

import os
import tempfile
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("UPLOADER_DATA_DIR", tempfile.mkdtemp(prefix="upstar_run_"))
os.environ["UPLOADER_FAKE_API"] = "1"

from uploader import apiuse, engine, naver  # noqa: E402
from uploader.db import DB  # noqa: E402

BK = ("waiting", "working", "ok", "fail", "skipped", "held", "stopped")


class RunCounts(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="upstar_run_")
        self.db = DB(os.path.join(self.dir, "inventory.db"))
        now = time.time()
        for sid in (1, 2, 3):
            self.db.x("INSERT INTO stores(id, name, code, as_phone, orders_from, orders_synced_to, created_at) VALUES(?,?,?,?,?,?,?)",
                      (sid, f"가게{sid}", f"S0{sid}", "010-0000-0000", 1, now, now))
        self.ids = {}
        n = 0

        def mk(store, status, op, live=False, msg=""):
            nonlocal n
            n += 1
            src = self.db.x("""INSERT INTO sources(source_key, name, price, category, thumb, option_count, image_count, has_video, data, valid,
                created_at, updated_at, eye_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (f"t:{n}", f"원본 {n}", 10000, "", "", 0, 0, 0, b"", 1, now, now, now))
            return self.db.x("""INSERT INTO listings(store_id, source_id, name, name_id, status, op, message, origin_no, registered_at, price,
                created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (store, src, f"상품 {n}", n, status, op, msg,
                                                   str(7000000000 + n) if live else "", now - 86400 * 40 if live else None, 10000, now, now))
        self.ids["c1"] = [mk(1, "planned", "create") for _ in range(12)]
        self.ids["r2"] = [mk(2, "success", "create", live=True) for _ in range(6)]
        self.ids["c2"] = [mk(2, "planned", "create") for _ in range(6)]
        self.ids["f2"] = [mk(2, "fail", "create", msg=f"지난 실패 {k}") for k in range(3)]
        self.ids["c3"] = [mk(3, "planned", "create") for _ in range(4)]
        self.ids["f3"] = [mk(3, "fail", "create", msg="지난 실패 s3") for _ in range(2)]
        self.before = {r["id"]: r for r in self.db.q("SELECT id, status, op, message, origin_no FROM listings")}
        self.runner = engine.Runner(self.db)
        self.fail_ids = {self.ids["c1"][1]}
        self.slow = 0.15
        r = self.runner

        def one(cfg, store, client, categories, pool, cache, t):   # 한 건 처리 흉내: 성공(새 번호) / 실패
            lid = t["id"]
            cur = self.db.one("SELECT status FROM listings WHERE id=?", (lid,))
            if cur["status"] != "queued":
                r._count(store["id"], lid, None)
                return
            self.db.set_listing(lid, "running")
            with r.lock:
                r._mv(lid, "working")
            time.sleep(self.slow)
            if lid in self.fail_ids:
                self.db.set_listing(lid, "fail", message="흉내 실패")
                r._count(store["id"], lid, False)
            else:
                self.db.set_listing(lid, "success", op="create", origin_no=str(9000000000 + lid), message="")
                r._count(store["id"], lid, True)
        self.patches = [mock.patch.object(r, "_one", one),
                        mock.patch.object(r, "_prepare_batch", lambda cfg, sid, store, client, batch, synced: {**store, "_synced": True}),
                        mock.patch.object(naver, "cached_categories", lambda: {"x": "1"}),
                        mock.patch.object(engine.config, "load", lambda: {**engine.config.DEFAULTS, "workers_per_store": 1,
                                                                          "max_parallel_stores": 3, "delay_sec": 0})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        apiuse.set_auto_paused(3, False)
        self.runner.stop()
        self._idle()

    def _idle(self, t=30):
        for _ in range(t * 20):
            if not self.runner.snapshot()["running"]:
                return
            time.sleep(0.05)

    def _st(self, sid):
        return next((s for s in self.runner.snapshot()["stores"] if s["id"] == sid), {})

    def _consistent(self):
        s = self.runner.snapshot()
        for x in [s] + s["stores"] + [v for st in s["stores"] for v in st["ops"].values()]:
            self.assertEqual(sum(x[b] for b in BK), x["total"], x)
            self.assertEqual(x["done"], x["ok"] + x["fail"] + x["skipped"])
            self.assertEqual(x["left"], x["waiting"] + x["working"])
        self.assertEqual(sum(st["total"] for st in s["stores"]), s["total"])
        return s

    def _db(self, ids):
        return {r["id"]: r for r in self.db.q(f"SELECT id, status, op, message, origin_no, stop_at FROM listings WHERE id IN ({','.join(map(str, ids))})")}

    def test_add_twice_stop_store_and_all(self):
        r, ids = self.runner, self.ids
        r.start({"ids": ids["c1"][:8], "kinds": ["create"]})
        time.sleep(0.4)
        r.start({"store_id": 1, "kinds": ["create", "fail"]})   # 실행 중 '시작' 다시: 남은 4건 + (실패했으면) 그 1건 다시 — 한 번씩만
        self.assertEqual(self._st(1)["total"], 12)
        with self.assertRaises(RuntimeError):   # 같은 것을 또: 처리할 것 없음, 수 그대로
            r.start({"store_id": 1, "kinds": ["create"]})
        self.assertEqual(self._st(1)["total"], 12)
        # 스토어2: 최신화 6 (판매 중) + 새로 등록·실패 재시도 9
        self.db.x(f"UPDATE listings SET status='planned', op='refresh' WHERE id IN ({','.join(map(str, ids['r2']))})")
        r.start({"ids": ids["r2"], "kinds": ["refresh"]})
        r.start({"store_id": 2, "kinds": ["create", "fail"]})
        s2 = self._st(2)
        self.assertEqual((s2["total"], s2["ops"]["refresh"]["total"], s2["ops"]["create"]["total"]), (15, 6, 9))
        self._consistent()
        time.sleep(0.4)
        r.stop_store(2)
        for _ in range(100):
            if self._st(2)["status"] == "중단":
                break
            time.sleep(0.05)
        s2 = self._st(2)
        after = self._db(ids["r2"] + ids["c2"] + ids["f2"])
        self.assertFalse([i for i, v in after.items() if v["status"] in ("queued", "running")])
        for i in ids["r2"]:   # 처리 안 한 최신화 → 판매 중 그대로(번호 그대로), 처리한 것 → 새 번호
            self.assertEqual(after[i]["status"], "success")
            self.assertEqual(after[i]["op"], "create")
        for i in ids["f2"]:   # 실패였던 건: 실패 + 안내 글 그대로
            self.assertEqual((after[i]["status"], after[i]["message"]), ("fail", self.before[i]["message"]))
        for i in ids["c2"]:
            self.assertEqual(after[i]["status"], "planned")
        nstop = sum(1 for v in after.values() if v["stop_at"])
        self.assertEqual(s2["stopped"], nstop)
        self.assertEqual(len({v["stop_at"] for v in after.values() if v["stop_at"]}), 1)   # 한 번 중단 = 한 시각 ('방금 중단'에 한꺼번에)
        self.assertEqual(s2["left"], 0)
        self._consistent()
        # 스토어3: 자동 작업 멈춤 → 대기로 남김 (한 번만 셈) → 멈춤 풀고 이어서 해도 수 그대로
        apiuse.set_auto_paused(3, True)
        r.start({"store_id": 3, "kinds": ["create", "fail"]})
        for _ in range(100):
            if self._st(3).get("held") == 6:
                break
            time.sleep(0.05)
        self.assertEqual((self._st(3)["total"], self._st(3)["held"]), (6, 6))
        held = self._db(ids["c3"] + ids["f3"])
        self.assertTrue(all(v["status"] == "planned" and "자동 작업 멈춤" in v["message"] for v in held.values()))
        apiuse.set_auto_paused(3, False)
        r.start({"ids": ids["c3"] + ids["f3"], "kinds": ["create", "fail"]})
        self.assertEqual(self._st(3)["total"], 6)
        apiuse.set_auto_paused(3, True)   # 다시 멈춤 → (처리 안 한 것은) 대기로
        self._consistent()
        time.sleep(0.3)
        r.stop()
        self._idle()
        s = self._consistent()
        allids = [i for v in ids.values() for i in v]
        end = self._db(allids)
        self.assertFalse([i for i, v in end.items() if v["status"] in ("queued", "running")])
        for i in ids["c3"] + ids["f3"]:   # 멈춤으로 남긴 것도 넣기 전 상태 (실패는 실패+글), 끝난 건 성공
            v = end[i]
            if v["status"] != "success":
                self.assertEqual((v["status"], v["message"]), (self.before[i]["status"], self.before[i]["message"]), i)
        for st in s["stores"]:
            self.assertEqual((st["left"], st["held"]), (0, 0))
        for sid, key in ((1, "c1"), (2, "r2")):   # 진행 창 성공 수 = 실제로 새로 올라간 수
            got = sum(1 for i in allids if end[i]["origin_no"].startswith("9") and self.db.one("SELECT store_id FROM listings WHERE id=?", (i,))["store_id"] == sid)
            self.assertEqual(self._st(sid)["ok"], got)
        self.assertFalse(r.quota_info())   # 한도 풀리면 이어서 할 것 없음


if __name__ == "__main__":
    unittest.main()
