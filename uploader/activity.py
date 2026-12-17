"""작업 기록: 프로그램에서 실행한 일을 언제·무엇을·몇 건·결과로 남긴다 (프로그램을 껐다 켜도 남음).

- 오래 걸리는 작업(tasks): 시작할 때 '진행 중'으로 넣고 끝나면 결과·걸린 시간을 채운다.
- 바로 끝나는 작업(복사본 삭제, 최신화·내리기 시작, 카테고리 맞추기 저장 …): 요청이 성공하면 한 줄.
- 설정·스토어 템플릿 변경: 무엇이 무엇에서 무엇으로 바뀌었는지 (키·비밀번호 값은 남기지 않음).
"""

import json
import re
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY,
    grp TEXT NOT NULL,                    -- 걸러 보기용 묶음: 상품명 / AI 키워드 / 복사·등록 / 복사본 / 원본 / 스토어 / 설정 / 기타
    kind TEXT NOT NULL,                   -- 작업 종류 (task kind 또는 요청 이름)
    title TEXT NOT NULL,
    store TEXT NOT NULL DEFAULT '',
    count INTEGER,                        -- 대상 수 (알 수 있을 때)
    started_at REAL NOT NULL,
    ended_at REAL,
    status TEXT NOT NULL DEFAULT 'done',  -- running / done / stopped / error / lost(프로그램이 꺼져 끝을 못 봄)
    result TEXT NOT NULL DEFAULT '',      -- 한 줄 결과
    detail TEXT NOT NULL DEFAULT '',      -- 작업 결과 JSON (화면이 진행 카드와 같은 문장으로 보여 줌) · 설정 변경 목록
    error TEXT NOT NULL DEFAULT '',
    task_id INTEGER
);
CREATE INDEX IF NOT EXISTS activity_started ON activity(started_at);
"""
# 결과 수 (끝 · 모두 성공 / 일부 실패 n / 한도로 남음 n) — 셀 수 있는 작업만, 나머지는 NULL
COUNT_COLS = {"n_ok": "INTEGER", "n_fail": "INTEGER", "n_held": "INTEGER", "stores_json": "TEXT NOT NULL DEFAULT ''"}

# 오래 걸리는 작업 종류 → 묶음
TASK_GROUP = {"srctags": "원본", "baseprice": "원본", "adopt": "원본", "adopt_check": "원본", "clean_import": "상세 정리", "clean_hash": "상세 정리", "clean_chem": "상세 정리", "clean_send": "상세 정리", "clean_from": "상세 정리", "clean_video": "상세 정리", "banner_strip": "상세 정리", "banner_sample": "상세 정리", "chem": "원본", "rename": "상품명", "names": "상품명", "ctxkw": "AI 키워드", "plan": "복사·등록", "import": "원본", "custom": "맞춤 상품",
              "revalidate": "원본", "orders": "주문", "nvcheck": "복사·등록", "kipris": "금지어·사전",
              "dictfile": "금지어·사전"}

SECRET = re.compile(r"key|secret|password|token|license|client_id", re.I)


def ensure(db):
    with db.tx() as c:
        c.executescript(SCHEMA)
        have = {r[1] for r in c.execute("PRAGMA table_info(activity)").fetchall()}
        for k, typ in COUNT_COLS.items():
            if k not in have:
                c.execute(f"ALTER TABLE activity ADD COLUMN {k} {typ}")
        if "held" not in {r[1] for r in c.execute("PRAGMA table_info(runs)").fetchall()}:   # 등록 실행: 한도·멈춤으로 남긴 수
            c.execute("ALTER TABLE runs ADD COLUMN held INTEGER NOT NULL DEFAULT 0")
        # 지난번에 프로그램이 꺼질 때 진행 중이던 작업 → 끝을 못 봄
        c.execute("UPDATE activity SET status='lost', ended_at=COALESCE(ended_at, started_at), "
                  "error=CASE WHEN error='' THEN '프로그램이 꺼져 끝을 확인하지 못함' ELSE error END WHERE status='running'")


def add(db, grp, kind, title, count=None, result="", detail=None, status="done", error="", store="",
        started=None, ended=None, task_id=None):
    now = time.time()
    return db.x("""INSERT INTO activity(grp, kind, title, store, count, started_at, ended_at, status, result, detail, error, task_id)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (grp, kind, str(title)[:300], str(store or "")[:100], count, started or now,
                 ended if ended is not None else (None if status == "running" else now), status, str(result or "")[:500],
                 _dump(detail), str(error or "")[:500], task_id))


