"""상품명 고치기 (직접):

1) 판매 중 복사본 상품명 바꾸기: 지우지 않고 네이버 상품명만 바꿈 (bulkedit.push_names — 상품번호·리뷰 그대로).
   새 상품명은 이 복사본 몫으로 잡아 두고(name_push), 네이버에 바뀌면 복사본 상품명이 바뀐다. 실패·한도면 '네이버 반영 대기'.
2) 원본 상품명(업스타 기준상품명) 직접 고치기: 원본 상품명만 바뀜. 그 원본의 AI 키워드와 아직 안 쓴 ai상품명 후보는 무효
   (다시 만들어짐). 이미 있는 복사본 상품명은 그대로. 원본 구분값(source_key)은 그대로라 같은 원본 파일을 다시 넣어도 중복으로 걸림.
3) 나중에 찾은 금지어 한 번에 고치기: 그 단어(단어 전체)를 원본 상품명·안 올린 복사본·안 쓴 후보·판매 중 복사본에서 빼고,
   뺀 결과를 다시 검사해 안 되는 것(비거나 너무 짧아짐·다른 상품명과 겹침·아직 검사에 걸림)은 바꾸지 않고 '직접 고쳐 주세요'로.

모든 상품명은 금지어·상표 단어·같은 단어 최대 2번·모든 스토어 통틀어 겹침 금지(names.norm UNIQUE) 검사를 거친다.
"""
import json
import time

from . import activity, config, lexicon, namegen
from .db import pack, unpack

MIN_NORM = 4   # 고친 상품명이 이보다 짧으면(정규화 글자 수) '너무 짧아짐'


def _why(name, cfg):
    """금지어·상표·같은 단어 반복 검사 (그대로 겹친 단어도 셈)."""
    why = namegen.check_name(name, cfg, cfg["_lex"])
    if why:
        return why
    rep = lexicon.repeated_word(name.split(), cfg["_lex"])
    return f"'{rep}' 반복 (같은 단어는 {lexicon.MAX_REPEAT}번까지)" if rep else None


def _cfg(db):
    return {**config.load(), "_lex": lexicon.get(db)}


def _owner_note(db, row):
    """겹치는 이름이 어디 것인지 짧게."""
    if row["listing_id"] and row["listing_id"] > 0:
        st = db.one("SELECT t.name FROM listings l JOIN stores t ON t.id=l.store_id WHERE l.id=?", (row["listing_id"],))
        if st:
            return f"{st['name']} 스토어 복사본 상품명"
    if row["listing_id"] == -1:
        return f"원본 #{row['source_id']}에서 예전에 쓴 상품명"
    if row["origin"] in ("original", "adopt"):
        return f"원본 #{row['source_id']}의 업스타 기준상품명"
    return f"원본 #{row['source_id']}의 상품명 후보"


def copy_problem(db, name, lid, cfg=None):
    """복사본 새 상품명 검사 → (정리한 상품명, 문제 또는 None)."""
    cfg = cfg or _cfg(db)
    l = db.one("SELECT l.id, l.source_id, l.name, l.name_id, l.name_push, s.name AS src FROM listings l "
               "JOIN sources s ON s.id=l.source_id WHERE l.id=?", (lid,))
    if not l:
        return name, "복사본이 없습니다."
    name = namegen.clean(name, 100)
    norm = namegen.normalize(name)
    if not norm:
        return name, "상품명을 넣어 주세요."
    if norm == namegen.normalize(l["name"]):
        return name, "지금 상품명과 같습니다."
    if len(norm) < MIN_NORM:
        return name, "상품명이 너무 짧습니다."
    why = _why(name, cfg)
    if why:
        return name, why
    from . import ctxname
    src_words = set(l["src"].split())
    claims = [w for w in name.split() if w not in src_words and ctxname.claim_word(w)]
    if claims:
        return name, f"쓸 수 없는 표현 '{claims[0]}' ({ctxname.claim_word(claims[0])})"
    row = db.one("SELECT id, source_id, origin, listing_id FROM names WHERE norm=?", (norm,))
    if row and row["listing_id"] != lid and row["id"] != l["name_push"]:
        if row["source_id"] == l["source_id"] and row["listing_id"] is None and row["origin"] not in ("original", "adopt"):
            return name, None   # 이 원본의 안 쓴 후보 → 그 후보를 씀
        if row["source_id"] == l["source_id"] and row["origin"] in ("original", "adopt") and row["listing_id"] is None:
            return name, "타스토어 원본 상품명(업스타 기준상품명)과 같습니다 — 그대로는 올리지 않습니다."
        return name, f"다른 곳과 겹칩니다: {_owner_note(db, row)}"
    return name, None


