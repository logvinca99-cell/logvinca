"""공통 설정. data/config.json에 저장하고, 없는 항목은 DEFAULTS로 채운다.

스토어별 값(API 키, 스토어 주소, A/S 전화)은 설정이 아니라 db의 stores 표에 있다.
"""

import json
import os
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# 기록·설정은 프로그램 폴더가 아니라 사용자 폴더에 둔다 → 새 버전을 다른 폴더에 받아도 그대로 이어서 씀
#   (Windows: C:\Users\이름\상품등록기_data)
LEGACY_DATA_DIR = os.path.join(ROOT, "data")
DATA_DIR = os.environ.get("UPLOADER_DATA_DIR") or os.path.join(os.path.expanduser("~"), "상품등록기_data")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")

DEFAULTS = {
    # ── 상품 기본값 (스토어에 A/S 전화가 없으면 이 값)
    "as_phone": "",
    "chrome_path": "",
    # 구글 메일함: 네이버가 보낸 메일(경고·제재, 주문·문의, 인증번호)을 지메일 IMAP으로 읽어 스토어별로 모음
    "gmail_user": "", "gmail_app_password": "", "mail_from": "naver", "mail_days": 7, "mail_auto_minutes": 0,   # 판매자센터를 스토어별 크롬 프로필로 열 때 쓸 chrome.exe (비우면 자동으로 찾음)
    "as_guide": "상세페이지 참조",
    "importer": "상세페이지 참조",
    # 원산지: 기본은 엑셀 값과 상관없이 일괄로 origin_country(중국)로 등록, 수입사는 스토어별 '{store}협력사'
    "origin_force": True,
    # 브랜드·제조사·모델명: 기본은 엑셀 값과 상관없이 '상세페이지 참조'로 등록 (상세 정리·판매 중 상품 연결이 넣는 값과 같음)
    "info_force": True,
    "origin_country": "중국",
    "importer_template": "{store}협력사",
    "origin_default": "중국",          # origin_force를 끄고 엑셀 원산지가 비었을 때
    "origin_codes": {"중국": "0200037", "상세페이지 참조": "03"},
    # 관부가세 (출고지가 해외 주소면 네이버가 필수로 요구): 커머스API 상품 등록 detailAttribute.customsTaxType 코드
    # NOT_APPLICABLE 부과 대상 아님 · INCLUDED 관부가세 포함(해외직구 노출이면 이것만) · EXCLUDED 관부가세 미포함(구매자 납부)
    "customs_tax_type": "EXCLUDED",
    # 엑셀 카테고리 → 네이버 카테고리 (원본 상품 → '카테고리 맞추기'에서 고른 것)
    "category_map": {},
    "delivery_company": "CJGLS",
    "return_fee": 5000,
    "exchange_fee": 10000,

    # ── 복사·구분
    # 원본 하나를 올릴 수 있는 최대 스토어 수 (내린 것은 세지 않음)
    "max_copies": 2,                 # 원본 하나는 최대 2곳 (예전 3에서 바꿈)
    # 스토어에 등록하는 판매자 관리코드. {store}=스토어 코드, {source}=원본 번호, {round}=회차
    "seller_code_format": "{store}-{source:07d}-{round}",

    "price_exact_v1": True,
    "ctx_mode_v2": True,
    # ── 주문(판매 이력): 판매 현황 파일·직접 확인으로만 (네이버에서 주문을 받지 않음)
    # [최신화]·[다시 올리기] 전 자동 네이버 상태 확인: 마지막 확인이 이 시간(시간)보다 오래됐을 때만 스토어마다 한 번 (그 안이면 적어 둔 상태를 씀)
    "nv_reuse_hours": 24,            # [최신화]·[다시 올리기] 전 네이버 상태 자동 확인은 스토어마다 이 시간에 한 번 (실패해도 시도한 때부터 셈)
    "quota_auto_resume": True,       # 시간당 한도(429)에 걸려 멈춘 스토어: 한도가 풀리면 남은 작업을 한 번 자동으로 이어서
    "detail_bad_image": "skip",      # 상세 속 이미지를 못 받거나 그림이 아니면: skip(그 한 장 빼고 올림) / fail(그 상품 실패)
    "sales_valid_hours": 24,     # 판매 이력 확인이 유효한 시간 — 마지막 확인이 이보다 오래면 최신화·내리기 전에 다시 확인하라고 막음
    # 판매 이력이 있는 복사본은 자동으로 잠금 (최신화·내리기로 지우지 않음)
    "lock_sold": True,
    # 취소·반품만 있는 복사본도 잠글지 (끄면 실제 판매가 1건이라도 있어야 잠금)
    "lock_canceled_too": False,

    # ── 가격: 손님 가격 = 기준 가격 × (1 + 스토어 가격 차이 %), price_round(100원) 단위 올림.
    # 표시 할인율 기본 % (스토어 템플릿에서 바꿈, 0이면 할인 없음). 손님 가격은 그대로 두고 이 %에 가깝게 금액으로 걺
    "display_discount_pct": 30.0,
    # 등록 재고: 상품·옵션 모두 늘 이 수 (0이면 엑셀 재고수 그대로)
    "stock_fixed": 1000,
    "price_round": 100,

    # ── 상품명
    # 원본 상품명을 그대로 쓰는 것도 허용할지 (원본 스토어와 이름이 같아짐)
    # 재조합: 이름 후보가 모자라면 계획 만들 때 자동으로 만든다
    "auto_recombine": True,
    "name_max_len": 50,
    # 재조합에 상품태그 단어를 섞을지 (엑셀 태그가 상품과 안 맞는 경우가 있어 기본 꺼짐)
    "recombine_use_tags": False,
    # 재조합: 원본의 앞 몇 단어를 그대로 맨 앞에 고정할지
    "recombine_fixed_prefix": 3,
    # 재조합: 유의어를 덧붙이지 않고 원래 단어 자리에 바꿔 넣는 비율 (0~1)
    "recombine_replace_ratio": 0.4,
    # 재조합 때 새로 넣을 단어 수 (단어 사전의 유의어·카테고리 단어, 한글 일반명사만)
    "recombine_new_min": 1,
    "recombine_new_max": 2,
    # 남는 칸을 최대 글자 수까지 채움 (노출에 유리)
    "recombine_fill": True,
    # 카테고리 이름의 단어를 새 단어로 쓸지
    "use_category_words": False,
    # 한 상품명 안에서 같은 단어를 몇 번까지 허용할지 (다른 단어 안에 들어간 것도 셈)
    "max_word_repeat": 2,
    # 우리말샘 오픈 API 키 (opendict.korean.go.kr, 무료) — 단어 사전에서 유의어 받기
    "opendict_key": "",
    "opendict_daily_limit": 1000,
    # 같은 원본의 다른 이름과 단어가 이만큼 이상 겹치면 너무 비슷하다고 보고 버림 (0~1)
    "recombine_max_overlap": 0.85,
    # 네이버 키워드 (검색광고 API, searchad.naver.com → 도구 → API 사용 관리, 무료)
    #   핵심 키워드 = 앞 5단어 중 검색량이 가장 큰 단어, 새 단어 = 핵심 키워드 연관 키워드에서 핵심을 뺀 말
    "use_naver_keywords": True,
    "searchad_customer_id": "",
    "searchad_api_key": "",
    "searchad_secret": "",
    "kw_daily_limit": 1000,          # 한 번에 부를 API 횟수 (같은 핵심 키워드는 저장한 결과 재사용)
    "kw_min_volume": 30,             # 연관 키워드 월간 검색량이 이만큼 이상인 것만
    "kw_dict_only": True,            # 국어사전에 있는 말만 (브랜드·고유명사 거르기, 우리말샘 API·사전 파일)
    "kw_related_max": 200,           # 핵심 키워드마다 볼 연관 키워드 수
    "kw_refresh_days": 60,           # 이만큼 지나면 다시 모음
    "kw_max_words": 15,              # 원본 하나에 넘길 단어 수
    "core_scan_words": 5,            # 핵심 키워드를 찾을 앞 단어 수
    # 키프리스(KIPRIS Plus) 상표 확인 키 (plus.kipris.or.kr) — 상표로 등록된 단어는 새 단어로 쓰지 않음
    "kipris_key": "",
    # 출원·공고 중(아직 등록 전)인 상표 단어도 쓰지 않을지
    "kipris_block_pending": True,
    # 한 번에 확인할 단어 수
    "kipris_limit": 500,

    # 대표 이미지 워터마크 (스토어마다: 스토어 화면에서 로고 PNG 또는 글자)
    "wm_enabled": False,
    "wm_scope": "main",              # main(대표 이미지만) / all(대표+추가 이미지)
    "wm_position": "bottom-right",   # top-left / top-right / bottom-left / bottom-right / top-center / bottom-center
    "wm_size_pct": 22,               # 워터마크 너비 (정사각형 한 변의 %)
    "wm_opacity": 0.85,
    "wm_margin_pct": 3,
    "wm_square": "safe",             # safe(가운데 정사각형 안쪽) / pad(흰 여백으로 정사각형) / full(이미지 전체 기준)
    "wm_font": "",                   # 글자 워터마크 글꼴 파일 (비우면 맑은 고딕 등)

    # ── 상품명 방식: 맥락 키워드 조립 (기본). [원본 앞 4단어] + [AI 맥락 키워드 최대 6개] + [원본 나머지 3~6개], 최대 name_max_len자
    #    AI는 원본마다 한 번 '맥락 키워드'(장소·사람·용도·상황) 목록만 만든다. 키워드가 없는 원본만 예전 재조합(예비)
    "name_method": "ctx",
    "ctx_head_n": 4,                 # 앞 고정 단어 수
    "ctx_ai_per_name": 6,            # 이름당 AI 키워드 (최대)
    "ctx_tail_min": 3,               # 원본 나머지 단어 (최소~최대)
    "ctx_tail_max": 6,
    "ctx_kw_count": 12,              # (예전 설정, 안 씀) v2는 keep 6·core 4·ctx 8개까지
    "ctx_block_words": [],           # 다른 이름·맥락 단어 중 직접 차단한 것 (금지어 화면 → AI 다른 이름 확인)
    "ctx_structured": True,          # 구조화 출력(output_config.format)으로 받기
    "ctx_per_request": 10,           # 요청당 원본 수
    "ctx_model": "claude-sonnet-5-5",
    "ctx_mode": "instant",           # 키워드 받기 기본 방식: instant(즉시, 1~2분) / batch(일괄, 50% 할인, 몇 분~몇 시간)
    "krw_rate": 1330,                # 비용 안내 환율 (원/달러)
    "shuffle_fixed": 3,              # 셔플: 앞에서 고정할 단어 수 (기본값, 바꾸기 창에서 바꿀 수 있음)

    # ── 재조합 새 단어 (AI): 원본마다 처음 한 번 AI에게 '넣어도 되는 단어'를 받아 저장, 이름 조립은 재조합이 함
    "ai_words_enabled": True,
    "ai_words_model": "claude-sonnet-5-5",
    "ai_words_effort": "low",
    "ai_words_per_call": 20,         # 한 번에 보낼 원본 수
    "ai_words_max": 15,              # 원본 하나에 받을 단어 수 (대략)
    "ai_bank_min": 8,                # 단어 은행에서 이만큼 찾으면 AI를 부르지 않음 (0이면 은행 안 씀)

    # ── AI 상품명 (Claude API)
    "anthropic_api_key": "",
    "ai_model": "claude-opus-5-5",
    "ai_effort": "low",
    "ai_names_per_product": 5,
    "ai_products_per_call": 20,
    "ai_workers": 4,
    "ai_guide": "",

    # ── 이미지
    # 상세페이지 이미지를 네이버 서버에 올릴지
    "reupload_detail_images": True,
    # 상세 이미지 주소가 이미 네이버 이미지 서버(pstatic.net)면 그대로 둠 (시간·용량 크게 절약)
    "keep_pstatic_detail_images": True,
    "detail_video": "keep",
    # 상세 동영상 열림 확인: 수집처에서 지워졌거나 막힌(403·404·410·AccessDenied) 동영상만 올릴 때 뺌 (열림·모름은 그대로)
    "video_check": True,
    # 상세 옵션표 모양 (어느 쪽이든 늘 2열 표): strong = 제목 색 띠 + 옵션 이름 굵게 + 색 테두리, basic = 원본 모양
    "option_table_style": "strong",
    "option_table_color": "#1F2937",
    # 내려받은 이미지를 디스크에 보관해 여러 스토어에 올릴 때 다시 받지 않음 (GB)
    "image_cache_gb": 5,

    # ── 속도
    "workers_per_store": 2,
    "max_parallel_stores": 33,
    "delay_sec": 0.3,
    # 내리기만 하는 건: 이미지 준비 없이 바로 지우기를 스토어마다 이만큼 함께 (1~8), 초당 이만큼까지 보냄
    # (네이버가 초당 한도로 잠시 거절하면 그 스토어는 자동으로 느리게 · 시간당 한도에 걸리면 그 스토어는 멈춤 그대로)
    "delete_workers": 5,
    "delete_rps": 6,

    "extra": {},
}

