"""상세 정리: 셀업 엑셀을 원본 상품으로 넣기 전에 정리하는 곳 (진시크릿 상세정리 도구를 이 프로그램 안으로).

흐름: 엑셀 올리기 → 정리함(묶음) → ② 공통 이미지 ③ 전화번호 ④ 상세 편집 ⑤ 잘린·빈 상세 ⑥ 빈 칸 ⑦ 카테고리·생활화학
      → ⑧ 원본 상품으로 넣기(또는 셀업 양식 엑셀로 저장).
올릴 때 자동: 가격은 고객 결제가 한 칸(판매가 − 할인가, 할인가 비움), 상품코드 비움, 브랜드·제조사·모델명·원산지 '상세페이지 참조',
'다음에도 빼기'로 기억한 공통 이미지 빼기.
"""

import io
import json
import os
import re
import time

from . import banner, config, convert, excel, srctags, videocheck
from .db import pack, unpack

REFER = "상세페이지 참조"
INFO_COLS = ("브랜드", "제조사", "모델명", "원산지")
CODE_COLS = ("판매자코드", "상품코드")
EXCEL_CELL_MAX = 32767

SCHEMA = """
CREATE TABLE IF NOT EXISTS clean_batch (
    id INTEGER PRIMARY KEY,
    created_at REAL NOT NULL,
    file_name TEXT NOT NULL DEFAULT '',
    columns TEXT NOT NULL DEFAULT '[]',     -- 올린 엑셀의 열 순서 (엑셀로 저장할 때 그대로)
    total INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',          -- 원본으로 넣을 때 붙일 출처 태그 '|a|b|' (어디서·언제)
    store_tag INTEGER NOT NULL DEFAULT 1    -- 1이면 수집URL의 스토어도 태그로
);
CREATE TABLE IF NOT EXISTS clean_item (
    id INTEGER PRIMARY KEY,
    batch_id INTEGER NOT NULL,
    ord INTEGER NOT NULL DEFAULT 0,         -- 엑셀 행 번호 (제목 1행, 첫 상품 2행)
    name TEXT NOT NULL DEFAULT '',
    price INTEGER NOT NULL DEFAULT 0,
    thumb TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    row BLOB,
    orig_detail BLOB,                       -- 처음 상세 (처음 고칠 때 남김 → '처음 상세로 되돌리기')
    status TEXT NOT NULL DEFAULT 'new',     -- new(정리 중) / hold(생활화학 보류) / deleted / sent(원본으로 넣음)
    chem TEXT NOT NULL DEFAULT '',          -- 생활화학 판정: tool / chemical / unclear
    chem_reason TEXT NOT NULL DEFAULT '',
    edited INTEGER NOT NULL DEFAULT 0,
    source_id INTEGER,
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS ix_clean_item ON clean_item(batch_id, status, ord);
CREATE TABLE IF NOT EXISTS clean_rule (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'image',     -- image: 다음에 올리는 엑셀에서도 이 이미지를 뺌
    value TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0
);
"""


NEW_COLUMNS = {"clean_batch": [("tags", "TEXT NOT NULL DEFAULT ''"), ("store_tag", "INTEGER NOT NULL DEFAULT 1"),
                               # excel: 셀업 엑셀을 올림(→ 원본 상품으로 넣기) · sources: 업스타 원본에서 가져옴(→ 원본에 반영, 상세만)
                               ("kind", "TEXT NOT NULL DEFAULT 'excel'"),
                               # 끝난 묶음(다 넣음·다 반영함·[묶음 끝내기]) — 목록에서 숨기고 '지난 묶음'으로
                               ("done_at", "REAL NOT NULL DEFAULT 0"),
                               # 원본에서 가져온 묶음: [원본에 반영] 때 원본 출처 태그에서 뺄 태그 (tags = 더할 태그)
                               ("tags_rm", "TEXT NOT NULL DEFAULT ''"),
                               # 수집 상품 넣기 → 상세 정리: 검수 완료로 넣기 · 넣은 방법(ready = 이름 완성 상품 넣기)
                               ("eye", "INTEGER NOT NULL DEFAULT 0"), ("mode", "TEXT NOT NULL DEFAULT ''"),
                               # 넣을 때 기억한 배너를 자동으로 뺀 기록 (배너 묶음마다 상품 수·이미지 수·주소 변형, JSON) — ② 흐린 카드로
                               ("auto_imgs", "TEXT NOT NULL DEFAULT ''")],
               # 원본에서 가져온 항목: 가져올 때 그 원본의 출처 태그 (원본마다 그대로 남음)
               "clean_item": [("src_tags", "TEXT NOT NULL DEFAULT ''")]}


def ensure(db):
    with db.tx() as c:
        c.executescript(SCHEMA)
        for t, cols in NEW_COLUMNS.items():
            have = {r[1] for r in c.execute(f"PRAGMA table_info({t})").fetchall()}
            for name, decl in cols:
                if name not in have:
                    c.execute(f"ALTER TABLE {t} ADD COLUMN {name} {decl}")
    banner.ensure(db)   # 그림 해시 캐시·기억 규칙 열쇠
    videocheck.ensure(db)   # 동영상 열림 확인 기록
    from . import bannerscan
    bannerscan.ensure(db)   # 뺀 상하단 전수 조사: 복사본 '네이버 상세 바꾼 때'


# ───────────────────────── 이미지·글자 다루기

_IMG = re.compile(r"<img\b[^>]*>", re.I)
_SRC = re.compile(r"""\bsrc\s*=\s*(["'])(.*?)\1""", re.I | re.S)


def img_srcs(html):
    out = []
    for t in _IMG.findall(str(html or "")):
        m = _SRC.search(t)
        if m and m.group(2).strip():
            out.append(m.group(2).strip())
    return out


def remove_images(html, srcs):
    """상세에서 이 이미지들을 뺀다 — 주소 열쇠 기준(스킴·쿼리만 다른 변형도 같이), 이미지 하나만 감싸던 칸·비게 된 칸도.
    srcs 대신 기억 규칙 함수(banner.Remover)를 주면 그것으로. (새 HTML, 뺀 수)"""
    if callable(srcs):
        return srcs(html)
    keys = {banner.url_key(s) for s in srcs or () if s}
    keys.discard("")
    if not keys:
        return str(html or ""), 0
    return banner.remove_where(html, lambda s: banner.url_key(s) in keys)


def _texts(html):
    """HTML을 태그와 글자로 나눔 (글자만 고치려고)."""
    return re.split(r"(<[^>]+>)", str(html or ""))


def text_of(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(html or "")).replace("&nbsp;", " ")).strip()


SEP = r"(?:[-.\s]|&nbsp;)"
PHONE_RED = re.compile(rf"(?<!\d)01[016789]{SEP}?\d{{3,4}}{SEP}?\d{{4}}(?!\d)")
PHONE_YELLOW = re.compile(rf"(?<!\d)(?:0\d{{1,2}}{SEP}\d{{3,4}}{SEP}\d{{4}}|1[5-9]\d{{2}}{SEP}\d{{4}}|\d{{3}}{SEP}\d{{4}}{SEP}\d{{4}}|\d{{4}}{SEP}\d{{4}})(?!\d)")


def find_phones_in(text):
    """[(번호, 'red'|'yellow')]: red = 010형(휴대폰), yellow = 의심(일반전화·0000-0000 등, 치수·날짜일 수 있음)."""
    out, seen = [], set()
    for m in PHONE_RED.finditer(text):
        out.append((m.group(0), "red"))
        seen.add(m.span())
    for m in PHONE_YELLOW.finditer(text):
        if not any(a <= m.start() < b for a, b in seen):
            out.append((m.group(0), "yellow"))
    return out


def option_names(row):
    o = row.get("옵션상품") if isinstance(row.get("옵션상품"), dict) else {}
    for c in o.get("optionCombinations") or []:
        if isinstance(c, dict):
            for k in ("optionName1", "optionName2", "optionName3"):
                if c.get(k):
                    yield c, k
    for key in ("optionSimple", "optionCustom", "optionStandards"):
        for c in o.get(key) or []:
            if isinstance(c, dict):
                for k in ("groupName", "name", "optionName1", "optionName2"):
                    if c.get(k):
                        yield c, k


