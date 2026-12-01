"""네이버 토큰 발급 요청 규격·앱마다 토큰 하나·429 한도 머리글 시험 (네트워크 없이 — requests 세션을 흉내 냄).

    python3 -m unittest tests.test_token -v
"""

import base64
import json
import os
import tempfile
import threading
import time
import unittest
from unittest import mock
from urllib.parse import parse_qsl, urlsplit

os.environ.setdefault("UPLOADER_DATA_DIR", tempfile.mkdtemp(prefix="upstar_tok_"))
os.environ.pop("UPLOADER_FAKE_API", None)

import bcrypt  # noqa: E402
import requests  # noqa: E402

from uploader import apiuse, naver  # noqa: E402
from uploader.db import DB  # noqa: E402

CID = "testAppId123"
SECRET = "$2a$04$abcdefghijklmnopqrstuu"


def _resp(status, payload, headers=None):
    r = requests.Response()
    r.status_code = status
    r._content = json.dumps(payload).encode()
    r.headers.update({"Content-Type": "application/json", **(headers or {})})
    return r


class FakeNaver:
    """requests.Session.send / request 를 바꿔 끼움: 토큰 요청(PreparedRequest)은 그대로 모아 둠."""

    def __init__(self, token_status=200, token_headers=None, api_status=200, api_body=None):
        self.token_preps, self.api_calls = [], []
        self.token_status, self.token_headers = token_status, token_headers or {}
        self.api_status, self.api_body = api_status, api_body if api_body is not None else {"contents": [], "totalElements": 0}
        self.lock = threading.Lock()
        self.n = 0

    def send(self, sess, prep, **kw):
        with self.lock:
            self.token_preps.append(prep)
            self.n += 1
            n = self.n
        if self.token_status != 200:
            return _resp(self.token_status, {"code": "GW.QUOTA_LIMIT", "message": "요청이 너무 많습니다"}, self.token_headers)
        return _resp(200, {"access_token": f"tok-{n}", "expires_in": 10800, "token_type": "Bearer"})

    def request(self, sess, method, url, **kw):
        with self.lock:
            self.api_calls.append((method, url, kw.get("headers", {}).get("Authorization")))
        st = self.api_status(len(self.api_calls)) if callable(self.api_status) else self.api_status
        if st == 401:
            return _resp(401, {"code": "GW.AUTHN", "message": "인증 실패"})
        return _resp(st, self.api_body)

    def patch(self):
        fake = self
        return mock.patch.multiple(requests.Session,
                                   send=lambda s, prep, **kw: fake.send(s, prep, **kw),
                                   request=lambda s, method, url, **kw: fake.request(s, method, url, **kw))


class TokenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="upstar_tokdb_")
        cls.db = DB(os.path.join(cls.dir, "t.db"))
        for sid in (16, 6):
            cls.db.x("INSERT INTO stores(id, name, client_id, client_secret, created_at) VALUES(?,?,?,?,?)",
                     (sid, f"S{sid}", CID if sid == 16 else CID + "b", SECRET, time.time()))

    def setUp(self):
        naver.token_forget()
        self.db.x("DELETE FROM token_cache")
        self.db.x("DELETE FROM token_log")
        for sid in (16, 6):
            apiuse.clear(sid)
            apiuse.clear_limited(sid)
            apiuse.set_auto_paused(sid, False)

    def store(self, sid=16):
        return self.db.store(sid, with_secret=True)

    def test_request_is_standard(self):
        fk = FakeNaver()
        with fk.patch():
            naver.make_client(self.store()).test()
        self.assertEqual(len(fk.token_preps), 1)
        p = fk.token_preps[0]
        u = urlsplit(p.url)
        self.assertEqual(p.method, "POST")
        self.assertEqual(f"{u.scheme}://{u.netloc}{u.path}", "https://api.commerce.naver.com/external/v1/oauth2/token")
        self.assertEqual(u.query, "", "쿼리 문자열이 없어야 함")
        self.assertEqual(p.headers["Content-Type"], "application/x-www-form-urlencoded")
        body = p.body.decode() if isinstance(p.body, bytes) else p.body
        pairs = parse_qsl(body, keep_blank_values=True)
        d = dict(pairs)
        self.assertEqual([k for k, _ in pairs], ["client_id", "timestamp", "client_secret_sign", "grant_type", "type"])
        self.assertEqual(d["client_id"], CID)
        self.assertEqual(d["grant_type"], "client_credentials")
        self.assertEqual(d["type"], "SELF")
        self.assertNotIn("account_id", d)
        ts = d["timestamp"]
        self.assertTrue(ts.isdigit() and len(ts) == 13)
        self.assertLess(abs(int(ts) / 1000 - time.time()), 60)
        sign = base64.b64decode(d["client_secret_sign"], validate=True)
        self.assertEqual(sign, bcrypt.hashpw(f"{CID}_{ts}".encode(), SECRET.encode()))
        a = naver.audit_token_request(p)
        self.assertTrue(a["ok"], a["problems"])
        row = apiuse.token_log_rows(self.db, 16, 5)[0]
        self.assertEqual((row["has_query"], row["content_type"], row["body_keys"], row["grant_type"], row["type"],
                          row["has_account_id"], row["sign_ok"], row["ts_ok"], row["status"]),
                         (0, "application/x-www-form-urlencoded", "client_id,timestamp,client_secret_sign,grant_type,type",
                          "client_credentials", "SELF", 0, 1, 1, 200))
        self.assertNotIn("tok-", json.dumps(row))   # 토큰 값은 기록에 없음

    def test_audit_catches_bad_request(self):
        bad = requests.Request("POST", naver.TOKEN_URL + "?client_id=x", data={"client_id": "x", "type": "SELF", "account_id": "a"}).prepare()
        a = naver.audit_token_request(bad)
        self.assertFalse(a["ok"])
        self.assertIn("쿼리", a["problems"])
        self.assertIn("type·account_id", a["problems"])

    def test_one_token_for_many_clients(self):
        fk = FakeNaver()
        with fk.patch():
            clients = [naver.make_client(self.store()) for _ in range(15)]   # 등록·상태 확인·반영·연결 확인 … 따로 만듦
            ths = [threading.Thread(target=c.product_count) for c in clients for _ in range(3)]
            for t in ths:
                t.start()
            for t in ths:
                t.join()
            naver.make_client(self.store()).test()     # 연결 확인도 새로 받지 않음
            naver.make_client(self.store()).check_token()   # 점검도
        self.assertEqual(len(fk.token_preps), 1)
        self.assertEqual(len(fk.api_calls), 45)
        self.assertEqual(len(apiuse.token_log_rows(self.db, 16, 50)), 1)

    def test_restart_reuses_saved_token(self):
        fk = FakeNaver()
        with fk.patch():
            naver.make_client(self.store()).test()
            naver.token_forget()                       # 프로그램을 껐다 켬
            naver.make_client(self.store()).product_count()
        self.assertEqual(len(fk.token_preps), 1)
        self.assertEqual(fk.api_calls[-1][2], "Bearer tok-1")

    def test_expired_token_reissued_once(self):
        fk = FakeNaver()
        with fk.patch():
            c = naver.make_client(self.store())
            c.test()
            naver._token_slot(CID)["until"] = time.time() - 1
            self.db.x("UPDATE token_cache SET until=?", (time.time() - 1,))
            c.product_count()
            c.product_count()
        self.assertEqual(len(fk.token_preps), 2)

    def test_401_reissues_only_once(self):
        fk = FakeNaver(api_status=401)
        with fk.patch():
            r = naver.make_client(self.store()).request("GET", "/v1/seller/channels")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(len(fk.token_preps), 2)   # 처음 1번 + 401 뒤 1번 (되풀이 없음)
        self.assertEqual(len(fk.api_calls), 2)

    def test_401_then_ok(self):
        fk = FakeNaver(api_status=lambda n: 401 if n == 1 else 200)
        with fk.patch():
            naver.make_client(self.store()).product_count()
        self.assertEqual(len(fk.token_preps), 2)
        self.assertEqual(fk.api_calls[-1][2], "Bearer tok-2")

    def test_token_429_hours_marks_limited(self):
        hdr = {"gncp-gw-quota-period": "HOURS", "gncp-gw-quota-limit": "1", "gncp-gw-quota-remaining": "0"}
        fk = FakeNaver(token_status=429, token_headers=hdr)
        with fk.patch():
            with self.assertRaises(apiuse.QuotaPaused):
                naver.make_client(self.store(6)).test()
            with self.assertRaises(apiuse.QuotaPaused):   # 한 시간 동안은 보내지 않음
                naver.make_client(self.store(6)).test()
        self.assertEqual(len(fk.token_preps), 1)
        self.assertTrue(apiuse.limited(6))
        v = apiuse.quota_view(6)
        self.assertEqual((v["last"]["period"], v["last"]["limit"]), ("HOURS", "1"))
        row = apiuse.token_log_rows(self.db, 6, 1)[0]
        self.assertEqual((row["status"], row["quota_period"], row["quota_limit"], row["error_code"]), (429, "HOURS", "1", "GW.QUOTA_LIMIT"))

    def test_api_429_hours_marks_limited(self):
        fk = FakeNaver(api_status=429)
        fk.api_body = {"code": "GW.QUOTA_LIMIT", "message": "x"}
        orig = fk.request

        def req(s, method, url, **kw):
            r = orig(s, method, url, **kw)
            r.headers.update({"gncp-gw-quota-period": "HOURS", "gncp-gw-quota-limit": "1", "gncp-gw-quota-remaining": "0"})
            return r
        fk.request = req
        with fk.patch():
            with self.assertRaises(apiuse.QuotaPaused) as cm:
                naver.make_client(self.store()).product_count()
        self.assertTrue(apiuse.limited(16))
        self.assertIn("시간당 1회로 제한", str(cm.exception))

    def test_auto_pause_sends_nothing(self):
        apiuse.set_auto_paused(16, True)
        fk = FakeNaver()
        with fk.patch():
            with self.assertRaises(apiuse.StorePaused):
                naver.make_client(self.store()).product_count()
            res = naver.make_client(self.store()).check_token()   # 점검은 직접 누른 것 — 쓸 토큰이 없으면 한 번만
            res2 = naver.make_client(self.store()).check_token()
        self.assertTrue(res["issued"] and not res2["issued"] and res2["reused"])
        self.assertEqual(len(fk.api_calls), 0)
        self.assertEqual(len(fk.token_preps), 1)


if __name__ == "__main__":
    unittest.main()