SECRET_KEYS = ("anthropic_api_key", "opendict_key", "kipris_key", "searchad_secret", "gmail_app_password")
_lock = threading.Lock()


def migrate_legacy_data():
    """예전 버전은 프로그램 폴더의 data에 저장했다. 사용자 폴더에 아직 기록이 없고 프로그램 폴더 data에
    원본이 들어 있는 기록이 있으면 한 번 복사해 온다 (이미지 캐시는 빼고, 원래 폴더는 그대로 둠)."""
    import shutil
    import sqlite3
    if os.environ.get("UPLOADER_DATA_DIR"):
        return None
    new_db, old_db = os.path.join(DATA_DIR, "inventory.db"), os.path.join(LEGACY_DATA_DIR, "inventory.db")
    if os.path.exists(new_db) or not os.path.exists(old_db):
        return None
    try:
        con = sqlite3.connect(f"file:{old_db}?mode=ro", uri=True)
        n = con.execute("SELECT (SELECT COUNT(*) FROM sources) + (SELECT COUNT(*) FROM stores)").fetchone()[0]
        con.close()
    except sqlite3.Error:
        n = 0
    if not n:
        return None
    shutil.copytree(LEGACY_DATA_DIR, DATA_DIR, dirs_exist_ok=True, ignore=shutil.ignore_patterns("imgcache", "*.tmp"))
    return LEGACY_DATA_DIR


