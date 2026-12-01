"""스토어 [연결 확인]·[모두 연결 확인]: 뒤에서 돌며 오른쪽 아래에 진행(읽은 상품 수 / 전체)을 알림.

네이버 상품 목록(products/search)을 끝까지 받아 판매 상태·전시 상태별로 센다 (naver.StatusCounter).
판매 중 = 이때 센 판매 중(SALE) 수 + 그 뒤 업스타가 올린 수 − 지운 수 (db.store_usage) — 판매중지·품절·판매금지 등은 판매 중에 안 들어감.

확인 기준 시각 = 확인을 **시작한** 때 (naver_count_at). 목록을 다 받는 데 몇 분 걸리는 동안 업스타가 올린 상품은
'그 뒤 올린 수'로 세므로, 네이버 목록에도 나왔으면 상태별 수에서 뺀다 (두 번 세지 않게).
그동안 업스타가 지운 상품이 이미 목록에 없었으면 '그 뒤 지운 수'에서 두 번 빼지 않게 _adj로 되돌린다.
"""
import json
import time

from . import naver

# 네이버 판매 상태 이름 (판매자센터에 보이는 이름)
KO = {"SALE": "판매중", "WAIT": "판매대기", "OUTOFSTOCK": "품절", "SUSPENSION": "판매중지", "PROHIBITION": "판매금지", "UNADMISSION": "승인대기",
      "REJECTION": "승인거부", "CLOSE": "판매종료", "DELETE": "삭제", "UNKNOWN": "상태 모름"}


def _new_since(db, sid, start):
    """확인을 시작한 뒤 업스타가 네이버에 올린 원상품번호 (지금 올라가 있든, 그 뒤 지웠든)."""
    rows = db.q("""SELECT origin_no FROM listings WHERE store_id=? AND origin_no!='' AND registered_at > ?
        UNION SELECT h.origin_no FROM listing_history h JOIN listings l ON l.id=h.listing_id
              WHERE l.store_id=? AND h.origin_no!='' AND h.registered_at > ?""", (sid, start, sid, start))
    out = {str(r["origin_no"]) for r in rows}
    try:
        out |= {str(r["origin_no"]) for r in db.q("SELECT origin_no FROM custom_products WHERE store_id=? AND origin_no!='' AND registered_at > ?",
                                                  (sid, start))}
    except Exception:  # noqa: BLE001 - 맞춤 상품 표가 없던 예전 기록
        pass
    return out


def _gone_early(db, sid, start, seen):
    """확인 도중 업스타가 지운 (확인 전부터 있던) 상품 중 네이버 목록에 이미 안 나온 것 수."""
    rows = db.q("""SELECT h.origin_no FROM listing_history h JOIN listings l ON l.id=h.listing_id
        WHERE l.store_id=? AND h.deleted_at > ? AND COALESCE(h.registered_at, 0) <= ?""", (sid, start, start))
    return sum(1 for r in rows if str(r["origin_no"] or "") not in seen)


def check_one(db, tasks, sid, progress=None, should_stop=None, label=None):
    """스토어 하나 연결 확인 → {store_id, store, total, status, goguma, message}. 실패하면 conn_err에 적고 RuntimeError."""
    s = db.store(sid, with_secret=True)
    if not s:
        raise RuntimeError("스토어가 없습니다.")
    name = s["name"]
    say = label or (lambda done, total, msg: progress and progress(done, total, msg))
    start = time.time()
    say(0, None, f"{name} · 네이버 연결 중")
    cnt = naver.StatusCounter()
    try:
        client = naver.make_client(s)
        client.test()   # 쓸 토큰이 있으면 새로 받지 않음
        say(0, None, f"{name} · 상품 목록 받는 중")
        for it in client.count_items(on_page=lambda n, total: say(n, total, f"{name} · 네이버 상품 읽는 중")):
            cnt.add(it)
            if should_stop and should_stop():
                raise RuntimeError("중단했습니다.")
    except (naver.ApiError, naver.QuotaPaused, RuntimeError) as e:
        msg = naver.explain(e) if not isinstance(e, RuntimeError) else str(e)
        db.x("UPDATE stores SET conn_err=?, conn_err_at=? WHERE id=?", (msg[:500], time.time(), sid))
        raise RuntimeError(f"{name}: {msg}") from None
    seen = set(cnt.items)
    st = cnt.result(exclude=seen & _new_since(db, sid, start))
    adj = _gone_early(db, sid, start, seen)
    if adj:
        st["_adj"] = adj
    count = st.get("_total", 0)
    hidden = st.get("_sale_disp_SUSPENSION", 0)
    db.x("""UPDATE stores SET naver_count=?, naver_count_at=?, naver_sale=?, naver_suspended=?, naver_status=?, conn_err='', conn_err_at=NULL
        WHERE id=?""", (count, start, count - hidden, hidden, json.dumps(st), sid))
    if not s.get("store_url"):   # 스토어 주소를 아직 안 넣었으면 네이버에서 받아 채움 (스토어 바로 가기 버튼)
        url = client.store_url()
        if url:
            db.x("UPDATE stores SET store_url=? WHERE id=?", (url, sid))
    if not naver.cached_categories():
        try:
            client.categories(refresh=True)
            from . import inventory   # 카테고리를 처음 받았으면, 그 전에 불러온 원본의 카테고리를 다시 검사한다
            tasks.start("revalidate", "카테고리 받은 뒤 전체 다시 검사", lambda **kw: inventory.revalidate(db, **kw))
        except (naver.ApiError, RuntimeError):
            pass
    by = {k: v for k, v in st.items() if not k.startswith("_")}
    parts = [f"{KO.get(k, k)} {v:,}" for k, v in sorted(by.items(), key=lambda kv: -kv[1]) if v]
    gog = f"고구마(전시중지) {hidden:,}" if st.get("_disp_field") else "고구마 자동 인식 안 됨 (네이버 응답에 전시 상태 없음)"
    msg = f"{name}: 연결됨 · 네이버 상품 {count:,}개 ({', '.join(parts) or '없음'}) · {gog}"
    return {"store_id": sid, "store": name, "total": count, "status": by, "goguma": hidden, "message": msg}


def check_all(db, tasks, ids, progress=None, should_stop=None):
    """여러 스토어 차례로 연결 확인 (하나가 실패해도 다음 스토어 계속)."""
    ok, bad = [], []
    n = len(ids)
    for i, sid in enumerate(ids):
        if should_stop and should_stop():
            break
        s = db.store(sid) or {}

        def label(done, total, msg, i=i):
            if progress:
                progress(i, n, f"{msg}" + (f" {done:,}/{total:,}" if total else "") + f" (스토어 {i + 1}/{n})")
        try:
            ok.append(check_one(db, tasks, sid, should_stop=should_stop, label=label))
        except RuntimeError as e:
            bad.append(str(e) if str(e).startswith(s.get("name", "\0")) else f"{s.get('name', sid)}: {e}")
    if progress:
        progress(n, n, "끝")
    msg = f"모두 연결 확인: 연결됨 {len(ok)}곳" + (f" · 실패 {len(bad)}곳 — " + " / ".join(bad) if bad else "")
    return {"ok": len(ok), "bad": bad, "results": ok, "message": msg}
