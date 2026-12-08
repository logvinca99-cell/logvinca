"""네이버 커머스API 클라이언트.

여러 스레드가 같이 쓴다. 토큰은 잠금으로 한 번만 발급하고, HTTP 세션은 스레드마다 따로 둔다.
환경변수 UPLOADER_FAKE_API=1이면 네이버에 접속하지 않는 FakeClient를 쓴다 (화면 개발·시연용).
"""

import base64
import hashlib
import json
import os
import random
import re
import threading
import time

import requests

from . import apiuse, config
from .apiuse import QuotaPaused  # noqa: F401 - naver.QuotaPaused로도 씀

API = "https://api.commerce.naver.com/external"
CATEGORY_CACHE = os.path.join(config.DATA_DIR, "category_cache.json")
CATEGORY_TTL = 7 * 86400
IMAGES_PER_CALL = 10
# 맞춤 상품에서 직접 올린 그림 (업스타 안에서만 쓰는 주소 — 내려받을 때 데이터 폴더 custom_img에서 읽음)
LOCAL_IMG = "http://upstar.local/custom/"


def _local_image(url):
    import os as _os
    name = _os.path.basename(str(url)[len(LOCAL_IMG):].split("?")[0])
    p = _os.path.join(config.DATA_DIR, "custom_img", name)
    if not name or not _os.path.exists(p):
        raise ApiError(f"직접 올린 그림 파일이 없습니다: {name}")
    with open(p, "rb") as f:
        return f.read(), ""



def set_images(origin, images):
    """네이버 원상품(originProduct)의 대표·추가 이미지를 통째로 바꿈 (추가 이미지가 없으면 비움)."""
    im = origin.setdefault("images", {})
    im["representativeImage"] = {"url": images["representativeImage"]["url"]}
    opt = [{"url": x["url"]} for x in images.get("optionalImages") or []]
    if opt:
        im["optionalImages"] = opt
    else:
        im.pop("optionalImages", None)


def apply_info(origin, info):
    """네이버 원상품(originProduct)에 브랜드·제조사·모델명을 넣기: 쇼핑 검색 정보 + 상품정보제공고시(어느 종류든 그 안의 모델명·제조사 칸).
    info: {model, brand, maker}"""
    da = origin.setdefault("detailAttribute", {})
    ns = da.setdefault("naverShoppingSearchInfo", {})
    for k, v in (("modelName", info.get("model")), ("brandName", info.get("brand")), ("manufacturerName", info.get("maker"))):
        if v:
            ns[k] = v
        else:
            ns.pop(k, None)
    notice = da.get("productInfoProvidedNotice") or {}
    for v in notice.values():
        if isinstance(v, dict):
            if "modelName" in v and info.get("model"):
                v["modelName"] = info["model"]
            if "manufacturer" in v and info.get("maker"):
                v["manufacturer"] = info["maker"]

class ApiError(Exception):
    pass


def explain_error(r):
    try:
        j = r.json()
    except ValueError:
        return f"{r.status_code}: {r.text[:300]}"
    bad = [f"{x.get('name')}: {x.get('message')}" for x in j.get("invalidInputs") or []]
    msg = f"{r.status_code} {j.get('code', '')} {j.get('message', '')}".strip()
    if "QUOTA_LIMIT" in str(j.get("code", "")):
        msg += (" → 이 스토어 API 애플리케이션의 시간당 요청 한도를 다 썼습니다. 1시간쯤 뒤 다시 하세요 (네이버 상태 확인·등록이 몰리면 생김)."
                " 네이버가 앱을 시간당 몇 회로 묶은 경우(gncp-gw-quota-period: HOURS)는 다시 해도 안 풀립니다 — 스토어 카드 안내 확인")
    return msg + (" / " + " / ".join(bad) if bad else "")


def _retry_unit_price(r, body):
    """네이버가 '가격표시제 대상 품목 — 단위가격 사용여부를 선택'으로 거절했으면 body를 '사용 안 함'으로 고치고 True.
    그 카테고리는 기억해 두고 다음부터 처음부터 넣는다."""
    if r.status_code != 400 or "unitPriceYn" not in (r.text or ""):
        return False
    from . import convert
    if not convert.set_no_unit_price(body):
        return False
    convert.remember_unit_price((body.get("originProduct") or {}).get("leafCategoryId"))
    return True


def _guess_mime(url, content_type):
    if content_type and content_type.startswith("image/"):
        ct = content_type.split(";")[0].strip()
        ext = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/bmp": "bmp"}.get(ct)
        if ext:
            return ext, ct
    m = re.search(r"\.(jpe?g|png|gif|bmp)(?:\?|$)", url, re.I)
    ext = (m.group(1).lower() if m else "jpg").replace("jpeg", "jpg")
    return ext, "image/jpeg" if ext == "jpg" else f"image/{ext}"


def _load_category_cache():
    if os.path.exists(CATEGORY_CACHE) and time.time() - os.path.getmtime(CATEGORY_CACHE) < CATEGORY_TTL:
        with open(CATEGORY_CACHE, encoding="utf-8") as f:
            return json.load(f)
    return None


def _save_category_cache(table):
    os.makedirs(config.DATA_DIR, exist_ok=True)
    with open(CATEGORY_CACHE, "w", encoding="utf-8") as f:
        json.dump(table, f, ensure_ascii=False)


def category_cache_time():
    return os.path.getmtime(CATEGORY_CACHE) if os.path.exists(CATEGORY_CACHE) else None


def cached_categories():
    """API 호출 없이 저장된 카테고리 목록만 돌려준다 (없으면 None). 오래된 목록이어도 돌려준다."""
    if not os.path.exists(CATEGORY_CACHE):
        return None
    with open(CATEGORY_CACHE, encoding="utf-8") as f:
        return json.load(f)


def kst_iso(ts):
    """네이버 API용 시각 (한국 시간, 예: 2026-10-17T09:00:00.000+09:00)"""
    import datetime
    kst = datetime.timezone(datetime.timedelta(hours=9))
    return datetime.datetime.fromtimestamp(ts, kst).strftime("%Y-%m-%dT%H:%M:%S.000+09:00")


def parse_time(v):
    if not v:
        return None
    import datetime
    try:
        return datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


# ───────────────────────── 연결 확인: 상품 목록(products/search)을 판매 상태·전시 상태별로 세기
# 응답 모양: contents[] = 원상품 하나씩 {originProductNo, channelProducts: [{channelServiceType(STOREFARM 스마트스토어 · WINDOW 쇼핑윈도 …),
#   statusType(SALE·SUSPENSION·OUTOFSTOCK·WAIT·PROHIBITION·UNADMISSION·REJECTION·CLOSE·DELETE), channelProductDisplayStatusType(ON·SUSPENSION·WAIT), …}]}
# 원상품 하나에 채널상품이 여럿(스마트스토어 + 쇼핑윈도 등)일 수 있음 → 상품 한도는 스마트스토어 상품 수라 스마트스토어(STOREFARM) 채널의 상태만 씀.
SMARTSTORE_CHANNELS = ("STOREFARM", "SMARTSTORE")
DISPLAY_FIELDS = ("channelProductDisplayStatusType", "displayStatusType", "channelProductDisplayStatus", "displayStatus",
                  "productDisplayStatusType", "exposureStatusType")


