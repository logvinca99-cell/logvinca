"""상품 반복 등록기(군고구마기계 방식) - 핵심 기능.

같은 상품을 상품명·가격만 바꿔 네이버 커머스API로 스마트스토어에 차례로 등록한다.
서버·계정·유료 AI 없이 내 PC에서 바로 네이버 커머스API를 부른다.

- 상품명 만들기: 기본 단어 순서 섞기 + 추가 키워드 골고루 넣기, 한 번 쓴 이름은 다시 안 씀
- 가격 만들기: 범위 안 무작위, 평균은 목표 평균에 맞춤, 10/50/100원 단위
- 스토어 여러 곳에 고르게 나눠 등록, 스토어당 하루 최대 개수
- 작업은 상품 하나 끝날 때마다 파일에 저장 → 프로그램을 껐다 켜도 이어서 등록
- 이미지는 작업당 스토어별로 한 번만 올리고 모든 상품이 같이 씀
- 무료 추천: 네이버 쇼핑 검색 API(무료, 하루 25,000회)로 카테고리·추가 키워드 추천
"""

import base64
import copy
import csv
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from datetime import datetime

try:
    import bcrypt
    import requests
except ImportError:  # 처음 실행이면 필요한 도구를 자동 설치
    print("필요한 도구(bcrypt, requests)를 설치합니다...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "bcrypt", "requests"])
    import bcrypt
    import requests

SETTINGS_FILE = "goguma_settings.json"
TEMPLATE_FILE = "goguma_template.json"
USED_NAMES_FILE = "goguma_used_names.txt"
DAILY_FILE = "goguma_daily.json"
JOBS_DIR = "goguma_jobs"

API_BASE = "https://api.commerce.naver.com/external"
NAME_MAX = 100          # 네이버 상품명 최대 길이
MAX_PER_STORE = 1000    # 한 작업에서 스토어 한 곳에 올릴 수 있는 최대 개수
SPEEDS = {"빠르게": (3, 3), "보통": (5, 15), "천천히": (30, 120)}

ST_WAIT, ST_OK, ST_FAIL, ST_UNKNOWN = "대기", "등록됨", "실패", "확인 필요"


# ───────────────────────── 파일 ─────────────────────────

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return copy.deepcopy(default)


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)  # 저장 중 꺼져도 파일이 깨지지 않게


def load_settings():
    return load_json(SETTINGS_FILE, {"stores": [], "search_api": {}, "presets": {}, "last": {}})


def save_settings(data):
    save_json(SETTINGS_FILE, data)


# ───────────────────────── 상품명 ─────────────────────────

def split_words(text):
    """쉼표·줄바꿈·공백으로 단어를 나눈다(중복 제거, 순서 유지)."""
    out = []
    for w in re.split(r"[,\n\s]+", text or ""):
        w = w.strip()
        if w and w not in out:
            out.append(w)
    return out


def name_key(name, mode="exact"):
    """중복 판단 기준. exact: 글자 그대로 / wordset: 단어 구성이 같으면 같은 이름으로 본다."""
    words = name.split()
    return " ".join(sorted(words)) if mode == "wordset" else " ".join(words)


class UsedNames:
    """한 번 등록한 상품명을 기억한다(파일 한 줄에 하나)."""

    def __init__(self, path=USED_NAMES_FILE):
        self.path = path
        self.lock = threading.Lock()
        self.names = set()
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.names = {line.strip() for line in f if line.strip()}

    def keys(self, mode):
        return {name_key(n, mode) for n in self.names}

    def add(self, name):
        with self.lock:
            if name in self.names:
                return
            self.names.add(name)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(name + "\n")


