import json
import os
import random
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import bcrypt
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import goguma as g  # noqa: E402


@pytest.fixture(autouse=True)
def tmp_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


# ── 상품명

def test_names_unique_and_contain_base():
    names = g.generate_names("자기접착 하트 패치 2개세트", "바지, 의류, 장식, 보수, 겨울옷, 부직포, 수선, 무릎",
                             50, rng=random.Random(1))
    assert len(names) == 50 and len(set(names)) == 50
    for n in names:
        for w in ("자기접착", "하트", "패치", "2개세트"):
            assert w in n.split()


def test_names_skip_used_and_fixed_words():
    first = g.generate_names("a b", "c d", 3, prefix="[국내배송]", suffix="당일발송", rng=random.Random(2))
    assert all(n.startswith("[국내배송] ") and n.endswith(" 당일발송") for n in first)
    used = {g.name_key(n) for n in first}
    again = g.generate_names("a b", "c d", 3, prefix="[국내배송]", suffix="당일발송",
                             used_keys=used, rng=random.Random(2))
    assert not set(first) & set(again)


def test_names_wordset_mode_is_stricter():
    exact = g.generate_names("a b c", "", 100, rng=random.Random(3))
    wordset = g.generate_names("a b c", "", 100, mode="wordset", rng=random.Random(3))
    assert len(exact) == 6       # 3! 순서
    assert len(wordset) == 1     # 단어 구성이 같으면 하나뿐


def test_keywords_spread_evenly():
    kws = [f"k{i}" for i in range(10)]
    names = g.generate_names("기본 상품", ",".join(kws), 100, picks=(2, 2), rng=random.Random(4))
    counts = [sum(k in n.split() for n in names) for k in kws]
    assert max(counts) - min(counts) <= 2


def test_names_respect_length():
    long_kw = ",".join("가" * 30 + str(i) for i in range(5))
    names = g.generate_names("기본", long_kw, 20, picks=(3, 3), rng=random.Random(5), max_len=100)
    assert all(len(n) <= 100 for n in names)


# ── 가격

@pytest.mark.parametrize("seed", range(20))
def test_prices_average_and_range(seed):
    p = g.generate_prices(15, 8900, 12900, 9900, 100, rng=random.Random(seed))
    assert all(8900 <= x <= 12900 and x % 100 == 0 for x in p)
    assert sum(p) / len(p) == pytest.approx(9900, abs=100 / 15 + 1)


def test_prices_same_and_bad_range():
    assert g.generate_prices(3, 1, 2, 5000, same=True) == [5000, 5000, 5000]
    with pytest.raises(ValueError):
        g.generate_prices(3, 8910, 8990, None, 100)


def test_distribute():
    assert g.distribute(5, ["A", "B"]) == ["A", "B", "A", "B", "A"]


# ── 상품 정보

def test_build_payload_and_template():
    s = {"category_id": 50000123, "tel": "010-1234-5678", "stock": 5, "delivery_fee": 4000,
         "free_over": 30000, "courier": "CJGLS", "display": False,
         "options": g.parse_options("빨강\t0\t3\n파랑\t1,000\t")}
    tpl = g.strip_notes(json.load(open(os.path.join(os.path.dirname(__file__), "..", "goguma_template.json"),
                                       encoding="utf-8")))
    p = g.build_payload(s, "이름", 9900, ["u1", "u2"], [], tpl)
    o = p["originProduct"]
    assert o["leafCategoryId"] == "50000123" and o["salePrice"] == 9900
    assert o["images"]["representativeImage"]["url"] == "u1"
    assert o["deliveryInfo"]["deliveryFee"]["deliveryFeeType"] == "CONDITIONAL_FREE"
    assert p["smartstoreChannelProduct"]["channelProductDisplayStatusType"] == "SUSPENSION"
    assert o["detailAttribute"]["productInfoProvidedNotice"]["etc"]["customerServicePhoneNumber"] == "010-1234-5678"
    assert "_메모" not in json.dumps(p, ensure_ascii=False)
    combos = o["optionInfo"]["optionCombinations"]
    assert combos[1] == {"optionName1": "파랑", "price": 1000, "stockQuantity": 5, "usable": True}


# ── 무료 추천

def test_suggest_from_search():
    items = [{"title": "<b>자수</b> 패치 다리미 부착 의류 수선", "category1": "패션잡화", "category2": "수선용품",
              "category3": "패치"},
             {"title": "자수 패치 의류 와펜 다리미", "category1": "패션잡화", "category2": "수선용품",
              "category3": "패치"},
             {"title": "와펜 패치 3개", "category1": "생활", "category2": "기타"}]
    path, kws = g.suggest_from_search(items, ["자수", "패치"])
    assert path == "패션잡화>수선용품>패치"
    assert set(kws) >= {"다리미", "의류", "와펜"} and "자수" not in kws
    cats = [{"id": "1", "wholeCategoryName": "패션잡화>수선용품>패치"}]
    assert g.match_category(path, cats)["id"] == "1"


# ── 가짜 네이버 서버로 API·작업 전체 확인