def main_channel(it):
    """원상품의 스마트스토어 채널상품 (없으면 첫 채널상품, 그것도 없으면 {})."""
    chs = [c for c in (it.get("channelProducts") or []) if isinstance(c, dict)]
    return next((c for c in chs if str(c.get("channelServiceType") or "").upper() in SMARTSTORE_CHANNELS), None) or (chs[0] if chs else {})


def product_state(it):
    """원상품 하나 → (번호, 판매 상태, 전시 상태 또는 None, 전시 상태를 찾은 항목 이름)."""
    ch = main_channel(it)
    op = it.get("originProduct") if isinstance(it.get("originProduct"), dict) else {}
    st = str(ch.get("statusType") or op.get("statusType") or it.get("statusType") or "UNKNOWN").upper()
    disp, field = None, ""
    for src in (ch, it, op):
        for f in DISPLAY_FIELDS:
            if src.get(f):
                disp, field = str(src[f]).upper(), f
                break
        if disp:
            break
    no = str(it.get("originProductNo") or ch.get("originProductNo") or op.get("originProductNo") or "")
    return no, st, disp, field


class StatusCounter:
    """상품 목록을 한 개씩 넣으면 판매 상태별·전시 상태별로 센다. 같은 원상품번호는 한 번만 셈
    (목록을 몇십 쪽 받는 동안 상품이 올라가거나 고쳐지면 순서가 밀려 같은 상품이 다음 쪽에 또 나올 수 있음)."""

    def __init__(self):
        self.items = {}       # 원상품번호 → (판매 상태, 전시 상태)
        self.rows = self.dup = self.multi = self.multi_diff = 0
        self.field, self.keys = "", None

    def add(self, it):
        self.rows += 1
        no, st, disp, field = product_state(it)
        key = no or f"_row{self.rows}"
        chs = [c for c in (it.get("channelProducts") or []) if isinstance(c, dict)]
        if len(chs) > 1 and key not in self.items:
            self.multi += 1
            self.multi_diff += len({str(c.get("statusType") or "") for c in chs}) > 1
        if field:
            self.field = self.field or field
        elif self.keys is None:   # 전시 상태 항목을 못 찾음 → 어떤 항목이 오는지 남겨 둠 (원인 찾기용)
            self.keys = sorted(main_channel(it).keys())[:60]
        if key in self.items:
            self.dup += 1
        self.items[key] = (st, disp)

    def result(self, exclude=()):
        """{SALE: n, SUSPENSION: n, …, _total, _disp_ON, _disp_SUSPENSION, _sale_disp_SUSPENSION(고구마), _disp_field, …}.
        exclude: 세지 않을 원상품번호 (확인 도중 업스타가 올린 것 — '그 뒤 올린 수'로 따로 셈)."""
        out = {}
        skipped = 0
        for no, (st, disp) in self.items.items():
            if no in exclude:
                skipped += 1
                continue
            out[st] = out.get(st, 0) + 1
            if disp:   # 전시 상태: ON 전시 중 · SUSPENSION 전시중지(고구마) · WAIT 전시 대기
                out["_disp_" + disp] = out.get("_disp_" + disp, 0) + 1
                if st == "SALE" and disp == "SUSPENSION":   # 판매 중 가운데 전시중지 = 고구마 (판매 중 수에 이미 들어 있음)
                    out["_sale_disp_SUSPENSION"] = out.get("_sale_disp_SUSPENSION", 0) + 1
        out["_total"] = len(self.items) - skipped
        out["_rows"] = self.rows
        out["_dup"] = self.dup
        out["_multi"] = self.multi
        out["_multi_diff"] = self.multi_diff
        out["_disp_field"] = self.field   # 비어 있으면 네이버 응답에 전시 상태가 없었음 → 고구마 자동 인식 안 됨
        if self.field:
            out.setdefault("_sale_disp_SUSPENSION", 0)
        elif self.keys is not None:
            out["_keys"] = self.keys
        if skipped:
            out["_new_during"] = skipped
        return out


class ImageCache:
    """내려받은 이미지를 디스크에 보관한다. 같은 이미지를 여러 스토어에 올릴 때 다시 받지 않는다.
    용량이 max_gb를 넘으면 오래된 것부터 지운다."""

    def __init__(self, max_gb):
        self.dir = os.path.join(config.DATA_DIR, "imgcache")
        self.max_bytes = int(float(max_gb or 0) * 1024 ** 3)
        self.lock = threading.Lock()
        self.size = None
        self.writes = 0

    def _path(self, url):
        h = hashlib.sha1(url.encode()).hexdigest()
        return os.path.join(self.dir, h[:2], h)

    def get(self, url):
        if not self.max_bytes:
            return None
        p = self._path(url)
        try:
            with open(p + ".type", encoding="utf-8") as f:
                ctype = f.read()
            with open(p, "rb") as f:
                data = f.read()
            os.utime(p)
            return data, ctype
        except OSError:
            return None

    def put(self, url, data, ctype):
        if not self.max_bytes:
            return
        p = self._path(url)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        with open(p + ".type", "w", encoding="utf-8") as f:
            f.write(ctype or "")
        with self.lock:
            if self.size is not None:
                self.size += len(data)
            self.writes += 1
            if self.writes % 200 == 0:
                self._trim()

    def _trim(self):
        files = []
        for root, _, names in os.walk(self.dir):
            for n in names:
                if not n.endswith(".type"):
                    fp = os.path.join(root, n)
                    try:
                        st = os.stat(fp)
                        files.append((st.st_mtime, st.st_size, fp))
                    except OSError:
                        pass
        self.size = sum(f[1] for f in files)
        if self.size <= self.max_bytes:
            return
        files.sort()
        for _, sz, fp in files:
            if self.size <= self.max_bytes * 0.8:
                break
            for x in (fp, fp + ".type"):
                try:
                    os.remove(x)
                except OSError:
                    pass
            self.size -= sz


_image_cache = None


def image_cache(cfg):
    global _image_cache
    if _image_cache is None or _image_cache.max_bytes != int(float(cfg.get("image_cache_gb") or 0) * 1024 ** 3):
        _image_cache = ImageCache(cfg.get("image_cache_gb"))
    return _image_cache


_dl_local = threading.local()


def download(url, cache=None):
    """이미지 내려받기 (디스크 캐시 먼저)."""
    if str(url).startswith(LOCAL_IMG):
        return _local_image(url)
    if cache:
        hit = cache.get(url)
        if hit:
            return hit
    if not hasattr(_dl_local, "s"):
        _dl_local.s = requests.Session()
    r = _dl_local.s.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
    if r.status_code != 200 or not r.content:
        raise ApiError(f"이미지 내려받기 실패({r.status_code}): {url}")
    ctype = r.headers.get("Content-Type", "")
    if cache:
        cache.put(url, r.content, ctype)
    return r.content, ctype