def source_problem(db, name, sid, cfg=None):
    """원본 상품명(업스타 기준상품명) 새 이름 검사 → (정리한 상품명, 문제 또는 None)."""
    cfg = cfg or _cfg(db)
    s = db.one("SELECT id, name FROM sources WHERE id=?", (sid,))
    if not s:
        return name, "원본이 없습니다."
    name = namegen.clean(name, 100)
    norm = namegen.normalize(name)
    if not norm:
        return name, "상품명을 넣어 주세요."
    if name == s["name"]:
        return name, "지금 상품명과 같습니다."
    if len(norm) < MIN_NORM:
        return name, "상품명이 너무 짧습니다."
    why = _why(name, cfg)
    if why:
        return name, why
    row = db.one("SELECT id, source_id, origin, listing_id FROM names WHERE norm=?", (norm,))
    if row and row["source_id"] != sid:
        return name, f"다른 곳과 겹칩니다: {_owner_note(db, row)}"
    other = db.one("SELECT id FROM sources WHERE name=? AND id!=?", (name, sid))
    if other:
        return name, f"다른 곳과 겹칩니다: 원본 #{other['id']}의 업스타 기준상품명"
    return name, None


# ───────────────────────── 1) 판매 중 복사본

def _drop_pending(c, lid, keep_id=None):
    """예전에 잡아 둔(아직 네이버에 안 간) 바꿀 상품명을 놓아 줌: 직접 입력한 것은 지우고, 후보였던 것은 후보로."""
    r = c.execute("SELECT name_push, name_id FROM listings WHERE id=?", (lid,)).fetchone()
    if not r or not r["name_push"] or r["name_push"] in (keep_id, r["name_id"]):
        return
    c.execute("DELETE FROM names WHERE id=? AND listing_id=? AND origin='manual'", (r["name_push"], lid))
    c.execute("UPDATE names SET listing_id=NULL WHERE id=? AND listing_id=?", (r["name_push"], lid))


def reserve_live(c, l, name, now=None):
    """판매 중 복사본 l에 새 상품명을 잡아 두고 name_push를 건다 → names id. (검사는 앞에서)"""
    from .inventory import add_names
    now = now or time.time()
    norm = namegen.normalize(name)
    add_names(c, l["source_id"], [name], "manual", now)
    nid = c.execute("SELECT id, listing_id, source_id FROM names WHERE norm=?", (norm,)).fetchone()
    if not nid or nid["source_id"] != l["source_id"] or nid["listing_id"] not in (None, l["id"]):
        raise ValueError("그새 다른 곳에서 쓰는 상품명이 되었습니다.")
    _drop_pending(c, l["id"], nid["id"])
    c.execute("UPDATE names SET listing_id=? WHERE id=?", (l["id"], nid["id"]))
    c.execute("UPDATE listings SET name_push=?, updated_at=? WHERE id=?", (nid["id"], now, l["id"]))
    return nid["id"]


