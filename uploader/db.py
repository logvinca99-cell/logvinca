"""기록 저장소 (data/inventory.db, SQLite).

sources   원본 상품 (인벤토리). 상품명(완전히 같음)으로 구분하고(source_key), 같은 상품명은 다시 넣지 않는다(덮어쓰지 않음).
          엑셀의 판매자코드는 seller_code에 참고로만 둔다 (스토어마다 바뀌므로 구분에 쓰지 않음).
          엑셀 한 줄 전체는 압축해서 data에 둔다 (상품 하나 약 2~3KB).
names     상품명 후보. norm(정규화한 이름)이 표 전체에서 UNIQUE → 모든 스토어에서 이름이 겹치지 않음.
          listing_id가 있으면 그 등록에 쓰인 이름.
stores    스마트스토어 (API 키, 한도, 짧은 코드)
listings  어떤 원본을 어느 스토어에 어떤 이름·가격으로 올리는지 (스토어+원본은 한 줄)
          내렸다가 다시 올리면 같은 줄의 회차(round)가 올라가고, 지난 회차는 listing_history에 남는다.
          스토어에 등록하는 판매자 관리코드는 '스토어코드-원본번호-회차' (예: S07-0012345-2)
plans     한 번에 만든 등록 묶음
runs      [등록 시작]을 누를 때마다 한 줄
images    원본 이미지 주소 → 네이버 이미지 주소. scope는 스토어 번호 (상세 이미지는 0: 모든 스토어 공용)
imports   엑셀 불러오기 기록
orders    판매 이력 (판매 현황 파일 넣기 — 예전 네이버 주문 기록 포함). 복사본(listing)과 맞춰 sold_count를 센다.
잠금      listings.locked=1이면 최신화·내리기로 지우지 않는다.
          locked = 직접 잠금(manual_lock) 또는 (설정 lock_sold이고 실제 판매 > 0)
          실제 판매 = 취소·반품을 뺀 주문 (설정 lock_canceled_too면 취소·반품만 있어도 잠금)
          판매 이력이 있는 복사본은 최신화·내리기로 지우지 않는다.

등록 상태(listings.status)            할 일(listings.op, planned·fail일 때 의미)
    planned  할 일이 있음 (대기)          create   새로 등록
    queued   이번 실행에서 차례를 기다림    refresh  네이버에서 지우고 같은 내용으로 다시 등록 (최신화)
    running  처리 중                      delete   네이버에서 지움 (내리기)
    success  네이버에 올라가 있음 (판매 중)
    fail     실패 (다시 시도 가능)
    deleted  내림 (네이버에서 지움). 다시 계획하면 같은 줄이 다음 회차로 살아난다.
"""

import copy
import json
import os
import re
import sqlite3
import threading
import time
import zlib

from . import config

# 스토어 상품 한도: 이 다섯 가지 중 하나, 0 = 정하지 않음 (한도 확인 없이 합계만 보임)
CAP_LEVELS = (1000, 5000, 10000, 20000, 50000)
# 네이버 판매 상태 중 상품 한도에 들어가는 것 (설정 '상품 한도에 들어가는 판매 상태'로 바꿈)
CAP_STATE_KEYS = ("SALE", "WAIT", "OUTOFSTOCK", "SUSPENSION")


def cap_states():
    v = config.load().get("cap_states")
    return {k for k in (v if isinstance(v, list) else config.DEFAULTS["cap_states"]) if k in CAP_STATE_KEYS}


def store_usage(r, cu, states):
    """스토어 자리 계산 (스토어 화면·복사·보내기 모두 이 값).
    판매 상태별 수는 마지막 연결 확인 때 센 수(naver_status, 스마트스토어 채널 상태 · 같은 원상품은 한 번).
    판매 중 = 그때 네이버 판매 중(SALE) 수 + 그 뒤 업스타가 올려 지금 올라가 있는 수 − 그때 있던 것 중 그 뒤 지운 수 (업스타·맞춤 상품).
    판매중지·품절·판매금지 등은 판매 중에 절대 안 들어감.
    고구마 = 판매 중 가운데 전시중지 — 판매 중에 이미 들어 있음. 직접 넣은 고구마 수는 고구마 숫자만 바꾸고 판매 중·합계는 바꾸지 않음.
      지금 쓰는 자리(네이버) = 한도에 들어가는 상태(설정, 기본 판매 중·판매대기·품절)의 합
      업스타 포함 사용 자리 = 지금 쓰는 자리 + 올릴 예정(업스타 대기)
      남은 자리 = 상품 한도 − 업스타 포함 사용 자리 (한도를 정하지 않았으면 없음 = 막지 않음)"""
    st = {}
    try:
        st = json.loads(r.get("naver_status") or "{}") or {}
    except ValueError:
        st = {}
    checked = r["naver_count"] is not None
    by = {k: int(v or 0) for k, v in st.items() if not k.startswith("_") and isinstance(v, (int, float))} if checked else {}
    cnt = {k: by.get(k, 0) for k in CAP_STATE_KEYS}
    other = {k: v for k, v in by.items() if k not in CAP_STATE_KEYS and v}   # 판매금지·승인대기·판매종료 … (상태 이름 그대로)
    old = checked and not by and "_total" not in st   # 상태별 수가 없는 예전 확인: 판매 상태를 모름 (다시 확인 필요)
    if old:
        cnt["SALE"] = int(r["naver_count"] or 0)
    disp_known = bool(st.get("_disp_field")) or any(k.startswith("_disp_") and k != "_disp_field" for k in st)   # 전시 상태를 받았나
    if checked:   # 고구마 자동 = 판매 중이면서 전시중지
        auto = int(st.get("_sale_disp_SUSPENSION") or 0) if disp_known else 0
        delta = r["n_added_since"] - r["n_removed_since"] + cu["added"] - cu["removed"] + int(st.get("_adj") or 0)
    else:   # 연결 확인 전: 업스타가 올린 것(맞춤 상품 포함)만 판매 중으로
        auto, delta = 0, r["n_live"] + cu["live"]
    base = cnt["SALE"]
    cnt["SALE"] = max(0, base + delta)
    goguma = r["goguma_manual"] if r["goguma_manual"] is not None else auto
    naver_used = sum(cnt[k] for k in CAP_STATE_KEYS if k in states)
    cap = r["capacity"] if r["capacity"] in CAP_LEVELS else 0
    r["capacity"] = cap
    r["cap_set"] = bool(cap)
    r["n_custom"] = cu["live"]
    r["goguma"] = goguma
    r["cnt"] = {"sale": cnt["SALE"], "wait": cnt["WAIT"], "oos": cnt["OUTOFSTOCK"], "susp": cnt["SUSPENSION"],
                "other": sum(other.values()), "others": other,
                "goguma": goguma, "goguma_auto": auto, "goguma_known": disp_known or not checked,
                "disp_susp_all": int(st.get("_disp_SUSPENSION") or 0), "old_check": old,
                "states": [k for k in CAP_STATE_KEYS if k in states], "base_sale": base, "delta": delta}
    r["on_naver"] = naver_used                     # 지금 쓰는 자리 (네이버)
    r["used"] = naver_used + r["n_pending"]        # 업스타 포함 사용 자리
    r["free"] = max(0, cap - r["used"]) if cap else None   # 남은 자리 (None = 한도 안 정함 → 막지 않음)
    r["over"] = max(0, r["used"] - cap) if cap else 0


def room(s):
    """복사·보내기·다시 올리기에서 쓸 남은 자리 (한도 안 정함이면 끝없음)."""
    return float("inf") if s.get("free") is None else s["free"]