def explain(e):
    """네이버 오류를 쉬운 말로 (원문은 뒤에 짧게). 이미 쉬운 말인 업스타 메시지는 그대로."""
    raw = " ".join(str(e or "").split())
    low = raw.lower()
    if "자동 작업 멈춤" in raw or "시간당" in raw and "제한 중" in raw:
        return raw
    if "quota" in low or "요청량" in raw or re.search(r"(?<![\d.,])429(?![\d.,]|\s*시간|\s*일|\s*분|\s*개|\s*건)", raw):   # '429시간 지남' 같은 글은 한도 아님
        why = ("이 스토어 API 애플리케이션의 시간당 요청 한도를 다 씀 — 1시간쯤 뒤 같은 버튼을 다시 "
               "(스토어 카드에 '네이버가 이 앱을 시간당 n회로 제한 중'이 보이면 다시 누르지 말고 안내를 확인)")
    elif "401" in raw or "unauthorized" in low or "invalid_client" in low:
        why = "API 키(애플리케이션 ID·시크릿)가 맞지 않거나 만료됨 — 스토어 수정에서 키 확인"
    elif "403" in raw or "forbidden" in low or "scope" in low:
        why = "이 작업 권한이 없음 — 커머스API센터 애플리케이션 권한 확인"
    elif any(k in low for k in ("timed out", "timeout", "connectionerror", "max retries", "name resolution")):
        why = "네이버에 연결하지 못함 — 인터넷 연결 확인 후 다시"
    else:
        return raw
    return f"{why} (네이버: {raw[:200]})"


TOKEN_URL = f"{API}/v1/oauth2/token"
TOKEN_MARGIN = 300          # 유효 시간이 이만큼(초) 남으면 새로 받음
TOKEN_FIELDS = ("client_id", "timestamp", "client_secret_sign", "grant_type", "type")
FORM = "application/x-www-form-urlencoded"

# 앱(애플리케이션 ID)마다 토큰 하나를 이 프로그램 안 모든 작업이 같이 씀:
# 등록·상태 확인·반영·연결 확인이 각자 Client를 만들어도 새로 받지 않는다 (네이버는 앱의 토큰 발급 요청을 따로 봄).
_tokens = {}
_tokens_lock = threading.Lock()


def _token_slot(client_id):
    with _tokens_lock:
        return _tokens.setdefault(client_id, {"token": None, "until": 0.0, "lock": threading.Lock(), "issued": 0})


def token_issued_count(client_id=None):
    """이 프로그램이 켜진 뒤 실제로 네이버에 보낸 토큰 발급 요청 수 (시험·점검용)."""
    with _tokens_lock:
        if client_id is not None:
            return (_tokens.get(client_id) or {}).get("issued", 0)
        return sum(v.get("issued", 0) for v in _tokens.values())


def token_forget(client_id=None):
    """메모리의 토큰을 잊음 (시험용 — DB에 저장한 것은 그대로)."""
    with _tokens_lock:
        if client_id is None:
            _tokens.clear()
        else:
            _tokens.pop(client_id, None)


def token_cached(client_id):
    """지금 쓸 수 있는 토큰이 있으면 그 유효 시각 (메모리 → 저장한 것), 없으면 None. 토큰 값은 돌려주지 않음."""
    slot = _token_slot(client_id)
    with slot["lock"]:
        if slot["token"] and time.time() < slot["until"]:
            return slot["until"]
        got = apiuse.token_load(client_id)
        if got and got[0] and time.time() < got[1]:
            slot.update(token=got[0], until=got[1])
            return got[1]
    return None


def token_request(client_id, client_secret, ts=None):
    """네이버 [인증] 인증 토큰 발급 요청 — 표준 규격 그대로:
    POST https://api.commerce.naver.com/external/v1/oauth2/token, 쿼리 없음, Content-Type: application/x-www-form-urlencoded,
    본문에 client_id · timestamp(밀리초) · client_secret_sign(base64(bcrypt(client_id_timestamp, 시크릿))) · grant_type=client_credentials · type=SELF
    (SELF는 account_id를 보내지 않음). → requests.Request (보내기 전)"""
    import bcrypt
    from urllib.parse import urlencode
    ts = str(ts or int(time.time() * 1000))
    try:
        hashed = bcrypt.hashpw(f"{client_id}_{ts}".encode(), client_secret.encode())
    except ValueError:
        raise ApiError("애플리케이션 시크릿 형식이 올바르지 않습니다. 커머스API센터에서 복사한 값을 그대로 넣어 주세요.") from None
    body = urlencode([("client_id", client_id), ("timestamp", ts), ("client_secret_sign", base64.b64encode(hashed).decode()),
                      ("grant_type", "client_credentials"), ("type", "SELF")])
    return requests.Request("POST", TOKEN_URL, data=body, headers={"Content-Type": FORM})


def audit_token_request(prep):
    """보내기 직전 요청(PreparedRequest)이 표준 규격인지 본다 (비밀 값은 돌려주지 않음).
    → {url, has_query, content_type, body_keys, grant_type, type, has_account_id, sign_ok, ts_ok, ok, problems}"""
    from urllib.parse import parse_qsl, urlsplit
    u = urlsplit(prep.url or "")
    body = prep.body.decode() if isinstance(prep.body, bytes) else str(prep.body or "")
    pairs = parse_qsl(body, keep_blank_values=True)
    d = dict(pairs)
    ct = (prep.headers or {}).get("Content-Type", "")
    sign_ok = False
    try:
        raw = base64.b64decode(d.get("client_secret_sign", ""), validate=True)
        sign_ok = bool(re.fullmatch(rb"\$2[abxy]?\$\d\d\$[./A-Za-z0-9]{53}", raw))
    except (ValueError, TypeError):
        pass
    ts = d.get("timestamp", "")
    ts_ok = ts.isdigit() and len(ts) == 13 and abs(int(ts) / 1000 - time.time()) < 600
    out = {"url": f"{u.scheme}://{u.netloc}{u.path}", "method": prep.method, "has_query": bool(u.query), "content_type": ct,
           "body_keys": [k for k, _ in pairs], "grant_type": d.get("grant_type", ""), "type": d.get("type", ""),
           "has_account_id": "account_id" in d, "sign_ok": sign_ok, "ts_ok": ts_ok}
    problems = []
    if prep.method != "POST" or out["url"] != TOKEN_URL:
        problems.append("주소")
    if out["has_query"]:
        problems.append("쿼리")
    if ct.split(";")[0].strip().lower() != FORM:
        problems.append("Content-Type")
    if sorted(out["body_keys"]) != sorted(TOKEN_FIELDS):
        problems.append("본문 항목")
    if out["grant_type"] != "client_credentials":
        problems.append("grant_type")
    if out["type"] != "SELF" or out["has_account_id"]:
        problems.append("type·account_id")
    if not sign_ok:
        problems.append("서명")
    if not ts_ok:
        problems.append("timestamp")
    out["problems"], out["ok"] = problems, not problems
    return out


def _error_code(r):
    try:
        return str((r.json() or {}).get("code") or "")
    except ValueError:
        return ""