# ───────────────────────── 엑셀 → 정리함

def rules(db):
    return db.q("SELECT * FROM clean_rule ORDER BY id DESC")


def auto_fix(row, opts, rule_srcs):
    """올릴 때 자동으로 하는 정리. (고친 줄, 메모)"""
    row = dict(row)
    notes = {}
    if opts.get("price", True):   # 고객 결제가 한 칸 (표시 할인율은 스토어 템플릿에서)
        net = convert.net_price(row)
        if net and convert.to_int(row.get("할인가")):
            notes["price"] = 1
        if net:
            row["판매가"] = net
        row["할인가"] = None
    if opts.get("code", True):
        for c in CODE_COLS:
            if row.get(c) not in (None, ""):
                notes["code"] = 1
            row[c] = None
    if opts.get("info", True):
        for c in INFO_COLS:
            row[c] = REFER
    if rule_srcs:
        html, n = remove_images(row.get("상세설명"), rule_srcs)
        if n:
            row["상세설명"] = html
            notes["rule_imgs"] = n
    if row.get("상세설명"):   # 숨은 추적 그림(퍼센티 등 1px 그림·추적 주소)·방문 알림
        html, n = convert.strip_trackers_count(row.get("상세설명"))
        if n:
            row["상세설명"] = html
            notes["trackers"] = n
    return row, notes


def import_excel(db, path, filename, opts=None, progress=None, should_stop=None):
    """셀업 엑셀 → 정리함 새 묶음. 원본 상품에는 아직 안 들어감."""
    opts = opts or {}
    total_hint = excel.count_rows(path, filename)
    rule_srcs = banner.Remover(db).track()   # 기억한 배너 (주소 열쇠 + 받아 둔 그림 해시) — 배너마다 셈
    now = time.time()
    bid = db.x("INSERT INTO clean_batch(created_at, file_name, tags, store_tag, eye, mode) VALUES(?,?,?,?,?,?)",
               (now, filename, srctags.join(srctags.parse(opts.get("tags"))), int(opts.get("store_tag", True)),
                int(bool(opts.get("eye"))), "ready" if opts.get("mode") == "ready" else ""))
    cols, n = [], 0
    st = {"total": 0, "price": 0, "code": 0, "rule_imgs": 0, "trackers": 0, "skipped_empty": 0, "img_skipped": 0, "dup": 0}
    from . import inventory
    skip_img = inventory.img_skipper(db) if opts.get("skip_img_dup") else None
    dc = inventory.DupChecker(db)   # 상품명이 완전히 같은 원본이 이미 있거나 앞줄에 있으면 넣지 않음
    dup_sids, dup_in_file = [], 0   # 중복 줄이 겹친 원본 번호 (작업 기록에 어디와 겹쳤는지 짧게)
    batch = []

    def flush():
        with db.tx() as c:
            c.executemany("""INSERT INTO clean_item(batch_id, ord, name, price, thumb, category, row, updated_at)
                VALUES(?,?,?,?,?,?,?,?)""", [(bid, ord_, str(row.get("상품명") or ""), convert.to_int(row.get("판매가")),
                                             (convert.thumbnails(row) or [""])[0], str(row.get("카테고리") or ""), pack(row), now)
                                            for ord_, row in batch])
        batch.clear()

    for i, row in excel.iter_rows(path, filename, lines=True):   # i = 엑셀 실제 행 번호
        if should_stop and should_stop():
            break
        for k in row:
            if k not in cols:
                cols.append(k)
        if not any(v not in (None, "") for v in row.values()):
            st["skipped_empty"] += 1
            continue
        h = dc.hit(row) if row.get("상품명") else None
        if h:   # 상품명 중복 → 넣지 않음
            st["dup"] += 1
            if h[1]:
                dup_sids.append(h[1])
            else:
                dup_in_file += 1
            continue
        if skip_img and row.get("상품명") and skip_img(row):   # 대표 이미지 주소 겹침 → 버리기로 고름
            st["img_skipped"] += 1
            continue
        dc.add(row, i)
        fixed, notes = auto_fix(row, opts, rule_srcs)
        for k in ("price", "code"):
            st[k] += notes.get(k, 0)
        st["rule_imgs"] += notes.get("rule_imgs", 0)
        st["trackers"] += notes.get("trackers", 0)
        batch.append((i, fixed))
        st["total"] += 1
        n += 1
        if len(batch) >= 300:
            flush()
            if progress:
                progress(n, total_hint, f"{n:,}개 읽음")
    if batch:
        flush()
    if st["rule_imgs"]:
        db.x("UPDATE clean_rule SET hits=hits+1")
    note = f"가격 한 칸으로 {st['price']:,} · 상품코드 비움 {st['code']:,}" + (f" · 기억한 공통 이미지 뺌 {st['rule_imgs']:,}장" if st["rule_imgs"] else "") + (f" · 추적 그림 뺌 {st['trackers']:,}개" if st["trackers"] else "")
    hits = rule_srcs.report()
    if hits:
        note += f" ({banner.hits_text(hits)})"
    db.x("UPDATE clean_batch SET columns=?, total=?, note=?, auto_imgs=? WHERE id=?",
         (json.dumps(cols, ensure_ascii=False), st["total"], note, json.dumps(hits, ensure_ascii=False) if hits else "", bid))
    _prefetch_batch(db, bid)
    try:   # 어디와 겹쳤나 (스토어·출처 태그) — 짧은 글이라 작업 기록에 남음
        st["dup_where"] = inventory.where_brief(db, dup_sids, dup_in_file)
        if skip_img and st["img_skipped"]:
            st["img_where"] = inventory.where_brief(db, skip_img.sids, skip_img.in_file, "대표 이미지 겹침")
    except Exception:  # noqa: BLE001
        pass
    return {**st, "batch_id": bid, "file": filename, "rule_hits": banner.hits_brief(hits)}


def _prefetch_batch(db, bid, htmls=None):
    """묶음 상세의 상하단 자리 그림 해시·동영상 열림을 뒤에서 미리 받아 둠 (묶음 만들기를 기다리게 하지 않음)."""
    import threading

    def run():
        try:
            hs = htmls if htmls is not None else [unpack(r["row"]).get("상세설명") for r in _rows(db, bid)]
            banner.prefetch_async(db, hs)
            videocheck.prefetch_async(db, hs)
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=run, daemon=True).start()


def last_tags(db):
    """엑셀 묶음에 지난번 적은 출처 태그 (날짜 모양은 오늘 날짜로) — 새 엑셀 올릴 때 미리 채움."""
    b = db.one("SELECT tags FROM clean_batch WHERE kind='excel' AND tags!='' ORDER BY id DESC LIMIT 1")
    out = []
    for t in srctags.split((b or {}).get("tags")):
        t = srctags.today() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t) else t
        if t not in out:
            out.append(t)
    return out or [srctags.today()]


def set_batch_tags(db, bid, tags, store_tag, remove=None):
    """정리함 묶음의 출처 태그 바꾸기 (아직 원본으로 안 넣은·반영 안 한 상품에 적용 — 넣은 것은 원본 상품 화면에서).
    원본에서 가져온 묶음: tags = 모두에 더할 태그, remove = 모두에서 뺄 태그 (원본마다 있던 태그는 그대로 남음)."""
    add = srctags.parse(tags)
    rm = [t for t in srctags.parse(remove or []) if t not in add]
    db.x("UPDATE clean_batch SET tags=?, store_tag=?, tags_rm=? WHERE id=?", (srctags.join(add), int(bool(store_tag)), srctags.join(rm), bid))
    return batch_tags(db, bid)