DB_PATH = os.path.join(config.DATA_DIR, "inventory.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,              -- products / names
    file_name TEXT NOT NULL,
    created_at REAL NOT NULL,
    total INTEGER NOT NULL DEFAULT 0,
    added INTEGER NOT NULL DEFAULT 0,
    updated INTEGER NOT NULL DEFAULT 0,
    skipped INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT NOT NULL UNIQUE,
    seller_code TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    price INTEGER NOT NULL,
    category TEXT NOT NULL,
    thumb TEXT NOT NULL,
    option_count INTEGER NOT NULL,
    image_count INTEGER NOT NULL,
    has_video INTEGER NOT NULL,
    tags TEXT NOT NULL DEFAULT '',
    data BLOB NOT NULL,
    errors TEXT NOT NULL DEFAULT '[]',
    warnings TEXT NOT NULL DEFAULT '[]',
    valid INTEGER NOT NULL,
    n_listings INTEGER NOT NULL DEFAULT 0,   -- 이 원본이 차지한 스토어 수 (내림 포함)
    n_success INTEGER NOT NULL DEFAULT 0,    -- 그중 네이버에 올라가 있는 수
    n_free_names INTEGER NOT NULL DEFAULT 0, -- 아직 안 쓴 이름 후보 수
    import_id INTEGER,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS sources_cat ON sources(category);
CREATE INDEX IF NOT EXISTS sources_listings ON sources(n_listings);
CREATE INDEX IF NOT EXISTS sources_price ON sources(price);
CREATE INDEX IF NOT EXISTS sources_name ON sources(name);
CREATE INDEX IF NOT EXISTS sources_seller ON sources(seller_code);
CREATE TABLE IF NOT EXISTS names (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    norm TEXT NOT NULL UNIQUE,
    origin TEXT NOT NULL,            -- original / ready / adopt / ctx / ai / shuffle / import / manual / old(없앤 예전 방식, 이미 붙은 이름)
    listing_id INTEGER,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS names_source ON names(source_id, listing_id);
CREATE TABLE IF NOT EXISTS stores (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    code TEXT NOT NULL DEFAULT '',          -- 판매자 관리코드 앞자리 (비우면 S + 번호)
    client_id TEXT NOT NULL DEFAULT '',
    client_secret TEXT NOT NULL DEFAULT '',
    store_url TEXT NOT NULL DEFAULT '',
    as_phone TEXT NOT NULL DEFAULT '',
    capacity INTEGER NOT NULL DEFAULT 10000,
    naver_count INTEGER,             -- 마지막 확인 때 네이버에 있던 상품 수
    naver_count_at REAL,
    orders_synced_to REAL,               -- 판매 이력을 여기까지 앎 (파일·확인 완료)
    enabled INTEGER NOT NULL DEFAULT 1,
    memo TEXT NOT NULL DEFAULT '',
    importer TEXT NOT NULL DEFAULT '',      -- 원산지 수입사 (비우면 설정 틀 '{store}협력사')
    tpl_top_html TEXT NOT NULL DEFAULT '',  -- 상세페이지 상단 (HTML)
    tpl_bottom_html TEXT NOT NULL DEFAULT '',
    tpl_customs TEXT NOT NULL DEFAULT '',   -- 관부가세 코드 (비우면 설정값)
    tpl_price_pct REAL,                     -- 스토어 가격 차이 % (기준 가격 대비, 비우면 0)
    tpl_discount_pct REAL,                  -- 표시 할인율 % (비우면 할인 없이 기준 가격 그대로)
    wm_text TEXT NOT NULL DEFAULT '',       -- 워터마크 글자 (비우면 스토어 이름, 로고 PNG가 있으면 로고)
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS businesses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,                     -- 사업자 이름 (상호)
    reg_no TEXT NOT NULL DEFAULT '',        -- 사업자등록번호 (메모용)
    memo TEXT NOT NULL DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    plan_id INTEGER REFERENCES plans(id) ON DELETE SET NULL,
    name_id INTEGER UNIQUE,                 -- 바꾼 상품명 (names). 비어 있으면 아직 원본 상품명 → '이름 변경 필요', 등록 안 함
    name TEXT NOT NULL,
    price INTEGER NOT NULL,
    status TEXT NOT NULL,
    op TEXT NOT NULL DEFAULT 'create',
    round INTEGER NOT NULL DEFAULT 1,
    seller_code TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL DEFAULT '',
    origin_no TEXT NOT NULL DEFAULT '',     -- 비어 있지 않으면 지금 네이버에 올라가 있음
    channel_no TEXT NOT NULL DEFAULT '',
    registered_at REAL,                     -- 이번 회차를 올린 때
    deleted_at REAL,
    sold_count INTEGER NOT NULL DEFAULT 0,  -- 판매 수량 (취소·반품 뺀 실제 판매, 모든 회차 합)
    cancel_count INTEGER NOT NULL DEFAULT 0, -- 취소·반품 수량
    last_sold_at REAL,
    manual_lock INTEGER NOT NULL DEFAULT 0, -- 직접 잠금
    locked INTEGER NOT NULL DEFAULT 0,      -- 지금 잠김 (직접 잠금 또는 판매 이력으로 자동 잠금) → 지우지 않음
    lock_note TEXT NOT NULL DEFAULT '',
    seconds REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(store_id, source_id)
);
CREATE INDEX IF NOT EXISTS listings_status ON listings(status, store_id);
CREATE INDEX IF NOT EXISTS listings_plan ON listings(plan_id);
CREATE INDEX IF NOT EXISTS listings_source ON listings(source_id);
CREATE TABLE IF NOT EXISTS listing_history (
    id INTEGER PRIMARY KEY,
    listing_id INTEGER NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
    round INTEGER NOT NULL,
    name TEXT NOT NULL,
    price INTEGER NOT NULL,
    seller_code TEXT NOT NULL,
    origin_no TEXT NOT NULL,
    channel_no TEXT NOT NULL,
    registered_at REAL,
    deleted_at REAL NOT NULL,
    reason TEXT NOT NULL            -- refresh / delete
);
CREATE INDEX IF NOT EXISTS history_listing ON listing_history(listing_id);
CREATE INDEX IF NOT EXISTS history_channel ON listing_history(channel_no);
CREATE TABLE IF NOT EXISTS nv_leftover (      -- [네이버 상태 확인]에서 찾은 '남아 있는 예전 상품' (스토어마다 확인 때 새로 씀)
    id INTEGER PRIMARY KEY,
    store_id INTEGER NOT NULL,
    kind TEXT NOT NULL,             -- old: 지난 회차 번호가 아직 네이버에 있음 / unknown: 업스타 판매자 관리코드인데 업스타가 모르는 상품
    listing_id INTEGER,
    name TEXT NOT NULL DEFAULT '',
    origin_no TEXT NOT NULL DEFAULT '',
    channel_no TEXT NOT NULL DEFAULT '',
    cur_channel TEXT NOT NULL DEFAULT '',
    seller_code TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT '',
    reg_at REAL,
    found_at REAL NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS leftover_store ON nv_leftover(store_id);
CREATE TABLE IF NOT EXISTS orders (
    order_key TEXT PRIMARY KEY,          -- 상품주문번호 (파일이면 파일 기준으로 만든 값)
    store_id INTEGER,
    listing_id INTEGER,
    channel_no TEXT NOT NULL DEFAULT '',
    origin_no TEXT NOT NULL DEFAULT '',
    seller_code TEXT NOT NULL DEFAULT '',
    product_name TEXT NOT NULL DEFAULT '',
    quantity INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT '',
    ordered_at REAL,
    source TEXT NOT NULL,                -- naver / file
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_listing ON orders(listing_id);
CREATE TABLE IF NOT EXISTS order_imports (   -- 넣은 판매 이력 파일 (잘못 넣었으면 파일째 되돌리기)
    id INTEGER PRIMARY KEY,
    file TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    rows INTEGER NOT NULL DEFAULT 0,
    new INTEGER NOT NULL DEFAULT 0,
    matched INTEGER NOT NULL DEFAULT 0,
    guessed INTEGER NOT NULL DEFAULT 0,      -- 예전에 넣어 넣은 때로 묶은 것
    undone_at REAL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    started_at REAL NOT NULL,
    ended_at REAL,
    total INTEGER NOT NULL,
    stores INTEGER NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 0,
    fail INTEGER NOT NULL DEFAULT 0,
    images INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS images (
    scope INTEGER NOT NULL,
    src TEXT NOT NULL,
    naver_url TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY(scope, src)
);
"""


def pack(row):
    return zlib.compress(json.dumps(row, ensure_ascii=False, default=str).encode(), 6)


def unpack(blob):
    return json.loads(zlib.decompress(blob).decode())


class DB:
    def __init__(self, path=DB_PATH):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.lock = threading.RLock()
        self._path = path
        self._init_readers()
        self.c = sqlite3.connect(path, check_same_thread=False, timeout=30)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA synchronous=NORMAL")
        self.c.execute("PRAGMA foreign_keys=ON")
        self.c.execute("PRAGMA cache_size=-65536")  # 64MB
        self._migrate_columns()
        self.c.executescript(SCHEMA)
        self._migrate_columns()   # 새로 만든 db: SCHEMA에 없는 나중에 더한 열도 붙인다
        self._migrate_data()
        self._remove_dropped(os.path.dirname(path))
        from . import activity, adopt, baseprice, clean, ctxkw, eye, kipris, lexicon, trash
        clean.ensure(self)
        baseprice.ensure(self)
        from . import srcedit
        srcedit.ensure(self)
        adopt.ensure(self)
        eye.ensure(self)
        from . import custom
        custom.ensure(self)
        lexicon.ensure(self)
        kipris.ensure(self)
        ctxkw.ensure(self)
        activity.ensure(self)
        trash.ensure(self)
        from . import dups
        dups.ensure(self)   # 중복 골라내기: 비교 열쇠 열·색인·'중복 아님' 표
        from . import apiuse
        apiuse.ensure(self)
        # 상품 한도는 다섯 가지 중 하나 — 그 밖의 값(예전에 직접 넣은 수)은 '정하지 않음'(0)으로
        self.c.execute(f"UPDATE stores SET capacity=0 WHERE capacity NOT IN ({','.join(map(str, CAP_LEVELS))})")
        self._rename_price_terms()
        self._import_methods()
        # 판매 이력 '마지막 확인'이 없던 예전 스토어: 이어 받기 시각으로 한 번 채움
        self.c.execute("UPDATE stores SET sales_checked_at=orders_synced_to WHERE sales_checked_at IS NULL AND orders_synced_to IS NOT NULL")
        # 없앤 옵션표 모양을 고른 스토어 → 가장 가까운 모양
        self.c.execute("UPDATE stores SET tpl_opt_style='a' WHERE tpl_opt_style='b'")
        self.c.execute("UPDATE stores SET tpl_opt_style='basic' WHERE tpl_opt_style='original'")
        self._order_imports_backfill()
        self._drop_removed()
        self._busy_name_guard()
        self._orders_from_init()
        self._name_keys()
        # 프로그램이 등록 도중 꺼졌으면 남은 상태를 되돌린다.
        self.c.execute("UPDATE listings SET status='fail', stage='', message='프로그램이 등록 도중 종료됨' "
                       "WHERE status='running'")
        self.c.execute("UPDATE listings SET status='planned', stage='' WHERE status='queued'")
        self.c.execute("UPDATE runs SET ended_at=started_at WHERE ended_at IS NULL")
        # 복사본 집계(스토어별 상태 수)를 빠르게 하는 색인
        self.c.execute("CREATE INDEX IF NOT EXISTS listings_store_stat ON listings(store_id, status, origin_no)")
        # 원본 상품 화면 '복사·업로드' 칸(원본마다 올라간 복사본 수)을 복사본 표만 읽어 빠르게 세는 색인
        self.c.execute("CREATE INDEX IF NOT EXISTS listings_src_stat ON listings(source_id, status, origin_no)")
        self.c.commit()
        self._optimize()

    # ── 속도: 읽기 전용 연결 묶음 · 짧은 집계 캐시 · 조회 계획 통계

    _READ_MAX = 4   # 읽기 연결 최대 수 (연결마다 캐시 최대 64MB)

    def _init_readers(self):
        self._path = getattr(self, "_path", None)
        self._readers, self._n_readers = [], 0
        self._rcond = threading.Condition()
        self._cache, self._cache_lock = {}, threading.Lock()

    def _reader(self):
        """읽기 전용 연결 하나 빌리기 (WAL이라 쓰는 중에도 읽을 수 있음). 없으면 최대 _READ_MAX개까지 새로 만듦."""
        with self._rcond:
            while True:
                if self._readers:
                    return self._readers.pop()
                if self._n_readers < self._READ_MAX:
                    self._n_readers += 1
                    break
                self._rcond.wait(5)
        try:
            c = sqlite3.connect(self._path, check_same_thread=False, timeout=30, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA query_only=ON")
            c.execute("PRAGMA cache_size=-65536")
            return c
        except Exception:
            with self._rcond:
                self._n_readers -= 1
                self._rcond.notify()
            raise

    def _give_back(self, c):
        with self._rcond:
            self._readers.append(c)
            self._rcond.notify()

    _READ_SQL = re.compile(r"\s*(SELECT|WITH)\b", re.I)

    def cached(self, key, fn, ttl=15):
        """집계 결과를 잠깐 기억: 그 사이 db에 쓴 것이 하나도 없고(쓰기 연결의 바뀐 줄 수가 같음) ttl초 안이면 다시 계산하지 않는다.
        돌려주는 값은 복사본(받은 쪽이 고쳐도 캐시는 그대로)."""
        gen, now = self.c.total_changes, time.time()
        with self._cache_lock:
            hit = self._cache.get(key)
        if hit and hit[0] == gen and now - hit[1] < ttl:
            return copy.deepcopy(hit[2])
        val = fn()
        with self._cache_lock:
            self._cache[key] = (gen, now, val)
        return copy.deepcopy(val)

    def _optimize(self):
        """조회 계획 통계: 가볍게 PRAGMA optimize, 통계가 한 번도 없으면 뒤에서 한 번 ANALYZE (시작을 늦추지 않음)."""
        try:
            self.c.execute("PRAGMA analysis_limit=400")
            self.c.execute("PRAGMA optimize")
            has = self.c.execute("SELECT 1 FROM sqlite_master WHERE name='sqlite_stat1'").fetchone()
        except sqlite3.Error:
            return
        if has:
            return

        def bg():
            time.sleep(15)
            try:
                c = sqlite3.connect(self._path, timeout=60)
                c.execute("PRAGMA analysis_limit=400")
                c.execute("ANALYZE")
                c.commit()
                c.close()
            except sqlite3.Error:
                pass
        threading.Thread(target=bg, daemon=True).start()

    # 예전 버전의 db에 새 열을 더한다 (SCHEMA의 CREATE는 이미 있는 표를 바꾸지 않으므로).
    NEW_COLUMNS = {
        "sources": [("seller_code", "TEXT NOT NULL DEFAULT ''"),
                    # 업스타 기준상품명에 상표 단어가 있을 때 고른 처리: drop(빼고 만들기, 기본) / allow(무시하고 넣어 만들기) / skip(건너뛰기)
                    ("mark_mode", "TEXT NOT NULL DEFAULT ''"),
                    # 직접 고른 네이버 카테고리 (인증 때문에 안 올라가는 카테고리 등) — 엑셀 카테고리 대신 이것으로 검사·등록.
                    # 엑셀을 다시 불러와도 남음
                    ("category_fix", "TEXT NOT NULL DEFAULT ''"),
                    # 생활화학/살생물제 인증 판정: tool(물건 → '인증 대상 아님'으로 올림) / chemical(화학제품 → 등록 보류) / unclear
                    ("chem_judge", "TEXT NOT NULL DEFAULT ''"), ("chem_reason", "TEXT NOT NULL DEFAULT ''"),
                    # 원본·복사본 모두 삭제: 판매 중인 복사본을 다 내리면 원본을 휴지통으로
                    ("drop_pending", "INTEGER NOT NULL DEFAULT 0"),
                    # 출처 태그 '|태그1|태그2|' (어디서·언제 가져왔는지: 수집 스토어, 날짜, 직접 적은 루트) — 엑셀 '상품태그'와 다름
                    ("src_tags", "TEXT NOT NULL DEFAULT ''"),
                    # 눈검수(복사본 화면 썸네일 그리드)로 본 때 — 원본 기준이라 다른 스토어 복사본에도 '본 것'으로
                    ("eye_at", "REAL"),
                    # 판매 중 상품 연결로 들어온 원본 (원본 이름 없음 — 올라가 있던 이름이 원본 자리)
                    ("adopted", "INTEGER NOT NULL DEFAULT 0"),
                    # 대표 이미지 주소 열쇠 (원본 파일 올릴 때 겹침 확인용 — 원본 구분에는 안 씀)
                    ("img_key", "TEXT NOT NULL DEFAULT ''"),
                    # 기준 가격(기준 가격)가 어디서 왔나: file 처음 원본 파일 / adopt 판매 중 상품 연결(그 스토어 손님 가격) / manual 직접 수정
                    ("price_src", "TEXT NOT NULL DEFAULT ''"), ("price_at", "REAL")],
        "stores": [("code", "TEXT NOT NULL DEFAULT ''"), ("orders_synced_to", "REAL"),
                   # 워터마크 스토어별 덮어쓰기 (비우면 설정 공통값): 위치(9곳·custom), 직접 위치 가운데 점 x·y %, 크기 %, 투명도 0~1, 여백 %
                   ("wm_pos", "TEXT NOT NULL DEFAULT ''"), ("wm_x", "REAL"), ("wm_y", "REAL"), ("wm_size", "REAL"),
                   ("wm_opacity", "REAL"), ("wm_margin", "REAL"),
                   # 네이버 상태 확인(스토어 상품 목록)을 마지막으로 끝낸 때, 마지막 자동 확인 실패 이유('' = 실패 없음)
                   ("nv_checked_at", "REAL"), ("nv_check_err", "TEXT NOT NULL DEFAULT ''"),
                   # 자동 네이버 상태 확인을 마지막으로 시도한 때 (실패해도 — 이 시간 안에는 다시 안 함), 시간당 한도로 멈춘 스토어가 풀리는 때
                   ("nv_tried_at", "REAL"), ("quota_until", "REAL"),
                   # 판매 이력을 마지막으로 확인한 때 (판매 현황 파일 넣음·[판매 이력 확인 완료]) — 이게 유효 시간 안이어야 지움
                   ("sales_checked_at", "REAL"),
                   # 판매 이력을 빈틈없이 아는 처음 시각 (여기부터 orders_synced_to까지는 판매 이력을 다 앎 — 파일·확인 완료로 정함)
                   ("orders_from", "REAL"),
                   ("memo_at", "REAL"),   # 스토어 메모를 고친 때 (스토어 화면 카드에서 바로 적음)
                   ("wm_text", "TEXT NOT NULL DEFAULT ''"), ("importer", "TEXT NOT NULL DEFAULT ''"),
                   # 스토어 템플릿: 상세 상단·하단(HTML), 관부가세 코드, 스토어 가격 차이 %, 표시 할인율 % (비우면 설정 공통값)
                   ("tpl_top_html", "TEXT NOT NULL DEFAULT ''"), ("tpl_bottom_html", "TEXT NOT NULL DEFAULT ''"),
                   ("tpl_customs", "TEXT NOT NULL DEFAULT ''"), ("tpl_price_pct", "REAL"), ("tpl_discount_pct", "REAL"),
                   # 출고지·반품지 (네이버 판매자센터 주소록 번호, 비우면 판매자센터 기본 주소)
                   ("tpl_ship_addr", "INTEGER"), ("tpl_return_addr", "INTEGER"),
                   # 상세 옵션표 모양(convert.OPTION_STYLES)·강조색 — 비우면 설정 공통값
                   ("tpl_opt_style", "TEXT NOT NULL DEFAULT ''"), ("tpl_opt_color", "TEXT NOT NULL DEFAULT ''"),
                   # 스토어 꾸미기 (decor.py, JSON): 썸네일 테두리·글자 워터마크, 상단·하단 글 그림, 상세 중간 워터마크 — 모두 기본 꺼짐
                   ("tpl_deco", "TEXT NOT NULL DEFAULT ''"),
                   # 스토어 대표색 (#RRGGBB, 비우면 설정 공통 옵션표 색) — 꾸미기·옵션표 색 칸의 기본값. 처음 생길 때 옵션표 색을 옮겨 옴
                   ("tpl_brand", "TEXT NOT NULL DEFAULT ''"),
                   # 사업자 묶음과 순서 (사업자 하나에 스토어 최대 3개)
                   ("business_id", "INTEGER"), ("sort", "INTEGER NOT NULL DEFAULT 0"),
                   # 연결 확인 때 받은 전시중지(고구마)를 뺀 수·전시중지 수, 고구마 수를 직접 넣으면 그 값
                   ("naver_sale", "INTEGER"), ("naver_suspended", "INTEGER"), ("goguma_manual", "INTEGER"),
                   ("naver_status", "TEXT NOT NULL DEFAULT ''"),   # 연결 확인 때 센 상태별 수 (JSON)
                   # 지금 출고 형태 표시: '' 아직 안 정함 · overseas 해외(파란색) · domestic 국내(초록색). 표시만 하고 등록 내용은 바꾸지 않음
                   ("ship_region", "TEXT NOT NULL DEFAULT ''"),
                   ("chrome_profile", "TEXT NOT NULL DEFAULT ''"),   # 판매자센터를 열 크롬 프로필 폴더 이름 (예: Profile 3)
                   # 이 스토어 자동 작업 멈춤 (켜면 업스타가 이 스토어로는 아무 요청도 보내지 않음 — 남은 건은 대기)
                   ("auto_paused", "INTEGER NOT NULL DEFAULT 0"),
                   # 네이버가 이 앱을 시간당 몇 회로 묶은 것을 본 때 (429 + gncp-gw-quota-period: HOURS) — 이때는 자동으로 다시 하지 않음
                   ("token_limited", "REAL"),
                   ("nv_quota", "TEXT NOT NULL DEFAULT ''"),   # 마지막 429 때 네이버 한도 머리글 (JSON)
                   ("conn_err", "TEXT NOT NULL DEFAULT ''"), ("conn_err_at", "REAL")],   # 마지막 연결 확인 실패 (성공하면 지움)
        # AI 이름 A·B 양식 (만들 때 정해짐 — A는 1번째 복사본용, B는 양식이 조금 다름). 비면 만든 순서로 짐작
        "names": [("variant", "TEXT NOT NULL DEFAULT ''")],
        # 주문 파일로 들어온 주문의 파일(order_imports) · 판매 이력 무시(복사본 잠금 풀기 — 판매 수·잠금에서 뺌, 되돌릴 수 있음)
        "orders": [("import_id", "INTEGER"), ("ignored", "INTEGER NOT NULL DEFAULT 0"), ("ignored_at", "REAL")],
        # 원본을 넣은 방법: collect(수집 상품 넣기) · ready(이름 완성 상품 넣기) · adopt(판매 중 상품 연결), 올린 파일 이름 그대로,
        # 연결한 스토어(판매 중 상품 연결), 거쳐 온 곳(상세 정리)
        "imports": [("method", "TEXT NOT NULL DEFAULT ''"), ("file", "TEXT NOT NULL DEFAULT ''"),
                    ("store_name", "TEXT NOT NULL DEFAULT ''"), ("via", "TEXT NOT NULL DEFAULT ''")],
        "listings": [("sale_shown", "INTEGER"),
                     ("marketing_link", "TEXT NOT NULL DEFAULT ''"),   # 판매자센터에서 만든 마케팅 링크 (붙여넣어 저장)
                     # 판매 중 상품 연결로 들어온 복사본 (가져오기 되돌리기 대상 구분용 — 가격 계산은 다른 복사본과 같음)
                     ("linked", "INTEGER NOT NULL DEFAULT 0"),
                     # 연결 확인 때 읽은 네이버 손님 가격 (업스타 가격은 바꾸지 않음 — 다르면 '가격 확인 필요'로 알림)
                     ("nv_price", "INTEGER"),
                     # 네이버 상태 (스토어처럼): 판매 상태 SALE·OUTOFSTOCK·SUSPENSION(판매중지)·PROHIBITION(판매금지)… · GONE(스토어에 없음),
                     # 전시 상태 ON·SUSPENSION(전시중지), 확인한 때 — 가져올 때·최신화 직전·'네이버 상태 확인'으로 채움
                     ("nv_status", "TEXT NOT NULL DEFAULT ''"), ("nv_disp", "TEXT NOT NULL DEFAULT ''"), ("nv_at", "REAL"),
                     ("sold_count", "INTEGER NOT NULL DEFAULT 0"), ("last_sold_at", "REAL"),
                     ("cancel_count", "INTEGER NOT NULL DEFAULT 0"), ("manual_lock", "INTEGER NOT NULL DEFAULT 0"),
                     ("locked", "INTEGER NOT NULL DEFAULT 0"), ("lock_note", "TEXT NOT NULL DEFAULT ''"),("op", "TEXT NOT NULL DEFAULT 'create'"), ("round", "INTEGER NOT NULL DEFAULT 1"),
                     ("seller_code", "TEXT NOT NULL DEFAULT ''"), ("registered_at", "REAL"), ("deleted_at", "REAL"),
                     # 회차 초기화: 판매 중·내린 건을 다음에 다시 올릴 때 회차를 +1 하지 않고 1회차로
                     ("round_reset", "INTEGER NOT NULL DEFAULT 0"),
                     # 상품명 바꾸기(AI 키워드)를 눌렀는데 키워드가 아직 오는 중 → 오면 이 복사본 이름을 바꿈
                     ("ctx_wait", "INTEGER NOT NULL DEFAULT 0"),
                     # 최신화·다시 올리기에서 네이버 지우기를 시작한 때 (지운 뒤 끊겨도 다시 시도 때 '이미 지움'으로 이어감)
                     ("del_mark", "REAL"),
                     # 네이버 가격 바꾸기 대기: 바꿀 손님 가격 (성공하면 비움 · 실패·미시작이면 남아 다시 시도)
                     ("price_push", "INTEGER"),
                     # 네이버 상품명 바꾸기 대기: 바꿀 이름(names.id) (성공하면 이 이름으로 바뀌고 비움)
                     ("name_push", "INTEGER"),
                     # 네이버 상세 바꾸기 대기: 원본 상세를 고친 때 (판매 중 복사본의 상세만 바꿈 — 성공·최신화하면 비움)
                     ("detail_push", "REAL"),
                     # 그때 함께 보낼 것: '' 상세만 · 'img' 상세+대표·추가 이미지 · 'img,info' + 브랜드·제조사·모델명 ([스스에 업스타 상세·사진 덮어쓰기])
                     ("push_opt", "TEXT NOT NULL DEFAULT ''"),
                     # 중단으로 처리하지 않고 원래 상태로 돌린 때·그때 걸려 있던 할일 (복사본 화면 '방금 중단 … [다시 고르기]')
                     ("stop_at", "REAL"), ("stop_op", "TEXT NOT NULL DEFAULT ''")],
    }

    # 없앤 기능이 남긴 칸·기록 (가격 도둑방지 bait_*, 가격 흔들기 tpl_jitter_*·price_seed, 모바일 할인 목록, 네이버 키워드 core_kw·kw_at)
    REMOVED_COLUMNS = {"listings": ("bait_want", "bait", "bait_state", "bait_note", "bait_restored_at", "price_fixed", "opt_fixed"),
                       "sources": ("price_seed", "core_kw", "core_manual", "kw_at"), "stores": ("tpl_jitter_min", "tpl_jitter_max", "sales_mode", "mail_to", "month_limit")}

    def _drop_removed(self):
        have = {r[1] for r in self.c.execute("PRAGMA table_info(listings)")}
        if "price_fixed" in have:   # 예전 '가격 고정'(연결 복사본): 연결 표시는 linked로, 그때 손님 가격(네이버에서 읽어 맞춰 둔 값)은 nv_price로
            self.c.execute("UPDATE listings SET linked=1 WHERE price_fixed=1")
            self.c.execute("""UPDATE listings SET nv_price=price WHERE price_fixed=1 AND origin_no!='' AND status!='deleted'
                AND nv_price IS NULL""")
            self.c.commit()
        self.c.execute("DROP INDEX IF EXISTS sources_core")   # core_kw 칸을 지우기 전에
        for t, cols in self.REMOVED_COLUMNS.items():
            have = {r[1] for r in self.c.execute(f"PRAGMA table_info({t})")}
            for col in cols:
                if col in have:
                    try:
                        self.c.execute(f"ALTER TABLE {t} DROP COLUMN {col}")
                    except sqlite3.Error:
                        pass   # 오래된 SQLite면 칸만 남음 (쓰지 않음)
        try:
            self.c.execute("""DELETE FROM activity WHERE kind IN ('mail', 'mail_handled', 'keywords', 'keywords_off', 'source_aiwords',
                'source_core', 'lexicon') OR (kind='names' AND title LIKE '재조합%')""")
        except sqlite3.Error:
            pass
        # 없앤 이름 조합 방식: 안 쓴 후보는 지우고, 복사본에 붙었던(올린) 이름은 '예전 상품명'으로 남김
        dropped_names = self.c.execute("""DELETE FROM names WHERE origin='recombine' AND listing_id IS NULL
            AND id NOT IN (SELECT name_id FROM listings WHERE name_id IS NOT NULL)""").rowcount
        self.c.execute("UPDATE names SET origin='old' WHERE origin='recombine'")
        # 없앤 우리말샘 받기: 받아 둔 유의어 묶음·'사전에 없음' 확인 결과
        try:
            n = self.c.execute("DELETE FROM word_groups WHERE source='opendict'").rowcount
            self.c.execute("DELETE FROM word_dict WHERE in_dict=0")
            if n:
                self.c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('lexicon_version', ?)", (str(time.time()),))
        except sqlite3.Error:
            pass
        try:
            self.c.execute("DELETE FROM adopt_item WHERE kind='mobile_disc'")
        except sqlite3.Error:
            pass
        self.c.commit()
        if dropped_names:
            self.recount_sources()   # 안 쓴 이름 후보 수

    def _busy_name_guard(self):
        busy = "(SELECT id FROM listings WHERE status IN ('queued','running'))"
        with self.tx() as c:
            c.executescript(f"""
            CREATE INDEX IF NOT EXISTS sources_img ON sources(img_key);
            CREATE TABLE IF NOT EXISTS name_unlock (x INTEGER);
            DELETE FROM name_unlock;
            CREATE TRIGGER IF NOT EXISTS listing_name_busy BEFORE UPDATE OF name, name_id ON listings
              WHEN OLD.status IN ('queued','running') AND NOT EXISTS (SELECT 1 FROM name_unlock)
              BEGIN SELECT RAISE(IGNORE); END;
            CREATE TRIGGER IF NOT EXISTS names_busy_upd BEFORE UPDATE OF listing_id ON names
              WHEN (OLD.listing_id IN {busy} OR NEW.listing_id IN {busy}) AND NOT EXISTS (SELECT 1 FROM name_unlock)
              BEGIN SELECT RAISE(IGNORE); END;
            CREATE TRIGGER IF NOT EXISTS names_busy_del BEFORE DELETE ON names
              WHEN OLD.listing_id IN {busy} AND NOT EXISTS (SELECT 1 FROM name_unlock)
              BEGIN SELECT RAISE(IGNORE); END;
            """)

    def _order_imports_backfill(self):
        """예전에 주문 파일로 넣은 주문(파일 번호 없음)을 넣은 때(10분 안쪽끼리)로 묶어 파일 기록을 한 번 만든다 — 되돌리기용."""
        rows = self.q("SELECT order_key, created_at, listing_id FROM orders WHERE source='file' AND import_id IS NULL ORDER BY created_at")
        if not rows:
            return
        groups, cur, last = [], [], None
        for r in rows:
            if last is not None and r["created_at"] - last > 600:
                groups.append(cur)
                cur = []
            cur.append(r)
            last = r["created_at"]
        groups.append(cur)
        with self.tx() as c:
            for g in groups:
                t = g[0]["created_at"]
                iid = c.execute("""INSERT INTO order_imports(file, created_at, rows, new, matched, guessed) VALUES(?,?,?,?,?,1)""",
                                (f"(예전에 넣은 주문 파일 · {time.strftime('%Y-%m-%d %H:%M', time.localtime(t))})", t, len(g), len(g),
                                 sum(1 for x in g if x["listing_id"]))).lastrowid
                for i in range(0, len(g), 900):
                    ch = [x["order_key"] for x in g[i:i + 900]]
                    c.execute(f"UPDATE orders SET import_id=? WHERE order_key IN ({','.join('?' * len(ch))})", (iid, *ch))

    def _import_methods(self):
        """예전 불러오기 기록에 넣은 방법·파일 이름을 한 번 채움 (기록 이름의 앞말로 구분, 이름 완성 상품은 완성 상품명으로)."""
        rows = self.q("SELECT id, kind, file_name FROM imports WHERE kind='products' AND method=''")
        if not rows:
            return
        with self.tx() as c:
            for r in rows:
                fn = r["file_name"] or ""
                method, file, store, via = "collect", fn, "", ""
                for pre in ("판매 중 상품 연결 · ", "기존 상품 가져오기 · "):
                    if fn.startswith(pre):
                        method = "adopt"
                        rest = fn[len(pre):]
                        store, _, file = rest.partition(" · ") if " · " in rest else ("", "", rest)
                if fn.startswith("상세 정리 · "):
                    via, file = "상세 정리", fn[len("상세 정리 · "):]
                if method == "collect" and c.execute("""SELECT 1 FROM names n JOIN sources s ON s.id=n.source_id
                        WHERE s.import_id=? AND n.origin='ready' LIMIT 1""", (r["id"],)).fetchone():
                    method = "ready"
                c.execute("UPDATE imports SET method=?, file=?, store_name=?, via=? WHERE id=?", (method, file, store, via, r["id"]))

    def _rename_price_terms(self):
        """가격 용어 통일 (기준 가격 · 스토어 가격 차이 % · 손님 가격): 지난 기록에 남은 예전 말을 한 번 바꿈."""
        pairs = [("기준 구매가", "기준 가격"), ("원본가", "기준 가격"), ("가격 조정 %", "스토어 가격 차이 %"), ("마진율", "스토어 가격 차이 %")]
        with self.tx() as c:
            for old, new in pairs:
                c.execute("UPDATE trash SET extra=REPLACE(extra, ?, ?) WHERE extra LIKE ?", (old, new, f"%{old}%"))
                for col in ("title", "result", "detail"):
                    c.execute(f"UPDATE activity SET {col}=REPLACE({col}, ?, ?) WHERE {col} LIKE ?", (old, new, f"%{old}%"))
                c.execute("UPDATE listings SET message=REPLACE(message, ?, ?) WHERE message LIKE ?", (old, new, f"%{old}%"))

    def _remove_dropped(self, data_dir):
        """뺀 기능이 남긴 것 정리.
        - 상품 수집(→ 셀업으로): 수집 표, 수집용 크롬 프로필(네이버 로그인 상태가 남음), 진단 파일
        - 올린 상품 일괄 변경(→ 다른 도구로): 일괄 변경 표
        - 네이버 검색광고 키워드·우리말샘 받기·예전 이름 조합 방식의 AI 단어: 그 표들
        - 스토어별 월 등록 수 기록(reg_log)"""
        for t in ("collect_job", "collect_store", "collect_url", "collect_item", "collect_log", "bulk_job", "bulk_item", "mails",
                  "kw_query", "source_kw", "kw_off", "kw_volume", "core_learn", "word_lookup", "dict_syn",
                  "ai_words", "ai_asked", "ai_bank", "word_use", "reg_log"):
            self.c.execute(f"DROP TABLE IF EXISTS {t}")
        import shutil
        for d in ("collect_chrome", "collect_debug"):
            p = os.path.join(data_dir, d)
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)   # 수집용 크롬 창이 열려 있으면 일부가 남을 수 있음 (다음 실행 때 다시)

    def _name_keys(self):
        """원본 구분을 대표 이미지 주소 → 상품명(완전히 같음)으로. 아직 안 바꾼 원본만 (열쇠가 'n:'으로 시작 안 함).
        상품명이 같은 원본이 이미 여럿이면 합치지 않고 '#번호'를 붙여 따로 둔다 (가져온 원본은 '#판매자코드')."""
        rows = self.c.execute("SELECT id, source_key, name, data, adopted FROM sources WHERE source_key NOT LIKE 'n:%' ORDER BY id").fetchall()
        if not rows:
            return
        from .convert import name_key, source_fingerprint
        used = {r[0] for r in self.c.execute("SELECT source_key FROM sources WHERE source_key LIKE 'n:%'")}
        dup = 0
        for r in rows:
            base = name_key(r["name"])
            key = base
            if key in used:
                code = ""
                if r["adopted"]:
                    x = self.c.execute("""SELECT COALESCE((SELECT h.seller_code FROM listing_history h WHERE h.listing_id=l.id AND h.seller_code!=''
                        ORDER BY h.round LIMIT 1), l.seller_code) AS code FROM listings l WHERE l.source_id=? AND l.linked=1 LIMIT 1""",
                                       (r["id"],)).fetchone()
                    code = (x["code"] if x else "") or ""
                key = f"{base}#{code}" if code and f"{base}#{code}" not in used else f"{base}#{r['id']}"
                dup += not r["adopted"]
            used.add(key)
            try:
                img = source_fingerprint(unpack(r["data"]))
            except Exception:  # noqa: BLE001
                img = ""
            self.c.execute("UPDATE sources SET source_key=?, img_key=? WHERE id=?", (key, img, r["id"]))
        self.c.commit()
        self.name_key_dups = dup   # 상품명이 같은 원본이 여럿이라 따로 둔 수 (안내용)

    def _orders_from_init(self):
        """예전부터 주문을 받던 스토어: 판매 이력을 아는 처음 시각을 받아 둔 네이버 주문 중 가장 이른 것으로 (모르면 비워 둠)."""
        for r in self.c.execute("SELECT id FROM stores WHERE orders_from IS NULL AND orders_synced_to IS NOT NULL").fetchall():
            m = self.c.execute("SELECT MIN(ordered_at) FROM orders WHERE store_id=? AND source='naver' AND ordered_at>0",
                               (r["id"],)).fetchone()[0]
            if m:
                self.c.execute("UPDATE stores SET orders_from=? WHERE id=?", (m, r["id"]))
        self.c.commit()

    def _migrate_columns(self):
        for table, cols in self.NEW_COLUMNS.items():
            have = {r[1] for r in self.c.execute(f"PRAGMA table_info({table})")}
            if not have:
                continue
            for name, decl in cols:
                if name not in have:
                    self.c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
                    if (table, name) == ("stores", "tpl_brand"):   # 지금 옵션표 색 = 대표색, 옵션표는 대표색 따름(빈칸)으로
                        self.c.execute("UPDATE stores SET tpl_brand=tpl_opt_color, tpl_opt_color='' WHERE tpl_opt_color!=''")

    def _migrate_data(self):
        ver = self.c.execute("PRAGMA user_version").fetchone()[0]
        if ver < 2:
            # 원본 구분을 판매자코드 → 대표 썸네일로 바꾼다.
            from .convert import source_fingerprint
            rows = self.c.execute("SELECT id, source_key, data FROM sources").fetchall()
            seen = set()
            for r in rows:
                row = unpack(r["data"])
                key = source_fingerprint(row)
                if key in seen:
                    key = f"{key}#{r['id']}"  # 같은 썸네일이 둘이면 따로 둔다
                seen.add(key)
                self.c.execute("UPDATE sources SET source_key=?, seller_code=? WHERE id=?",
                               (key, str(row.get("판매자코드") or ""), r["id"]))
            self.c.execute("UPDATE listings SET registered_at=updated_at WHERE status='success' AND registered_at IS NULL")
            self.c.execute("PRAGMA user_version=2")
        if ver < 3:
            self._v3 = True  # 잠금 열이 새로 생김 → 웹 시작 때 판매 수·잠금을 다시 계산
        self.c.commit()
        self._listing_name_nullable()
        self._autoinc()

    # 지운 원본·복사본·이름 번호를 새 줄이 다시 받지 않게 (번호가 같으면 휴지통 되살리기·수정 기록·주문이 엉뚱한 상품에 붙음)
    AUTOINC = ("sources", "listings", "names")

    def _autoinc(self):
        todo = []
        for t in self.AUTOINC:
            r = self.c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
            if r and "AUTOINCREMENT" not in r[0].upper():
                todo.append((t, r[0]))
        if not todo:
            return
        floors = self._id_floors()
        self.c.commit()
        self.c.execute("PRAGMA foreign_keys=OFF")
        try:
            self.c.execute("BEGIN")
            for t, sql in todo:
                new = re.sub(r"\bid\s+INTEGER\s+PRIMARY\s+KEY\b", "id INTEGER PRIMARY KEY AUTOINCREMENT", sql, count=1, flags=re.I)
                new = re.sub(r'CREATE TABLE\s+(IF NOT EXISTS\s+)?"?%s"?' % t, f"CREATE TABLE {t}_new", new, count=1)
                cols = ", ".join(f'"{r[1]}"' for r in self.c.execute(f"PRAGMA table_info({t})"))
                self.c.execute(new)
                self.c.execute(f"INSERT INTO {t}_new({cols}) SELECT {cols} FROM {t}")
                self.c.execute(f"DROP TABLE {t}")
                self.c.execute(f"ALTER TABLE {t}_new RENAME TO {t}")
            for t, _ in todo:
                top = max(floors.get(t, 0), self.c.execute(f"SELECT COALESCE(MAX(id), 0) FROM {t}").fetchone()[0])
                self.c.execute("DELETE FROM sqlite_sequence WHERE name=?", (t,))
                self.c.execute("INSERT INTO sqlite_sequence(name, seq) VALUES(?, ?)", (t, top))
            self.c.commit()
        except Exception:
            self.c.rollback()
            raise
        finally:
            self.c.execute("PRAGMA foreign_keys=ON")
        self.c.executescript(SCHEMA)  # 색인 다시

    def _id_floors(self):
        """이미 지운 줄들이 쓰던 가장 큰 번호 (휴지통·기록·주문에 남은 번호까지) — 새 번호는 그보다 크게."""
        out = {}
        def mx(t, sql):
            try:
                v = self.c.execute(sql).fetchone()[0] or 0
            except sqlite3.Error:
                v = 0
            out[t] = max(out.get(t, 0), int(v))
        mx("sources", "SELECT MAX(ref_id) FROM trash WHERE kind='source'")
        for tb in ("source_edit_log", "base_price_log", "adopt_item"):
            mx("sources", f"SELECT MAX(source_id) FROM {tb}")
        mx("listings", "SELECT MAX(ref_id) FROM trash WHERE kind='listing'")
        for tb in ("listing_history", "orders"):
            mx("listings", f"SELECT MAX(listing_id) FROM {tb}")
        mx("names", "SELECT MAX(listing_id) FROM names WHERE 0")
        try:   # 휴지통에 든 원본 묶음 안의 복사본·이름 번호
            for (d,) in self.c.execute("SELECT data FROM trash WHERE kind='source'"):
                snap = unpack(d)
                for l in snap.get("listings") or []:
                    out["listings"] = max(out.get("listings", 0), int(l.get("id") or 0))
                for n in snap.get("names") or []:
                    out["names"] = max(out.get("names", 0), int(n.get("id") or 0))
            for (d,) in self.c.execute("SELECT data FROM trash WHERE kind='listing'"):
                l = (unpack(d) or {}).get("listing") or {}
                out["listings"] = max(out.get("listings", 0), int(l.get("id") or 0))
        except sqlite3.Error:
            pass
        return out

    def _listing_name_nullable(self):
        """복사본은 원본 상품명 그대로 만들고 나중에 이름을 바꾸므로 name_id가 비어 있을 수 있게 표를 바꾼다."""
        info = {r[1]: r for r in self.c.execute("PRAGMA table_info(listings)")}
        if "name_id" not in info or not info["name_id"][3]:  # notnull
            return
        sql = self.c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='listings'").fetchone()[0]
        new = re.sub(r"name_id\s+INTEGER\s+NOT\s+NULL\s+UNIQUE", "name_id INTEGER UNIQUE", sql, count=1)
        new = re.sub(r"CREATE TABLE\s+(IF NOT EXISTS\s+)?\"?listings\"?", "CREATE TABLE listings_new", new, count=1)
        self.c.commit()
        self.c.execute("PRAGMA foreign_keys=OFF")
        try:
            self.c.execute("BEGIN")
            self.c.execute(new)
            self.c.execute("INSERT INTO listings_new SELECT * FROM listings")
            self.c.execute("DROP TABLE listings")
            self.c.execute("ALTER TABLE listings_new RENAME TO listings")
            self.c.commit()
        except Exception:
            self.c.rollback()
            raise
        finally:
            self.c.execute("PRAGMA foreign_keys=ON")
        self.c.executescript(SCHEMA)  # 색인 다시

    def q(self, sql, args=()):
        # 쓰기 중인 묶음(tx) 안이거나 SELECT가 아니면 쓰기 연결(잠금), 아니면 읽기 연결로 기다리지 않고 바로
        if self.lock._is_owned() or not self._READ_SQL.match(sql):
            with self.lock:
                return [dict(r) for r in self.c.execute(sql, args).fetchall()]
        c = self._reader()
        try:
            return [dict(r) for r in c.execute(sql, args).fetchall()]
        finally:
            self._give_back(c)

    def one(self, sql, args=()):
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def x(self, sql, args=()):
        with self.lock:
            cur = self.c.execute(sql, args)
            self.c.commit()
            return cur.lastrowid

    def tx(self):
        """with db.tx() as c: ... 여러 줄을 한 번에 쓴다."""
        return _Tx(self)

    # ── 원본

    def source_row(self, sid):
        """원본 파일 줄 (직접 고른 카테고리가 있으면 '카테고리'를 그것으로)."""
        from .convert import with_category_fix
        r = self.one("SELECT data, category_fix, chem_judge FROM sources WHERE id=?", (sid,))
        if not r:
            return None
        return {**with_category_fix(unpack(r["data"]), r["category_fix"]), "_chem": r["chem_judge"]}   # _chem: 저장 안 함

    def recount_sources(self, ids=None):
        """n_listings / n_success / n_free_names 다시 세기. ids가 없으면 전체."""
        where, args = "", ()
        if ids is not None:
            ids = list(ids)
            if not ids:
                return
            for i in range(0, len(ids), 900):
                chunk = ids[i:i + 900]
                self._recount(f"WHERE id IN ({','.join('?' * len(chunk))})", chunk)
            return
        self._recount(where, args)

    def _recount(self, where, args):
        self.x(f"""UPDATE sources SET
            n_listings=(SELECT COUNT(*) FROM listings l WHERE l.source_id=sources.id),   -- 내림도 자리를 차지 (원본당 최대 수에 셈)
            n_success=(SELECT COUNT(*) FROM listings l WHERE l.source_id=sources.id AND l.origin_no!=''),
            n_free_names=(SELECT COUNT(*) FROM names n WHERE n.source_id=sources.id AND n.listing_id IS NULL
                          AND (n.origin NOT IN ('original','adopt') OR ?))
            {where}""", (0, *args))

    # ── 스토어

    def _store_rows(self):
        """스토어 표 + 스토어별 복사본 수 (한 번에 묶어 셈 — 예전 스토어마다 11번 세던 것과 결과 같음)."""
        base = self.q("""SELECT s.*, b.name AS business_name
            FROM stores s LEFT JOIN businesses b ON b.id=s.business_id
            ORDER BY s.business_id IS NULL, b.sort, b.id, s.sort, s.id""")
        agg = {r["store_id"]: r for r in self.q("""SELECT l.store_id,
              SUM(CASE WHEN l.origin_no!='' THEN 1 ELSE 0 END) AS n_live,
              SUM(CASE WHEN l.origin_no='' AND l.status IN ('planned','queued','running') THEN 1 ELSE 0 END) AS n_pending,
              SUM(CASE WHEN l.origin_no!='' AND l.status IN ('planned','queued','running') THEN 1 ELSE 0 END) AS n_ops,
              SUM(CASE WHEN l.status='fail' THEN 1 ELSE 0 END) AS n_fail,
              SUM(CASE WHEN l.status='deleted' THEN 1 ELSE 0 END) AS n_deleted,
              SUM(CASE WHEN l.origin_no!='' AND l.registered_at > s.naver_count_at THEN 1 ELSE 0 END) AS n_added_since,
              MIN(CASE WHEN l.origin_no!='' THEN l.registered_at END) AS oldest_at,
              SUM(CASE WHEN l.sold_count>0 THEN 1 ELSE 0 END) AS n_sold,
              SUM(CASE WHEN l.locked=1 AND l.status!='deleted' THEN 1 ELSE 0 END) AS n_locked
            FROM listings l JOIN stores s ON s.id=l.store_id GROUP BY l.store_id""")}
        rem = {r["store_id"]: r["n"] for r in self.q("""SELECT l.store_id, COUNT(*) AS n FROM listing_history h
            JOIN listings l ON l.id=h.listing_id JOIN stores s ON s.id=l.store_id
            WHERE h.deleted_at > s.naver_count_at AND COALESCE(h.registered_at, 0) <= s.naver_count_at GROUP BY l.store_id""")}
        rows = []
        for b in base:
            a = agg.get(b["id"]) or {}
            r = {k: v for k, v in b.items() if k != "business_name"}
            for k in ("n_live", "n_pending", "n_ops", "n_fail", "n_deleted", "n_added_since"):
                r[k] = a.get(k) or 0
            r["n_removed_since"] = rem.get(b["id"], 0)
            r["oldest_at"] = a.get("oldest_at")
            r["n_sold"] = a.get("n_sold") or 0
            r["n_locked"] = a.get("n_locked") or 0
            r["business_name"] = b["business_name"]
            rows.append(r)
        from . import apiuse, custom
        try:
            use = apiuse.recent(self)
        except Exception:  # noqa: BLE001
            use = {}
        return rows, use, custom.store_counts(self)

    def stores(self, with_secret=False):
        rows, use, cust = self.cached("stores", self._store_rows)
        from . import apiuse
        states = cap_states()
        for r in rows:
            r["has_keys"] = bool(r["client_id"] and r["client_secret"])
            r["quota_until"] = apiuse.until(r["id"])   # 시간당 한도로 멈춤 (풀리는 시각, 아니면 None)
            r["nvq"] = apiuse.quota_view(r["id"])      # 마지막 429 한도 머리글 · 앱 제한 · 자동 작업 멈춤
            r["auto_paused"] = int(r["nvq"]["auto_paused"])
            r.pop("nv_quota", None)
            r["api"] = use.get(r["id"]) or {"total": 0, "quota": 0, "by": {}}
            r["code"] = r["code"] or f"S{r['id']:02d}"
            r["n_success"] = r["n_live"]
            store_usage(r, cust.get(r["id"]) or {"live": 0, "added": 0, "removed": 0}, states)
            if not with_secret:
                r.pop("client_secret")
        return rows

    def store(self, sid, with_secret=False):
        return next((s for s in self.stores(with_secret) if s["id"] == sid), None)

    # ── 이미지

    def image_map(self, scope, srcs):
        out, srcs = {}, list(srcs)
        for i in range(0, len(srcs), 500):
            chunk = srcs[i:i + 500]
            for r in self.q(f"SELECT src, naver_url FROM images WHERE scope=? AND src IN ({','.join('?' * len(chunk))})",
                            (scope, *chunk)):
                out[r["src"]] = r["naver_url"]
        return out

    def save_images(self, scope, pairs):
        now = time.time()
        with self.lock:
            self.c.executemany("INSERT OR REPLACE INTO images(scope, src, naver_url, created_at) VALUES(?,?,?,?)",
                               [(scope, s, n, now) for s, n in pairs])
            self.c.commit()

    # ── 등록

    def set_listing(self, lid, status=None, **fields):
        if status:
            fields["status"] = status
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE listings SET {cols} WHERE id=?", (*fields.values(), lid))

    def recent_seconds(self, limit=200):
        rows = self.q("SELECT seconds FROM listings WHERE status='success' AND seconds IS NOT NULL "
                      "ORDER BY updated_at DESC LIMIT ?", (limit,))
        return [r["seconds"] for r in rows]

    def start_run(self, total, stores, note=""):
        return self.x("INSERT INTO runs(started_at, total, stores, note) VALUES(?,?,?,?)",
                      (time.time(), total, stores, note))

    def end_run(self, rid, ok, fail, images):
        self.x("UPDATE runs SET ended_at=?, ok=?, fail=?, images=? WHERE id=?",
               (time.time(), ok, fail, images, rid))

    def stats(self):
        return self.cached("stats", self._stats)

    def _stats(self):
        return self.one("""SELECT
            (SELECT COUNT(*) FROM sources) AS sources,
            (SELECT COUNT(*) FROM sources WHERE valid=1) AS sources_valid,
            (SELECT COUNT(*) FROM names) AS names,
            (SELECT COUNT(*) FROM names WHERE listing_id IS NULL) AS names_free,
            (SELECT COUNT(*) FROM ctx_kw WHERE status='pending') AS ctx_pending,
            (SELECT COUNT(*) FROM trash) AS trash,
            (SELECT COUNT(*) FROM listings WHERE origin_no!='') AS registered,
            (SELECT COUNT(*) FROM listings WHERE status IN ('planned','queued','running')) AS pending,
            (SELECT COUNT(*) FROM listings WHERE status='deleted') AS deleted,
            (SELECT COUNT(*) FROM listings WHERE sold_count>0) AS sold,
            (SELECT COUNT(*) FROM listings WHERE locked=1 AND status!='deleted') AS locked,
            (SELECT COUNT(*) FROM listings WHERE status='fail') AS failed,
            (SELECT COUNT(*) FROM images) AS images,
            (SELECT COUNT(*) FROM stores) AS stores""")


class _Tx:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.lock.acquire()
        return self.db.c

    def __exit__(self, exc_type, *_):
        try:
            if exc_type:
                self.db.c.rollback()
            else:
                self.db.c.commit()
        finally:
            self.db.lock.release()