class Client:
    def __init__(self, client_id, client_secret, store_id=None):
        if not client_id or not client_secret:
            raise ApiError("애플리케이션 ID / 시크릿이 없습니다.")
        self.client_id, self.client_secret = client_id.strip(), client_secret.strip()
        self.store_id = store_id   # 스토어별 사용량·한도 멈춤 (apiuse)
        self._local = threading.local()

    @property
    def s(self):
        if not hasattr(self._local, "s"):
            self._local.s = requests.Session()
        return self._local.s

    # ── 토큰: 앱마다 하나 (유효 시간 − 5분까지 다시 씀). 새로 받는 때는 쓸 토큰이 없을 때와 401(GW.AUTHN) 한 번뿐

    def _token_now(self, stale=None, why=""):
        """쓸 토큰. stale을 주면(그 토큰으로 401 GW.AUTHN) 아직 그 토큰이면 버리고 한 번 새로 받음
        (여러 작업이 같은 401을 받아도 한 번만)."""
        slot = _token_slot(self.client_id)
        with slot["lock"]:
            if stale is not None and slot["token"] == stale:
                slot.update(token=None, until=0.0)
                apiuse.token_drop(self.client_id)
                why = why or "401"
            if slot["token"] and time.time() < slot["until"]:
                return slot["token"]
            got = apiuse.token_load(self.client_id)
            if got and got[0] and got[0] != stale and time.time() < got[1]:
                slot.update(token=got[0], until=got[1])
                return got[0]
            self._issue_token(slot, why or ("만료" if slot["issued"] else "처음"))
            return slot["token"]

    def _issue_token(self, slot, why="", allow_paused=False):
        apiuse.check(self.store_id, allow_paused=allow_paused)
        prep = self.s.prepare_request(token_request(self.client_id, self.client_secret))
        audit = audit_token_request(prep)
        if not audit["ok"]:   # 보험: 규격에 안 맞는 요청은 절대 보내지 않음
            raise ApiError("토큰 요청이 표준 규격과 다릅니다 (" + ", ".join(audit["problems"]) + ") — 보내지 않음")
        try:
            r = self.s.send(prep, timeout=20)
        finally:
            slot["issued"] += 1
        code = _error_code(r) if r.status_code != 200 else ""
        apiuse.record(self.store_id, "토큰", r.status_code)
        apiuse.token_log_add(self.store_id, audit, r.status_code, r.headers, code, why)
        if r.status_code == 429:
            apiuse.note_429(self.store_id, r.headers, code or "QUOTA_LIMIT", "토큰")
            u = apiuse.hit_quota(self.store_id)
            if u:
                raise apiuse.QuotaPaused(self.store_id, u)
        if r.status_code != 200:
            hint = " → 커머스API센터에 이 PC의 IP를 등록했는지 확인하세요." if "IP" in r.text else \
                " → 애플리케이션 ID/시크릿을 확인하세요."
            raise ApiError(f"토큰 발급 실패: {explain_error(r)}{hint}")
        j = r.json()
        until_ts = time.time() + int(j.get("expires_in", 10800)) - TOKEN_MARGIN
        slot.update(token=j["access_token"], until=until_ts)
        apiuse.token_save(self.client_id, j["access_token"], until_ts)

    def check_token(self):
        """[토큰 규격 점검]: 쓸 토큰이 있으면 새로 받지 않음. 없을 때만 표준 규격으로 한 번 받고 기록.
        → {"reused": bool, "issued": bool, "until": 시각, "error": ""}"""
        u = token_cached(self.client_id)
        if u:
            return {"reused": True, "issued": False, "until": u, "error": ""}
        slot = _token_slot(self.client_id)
        with slot["lock"]:
            if slot["token"] and time.time() < slot["until"]:
                return {"reused": True, "issued": False, "until": slot["until"], "error": ""}
            n0 = slot["issued"]
            try:
                self._issue_token(slot, "점검", allow_paused=True)
            except (ApiError, apiuse.QuotaPaused) as e:
                return {"reused": False, "issued": slot["issued"] > n0, "until": None, "error": str(e)}
            return {"reused": False, "issued": True, "until": slot["until"], "error": ""}

    def request(self, method, path, on_wait=None, **kw):
        """한도로 멈춘 스토어면 보내지 않고 QuotaPaused. 보낸 요청은 스토어별로 셈 (apiuse).
        시간당 한도(429 QUOTA)에 걸리면 그 스토어를 멈추고 QuotaPaused — 다음 건을 계속 보내 한도를 더 쓰지 않게.
        401(GW.AUTHN)이면 토큰을 한 번만 새로 받아 다시 보냄 (그래도 401이면 그대로 돌려줌 — 되풀이하지 않음)."""
        r, reissued = None, False
        kind = apiuse.kind_of(method, path)
        for attempt in range(6):
            apiuse.check(self.store_id)
            used = self._token_now()
            headers = {"Authorization": f"Bearer {used}"}
            r = self.s.request(method, f"{API}{path}", headers=headers, timeout=60, **kw)
            apiuse.record(self.store_id, kind, r.status_code)
            if r.status_code == 401:
                if not reissued and "GW.AUTHN" in (r.text or ""):
                    reissued = True
                    self._token_now(stale=used)
                    continue
                return r
            if r.status_code == 429:
                code = _error_code(r)
                quota = "QUOTA_LIMIT" in (r.text or "") or "gncp-gw-quota-period" in {k.lower() for k in r.headers}
                apiuse.note_429(self.store_id, r.headers, code or ("QUOTA_LIMIT" if quota else ""), "API")
                if quota and "RATE" not in code.upper():
                    u = apiuse.hit_quota(self.store_id)
                    if u:
                        raise apiuse.QuotaPaused(self.store_id, u)
                    return r   # (스토어를 모를 때) 시간당 한도 초과: 몇 초 기다려서는 안 풀림 → 바로 알림
                apiuse.pace_slow(self.store_id)   # 초당 한도로 잠시 거절 → 이 스토어 속도 낮춤 (함께 보내는 내리기)
            if r.status_code == 429 or r.status_code >= 500:
                wait = min(2 ** attempt, 30) + random.random()
                if on_wait:
                    on_wait(f"네이버가 잠시 거절함({r.status_code}), {wait:.0f}초 뒤 다시 시도")
                time.sleep(wait)
                if r.status_code == 429:
                    apiuse.pace_gate(self.store_id)   # 다시 보낼 때도 그 스토어 간격 지킴 (한꺼번에 다시 보내 또 거절되지 않게)
                continue
            return r
        return r

    # ── 기능

    def test(self):
        """연결 확인: 쓸 토큰이 있으면 그대로 (새로 받지 않음), 없을 때만 받음."""
        self._token_now()
        return True

    def category_info(self, cat_id):
        """카테고리 하나 (exceptionalCategories에 CHEMICAL_CERTIFICATION·UNIT_PRICE 등)."""
        r = self.request("GET", f"/v1/categories/{cat_id}")
        if r.status_code != 200:
            raise ApiError(f"카테고리 조회 실패: {explain_error(r)}")
        return r.json()

    def categories(self, refresh=False):
        """카테고리 전체 이름 → 번호. 7일간 data/category_cache.json에 저장."""
        if not refresh:
            cached = _load_category_cache()
            if cached:
                return cached
        r = self.request("GET", "/v1/categories", params={"last": "true"})
        if r.status_code != 200:
            raise ApiError(f"카테고리 조회 실패: {explain_error(r)}")
        table = {c["wholeCategoryName"]: str(c["id"]) for c in r.json() if c.get("last", True)}
        _save_category_cache(table)
        return table

    def store_url(self):
        """이 스마트스토어 주소 (판매자 채널 정보에서). 못 찾으면 빈 문자열, 실패해도 오류를 내지 않는다."""
        try:
            r = self.request("GET", "/v1/seller/channels")
            if r.status_code != 200:
                return ""
            return find_store_url(r.json())
        except Exception:
            return ""

    def address_books(self):
        """판매자센터 주소록 (출고지·반품지 고르기용). [{id, name, type, address}]"""
        r = self.request("GET", "/v1/seller/addressbooks-for-page", params={"page": 1, "size": 100})
        if r.status_code != 200:
            raise ApiError(f"주소록 조회 실패: {explain_error(r)}")
        return parse_address_books(r.json())

    def product_count(self):
        """이 스토어에 등록된 상품 수 (판매중·중지 등 모두)."""
        r = self.request("POST", "/v1/products/search", json={"page": 1, "size": 1})
        if r.status_code != 200:
            raise ApiError(f"상품 수 조회 실패: {explain_error(r)}")
        return int(r.json().get("totalElements", 0))

    def iter_products(self, on_wait=None, on_page=None):
        """상품 목록을 끝까지 (한 번에 500개씩). 원상품 하나씩 API가 준 그대로 돌려준다 (판매 중 상품 연결용)."""
        page, n = 1, 0
        while True:
            r = self.request("POST", "/v1/products/search", json={"page": page, "size": 500}, on_wait=on_wait)
            if r.status_code != 200:
                raise ApiError(f"상품 목록 조회 실패: {explain_error(r)}")
            j = r.json()
            items = j.get("contents") or []
            for it in items:
                n += 1
                yield it
            total = int(j.get("totalElements") or n)
            if on_page:
                on_page(n, total)
            if not items or page >= int(j.get("totalPages") or 0) or page >= 400:
                break
            page += 1

    def count_items(self, on_wait=None, on_page=None):
        """연결 확인에서 셀 상품 목록 (= 상품 목록 전체, 500개씩)."""
        return self.iter_products(on_wait=on_wait, on_page=on_page)

    def status_counts(self, on_wait=None, on_page=None, should_stop=None):
        """상품 목록을 끝까지 받아 판매 상태별로 센다 (StatusCounter.result 모양)."""
        cnt = StatusCounter()
        for it in self.count_items(on_wait=on_wait, on_page=on_page):
            cnt.add(it)
            if should_stop and should_stop():
                raise RuntimeError("중단했습니다.")
        return cnt.result()

    def upload_images(self, items, on_wait=None):
        """items: [(원본주소, 바이트, content-type)] 최대 10개 → 네이버 이미지 주소 목록.
        네이버가 받는 형식(JPG·PNG·GIF·BMP)이 아니면 JPG로 바꿔 보냄 (imgfix)."""
        from . import imgfix
        files = []
        items = [(u, *imgfix.normalize(d, c, u)) for u, d, c in items]
        for i, (url, data, ctype) in enumerate(items):
            ext, mime = _guess_mime(url, ctype)
            files.append(("imageFiles", (f"img{i}.{ext}", data, mime)))
        r = self.request("POST", "/v1/product-images/upload", files=files, on_wait=on_wait)
        if r.status_code != 200:
            raise ApiError(f"이미지 업로드 실패: {explain_error(r)}")
        return [im["url"] for im in r.json()["images"]]

    def create_product(self, body, on_wait=None):
        r = self.request("POST", "/v2/products", json=body, on_wait=on_wait)
        if _retry_unit_price(r, body):
            r = self.request("POST", "/v2/products", json=body, on_wait=on_wait)
        if r.status_code != 200 and "productCertificationInfos" in (r.text or ""):
            from . import chem   # 생활화학/살생물제 인증 대상 카테고리 → 기억해 다음부터 올리기 전에 판정
            if chem.is_chem_error(r.text):
                chem.remember((body.get("originProduct") or {}).get("leafCategoryId"), True)
        if r.status_code != 200:
            raise ApiError(f"상품 등록 실패: {explain_error(r)}")
        return r.json()

    def _get_origin(self, origin_no, on_wait=None):
        r = self.request("GET", f"/v2/products/origin-products/{origin_no}", on_wait=on_wait)
        if r.status_code != 200:
            raise ApiError(f"상품 읽기 실패: {explain_error(r)}")
        body = r.json()
        return {k: v for k, v in body.items() if k in ("originProduct", "smartstoreChannelProduct")}

    def _put(self, origin_no, body, on_wait=None):
        """원상품 다시 보내기 (가격표시제 대상이면 '단위가격 사용 안 함'으로 한 번 더)."""
        r = self.request("PUT", f"/v2/products/origin-products/{origin_no}", json=body, on_wait=on_wait)
        if _retry_unit_price(r, body):
            r = self.request("PUT", f"/v2/products/origin-products/{origin_no}", json=body, on_wait=on_wait)
        return r

    def update_price(self, origin_no, final, pct, unit=100, on_wait=None):
        """판매 중 상품의 손님 가격만 바꾸기 (지우지 않음): 지금 상품을 읽어 판매가·즉시할인(금액)만 바꿔 다시 보냄. → 새 네이버 판매가"""
        from . import convert
        body = self._get_origin(origin_no, on_wait=on_wait)
        o = body.get("originProduct") or {}
        cb0 = ((o.get("customerBenefit") or {}).get("immediateDiscountPolicy") or {}).get("discountMethod") or {}
        if str(cb0.get("unitType") or "") == "PERCENT":   # % 할인이면 옵션 추가금에서도 %가 빠지고 있었음 → 금액 할인으로 바꾸며 손님 옵션 가격 그대로
            live = convert.live_prices(body)["opts"]
            for c in (((o.get("detailAttribute") or {}).get("optionInfo") or {}).get("optionCombinations") or []):
                k = convert.option_key(c)
                if k in live:
                    c["price"] = live[k]
        shown, off, _ = convert.display_prices(final, pct, unit)
        o["salePrice"] = shown
        cb = o.setdefault("customerBenefit", {})
        if off > 0:
            cb["immediateDiscountPolicy"] = {"discountMethod": {"value": off, "unitType": "WON"}}
        else:
            cb.pop("immediateDiscountPolicy", None)
        r = self._put(origin_no, body, on_wait)
        if r.status_code != 200:
            raise ApiError(f"가격 바꾸기 실패: {explain_error(r)}")
        return shown

    def update_name(self, origin_no, name, on_wait=None):
        """판매 중 상품의 상품명만 바꾸기 (지우지 않음 → 리뷰·판매 기록 그대로)."""
        body = self._get_origin(origin_no, on_wait=on_wait)
        o = body.get("originProduct") or {}
        o["name"] = str(name)[:100]
        r = self._put(origin_no, body, on_wait)
        if r.status_code != 200:
            raise ApiError(f"상품명 바꾸기 실패: {explain_error(r)}")
        return True

    def update_detail(self, origin_no, html, on_wait=None, info=None, images=None):
        """판매 중 상품의 상세페이지(+ images를 주면 대표·추가 이미지, info를 주면 브랜드·제조사·모델명)만 바꾸기.
        지금 네이버 원상품을 읽어 그 칸만 바꿔 다시 보냄 (지우지 않음 → 상품번호·리뷰·판매 기록·상품명·가격·옵션·배송 그대로).
        images: {"representativeImage": {"url"}, "optionalImages": [{"url"}...]} — 추가 이미지는 통째로 바꿈 (없으면 비움)."""
        body = self._get_origin(origin_no, on_wait=on_wait)
        o = body.get("originProduct") or {}
        o["detailContent"] = str(html)
        if images:
            set_images(o, images)
        if info:
            apply_info(o, info)
        r = self._put(origin_no, body, on_wait)
        if r.status_code != 200:
            raise ApiError(f"상세·사진 덮어쓰기 실패: {explain_error(r)}")
        return True

    def _put_origin(self, origin_no, body, on_wait=None):
        r = self._put(origin_no, body, on_wait)
        if r.status_code != 200:
            raise ApiError(f"가격 바꾸기 실패: {explain_error(r)}")
        return True

    # ── 주문 (판매 이력)

    def update_product(self, origin_no, body, on_wait=None):
        """원상품 통째로 수정해서 다시 보내기 (맞춤 상품 — 상품번호·리뷰 그대로)."""
        r = self._put(origin_no, body, on_wait=on_wait)
        if r.status_code != 200:
            raise ApiError(f"상품 수정 실패: {explain_error(r)}")
        return True

    def delete_product(self, origin_no, on_wait=None):
        """원상품 삭제. 지웠으면 True, 이미 없던 상품(404, 스토어에서 직접 지운 것)이면 False."""
        r = self.request("DELETE", f"/v2/products/origin-products/{origin_no}", on_wait=on_wait)
        if r.status_code not in (200, 204, 404):
            raise ApiError(f"상품 삭제 실패: {explain_error(r)}")
        return r.status_code != 404