def rename_live(db, lid, name):
    """판매 중 복사본 상품명 바꾸기 준비 (네이버로 보내기는 push_names). → {name_old, name_new, store, live}"""
    l = db.one("""SELECT l.id, l.source_id, l.store_id, l.name, l.origin_no, l.status, t.name AS store FROM listings l
        JOIN stores t ON t.id=l.store_id WHERE l.id=?""", (lid,))
    if not l:
        raise ValueError("복사본이 없습니다.")
    if not l["origin_no"] or l["status"] == "deleted":
        raise ValueError("판매 중인 복사본이 아닙니다.")
    if l["status"] in ("queued", "running"):
        raise ValueError("지금 등록 중인 복사본입니다. 끝난 뒤에 상품명을 바꾸세요.")
    name, why = copy_problem(db, name, lid)
    if why:
        raise ValueError(why)
    with db.tx() as c:
        reserve_live(c, l, name)
    db.recount_sources([l["source_id"]])
    return {"listing_id": lid, "name_old": l["name"], "name_new": name, "store": l["store"], "store_id": l["store_id"],
            "source_id": l["source_id"]}


def push_one(db, lids, label, progress=None, should_stop=None):
    """판매 중 복사본 몇 개의 바꿀 상품명을 지금 네이버로 (한 번만 — 실패·한도면 대기로 남음)."""
    from . import apiuse, bulkedit
    r = bulkedit.push_names(db, None, progress=progress, should_stop=should_stop, lids=lids, note="상품명 바꾸기 → 네이버 상품명 바꿈")
    left = db.q(f"""SELECT l.id, l.name, n.name AS push_name, t.name AS store, l.store_id FROM listings l JOIN stores t ON t.id=l.store_id
        LEFT JOIN names n ON n.id=l.name_push WHERE l.name_push IS NOT NULL AND l.id IN ({','.join('?' * len(lids))})""", lids) if lids else []
    msg = f"{label}: 네이버 상품명 바꿈 {r['ok']:,}건"
    if r.get("quota"):
        msg += f" · 시간당 한도·자동 작업 멈춤 스토어라 안 보낸 {r['quota']:,}건"
    if r["fail"]:
        msg += f" · 실패 {r['fail']:,}건"
    if left:
        msg += f" · 네이버 반영 대기 {len(left):,}건 (복사본 화면 [네이버 반영 다시 시도] — 자동으로 다시 보내지 않음)"
    paused = sorted({x["store"] for x in left if apiuse.blocked(x["store_id"])})
    return {**r, "head": "상품명 바꾸기", "message": msg, "left": len(left), "paused": paused,
            "pending": [{"id": x["id"], "store": x["store"], "name": x["name"], "push_name": x["push_name"]} for x in left[:50]]}


# ───────────────────────── 2) 원본 상품명

