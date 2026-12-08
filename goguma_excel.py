"""네이버 스마트스토어 '상품 일괄등록' 엑셀 만들기.

네이버 일괄등록 양식 파일을 그대로 틀로 쓴다.
- 양식의 3행부터 채워 둔 한 줄 = 상품 하나(카테고리·배송·A/S·이미지 등 모든 값의 기준)
- 줄마다 상품명은 단어 섞기 + 추가 키워드로, 판매가는 그 줄 판매가 근처로 여러 개 만든다
- 1·2행(제목), 열 순서, 목록 선택(입력 규칙), 글자 서식은 양식 그대로 둔다
- 열은 2행의 이름으로 찾으므로 네이버가 열 순서를 바꿔도 동작한다
"""

import copy
import os
import random
import re

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

import goguma as g

HEADER_ROW, FIRST_ROW = 2, 3
COL_CODE, COL_NAME, COL_PRICE = "판매자 상품코드", "상품명", "판매가"
COL_OPTVAL, COL_MAIN_IMG, COL_ADD_IMG = "옵션값", "대표이미지", "추가이미지"
REQUIRED = ("카테고리코드", COL_NAME, COL_PRICE, COL_MAIN_IMG)


def _norm(s):
    return re.sub(r"\s+", "", str(s or ""))


def read_template(path):
    """양식을 읽어 (열 이름→열 번호, 상품 줄 목록)을 돌려준다. 상품 줄은 {열 번호: 값}."""
    wb = load_workbook(path)
    ws = wb.worksheets[0]
    cols = {_norm(c.value): c.column for c in ws[HEADER_ROW] if c.value}
    missing = [n for n in REQUIRED if _norm(n) not in cols]
    if missing:
        raise ValueError(f"네이버 일괄등록 양식이 아닌 것 같습니다. 2행에 없는 열: {', '.join(missing)}")
    rows = []
    for r in range(FIRST_ROW, ws.max_row + 1):
        vals = {c.column: c.value for c in ws[r] if c.value not in (None, "")}
        if vals.get(cols[_norm(COL_NAME)]):
            rows.append({"row": r, "values": vals})
    if not rows:
        raise ValueError("3행부터 상품을 한 줄 이상 채워 주세요(상품명이 있는 줄만 읽습니다).")
    return cols, rows


def row_info(cols, row):
    v = row["values"]
    get = lambda n: v.get(cols.get(_norm(n)))
    price = int(re.sub(r"[^\d]", "", str(get(COL_PRICE) or 0)) or 0)  # 146000 / "146,000" 모두
    return {"name": str(get(COL_NAME) or ""), "price": price,
            "code": str(get(COL_CODE) or get(COL_OPTVAL) or f"P{row['row']}"),
            "image": str(get(COL_MAIN_IMG) or "")}


def plan(cols, rows, count, keywords="", prefix="", suffix="", picks=(1, 3), mode="exact",
         used_keys=(), price_down=10, price_up=10, unit=100, price_range=None, keep_last=False,
         rng=None):
    """상품 줄마다 count개씩 (상품명, 판매가)를 만든다.

    keep_last: 줄마다 상품명 마지막 단어(예: 옵션001)는 섞지 않고 맨 뒤에 둔다.
    가격: price_range=(최소, 최대, 평균)이 있으면 모든 상품에 그 범위,
    없으면 그 줄 판매가의 -price_down% ~ +price_up%, 평균은 그 줄 판매가.
    돌려주는 값: [{src: 원래 줄, items: [{name, price, code}], short: 모자란 개수}]
    """
    rng = rng or random.Random()
    taken = set(used_keys)
    out = []
    infos = [row_info(cols, r) for r in rows]
    # 모든 줄 판매가가 같으면(사진으로 만든 줄 등) 가격을 줄마다가 아니라 전체에 고르게 퍼뜨림
    pooled = bool(price_range) or len({i["price"] for i in infos}) == 1
    for row, info in zip(rows, infos):
        base, suf = info["name"], suffix
        if keep_last and len(base.split()) > 1:
            *rest, last = base.split()
            base, suf = " ".join(rest), " ".join(x for x in (last, suffix.strip()) if x)
        names = g.generate_names(base, keywords, count, prefix, suf, taken, picks, mode, rng)
        taken |= {g.name_key(n, mode) for n in names}  # 다른 줄과도 이름이 겹치지 않게
        if price_range:
            lo, hi, avg = price_range
        else:
            p = info["price"]
            lo, hi, avg = p * (100 - price_down) / 100, p * (100 + price_up) / 100, p
        prices = [0] * len(names) if pooled else g.generate_prices(len(names), lo, hi, avg or None, unit, rng=rng)
        items = [{"name": n, "price": pr, "code": f"{info['code']}-{i:03d}"}
                 for i, (n, pr) in enumerate(zip(names, prices), 1)]
        out.append({"src": row, "info": info, "items": items, "short": count - len(names)})
    if pooled:
        all_items = [it for p in out for it in p["items"]]
        for it, pr in zip(all_items, g.generate_prices(len(all_items), lo, hi, avg or None, unit, rng=rng)):
            it["price"] = pr
    return out


