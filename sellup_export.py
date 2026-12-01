"""스마트스토어 상품을 네이버 커머스API로 읽어 셀업 양식 엑셀로 저장한다.

사용법:  python sellup_export.py            (처음 실행하면 API 키를 물어본다)
        python sellup_export.py --status SALE OUTOFSTOCK --limit 20
"""
import argparse
import base64
import datetime
import json
import re
import sys
import time
from pathlib import Path

import bcrypt
import requests
from openpyxl import Workbook

API = "https://api.commerce.naver.com/external"
HERE = Path(__file__).resolve().parent
SETTINGS = HERE / "sellup_settings.json"
CACHE = HERE / "sellup_cache"

COLUMNS = [
    "id", "등록날자", "수정날자", "분류", "마켓명", "마켓ID", "수집URL", "상태", "상품코드",
    "처리결과", "배송코드", "판매자코드", "모델명", "상품명", "재고수", "판매상태", "노출가기준",
    "판매가", "할인가", "추가판매가", "원가", "노출가", "오픈마켓등록가", "배송비", "썸네일",
    "상세설명", "카테고리", "옵션상품", "추가상품", "상품속성", "상품태그", "브랜드", "제조사",
    "원산지", "주문코드", "제조일자", "인증", "가격비교코드", "비고", "단위가격", "그룹키",
    "그룹대표상품코드", "그룹원상품번호", "그룹옵션정보", "사이트상품코드",
]
SHEET = "전체선택"
STATUS_KO = {
    "SALE": "판매중", "OUTOFSTOCK": "품절", "SUSPENSION": "판매중지", "WAIT": "판매대기",
    "CLOSE": "판매종료", "PROHIBITION": "판매금지", "UNADMISSION": "승인대기",
    "REJECTION": "승인거부", "DELETE": "삭제",
}
OPTION_KEYS = [
    "simpleOptionSortType", "optionSimple", "optionCustom", "optionCombinationSortType",
    "optionCombinationGroupNames", "optionCombinations", "standardOptionGroups",
    "optionStandards", "useStockManagement", "optionDeliveryAttributes",
]
COMBO_KEYS = ["optionName1", "optionName2", "optionName3", "optionName4",
              "stockQuantity", "price", "sellerManagerCode", "usable"]
STOCK = 1000  # 상품 재고수와 옵션 재고수에 넣는 고정 값
EXCEL_MAX = 32767
ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class Client:
    def __init__(self, client_id, client_secret, interval=0.35):
        self.id, self.secret = client_id, client_secret
        self.token, self.expires = None, 0
        self.interval, self.last = interval, 0.0
        self.http = requests.Session()

    def _auth(self, force=False):
        """토큰은 파일에 남겨 만료 전까지 재사용한다. 401일 때만(force) 새로 받는다."""
        f = CACHE / "_token.json"
        if not force and f.exists():
            t = json.loads(f.read_text(encoding="utf-8"))
            if t.get("client_id") == self.id and t.get("expires", 0) > time.time():
                self.token, self.expires = t["access_token"], t["expires"]
                return
        # 네이버 표준 규격: 파라미터는 전부 본문(x-www-form-urlencoded), URL에는 아무것도 붙이지 않는다.
        # type=SELF 이므로 account_id는 넣지 않는다.
        ts = str(int(time.time() * 1000))
        sign = bcrypt.hashpw(f"{self.id}_{ts}".encode(), self.secret.encode())
        r = self.http.post(
            f"{API}/v1/oauth2/token", timeout=30,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={"client_id": self.id, "timestamp": ts,
                  "client_secret_sign": base64.b64encode(sign).decode(),
                  "grant_type": "client_credentials", "type": "SELF"})
        if r.status_code != 200:
            self._quota(r)
            raise SystemExit(
                f"인증 실패({r.status_code}): {r.text[:300]}\n"
                "→ 애플리케이션 ID/시크릿과, 커머스API센터에 등록한 'API 호출 IP'를 확인하세요.")
        d = r.json()
        self.token = d["access_token"]
        self.expires = time.time() + int(d.get("expires_in", 3600)) - 120
        f.write_text(json.dumps({"client_id": self.id, "access_token": self.token,
                                 "expires": self.expires}), encoding="utf-8")
        print("  토큰 발급 요청 1건 (표준 규격: 본문 form-urlencoded, type=SELF)")

    def _quota(self, r):
        """GW.QUOTA_LIMIT이면 한도 정보를 보여주고 끝낸다. 자동 재시도는 하지 않는다."""
        if "QUOTA_LIMIT" not in r.text:
            return
        h = {k: r.headers.get(f"gncp-gw-quota-{k}", "?") for k in ("period", "limit", "remaining")}
        msg = (f"\n네이버가 호출 한도 초과(GW.QUOTA_LIMIT)로 거절했습니다.\n"
               f"  한도 단위: {h['period']} / 한도: {h['limit']} / 남은 횟수: {h['remaining']}\n")
        if h["period"].upper() in ("HOURS", "HOUR", "?"):
            msg += ("  이 애플리케이션이 '토큰 발급 규격 미준수'로 호출량이 제한된 상태일 수 있습니다.\n"
                    "  (같은 애플리케이션 키를 쓰는 다른 프로그램의 토큰 요청이 원인일 수 있음)\n"
                    "  기다렸다 다시 실행해도 풀리지 않으니 반복 실행하지 마세요.\n")
        msg += "지금까지 받은 것은 저장되어 있어, 나중에 다시 실행하면 이어서 받습니다."
        raise SystemExit(msg)

    def call(self, method, path, **kw):
        last, attempt, reissued = "", 0, False
        while attempt < 8:
            if not self.token or time.time() > self.expires:
                self._auth()
            wait = self.interval - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            try:
                r = self.http.request(method, API + path, timeout=60,
                                      headers={"Authorization": f"Bearer {self.token}"}, **kw)
            except requests.RequestException as e:
                attempt += 1
                last = f"네트워크 오류: {e}"
                print(f"  {last} — 재시도 {attempt}/8")
                time.sleep(3 * attempt)
                continue
            if r.status_code == 200:
                return r.json()
            last = f"{r.status_code}: {r.text[:300]}"
            self._quota(r)
            if r.status_code == 401 and not reissued:
                reissued = True  # 토큰 재발급은 호출당 한 번만
                self._auth(force=True)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                attempt += 1
                print(f"  {path} → {last} — 재시도 {attempt}/8")
                time.sleep(min(60, 3 * attempt))
                continue
            raise RuntimeError(f"{method} {path} → {last}")
        raise RuntimeError(f"{method} {path}: 8번 시도했지만 실패했습니다. 마지막 응답 → {last}")