def rename_source(db, sid, name, how="원본 상세에서 직접", log=True, cfg=None):
    """원본 상품명(업스타 기준상품명)만 바꿈 → {before, after, ctx_invalid, placeholders}."""
    name, why = source_problem(db, name, sid, cfg)
    if why:
        raise ValueError(why)
    s = db.one("SELECT id, name, data FROM sources WHERE id=?", (sid,))
    before = s["name"]
    row = unpack(s["data"])
    row["상품명"] = name
    lex = lexicon.get(db)
    from .inventory import _name_warnings
    old_w = set(_name_warnings(before, lex))
    warns = [w for w in json.loads((db.one("SELECT warnings FROM sources WHERE id=?", (sid,)) or {}).get("warnings") or "[]") if w not in old_w]
    warns += _name_warnings(name, lex)
    now = time.time()
    norm = namegen.normalize(name)
    with db.tx() as c:
        had = c.execute("SELECT status FROM ctx_kw WHERE source_id=?", (sid,)).fetchone()
        c.execute("UPDATE sources SET name=?, data=?, warnings=?, updated_at=? WHERE id=?",
                  (name, pack(row), json.dumps(warns, ensure_ascii=False), now, sid))
        # AI 키워드 무효 + 안 쓴 ai상품명 후보 지움 (복사본에 붙은 상품명은 그대로)
        c.execute("UPDATE ctx_kw SET status='invalid', names_made=0 WHERE source_id=? AND status IN ('ok','retry')", (sid,))
        n_ctx = c.execute("DELETE FROM names WHERE source_id=? AND origin='ctx' AND listing_id IS NULL", (sid,)).rowcount
        # 새 기준상품명도 names에 (모든 스토어 통틀어 겹치지 않게). 예전 이름 줄은 그대로 남겨 다른 곳이 다시 쓰지 않게 함.
        if not c.execute("SELECT 1 FROM names WHERE norm=?", (norm,)).fetchone():
            c.execute("INSERT INTO names(source_id, name, norm, origin, created_at) VALUES(?,?,?,?,?)", (sid, name, norm, "original", now))
        # 후보상품명이 없는(이름 변경 필요) 안 올린 복사본은 상품명 자리에 원본 상품명을 보여 주므로 같이 따라감
        ph = c.execute("""UPDATE listings SET name=?, updated_at=? WHERE source_id=? AND name_id IS NULL AND origin_no=''
            AND status NOT IN ('queued','running','deleted')""", (name, now, sid)).rowcount
    db.recount_sources([sid])
    out = {"source_id": sid, "before": before, "after": name, "ctx_invalid": bool(had and had["status"] in ("ok", "retry")),
           "ctx_dropped": n_ctx, "placeholders": ph}
    if log:
        activity.add(db, "상품명", "source_rename", f"원본 상품명 고침 · 원본 #{sid} ({how})", count=1,
                     result=f"{before} → {name}" + (" · AI 키워드·안 쓴 ai상품명 후보 무효(다시 만들어짐)" if out["ctx_invalid"] or n_ctx else ""),
                     detail={"items": [{"kind": "source", "id": sid, "before": before, "after": name}]})
    return out


# ───────────────────────── 3) 나중에 찾은 금지어

def _has(name, w):
    """금지어 검사와 같은 기준: 영문은 단어 전체, 한글은 글자 안에 들어 있어도."""
    low = str(name or "").lower()
    return (w in {t.lower() for t in low.split()}) if w.isascii() else (w in low)


def _strip(name, w):
    """단어 전체가 w인 것만 뺌 (붙여 쓴 말 안의 것은 못 뺌)."""
    return " ".join(t for t in str(name or "").split() if t.lower() != w)


