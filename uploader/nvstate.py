"""복사본의 네이버 상태 (스토어처럼 판매 중·품절·판매중지·판매금지… 구분).

스토어 상품 목록(커머스API products/search, 한 번에 500개)을 끝까지 받아 판매 중 복사본마다
판매 상태·전시 상태를 적는다. 네이버 손님 가격은 nv_price에만 적고 업스타 가격은 바꾸지 않는다
(가격은 업스타 [기준 가격 수정]으로만 — 다르면 복사본 화면 '가격 확인 필요'로 알림).
사장님이 복사본 화면·스토어 카드의 [네이버 상태 확인]을 누를 때만 한다 — [최신화]·[다시 올리기]를 누르면 마지막 확인(실패한 시도 포함)이 재사용 시간(기본 24시간)보다 오래된 스토어만 한 번 자동으로 하고,
그 안이면 적어 둔 상태를 쓴다 (실패해도 막지 않고 마지막 확인 결과로 진행). 판매중지·판매금지 상품은 빼고 내리기는 확인하지 않는다.
"""
import time

# 판매 상태 (statusType)
LABEL = {"SALE": "판매 중", "OUTOFSTOCK": "품절", "SUSPENSION": "판매중지", "PROHIBITION": "판매금지",
         "WAIT": "판매 대기", "CLOSE": "판매 종료", "UNADMISSION": "승인 대기", "REJECTION": "승인 거부",
         "DELETE": "스토어에 없음", "GONE": "스토어에 없음"}
# 최신화해도 되는 상태 (지우고 새로 올려도 손님이 보던 상태와 같음). 나머지는 최신화하지 않음
REFRESH_OK = ("SALE", "OUTOFSTOCK")


def ago(ts):
    """마지막 상태 확인이 얼마 전인지 (없으면 '확인 안 함')."""
    if not ts:
        return "확인 안 함"
    h = (time.time() - float(ts)) / 3600
    return f"{int(h * 60)}분 전" if h < 1 else f"{int(h)}시간 전" if h < 48 else f"{int(h // 24)}일 전"


def label(status):
    return LABEL.get(status or "", status or "")


def product(it):
    """커머스API 상품 목록 한 개 → 필요한 값만."""
    from . import naver
    chs = it.get("channelProducts") or [{}]
    ch = next((c for c in chs if c.get("channelServiceType") in (None, "STOREFARM")), chs[0])
    sale = int(ch.get("salePrice") or 0)
    final = int(ch.get("discountedPrice") or sale or 0)
    return {"origin_no": str(it.get("originProductNo") or ch.get("originProductNo") or ""),
            "channel_no": str(ch.get("channelProductNo") or ""),
            "code": str(ch.get("sellerManagementCode") or it.get("sellerManagementCode") or "").strip(),
            "name": str(ch.get("name") or ""),
            "status": str(ch.get("statusType") or (it.get("originProduct") or {}).get("statusType") or ""),
            "disp": str(ch.get("channelProductDisplayStatusType") or ch.get("displayStatusType") or ""),
            "reg_at": naver.parse_time(ch.get("regDate")),
            "sale": sale, "final": final}


def check_store(db, store_id, client, on_wait=None, progress=None, should_stop=None):
    """그 스토어 판매 중 복사본의 네이버 상태·네이버 가격을 채운다. {checked, by {상태: 수}, gone, price_diff, store_products}"""
    items = {}
    n = 0
    for it in client.iter_products(on_wait=on_wait, on_page=lambda k, total: progress and progress(k, total, f"네이버 상품 목록 {k:,}/{total:,}")):
        p = product(it)
        if p["channel_no"]:
            items[p["channel_no"]] = p
        n += 1
        if should_stop and should_stop():
            raise RuntimeError("중단했습니다.")
    fake = getattr(client, "fake", False)
    rows = db.q("SELECT id, channel_no FROM listings WHERE store_id=? AND origin_no!='' AND channel_no!=''",
                (int(store_id),))
    now = time.time()
    out = {"checked": len(rows), "by": {}, "gone": 0, "price_diff": 0, "store_products": n}
    with db.tx() as c:
        for r in rows:
            p = items.get(r["channel_no"])
            if p is None:
                st, disp = ("SALE", "ON") if fake else ("GONE", "")   # 시연: 목록에 없는 건 판매 중으로
            else:
                st, disp = ("GONE", "") if p["status"] == "DELETE" else (p["status"], p["disp"])
            c.execute("UPDATE listings SET nv_status=?, nv_disp=?, nv_at=? WHERE id=?", (st, disp, now, r["id"]))
            out["by"][st] = out["by"].get(st, 0) + 1
            out["gone"] += st == "GONE"
            if p and p["final"] > 0:
                c.execute("UPDATE listings SET nv_price=? WHERE id=?", (p["final"], r["id"]))   # 네이버 손님 가격 (업스타 가격은 그대로)
    db.x("UPDATE stores SET nv_checked_at=?, nv_check_err='' WHERE id=?", (now, int(store_id)))
    out["leftover"] = find_leftover(db, store_id, items)
    from . import baseprice
    out["price_diff"] = len(baseprice.price_checks(db, store_id))
    return out