class Fake:
    secret = bcrypt.gensalt().decode()
    registered, fail_names, hang_names, uploads = [], set(), set(), 0


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def do_POST(self):
        raw = self.body()
        if self.path.endswith("/oauth2/token"):
            from urllib.parse import parse_qs
            q = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
            expect = bcrypt.hashpw(f"{q['client_id']}_{q['timestamp']}".encode(), Fake.secret.encode())
            import base64
            if base64.b64decode(q["client_secret_sign"]) != expect:
                return self.reply(400, {"message": "bad sign"})
            return self.reply(200, {"access_token": "T", "expires_in": 10800})
        assert self.headers["Authorization"] == "Bearer T"
        if self.path.endswith("/product-images/upload"):
            Fake.uploads += 1
            n = raw.count(b'name="imageFiles"')
            return self.reply(200, {"images": [{"url": f"https://img/{Fake.uploads}/{i}"} for i in range(n)]})
        if self.path.endswith("/v2/products"):
            p = json.loads(raw)
            name = p["originProduct"]["name"]
            if name in Fake.fail_names:
                return self.reply(400, {"message": "상품명에 쓸 수 없는 단어",
                                        "invalidInputs": [{"name": "name", "message": "금지어"}]})
            if name in Fake.hang_names:
                import time
                time.sleep(1.5)
            Fake.registered.append(p)
            n = len(Fake.registered)
            return self.reply(200, {"originProductNo": 1000 + n, "smartstoreChannelProductNo": 2000 + n})
        self.reply(404, {})


@pytest.fixture
def server():
    Fake.registered, Fake.fail_names, Fake.hang_names, Fake.uploads = [], set(), set(), 0
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/external"
    srv.shutdown()


def make_images(tmp_path, n):
    paths = []
    for i in range(n):
        p = tmp_path / f"img{i}.jpg"
        p.write_bytes(b"\xff\xd8fake")
        paths.append(str(p))
    return paths


def test_runner_end_to_end(server, tmp_path):
    clients = {s: g.NaverCommerce(f"id{s}", Fake.secret, base=server, timeout=1) for s in ("A", "B")}
    assert clients["A"].check()
    products = [{"name": n, "price": p} for n, p in zip(
        g.generate_names("하트 패치", "바지,의류,장식,보수", 6, rng=random.Random(0)),
        g.generate_prices(6, 9000, 11000, 10000, 100, rng=random.Random(0)))]
    Fake.fail_names = {products[2]["name"]}
    Fake.hang_names = {products[3]["name"]}
    s = {"category_id": 1, "tel": "010-0000-0000"}
    job = g.Job.create("테스트", products, s, ["A", "B"], make_images(tmp_path, 3), make_images(tmp_path, 1),
                       (0, 0), shuffle_images=True)
    events = []
    used = g.UsedNames()
    r = g.Runner(job, clients, on_event=lambda k, d: events.append((k, d)), used=used, template={},
                 sleep=lambda x: None)
    r.run()
    c = job.counts()
    assert c == {g.ST_OK: 4, g.ST_FAIL: 1, g.ST_UNKNOWN: 1, g.ST_WAIT: 0}
    assert "금지어" in job.d["items"][2]["result"]
    assert Fake.uploads == 4  # 스토어 2곳 × (상품 이미지 + 상세 이미지) 각각 한 번만
    reps = {p["originProduct"]["images"]["representativeImage"]["url"] for p in Fake.registered}
    assert all(u.endswith("/0") for u in reps)  # 대표 이미지는 섞이지 않음
    assert products[3]["name"] in used.names  # 확인 필요도 다시 안 씀
    assert products[2]["name"] not in used.names
    # 저장된 작업을 다시 읽어 실패만 다시 보내기
    Fake.fail_names = set()
    job2 = g.Job.load_all()[0]
    assert job2.retry_failed() == 1
    g.Runner(job2, clients, used=used, template={}, sleep=lambda x: None,
             on_event=lambda k, d: None).run()
    assert job2.counts()[g.ST_OK] == 5 and Fake.uploads == 4
    job2.export_csv("out.csv")
    job2.export_xlsx("out.xlsx")
    assert open("out.csv", encoding="utf-8-sig").read().count("\n") == 7


def test_runner_daily_cap_and_stop(server, tmp_path):
    clients = {"A": g.NaverCommerce("id", Fake.secret, base=server)}
    products = [{"name": f"상품 {i}", "price": 1000} for i in range(5)]
    job = g.Job.create("", products, {"category_id": 1, "tel": "1"}, ["A"], make_images(tmp_path, 1), [],
                       (0, 0), daily_cap=2)
    g.Runner(job, clients, template={}, sleep=lambda x: None, on_event=lambda k, d: None).run()
    assert job.counts()[g.ST_OK] == 2 and job.counts()[g.ST_WAIT] == 3 and job.d["state"] == "멈춤"

    job = g.Job.create("", products, {"category_id": 1, "tel": "1"}, ["A"], make_images(tmp_path, 1), [], (0, 0))
    r = g.Runner(job, clients, template={}, sleep=lambda x: None, on_event=lambda k, d: None,
                 daily=g.Daily("other_daily.json"))
    r.stop()
    r.run()
    assert job.counts()[g.ST_WAIT] == 5


def test_bad_secret(server):
    cli = g.NaverCommerce("id", bcrypt.gensalt().decode(), base=server)
    with pytest.raises(g.ApiError, match="연결 실패"):
        cli.check()