def batch_tags(db, bid):
    """묶음의 출처 태그와 수집URL로 붙을 스토어 (많은 순). 원본에서 가져온 묶음은 원본마다 있던 태그 수도."""
    from collections import Counter
    b = db.one("SELECT tags, store_tag, tags_rm, kind FROM clean_batch WHERE id=?", (bid,)) or {}
    if b.get("kind") == "sources":
        have = Counter()
        n = 0
        for r in db.q("SELECT src_tags FROM clean_item WHERE batch_id=? AND status IN ('new','hold')", (bid,)):
            n += 1
            have.update(srctags.split(r["src_tags"]))
        return {"kind": "sources", "tags": srctags.split(b.get("tags")), "remove": srctags.split(b.get("tags_rm")), "items": n,
                "have": [{"tag": t, "count": c} for t, c in have.most_common()], "store_tag": False, "stores": []}
    stores = Counter()
    for r in db.q("SELECT row FROM clean_item WHERE batch_id=? AND status IN ('new','hold')", (bid,)):
        stores[srctags.store_of(unpack(r["row"])) or ""] += 1
    return {"kind": "excel", "tags": srctags.split(b.get("tags")), "store_tag": bool(b.get("store_tag", 1)),
            "stores": [{"store": s, "count": n} for s, n in stores.most_common()]}


# ───────────────────────── 정리함 보기

BATCH_COLS = "id, created_at, file_name, total, note, tags, store_tag, kind, done_at, tags_rm, eye, mode"


def batches(db, limit=50, done=False):
    """진행 중 묶음(done=False) 또는 지난(끝난) 묶음(done=True), 새것부터."""
    out = []
    for b in db.q(f"SELECT {BATCH_COLS} FROM clean_batch WHERE {'done_at>0' if done else 'done_at=0'} ORDER BY id DESC LIMIT ?", (limit,)):
        c = db.one("""SELECT SUM(status='new') AS new, SUM(status='hold') AS hold, SUM(status='deleted') AS deleted,
            SUM(status='sent') AS sent FROM clean_item WHERE batch_id=?""", (b["id"],))
        out.append({**b, "done": bool(b["done_at"]), **{k: c[k] or 0 for k in ("new", "hold", "deleted", "sent")}})
    return out


def finish_if_empty(db, bid):
    """정리 중·보류가 하나도 안 남았으면 끝난 묶음으로. 끝났으면 True."""
    left = db.one("SELECT COUNT(*) AS n FROM clean_item WHERE batch_id=? AND status IN ('new','hold')", (bid,))["n"]
    if left:
        return False
    db.x("UPDATE clean_batch SET done_at=? WHERE id=? AND done_at=0", (time.time(), bid))
    return True


def finish(db, bid):
    """[묶음 끝내기]: 남은 상품이 있어도 끝난 묶음으로 (지난 묶음에서 다시 열 수 있음)."""
    if not db.one("SELECT 1 FROM clean_batch WHERE id=?", (bid,)):
        raise ValueError("정리함 묶음이 없습니다.")
    db.x("UPDATE clean_batch SET done_at=? WHERE id=? AND done_at=0", (time.time(), bid))


def reopen(db, bid):
    if not db.one("SELECT 1 FROM clean_batch WHERE id=?", (bid,)):
        raise ValueError("정리함 묶음이 없습니다.")
    db.x("UPDATE clean_batch SET done_at=0 WHERE id=?", (bid,))


def is_done(db, bid):
    return bool((db.one("SELECT done_at FROM clean_batch WHERE id=?", (bid,)) or {}).get("done_at"))


def video_urls(db, bid):
    """묶음 상세의 확인할 동영상 주소들 (정리 중·보류)."""
    out = []
    for r in _rows(db, bid):
        out += videocheck.urls_in(unpack(r["row"]).get("상세설명"))
    return list(dict.fromkeys(out))


def counts(db, bid):
    c = db.one("""SELECT COUNT(*) AS total, SUM(status='new') AS new, SUM(status='hold') AS hold, SUM(status='deleted') AS deleted,
        SUM(status='sent') AS sent, SUM(edited=1) AS edited FROM clean_item WHERE batch_id=?""", (bid,))
    return {k: c[k] or 0 for k in ("total", "new", "hold", "deleted", "sent", "edited")}


ITEM_COLS = "id, batch_id, ord, name, price, thumb, category, status, chem, chem_reason, edited, source_id"


def items(db, bid, status="", q="", page=1, size=100):
    w, a = ["batch_id=?"], [bid]
    if status in ("new", "hold", "deleted", "sent"):
        w.append("status=?")
        a.append(status)
    else:
        w.append("status!='deleted'")
    if q:
        if q.isdigit():
            w.append("(ord=? OR name LIKE ?)")
            a += [int(q), f"%{q}%"]
        else:
            w.append("(name LIKE ? OR category LIKE ?)")
            a += [f"%{q}%"] * 2
    where = " WHERE " + " AND ".join(w)
    total = db.one(f"SELECT COUNT(*) AS n FROM clean_item{where}", a)["n"]
    rows = db.q(f"SELECT {ITEM_COLS} FROM clean_item{where} ORDER BY ord LIMIT ? OFFSET ?", (*a, size, (page - 1) * size))
    return {"rows": rows, "total": total}


def item(db, iid=None, bid=None, ord_=None):
    r = (db.one(f"SELECT {ITEM_COLS}, row, orig_detail FROM clean_item WHERE id=?", (iid,)) if iid else
         db.one(f"SELECT {ITEM_COLS}, row, orig_detail FROM clean_item WHERE batch_id=? AND ord=?", (bid, ord_)))
    if not r:
        return None
    r["row"] = unpack(r["row"])
    r["has_orig"] = r.pop("orig_detail") is not None
    nb = lambda op, o: db.one(f"SELECT ord FROM clean_item WHERE batch_id=? AND status!='deleted' AND ord{op}? ORDER BY ord {o} LIMIT 1",  # noqa: E731
                              (r["batch_id"], r["ord"]))
    r["prev"], r["next"] = (nb("<", "DESC") or {}).get("ord"), (nb(">", "") or {}).get("ord")
    return r


def _rows(db, bid, statuses=("new", "hold")):
    m = ",".join("?" * len(statuses))
    for r in db.q(f"SELECT id, ord, name, row, orig_detail FROM clean_item WHERE batch_id=? AND status IN ({m}) ORDER BY ord",
                  (bid, *statuses)):
        yield r


def _save_rows(db, changed, now=None):
    """changed: [(id, 고친 줄, 처음 상세가 없던 것이면 처음 상세)]"""
    now = now or time.time()
    with db.tx() as c:
        for iid, row, orig in changed:
            c.execute("""UPDATE clean_item SET row=?, name=?, price=?, thumb=?, category=?, edited=1, updated_at=?,
                orig_detail=COALESCE(orig_detail, ?) WHERE id=?""",
                      (pack(row), str(row.get("상품명") or ""), convert.to_int(row.get("판매가")), (convert.thumbnails(row) or [""])[0],
                       str(row.get("카테고리") or ""), now, pack(orig) if orig is not None else None, iid))


def save_detail(db, iid, html):
    """④ 상세 편집 저장 (미리보기에서 고친 것). 스크립트·이벤트 속성은 뺀다."""
    r = db.one("SELECT row FROM clean_item WHERE id=?", (iid,))
    if not r:
        raise ValueError("정리함에 없는 상품입니다.")
    row = unpack(r["row"])
    html = re.sub(r"<script\b.*?</script>", "", str(html or ""), flags=re.I | re.S)
    html = re.sub(r"""\son[a-z]+\s*=\s*(["']).*?\1""", "", html, flags=re.I | re.S)
    old = row.get("상세설명") or ""
    _save_rows(db, [(iid, {**row, "상세설명": html}, old)])
    return {"length": len(html), "images": len(img_srcs(html))}


def revert_detail(db, iid):
    r = db.one("SELECT row, orig_detail FROM clean_item WHERE id=?", (iid,))
    if not r or r["orig_detail"] is None:
        return False
    row = unpack(r["row"])
    row["상세설명"] = unpack(r["orig_detail"])
    with db.tx() as c:
        c.execute("UPDATE clean_item SET row=?, orig_detail=NULL, edited=0, updated_at=? WHERE id=?", (pack(row), time.time(), iid))
    return True


