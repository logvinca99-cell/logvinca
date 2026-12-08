"""소싱 → 이미지 정리 → 엑셀까지 한 줄로 점검."""
import os
import random
import sys
import threading

from openpyxl import load_workbook
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import goguma_excel as ge  # noqa: E402
import goguma_images as gi  # noqa: E402
import goguma_source as gs  # noqa: E402
from test_goguma_excel import make_template  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def d():
    return gs.load_dict(os.path.join(ROOT, gs.KEYWORDS_FILE))


# ── 소싱

def test_ko_to_zh():
    assert gs.ko_to_zh("시드비즈 11호 컬러차트 낱개 벌크", d()) == "米珠 11号 色卡 散装"
    assert gs.ko_to_zh("8/0 체코 시드비즈", d()) == "8号 捷克米珠"
    assert gs.ko_to_zh("왁스코드 0.8mm 드롭쉬핑", d()) == "蜡线 0.8mm 一件代发"


def test_combine_and_urls():
    qs = gs.combine(["蜡线", "圆蜡线"], ["0.8mm"], ["色卡", "一件代发"], max_suffix=2)
    assert len(qs) == 6 and "0.8mm 蜡线 色卡 一件代发" in qs
    assert gs.combine(["米珠"], [], []) == ["米珠"]
    assert gs.url_1688("蜡线 色卡").endswith("keywords=%C0%AF%CF%DF%20%C9%AB%BF%A8")  # GBK


def test_names_skip_search_suffixes():
    base, extra = gs.suggest_names(gs.combine(["蜡线", "圆蜡线", "手链绳"], ["0.8mm"], ["色卡"]), d())
    assert base == "0.8mm 왁스코드"
    assert "컬러차트" not in extra and {"원형", "편직끈"} <= set(extra)


def test_open_tabs_paced():
    opened, waits = [], []
    n = gs.open_tabs(["a", "b", "c", "d", "e"], per_round=2, gap=1, round_gap=9,
                     opener=opened.append, sleep=waits.append)
    assert n == 5 and opened == list("abcde") and waits == [1, 9, 1, 9]
    stop = threading.Event()
    stop.set()
    assert gs.open_tabs(["a"], stop=stop, opener=opened.append, sleep=waits.append) == 0


# ── 이미지

def chart(path, rows=4, cols=5):
    """색 칸 rows×cols 컬러차트."""
    cell = 60
    im = Image.new("RGB", (cols * cell, rows * cell), "white")
    for r in range(rows):
        for c in range(cols):
            col = ((r * 60 + c * 40) % 256, (c * 50) % 256, (r * 80 + 30) % 256)
            im.paste(col, (c * cell + 4, r * cell + 4, (c + 1) * cell - 4, (r + 1) * cell - 4))
    im.save(path)


def make_ledger(tmp_path):
    src = tmp_path / "1688_蜡线_offer123"
    src.mkdir()
    chart(src / "색카드.png")
    big = Image.new("RGB", (800, 800), (200, 10, 10))
    big.save(src / "a.jpg")
    big.resize((900, 900)).save(src / "a_큰거.webp")      # 크기만 다른 같은 사진 → 빠짐
    Image.new("RGB", (800, 800), (10, 10, 200)).save(src / "b.png")
    Image.new("RGB", (60, 60), (0, 200, 0)).save(src / "icon.jpg")  # 썸네일 → 빠짐

    cells = gi.crop_grid(str(src / "색카드.png"), 4, 5, inset=0.1)
    assert len(cells) == 20 and cells[6][1] == 7
    photos = [p for p in gi.list_images(str(src), recursive=False)]
    srcs = [p for p, _ in cells] + [p for p in photos if "색카드" not in p]
    out = tmp_path / "정리"
    rows, skipped = gi.prepare(srcs, str(out), upscale_to=500, batch=8, cells=dict(cells))
    assert len(rows) == 22  # 칸 20 + a + b
    reasons = " ".join(r for _, r in skipped)
    assert "같은 사진" in reasons and "작은 사진" in reasons
    assert rows[0]["SKU"] == "SKU-01" and rows[0]["컬러차트 칸"] == 1 and rows[0]["가로"] >= 500
    assert rows[-1]["묶음"] == 3 and sorted(os.listdir(out / "묶음1")) == [f"SKU-0{i}.jpg" for i in range(1, 9)]
    assert all(f.endswith(".jpg") for b in (1, 2, 3) for f in os.listdir(out / f"묶음{b}"))
    assert len(gi.read_ledger(str(out / gi.LEDGER))) == 22
    return out