def generate_names(base, keywords, count, prefix="", suffix="", used_keys=(),
                   picks=(1, 3), mode="exact", rng=None, max_len=NAME_MAX):
    """서로 다른 상품명 count개를 만든다. 더 만들 수 없으면 만든 만큼만 돌려준다.

    base: 모든 이름에 들어가는 기본 단어(순서만 섞음)
    keywords: 이름마다 picks 범위 개수만큼 골고루 골라 넣는 추가 키워드
    """
    rng = rng or random.Random()
    base_w, kw = split_words(base), [k for k in split_words(keywords) if k not in split_words(base)]
    pre, suf = prefix.strip(), suffix.strip()
    if not base_w:
        return []
    lo, hi = picks
    hi = min(hi, len(kw))
    lo = min(lo, hi)
    taken = set(used_keys)
    out = []
    usage = Counter({k: 0 for k in kw})
    tries, limit = 0, max(2000, count * 300)
    while len(out) < count and tries < limit:
        tries += 1
        n = rng.randint(lo, hi) if kw else 0
        # 덜 쓰인 키워드를 먼저 → 키워드가 골고루 들어감
        pool = sorted(kw, key=lambda k: (usage[k], rng.random()))
        chosen = pool[:n]
        words = base_w + chosen
        rng.shuffle(words)
        name = " ".join(x for x in (pre, " ".join(words), suf) if x)
        if len(name) > max_len:
            continue
        key = name_key(name, mode)
        if key in taken:
            continue
        taken.add(key)
        usage.update(chosen)
        out.append(name)
    return out


# ───────────────────────── 가격 ─────────────────────────