def delete_items(db, ids):
    n = 0
    with db.tx() as c:
        for i in range(0, len(ids), 900):
            chunk = [int(x) for x in ids[i:i + 900]]
            n += c.execute(f"UPDATE clean_item SET status='deleted' WHERE status IN ('new','hold') AND id IN ({','.join('?' * len(chunk))})",
                           chunk).rowcount
    return n


def restore_items(db, ids):
    n = 0
    with db.tx() as c:
        for i in range(0, len(ids), 900):
            chunk = [int(x) for x in ids[i:i + 900]]
            n += c.execute(f"""UPDATE clean_item SET status=CASE WHEN chem IN ('chemical','unclear') THEN 'hold' ELSE 'new' END
                WHERE status='deleted' AND id IN ({','.join('?' * len(chunk))})""", chunk).rowcount
    return n


# ───────────────────────── ② 공통 이미지

def _batch_images(db, bid, scope="all"):
    """묶음의 상품마다 [(주소, 위치, 열쇠)] — scope all: 전부(기본), edge: 위 3장·아래 3장. 위치: 상단/하단/가운데."""
    out = []
    key_of = {}
    for r in _rows(db, bid):
        srcs = img_srcs(unpack(r["row"]).get("상세설명"))
        n = len(srcs)
        items = []
        for j, src in enumerate(srcs):
            pos = "상단" if j < banner.EDGE_N else "하단" if j >= n - banner.EDGE_N else "가운데"
            if scope == "edge" and pos == "가운데":
                continue
            k = key_of.get(src)
            if k is None:
                k = key_of[src] = banner.url_key(src)
            items.append((src, pos, k))
        out.append((r, items))
    return out


def hash_images(db, bid, scope="edge", progress=None, should_stop=None):
    """그림 비교용으로 묶음 상세의 이미지(상하단 자리 또는 전부)를 내려받아 그림 해시를 캐시에 남긴다."""
    if scope == "edge":   # 위1·아래1 먼저, 그다음 위2·아래2 …
        srcs = banner.edge_order(unpack(r["row"]).get("상세설명") for r in _rows(db, bid))
    else:
        srcs = [src for _, items in _batch_images(db, bid, scope) for src, _, _ in items]
    st = banner.fetch_hashes(db, srcs, progress, should_stop)
    banner.refresh_rule_hashes(db)
    return {**st, "scope": scope}


def _hashed_count(db, keys):
    done, k = 0, [x for x in keys if x]
    for i in range(0, len(k), 500):
        ch = k[i:i + 500]
        done += db.one(f"SELECT COUNT(*) AS n FROM img_hash WHERE key IN ({','.join('?' * len(ch))})", ch)["n"]
    return {"keys": len(k), "hashed": done}


def hashed_ratio(db, bid, scope="edge"):
    return _hashed_count(db, {k for _, items in _batch_images(db, bid, scope) for _, _, k in items})


def common_images(db, bid, min_count=2, limit=150, scope="all", use_hash=False, offset=0):
    """같은 이미지 묶음 중 min_count개 이상 상품에 든 것 — 기본은 전체 이미지를 주소 열쇠로만 센다(내려받지 않음, 빠름).
    use_hash: 받아 둔 그림 해시로 주소가 다른 같은 그림도 한 묶음으로 (정보 적은 해시는 빼고).
    상품 수 많은 순 그대로(내 템플릿이라고 뒤로 보내지 않음) — limit개씩, offset부터 (더 보기).
    → {total, images:[{id, src 대표, srcs 묶인 주소들, n_urls, count 상품 수, pos, rows, remembered, tpl_maybe}], more, shown, hashed}
    tpl_maybe: 내 스토어 템플릿 HTML·올린 템플릿 이미지와 주소가 정확히 같음 (알려 주기만 — 고르고 뺄 수 있음)."""
    data = _batch_images(db, bid, scope)
    keys = {k for _, items in data for _, _, k in items}
    keys.discard("")
    hashes = banner.cached(db, keys) if use_hash else {}
    grp = banner.group_keys(list(keys), hashes) if hashes else {}
    tpl_keys = banner.template_keys(db)
    rules = db.q("SELECT key, hash FROM clean_rule WHERE kind='image'")
    rule_keys = {r["key"] for r in rules}
    rule_hashes = [r["hash"] for r in rules if banner.informative(r["hash"])] if use_hash else []
    # 1) 묶음마다 상품 수만 센다 (가벼움 — 1만 상품·20만 장도 금방)
    cnt, gkeys = {}, {}
    for _, items in data:
        for g in {grp.get(k, k) for _, _, k in items if k}:
            cnt[g] = cnt.get(g, 0) + 1
    if grp:
        for k in keys:
            gkeys.setdefault(grp.get(k, k), set()).add(k)
    keys_of = lambda g: gkeys.get(g) or {g}   # noqa: E731
    need = max(2, int(min_count or 2))
    picked = [g for g, n in cnt.items() if n >= need or (n and keys_of(g) & rule_keys)]
    picked.sort(key=lambda g: (-cnt[g], g))   # 상품 수 많은 순 — 잘리는 것은 늘 가장 작은 것
    offset = max(0, int(offset or 0))
    page = picked[offset:offset + limit]
    # 2) 보여 줄 묶음만 주소·자리·행 모으기
    info = {g: {"srcs": {}, "rows": [], "pos": [0, 0, 0]} for g in page}
    for r, items in data:
        seen = set()
        for src, pos, k in items:
            g = grp.get(k, k)
            x = info.get(g)
            if x is None:
                continue
            x["srcs"][src] = x["srcs"].get(src, 0) + 1
            x["pos"][0 if pos == "상단" else 1 if pos == "하단" else 2] += 1
            if g not in seen:
                seen.add(g)
                if len(x["rows"]) < 5:
                    x["rows"].append(r["ord"])
    out = []
    for g in page:
        x, ks = info[g], keys_of(g)
        h = next((hashes[k] for k in ks if k in hashes), "")
        remembered = bool(ks & rule_keys) or bool(h and banner.informative(h) and any(banner.ham(h, rh) <= banner.HAM_MAX for rh in rule_hashes))
        top, bot, _ = x["pos"]
        pos = "상단" if top >= bot and top else "하단" if bot else "가운데"
        srcs = sorted(x["srcs"], key=lambda s_: -x["srcs"][s_])
        out.append({"id": g, "src": srcs[0], "srcs": srcs[:200], "keys": sorted(ks)[:400], "n_urls": len(ks),
                    "count": cnt[g], "pos": pos, "rows": x["rows"], "remembered": remembered,
                    "tpl_maybe": bool(ks & tpl_keys), "by_hash": len(ks) > 1})
    return {"total": len(data), "images": out, "offset": offset, "shown": offset + len(out), "all": len(picked),
            "more": max(0, len(picked) - offset - len(out)), "hashed": _hashed_count(db, keys) if use_hash else None,
            "scope": scope, "use_hash": bool(use_hash), "keys": len(keys), "auto": auto_images(db, bid, min_count) if not offset else []}


def auto_images(db, bid, min_count=2):
    """넣을 때 기억한 배너를 자동으로 뺀 기록 (보기만) — min_count개 이상 상품에서 뺀 배너 묶음, 상품 많은 순.
    [{id, src 이 파일 주소, value 기억한 주소, label, pos, count 상품 수, imgs, n_urls, urls, still 아직 기억 중}]. 예전 묶음은 []."""
    b = db.one("SELECT auto_imgs FROM clean_batch WHERE id=?", (bid,)) or {}
    try:
        hits = json.loads(b.get("auto_imgs") or "[]") or []
    except (TypeError, ValueError):
        return []
    have = {r["key"] for r in db.q("SELECT key FROM clean_rule WHERE kind='image'")}
    out = []
    for h in hits:
        if not isinstance(h, dict) or int(h.get("items") or 0) < max(1, int(min_count or 2)):
            continue
        out.append({"id": str(h.get("id") or ""), "src": h.get("src") or h.get("value") or "", "value": h.get("value") or "",
                    "label": h.get("label") or "", "pos": h.get("pos") or "", "count": int(h.get("items") or 0),
                    "imgs": int(h.get("imgs") or 0), "n_urls": int(h.get("n_urls") or 1), "urls": h.get("urls") or [],
                    "still": bool(set(h.get("rule_keys") or []) & have) if h.get("rule_keys") else True})
    return out


