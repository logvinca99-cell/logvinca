"""판매자센터에서 직접 지운 상품 맞추기.

[네이버 상태 확인](nvstate.check_store)에서 업스타는 판매 중으로 아는데 네이버 스토어 목록에 없거나 '삭제'인 복사본(nv_status GONE)을 모아
사장님이 누를 때만 정리한다 (자동으로 하지 않음). 판매중지·판매금지 등 다른 상태는 대상이 아님.
  tidy   [내림으로 정리]   지난 회차 기록에 남기고 '내림'으로 (네이버에는 안 보냄 — 이미 없음). 다시 올리기로 올릴 수 있음
  remove [업스타에서 삭제] 내림으로 정리한 뒤 복사본을 휴지통으로 (네이버에는 안 보냄). 잠긴(판매 이력) 복사본은 기본으로 뺌
  drop   [원본까지 삭제]   내림으로 정리한 뒤 그 원본을 '원본·복사본 모두 삭제'로 — 다른 스토어 판매 중 복사본은 네이버에서 내리고
                         (판매 이력 확인·잠금 보호·시간당 한도 멈춤 그대로), 다 내려가면 원본도 휴지통으로
"""
import time

COLS = """l.id, l.store_id, l.source_id, l.name, l.origin_no, l.channel_no, l.seller_code, l.round, l.price,
    l.registered_at, l.nv_at, l.nv_status, l.status, l.locked, l.lock_note"""


def _where(store_id):
    return ("l.store_id=? AND l.origin_no!='' AND l.status NOT IN ('deleted','queued','running') AND l.nv_status='GONE'",
            (int(store_id),))


def rows(db, store_id, busy=()):
    """그 스토어에서 지워진 상품 (업스타는 판매 중, 네이버에는 없음). 지금 처리 중인 것은 뺌."""
    w, a = _where(store_id)
    out = db.q(f"SELECT {COLS} FROM listings l WHERE {w} ORDER BY l.id", a)
    busy = set(busy or ())
    return [r for r in out if r["id"] not in busy]


def summary(db, store_id, busy=()):
    rs = rows(db, store_id, busy)
    st = db.one("SELECT nv_checked_at FROM stores WHERE id=?", (int(store_id),)) or {}
    return {"n": len(rs), "locked": sum(1 for r in rs if r["locked"]), "checked_at": st.get("nv_checked_at"),
            "rows": rs}


def _pick(db, store_id, ids, busy=()):
    """고른 번호 중 지금도 '그 스토어에서 지워진 상품'인 것만 (다른 스토어 번호·상태가 바뀐 것은 뺌)."""
    ids = {int(x) for x in ids or []}
    return [r for r in rows(db, store_id, busy) if r["id"] in ids]


def _tidy_rows(db, rs):
    """내림으로: 지난 회차 기록(reason 'gone')에 남기고 번호를 비움. 판매자센터에서 이미 지웠으니 네이버에는 안 보냄."""
    now = time.time()
    with db.tx() as c:
        for r in rs:
            c.execute("""INSERT INTO listing_history(listing_id, round, name, price, seller_code, origin_no, channel_no,
                registered_at, deleted_at, reason) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                      (r["id"], r["round"], r["name"], r["price"], r["seller_code"] or "", r["origin_no"], r["channel_no"] or "",
                       r["registered_at"], 0, "gone"))   # 지운 시각 모름(0) → 기록에 "스토어에서 이미 지움"
            c.execute("""UPDATE listings SET status='deleted', op='create', stage='', origin_no='', channel_no='', deleted_at=?,
                nv_status='', nv_disp='', del_mark=NULL, updated_at=?,
                message='판매자센터에서 지운 상품 — 내림으로 정리 (다시 올리기로 올릴 수 있음)'
                WHERE id=? AND store_id=? AND origin_no=? AND status NOT IN ('queued','running')""",
                      (now, now, r["id"], r["store_id"], r["origin_no"]))
    return len(rs)


def tidy(db, store_id, ids, busy=()):
    """(a) 내림으로 정리. → {tidied, locked}"""
    rs = _pick(db, store_id, ids, busy)
    n = _tidy_rows(db, rs)
    db.recount_sources({r["source_id"] for r in rs})
    return {"tidied": n, "locked": sum(1 for r in rs if r["locked"])}


def remove(db, store_id, ids, include_locked=False, busy=()):
    """(b) 업스타에서 삭제: 내림으로 정리 → 휴지통. 잠긴 것은 include_locked일 때만. → {moved, skipped_locked, tidied}"""
    from . import trash
    rs = _pick(db, store_id, ids, busy)
    locked = [r for r in rs if r["locked"]]
    go = rs if include_locked else [r for r in rs if not r["locked"]]
    _tidy_rows(db, go)
    st = trash.trash_listings(db, [r["id"] for r in go], include_locked=include_locked) if go else {"moved": 0, "skipped_locked": 0}
    return {"moved": st["moved"], "skipped_locked": 0 if include_locked else len(locked), "tidied": len(go)}


def drop_preview(db, store_id, ids, busy=()):
    """(c) 원본까지 삭제 미리 보기: 원본 수, 다른 스토어(또는 같은 스토어 다른 줄) 판매 중 복사본(잠기지 않음) n건 → 네이버에서 내림,
    잠긴 줄 m건 → 남김."""
    rs = _pick(db, store_id, ids, busy)
    gone = {r["id"] for r in rs}
    sids = sorted({r["source_id"] for r in rs})
    other = locked = 0
    stores = set()
    for i in range(0, len(sids), 900):
        ch = sids[i:i + 900]
        for l in db.q(f"""SELECT l.id, l.store_id, l.status, l.origin_no, l.locked, t.name AS store FROM listings l
                JOIN stores t ON t.id=l.store_id WHERE l.source_id IN ({','.join('?' * len(ch))})""", ch):
            if l["locked"]:
                locked += 1
            elif l["id"] not in gone and l["status"] != "deleted" and (l["origin_no"] or l["status"] in ("queued", "running")):
                other += 1
                stores.add(l["store"])
    return {"picked": len(rs), "sources": len(sids), "other_live": other, "locked": locked, "stores": sorted(stores),
            "source_ids": sids, "gone_locked": sum(1 for r in rs if r["locked"])}


def drop(db, store_id, ids, busy=()):
    """(c) 원본까지 삭제: 고른 지워진 상품을 내림으로 정리한 뒤 그 원본을 '원본·복사본 모두 삭제'로.
    → chem.delete_sources_everywhere 결과 + tidied"""
    from . import chem
    rs = _pick(db, store_id, ids, busy)
    _tidy_rows(db, rs)
    sids = sorted({r["source_id"] for r in rs})
    if not sids:
        return {"tidied": 0, "trashed": 0, "drop_scheduled": [], "drop_sources": 0, "kept_sold": 0, "busy": 0}
    out = chem.delete_sources_everywhere(db, sids)
    out["tidied"] = len(rs)
    return out