def _dump(v):
    if v is None or v == "":
        return ""
    if isinstance(v, str):
        return v[:20000]
    try:
        s = json.dumps(v, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return ""
    if len(s) <= 20000:
        return s
    # 너무 크면 숫자·짧은 글자·짧은 목록만 남긴다 (진행 카드 문장에 쓰는 값은 이것뿐)
    if isinstance(v, dict):
        small = {k: x for k, x in v.items() if isinstance(x, (int, float, bool)) or (isinstance(x, str) and len(x) < 300)
                 or (isinstance(x, list) and len(json.dumps(x, ensure_ascii=False, default=str)) < 1000)}
        return json.dumps(small, ensure_ascii=False, default=str)[:20000]
    return ""


# ───────────────────────── 오래 걸리는 작업

def task_hooks(db):
    """Tasks에 붙이는 (시작, 끝) 함수."""
    def on_start(t):
        try:
            t["_act"] = add(db, TASK_GROUP.get(t["kind"], "기타"), t["kind"], t["title"], status="running",
                            started=t["started_at"], task_id=t["id"])
        except Exception:  # noqa: BLE001 - 기록 실패로 작업을 막지 않는다
            t["_act"] = None

    def on_end(t):
        aid = t.get("_act")
        if not aid:
            return
        r = t.get("result")
        try:
            db.x("UPDATE activity SET ended_at=?, status=?, detail=?, error=?, count=COALESCE(count, ?) WHERE id=?",
                 (t["ended_at"] or time.time(), t["status"], _dump(r), str(t.get("error") or "")[:500], t.get("total"), aid))
            c = t.get("sum")
            if c:
                set_counts(db, aid, c["ok"], c["fail"], c["held"], t.get("stores") or {})
        except Exception:  # noqa: BLE001
            pass
    return on_start, on_end


def set_counts(db, aid, ok, fail, held, stores=None):
    """끝난 작업의 결과 수와 스토어별 수 (작업 기록 상태 · 한눈에 보기 '밤사이 끝난 작업'). 스토어 칸이 비어 있으면 이름으로 채움."""
    stores = {str(k): v for k, v in (stores or {}).items()}
    names = [v.get("name") or "" for v in stores.values()]
    store_txt = ", ".join(n for n in names[:3] if n) + (f" 외 {len(names) - 3}곳" if len(names) > 3 else "")
    db.x("UPDATE activity SET n_ok=?, n_fail=?, n_held=?, stores_json=?, store=CASE WHEN store='' THEN ? ELSE store END WHERE id=?",
         (int(ok or 0), int(fail or 0), int(held or 0), json.dumps(stores, ensure_ascii=False) if stores else "", store_txt[:100], aid))


# ───────────────────────── 바로 끝나는 작업 (요청 하나)

def _n(b, *keys):
    for k in keys:
        v = b.get(k)
        if isinstance(v, list):
            return len(v)
    return None


def _ids_note(b):
    """요청이 고른 대상: ids 목록이면 개수, 아니면 '조건에 맞는 전체'."""
    n = _n(b, "ids", "listing_ids", "source_ids")
    return n, ("" if n is not None else ("조건에 맞는 전체" if any(k in b for k in ("q", "status", "store_id", "filter", "all")) else ""))


OP = {"refresh": "최신화", "delete": "내리기", "reupload": "다시 올리기", "unschedule": "대기 빼기", "cancel": "대기 빼기"}


def _schedule(b, r):
    op = OP.get(b.get("op"), b.get("op") or "")
    n = r.get("count", r.get("scheduled"))
    if n is None and isinstance(r.get("ids"), list):
        n = len(r["ids"])
    return f"{op} 시작" + (" (그 스토어 차례 뒤에 붙음)" if r.get("behind") else " (다른 스토어와 함께)" if r.get("joined") else ""), n, r.get("message") or ""


def _count_of(r, *keys):
    for k in keys:
        if isinstance(r.get(k), (int, float)):
            return int(r[k])
        if isinstance(r.get(k), list):
            return len(r[k])
    return None


# 요청 이름 → (묶음, 제목 또는 함수(body, resp) → (제목, 대상 수, 결과))
ACTIONS = {
    "schedule": ("복사본", _schedule),
    "listings_delete": ("복사본", lambda b, r: ("복사본 삭제 (휴지통으로)" + (" + 원본도" if b.get("with_source") else "") + (" · 네이버는 그대로, 이 프로그램에서만" if b.get("keep_naver") else ""),
                                              _count_of(r, "count", "moved", "trashed", "ids"),
                                              f"원본 {r.get('sources_moved', 0)}개도 휴지통으로" + (f" · 다른 스토어에 올라가 있어 원본은 남긴 {r['sources_skipped_live']}개" if r.get("sources_skipped_live") else "")
                                              if b.get("with_source") else "")),
    "listings_reset_round": ("복사본", lambda b, r: ("회차 초기화 (1회차로)" + (" · 모든 스토어 전체" if b.get("all") else ""), r.get("count"), "")),
    "sources_delete": ("원본", lambda b, r: ("원본 삭제 (휴지통으로)" + (" · 네이버는 그대로, 이 프로그램에서만" if b.get("keep_naver") else ""),
                                          _count_of(r, "count", "moved", "trashed", "ids"),
                                          f"판매 중 복사본이 있어 뺀 원본 {r['skipped_live']}개" if r.get("skipped_live") else "")),
    "source_content_save": ("원본", lambda b, r: (f"원본 {r.get('what') or '상세·옵션'} 고침" + (f" · {b.get('memo')}" if b.get("memo") else "") if r.get("changed") else "원본 상세·옵션 (바뀐 것 없음)", 1 if r.get("changed") else 0, "")),
    "source_content_undo": ("원본", lambda b, r: (f"원본 상세·옵션 마지막 수정 되돌림 #{r.get('undone', '')}", 1, "")),
    "custom_save": ("맞춤 상품", lambda b, r: (f"고객 맞춤 상품 저장 · {str(b.get('name') or '')[:40]}" + (f" · 메모: {str(b.get('memo'))[:40]}" if b.get("memo") else ""), 1, "")),
    "custom_bulk_create": ("맞춤 상품", lambda b, r: (f"맞춤 상품으로 복사 ({'원본' if b.get('kind') == 'source' else '복사본'}에서) · {len((r or {}).get('made') or [])}개 만듦" + (" · 바로 올리기" if b.get("send") else ""), len((r or {}).get("made") or []), "")),
    "custom_drop": ("맞춤 상품", lambda b, r: ("고객 맞춤 상품 내리기 (직접)", 1, "")),
    "custom_mlink": ("맞춤 상품", lambda b, r: ("맞춤 상품 마케팅 링크 " + ("저장" if b.get("link") else "지움"), 1, "")),
    "listing_mlink": ("복사본", lambda b, r: ("복사본 마케팅 링크 " + ("저장" if b.get("link") else "지움"), 1, "")),
    "custom_remove": ("맞춤 상품", lambda b, r: ("고객 맞춤 상품 업스타에서 지움 (안 올린·내린 것)", 1, "")),
    "listings_info_push": ("복사본", lambda b, r: ("스스에 업스타 상세·사진 덮어쓰기" + (" (+브랜드·제조사·모델명)" if b.get("info") else ""), r.get("count"), "")),
    "listings_bulk_apply": ("복사본", lambda b, r: ("복사본 일괄 수정", (r.get("prices") or 0) + (r.get("names") or 0) + (r.get("name_live") or 0),
                                                    f"가격 바꾼 원본 {r.get('prices', 0)} · 상품명 {r.get('names', 0)} · 네이버 반영 대기 가격 {r.get('price_live', 0)}·상품명 {r.get('name_live', 0)}")),
    "listings_price_fix": ("복사본", lambda b, r: ("가격 확인 필요 맞추기 · " + ("네이버 가격을 업스타 가격으로" if b.get("mode") == "upstar"
                                                                       else "네이버 가격을 새 기준 가격으로"), r.get("count"),
                                                f"네이버 가격 바꾸기 {r.get('live', 0)}건" + (f" · 기준 가격 바꾼 원본 {r.get('sources', 0)}" if r.get("sources") else ""))),
    "baseprice_apply": ("원본", lambda b, r: ("기준 가격 수정" + (f" · {b.get('how')}" if b.get("how") else ""), r.get("sources"),
                                            f"안 올린 복사본 {r.get('pending', 0)}건 다시 계산 · 판매 중 {r.get('live', 0)}건 네이버 가격 바꾸기")),
    "adopt_undo": ("원본", lambda b, r: ("판매 중 상품 연결 되돌리기 (이 프로그램에서만 — 네이버 상품은 그대로)", r.get("listings"),
                                      f"원본 {r.get('sources', 0)}개 휴지통 · 예전부터 있던 원본 {r.get('kept_sources', 0)}개는 남김")),
    "trash_restore": ("휴지통", lambda b, r: ("휴지통에서 되살림", _count_of(r, "count", "restored", "ids"), "")),
    "trash_purge": ("휴지통", lambda b, r: ("휴지통 비우기" if b.get("empty") else "휴지통에서 완전히 삭제", _count_of(r, "count", "purged", "deleted"), "")),
    "listing_set_name": ("상품명", lambda b, r: ("상품명 직접 고침", 1, str(r.get("name") or "")[:120])),
    "store_sales_confirm": ("주문", lambda b, r: (f"판매 이력 확인 완료 · {r.get('store', '')} · {b.get('from')}부터", r.get("adopted"),
                                                 f"확인 전 남은 가져온 상품 {r.get('need', 0)}개")),
    "orders_import_undo": ("판매 이력", lambda b, r: (f"주문 파일 되돌리기 · {r.get('file', '')}", r.get("removed"),
                                                   f"영향 복사본 {r.get('copies', 0)}건 · 잠금 풀림 {r.get('unlocked', 0)}건" + (f" · 아직 잠김 {r['still_locked']}건" if r.get("still_locked") else ""))),
    "listing_ignore_orders": ("복사본", lambda b, r: (("판매 이력 무시하고 잠금 풀기" if r.get("on") else "판매 이력 무시 풀기 (다시 판매 이력으로 셈)"),
                                                   r.get("count"), ("아직 잠김: " + r["lock_note"]) if r.get("locked") else "잠금 풀림")),
    "lock": ("복사본", lambda b, r: ("잠금" if b.get("lock") else "잠금 풀기", r.get("count"), f"아직 잠긴 것 {r['still_locked']}건" if r.get("still_locked") else "")),
    "cancel": ("복사본", lambda b, r: ("대기 취소", r.get("cancelled"), "")),
    "sources_bulk_edit": ("원본", lambda b, r: ("원본 일괄 수정" + (" · 판매자코드 비우기" if b.get("clear_seller_code") else "")
                                               + (f" · 재고 {b.get('stock')}" if b.get("stock") not in (None, "") else ""), _count_of(r, "count", "updated"), "")),
    "categories_map": ("원본", lambda b, r: ("카테고리 맞추기 저장", r.get("count"), "")),
    "sources_category": ("원본", lambda b, r: (("카테고리 직접 정함: " + str(b.get("set_category"))) if b.get("set_category") else "카테고리를 엑셀 값으로 되돌림",
                                              r.get("count"), "")),
    "refresh_categories": ("원본", "네이버 카테고리 목록 받기"),
    "add_name": ("상품명", lambda b, r: ("상품명 후보 직접 추가", 1, "")),
    "delete_name": ("상품명", "상품명 후보 삭제"),
    "ctx_block": ("상품명", lambda b, r: (f"AI 단어 {'차단' if b.get('block', True) else '차단 풀기'}: {b.get('word')}", r.get("sources"),
                                            f"새 상품명 {r['renamed']}건" if r.get("renamed") else "")),
    "ctx_cancel": ("AI 키워드", "AI 키워드 일괄 처리 중지"),
    "lexicon_blocked_save": ("금지어·사전", lambda b, r: ("금지어 저장", r.get("count"), "")),
    "lexicon_blocked_import": ("금지어·사전", lambda b, r: ("금지어 파일 가져오기", r.get("count"), "")),
    "lexicon_save": ("금지어·사전", "사전 저장"),
    "trademark_allow": ("금지어·사전", lambda b, r: (f"상표 단어 허용: {b.get('word', '')}", None, "")),
    "save_store": ("스토어", lambda b, r: (("스토어 수정" if b.get("id") else "스토어 추가") + f": {b.get('name') or (r or {}).get('name') or ''}"
                                           + (f" · 상품 한도 {int(r['capacity']):,}" if (r or {}).get("capacity") and "capacity" in b
                                              else " · 상품 한도 정하지 않음" if "capacity" in b else ""), None, "")),
    "bulk_stores": ("스토어", lambda b, r: ("스토어 여러 개 추가", _count_of(r, "added", "count"), "")),
    "delete_store": ("스토어", "스토어 삭제"),
    "test_store": ("스토어", lambda b, r: ("스토어 연결 확인", None, str(r.get("message") or r.get("result") or "")[:200])),
    "store_goguma": ("스토어", lambda b, r: (f"고구마 개수: {b.get('count')}", None, "")),
    "store_auto_pause": ("스토어", lambda b, r: (f"이 스토어 자동 작업 멈춤 {'켬' if b.get('on') else '끔'}", None, "")),
    "store_token_check": ("스토어", lambda b, r: ("토큰 규격 점검", None, "새로 발급함" if r.get("issued") else "쓰던 토큰 그대로 (새로 발급 안 함)")),
    "store_token_limited_clear": ("스토어", "'네이버 앱 제한' 표시 지움"),
    "store_region": ("스토어", lambda b, r: (f"출고 형태: {({'overseas': '해외', 'domestic': '국내'}).get(b.get('region'), '표시 없음')}", None, "")),
    "save_business": ("스토어", lambda b, r: (f"사업자 저장: {b.get('name', '')}", None, "")),
    "delete_business": ("스토어", "사업자 삭제"),
    "order_businesses": ("스토어", "사업자 순서 바꿈"),
    "order_stores": ("스토어", "스토어 순서 바꿈"),
    "store_template_image": ("스토어", "상하단 이미지 올림"),
    "store_template_image_del": ("스토어", "상하단 이미지 지움"),
    "store_watermark": ("스토어", "워터마크 로고 올림"),
    "store_watermark_del": ("스토어", "워터마크 로고 지움"),
    "order_rematch": ("주문", lambda b, r: ("주문 다시 맞추기", r.get("matched"), "")),
    "ctx_start": ("AI 키워드", lambda b, r: ("AI 키워드 받기(일괄) 보냄", r.get("sources"),
                                            f"요청 {r.get('requests')}건 · 예상 약 {r.get('est_krw')}원 · 결과가 오면 '일괄 결과 도착' 줄이 남음"
                                            if r.get("started") else str(r.get("message") or ""))),
    "run_control": ("복사·등록", None),   # 제목은 action으로
    "settings_reapply": ("설정", "설정을 기존 상품에 다시 적용"),
    "names_import": ("상품명", "상품명 파일 가져오기"),
    "clean_from_sources": ("상세 정리", lambda b, r: ("상세 정리로 보내기 (업스타 원본에서)", r.get("total"), "진행 창에서 묶음 번호")),
    "clean_items_delete": ("상세 정리", lambda b, r: ("정리함에서 지움", r.get("count"), "")),
    "clean_items_restore": ("상세 정리", lambda b, r: ("정리함에서 되살림", r.get("count"), "")),
    "clean_common_remove": ("상세 정리", lambda b, r: ("공통 이미지 지움" + (" (다음에도 빼기)" if b.get("remember") else ""), r.get("items"),
                                                   f"이미지 {r.get('images', 0)}장 · {len(b.get('srcs') or [])}종")),
    "clean_rules_delete": ("상세 정리", lambda b, r: ("기억한 공통 이미지 지움", r.get("count"), "")),
    "clean_phones_remove": ("상세 정리", lambda b, r: ("전화번호 지움", r.get("items"), f"번호 {r.get('removed', 0)}개")),
    "clean_item_detail": ("상세 정리", lambda b, r: ("상세 편집 저장", 1, "")),
    "clean_item_revert": ("상세 정리", lambda b, r: ("상세를 처음으로 되돌림", 1, "")),
    "clean_category": ("상세 정리", lambda b, r: (f"카테고리 바꿈: {b.get('to')}", r.get("count"), f"{b.get('from') or ''}")),
    "clean_items_chem": ("상세 정리", lambda b, r: ("생활화학 판정 바꿈: " + {"tool": "물건", "chemical": "화학제품", "unclear": "애매"}.get(b.get("kind"), ""), r.get("count"), "")),
    "clean_tags": ("상세 정리", lambda b, r: ("출처 태그 정함: " + ", ".join(r.get("tags") or []) + (" + 수집 스토어" if r.get("store_tag") else ""), None, "")),
    "srctags_apply": ("원본", lambda b, r: ("출처 태그" + (f" 달기: {', '.join(r.get('add') or [])}" if r.get("add") else "")
                                           + (f" 빼기: {', '.join(r.get('remove') or [])}" if r.get("remove") else ""), r.get("count"), "")),
    "srctags_rename": ("원본", lambda b, r: (f"출처 태그 이름 바꿈: {b.get('old')} → {b.get('new') or '(지움)'}", r.get("count"), "")),
    "eye_set": ("원본", lambda b, r: ("검수 완료로 표시" if b.get("done", True) else "검수 완료 풀기", r.get("count"), f"고른 원본 {r.get('target', 0)}개")),
    "listings_revert": ("복사본", lambda b, r: ("원본으로 되돌림", r.get("reverted"),
                                                "" if not (r.get("live") or r.get("locked")) else f"올라가 있어 뺌 {r.get('live', 0)} · 잠금 {r.get('locked', 0)}")),
    "listings_move": ("복사본", lambda b, r: (f"다른 스토어로 보냄 → {r.get('store', '')}", r.get("moved"),
                                              " · ".join(x for x in (f"이미 있음 {r['exists']}" if r.get("exists") else "", f"자리 부족 {r['full']}" if r.get("full") else "",
                                                                      f"올라가 있음 {r['live']}" if r.get("live") else "") if x))),
    "eye_undo": ("복사본", lambda b, r: ("눈검수: 방금 지운 것 되돌림", r.get("restored"),
                                          f"내리기 취소 {r.get('cancelled', 0)}건" + (f" · 이미 내려간 {r.get('dropped')}건" if r.get("dropped") else ""))),
    "chem_set": ("원본", lambda b, r: ("생활화학 판정 바꿈: " + {"tool": "물건", "chemical": "화학제품", "unclear": "애매", "": "지움"}.get(b.get("kind") or "", ""), r.get("count"), "")),
    "chem_delete": ("원본", lambda b, r: ("원본·복사본 모두 삭제", r.get("trashed"), f"판매 중 내리기 {r.get('dropping', 0)}건 · 판매 이력으로 남김 {r.get('kept_sold', 0)}개")),
}
SKIP = {"save_settings", "store_template_save", "task_stop"}   # 따로 기록하거나 기록할 필요 없음


def from_request(db, endpoint, view_args, b, resp, store_name=""):
    """성공한 POST 요청 하나를 기록. 작업(task)을 시작한 요청은 task 쪽에서 남기므로 건너뜀."""
    if endpoint in SKIP or endpoint not in ACTIONS:
        return
    if isinstance(resp, dict) and resp.get("task"):
        return
    grp, spec = ACTIONS[endpoint]
    r = resp if isinstance(resp, dict) else {}
    count, result = _ids_note(b)[0], ""
    if endpoint == "run_control":
        title = {"pause": "네이버 등록 일시정지", "resume": "네이버 등록 계속", "stop": "네이버 등록 중지"}.get(
            (view_args or {}).get("action"), f"네이버 등록 {(view_args or {}).get('action', '')}")
    elif callable(spec):
        title, c, result = spec(b, r)
        count = c if c is not None else count
    else:
        title = spec or endpoint
    add(db, grp, endpoint, title, count=count, result=result, store=store_name)


# ───────────────────────── 설정·템플릿 변경

def _show(k, v):
    if SECRET.search(k):
        return "(바뀜)" if v else "(비움)"
    if isinstance(v, (dict, list)):
        s = json.dumps(v, ensure_ascii=False)
    else:
        s = "" if v is None else str(v)
    return s if len(s) <= 120 else s[:117] + "…"


def diff(before, after, keys=None):
    """바뀐 값 목록 [{key, old, new}] (비밀값은 값 없이)."""
    out = []
    for k in (keys or sorted(set(before) | set(after))):
        if k.startswith("_"):
            continue
        a, b = before.get(k), after.get(k)
        if a == b or (a in (None, "") and b in (None, "")):
            continue
        out.append({"key": k, "old": _show(k, a), "new": _show(k, b)})
    return out


def settings_changed(db, before, after):
    ch = diff(before, after)
    if ch:
        add(db, "설정", "settings", f"설정 변경 {len(ch)}개", count=len(ch), detail=ch)


TEMPLATE_KEYS = {"tpl_price_pct": "스토어 가격 차이 %", "tpl_discount_pct": "표시 할인율 %", "tpl_customs": "관부가세", "tpl_ship_addr": "출고지 번호",
                 "tpl_return_addr": "반품지 번호", "wm_text": "워터마크 글자", "tpl_top_html": "상단", "tpl_bottom_html": "하단",
                 "tpl_opt_style": "옵션표 모양", "tpl_opt_color": "옵션표 색", "tpl_brand": "스토어 대표색"}


def template_changed(db, store, before, after):
    ch = diff(before, after, list(TEMPLATE_KEYS))
    for x in ch:
        x["label"] = TEMPLATE_KEYS[x["key"]]
        if x["key"] in ("tpl_top_html", "tpl_bottom_html"):
            x["old"], x["new"] = "", "(바뀜)"
    if ch:
        add(db, "스토어", "store_template", f"스토어 템플릿 변경 {len(ch)}개", count=len(ch), detail=ch,
            store=(store or {}).get("name") or "")


# 상태 걸러 보기: 실패 있는 것 · 한도로 남은 것 · 실패나 한도 (중단·오류 포함) · 진행 중
STATUS_SQL = {
    "fail": "(COALESCE(n_fail, 0)>0)",
    "held": "(COALESCE(n_held, 0)>0)",
    "problem": "(COALESCE(n_fail, 0)>0 OR COALESCE(n_held, 0)>0 OR status IN ('error','stopped','lost'))",
    "ok": "(status='done' AND n_ok IS NOT NULL AND COALESCE(n_fail, 0)=0 AND COALESCE(n_held, 0)=0)",
    "running": "status='running'",
}


def query(db, grp="", q="", days=None, page=1, size=100, st=""):
    w, a = [], []
    if st in STATUS_SQL:
        w.append(STATUS_SQL[st])
    if grp:
        w.append("grp=?")
        a.append(grp)
    if q:
        w.append("(title LIKE ? OR result LIKE ? OR store LIKE ? OR detail LIKE ?)")
        a += [f"%{q}%"] * 4
    if days:
        w.append("started_at>=?")
        a.append(time.time() - float(days) * 86400)
    where = (" WHERE " + " AND ".join(w)) if w else ""
    total = db.one(f"SELECT COUNT(*) AS n FROM activity{where}", a)["n"]
    rows = db.q(f"SELECT * FROM activity{where} ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                (*a, size, (max(1, page) - 1) * size))
    groups = [r["grp"] for r in db.q("SELECT grp FROM activity GROUP BY grp ORDER BY MIN(id)")]
    return {"rows": rows, "total": total, "groups": groups}


# ───────────────────────── 한눈에 보기: 지난번 [확인했어요] 뒤에 끝난 작업

# 오래 걸리는 작업(작업 번호가 있는 것)과 네이버 등록 실행만. 스토어 연결 확인·토큰 점검·주소록 같은 짧은 점검은 뺌.
JOB_SQL = "(task_id IS NOT NULL OR kind='upload') AND kind NOT LIKE 'storetest%' AND kind NOT LIKE 'storetok%' AND kind NOT LIKE 'storeaddr%'"


def seen_at(db):
    r = db.one("SELECT v FROM meta WHERE k='home_jobs_seen'")
    if r and r.get("v"):
        try:
            return float(r["v"])
        except ValueError:
            pass
    return None


def finished_since(db, since=None, limit=50):
    """한눈에 보기 '밤사이 끝난 작업': 마지막으로 [확인했어요]를 누른 뒤 끝난 작업 + 지금 진행 중인 작업 수.
    처음(누른 적 없음)이면 지난 24시간."""
    if since is None:
        since = seen_at(db)
    if since is None:
        since = time.time() - 86400
    rows = db.q(f"""SELECT id, grp, kind, title, store, count, started_at, ended_at, status, result, error, n_ok, n_fail, n_held, stores_json
        FROM activity WHERE {JOB_SQL} AND status!='running' AND ended_at>? ORDER BY ended_at DESC, id DESC LIMIT ?""", (since, limit))
    n = db.one(f"SELECT COUNT(*) AS n, SUM(COALESCE(n_ok, 0)) AS ok, SUM(COALESCE(n_fail, 0)) AS fail, SUM(COALESCE(n_held, 0)) AS held, "
               f"SUM(status IN ('error','stopped','lost')) AS bad FROM activity WHERE {JOB_SQL} AND status!='running' AND ended_at>?", (since,))
    running = db.one(f"SELECT COUNT(*) AS n FROM activity WHERE {JOB_SQL} AND status='running'")["n"]
    for r in rows:
        try:
            st = json.loads(r.pop("stores_json") or "{}")
        except ValueError:
            st = {}
        # 실패·한도로 남은 것이 있는 스토어 (복사본 화면으로 바로 가기)
        r["stores"] = [{"id": v.get("id"), "name": v.get("name"), "fail": v.get("fail", 0), "held": v.get("held", 0)}
                       for v in st.values() if v.get("fail") or v.get("held")][:10]
    return {"since": since, "now": time.time(), "rows": rows, "total": n["n"] or 0, "ok": n["ok"] or 0, "fail": n["fail"] or 0,
            "held": n["held"] or 0, "bad": n["bad"] or 0, "running": running}


def mark_seen(db, at=None):
    at = at or time.time()
    db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('home_jobs_seen', ?)", (str(at),))
    return at