def generate_prices(n, lo, hi, target=None, unit=100, same=False, rng=None):
    """가격 n개. 범위 [lo, hi] 안에서 unit 단위로 무작위, 평균은 target에 최대한 맞춘다."""
    rng = rng or random.Random()
    if n <= 0:
        return []
    if same:
        return [int(target or lo)] * n
    a, b = -(-int(lo) // unit), int(hi) // unit  # 단위로 나눈 최소·최대(올림·내림)
    if a > b:
        raise ValueError("가격 범위 안에 가격 단위로 맞는 금액이 없습니다.")
    vals = [rng.randint(a, b) for _ in range(n)]
    if target:
        goal = round(min(max(target / unit, a), b) * n)  # 맞출 합계
        diff = goal - sum(vals)
        step = 1 if diff > 0 else -1
        movable = [i for i in range(n)]
        while diff and movable:
            i = rng.choice(movable)
            if a <= vals[i] + step <= b:
                vals[i] += step
                diff -= step
            else:
                movable.remove(i)
    return [v * unit for v in vals]


def distribute(n, stores):
    """상품 n개를 스토어에 고르게 나눈다(번갈아 배정)."""
    return [stores[i % len(stores)] for i in range(n)] if stores else []


# ───────────────────────── 네이버 커머스API ─────────────────────────

class ApiError(Exception):
    def __init__(self, status, message, retryable=False, unknown=False):
        super().__init__(message)
        self.status, self.retryable, self.unknown = status, retryable, unknown


def _error_text(resp):
    try:
        j = resp.json()
    except ValueError:
        return f"HTTP {resp.status_code}: {resp.text[:200]}"
    msg = j.get("message") or j.get("code") or str(j)[:200]
    bad = j.get("invalidInputs") or []
    if bad:
        msg += " / " + ", ".join(f"{x.get('name')}: {x.get('message')}" for x in bad[:5])
    return f"네이버 API {resp.status_code}: {msg}"


class NaverCommerce:
    """스토어 하나(애플리케이션 ID·시크릿 하나)에 대한 커머스API 연결."""

    def __init__(self, client_id, client_secret, base=API_BASE, session=None, timeout=30):
        self.client_id, self.client_secret = client_id.strip(), client_secret.strip()
        self.base, self.timeout = base, timeout
        self.s = session or requests.Session()
        self._token, self._token_until = None, 0
        self.lock = threading.Lock()

    def sign(self, ts):
        pwd = f"{self.client_id}_{ts}".encode()
        hashed = bcrypt.hashpw(pwd, self.client_secret.encode())
        return base64.b64encode(hashed).decode()

    def token(self):
        with self.lock:
            if self._token and time.time() < self._token_until - 300:
                return self._token
            ts = int(time.time() * 1000)
            r = self.s.post(f"{self.base}/v1/oauth2/token", timeout=self.timeout, data={
                "client_id": self.client_id, "timestamp": ts, "grant_type": "client_credentials",
                "client_secret_sign": self.sign(ts), "type": "SELF"})
            if r.status_code != 200:
                raise ApiError(r.status_code, "연결 실패 - " + _error_text(r) +
                               " (API 호출 IP 등록·시크릿 복사 상태를 확인하세요)")
            j = r.json()
            self._token = j["access_token"]
            self._token_until = time.time() + int(j.get("expires_in", 10800))
            return self._token

    def call(self, method, path, retries=3, **kw):
        """요청을 보낸다. 429·5xx는 기다렸다 다시 보낸다. 응답이 없으면 unknown 오류."""
        extra = kw.pop("headers", {})
        for attempt in range(retries + 1):
            headers = {**extra, "Authorization": f"Bearer {self.token()}"}
            try:
                r = self.s.request(method, self.base + path, headers=headers,
                                   timeout=self.timeout, **kw)
            except requests.ConnectionError as e:
                # 연결 자체가 안 됨(요청이 안 나감) → 다시 보내도 안전
                if attempt < retries:
                    time.sleep(3 * 2 ** attempt)
                    continue
                raise ApiError(0, f"연결 안 됨: {e}", retryable=True)
            except requests.RequestException as e:
                # 보냈는데 응답이 끊김 → 등록됐는지 알 수 없음
                raise ApiError(0, f"응답 없음: {e}", unknown=method != "GET")
            if r.status_code == 401 and attempt == 0:
                self._token = None  # 토큰 만료 → 새로 받고 다시
                continue
            if r.status_code == 429 or r.status_code >= 500:
                if attempt < retries:
                    time.sleep(min(60, 3 * 2 ** attempt))
                    continue
                raise ApiError(r.status_code, _error_text(r), retryable=True,
                               unknown=method != "GET" and r.status_code >= 500)
            if r.status_code >= 400:
                raise ApiError(r.status_code, _error_text(r))
            return r.json() if r.content else {}
        raise ApiError(0, "재시도 횟수 초과", retryable=True)

    def check(self):
        self.token()
        return True

    def upload_images(self, paths):
        """이미지 파일을 네이버에 올리고 URL 목록을 돌려준다(한 번에 10장씩)."""
        urls = []
        for i in range(0, len(paths), 10):
            files = []
            for p in paths[i:i + 10]:
                ext = os.path.splitext(p)[1].lower().lstrip(".") or "jpeg"
                mime = "image/" + ("jpeg" if ext in ("jpg", "jpeg") else ext)
                files.append(("imageFiles", (os.path.basename(p), open(p, "rb").read(), mime)))
            j = self.call("POST", "/v1/product-images/upload", files=files)
            urls += [x["url"] for x in j.get("images", [])]
        return urls

    def categories(self):
        return self.call("GET", "/v1/categories", params={"last": "true"})

    def register(self, payload):
        return self.call("POST", "/v2/products", json=payload, retries=1)

    def get_product(self, origin_no):
        return self.call("GET", f"/v2/products/origin-products/{origin_no}")

    def update_product(self, origin_no, payload):
        return self.call("PUT", f"/v2/products/origin-products/{origin_no}", json=payload)

    def delete_product(self, origin_no):
        return self.call("DELETE", f"/v2/products/origin-products/{origin_no}")

    def set_display(self, origin_no, on):
        """전시중 ↔ 전시중지. 상품 정보를 받아 전시 상태만 바꿔 다시 저장한다."""
        p = self.get_product(origin_no)
        ch = p.setdefault("smartstoreChannelProduct", {})
        ch["channelProductDisplayStatusType"] = "ON" if on else "SUSPENSION"
        return self.update_product(origin_no, p)

    def set_sale(self, origin_no, on):
        """판매중 ↔ 판매중지."""
        return self.call("PUT", f"/v1/products/origin-products/{origin_no}/change-status",
                         json={"statusType": "SALE" if on else "SUSPENSION"})

    def set_price(self, origin_no, price):
        p = self.get_product(origin_no)
        p["originProduct"]["salePrice"] = int(price)
        return self.update_product(origin_no, p)

    def get_status(self, origin_no):
        p = self.get_product(origin_no)
        return (p.get("originProduct", {}).get("statusType"),
                p.get("originProduct", {}).get("salePrice"))


# ───────────────────────── 무료 추천(네이버 쇼핑 검색 API) ─────────────────────────

STOP = {"무료배송", "당일발송", "국내배송", "해외배송", "정품", "공식", "신상", "인기", "추천", "특가",
        "세트", "개", "1개", "2개", "용", "및", "the", "for"}


def shop_search(query, cid, secret, display=40):
    r = requests.get("https://openapi.naver.com/v1/search/shop.json", timeout=15,
                     params={"query": query, "display": display, "sort": "sim"},
                     headers={"X-Naver-Client-Id": cid, "X-Naver-Client-Secret": secret})
    if r.status_code != 200:
        raise ApiError(r.status_code, f"쇼핑 검색 API {r.status_code}: {r.text[:150]}")
    return r.json().get("items", [])


def suggest_from_search(items, base_words, top=10):
    """검색 결과(상위 상품)로 카테고리 경로와 추가 키워드를 추천한다."""
    paths = Counter()
    words = Counter()
    base = set(base_words)
    for it in items:
        path = ">".join(it.get(f"category{i}") for i in range(1, 5) if it.get(f"category{i}"))
        if path:
            paths[path] += 1
        title = re.sub(r"<[^>]+>", "", it.get("title", ""))
        seen = set()
        for w in re.split(r"[\s\[\]()/,+|·-]+", title):
            w = w.strip()
            if (len(w) < 2 or w in base or w in STOP or w in seen
                    or re.fullmatch(r"[\d.,]+[a-zA-Z가-힣]{0,2}", w)):
                continue
            seen.add(w)
            words[w] += 1  # 한 상품명에서는 한 번만 셈 → 여러 판매자가 쓰는 단어가 위로
    path = paths.most_common(1)[0][0] if paths else ""
    return path, [w for w, c in words.most_common(top * 2) if c >= 2][:top]


def match_category(path, categories):
    """검색 결과의 카테고리 경로('패션잡화>수선용품>패치')를 커머스API 카테고리에 맞춘다."""
    if not path:
        return None
    norm = lambda s: re.sub(r"\s+", "", s or "")
    target = norm(path)
    for c in categories:
        if norm(c.get("wholeCategoryName")) == target:
            return c
    last = norm(path.split(">")[-1])
    cands = [c for c in categories if norm(c.get("wholeCategoryName")).endswith(last)]
    return cands[0] if cands else None


# ───────────────────────── 상품 정보 만들기 ─────────────────────────

def deep_merge(dst, src):
    for k, v in (src or {}).items():
        if k.startswith("_"):
            continue  # "_메모" 같은 설명용 키는 보내지 않음
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            deep_merge(dst[k], v)
        else:
            dst[k] = copy.deepcopy(v)
    return dst


def strip_notes(obj):
    if isinstance(obj, dict):
        return {k: strip_notes(v) for k, v in obj.items() if not k.startswith("_")}
    if isinstance(obj, list):
        return [strip_notes(v) for v in obj]
    return obj


def build_payload(s, name, price, image_urls, detail_urls, template=None):
    """등록할 상품 정보(JSON). s는 판매·배송 설정, template은 goguma_template.json 내용."""
    tel = s.get("tel", "")
    fee = int(s.get("delivery_fee") or 0)
    free_over = int(s.get("free_over") or 0)
    fee_info = {"deliveryFeeType": "FREE" if fee == 0 else ("CONDITIONAL_FREE" if free_over else "PAID"),
                "baseFee": fee, "deliveryFeePayType": "PREPAID"}
    if fee and free_over:
        fee_info["freeConditionalAmount"] = free_over
    detail_imgs = detail_urls or image_urls[:1]
    detail = "".join(f'<p style="text-align:center"><img src="{u}" /></p>' for u in detail_imgs)
    if s.get("detail_html"):
        detail += s["detail_html"]
    origin = {
        "statusType": "SALE",
        "saleType": "NEW",
        "leafCategoryId": str(s["category_id"]),
        "name": name,
        "detailContent": detail,
        "images": {"representativeImage": {"url": image_urls[0]},
                   "optionalImages": [{"url": u} for u in image_urls[1:10]]},
        "salePrice": int(price),
        "stockQuantity": int(s.get("stock") or 5),
        "deliveryInfo": {
            "deliveryType": "DELIVERY",
            "deliveryAttributeType": "NORMAL",
            "deliveryCompany": s.get("courier") or "CJGLS",
            "deliveryBundleGroupUsable": bool(s.get("bundle")),
            "deliveryFee": fee_info,
            "claimDeliveryInfo": {"returnDeliveryFee": int(s.get("return_fee") or 4000),
                                  "exchangeDeliveryFee": int(s.get("exchange_fee") or 8000)},
        },
        "detailAttribute": {
            "afterServiceInfo": {"afterServiceTelephoneNumber": tel,
                                 "afterServiceGuideContent": s.get("as_guide") or "고객센터로 문의 바랍니다."},
            "minorPurchasable": True,
        },
    }
    opts = s.get("options") or []
    if opts:
        origin["optionInfo"] = {
            "optionCombinationGroupNames": {"optionGroupName1": s.get("option_name") or "옵션"},
            "optionCombinations": [{"optionName1": o["name"], "price": int(o.get("price") or 0),
                                    "stockQuantity": int(o.get("stock") or s.get("stock") or 5),
                                    "usable": True} for o in opts]}
    payload = {"originProduct": origin, "smartstoreChannelProduct": {
        "naverShoppingRegistration": True,
        "channelProductDisplayStatusType": "ON" if s.get("display", True) else "SUSPENSION"}}
    deep_merge(payload, template)
    # 템플릿의 {전화} 자리에 A/S 전화를 넣음
    return json.loads(json.dumps(payload, ensure_ascii=False).replace("{전화}", tel))


def parse_options(text):
    """엑셀에서 복사한 '옵션값<탭>추가금<탭>재고' 줄들을 옵션 목록으로."""
    out = []
    for line in (text or "").splitlines():
        # 엑셀 복사는 탭으로 나뉨(1,000 같은 금액의 쉼표는 그대로). 탭이 없을 때만 쉼표로 나눔
        cols = [c.strip() for c in (line.split("\t") if "\t" in line else line.split(","))]
        if not cols or not cols[0]:
            continue
        num = lambda i: int(re.sub(r"[^\d-]", "", cols[i]) or 0) if len(cols) > i else 0
        out.append({"name": cols[0], "price": num(1), "stock": num(2) or None})
    return out


# ───────────────────────── 하루 등록 수 ─────────────────────────

class Daily:
    def __init__(self, path=DAILY_FILE):
        self.path = path
        self.lock = threading.Lock()

    def count(self, store):
        d = load_json(self.path, {})
        return d.get(datetime.now().strftime("%Y-%m-%d"), {}).get(store, 0)

    def add(self, store):
        with self.lock:
            d = load_json(self.path, {})
            today = datetime.now().strftime("%Y-%m-%d")
            d = {today: d.get(today, {})}  # 지난 날짜는 버림
            d[today][store] = d[today].get(store, 0) + 1
            save_json(self.path, d)


# ───────────────────────── 작업 ─────────────────────────

class Job:
    """등록 작업 하나. 상품 하나가 끝날 때마다 goguma_jobs/<id>.json에 저장한다."""

    def __init__(self, data):
        self.d = data

    @classmethod
    def create(cls, title, products, settings, stores, images, details, speed, daily_cap=0,
               shuffle_images=False):
        """products: [{name, price}] / stores: 스토어 이름 목록."""
        items = []
        for i, (p, st) in enumerate(zip(products, distribute(len(products), stores))):
            items.append({"no": i + 1, "name": p["name"], "price": p["price"], "store": st,
                          "status": ST_WAIT, "origin_no": "", "channel_no": "", "result": "",
                          "time": ""})
        d = {"id": datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4],
             "title": title or (products[0]["name"] if products else "작업"),
             "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
             "settings": settings, "stores": stores, "images": images, "details": details,
             "speed": speed, "daily_cap": daily_cap, "shuffle_images": shuffle_images,
             "uploaded": {}, "items": items, "state": "멈춤"}
        return cls(d)

    @property
    def path(self):
        return os.path.join(JOBS_DIR, self.d["id"] + ".json")

    def save(self):
        os.makedirs(JOBS_DIR, exist_ok=True)
        save_json(self.path, self.d)

    @classmethod
    def load_all(cls):
        if not os.path.isdir(JOBS_DIR):
            return []
        jobs = []
        for f in sorted(os.listdir(JOBS_DIR), reverse=True):
            if f.endswith(".json"):
                d = load_json(os.path.join(JOBS_DIR, f), None)
                if d:
                    jobs.append(cls(d))
        return jobs

    def delete_record(self):
        if os.path.exists(self.path):
            os.remove(self.path)

    def counts(self):
        c = Counter(it["status"] for it in self.d["items"])
        return {k: c.get(k, 0) for k in (ST_OK, ST_FAIL, ST_UNKNOWN, ST_WAIT)}

    def retry_failed(self):
        n = 0
        for it in self.d["items"]:
            if it["status"] == ST_FAIL:
                it["status"], it["result"] = ST_WAIT, ""
                n += 1
        self.save()
        return n

    def export_csv(self, path):
        """같은 스토어는 등록 순서대로, 스토어별로 묶어서 저장."""
        rows = sorted(self.d["items"], key=lambda x: (self.d["stores"].index(x["store"])
                                                     if x["store"] in self.d["stores"] else 99, x["no"]))
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["스토어", "번호", "상품명", "판매가", "상태", "상품번호", "상품 링크", "결과"])
            for it in rows:
                w.writerow([it["store"], it["no"], it["name"], it["price"], it["status"],
                            it["channel_no"], product_url(self.d, it), it["result"]])

    def export_xlsx(self, path):
        from openpyxl import Workbook
        wb = Workbook()
        wb.remove(wb.active)
        for st in self.d["stores"]:
            ws = wb.create_sheet(st[:31])
            ws.append(["번호", "상품명", "판매가", "상태", "상품번호", "상품 링크", "결과"])
            for it in self.d["items"]:
                if it["store"] == st:
                    ws.append([it["no"], it["name"], it["price"], it["status"], it["channel_no"],
                               product_url(self.d, it), it["result"]])
            ws.column_dimensions["B"].width = 60
        wb.save(path)


