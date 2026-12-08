"""중복 골라내기: 이미 넣은 원본 중 같은 상품이 여럿인 묶음을 찾아 하나만 남기고 정리한다.

묶음 두 가지
- img  : 대표 썸네일 주소가 같음 (https·쿼리(?type=…)·#·대소문자 빼고 호스트+경로가 같으면 같은 주소 — convert._norm_url)
- name : 업스타 기준상품명이 같음 (앞뒤 공백 빼고, 띄어쓰기 여러 칸 = 한 칸, 영문 대소문자 무시)

원본마다 비교 열쇠(dup_img·dup_name)를 열로 두고 색인을 걸어 GROUP BY로 바로 센다 (16만 개도 한 번에).
열쇠는 상품명·썸네일이 바뀌면(트리거가 비움) 또는 새로 들어오면(비어 있음) 이 화면을 열 때 채운다.
'중복 아님'으로 표시한 묶음은 그때의 원본 번호를 남겨 두고, 그 원본들만 있는 동안은 목록에서 뺀다 (새 원본이 끼면 다시 보임).

남길 것 추천: 판매 이력·잠금이 있는 것 > 네이버에 더 많이 올라간 것 > 복사본이 더 많은 것 > 먼저 넣은 것.
정리할 때 판매 이력·잠금이 있는 원본은 남길 것이 아니어도 건드리지 않는다.
"""

import hashlib
import json
import re
import time

from . import convert, srctags