def find_store_url(data):
    """채널 정보 응답 어디에든 있는 스마트스토어 주소를 찾는다."""
    if isinstance(data, str):
        return data if "smartstore.naver.com/" in data else ""
    vals = data.values() if isinstance(data, dict) else data if isinstance(data, list) else ()
    for v in vals:
        got = find_store_url(v)
        if got:
            return got
    return ""


def parse_address_books(data):
    """주소록 응답에서 주소 목록을 꺼낸다. 응답 모양이 조금 달라도 첫 번째 주소 목록을 찾아 쓴다."""
    def find(v):
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return v
        if isinstance(v, dict):
            for x in v.values():
                got = find(x)
                if got:
                    return got
        return None
    out = []
    for a in find(data) or []:
        aid = a.get("addressBookNo") or a.get("addressId") or a.get("id")
        if not aid:
            continue
        addr = " ".join(str(a.get(k)) for k in ("baseAddress", "roadNameAddress", "address", "detailAddress") if a.get(k))
        out.append({"id": int(aid), "name": a.get("name") or a.get("addressName") or "",
                    "type": a.get("addressType") or a.get("type") or "", "address": addr,
                    "overseas": bool(a.get("overseas") or a.get("isOverseas") or a.get("overseasAddress"))})
    return out


def fake_products(n, seed=None, mix=None):
    """시연: 상품 목록(products/search contents 모양) n개. mix = {상태: 비율}. 일부는 스마트스토어 + 쇼핑윈도 두 채널
    (쇼핑윈도 채널은 판매 중으로 남아 있고 스마트스토어 채널만 판매중지인 상품도 섞음), 판매 중 일부는 전시중지(고구마)."""
    rnd = random.Random(seed)
    mix = mix or {"SALE": 0.78, "SUSPENSION": 0.1, "OUTOFSTOCK": 0.06, "WAIT": 0.02, "PROHIBITION": 0.02, "UNADMISSION": 0.01, "CLOSE": 0.01}
    keys, weights = list(mix), list(mix.values())
    out = []
    for i in range(n):
        st = rnd.choices(keys, weights)[0]
        disp = "SUSPENSION" if st == "SALE" and rnd.random() < 0.12 else ("ON" if st == "SALE" else rnd.choice(("ON", "SUSPENSION")))
        no = 7000000000 + rnd.randint(0, 10**8) * 10 + i % 10
        chs = [{"channelServiceType": "STOREFARM", "originProductNo": no, "channelProductNo": no + 1, "statusType": st,
                "channelProductDisplayStatusType": disp}]
        if rnd.random() < 0.2:   # 쇼핑윈도 채널도 있는 상품 (그쪽 상태는 판매 중·전시 중으로 남아 있음)
            chs.insert(0, {"channelServiceType": "WINDOW", "originProductNo": no, "channelProductNo": no + 2, "statusType": "SALE",
                           "channelProductDisplayStatusType": "ON"})
        out.append({"originProductNo": no, "channelProducts": chs})
    return out