# ───────────────────────── ② 중복 썸네일 (대표 썸네일 주소가 같은 상품)

def dup_thumbs(db, bid, same_cat=True, limit=300):
    """이 묶음 안에서 대표 썸네일 주소(주소 열쇠)가 같은 상품 묶음 + 이미 있는 원본과 대표 썸네일이 같은 것.
    same_cat: 카테고리까지 같은 것끼리만 (기본). 정리 중·보류 상품만 (지운 것·넣은 것 빼고).
    → {groups:[{id, thumb, category, items:[{id, ord, name, price, category, status}], existing:[원본 정보], drop:[추천대로 뺄 id]}],
       n_groups, n_items, n_existing, n_drop}"""
    from . import inventory
    rows = db.q(f"SELECT {ITEM_COLS} FROM clean_item WHERE batch_id=? AND status IN ('new','hold') AND thumb!='' ORDER BY ord", (bid,))
    by = {}
    for r in rows:
        k = banner.url_key(r["thumb"])
        if not k:
            continue
        g = (k, str(r["category"] or "").strip()) if same_cat else (k, "")
        by.setdefault(g, []).append(r)
    # 이미 있는 원본: 원본 구분값(img_key = 대표 썸네일 주소 지문)이 같은 것 — 이 묶음이 가져온 원본 자신은 빼고
    fps = {}
    for g, items in by.items():
        fps.setdefault(_thumb_fp(items[0]["thumb"]), []).append(g)
    found = {}
    fl = list(fps)
    for i in range(0, len(fl), 900):
        ch = fl[i:i + 900]
        for r in db.q(f"SELECT id, name, price, category, img_key FROM sources WHERE img_key IN ({','.join('?' * len(ch))})", ch):
            for g in fps.get(r["img_key"], []):
                found.setdefault(g, []).append(r)
    groups = []
    for g, items in by.items():
        own = {it["source_id"] for it in items if it.get("source_id")}
        ex = [x for x in found.get(g, []) if x["id"] not in own and (not same_cat or str(x["category"] or "").strip() == g[1])]
        if len(items) < 2 and not ex:
            continue
        groups.append({"id": f"{len(groups) + 1}", "key": g[0], "thumb": items[0]["thumb"], "category": g[1] if same_cat else "",
                       "items": [{k: it[k] for k in ("id", "ord", "name", "price", "category", "status")} for it in items[:200]],
                       "n_items": len(items), "existing": ex[:20], "n_existing": len(ex),
                       "drop": [it["id"] for it in items[1:]]})
    info = inventory.origin_info(db, {x["id"] for gr in groups for x in gr["existing"]})
    for gr in groups:
        gr["existing"] = [{"id": x["id"], "name": x["name"], "price": x["price"], "category": x["category"],
                           "tags": (info.get(x["id"]) or {}).get("tags", []),
                           "where": inventory.copies_text(info[x["id"]]) if x["id"] in info else "복사 안 함"} for x in gr["existing"]]
    groups.sort(key=lambda gr: (-(gr["n_items"] + gr["n_existing"]), gr["items"][0]["ord"]))
    return {"groups": groups[:limit], "more": max(0, len(groups) - limit), "n_groups": len(groups),
            "n_items": sum(gr["n_items"] for gr in groups), "n_existing": sum(1 for gr in groups if gr["n_existing"]),
            "n_drop": sum(len(gr["drop"]) for gr in groups), "same_cat": bool(same_cat), "total": len(rows)}


def _thumb_fp(thumb):
    """원본 구분값(sources.img_key)과 같은 방식의 대표 썸네일 지문 (convert.source_fingerprint의 썸네일 쪽)."""
    import hashlib
    return hashlib.sha1(("img:" + convert._norm_url(str(thumb or ""))).encode()).hexdigest()[:24]


def _expand_keys(db, bid, keys, scope="all"):
    """고른 열쇠들 + 이 묶음 안에서 같은 그림(받아 둔 해시)으로 묶이는 열쇠들."""
    all_keys = {k for _, items in _batch_images(db, bid, scope) for _, _, k in items}
    all_keys.discard("")
    all_keys |= set(keys)
    hashes = banner.cached(db, all_keys)
    grp = banner.group_keys(list(all_keys), hashes)
    want = {grp[k] for k in keys if k in grp}
    return {k for k in all_keys if grp[k] in want}


def remove_common(db, bid, srcs=None, remember=False, keys=None, expand=False, groups=None):
    """고른 이미지(주소들 또는 열쇠들)를 묶음 상세에서 뺀다. expand: 같은 그림 묶음까지.
    원본 상세이므로 내 템플릿과 같아 보이는 이미지도 뺀다 (스토어 템플릿 상단·하단은 올릴 때 뺀 뒤에 따로 붙음).
    groups: 화면에서 고른 묶음마다 열쇠 목록 — 기억할 때 같은 묶음은 한 배너로 (다음 엑셀에서 한 카드로 보여 줌)."""
    keys = {k for k in (keys or []) if k} | {banner.url_key(s) for s in (srcs or []) if s}
    keys.discard("")
    if not keys:
        raise ValueError("지울 이미지를 골라 주세요.")
    if expand:
        keys = _expand_keys(db, bid, keys)
    changed, n_img, rep = [], 0, {}
    for r in _rows(db, bid):
        row = unpack(r["row"])
        old = row.get("상세설명") or ""
        for s in img_srcs(old):
            k = banner.url_key(s)
            if k in keys:
                rep.setdefault(k, s)
        html, n = banner.remove_where(old, lambda s: banner.url_key(s) in keys)
        if n:
            n_img += n
            changed.append((r["id"], {**row, "상세설명": html}, old))
    _save_rows(db, changed)
    remembered = 0
    if remember:
        grp = {}
        for g in groups or []:   # 화면 묶음 그대로
            g = sorted({str(k) for k in (g or []) if k} & keys)
            for k in g:
                grp.setdefault(k, g[0])
        rest = [k for k in keys if k not in grp]   # 나머지는 받아 둔 그림 해시로 같은 그림끼리
        if rest:
            same = banner.group_keys(rest, banner.cached(db, rest))
            grp.update({k: same[k] for k in rest})
        remembered = banner.remember(db, [(rep.get(k, k), k, grp.get(k, k)) for k in keys])
    return {"items": len(changed), "images": n_img, "remembered": remembered, "keys": len(keys)}


def edges(db, bid, page=1, size=60):
    """상하단 자리 모아 보기: 상품마다 위 3장·아래 3장. 각 이미지에 열쇠·기억함 표시·내 템플릿과 주소가 같음(알려 주기만)."""
    rows = list(_rows(db, bid))
    total = len(rows)
    page = max(1, int(page or 1))
    size = max(10, min(200, int(size or 60)))
    part = rows[(page - 1) * size: page * size]
    tpl_keys = banner.template_keys(db)
    rule_keys = {r["key"] for r in db.q("SELECT key FROM clean_rule WHERE kind='image'")}
    items, keys = [], set()
    for r in part:
        row = unpack(r["row"])
        top, bot = banner.edge_srcs(row.get("상세설명"))
        items.append({"id": r["id"], "ord": r["ord"], "name": r["name"], "top": top, "bottom": bot})
        keys |= {banner.url_key(s) for s in top + bot}
    keys.discard("")
    hashes = banner.cached(db, keys)
    info = {}
    for k in keys:
        info[k] = {"tpl_maybe": k in tpl_keys, "remembered": k in rule_keys, "hashed": k in hashes}
    for it in items:
        for part_ in ("top", "bottom"):
            it[part_] = [{"src": s, "key": banner.url_key(s), **info.get(banner.url_key(s), {})} for s in it[part_]]
    return {"total": total, "page": page, "size": size, "items": items}