def cached(name, fetch, refresh=False):
    """한 번 받은 응답을 파일로 남겨, 다시 실행해도 호출 한도를 또 쓰지 않게 한다."""
    f = CACHE / name
    if f.exists() and not refresh:
        return json.loads(f.read_text(encoding="utf-8"))
    d = fetch()
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def list_products(api, statuses, limit=None, refresh=False):
    """[(채널상품번호, 목록 정보)] — 스마트스토어 채널 상품만. 받은 쪽은 파일로 남긴다."""
    out, page = [], 1
    size = min(500, limit) if limit else 500
    tag = "-".join(sorted(statuses))
    while True:
        d = cached(f"_list_{tag}_{size}_{page}.json", lambda: api.call(
            "POST", "/v1/products/search", json={
                "page": page, "size": size, "orderType": "NO",
                "productStatusTypes": statuses}), refresh)
        for item in d.get("contents", []):
            for ch in item.get("channelProducts", []):
                if ch.get("channelServiceType", "STOREFARM") == "STOREFARM":
                    out.append((ch["channelProductNo"], ch))
        print(f"  목록 {len(out)} / {d.get('totalElements', '?')}")
        if (page >= d.get("totalPages", 1) or not d.get("contents")
                or (limit and len(out) >= limit)):
            return out[:limit]
        page += 1


def get_detail(api, no, refresh=False):
    f = CACHE / f"{no}.json"
    if f.exists() and not refresh:
        return json.loads(f.read_text(encoding="utf-8"))
    d = api.call("GET", f"/v2/products/channel-products/{no}")
    f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return d


def store_url(api, settings):
    if settings.get("store_url"):
        return settings["store_url"].rstrip("/")
    try:
        for ch in cached("_channels.json", lambda: api.call("GET", "/v1/seller/channels")):
            if ch.get("channelType", "STOREFARM") == "STOREFARM" and ch.get("url"):
                return ch["url"].rstrip("/")
    except Exception as e:
        print(f"  스토어 주소 자동 조회 실패: {e}")
    url = input("스토어 주소를 자동으로 찾지 못했습니다. 직접 입력(예: https://smartstore.naver.com/내스토어): ").strip().rstrip("/")
    settings["store_url"] = url
    SETTINGS.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    return url


def lookup(api, path, key):
    """코드→이름 표. 실패해도 추출은 계속한다."""
    try:
        d = cached("_" + path.strip("/").replace("/", "_") + ".json",
                   lambda: api.call("GET", path))
        return d.get(key, []) if isinstance(d, dict) else d
    except Exception as e:
        print(f"  {path} 조회 실패(해당 열은 비워 둡니다): {e}")
        return []