REMOVED_KEYS = ("orders_auto_sync_minutes", "orders_auto_off_v1", "orders_initial_days", "orders_refresh_days", "refresh_new_name", "ctx_names_per_source", "phone_view", "phone_key", "price_jitter_pct", "price_jitter_min", "price_jitter_max", "use_original_name", "bait_enabled", "bait_pct",
                "bait_price_pct", "bait_ratio")


def load():
    cfg = json.loads(json.dumps(DEFAULTS))
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            saved = json.load(f)
        if "name_method" not in saved and saved.get("max_copies") == 3:
            saved["max_copies"] = 2   # 맥락 키워드 방식부터 원본당 최대 2곳 (예전 기본 3을 쓰던 설정도 바꿈)
        if "kipris_block_pending" not in saved:
            saved.pop("use_category_words", None)  # 이 버전부터 상품명에 카테고리를 쓰지 않음 (예전 설정도 끔)
        if saved.get("nv_reuse_hours") == 6 and "quota_auto_resume" not in saved:
            saved["nv_reuse_hours"] = 24   # 자동 네이버 상태 확인은 하루에 한 번이 기본 (예전 기본 6시간을 쓰던 설정도)
        if "ctx_mode_v2" not in saved:
            saved["ctx_mode"] = "instant"   # 키워드 받기 기본을 즉시로 (예전 기본 일괄은 결과가 늦게 와 헷갈림) — 설정에서 바꿈
        for k in REMOVED_KEYS:   # 없앤 기능의 예전 설정
            saved.pop(k, None)
        cfg.update(saved)
    cfg["customs_tax_type"] = customs_code(cfg.get("customs_tax_type"))
    if cfg.get("option_table_style") not in ("strong", "basic", "a", "c", "d", "e", "f", "g", "h", "i"):
        # 없앤 모양 → 가까운 모양 (예전 '원본 그대로' → 원본 모양, 예전 b → a), 모르는 값은 강조 — 옵션표는 늘 2열 표
        cfg["option_table_style"] = {"original": "basic", "b": "a"}.get(cfg.get("option_table_style"), "strong")
    return cfg