def product_url(job_d, it):
    if not it.get("channel_no"):
        return ""
    url = job_d.get("store_urls", {}).get(it["store"], "")
    return f"{url.rstrip('/')}/products/{it['channel_no']}" if url else \
        f"https://smartstore.naver.com/main/products/{it['channel_no']}"


class Runner:
    """작업을 차례로 등록한다. 화면과는 on_event(kind, data) 콜백으로만 주고받는다.

    clients: {스토어 이름: NaverCommerce}
    """

    def __init__(self, job, clients, on_event=None, used=None, daily=None, template=None,
                 sleep=time.sleep, rng=None):
        self.job, self.clients = job, clients
        self.emit = on_event or (lambda k, d: print(k, d))
        self.used = used or UsedNames()
        self.daily = daily or Daily()
        self.template = template if template is not None else strip_notes(load_json(TEMPLATE_FILE, {}))
        self.sleep_fn, self.rng = sleep, rng or random.Random()
        self.stop_ev = threading.Event()

    def stop(self):
        self.stop_ev.set()

    def wait(self, sec):
        end = time.time() + sec
        while time.time() < end and not self.stop_ev.is_set():
            self.sleep_fn(min(0.2, max(0, end - time.time())))

    def images_for(self, store):
        """스토어별로 이미지를 한 번만 올리고 URL을 작업에 저장(재시작해도 다시 안 올림)."""
        up = self.job.d.setdefault("uploaded", {})
        if store not in up:
            cli = self.clients[store]
            self.emit("log", f"[{store}] 이미지 올리는 중...")
            imgs = cli.upload_images(self.job.d["images"])
            dets = cli.upload_images(self.job.d["details"]) if self.job.d["details"] else []
            up[store] = {"images": imgs, "details": dets}
            self.job.save()
        return up[store]["images"], up[store]["details"]

    def delay(self):
        lo, hi = self.job.d["speed"]
        return self.rng.uniform(lo, hi)

    def run(self):
        d = self.job.d
        d["state"] = "등록 중"
        self.job.save()
        cap = int(d.get("daily_cap") or 0)
        blocked = set()   # 하루 한도에 걸렸거나 연결이 안 되는 스토어
        first = True
        try:
            for it in d["items"]:
                if self.stop_ev.is_set():
                    break
                if it["status"] != ST_WAIT or it["store"] in blocked:
                    continue
                st = it["store"]
                if st not in self.clients:
                    it["status"], it["result"] = ST_FAIL, "연결되지 않은 스토어"
                    continue
                if cap and self.daily.count(st) >= cap:
                    blocked.add(st)
                    self.emit("log", f"[{st}] 오늘 등록 한도({cap}개)에 도달해 남은 상품은 내일 이어서 등록하세요.")
                    continue
                if not first:
                    self.wait(self.delay())
                    if self.stop_ev.is_set():
                        break
                first = False
                self.register_one(it, blocked)
                self.job.save()
                self.emit("progress", self.job.counts())
        finally:
            c = self.job.counts()
            d["state"] = "완료" if c[ST_WAIT] == 0 else "멈춤"
            self.job.save()
            self.emit("done", c)

    def register_one(self, it, blocked):
        st, d = it["store"], self.job.d
        cli = self.clients[st]
        try:
            imgs, dets = self.images_for(st)
            if d.get("shuffle_images") and len(imgs) > 2:
                rest = imgs[1:]
                self.rng.shuffle(rest)  # 대표는 그대로, 나머지 순서만 섞음
                imgs = imgs[:1] + rest
            payload = build_payload(d["settings"], it["name"], it["price"], imgs, dets, self.template)
            self.emit("log", f"{it['no']}. [{st}] {it['name']} {it['price']:,}원 등록 중")
            res = cli.register(payload)
            it["origin_no"] = str(res.get("originProductNo", ""))
            it["channel_no"] = str(res.get("smartstoreChannelProductNo", ""))
            it["status"], it["result"] = ST_OK, it["channel_no"] or it["origin_no"]
            self.used.add(it["name"])
            self.daily.add(st)
        except ApiError as e:
            if e.unknown:
                # 보냈지만 응답을 못 받음 → 다시 보내면 중복 등록될 수 있어 확인 필요로 둠
                it["status"], it["result"] = ST_UNKNOWN, str(e)
                self.used.add(it["name"])
            else:
                it["status"], it["result"] = ST_FAIL, str(e)
                if e.status in (401, 403):
                    blocked.add(st)
            self.emit("log", f"   → {it['status']}: {e}")
        except Exception as e:  # 파일 없음 등
            it["status"], it["result"] = ST_FAIL, f"{type(e).__name__}: {e}"
            self.emit("log", f"   → 실패: {it['result']}")
        it["time"] = datetime.now().strftime("%m-%d %H:%M")


def connect_stores(settings):
    return {s["name"]: NaverCommerce(s["client_id"], s["client_secret"])
            for s in settings.get("stores", []) if s.get("client_id") and s.get("client_secret")}


def public_ip():
    """지금 PC의 공인 IP(커머스API센터의 'API 호출 IP'에 등록할 값)."""
    try:
        return requests.get("https://api.ipify.org", timeout=5).text.strip()
    except requests.RequestException:
        return ""