class FakeClient:
    """네이버에 접속하지 않고 그럴듯한 지연과 가끔의 실패를 흉내 낸다. 이미지 내려받기도 흉내 낸다."""

    fake = True
    _sent = {}
    burst_429 = 0
    _seq = 0
    _bodies = {}
    _class_lock = threading.Lock()

    _hourly = {}   # 시연: (스토어, 시간대) → 보낸 요청 수 (UPLOADER_FAKE_HOURLY)
    _FAKE_SALT = "$2a$04$abcdefghijklmnopqrstuu"

    def __init__(self, store=None, *_):
        self._n = 0
        self._lock = threading.Lock()
        store = store or {}
        self.store_id = store.get("id")
        self.client_id = (store.get("client_id") or "").strip() or f"fake-app-{self.store_id}"
        sec = (store.get("client_secret") or "").strip()
        self.client_secret = sec if re.fullmatch(r"\$2[abxy]?\$\d\d\$[./A-Za-z0-9]{22}", sec) else self._FAKE_SALT

    # 토큰: 진짜와 같은 '앱마다 하나' 캐시·점검을 그대로 씀 (보내는 것만 흉내)
    _token_now = Client._token_now
    check_token = Client.check_token

    @staticmethod
    def _hourly_limit(store_id):
        """시연: 환경 변수 UPLOADER_FAKE_HOURLY='16:1,6:1' (스토어 번호:시간당 회수) — 그 수를 넘으면
        네이버가 앱을 시간 단위로 묶은 것처럼 429 GW.QUOTA_LIMIT + gncp-gw-quota-period: HOURS."""
        for part in os.environ.get("UPLOADER_FAKE_HOURLY", "").split(","):
            k, _, v = part.partition(":")
            if k.strip() and str(store_id) == k.strip():
                try:
                    return max(0, int(v or 1))
                except ValueError:
                    return 1
        return None

    def _hourly_gate(self, kind):
        lim = self._hourly_limit(self.store_id)
        if lim is None:
            return None
        key = (self.store_id, int(time.time() // 3600))
        with FakeClient._class_lock:
            n = FakeClient._hourly.get(key, 0)
            FakeClient._hourly[key] = n + 1
        if n < lim:
            return None
        return {"gncp-gw-quota-period": "HOURS", "gncp-gw-quota-limit": str(lim), "gncp-gw-quota-remaining": "0",
                "gncp-gw-quota-reset": str(int(time.time() // 3600 + 1) * 3600)}

    def _issue_token(self, slot, why="", allow_paused=False):
        """시연: 진짜 토큰 요청을 그대로 만들어 규격을 본 뒤(보내지는 않음) 기록."""
        apiuse.check(self.store_id, allow_paused=allow_paused)
        prep = requests.Session().prepare_request(token_request(self.client_id, self.client_secret))
        audit = audit_token_request(prep)
        if not audit["ok"]:
            raise ApiError("토큰 요청이 표준 규격과 다릅니다 (" + ", ".join(audit["problems"]) + ") — 보내지 않음")
        slot["issued"] += 1
        hdr = self._hourly_gate("토큰")
        if hdr:
            apiuse.record(self.store_id, "토큰", 429)
            apiuse.token_log_add(self.store_id, audit, 429, hdr, "GW.QUOTA_LIMIT", why)
            apiuse.note_429(self.store_id, hdr, "GW.QUOTA_LIMIT", "토큰")
            raise apiuse.QuotaPaused(self.store_id, apiuse.hit_quota(self.store_id))
        apiuse.record(self.store_id, "토큰", 200)
        apiuse.token_log_add(self.store_id, audit, 200, {}, "", why)
        until_ts = time.time() + 10800 - TOKEN_MARGIN
        tok = "fake-" + hashlib.sha1(f"{self.client_id}{time.time()}".encode()).hexdigest()
        slot.update(token=tok, until=until_ts)
        apiuse.token_save(self.client_id, tok, until_ts)

    def _call(self, kind):
        """시연: 진짜 요청처럼 한도 멈춤 확인·토큰(앱마다 하나)·사용량 세기. 기록 폴더 fake_quota.json {스토어 번호: 남은 요청 수}가 있으면
        그 수를 다 쓴 다음 요청에서 한도(429 QUOTA)를 흉내 낸다 (시험용)."""
        apiuse.check(self.store_id)
        self._token_now()
        hdr = self._hourly_gate(kind)
        if hdr:
            apiuse.record(self.store_id, kind, 429)
            apiuse.note_429(self.store_id, hdr, "GW.QUOTA_LIMIT", "API")
            raise apiuse.QuotaPaused(self.store_id, apiuse.hit_quota(self.store_id))
        p = os.path.join(config.DATA_DIR, "fake_quota.json")
        if os.path.exists(p):
            with FakeClient._class_lock:
                try:
                    with open(p, encoding="utf-8") as f:
                        q = json.load(f)
                except ValueError:
                    q = {}
                k = str(self.store_id)
                if k in q:
                    left = int(q[k])
                    if left <= 0:
                        q.pop(k)
                    else:
                        q[k] = left - 1
                    with open(p, "w", encoding="utf-8") as f:
                        json.dump(q, f)
                    if left <= 0:
                        apiuse.record(self.store_id, kind, 429)
                        raise apiuse.QuotaPaused(self.store_id, apiuse.hit_quota(self.store_id))
        self._burst(kind)
        apiuse.record(self.store_id, kind, 200)

    def _burst(self, kind):
        """시연: 기록 폴더 fake_rps.json {스토어 번호: 초당 최대 요청 수}가 있으면 그보다 빨리 보낸 요청은
        진짜처럼 '잠시 거절(429)' → 속도 낮추고 1~2초 뒤 다시 (시험용)."""
        p = os.path.join(config.DATA_DIR, "fake_rps.json")
        if not os.path.exists(p):
            return
        try:
            with open(p, encoding="utf-8") as f:
                lim = float(json.load(f).get(str(self.store_id)) or 0)
        except (ValueError, OSError):
            return
        if lim <= 0:
            return
        for attempt in range(6):
            now = time.time()
            with FakeClient._class_lock:
                ts = [t for t in FakeClient._sent.get(self.store_id, []) if now - t < 1.0]
                over = len(ts) >= lim
                if not over:
                    ts.append(now)
                FakeClient._sent[self.store_id] = ts
            if not over:
                return
            apiuse.record(self.store_id, kind, 429)
            FakeClient.burst_429 += 1
            apiuse.pace_slow(self.store_id)
            time.sleep(min(2 ** attempt, 30) * 0.5 + random.random() * 0.5)
            apiuse.pace_gate(self.store_id)

    def iter_products(self, on_wait=None, on_page=None):
        """시연: 기록 폴더의 fake_store_products.json {스토어 번호: [상품 …]} (API 모양 그대로)."""
        from . import config
        self._call("상품 목록")
        p = os.path.join(config.DATA_DIR, "fake_store_products.json")
        items = []
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                items = json.load(f).get(str(self.store_id), [])
        for i, it in enumerate(items, 1):
            yield it
            if on_page and (i % 500 == 0 or i == len(items)):
                on_page(i, len(items))

    def test(self):
        apiuse.check(self.store_id)
        self._token_now()
        return True

    def categories(self, refresh=False):
        return _load_category_cache() or {}

    def category_info(self, cat_id):
        time.sleep(random.uniform(0.02, 0.08))
        name = {v: k for k, v in (_load_category_cache() or {}).items()}.get(str(cat_id), "")
        chem = bool(re.search(r"세제|세정|방향|탈취|살충|소독|코팅|접착|양초|캔들|제습|커튼", name))   # 시연: 이런 이름이면 대상
        return {"id": cat_id, "wholeCategoryName": name, "exceptionalCategories": ["CHEMICAL_CERTIFICATION"] if chem else []}

    def store_url(self):
        return ""

    def address_books(self):
        return parse_address_books({"addressBooks": [
            {"addressBookNo": 100001, "name": "국내 사무실", "addressType": "RELEASE", "baseAddress": "서울시 중구 세종대로 1"},
            {"addressBookNo": 100002, "name": "중국 창고", "addressType": "RELEASE", "baseAddress": "广东省 广州市 白云区 1号", "overseas": True},
            {"addressBookNo": 100003, "name": "반품 센터", "addressType": "REFUND_OR_EXCHANGE", "baseAddress": "경기도 김포시 1"}]})

    def product_count(self):
        self._call("상품 목록")
        return random.randint(0, 300)

    def count_items(self, on_wait=None, on_page=None):
        """시연 연결 확인용 상품 목록: 기록 폴더 fake_store_products.json에 이 스토어가 있으면 그것(API 모양 그대로), 없으면 그럴듯하게 만듦
        (스마트스토어 + 쇼핑윈도 두 채널인 상품·판매중지·품절·판매금지·전시중지 섞임). 100개씩 조금 기다리며 진행을 알림."""
        from . import config
        self._call("상품 목록")
        p = os.path.join(config.DATA_DIR, "fake_store_products.json")
        items = None
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                items = json.load(f).get(str(self.store_id))
        if items is None:
            items = fake_products(random.randint(0, 250), seed=None)
        step = 100
        for i in range(0, max(len(items), 1), step):
            time.sleep(float(os.environ.get("UPLOADER_FAKE_PAGE_DELAY", "0.15")))
            for it in items[i:i + step]:
                yield it
            if on_page:
                on_page(min(i + step, len(items)), len(items))

    def status_counts(self, on_wait=None, on_page=None, should_stop=None):
        cnt = StatusCounter()
        for it in self.count_items(on_wait=on_wait, on_page=on_page):
            cnt.add(it)
            if should_stop and should_stop():
                raise RuntimeError("중단했습니다.")
        return cnt.result()

    def delete_product(self, origin_no, on_wait=None):
        """시연: 환경 변수 UPLOADER_FAKE_MISSING(원상품번호 쉼표 목록)에 있으면 네이버에 없는 번호(404)처럼 False."""
        self._call("지우기")
        time.sleep(random.uniform(0.2, 0.5))
        missing = {x.strip() for x in os.environ.get("UPLOADER_FAKE_MISSING", "").split(",") if x.strip()}
        return str(origin_no) not in missing

    def upload_images(self, items, on_wait=None):
        """시연: 진짜처럼 네이버가 받는 형식(JPG·PNG·GIF·BMP)만 받음 — 업스타가 먼저 맞춰 보냄."""
        from . import imgfix
        self._call("이미지")
        items = [(u, *imgfix.normalize(d, c, u)) for u, d, c in items]
        for i, (u, d, c) in enumerate(items):
            if imgfix.sniff(d) not in imgfix.OK_FORMATS:
                raise ApiError(f"이미지 업로드 실패: 400 BAD_REQUEST 이미지 업로드중 오류가 발생하였습니다. / imageFiles[{i}]: 올바른 이미지 파일이 아닙니다.")
        time.sleep(random.uniform(0.3, 0.8))
        return [f"https://shop-phinf.pstatic.net/fake/{abs(hash(u)) % 10**9}.jpg" for u, _, _ in items]

    def create_product(self, body, on_wait=None):
        self._call("등록")
        time.sleep(random.uniform(0.4, 1.0))
        op = body.get("originProduct") or {}
        if self.category_info(op.get("leafCategoryId"))["exceptionalCategories"] and not (
                (op.get("detailAttribute") or {}).get("certificationTargetExcludeContent") or {}).get("chemicalCertifiedProductExclusionYn"):
            from . import chem
            chem.remember(op.get("leafCategoryId"), True)
            raise ApiError("상품 등록 실패: 400 BAD_REQUEST 입력한 데이터가 유효하지 않습니다. / originProduct.detailAttribute."
                           "productCertificationInfos: 생활화학/살생물제 인증대상 인증 종류를 선택하셔야 합니다.")
        if random.random() < 0.08:
            raise ApiError("상품 등록 실패: 400 BAD_REQUEST 입력값이 올바르지 않습니다. / "
                           "originProduct.detailAttribute.optionInfo: 옵션가는 판매가의 -50%~+50% 범위여야 합니다")
        with FakeClient._class_lock:
            # 실제 네이버처럼 모든 스토어에서 겹치지 않는 번호
            FakeClient._seq = max(FakeClient._seq + 1, int(time.time() * 1000) % 10**9)
            n = FakeClient._seq
            FakeClient._bodies[str(9000000000 + n)] = body   # 시연: 올린 내용을 기억 (_get_origin·시험용)
        return {"originProductNo": 9000000000 + n, "smartstoreChannelProductNo": 8000000000 + n}

    def update_product(self, origin_no, body, on_wait=None):
        """시연: 원상품 통째로 수정 (올린 내용을 바꿔 기억)."""
        self._call("반영")
        time.sleep(random.uniform(0.1, 0.3))
        with FakeClient._class_lock:
            FakeClient._bodies[str(origin_no)] = body
        return True

    def update_price(self, origin_no, final, pct, unit=100, on_wait=None):
        """시연: 가격만 바꾸기 (가끔 실패)."""
        from . import convert
        self._call("반영")   # 읽기
        self._call("반영")   # 고치기
        time.sleep(random.uniform(0.05, 0.2))
        if random.random() < 0.03:
            raise ApiError("가격 바꾸기 실패: 500 시연용 실패")
        return convert.display_prices(final, pct, unit)[0]

    _details = {}   # 시연: 상세를 바꾼 상품 {상품번호: 상세 HTML}
    _infos = {}     # 시연: 상품 정보를 바꾼 상품 {상품번호: {model, brand, maker}}

    _images = {}    # 시연: 사진을 바꾼 상품 {상품번호: {rep, opt}}

    def update_detail(self, origin_no, html, on_wait=None, info=None, images=None):
        """시연: 상세(+대표·추가 이미지, +브랜드·제조사·모델명)만 바꾸기 (가끔 실패, UPLOADER_FAKE_DETAIL_FAIL=1이면 늘 실패).
        바꾼 상세는 데이터 폴더 fake_details.json, 사진은 fake_images.json, 상품 정보는 fake_infos.json에도 남김."""
        self._call("반영")   # 읽기
        self._call("반영")   # 고치기
        time.sleep(random.uniform(0.05, 0.2))
        if os.environ.get("UPLOADER_FAKE_DETAIL_FAIL") == "1" or random.random() < 0.03:
            raise ApiError("상세·사진 덮어쓰기 실패: 500 시연용 실패")
        FakeClient._details[str(origin_no)] = str(html)
        b = FakeClient._bodies.get(str(origin_no))
        if b:
            (b.get("originProduct") or {})["detailContent"] = str(html)
        if images:
            FakeClient._images[str(origin_no)] = {"rep": images["representativeImage"]["url"],
                                                  "opt": [x["url"] for x in images.get("optionalImages") or []]}
            if b:
                set_images(b.get("originProduct") or {}, images)
            try:
                from . import config
                with open(os.path.join(config.DATA_DIR, "fake_images.json"), "w", encoding="utf-8") as f:
                    json.dump(FakeClient._images, f, ensure_ascii=False)
            except Exception:  # noqa: BLE001 - 시연 기록만
                pass
        if info:
            FakeClient._infos[str(origin_no)] = dict(info)
            b = FakeClient._bodies.get(str(origin_no))
            if b:
                apply_info(b.get("originProduct") or {}, info)
            try:
                from . import config
                with open(os.path.join(config.DATA_DIR, "fake_infos.json"), "w", encoding="utf-8") as f:
                    json.dump(FakeClient._infos, f, ensure_ascii=False)
            except Exception:  # noqa: BLE001 - 시연 기록만
                pass
        try:
            from . import config
            p = os.path.join(config.DATA_DIR, "fake_details.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(FakeClient._details, f, ensure_ascii=False)
        except Exception:  # noqa: BLE001 - 시연 기록만
            pass
        return True

    def update_name(self, origin_no, name, on_wait=None):
        """시연: 상품명만 바꾸기 (가끔 실패)."""
        self._call("반영")   # 읽기
        self._call("반영")   # 고치기
        time.sleep(random.uniform(0.05, 0.2))
        if random.random() < 0.03:
            raise ApiError("상품명 바꾸기 실패: 500 시연용 실패")
        return True

    def _get_origin(self, origin_no, on_wait=None):
        """시연: fake_store_products.json 상품의 '_origin'(네이버 원상품 모양), 없으면 이번에 올린 내용, 없으면 목록 값으로 만든 것."""
        for it in self.iter_products():
            if str(it.get("originProductNo")) == str(origin_no):
                if it.get("_origin"):
                    return it["_origin"]
                ch = (it.get("channelProducts") or [{}])[0]
                sale, final = int(ch.get("salePrice") or 0), int(ch.get("discountedPrice") or 0)
                o = {"salePrice": sale}
                if 0 < final < sale:
                    o["customerBenefit"] = {"immediateDiscountPolicy": {"discountMethod": {"value": sale - final, "unitType": "WON"}}}
                return {"originProduct": o}
        if str(origin_no) in FakeClient._bodies:
            return FakeClient._bodies[str(origin_no)]
        raise ApiError("상품 읽기 실패: 404 NOT_FOUND 상품이 존재하지 않습니다.")


def make_client(store):
    """store: db.store(..., with_secret=True)"""
    if os.environ.get("UPLOADER_FAKE_API") == "1":
        return FakeClient(store)
    if not store.get("client_id") or not store.get("client_secret"):
        raise ApiError(f"'{store.get('name')}' 스토어의 API 키가 없습니다. 스토어 화면에서 넣어 주세요.")
    return Client(store["client_id"], store["client_secret"], store.get("id"))


_FAKE_JPG = None


def fake_download(url, cache=None):
    """시연: 이 PC 안 시험 서버(127.0.0.1) 주소는 진짜로 받고, 나머지는 작은 회색 JPG."""
    global _FAKE_JPG
    if str(url).startswith(LOCAL_IMG):
        return _local_image(url)
    if str(url).startswith(("http://127.0.0.1", "http://localhost")):
        return download(url, cache)
    time.sleep(random.uniform(0.05, 0.2))
    if _FAKE_JPG is None:
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (60, 60), (201, 206, 214)).save(buf, "JPEG", quality=80)
        _FAKE_JPG = buf.getvalue()
    return _FAKE_JPG, "image/jpeg"


def downloader():
    return fake_download if os.environ.get("UPLOADER_FAKE_API") == "1" else download