def _like(w):
    return "%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def blocked_scan(db, word):
    """금지어 하나가 든 원본·복사본·후보 → 고칠 목록(바꿀 것·직접 고칠 것)."""
    w = str(word or "").strip().lower()
    if not w:
        raise ValueError("단어를 넣어 주세요.")
    cfg = _cfg(db)
    lex = cfg["_lex"]
    if w not in lex.blocked:
        raise ValueError(f"'{word}'은(는) 금지어 목록에 없습니다. 먼저 금지어에 넣고 [저장]을 누르세요.")
    pat = _like(w)
    seen = {}   # 새 상품명 norm → 먼저 쓴 항목 (이번에 고치는 것끼리 겹침)

    def judge(it, why):
        if not why:
            nn = namegen.normalize(it["after"])
            if nn in seen:
                why = f"같이 고치는 다른 상품명({seen[nn]})과 같아짐"
            else:
                seen[nn] = it["before"][:30]
        it["ok"] = not why
        it["why"] = why or ""
        return it

    def base(before):
        after = namegen.clean(_strip(before, w), 100)
        if namegen.normalize(after) == namegen.normalize(before):
            return after, "단어 안에 붙어 있어 뺄 수 없음 (붙여 쓴 말)"
        if not namegen.normalize(after) or len(namegen.normalize(after)) < MIN_NORM or len(after.split()) < 2:
            return after, "빼면 비거나 너무 짧아짐"
        return after, None

    copies = []
    for l in db.q("""SELECT l.id, l.name, l.origin_no, l.status, l.locked, l.store_id, l.source_id, t.name AS store, pn.name AS push_name
            FROM listings l JOIN stores t ON t.id=l.store_id LEFT JOIN names pn ON pn.id=l.name_push
            WHERE (l.name LIKE ? ESCAPE '\\' OR pn.name LIKE ? ESCAPE '\\') AND l.status!='deleted'
            AND (l.name_id IS NOT NULL OR l.origin_no!='') ORDER BY t.id, l.id""", (pat, pat)):
        live = bool(l["origin_no"])
        cur = l["push_name"] if live and l["push_name"] else l["name"]   # 네이버 반영 대기 중이면 바꿀 상품명 기준
        if not _has(cur, w):
            continue
        it = {"kind": "live" if live else "copy", "id": l["id"], "store": l["store"], "store_id": l["store_id"],
              "source_id": l["source_id"], "before": cur, "waiting": bool(live and l["push_name"])}
        it["after"], why = base(cur)
        if not why and l["status"] in ("queued", "running"):
            why = "지금 등록 중 — 끝난 뒤 다시"
        if not why:
            _, why = copy_problem(db, it["after"], l["id"], cfg)
        copies.append(judge(it, why))
    cands = []
    for n in db.q("""SELECT id, source_id, name, origin FROM names WHERE listing_id IS NULL AND origin NOT IN ('original','adopt')
            AND name LIKE ? ESCAPE '\\' ORDER BY source_id, id""", (pat,)):
        if not _has(n["name"], w):
            continue
        it = {"kind": "cand", "id": n["id"], "source_id": n["source_id"], "before": n["name"], "store": ""}
        it["after"], why = base(n["name"])
        if not why:
            why = _why(it["after"], cfg)
        if not why:
            r = db.one("SELECT id, source_id FROM names WHERE norm=?", (namegen.normalize(it["after"]),))
            if r and r["id"] != n["id"]:
                why = "다른 상품명과 같아짐"
        cands.append(judge(it, why))
    srcs = []
    for s in db.q("SELECT id, name FROM sources WHERE name LIKE ? ESCAPE '\\' ORDER BY id", (pat,)):
        if not _has(s["name"], w):
            continue
        it = {"kind": "source", "id": s["id"], "source_id": s["id"], "before": s["name"], "store": ""}
        it["after"], why = base(s["name"])
        if not why:
            _, why = source_problem(db, it["after"], s["id"], cfg)
        srcs.append(judge(it, why))
    live = [x for x in copies if x["kind"] == "live"]
    items = srcs + copies + cands
    return {"word": w, "sources": len(srcs), "copies": len(copies), "live": len(live), "unpub": len(copies) - len(live),
            "cands": len(cands), "ok": sum(1 for x in items if x["ok"]), "manual": sum(1 for x in items if not x["ok"] and x["kind"] != "cand"),
            "cand_drop": sum(1 for x in cands if not x["ok"]), "items": items}


def _attach_unpub(c, lid, name, now):
    """안 올린 복사본 상품명을 name으로 (같은 이름 줄이 있으면 그것, 한 번도 안 올린 복사본이면 그 줄을 고쳐서, 아니면 새로)."""
    from .inventory import release_name
    l = c.execute("SELECT id, source_id, name_id, registered_at FROM listings WHERE id=?", (lid,)).fetchone()
    norm = namegen.normalize(name)
    used = l["registered_at"] or c.execute("SELECT 1 FROM listing_history WHERE listing_id=?", (lid,)).fetchone()
    ex = c.execute("SELECT id FROM names WHERE norm=?", (norm,)).fetchone()
    if ex:
        nid = ex["id"]
    elif l["name_id"] and not used:
        c.execute("UPDATE names SET name=?, norm=? WHERE id=?", (name, norm, l["name_id"]))   # 그 줄을 고침 (ai상품명A·B 표시 그대로)
        nid = l["name_id"]
    else:
        nid = c.execute("INSERT INTO names(source_id, name, norm, origin, created_at) VALUES(?,?,?,?,?)",
                        (l["source_id"], name, norm, "manual", now)).lastrowid
    if l["name_id"] and l["name_id"] != nid:
        release_name(c, lid, l["name_id"], ("original", "adopt", "ready"))
    c.execute("UPDATE names SET listing_id=? WHERE id=?", (lid, nid))
    c.execute("UPDATE listings SET name_id=?, name=?, ctx_wait=0, updated_at=? WHERE id=?", (nid, name, now, lid))