def strip_id(x):
    return {k: v for k, v in x.items() if k != "id"} if isinstance(x, dict) else x


def option_cell(info):
    """API 옵션 정보를 그대로 옮긴다. 내부 id만 빼고, 없는 키는 만들지 않는다."""
    if not info:
        return None
    combos = info.get("optionCombinations") or []
    if not (combos or info.get("optionSimple") or info.get("optionCustom")
            or info.get("optionStandards")):
        return None
    out = {}
    for k in OPTION_KEYS:
        if k not in info:
            continue
        v = info[k]
        if k == "optionCombinations":
            v = [{ck: STOCK if ck == "stockQuantity" else c[ck]
                  for ck in COMBO_KEYS if ck in c} for c in combos]
        elif isinstance(v, list):
            v = [strip_id(x) for x in v]
        out[k] = v
    if combos:
        out["optionKind"] = "combination"
    return repr(out)


def origin_text(area, names):
    """직접 입력한 원산지 문구, 없으면 원산지 코드표의 이름. 덧붙이거나 바꾸지 않는다."""
    if not area:
        return None
    return area.get("content") or names.get(area.get("originAreaCode") or "") or None


def cert_cell(attr):
    """인증 정보를 셀업 형식으로 (인증제외 항목 이름을 셀업식으로 바꾼다)."""
    out = []
    ex = attr.get("certificationTargetExcludeContent") or {}
    kc = {}
    if ex.get("kcCertifiedProductExclusionYn"):
        kc["kcCertifiedProductExclusionType"] = ex["kcCertifiedProductExclusionYn"]
    if ex.get("kcExemptionType"):
        kc["kcExemptionType"] = ex["kcExemptionType"]
    if kc:
        out.append(kc)
    out += attr.get("productCertificationInfos") or []
    return repr(out) if out else None


def discount_amount(origin, listed):
    """셀업 '할인가' 열 = 깎아 주는 금액(판매가 - 구매자 결제가).

    (금액, 직접 계산했는지) 를 돌려준다. 네이버가 준 결제가가 없을 때만
    즉시할인 정책으로 계산한다.
    """
    price = origin.get("salePrice")
    if price is None:
        return None, False
    if listed.get("discountedPrice") is not None:
        return price - listed["discountedPrice"], False
    m = ((origin.get("customerBenefit") or {}).get("immediateDiscountPolicy") or {}) \
        .get("discountMethod") or {}
    v = m.get("value") or 0
    return (price * v // 100 if m.get("unitType") == "PERCENT" else v), True


def day(v):
    return v[:10] if isinstance(v, str) and len(v) >= 10 else None


def clean(v):
    if isinstance(v, str):
        v = ILLEGAL.sub("", v)
    return v


def build_row(row_id, fixed, url, no, listed, detail, cats, origins, computed=None):
    o = detail.get("originProduct") or {}
    attr = o.get("detailAttribute") or {}
    search = attr.get("naverShoppingSearchInfo") or {}
    imgs = o.get("images") or {}
    thumbs = [x["url"] for x in [imgs.get("representativeImage") or {}]
              + (imgs.get("optionalImages") or []) if x.get("url")]
    supp = (attr.get("supplementProductInfo") or {}).get("supplementProducts") or []
    tags = [{"text": t["text"]} for t in (attr.get("seoInfo") or {}).get("sellerTags") or []
            if t.get("text")]
    fee = ((o.get("deliveryInfo") or {}).get("deliveryFee") or {})
    cat_id = str(o.get("leafCategoryId") or "")
    status = o.get("statusType") or listed.get("statusType")
    price, calc = discount_amount(o, listed)
    if calc and computed is not None:
        computed.append(no)
    r = dict.fromkeys(COLUMNS)
    r.update({
        "id": row_id,
        "등록날자": day(listed.get("regDate")), "수정날자": day(listed.get("modifiedDate")),
        "수집URL": f"{url}/products/{no}",
        "판매자코드": (attr.get("sellerCodeInfo") or {}).get("sellerManagementCode") or None,
        "모델명": search.get("modelName"), "상품명": o.get("name") or listed.get("name"),
        "재고수": STOCK,
        "판매상태": STATUS_KO.get(status, status),
        "판매가": o.get("salePrice"), "할인가": str(price) if price is not None else None,
        "배송비": 0 if fee.get("deliveryFeeType") == "FREE" else fee.get("baseFee"),
        "썸네일": repr(thumbs) if thumbs else None, "상세설명": o.get("detailContent"),
        "카테고리": cats.get(cat_id) or listed.get("wholeCategoryName"),
        "옵션상품": option_cell(attr.get("optionInfo")),
        "추가상품": repr([strip_id(x) for x in supp]) if supp else None,
        "상품속성": repr(attr["productAttributes"]) if attr.get("productAttributes") else None,
        "상품태그": repr(tags) if tags else None,
        "브랜드": search.get("brandName"), "제조사": search.get("manufacturerName"),
        "원산지": origin_text(attr.get("originAreaInfo"), origins),
        "인증": cert_cell(attr),
    })
    if fixed:
        r.update({"분류": SHEET, "마켓명": "원본상품", "마켓ID": "마스터상품", "노출가기준": "Yes",
                  "추가판매가": "0", "원가": 0, "노출가": 0, "오픈마켓등록가": 0})
    return [clean(r[c]) for c in COLUMNS]


def load_settings():
    s = json.loads(SETTINGS.read_text(encoding="utf-8")) if SETTINGS.exists() else {}
    if not s.get("client_id") or not s.get("client_secret"):
        print("네이버 커머스API센터(apicenter.commerce.naver.com)에서 발급한 키를 입력하세요.")
        s["client_id"] = input("애플리케이션 ID: ").strip()
        s["client_secret"] = input("애플리케이션 시크릿: ").strip()
        SETTINGS.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"→ {SETTINGS.name}에 저장했습니다. 다음부터는 묻지 않습니다.\n")
    return s


