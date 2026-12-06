import os
import random
import sys

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import goguma_excel as ge  # noqa: E402

HEAD = ["판매자 상품코드", "카테고리코드", "상품명", "상품상태", "판매가", "옵션값", "대표이미지", "추가이미지",
        "원산지코드", "A/S 전화번호"]


def make_template(path, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = "일괄등록"
    ws["A1"] = "상품 기본정보"
    ws.merge_cells("A1:H1")
    ws.append(HEAD)
    for r in rows:
        ws.append(r)
    for r in range(3, 3 + len(rows)):
        ws.cell(r, 9).number_format = "@"
    dv = DataValidation(type="list", formula1='"신상품,중고상품"')
    dv.add("D3:D10")
    ws.add_data_validation(dv)
    wb.save(path)


@pytest.fixture
def tpl(tmp_path):
    p = tmp_path / "양식.xlsx"
    make_template(p, [
        [None, 50001066, "네일 비즈 컬러 손톱 옵션001", None, 146000, "SKU-01", "SKU-01.jpg", "a.jpg,b.jpg,c.jpg",
         "0200037", "010-0000-0000"],
        [None, 50001066, "네일 비즈 컬러 손톱 옵션002", None, "12,000", "SKU-02", "SKU-02.jpg", None,
         "0200037", "010-0000-0000"],
    ])
    return str(p)


def test_read_template(tpl):
    cols, rows = ge.read_template(tpl)
    assert len(rows) == 2
    info = ge.row_info(cols, rows[1])
    assert info == {"name": "네일 비즈 컬러 손톱 옵션002", "price": 12000, "code": "SKU-02", "image": "SKU-02.jpg"}


def test_not_a_template(tmp_path):
    p = tmp_path / "x.xlsx"
    Workbook().save(p)
    with pytest.raises(ValueError, match="양식이 아닌"):
        ge.read_template(str(p))


def test_plan_and_write(tpl, tmp_path):
    cols, rows = ge.read_template(tpl)
    pl = ge.plan(cols, rows, 12, "젤네일, 파츠, 큐빅, 셀프네일", keep_last=True, rng=random.Random(1))
    names = [it["name"] for p in pl for it in p["items"]]
    assert len(names) == 24 and len(set(names)) == 24
    assert all(n.endswith("옵션001") for n in names[:12]) and all(n.endswith("옵션002") for n in names[12:])
    for p in pl:  # 각 줄 판매가 -10%~+10%, 평균은 그 줄 판매가
        base = p["info"]["price"]
        prices = [it["price"] for it in p["items"]]
        assert all(base * 0.9 <= x <= base * 1.1 for x in prices)
        assert sum(prices) / len(prices) == pytest.approx(base, abs=100)

    files = ge.write(tpl, cols, pl, str(tmp_path / "out.xlsx"), per_file=20, shuffle_add_images=True,
                     rng=random.Random(2))
    assert [os.path.basename(f) for f in files] == ["out_1.xlsx", "out_2.xlsx"]
    ws = load_workbook(files[0]).active
    assert ws["A1"].value == "상품 기본정보" and [c.value for c in ws[2]] == HEAD
    assert ws.max_row == 22
    assert ws["A3"].value == "SKU-01-001" and ws["B3"].value == 50001066 and ws["G3"].value == "SKU-01.jpg"
    assert ws["I3"].value == "0200037" and ws["I22"].number_format == "@"
    assert sorted(ws["H3"].value.split(",")) == ["a.jpg", "b.jpg", "c.jpg"]
    assert ws["C15"].value.endswith("옵션002") and ws["A15"].value == "SKU-02-001"
    assert "D3:D22" in [str(d.sqref) for d in ws.data_validations.dataValidation]
    ws2 = load_workbook(files[1]).active
    assert ws2.max_row == 6 and ws2["A6"].value == "SKU-02-012"


def test_used_names_skipped_across_rows(tpl):
    cols, rows = ge.read_template(tpl)
    first = ge.plan(cols, rows[:1], 3, "a, b", rng=random.Random(3))
    used = {it["name"] for it in first[0]["items"]}
    again = ge.plan(cols, rows[:1], 3, "a, b", used_keys=used, rng=random.Random(3))
    assert not used & {it["name"] for it in again[0]["items"]}


def test_fixed_range(tpl):
    cols, rows = ge.read_template(tpl)
    pl = ge.plan(cols, rows, 5, "a,b,c", price_range=(9000, 11000, 10000), unit=100, rng=random.Random(4))
    assert all(9000 <= it["price"] <= 11000 for p in pl for it in p["items"])