def blocked_apply(db, word):
    """금지어 빼고 고치기 (미리보기를 그 자리에서 다시 만들어 검사 통과한 것만). → 결과 + 네이버로 보낼 복사본 번호(live_ids)."""
    pv = blocked_scan(db, word)
    w = pv["word"]
    now = time.time()
    done, manual, live_ids, cand_drop = [], [], [], 0
    sids = set()
    for it in pv["items"]:
        if not it["ok"]:
            if it["kind"] == "cand":   # 고치면 안 되는 후보는 지움 (금지어가 든 후보를 남기지 않음 — 다시 만들어짐)
                db.x("DELETE FROM names WHERE id=? AND listing_id IS NULL", (it["id"],))
                cand_drop += 1
                sids.add(it["source_id"])
            else:
                manual.append({k: it[k] for k in ("kind", "id", "store", "source_id", "before", "after", "why")})
            continue
        try:
            if it["kind"] == "cand":
                with db.tx() as c:
                    c.execute("UPDATE names SET name=?, norm=? WHERE id=? AND listing_id IS NULL",
                              (it["after"], namegen.normalize(it["after"]), it["id"]))
            elif it["kind"] == "copy":
                with db.tx() as c:
                    _attach_unpub(c, it["id"], it["after"], now)
            elif it["kind"] == "live":
                with db.tx() as c:
                    l = c.execute("SELECT id, source_id, store_id FROM listings WHERE id=?", (it["id"],)).fetchone()
                    if l["store_id"] != it["store_id"]:
                        raise ValueError("그새 다른 스토어로 옮겨짐")
                    reserve_live(c, l, it["after"], now)
                live_ids.append(it["id"])
            elif it["kind"] == "source":
                rename_source(db, it["id"], it["after"], how=f"금지어 '{w}' 빼기", log=False)
            sids.add(it["source_id"])
            done.append({k: it[k] for k in ("kind", "id", "store", "source_id", "before", "after")})
        except Exception as e:  # noqa: BLE001 - 그 한 건만 직접 고치기로
            manual.append({**{k: it[k] for k in ("kind", "id", "store", "source_id", "before", "after")}, "why": str(e)[:120] or "그새 바뀜"})
    if sids:
        db.recount_sources(list(sids))
    n = {k: sum(1 for x in done if x["kind"] == k) for k in ("source", "copy", "live", "cand")}
    out = {"word": w, "sources": n["source"], "copies": n["copy"], "live": n["live"], "cands": n["cand"], "cand_drop": cand_drop,
           "manual": manual, "live_ids": live_ids}
    activity.add(db, "상품명", "blocked_fix", f"금지어 '{w}' 빼고 고침",
                 count=len(done), result=f"원본 {n['source']} · 안 올린 복사본 {n['copy']} · 판매 중 {n['live']}(네이버로 보냄) · 후보 {n['cand']}"
                 + (f" · 고치면 안 돼 지운 후보 {cand_drop}" if cand_drop else "") + (f" · 직접 고쳐 주세요 {len(manual)}" if manual else ""),
                 detail={"items": done[:2000], "manual": manual[:500]})
    return out