def _extend_validations(ws, last_row):
    """양식의 목록 선택(예: 신상품/중고상품)이 새로 쓴 줄까지 걸리게 범위를 늘린다."""
    for dv in ws.data_validations.dataValidation:
        parts = []
        for rng in dv.sqref.ranges:
            if rng.min_row >= FIRST_ROW and rng.max_row < last_row:
                rng = f"{get_column_letter(rng.min_col)}{rng.min_row}:{get_column_letter(rng.max_col)}{last_row}"
            parts.append(str(rng))
        dv.sqref = " ".join(parts)


def write(template_path, cols, planned, out_path, per_file=500, fill_code=True, shuffle_add_images=False,
          rng=None):
    """양식에 만든 상품을 써서 저장한다. per_file개가 넘으면 _1, _2 … 파일로 나눈다. 만든 파일 목록을 돌려준다."""
    rng = rng or random.Random()
    lines = []
    for p in planned:
        for it in p["items"]:
            lines.append((p["src"], it))
    if not lines:
        raise ValueError("만들 상품이 없습니다.")
    c_name, c_price = cols[_norm(COL_NAME)], cols[_norm(COL_PRICE)]
    c_code, c_add = cols.get(_norm(COL_CODE)), cols.get(_norm(COL_ADD_IMG))
    chunks = [lines[i:i + per_file] for i in range(0, len(lines), per_file)]
    base, ext = os.path.splitext(out_path)
    files = []
    for k, chunk in enumerate(chunks, 1):
        wb = load_workbook(template_path)
        ws = wb.worksheets[0]
        fmt = {c.column: (c.number_format, copy.copy(c.font), copy.copy(c.alignment)) for c in ws[FIRST_ROW]}
        for r in range(FIRST_ROW, ws.max_row + 1):  # 양식에 있던 상품 줄은 지움
            for c in ws[r]:
                c.value = None
        for i, (src, it) in enumerate(chunk):
            r = FIRST_ROW + i
            vals = dict(src["values"])
            vals[c_name], vals[c_price] = it["name"], it["price"]
            if fill_code and c_code:
                vals[c_code] = it["code"]
            if shuffle_add_images and c_add and vals.get(c_add):
                imgs = [x.strip() for x in str(vals[c_add]).split(",") if x.strip()]
                rng.shuffle(imgs)
                vals[c_add] = ",".join(imgs)
            for col, v in vals.items():
                cell = ws.cell(row=r, column=col, value=v)
                if col in fmt:
                    cell.number_format, cell.font, cell.alignment = fmt[col]
        _extend_validations(ws, FIRST_ROW + len(chunk) - 1)
        path = out_path if len(chunks) == 1 else f"{base}_{k}{ext}"
        wb.save(path)
        files.append(path)
    return files


# ───────────────────────── 이미지 폴더(SKU 장부)로 줄 만들기 ─────────────────────────