def delete_rules(db, ids):
    with db.tx() as c:
        return c.execute(f"DELETE FROM clean_rule WHERE id IN ({','.join('?' * len(ids))})", [int(i) for i in ids]).rowcount if ids else 0


# ───────────────────────── ③ 전화번호

def _kind(db, bid):
    return (db.one("SELECT kind FROM clean_batch WHERE id=?", (bid,)) or {}).get("kind") or "excel"


def find_phones(db, bid):
    out = []
    detail_only = _kind(db, bid) == "sources"   # 원본에서 가져온 묶음은 상세만 원본에 반영 → 상세 글자만 찾음
    for r in _rows(db, bid):
        row = unpack(r["row"])
        hits = []
        parts = _texts(row.get("상세설명"))
        for k, p in enumerate(parts):
            if k % 2 == 0 and p:
                hits += [{"text": t, "kind": kind, "where": "상세"} for t, kind in find_phones_in(p)]
        if not detail_only:
            for c, key in option_names(row):
                hits += [{"text": t, "kind": kind, "where": "옵션"} for t, kind in find_phones_in(str(c[key]))]
            hits += [{"text": t, "kind": kind, "where": "상품명"} for t, kind in find_phones_in(str(row.get("상품명") or ""))]
        if hits:
            out.append({"id": r["id"], "ord": r["ord"], "name": r["name"], "hits": hits})
    return out


def remove_phones(db, picks):
    """picks: [{id, text}] → 상세 글자·옵션명·상품명에서 그 번호를 지움 (이미지 주소 속 숫자는 건드리지 않음)."""
    by = {}
    for p in picks or []:
        if p.get("id") and p.get("text"):
            by.setdefault(int(p["id"]), set()).add(str(p["text"]))
    changed, n = [], 0
    for iid, texts in by.items():
        r = db.one("SELECT row FROM clean_item WHERE id=?", (iid,))
        if not r:
            continue
        row = unpack(r["row"])
        old = row.get("상세설명") or ""
        parts = _texts(old)
        for k in range(0, len(parts), 2):
            for t in texts:
                if t in parts[k]:
                    n += parts[k].count(t)
                    parts[k] = parts[k].replace(t, "")
        row["상세설명"] = "".join(parts)
        for c, key in option_names(row):
            v = str(c[key])
            for t in texts:
                if t in v:
                    n += 1
                    v = re.sub(r"\s{2,}", " ", v.replace(t, "")).strip()
            c[key] = v
        name = str(row.get("상품명") or "")
        for t in texts:
            if t in name:
                n += 1
                name = re.sub(r"\s{2,}", " ", name.replace(t, "")).strip()
        row["상품명"] = name
        changed.append((iid, row, old))
    _save_rows(db, changed)
    return {"items": len(changed), "removed": n}


# ───────────────────────── ⑤ 잘린·빈 상세 · ⑥ 빈 칸

def broken_details(db, bid):
    cut, empty = [], []
    for r in _rows(db, bid):
        html = str(unpack(r["row"]).get("상세설명") or "")
        tail = html.rstrip()
        if len(html) >= EXCEL_CELL_MAX - 64 or (tail and tail.rfind("<") > tail.rfind(">")):
            cut.append({"id": r["id"], "ord": r["ord"], "name": r["name"], "length": len(html)})
        elif not img_srcs(html) and not text_of(html):
            empty.append({"id": r["id"], "ord": r["ord"], "name": r["name"], "length": len(html)})
    return {"cut": cut, "empty": empty}


MISSING_COLS = ("상품명", "판매가", "상세설명", "썸네일", "카테고리")


def missing_fields(db, bid, cols=None):
    cols = [c for c in (cols or ("상품명", "판매가", "상세설명")) if c in MISSING_COLS]
    out = []
    for r in _rows(db, bid):
        row = unpack(r["row"])
        miss = []
        for c in cols:
            v = row.get(c)
            if c == "판매가":
                bad = convert.to_int(v) <= 0
            elif c == "상세설명":
                bad = not img_srcs(v) and not text_of(v)
            elif c == "썸네일":
                bad = not convert.thumbnails(row)
            else:
                bad = v in (None, "") or not str(v).strip()
            if bad:
                miss.append(c)
        if miss:
            out.append({"id": r["id"], "ord": r["ord"], "name": r["name"], "missing": miss})
    return out


# ───────────────────────── ⑦ 카테고리·생활화학

def categories(db, bid):
    from . import chem, naver
    cats = naver.cached_categories() or {}
    cfg = config.load()
    groups = {}
    for r in db.q("SELECT id, category, status, chem FROM clean_item WHERE batch_id=? AND status IN ('new','hold')", (bid,)):
        g = groups.setdefault(r["category"], {"category": r["category"], "count": 0, "hold": 0})
        g["count"] += 1
        g["hold"] += r["status"] == "hold"
    norm_leaves = {convert.cat_norm(n) for n in cats}
    out = []
    for cat, g in groups.items():
        cid, how = convert.find_category(cat, cats, cfg)
        if not cats:
            status = "unknown"
        elif not str(cat).strip():
            status = "empty"
        elif cid:
            status = "ok" if not how else "mapped"
        elif ">" not in str(cat) and not str(cat).isdigit():
            status = "format"
        elif any(x.startswith(convert.cat_norm(cat) + ">") for x in norm_leaves):
            status = "mid"
        else:
            status = "missing"
        name = next((n for n, i in cats.items() if i == cid), "") if cid else ""
        out.append({**g, "status": status, "naver": name, "cat_id": cid, "chem": chem.is_chemical(cid) if cid else None,
                    "suggest": [] if cid else convert.category_suggestions(cat, cats, 5)})
    order = {"empty": 0, "format": 1, "missing": 2, "mid": 3, "mapped": 4, "unknown": 5, "ok": 6}
    out.sort(key=lambda g: (order.get(g["status"], 9), -(g["chem"] or 0), -g["count"]))
    return {"groups": out, "have_categories": bool(cats)}


def set_category(db, bid, to, from_cat=None, ids=None):
    """카테고리 바꾸기: 그 카테고리(from_cat)의 상품 전부 또는 고른 상품(ids). 바꾼 상품은 생활화학 판정을 지움(다시 판정)."""
    from . import naver
    to = str(to or "").strip()
    if not to or to not in (naver.cached_categories() or {}):
        raise ValueError("네이버 카테고리 목록에서 골라 주세요.")
    if ids:
        rows = db.q(f"SELECT id, row FROM clean_item WHERE id IN ({','.join('?' * len(ids))}) AND status IN ('new','hold')",
                    [int(i) for i in ids])
    else:
        rows = db.q("SELECT id, row FROM clean_item WHERE batch_id=? AND category=? AND status IN ('new','hold')", (bid, from_cat or ""))
    changed = [(r["id"], {**unpack(r["row"]), "카테고리": to}, None) for r in rows]
    _save_rows(db, changed)
    with db.tx() as c:
        for iid, _, _ in changed:
            c.execute("UPDATE clean_item SET chem='', chem_reason='', status=CASE WHEN status='hold' THEN 'new' ELSE status END WHERE id=?", (iid,))
    return len(changed)