def main():
    p = argparse.ArgumentParser(description="스마트스토어 상품을 셀업 양식 엑셀로 추출")
    p.add_argument("--status", nargs="+", default=["SALE"], metavar="상태",
                   help="가져올 판매상태 (기본 SALE). 예: SALE OUTOFSTOCK SUSPENSION")
    p.add_argument("--start-id", type=int, help="id 열을 이 번호부터 매긴다 (없으면 비움)")
    p.add_argument("--sellup-fixed", action="store_true",
                   help="셀업 파일에서 모든 상품이 같던 고정 칸(분류·마켓명·마켓ID·노출가기준·0원 칸)도 채운다")
    p.add_argument("--limit", type=int, help="앞에서 N개만 (시험용)")
    p.add_argument("--refresh", action="store_true", help="저장해 둔 상세정보를 무시하고 다시 받기")
    p.add_argument("--out", help="저장할 파일 이름")
    a = p.parse_args()

    s = load_settings()
    CACHE.mkdir(exist_ok=True)
    api = Client(s["client_id"], s["client_secret"])

    print("1/3 상품 목록 조회")
    products = list_products(api, a.status, a.limit, a.refresh)
    if not products:
        raise SystemExit("조건에 맞는 상품이 없습니다.")
    url = store_url(api, s)
    cats = {str(c["id"]): c.get("wholeCategoryName") for c in lookup(api, "/v1/categories", "")}
    origins = {c["code"]: c["name"]
               for c in lookup(api, "/v1/product-origin-areas", "originAreaCodeNames")}

    print(f"2/3 상세정보 조회 ({len(products)}개, 중간에 꺼도 다시 실행하면 이어서 받습니다)")
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    ws.append(COLUMNS)
    failed, too_long, computed, t0 = [], [], [], time.time()
    for i, (no, listed) in enumerate(products, 1):
        try:
            row = build_row(a.start_id + i - 1 if a.start_id is not None else None,
                            a.sellup_fixed, url, no, listed,
                            get_detail(api, no, a.refresh), cats, origins, computed)
        except Exception as e:
            failed.append(no)
            print(f"  [{no}] 실패: {e}")
            continue
        if any(isinstance(v, str) and len(v) > EXCEL_MAX for v in row):
            too_long.append(no)
        ws.append(row)
        if i % 50 == 0 or i == len(products):
            left = (time.time() - t0) / i * (len(products) - i)
            print(f"  {i} / {len(products)}  (남은 시간 약 {int(left // 60)}분)")

    print("3/3 엑셀 저장")
    out = Path(a.out) if a.out else HERE / f"Excel_save_{datetime.datetime.now():%Y%m%d%H%M}.xlsx"
    wb.save(out)
    print(f"\n완료: {out}  ({ws.max_row - 1}개 상품)")
    if failed:
        print(f"실패 {len(failed)}개(다시 실행하면 재시도): {failed[:20]}")
    if computed:
        print(f"주의: 네이버가 결제가를 주지 않아 할인가를 직접 계산한 상품 {len(computed)}개 — "
              f"가격을 확인하세요: {computed[:20]}")
    if too_long:
        print(f"주의: 엑셀 한 칸 한도(32,767자)를 넘는 상품 {len(too_long)}개 — "
              f"엑셀에서 열면 해당 칸이 잘릴 수 있습니다: {too_long[:20]}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\n중단했습니다. 다시 실행하면 이어서 받습니다.")