def due(db, store_id, cfg):
    """[최신화]·[다시 올리기] 전 자동 확인이 필요한가 (마지막 확인이 재사용 시간보다 오래됨) → (필요한가, 마지막 확인 시각, 시간)."""
    hours = max(0.0, float(cfg.get("nv_reuse_hours") if cfg.get("nv_reuse_hours") is not None else 24))
    st = db.one("SELECT nv_checked_at, nv_tried_at FROM stores WHERE id=?", (int(store_id),)) or {}
    at = st.get("nv_checked_at")
    last = max(float(at or 0), float(st.get("nv_tried_at") or 0))   # 실패한 시도도 셈 — 그 시간 안에는 다시 안 함
    return (not last or time.time() - last > hours * 3600), at, hours


def summary(res):
    """check_store 결과 → 한 줄."""
    by = res.get("by") or {}
    parts = [f"{label(k)} {v:,}" for k, v in sorted(by.items(), key=lambda kv: -kv[1])]
    s = f"복사본 {res.get('checked', 0):,}개 확인 — " + (", ".join(parts) or "판매 중 복사본 없음")
    if res.get("price_diff"):
        s += f" · 네이버 가격이 업스타와 다른 것 {res['price_diff']:,}개 (복사본 화면 '가격 확인 필요')"
    return s


def code_pattern(db, store_id):
    """이 스토어에 업스타가 붙이는 판매자 관리코드 모양 (설정 형식 기준, 예: S07-0012345-2)."""
    import re
    from . import config
    st = db.one("SELECT id, code FROM stores WHERE id=?", (int(store_id),)) or {}
    fmt = config.load().get("seller_code_format") or "{store}-{source:07d}-{round}"
    code = st.get("code") or f"S{int(store_id):02d}"
    parts = re.split(r"(\{[^}]*\})", fmt)
    rx = ""
    for part in parts:
        if part.startswith("{store"):
            rx += re.escape(code)
        elif part.startswith("{"):
            rx += r"\d+"
        else:
            rx += re.escape(part)
    return re.compile("^" + rx + "$")