CUSTOMS_CODES = ("NOT_APPLICABLE", "INCLUDED", "EXCLUDED")


def customs_code(v):
    """관부가세 코드를 네이버 값으로 맞춘다. 오타(EXCLUED 등)·한글도 받아 준다. 모르는 값은 빈 문자열(보내지 않음)."""
    s = str(v or "").strip().upper().replace(" ", "_")
    if not s:
        return ""
    if s in CUSTOMS_CODES:
        return s
    if s.startswith("EXC") or "미포함" in s or "납부" in s:
        return "EXCLUDED"
    if s.startswith("INC") or "포함" in s:
        return "INCLUDED"
    if s.startswith("NOT") or "대상" in s:
        return "NOT_APPLICABLE"
    return ""


def save(values):
    """빈 시크릿은 기존 값을 유지한다 (화면에는 시크릿을 보내지 않으므로)."""
    with _lock:
        cfg = load()
        for k, v in values.items():
            if k not in DEFAULTS:
                continue
            if k in SECRET_KEYS and not v:
                continue
            cfg[k] = v
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, CONFIG_PATH)
        return cfg


def public(cfg):
    out = {k: v for k, v in cfg.items() if k not in SECRET_KEYS}
    for k in SECRET_KEYS:
        out["has_" + k] = bool(cfg.get(k))
    return out