def test_crop_prepare_ledger(tmp_path):
    make_ledger(tmp_path)


def test_square_and_transparent(tmp_path):
    im = Image.new("RGBA", (400, 800), (0, 0, 0, 0))
    im.save(tmp_path / "t.png")
    gi.prepare([str(tmp_path / "t.png")], str(tmp_path / "o"), square=True)
    out = Image.open(tmp_path / "o" / "묶음1" / "SKU-01.jpg")
    assert out.size == (800, 800) and out.getpixel((10, 10)) == (255, 255, 255)


# ── 엑셀

def test_ledger_to_excel(tmp_path):
    out = make_ledger(tmp_path)
    tpl = tmp_path / "양식.xlsx"
    make_template(tpl, [[None, 50001066, "왁스코드 0.8mm 팔찌 옵션001", None, 3000, "SKU-01", "SKU-01.jpg", None,
                         "0200037", "010"]])
    cols, rows = ge.read_template(str(tpl))
    ledger = gi.read_ledger(str(out / gi.LEDGER))
    srows = ge.rows_from_ledger(cols, rows[0], ledger)
    assert srows[6]["values"][3] == "왁스코드 0.8mm 팔찌 옵션007"   # 끝 단어를 SKU 번호로 교체
    assert srows[6]["values"][7] == "SKU-07.jpg" and srows[6]["values"][6] == "SKU-07"
    pl = ge.plan(cols, srows, 2, "원형, 마크라메, 매듭실", keep_last=True, rng=random.Random(1))
    assert all(it["name"].endswith("옵션007") for it in pl[6]["items"])
    assert ge.check(cols, pl, str(out), count=2) == []
    files = ge.write_batches(str(tpl), cols, pl, str(tmp_path / "엑셀"), per_file=500)
    assert [os.path.basename(f) for f in files] == ["일괄등록_묶음1.xlsx", "일괄등록_묶음2.xlsx",
                                                     "일괄등록_묶음3.xlsx"]
    ws = load_workbook(files[2]).active  # 묶음3 = SKU-17~22, 각 2개
    imgs = {ws.cell(r, 7).value for r in range(3, ws.max_row + 1)}
    assert imgs == {f"SKU-{i}.jpg" for i in range(17, 23)} and ws.max_row == 2 + 12
    assert ws.cell(3, 1).value == "SKU-17-001"
    assert all(os.path.exists(out / "묶음3" / x) for x in imgs)


def test_check_finds_problems(tmp_path):
    tpl = tmp_path / "양식.xlsx"
    make_template(tpl, [[None, 1, "a b", None, 0, None, "없는사진.jpg", None, None, None]])
    cols, rows = ge.read_template(str(tpl))
    pl = ge.plan(cols, rows, 3, "", rng=random.Random(0), price_range=(0, 0, 0))
    os.makedirs(tmp_path / "img" / "묶음1")
    probs = " / ".join(ge.check(cols, pl, str(tmp_path / "img"), count=3))
    assert "덜 만들었" in probs and "폴더에 없습니다" in probs and "0원" in probs


def test_prices_spread_across_skus(tmp_path):
    out = make_ledger(tmp_path)
    tpl = tmp_path / "양식.xlsx"
    make_template(tpl, [[None, 1, "왁스코드 옵션001", None, 3000, "SKU-01", "SKU-01.jpg", None, None, None]])
    cols, rows = ge.read_template(str(tpl))
    srows = ge.rows_from_ledger(cols, rows[0], gi.read_ledger(str(out / gi.LEDGER)))
    pl = ge.plan(cols, srows, 1, "a, b, c", price_down=10, price_up=10, rng=random.Random(5))
    prices = [it["price"] for p in pl for it in p["items"]]
    assert len(set(prices)) > 1 and all(2700 <= x <= 3300 for x in prices)
    assert abs(sum(prices) / len(prices) - 3000) <= 100 / len(prices) + 1
