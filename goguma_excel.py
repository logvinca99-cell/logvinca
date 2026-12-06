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
    for row in rows:
        info = row_info(cols, row)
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
        prices = g.generate_prices(len(names), lo, hi, avg or None, unit, rng=rng)
        items = [{"name": n, "price": pr, "code": f"{info['code']}-{i:03d}"}
                 for i, (n, pr) in enumerate(zip(names, prices), 1)]
        out.append({"src": row, "info": info, "items": items, "short": count - len(names)})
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