def judge_chem(db, bid, progress=None, should_stop=None):
    """⑦ 생활화학: 상품 카테고리가 인증 대상인지 네이버에서 확인하고, 대상이면 물건·화학제품을 판정(애매하면 AI).
    화학제품·애매는 '생활화학 보류'(원본으로 넣지 않음)."""
    from . import chem, naver
    cfg = config.load()
    cats = naver.cached_categories() or {}
    rows = db.q("SELECT id, name, row FROM clean_item WHERE batch_id=? AND status IN ('new','hold')", (bid,))
    cid_of = {}
    for r in rows:
        cid_of[r["id"]] = convert.find_category(unpack(r["row"]).get("카테고리"), cats, cfg)[0]
    checked, err = chem.check_categories(db, [c for c in cid_of.values() if c], progress, should_stop)
    target = [r for r in rows if chem.is_chemical(cid_of.get(r["id"]))]
    if progress:
        progress(0, len(target), f"물건·화학제품 판정 중 {len(target):,}개 (애매한 것은 AI)")
    items_ = []
    for r in target:
        row = unpack(r["row"])
        items_.append({"id": r["id"], "name": r["name"], "category": row.get("카테고리") or "", "options": chem.option_text(row)})
    res = chem.classify(cfg, items_)
    st = {"checked_categories": checked, "target": len(target), "tool": 0, "chemical": 0, "unclear": 0, "error": err}
    with db.tx() as c:
        for it in items_:
            kind, why = res.get(str(it["id"]), ("unclear", ""))
            st[kind] += 1
            c.execute("UPDATE clean_item SET chem=?, chem_reason=?, status=? WHERE id=?",
                      (kind, why[:200], "new" if kind == "tool" else "hold", it["id"]))
        # 대상이 아닌 카테고리는 판정을 지움 (카테고리를 바꿨을 때)
        judged = {x["id"] for x in items_}
        for r in rows:
            if r["id"] not in judged and chem.is_chemical(cid_of.get(r["id"])) is False:
                c.execute("UPDATE clean_item SET chem='', chem_reason='', status=CASE WHEN status='hold' THEN 'new' ELSE status END WHERE id=?",
                          (r["id"],))
    return st


def set_chem(db, ids, kind):
    """보류 목록에서 사람이 판정을 바꿈: tool → 정리 중으로(올릴 때 '인증 대상 아님'), chemical·unclear → 보류."""
    if kind not in ("tool", "chemical", "unclear"):
        raise ValueError("판정 값이 올바르지 않습니다.")
    with db.tx() as c:
        return c.execute(f"""UPDATE clean_item SET chem=?, chem_reason='직접 정함', status=? WHERE status IN ('new','hold')
            AND id IN ({','.join('?' * len(ids))})""", (kind, "new" if kind == "tool" else "hold", *[int(i) for i in ids])).rowcount


def hold_list(db, bid):
    return db.q(f"SELECT {ITEM_COLS} FROM clean_item WHERE batch_id=? AND status='hold' ORDER BY ord", (bid,))


# ───────────────────────── ⑧ 원본으로 넣기·엑셀 저장

def to_sources(db, bid, ids=None, progress=None, should_stop=None):
    """정리 중(new)인 상품을 원본 상품으로 (보류·지운 것은 빼고). 상품명이 완전히 같은 원본이 이미 있으면 '상품명 중복'으로 넣지 않음
    (덮어쓰지 않음 — 그 상품은 정리함에 그대로 남음, 엑셀 불러오기와 같음).
    생활화학 판정 '물건'은 원본에도 남겨 올릴 때 '인증 대상 아님'으로."""
    from . import inventory
    if _kind(db, bid) == "sources":
        raise ValueError("업스타 원본에서 가져온 묶음은 [원본에 반영]으로 원본 상세를 바꿉니다 (새 원본으로 넣지 않음).")
    if ids:
        rows = db.q(f"SELECT id, row, chem FROM clean_item WHERE status='new' AND batch_id=? AND id IN ({','.join('?' * len(ids))}) ORDER BY ord",
                    [bid, *[int(i) for i in ids]])
    else:
        rows = db.q("SELECT id, row, chem FROM clean_item WHERE batch_id=? AND status='new' ORDER BY ord", (bid,))
    if not rows:
        raise ValueError("원본으로 넣을 상품이 없습니다 (정리 중인 상품만 넣습니다 — 생활화학 보류는 빼고).")
    b = db.one("SELECT file_name, tags, store_tag, eye, mode FROM clean_batch WHERE id=?", (bid,)) or {}
    chem_of = {r["id"]: r["chem"] for r in rows}
    ready = b.get("mode") == "ready"   # 이름 완성 상품 넣기 → 상세 정리: 파일 상품명이 후보상품명①번
    st = inventory.import_rows(db, ((r["id"], unpack(r["row"])) for r in rows), f"상세 정리 · {b.get('file_name') or ''}",
                               total_hint=len(rows), progress=progress, should_stop=should_stop,
                               src_tags=srctags.split(b.get("tags")), store_tag=bool(b.get("store_tag")),
                               ready=ready, mark_eye=bool(b.get("eye")),
                               method="ready" if ready else "collect", file=b.get("file_name") or "", via="상세 정리")
    now = time.time()
    tools = 0
    with db.tx() as c:
        for iid, sid in st.pop("refs").items():
            c.execute("UPDATE clean_item SET status='sent', source_id=?, updated_at=? WHERE id=?", (sid, now, iid))
            if chem_of.get(iid) == "tool":
                tools += 1
                c.execute("UPDATE sources SET chem_judge='tool', chem_reason='상세 정리에서 판정' WHERE id=?", (sid,))
    st["chem_tool"] = tools
    st["batch_id"] = bid
    st["finished"] = finish_if_empty(db, bid)   # 남은 것이 없으면 끝난 묶음 (지난 묶음으로)
    return st


# ───────────────────────── 업스타 원본에서 가져와 상세만 정리 → 원본에 반영