KINDS = ("img", "name")
COL = {"img": "dup_img", "name": "dup_name"}
LABEL = {"img": "대표 썸네일 같음", "name": "상품명 같음"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS dup_ignore (          -- '중복 아님'으로 표시한 묶음
    kind TEXT NOT NULL,
    key TEXT NOT NULL,
    ids TEXT NOT NULL DEFAULT '[]',              -- 표시할 때 묶음에 있던 원본 번호들
    at REAL,
    PRIMARY KEY (kind, key)
);
"""

_WS = re.compile(r"\s+")


def ensure(db):
    with db.tx() as c:
        c.executescript(SCHEMA)
        have = {r[1] for r in c.execute("PRAGMA table_info(sources)")}
        for col in ("dup_name", "dup_img"):
            if col not in have:
                c.execute(f"ALTER TABLE sources ADD COLUMN {col} TEXT")   # NULL = 아직 안 채움
        c.executescript("""
        CREATE INDEX IF NOT EXISTS sources_dup_name ON sources(dup_name) WHERE dup_name!='';
        CREATE INDEX IF NOT EXISTS sources_dup_img ON sources(dup_img) WHERE dup_img!='';
        CREATE INDEX IF NOT EXISTS sources_dup_todo ON sources(id) WHERE dup_name IS NULL;
        CREATE TRIGGER IF NOT EXISTS sources_dup_dirty AFTER UPDATE OF name, thumb ON sources
          WHEN NEW.name IS NOT OLD.name OR NEW.thumb IS NOT OLD.thumb
          BEGIN UPDATE sources SET dup_name=NULL, dup_img=NULL WHERE id=NEW.id; END;
        """)


def name_key(name):
    s = _WS.sub(" ", str(name or "").strip()).lower()
    return hashlib.sha1(s.encode()).hexdigest()[:16] if s else ""


def img_key(thumb):
    u = convert._norm_url(str(thumb or "")) if thumb else ""
    return hashlib.sha1(u.encode()).hexdigest()[:16] if u else ""


def refresh(db):
    """아직 열쇠가 없는 원본(새로 넣음·이름·썸네일 바뀜)만 채움. 채운 수."""
    rows = db.q("SELECT id, name, thumb FROM sources WHERE dup_name IS NULL")
    if not rows:
        return 0
    with db.tx() as c:
        c.executemany("UPDATE sources SET dup_name=?, dup_img=? WHERE id=?",
                      [(name_key(r["name"]), img_key(r["thumb"]), r["id"]) for r in rows])
    return len(rows)


def _chunks(ids, n=900):
    ids = list(ids)
    for i in range(0, len(ids), n):
        yield ids[i:i + n]


def _ignored(db):
    return {(r["kind"], r["key"]): set(json.loads(r["ids"] or "[]")) for r in db.q("SELECT kind, key, ids FROM dup_ignore")}


def _stats(db, ids):
    """원본마다 복사본 집계: 잠금·판매 이력, 올라감(네이버), 내림 아닌 복사본, 잠기지 않은 올라감."""
    out = {}
    for ch in _chunks(ids):
        for r in db.q(f"""SELECT source_id, MAX(locked) AS locked, SUM(sold_count) AS sold,
                SUM(origin_no!='' AND status!='deleted') AS live, SUM(status!='deleted') AS act,
                SUM(origin_no!='' AND status!='deleted' AND locked=0) AS live_free
                FROM listings WHERE source_id IN ({','.join('?' * len(ch))}) GROUP BY source_id""", ch):
            out[r["source_id"]] = r
    return out


def _rank(sid, created, st):
    s = st.get(sid) or {}
    prot = 1 if (s.get("locked") or (s.get("sold") or 0) > 0) else 0
    # 큰 것이 앞: 보호 > 올라간 곳 수 > 복사본 수 > 먼저 넣은 것(작은 시각·번호)
    return (prot, s.get("live") or 0, s.get("act") or 0, -(created or 0), -sid)


def protected(st, sid):
    s = st.get(sid) or {}
    return bool(s.get("locked") or (s.get("sold") or 0) > 0)


def _all(db, kind):
    """kind 묶음 전체 (중복 아님 뺌): [{key, ids(넣은 순), suggest}] 크기 큰 순. 잠깐 기억."""
    def calc():
        col = COL[kind]
        rows = db.q(f"""SELECT id, {col} AS k, created_at FROM sources WHERE {col} IN
            (SELECT {col} FROM sources WHERE {col}!='' GROUP BY {col} HAVING COUNT(*)>1) ORDER BY id""")
        groups = {}
        created = {}
        for r in rows:
            groups.setdefault(r["k"], []).append(r["id"])
            created[r["id"]] = r["created_at"]
        ign = _ignored(db)
        hidden = 0
        out = []
        for k, ids in groups.items():
            if (kind, k) in ign and set(ids) <= ign[(kind, k)]:
                hidden += 1
                continue
            out.append({"key": k, "ids": ids})
        st = _stats(db, [i for g in out for i in g["ids"]])
        for g in out:
            g["suggest"] = max(g["ids"], key=lambda i: _rank(i, created[i], st))
        out.sort(key=lambda g: (-len(g["ids"]), g["ids"][0]))
        return {"groups": out, "hidden": hidden, "stats": {str(k): v for k, v in st.items()}}
    # db.cached와 같은 규칙(그 사이 db에 쓴 것이 없고 2분 안)이지만 복사하지 않음 — 큰 묶음 목록을 부르는 쪽은 고치지 않고 읽기만
    gen, now = db.c.total_changes, time.time()
    hit = _CACHE.get((id(db), kind))
    if hit and hit[0] == gen and now - hit[1] < 120:
        return hit[2]
    val = calc()
    _CACHE[(id(db), kind)] = (gen, now, val)
    return val


_CACHE = {}


def _plan(groups, st):
    """묶음들(각 key, ids, keep) → 정리할 원본·남길 원본(잠금)·집계. 어느 묶음에서든 '남길 것'인 원본은 지우지 않음."""
    keeps = {g["keep"] for g in groups}
    rm, locked = set(), set()
    for g in groups:
        for i in g["ids"]:
            if i == g["keep"] or i in keeps:
                continue
            (locked if protected(st, i) else rm).add(i)
    rm -= keeps
    locked -= keeps
    return rm, locked


def summary(db):
    refresh(db)
    out = {"kinds": {}}
    rm_all, locked_all, st_all = set(), set(), {}
    for kind in KINDS:
        a = _all(db, kind)
        st = {int(k): v for k, v in a["stats"].items()}
        st_all.update(st)
        gs = [{"ids": g["ids"], "keep": g["suggest"]} for g in a["groups"]]
        rm, locked = _plan(gs, st)
        rm_all |= rm
        locked_all |= locked
        out["kinds"][kind] = {"groups": len(gs), "sources": sum(len(g["ids"]) for g in gs), "remove": len(rm),
                              "hidden": a["hidden"], "label": LABEL[kind]}
    # 두 가지 묶음을 함께 정리할 때 (한쪽에서 남길 것은 다른 쪽에서도 지우지 않음 — 넉넉하게 셈)
    out["remove"] = len(rm_all)
    out["freed"] = sum((st_all.get(i) or {}).get("live_free") or 0 for i in rm_all)
    out["locked"] = len(locked_all - rm_all)
    out["total_sources"] = db.one("SELECT COUNT(*) AS n FROM sources")["n"]
    return out


def page(db, kind, page=0, size=20, show_hidden=False):
    refresh(db)
    if show_hidden:
        return _hidden_page(db, kind, page, size)
    a = _all(db, kind)
    gs = [_trim(g) for g in a["groups"][page * size:(page + 1) * size]]
    return {"kind": kind, "total": len(a["groups"]), "hidden": a["hidden"], "groups": _detail(db, kind, gs)}


SHOW_MAX = 12   # 한 묶음에 보여 줄 원본 수 (아주 큰 묶음은 추천 + 먼저 넣은 순 앞쪽만 — 정리는 묶음 전체에)


def _trim(g):
    ids = g["ids"]
    if len(ids) <= SHOW_MAX:
        return g
    return {**g, "ids": [g["suggest"]] + [i for i in ids if i != g["suggest"]][:SHOW_MAX - 1], "n": len(ids)}


def _hidden_page(db, kind, page, size):
    rows = db.q("SELECT key, ids, at FROM dup_ignore WHERE kind=? ORDER BY at DESC", (kind,))
    col = COL[kind]
    gs = []
    for r in rows:
        ids = [x["id"] for x in db.q(f"SELECT id FROM sources WHERE {col}=? ORDER BY id", (r["key"],))]
        if len(ids) > 1 and set(ids) <= set(json.loads(r["ids"] or "[]")):
            gs.append({"key": r["key"], "ids": ids, "ignored_at": r["at"]})
    part = [{**g, "n": len(g["ids"]), "ids": g["ids"][:SHOW_MAX]} for g in gs[page * size:(page + 1) * size]]
    st = _stats(db, [i for g in part for i in g["ids"]])
    created = {}
    for ch in _chunks([i for g in part for i in g["ids"]]):
        created.update({x["id"]: x["created_at"] for x in db.q(f"SELECT id, created_at FROM sources WHERE id IN ({','.join('?' * len(ch))})", ch)})
    for g in part:
        g["suggest"] = max(g["ids"], key=lambda i: _rank(i, created.get(i), st))
    return {"kind": kind, "total": len(gs), "hidden": len(gs), "groups": _detail(db, kind, part), "show_hidden": True}


def _detail(db, kind, gs):
    ids = [i for g in gs for i in g["ids"]]
    if not ids:
        return []
    src, imps, copies = {}, {}, {}
    for ch in _chunks(ids):
        m = ",".join("?" * len(ch))
        for r in db.q(f"""SELECT id, name, price, option_count, thumb, src_tags, import_id, created_at, adopted, valid, category, seller_code
                FROM sources WHERE id IN ({m})""", ch):
            r["src_tags"] = srctags.split(r["src_tags"])
            src[r["id"]] = r
        for c in db.q(f"""SELECT l.id, l.source_id, l.status, l.op, l.origin_no, l.locked, l.lock_note, l.sold_count, l.round,
                t.name AS store, COALESCE(NULLIF(t.code,''), 'S'||printf('%02d', t.id)) AS code
                FROM listings l JOIN stores t ON t.id=l.store_id WHERE l.source_id IN ({m}) ORDER BY l.status='deleted', l.id""", ch):
            from .inventory import copy_kind
            c["kind"] = copy_kind(c["status"], c["origin_no"])
            c["live"] = bool(c.pop("origin_no")) and c["status"] != "deleted"
            copies.setdefault(c["source_id"], []).append(c)
    iids = sorted({s["import_id"] for s in src.values() if s.get("import_id")})
    for ch in _chunks(iids):
        for r in db.q(f"SELECT id, method, file, file_name, store_name, via, created_at FROM imports WHERE id IN ({','.join('?' * len(ch))})", ch):
            imps[r["id"]] = r
    out = []
    for g in gs:
        members = []
        for i in g["ids"]:
            s = src.get(i)
            if not s:
                continue
            cs = copies.get(i, [])
            s["copies"] = cs
            s["imp"] = imps.get(s.get("import_id"))
            s["live"] = sum(1 for c in cs if c["live"])
            s["sold"] = sum(c["sold_count"] or 0 for c in cs)
            s["locked"] = any(c["locked"] for c in cs)
            s["lock_note"] = next((c["lock_note"] for c in cs if c["locked"] and c["lock_note"]), "")
            members.append(s)
        out.append({"key": g["key"], "kind": kind, "suggest": g["suggest"], "members": members, "n": g.get("n") or len(g["ids"]),
                    "ignored_at": g.get("ignored_at")})
    return out


def _resolve(db, kind, keys, keeps):
    """고른 묶음(열쇠들)의 지금 원본들 + 남길 것 (안 정했거나 더는 묶음에 없으면 추천)."""
    a = _all(db, kind)
    by = {g["key"]: g for g in a["groups"]}
    out = []
    for k in keys:
        g = by.get(k)
        if not g:
            continue
        keep = keeps.get(k)
        out.append({"key": k, "ids": g["ids"], "keep": keep if keep in g["ids"] else g["suggest"]})
    return out, {int(x): v for x, v in a["stats"].items()}


def plan(db, kind, keys=None, keeps=None, all_groups=False):
    """정리 미리 보기: 정리할 원본 번호와 수 (원본 n · 함께 휴지통 복사본 n · 네이버에서 내릴 n · 잠금이라 남김 n)."""
    if kind not in KINDS:
        raise ValueError("묶음 종류가 잘못되었습니다.")
    refresh(db)
    if all_groups:
        keys = [g["key"] for g in _all(db, kind)["groups"]]
    keeps = {str(k): int(v) for k, v in (keeps or {}).items() if v}
    gs, st = _resolve(db, kind, keys or [], keeps)
    rm, locked = _plan(gs, st)
    drop = sum((st.get(i) or {}).get("live_free") or 0 for i in rm)
    copies = 0
    for ch in _chunks(rm):
        copies += db.one(f"""SELECT COUNT(*) AS n FROM listings WHERE source_id IN ({','.join('?' * len(ch))})
            AND NOT (origin_no!='' AND status!='deleted')""", ch)["n"]
    return {"groups": len(gs), "sources": len(rm), "copies": copies, "drop": drop, "locked": len(locked),
            "drop_sources": sum(1 for i in rm if (st.get(i) or {}).get("live_free")), "ids": sorted(rm)}


def ignore(db, kind, key, on=True):
    if kind not in KINDS:
        raise ValueError("묶음 종류가 잘못되었습니다.")
    if not on:
        db.x("DELETE FROM dup_ignore WHERE kind=? AND key=?", (kind, key))
        return {"ok": True}
    ids = [r["id"] for r in db.q(f"SELECT id FROM sources WHERE {COL[kind]}=? ORDER BY id", (key,))]
    if len(ids) < 2:
        raise ValueError("이 묶음은 이제 중복이 아닙니다 (원본이 하나뿐).")
    db.x("INSERT OR REPLACE INTO dup_ignore(kind, key, ids, at) VALUES(?,?,?,?)", (kind, key, json.dumps(ids), time.time()))
    return {"ok": True, "ids": ids}