def find_leftover(db, store_id, items):
    """스토어 전체 상품 목록(items: 채널상품번호 → product) 중
    old: 지난 회차(listing_history)로 지운 줄 알았던 번호가 아직 네이버에 있는 것 (지금 번호와 다름)
    unknown: 업스타 판매자 관리코드 모양인데 업스타 복사본·지난 회차 어디에도 없는 번호.
    스토어에서 지운 것(DELETE)은 뺌. → {old, unknown}"""
    sid = int(store_id)
    now = time.time()
    live = {k: p for k, p in items.items() if p["status"] not in ("DELETE", "GONE")}
    cur = {r["channel_no"] for r in db.q("SELECT channel_no FROM listings WHERE channel_no!=''")}
    cur_o = {r["origin_no"] for r in db.q("SELECT origin_no FROM listings WHERE origin_no!=''")}
    hist = db.q("""SELECT h.listing_id, h.round, h.name, h.origin_no, h.channel_no, h.seller_code, h.registered_at,
        l.channel_no AS cur_channel FROM listing_history h JOIN listings l ON l.id=h.listing_id
        WHERE l.store_id=? AND h.channel_no!=''""", (sid,))
    known = {h["channel_no"] for h in hist} | {h["origin_no"] for h in hist if h["origin_no"]}
    rows, seen = [], set()
    for h in hist:
        p = live.get(h["channel_no"])
        if p and h["channel_no"] not in cur and h["channel_no"] not in seen:
            seen.add(h["channel_no"])
            rows.append(("old", h["listing_id"], p["name"] or h["name"], p["origin_no"] or h["origin_no"], h["channel_no"],
                         h["cur_channel"] or "", p["code"] or h["seller_code"], p["status"], p["reg_at"] or h["registered_at"],
                         f"{h['round']}회차 번호"))
    pat = code_pattern(db, sid)
    for ch, p in live.items():
        if ch in cur or ch in known or (p["origin_no"] and (p["origin_no"] in cur_o or p["origin_no"] in known)):
            continue
        if p["code"] and pat.match(p["code"]):
            rows.append(("unknown", None, p["name"], p["origin_no"], ch, "", p["code"], p["status"], p["reg_at"],
                         "업스타 판매자 관리코드인데 업스타 기록에 없음"))
    with db.tx() as c:
        c.execute("DELETE FROM nv_leftover WHERE store_id=? AND kind IN ('old','unknown')", (sid,))
        c.executemany("""INSERT INTO nv_leftover(store_id, kind, listing_id, name, origin_no, channel_no, cur_channel, seller_code,
            status, reg_at, found_at, note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                      [(sid, *r[:9], now, r[9]) for r in rows])
    return {"old": sum(1 for r in rows if r[0] == "old"), "unknown": sum(1 for r in rows if r[0] == "unknown")}


def delete_leftover(db, store_id, ids, client, cfg=None, progress=None, should_stop=None):
    """남아 있는 예전 상품(old) 내리기: 예전 원상품번호만 지운다 (지금 번호는 손대지 않음).
    판매 이력 확인(유효 시간 안)·잠금·그 번호의 주문을 확인하고, 지운 것은 목록에서 뺀다. → {deleted, skipped, reasons}"""
    from . import apiuse, orders
    sid = int(store_id)
    ok, err = orders.sales_fresh(db, sid, cfg)
    if not ok:
        raise RuntimeError(f"{err} — 판매 이력 확인 뒤 다시 (예전 상품도 판매 이력을 알아야 지움)")
    ids = [int(x) for x in ids]
    rows = db.q(f"SELECT * FROM nv_leftover WHERE store_id=? AND kind='old' AND id IN ({','.join('?' * len(ids))})",
                (sid, *ids)) if ids else []
    out = {"deleted": 0, "skipped": 0, "reasons": [], "ok": 0, "fail": 0, "held": 0}
    from .tasks import store_tally
    tally = store_tally(progress, db)
    tally(sid, total=len(rows))
    for i, r in enumerate(rows):
        if should_stop and should_stop():
            break
        if progress:
            progress(i, len(rows), f"예전 상품 내리는 중 {i:,}/{len(rows):,}")
        cur = db.one("SELECT channel_no, origin_no, locked, lock_note FROM listings WHERE id=?", (r["listing_id"],)) or {}
        why = ""
        if not r["origin_no"]:
            why = "원상품번호를 모름 (판매자센터에서 직접)"
        elif r["origin_no"] == cur.get("origin_no") or r["channel_no"] == cur.get("channel_no"):
            why = "지금 판매 중인 번호와 같음"
        elif cur.get("locked"):
            why = f"잠긴 복사본 ({cur.get('lock_note') or '판매 이력'})"
        elif db.one("SELECT 1 FROM orders WHERE store_id=? AND (channel_no=? OR (origin_no!='' AND origin_no=?)) LIMIT 1",
                    (sid, r["channel_no"], r["origin_no"])):
            why = "이 예전 번호로 팔린 주문이 있음"
        if why:
            out["skipped"] += 1
            out["reasons"].append(f"{r['channel_no']}: {why}")
            db.x("UPDATE nv_leftover SET note=? WHERE id=?", (f"안 지움 — {why}", r["id"]))
            tally(sid, skip=1)
            continue
        try:
            removed = client.delete_product(r["origin_no"])
        except apiuse.QuotaPaused as e:
            out["reasons"].append(apiuse.pause_text(e))
            out["held"] = len(rows) - i   # 이것부터 남은 것은 한도로 못 보냄
            tally(sid, held=out["held"])
            break
        except Exception as e:  # noqa: BLE001
            out["skipped"] += 1
            out["fail"] += 1
            out["reasons"].append(f"{r['channel_no']}: {e}")
            tally(sid, fail=1)
            continue
        db.x("DELETE FROM nv_leftover WHERE id=?", (r["id"],))
        db.x("UPDATE listing_history SET deleted_at=? WHERE channel_no=? AND deleted_at=0", (time.time(), r["channel_no"]))
        out["deleted"] += 1 if removed is not False else 0
        out["ok"] += 1
        tally(sid, ok=1)
        if removed is False:
            out["reasons"].append(f"{r['channel_no']}: 이미 네이버에 없음")
    if progress:
        progress(len(rows), len(rows), "끝")
    return out