def from_sources(db, sids, progress=None, should_stop=None):
    """고른 원본을 정리함 새 묶음으로 (업스타 원본에서 가져옴). 항목 = 원본 데이터 복사 + 원본 번호 + 그 원본의 출처 태그.
    원본의 가격·판매자코드·브랜드 등은 건드리지 않는다(자동 고침 없음). '다음에도 빼기'로 기억한 공통 이미지는 뺌(처음 상세는 남겨 되돌릴 수 있음).
    같은 원본이 진행 중인 다른 '원본에서 가져온 묶음'에 남아 있으면 거기서는 빼고 새 묶음으로 옮김 (두 묶음이 같은 원본을 덮어쓰며 섞이지 않게).
    그림 해시·동영상 확인 미리 받기는 뒤에서 (기다리지 않음). → {batch_id, total, rule_imgs, moved}"""
    sids = sorted({int(s) for s in sids})
    if not sids:
        raise ValueError("고른 원본이 없습니다.")
    rule_srcs = banner.Remover(db).track()
    now = time.time()
    total = len(sids)
    if progress:
        progress(0, total, "원본 읽는 중")
    bid = None
    cols, n_rule, k, htmls = [], 0, 0, []
    CH = 500
    for i in range(0, len(sids), CH):
        if should_stop and should_stop():
            break
        ch = sids[i:i + CH]
        rows = db.q(f"SELECT id, name, data, src_tags FROM sources WHERE id IN ({','.join('?' * len(ch))}) ORDER BY id", ch)
        if bid is None and rows:
            bid = db.x("INSERT INTO clean_batch(created_at, file_name, kind, store_tag) VALUES(?,?,?,0)",
                       (now, f"업스타 원본에서 가져옴 · {total:,}개", "sources"))
        vals = []
        for s in rows:
            k += 1
            row = unpack(s["data"])
            for key in row:
                if key not in cols:
                    cols.append(key)
            orig = None
            if rule_srcs.active:
                html, n = rule_srcs(row.get("상세설명") or "")
                if n:
                    orig, n_rule = row.get("상세설명") or "", n_rule + n
                    row = {**row, "상세설명": html}
            htmls.append(row.get("상세설명"))
            vals.append((bid, k, str(s["name"] or ""), convert.to_int(row.get("판매가")), (convert.thumbnails(row) or [""])[0],
                         str(row.get("카테고리") or ""), pack(row), pack(orig) if orig is not None else None, int(orig is not None),
                         s["id"], s["src_tags"] or "", now))
        if vals:
            with db.tx() as c:
                c.executemany("""INSERT INTO clean_item(batch_id, ord, name, price, thumb, category, row, orig_detail, edited, source_id, src_tags, updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", vals)
        if progress:
            progress(min(i + CH, total), total, "원본을 정리함에 담는 중")
    if bid is None:
        raise ValueError("고른 원본이 없습니다 (그새 지워졌을 수 있음).")
    # 같은 원본이 진행 중인 다른 묶음에 있으면 거기서는 뺌 (새 묶음 것만 남김)
    moved = 0
    with db.tx() as c:
        moved = c.execute("""UPDATE clean_item SET status='deleted', updated_at=? WHERE batch_id!=? AND status IN ('new','hold')
            AND source_id IN (SELECT source_id FROM clean_item WHERE batch_id=?)
            AND batch_id IN (SELECT id FROM clean_batch WHERE kind='sources' AND done_at=0)""", (now, bid, bid)).rowcount
    if moved:
        for r in db.q("SELECT id FROM clean_batch WHERE kind='sources' AND done_at=0 AND id!=?", (bid,)):
            finish_if_empty(db, r["id"])
    note = "원본 상세만 정리 → [원본에 반영]" + (f" · 기억한 공통 이미지 뺌 {n_rule:,}장" if n_rule else "") + (f" · 다른 진행 중 묶음에서 옮겨 옴 {moved:,}개" if moved else "")
    hits = rule_srcs.report()
    db.x("UPDATE clean_batch SET columns=?, total=?, note=?, file_name=?, auto_imgs=? WHERE id=?",
         (json.dumps(cols, ensure_ascii=False), k, note, f"업스타 원본에서 가져옴 · {k:,}개", json.dumps(hits, ensure_ascii=False) if hits else "", bid))
    _prefetch_batch(db, bid, htmls)
    return {"batch_id": bid, "total": k, "rule_imgs": n_rule, "moved": moved, "rule_hits": banner.hits_brief(hits)}


def _apply_targets(db, bid, ids=None):
    w, a = "batch_id=? AND status IN ('new','hold') AND source_id IS NOT NULL", [bid]
    if ids:
        w += f" AND id IN ({','.join('?' * len(ids))})"
        a += [int(i) for i in ids]
    return db.q(f"SELECT id, source_id, row FROM clean_item WHERE {w} ORDER BY ord", a)


def apply_preview(db, bid, ids=None):
    """[원본에 반영] 2차 확인용: 바뀐 원본 수·같은 것·등록 중·없어진 원본, 판매 중 복사본 수(네이버 상세만 바꿈)."""
    st = {"items": 0, "changed": 0, "same": 0, "busy": 0, "gone": 0, "live": 0, "unsent": 0}
    for r in _apply_targets(db, bid, ids):
        st["items"] += 1
        s = db.one("SELECT data FROM sources WHERE id=?", (r["source_id"],))
        if not s:
            st["gone"] += 1
            continue
        if str(unpack(r["row"]).get("상세설명") or "") == str(unpack(s["data"]).get("상세설명") or ""):
            st["same"] += 1
            continue
        if db.one("SELECT 1 FROM listings WHERE source_id=? AND status IN ('queued','running')", (r["source_id"],)):
            st["busy"] += 1
            continue
        st["changed"] += 1
        st["live"] += db.one("SELECT COUNT(*) AS n FROM listings WHERE source_id=? AND origin_no!='' AND status!='deleted'", (r["source_id"],))["n"]
        st["unsent"] += db.one("SELECT COUNT(*) AS n FROM listings WHERE source_id=? AND origin_no=''", (r["source_id"],))["n"]
    b = db.one("SELECT tags, tags_rm FROM clean_batch WHERE id=?", (bid,)) or {}
    st["tags_add"], st["tags_rm"] = srctags.split(b.get("tags")), srctags.split(b.get("tags_rm"))   # 반영할 때 출처 태그도
    return st


def apply_to_sources(db, bid, ids=None, progress=None, should_stop=None):
    """원본에서 가져온 묶음 → 원본에 반영: 상세(상세설명)만 원본에 덮어씀 (상품명·가격·옵션·카테고리 그대로).
    원본 상세 고치기와 같은 수정 기록을 남겨 원본 상세 창 [마지막 수정 되돌리기]로 되돌릴 수 있다.
    바뀐 것 없는 항목·지금 등록 중인 원본·없어진 원본은 건너뜀(등록 중은 정리함에 남아 나중에 다시 반영).
    판매 중 복사본(잠긴 것 포함)은 '네이버 상세 바꾸기 대기' → 이어서 상세만 바꿈. → 결과 + detail_push(복사본 번호들)"""
    from . import engine, srcedit
    if _kind(db, bid) != "sources":
        raise ValueError("업스타 원본에서 가져온 묶음만 원본에 반영할 수 있습니다.")
    rows = _apply_targets(db, bid, ids)
    if not rows:
        raise ValueError("반영할 상품이 없습니다 (지운 상품·이미 반영한 상품은 빼고).")
    st = {"applied": 0, "same": 0, "busy": 0, "gone": 0, "busy_ids": []}
    changed_sids, done_sids = [], []
    now = time.time()
    for k, r in enumerate(rows, 1):
        if should_stop and should_stop():
            break
        s = db.one("SELECT data FROM sources WHERE id=?", (r["source_id"],))
        if not s:
            st["gone"] += 1
            continue
        new = str(unpack(r["row"]).get("상세설명") or "")
        cur_row = unpack(s["data"])
        if new == str(cur_row.get("상세설명") or ""):
            st["same"] += 1
            db.x("UPDATE clean_item SET status='sent', updated_at=? WHERE id=?", (now, r["id"]))
            done_sids.append(r["source_id"])
            continue
        if db.one("SELECT 1 FROM listings WHERE source_id=? AND status IN ('queued','running')", (r["source_id"],)):
            st["busy"] += 1
            if len(st["busy_ids"]) < 50:
                st["busy_ids"].append(r["source_id"])
            continue
        if not new.strip():
            st["empty"] = st.get("empty", 0) + 1   # 빈 상세로는 덮어쓰지 않음 (정리함에 남음)
            continue
        before = {"상세설명": cur_row.get("상세설명"), "옵션상품": cur_row.get("옵션상품")}
        srcedit._write(db, r["source_id"], {**cur_row, "상세설명": new}, "상세(상세 정리)", before, f"상세 정리 묶음 #{bid}에서 반영")
        db.x("UPDATE clean_item SET status='sent', updated_at=? WHERE id=?", (now, r["id"]))
        changed_sids.append(r["source_id"])
        done_sids.append(r["source_id"])
        st["applied"] += 1
        if progress and (k % 20 == 0 or k == len(rows)):
            progress(k, len(rows), f"원본에 반영 {k:,}/{len(rows):,}")
    # 출처 태그: 원본마다 있던 태그는 그대로 두고, 묶음에서 정한 '더할 태그'·'뺄 태그'만 반영 (반영한·바뀐 것 없던 원본)
    b = db.one("SELECT tags, tags_rm FROM clean_batch WHERE id=?", (bid,)) or {}
    add, rm = srctags.split(b.get("tags")), srctags.split(b.get("tags_rm"))
    if (add or rm) and done_sids:
        st["tags_changed"] = srctags.apply(db, done_sids, add, rm)
    lids = engine.mark_detail_push(db, changed_sids) if changed_sids else []
    st["detail_push"] = lids
    st["live"] = len(lids)
    st["batch_id"] = bid
    st["finished"] = finish_if_empty(db, bid)   # 남은 것이 없으면 끝난 묶음 (지난 묶음으로)
    return st


def export_xlsx(db, bid, statuses=("new", "hold")):
    """정리한 엑셀 (올린 엑셀과 같은 열 순서, 목록 칸은 셀업처럼 ['…'] 글자). → (바이트, 파일 이름)"""
    import openpyxl
    b = db.one("SELECT * FROM clean_batch WHERE id=?", (bid,))
    if not b:
        raise ValueError("정리함 묶음이 없습니다.")
    cols = json.loads(b["columns"] or "[]")
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Sheet")
    ws.append(cols)
    for r in _rows(db, bid, statuses):
        row = unpack(r["row"])
        out = []
        for c in cols:
            v = row.get(c)
            if isinstance(v, (list, dict)):
                v = str(v)
            out.append("" if v is None else v)
        ws.append(out)
    buf = io.BytesIO()
    wb.save(buf)
    stem = os.path.splitext(b["file_name"] or "정리")[0]
    return buf.getvalue(), f"{stem}_수정.xlsx"