def tag_for(pattern, n):
    """'옵션###' → 옵션001 (#개수만큼 0을 채운 번호). 비우면 붙이지 않음."""
    if not pattern:
        return ""
    m = re.search(r"#+", pattern)
    return pattern.replace(m.group(), f"{n:0{len(m.group())}d}", 1) if m else f"{pattern}{n}"


def rows_from_ledger(cols, base_row, ledger, tag="옵션###"):
    """기준 줄 하나 × SKU 사진 N장 → 상품 줄 N개(대표이미지·옵션값·상품코드는 SKU마다).

    기준 줄 상품명 끝의 '옵션001' 같은 단어는 빼고, SKU 번호로 다시 붙인다.
    """
    c_name, c_img = cols[_norm(COL_NAME)], cols[_norm(COL_MAIN_IMG)]
    c_opt, c_code = cols.get(_norm(COL_OPTVAL)), cols.get(_norm(COL_CODE))
    words = str(base_row["values"].get(c_name) or "").split()
    if tag and words and re.fullmatch(re.sub(r"#+", r"\\d+", re.escape(tag).replace(r"\#", "#")), words[-1]):
        words = words[:-1]
    out = []
    for sku in ledger:
        vals = dict(base_row["values"])
        vals[c_name] = " ".join(x for x in (" ".join(words), tag_for(tag, int(sku["번호"]))) if x)
        vals[c_img] = sku["파일명"]
        if c_opt and c_opt in vals:
            vals[c_opt] = sku["SKU"]  # 양식에 옵션값을 쓰는 경우에만
        if c_code:
            vals[c_code] = sku["SKU"]
        out.append({"row": base_row["row"], "values": vals, "batch": int(sku.get("묶음") or 1),
                    "sku": sku["SKU"]})
    return out


def write_batches(template_path, cols, planned, out_dir, stem="일괄등록", per_file=500, **kw):
    """이미지 묶음마다 엑셀을 따로 만든다(묶음1 사진 ↔ 일괄등록_묶음1.xlsx). 만든 파일 목록."""
    groups = {}
    for p in planned:
        groups.setdefault(p["src"].get("batch", 1), []).append(p)
    os.makedirs(out_dir, exist_ok=True)
    files = []
    for b in sorted(groups):
        name = f"{stem}_묶음{b}.xlsx" if len(groups) > 1 or b != 1 else f"{stem}.xlsx"
        files += write(template_path, cols, groups[b], os.path.join(out_dir, name), per_file, **kw)
    return files


def check(cols, planned, image_root=None, count=None):
    """엑셀 만들기 전 점검. 문제 목록(문자열)을 돌려준다. 빈 목록이면 통과."""
    probs = []
    seen = {}
    for p in planned:
        tag = p["src"].get("sku") or p["info"]["code"]
        if count and p["short"]:
            probs.append(f"{tag}: 상품명을 {p['short']}개 덜 만들었습니다(추가 키워드를 늘리세요).")
        img = p["src"]["values"].get(cols[_norm(COL_MAIN_IMG)])
        if not img:
            probs.append(f"{tag}: 대표이미지 칸이 비어 있습니다.")
        elif image_root:
            folder = os.path.join(image_root, f"묶음{p['src'].get('batch', 1)}")
            if not os.path.exists(os.path.join(folder, str(img))):
                probs.append(f"{tag}: 사진 {img} 이(가) {os.path.basename(folder)} 폴더에 없습니다.")
        for it in p["items"]:
            if len(it["name"]) > g.NAME_MAX:
                probs.append(f"{it['code']}: 상품명이 {len(it['name'])}자입니다(최대 {g.NAME_MAX}자).")
            if it["price"] <= 0:
                probs.append(f"{it['code']}: 판매가가 0원입니다.")
            if it["name"] in seen:
                probs.append(f"{it['code']}: 상품명이 {seen[it['name']]}와 같습니다.")
            seen.setdefault(it["name"], it["code"])
    return probs
