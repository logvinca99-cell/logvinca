"""상세 옵션표 → 2열 그림.

네이버 스마트스토어 모바일은 상세에 표(table)·링크(a)·네이버 밖 이미지가 있으면 HTML을 그대로 보여 주지 않고
PC 화면을 캡처한 그림(흐림, '원본보기'를 눌러야 선명)을 보여 준다. 또 네이버는 grid·flex 같은 배치 CSS를 지워
옵션 사진이 한 줄에 하나씩 쌓인다. 그래서 옵션표를 표나 CSS 대신 2열 그림으로 그려 네이버 이미지 서버에 올린다.
CSS를 쓰지 않으니 어떤 화면에서도 2열이 그대로이고, 상세는 사진(<img>)만이라 모바일에서도 HTML 그대로(선명) 나온다.

box = {"title": 색 띠에 넣을 제목('' 이면 띠 없음), "cards": [[사진 주소들], 옵션 이름]}
"""

import hashlib
import io
import json
import math
import os

from . import config

VER = "2"                 # 그림 모양을 바꾸면 올려 둔 그림을 다시 만들도록 키에 넣는다
W = 1000                  # 그림 너비 (네이버 상세 860px보다 조금 크게 — 휴대폰 고해상도 화면에서도 선명)
SIDE, GAP, ROW_GAP = 20, 24, 28
ROWS_PER_IMAGE = 3        # 그림 한 장에 2열 × 3줄까지 (옵션이 많으면 여러 장을 이어 붙임)
MAX_LINES = 4
DIR = os.path.join(config.DATA_DIR, "optimg")

BOLD = [r"C:\Windows\Fonts\malgunbd.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", "/System/Library/Fonts/AppleSDGothicNeo.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"]
REGULAR = [r"C:\Windows\Fonts\malgun.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
           "/usr/share/fonts/truetype/nanum/NanumGothic.ttf"] + BOLD


class OptionImageError(Exception):
    pass


NEW_STYLES = ("a", "c", "d", "e", "f", "g", "h", "i")   # 새 모양: 그 스토어 이름이 그림에 들어감
VER_NEW = "3"


def key(box, style, color, store_name=""):
    """같은 그림이면 같은 키 (한 번 올린 그림은 다시 씀). 새 모양(NEW_STYLES)은 스토어 이름이 들어가므로 키에도 넣는다."""
    if style in NEW_STYLES:
        raw = json.dumps([VER_NEW, style, color, store_name or "", box.get("title") or "", box["cards"]], ensure_ascii=False)
    else:
        raw = json.dumps([VER, style, color, box.get("title") or "", box["cards"]], ensure_ascii=False)
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def count(n_cards):
    """옵션 칸 수 → 그림 장 수."""
    return max(1, math.ceil(math.ceil(n_cards / 2) / ROWS_PER_IMAGE))


_fonts = {}


def _font(size, bold):
    from PIL import ImageFont
    k = (size, bold)
    if k not in _fonts:
        for f in (BOLD if bold else REGULAR):
            if os.path.exists(f):
                try:
                    _fonts[k] = ImageFont.truetype(f, size)
                    break
                except OSError:
                    continue
        else:
            raise OptionImageError("한글 글꼴(맑은 고딕)을 찾지 못해 옵션표 그림을 만들 수 없습니다.")
    return _fonts[k]


def _photo(data):
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        if os.environ.get("UPLOADER_FAKE_API") == "1":   # 시연 모드: 가짜 사진
            return Image.new("RGB", (600, 600), (201, 206, 214))
        raise OptionImageError("옵션 사진을 그림으로 열지 못했습니다.")
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def _wrap(text, font, width):
    """글자 폭에 맞춰 줄 나눔 (띄어쓰기 우선, 긴 단어는 글자 단위). 최대 MAX_LINES줄, 넘으면 …"""
    lines, cur = [], ""
    for word in text.split(" "):
        cand = f"{cur} {word}" if cur else word
        if font.getlength(cand) <= width:
            cur = cand
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in word:
            if font.getlength(cur + ch) <= width:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES]
        while lines[-1] and font.getlength(lines[-1] + "…") > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    return lines or [""]


def render(box, style, color, fetch, store_name=""):
    """box → JPEG 바이트 목록 (2열 × 최대 3줄씩). fetch(주소) → 사진 바이트."""
    if style in NEW_STYLES:
        return _render_new(box, style, color, fetch, store_name or "")
    from PIL import Image, ImageDraw
    strong = style == "strong"
    rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    bw, line_c, bg = (4, rgb, (245, 246, 248)) if strong else (2, (234, 236, 240), (255, 255, 255))
    cap_font = _font(38 if strong else 34, strong)
    cap_pad, line_h = (20, 52) if strong else (16, 46)
    cw = (W - SIDE * 2 - GAP) // 2          # 칸 너비
    inner = cw - bw * 2
    cards = []
    for srcs, cap in box["cards"]:
        photos = []
        for u in srcs:
            p = _photo(fetch(u))
            h = max(1, round(p.height * inner / p.width))
            photos.append(p.resize((inner, min(h, inner * 2)), Image.LANCZOS))
        cards.append((photos, _wrap(cap, cap_font, inner - 24) if cap else []))
    rows = [cards[i:i + 2] for i in range(0, len(cards), 2)]
    out = []
    for n, part in enumerate(rows[i:i + ROWS_PER_IMAGE] for i in range(0, len(rows), ROWS_PER_IMAGE)):
        band = 120 if strong and n == 0 and box.get("title") else 0
        sizes = []
        for row in part:
            ph = max(sum(p.height for p in c[0]) for c in row)
            nl = max(len(c[1]) for c in row)
            sizes.append((ph, nl * line_h + cap_pad * 2 if nl else 0))
        height = band + 24 + sum(ph + capt + bw * 2 for ph, capt in sizes) + ROW_GAP * (len(part) - 1) + 24
        im = Image.new("RGB", (W, height), (255, 255, 255))
        d = ImageDraw.Draw(im)
        if band:
            title, num = box["title"], f"  총 {len(box['cards'])}종" if "옵션" in box["title"] else ""
            tf, nf = _font(52, True), _font(34, False)
            tw = tf.getlength(title) + (nf.getlength(num) if num else 0)
            d.rectangle([0, 0, W, band], fill=rgb)
            x = (W - tw) / 2
            d.text((x, band / 2), title, font=tf, fill=(255, 255, 255), anchor="lm")
            if num:
                d.text((x + tf.getlength(title), band / 2 + 4), num, font=nf, fill=(255, 255, 255), anchor="lm")
        y = band + 24
        for row, (ph, capt) in zip(part, sizes):
            for col, (photos, lines) in enumerate(row):
                x0 = (W - cw) // 2 if len(row) == 1 else SIDE + col * (cw + GAP)   # 줄에 칸이 하나면(옵션 하나·홀수 마지막) 가운데
                d.rectangle([x0, y, x0 + cw - 1, y + ph + capt + bw * 2 - 1], fill=bg, outline=line_c, width=bw)
                im.paste(_block(photos, cw - bw * 2, ph), (x0 + bw, y + bw))   # 사진은 칸 가운데
                cy = y + bw + ph + cap_pad
                for ln in lines:
                    d.text((x0 + cw / 2, cy + line_h / 2), ln, font=cap_font, fill=(17, 17, 17), anchor="mm")
                    cy += line_h
            y += ph + capt + bw * 2 + ROW_GAP
        out.append(_jpeg(im))
    return out


def build(box, style, color, fetch, store_name=""):
    """디스크에 만들어 둔 그림이 있으면 그것, 없으면 그려서 저장. → JPEG 바이트 목록."""
    k = key(box, style, color, store_name)
    paths = [os.path.join(DIR, f"{k}_{i}.jpg") for i in range(count(len(box["cards"])))]
    if all(os.path.exists(p) for p in paths):
        return [open(p, "rb").read() for p in paths]
    imgs = render(box, style, color, fetch, store_name)
    os.makedirs(DIR, exist_ok=True)
    for p, data in zip(paths, imgs):
        with open(p, "wb") as f:
            f.write(data)
    return imgs


def remember(box, style, color, store_name=""):
    """화면 미리보기용: 나중에 주소로 그릴 수 있게 내용을 적어 둔다. → 키"""
    k = key(box, style, color, store_name)
    p = os.path.join(DIR, f"{k}.json")
    if not os.path.exists(p):
        os.makedirs(DIR, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"box": box, "style": style, "color": color, "store": store_name or ""}, f, ensure_ascii=False)
    return k


def preview(k, i, fetch):
    """remember로 적어 둔 옵션표의 i번째 그림 (없으면 None)."""
    p = os.path.join(DIR, f"{os.path.basename(k)}.json")
    if not os.path.exists(p):
        return None
    spec = json.load(open(p, encoding="utf-8"))
    imgs = build(spec["box"], spec["style"], spec["color"], fetch, spec.get("store") or "")
    return imgs[i] if 0 <= i < len(imgs) else None




# ───────────────────────── 새 모양 (스토어 템플릿에서 고름, 강조색 = 템플릿 색, 그 스토어 이름이 그림에 들어감)
# a 배경판·굵은 테두리 / c 다크 프레임 / d 미니멀·그림자 / e 이름 탭·안내 띠 /
# f 빛 망울 그라데이션 / g 종이 질감·큰 글자 / h 겹친 색면·그림자 / i 점무늬·그라데이션.
# 옵션 앞에 번호는 넣지 않는다 (실제 옵션에는 번호가 없어 헷갈림). 줄의 칸이 하나뿐이면(홀수 마지막) 가운데에 둔다.

def _mix(a, b, t):
    """a와 b를 t(0~1) 비율로 섞은 색."""
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _ellipsis(text, font, width):
    if font.getlength(text) <= width:
        return text
    while text and font.getlength(text + "…") > width:
        text = text[:-1]
    return text + "…"


def _col_x(row_len, col, cw, side, gap):
    """칸 왼쪽 x — 줄에 칸이 하나면 가운데 (옵션이 하나이거나 홀수 개의 마지막 칸)."""
    return (W - cw) // 2 if row_len == 1 else side + col * (cw + gap)


NEW_LOOK = {
    #     위 띠 높이, 칸 사이, 줄 사이, 칸 테두리, 사진 여백, 캡션 글자, 캡션 줄 높이, 캡션 위아래, 아래 띠
    "a": dict(head=150, side=28, gap=24, row_gap=26, bw=7, pad=7, cap=36, line=48, cap_pad=18, foot=70),
    "c": dict(head=160, side=28, gap=24, row_gap=26, bw=0, pad=12, cap=36, line=48, cap_pad=16, foot=70),
    "d": dict(head=156, side=28, gap=26, row_gap=30, bw=5, pad=14, cap=36, line=48, cap_pad=14, foot=0),
    "e": dict(head=150, side=28, gap=24, row_gap=26, bw=5, pad=20, cap=32, line=42, cap_pad=12, foot=0),
}


def _render_new(box, style, color, fetch, store):
    if style in FRESH:
        return _render_fresh(box, style, color, fetch, store)
    from PIL import Image, ImageDraw
    L = NEW_LOOK[style]
    acc = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    white, ink = (255, 255, 255), (20, 20, 20)
    dark = _mix((24, 28, 38), acc, .12)                 # C 바탕: 강조색을 아주 조금 섞은 짙은 남색
    bg = {"a": _mix(acc, white, .88), "c": dark, "d": (250, 250, 249), "e": white}[style]
    soft = _mix(acc, white, .92)
    n_all = len(box["cards"])
    title = box.get("title") or "옵션 선택"
    cap_font = _font(L["cap"], True)
    cw = (W - L["side"] * 2 - L["gap"]) // 2
    inner = cw - (L["bw"] + L["pad"]) * 2 if style != "a" else cw - L["bw"] * 2
    cards = []
    for srcs, cap in box["cards"]:
        photos = []
        for u in srcs:
            ph = _photo(fetch(u))
            h = max(1, round(ph.height * inner / ph.width))
            photos.append(ph.resize((inner, min(h, inner * 2)), Image.LANCZOS))
        if not photos:
            photos = [Image.new("RGB", (inner, inner), (238, 240, 243))]
        tab_w = cw - 40
        lines = (_wrap(cap, cap_font, (tab_w if style == "e" else inner) - 28)[:2 if style == "e" else MAX_LINES]) if cap else []
        cards.append((photos, lines))
    rows = [cards[i:i + 2] for i in range(0, len(cards), 2)]
    parts = [rows[i:i + ROWS_PER_IMAGE] for i in range(0, len(rows), ROWS_PER_IMAGE)]
    frame = L["bw"] * 2 if style == "a" else (L["bw"] + L["pad"]) * 2
    out = []
    for n, part in enumerate(parts):
        first, last = n == 0, n == len(parts) - 1
        head = L["head"] if first else 0
        foot = L["foot"] if last else 0
        sizes = []
        for row in part:
            ph = max(sum(p.height for p in c[0]) for c in row)
            nl = max(len(c[1]) for c in row)
            capt = (nl * L["line"] + L["cap_pad"] * 2) if nl else 0
            sizes.append((ph, capt))
        top_pad = 30 if first else 24
        body_h = sum(ph + capt + frame for ph, capt in sizes) + L["row_gap"] * (len(part) - 1)
        height = head + top_pad + body_h + 30 + foot
        im = Image.new("RGB", (W, height), bg)
        d = ImageDraw.Draw(im)
        if first:
            _new_head(d, style, acc, title, n_all, store)
        y = head + top_pad
        for row, (ph, capt) in zip(part, sizes):
            for col, (photos, lines) in enumerate(row):
                x0 = _col_x(len(row), col, cw, L["side"], L["gap"])
                _new_card(im, d, style, L, acc, soft, ink, x0, y, cw, ph, capt, photos, lines, cap_font)
            y += ph + capt + frame + L["row_gap"]
        if foot:
            msg = {"a": f"{store}에서 고른 옵션 그대로 보내 드립니다" if store else "고른 옵션 그대로 보내 드립니다",
                   "c": f"{store} · 옵션명을 꼭 확인 후 주문해 주세요" if store else "옵션명을 꼭 확인 후 주문해 주세요"}[style]
            fc = _mix(acc, (0, 0, 0), .35) if style == "a" else (190, 198, 210)
            d.text((W / 2, height - foot / 2 - 6), msg, font=_font(28, False), fill=fc, anchor="mm")
        out.append(_jpeg(im))
    return out


def _jpeg(im):
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=92, subsampling=0, optimize=True)
    return buf.getvalue()


def _new_head(d, style, acc, title, n, store):
    white = (255, 255, 255)
    cnt = f"총 {n}종"
    if style == "a":
        d.rectangle([0, 0, W, 150], fill=acc)
        if store:
            d.text((W / 2, 46), store, font=_font(30, False), fill=_mix(acc, white, .7), anchor="mm")
        d.text((W / 2, 100 if store else 75), f"{title}  ·  {cnt}", font=_font(50, True), fill=white, anchor="mm")
    elif style == "c":
        if store:
            d.text((W / 2, 50), store, font=_font(28, False), fill=_mix(acc, white, .55), anchor="mm")
        d.text((W / 2, 104), title if title != "옵션 선택" else "옵션 한눈에 보기", font=_font(52, True), fill=white, anchor="mm")
        d.line([W / 2 - 60, 148, W / 2 + 60, 148], fill=acc, width=5)
    elif style == "d":
        d.text((28, 60), title, font=_font(50, True), fill=(20, 20, 20), anchor="lm")
        d.text((28, 112), f"{cnt}" + (f" · {store}" if store else ""), font=_font(30, False), fill=(110, 110, 110), anchor="lm")
        d.rectangle([28, 146, W - 28, 152], fill=(20, 20, 20))
    elif style == "e":
        d.rounded_rectangle([28, 24, W - 28, 140], 26, fill=acc)
        d.text((W / 2, 64), "구매 전 옵션을 확인해 주세요", font=_font(44, True), fill=white, anchor="mm")
        d.text((W / 2, 110), (f"{store}  |  " if store else "") + cnt, font=_font(28, False), fill=_mix(acc, white, .75), anchor="mm")


def _new_card(im, d, style, L, acc, soft, ink, x, y, cw, ph, capt, photos, lines, cap_font):
    from PIL import Image, ImageDraw, ImageFilter
    white = (255, 255, 255)
    bw, pad = L["bw"], L["pad"]
    if style == "a":
        h = ph + capt + bw * 2
        d.rectangle([x, y, x + cw - 1, y + h - 1], fill=white, outline=acc, width=bw)
        im.paste(_block(photos, cw - bw * 2, ph), (x + bw, y + bw))
        cy0 = y + bw + ph
        if capt:
            d.rectangle([x + bw, cy0, x + cw - bw - 1, y + h - bw - 1], fill=_mix(acc, white, .95))
            d.line([x + bw, cy0, x + cw - bw - 1, cy0], fill=acc, width=3)
            cy = cy0 + L["cap_pad"]
            for ln in lines:
                d.text((x + cw / 2, cy + L["line"] / 2), ln, font=cap_font, fill=ink, anchor="mm")
                cy += L["line"]
        return
    h = ph + capt + (bw + pad) * 2
    if style == "d":   # 그림자
        sh = Image.new("RGBA", (cw + 40, h + 40), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle([20, 26, cw + 20, h + 26], 18, fill=(0, 0, 0, 60))
        sh = sh.filter(ImageFilter.GaussianBlur(10))
        im.paste(sh, (x - 20, y - 20), sh)
        d = ImageDraw.Draw(im)
    fill = {"c": white, "d": white, "e": soft}[style]
    outline = {"c": None, "d": (20, 20, 20), "e": acc}[style]
    r = {"c": 22, "d": 18, "e": 20}[style]
    d.rounded_rectangle([x, y, x + cw - 1, y + h - 1], r, fill=fill, outline=outline, width=bw if outline else 0)
    if style == "e":   # 이름 탭(위) → 사진
        cy = y + bw + pad // 2
        f = cap_font
        if lines:
            tw = min(cw - 40, max(f.getlength(ln) for ln in lines) + 48)
            th = len(lines) * L["line"] + 12
            d.rounded_rectangle([x + (cw - tw) / 2, cy, x + (cw + tw) / 2, cy + th], min(27, th // 2), fill=acc)
            ty = cy + 6
            for ln in lines:
                d.text((x + cw / 2, ty + L["line"] / 2), ln, font=f, fill=white, anchor="mm")
                ty += L["line"]
        im.paste(_block(photos, cw - (bw + pad) * 2, ph), (x + bw + pad, y + bw + pad + capt))
        return
    frame = _block(photos, cw - (bw + pad) * 2, ph)
    if style == "c":   # 둥근 모서리 사진
        m = Image.new("L", frame.size, 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, frame.width - 1, frame.height - 1], 16, fill=255)
        im.paste(frame, (x + bw + pad, y + bw + pad), m)
    else:
        im.paste(frame, (x + bw + pad, y + bw + pad))
    cy = y + bw + pad + ph + L["cap_pad"]
    for ln in lines:
        d.text((x + cw / 2, cy + L["line"] / 2), ln, font=cap_font, fill=ink, anchor="mm")
        cy += L["line"]


# ───── f~i: 배경 효과(한 모양에 1~2가지)로 고급스럽게, 모두 가운데 맞춤·좌우 대칭, 글자 크게(40~50대 손님).
# 배경 효과는 늘 사진 뒤에만 그린다 (사진 위를 덮는 것은 없음). 옵션이 많아 여러 장이 되면 한 장으로 길게 그린 뒤
# 줄 사이에서 잘라, 이어 붙였을 때 배경이 끊기지 않는다.
FRESH = ("f", "g", "h", "i")
FRESH_LOOK = dict(side=44, gap=28, row_gap=36, pad=16, cap=40, line=54, cap_pad=20, head=256, top=14, foot=118)


def _hd(style):
    """f~i 위 머리 높이 (g는 큰 배경 글자 자리만큼 더 큼)."""
    return 350 if style == "g" else FRESH_LOOK["head"]


def _on(c):
    """색 c 위에 읽기 좋은 글자색 (밝은 색이면 검정)."""
    return (20, 20, 20) if c[0] * .299 + c[1] * .587 + c[2] * .114 > 175 else (255, 255, 255)


def _deep(acc, t=.45):
    """흰 바탕에서 또렷한 강조색 (아주 밝은 색이면 어둡게)."""
    lum = acc[0] * .299 + acc[1] * .587 + acc[2] * .114
    return _mix(acc, (0, 0, 0), t) if lum > 150 else acc


def _block(photos, w, h, gap=0):
    """같은 줄 칸끼리 사진 자리 크기가 같게: 사진(들)을 w×h 판 가운데에 두고, 남는 위·아래는 사진 맨 위·아래 줄 색을
    이어 채움 (흰 빈 데가 보이지 않게). 사진을 덮거나 자르지 않음."""
    from PIL import Image
    frame = Image.new("RGB", (w, h), _edge(photos[0]))
    py = (h - (sum(p.height for p in photos) + gap * (len(photos) - 1))) // 2
    if len(photos) == 1 and photos[0].width >= w - 2 and py > 0:
        p0 = photos[0]
        k = max(1, p0.height // 60)
        def strip(a, b):   # 그 줄들의 색을 가로로 부드럽게 (잡티가 세로 줄무늬로 늘어나지 않게)
            return p0.crop((0, a, p0.width, b)).resize((max(1, p0.width // 12), 1), Image.BOX).resize((p0.width, 1), Image.BILINEAR)
        frame.paste(strip(0, k).resize((w, py)), (0, 0))
        frame.paste(strip(p0.height - k, p0.height).resize((w, h - py - p0.height)), (0, py + p0.height))
    for p in photos:
        frame.paste(p, ((w - p.width) // 2, py))
        py += p.height + gap
    return frame


def _edge(p):
    """사진 가장자리 평균색 (사진보다 넓은 자리를 이 색으로 채워 빈 데가 보이지 않게)."""
    from PIL import ImageStat
    w, h = p.size
    k = max(1, min(w, h) // 40)
    strips = [p.crop((0, 0, w, k)), p.crop((0, h - k, w, h)), p.crop((0, 0, k, h)), p.crop((w - k, 0, w, h))]
    m = [ImageStat.Stat(s).mean for s in strips]
    return tuple(round(sum(c[i] for c in m) / 4) for i in range(3))


def _fit(p, w, hmax):
    from PIL import Image
    s = min(w / p.width, hmax / p.height)
    return p.resize((max(1, round(p.width * s)), max(1, round(p.height * s))), Image.LANCZOS)


def _render_fresh(box, style, color, fetch, store):
    from PIL import Image, ImageDraw
    L = FRESH_LOOK
    acc = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    side, gap, pad, row_gap = L["side"], L["gap"], L["pad"], L["row_gap"]
    cw = (W - side * 2 - gap) // 2 if len(box["cards"]) > 1 else 600   # 옵션이 하나면 크게 가운데
    inner = cw - pad * 2
    cap_font = _font(L["cap"], True)
    cards = []
    for srcs, cap in box["cards"]:
        photos = [_fit(_photo(fetch(u)), inner, round(inner * 1.5)) for u in srcs] or [Image.new("RGB", (inner, inner), (238, 240, 243))]
        cards.append((photos, _wrap(cap, cap_font, inner - 16) if cap else []))
    rows = [cards[i:i + 2] for i in range(0, len(cards), 2)]
    geo, y = [], _hd(style) + L["top"]
    for row in rows:
        ph = max(sum(p.height for p in c[0]) + 10 * (len(c[0]) - 1) for c in row)
        nl = max(len(c[1]) for c in row)
        capt = nl * L["line"] + L["cap_pad"] * 2 if nl else pad
        geo.append((y, ph, capt))
        y += pad + ph + capt + row_gap
    height = y - row_gap + 40 + L["foot"]
    im = _fresh_bg(style, acc, height, geo)
    d = ImageDraw.Draw(im)
    _fresh_head(d, style, acc, box.get("title") or "옵션 선택", len(cards), store)
    if style == "h":   # 칸 그림자 (겹친 판 느낌)
        _shadows(im, [(_col_x(len(row), col, cw, side, gap), gy, cw, pad + ph + capt)
                      for row, (gy, ph, capt) in zip(rows, geo) for col in range(len(row))], _mix(acc, (0, 0, 0), .7))
        d = ImageDraw.Draw(im)
    for row, (gy, ph, capt) in zip(rows, geo):
        for col, (photos, lines) in enumerate(row):
            _fresh_card(im, d, style, acc, _col_x(len(row), col, cw, side, gap), gy, cw, ph, capt, photos, lines, cap_font)
    _fresh_foot(d, style, acc, height, store)
    # 2열 × ROWS_PER_IMAGE줄마다 줄 사이에서 자름
    cuts = [0] + [geo[k][0] - row_gap // 2 for k in range(ROWS_PER_IMAGE, len(geo), ROWS_PER_IMAGE)] + [height]
    return [_jpeg(im.crop((0, a, W, b))) for a, b in zip(cuts, cuts[1:])]


def _vgrad(size, stops):
    """세로 그라데이션 RGB 그림. stops = [(y, 색), ...] (y 오름차순)."""
    from PIL import Image
    w, h = size
    col = Image.new("RGB", (1, h))
    px = col.load()
    for yy in range(h):
        for (y0, c0), (y1, c1) in zip(stops, stops[1:]):
            if yy <= y1 or (y1 == stops[-1][0]):
                t = 0 if y1 == y0 else min(1, max(0, (yy - y0) / (y1 - y0)))
                t = t * t * (3 - 2 * t)   # 부드럽게
                px[0, yy] = _mix(c0, c1, t)
                break
    return col.resize((w, h))


def _bokeh(im, spots, blur):
    """빛 망울: spots = [(x, y, r, (r,g,b,a)), ...] 를 좌우 대칭으로 흐리게 겹쳐 그림."""
    from PIL import Image, ImageDraw, ImageFilter
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for x, y, r, c in spots:
        for cx in (x, W - x):
            d.ellipse([cx - r, y - r, cx + r, y + r], fill=c)
            if blur < 6:   # 가까운 망울: 가장자리가 살짝 밝은 테
                d.ellipse([cx - r, y - r, cx + r, y + r], outline=c[:3] + (min(255, c[3] + 40),), width=2)
    im.alpha_composite(lay.filter(ImageFilter.GaussianBlur(blur)))


def _shadows(im, rects, col):
    from PIL import Image, ImageDraw, ImageFilter
    m = Image.new("L", im.size, 0)
    d = ImageDraw.Draw(m)
    for x, y, w, h in rects:
        d.rounded_rectangle([x + 2, y + 12, x + w - 2, y + h + 14], 24, fill=70)
    m = m.filter(ImageFilter.GaussianBlur(14))
    im.paste(Image.new("RGB", im.size, col), (0, 0), m)


def _fresh_bg(style, acc, H, geo):
    import random
    from PIL import Image, ImageDraw, ImageFilter
    white = (255, 255, 255)
    hd = _hd(style)
    rnd = random.Random(7)
    if style == "f":   # 빛 망울 + 그라데이션: 위는 진한 강조색 → 아래로 옅게
        im = _vgrad((W, H), [(0, _mix(acc, (0, 0, 0), .18)), (hd - 30, acc), (hd + 260, _mix(acc, white, .84)),
                             (H, _mix(acc, white, .93))]).convert("RGBA")
        far = [(rnd.randint(30, 470), rnd.randint(-20, hd + 80), rnd.randint(40, 90), (255, 255, 255, rnd.randint(22, 40))) for _ in range(7)]
        near = [(rnd.randint(20, 290), rnd.randint(10, hd - 10), rnd.randint(8, 26), (255, 255, 255, rnd.randint(45, 85))) for _ in range(10)]
        low = [(rnd.randint(6, 34), rnd.randint(hd + 200, max(hd + 201, H - FRESH_LOOK["foot"] - 20)), rnd.randint(10, 26),
                acc + (rnd.randint(40, 70),)) for _ in range(max(4, H // 260))]
        _bokeh(im, far, 16)
        _bokeh(im, near, 3)
        _bokeh(im, low, 4)
        return im.convert("RGB")
    if style == "g":   # 종이 질감 + 큰 배경 글자
        import numpy as np
        base = np.array(_mix((250, 247, 240), acc, .03), dtype=np.float32)
        fine = np.asarray(Image.effect_noise((W, H), 30), dtype=np.float32) - 128
        cloud = np.asarray(Image.effect_noise((W // 14 + 1, H // 14 + 1), 60).resize((W, H), Image.BICUBIC)
                           .filter(ImageFilter.GaussianBlur(6)), dtype=np.float32) - 128
        arr = base[None, None, :] + (fine * .09 + cloud * .07)[:, :, None]
        im = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"), "RGB")
        d = ImageDraw.Draw(im, "RGBA")
        for _ in range(H // 3):   # 종이 섬유
            x, y = rnd.randint(0, W), rnd.randint(0, H)
            dx, dy = rnd.randint(-14, 14), rnd.randint(-5, 5)
            d.line([x, y, x + dx, y + dy], fill=(120, 105, 80, rnd.randint(10, 22)), width=1)
        # 큰 배경 글자 (맨 위 가운데, 연하게 — 그 아래에 제목이 옴)
        d.text((W / 2, 104), "OPTION", font=_font(176, True), fill=_mix(acc, (250, 247, 240), .84) + (255,), anchor="mm")
        im = im.convert("RGBA")
        return im.convert("RGB")
    if style == "h":   # 겹친 색면: 진한 판 뒤로 옅은 판이 살짝 비침, 그 아래 옅은 바탕
        im = Image.new("RGB", (W, H), _mix(acc, white, .94))
        d = ImageDraw.Draw(im)
        first_ph = geo[0][1] if geo else 200
        b = hd + FRESH_LOOK["top"] + round(first_ph * .45)
        d.rounded_rectangle([24, -40, W - 24, b + 30], 40, fill=_mix(acc, white, .6))
        d.rounded_rectangle([0, -40, W, b], 48, fill=acc)
        d.rectangle([0, -40, W, b - 60], fill=acc)
        return im
    # i: 점무늬(하프톤) + 그라데이션
    im = _vgrad((W, H), [(0, _mix(acc, white, .93)), (hd + 300, (255, 255, 255)), (H - 300, (255, 255, 255)),
                         (H, _mix(acc, white, .90))])
    d = ImageDraw.Draw(im)
    dot = _mix(acc, white, .5)
    sp, R = 22, 340   # 네 귀퉁이에서 가운데로 작아지는 점 (가운데 글자 자리는 비움, 좌우 대칭)
    for k, yy in enumerate(range(sp // 2, H, sp)):
        off = sp / 2 if k % 2 else 0
        for j in range(-24, 25):
            xx = W / 2 + j * sp + off
            if not -10 < xx < W + 10:
                continue
            dx = min(xx, W - xx)
            top = yy < H / 2
            t = 1 - math.hypot(dx, yy if top else H - yy) / (R if top else 150)
            if t <= .08:
                continue
            r = 7 * t ** 1.2
            d.ellipse([xx - r, yy - r, xx + r, yy + r], fill=dot)
    return im


def _fresh_head(d, style, acc, title, n, store):
    hd = _hd(style)
    on = _on(acc)
    ink, gray = (24, 24, 28), (96, 98, 104)
    if style in ("f", "h"):
        c_store, c_title, c_sub = _mix(on, acc, .2), on, _mix(on, acc, .25)
    elif style == "g":
        c_store, c_title, c_sub = _deep(acc), ink, gray
    else:
        c_store, c_title, c_sub = _deep(acc), ink, gray
    tf = _font(60, True)
    title = _ellipsis(title, tf, W - 120)
    if style == "g":   # 큰 글자 아래: 제목 → 스토어 이름 → 안내
        ys = (262, 208, 312) if store else (None, 214, 284)
    else:
        ys = (62, 138, 204) if store else (None, 108, 178)
    if store:
        sf = _font(32, True)
        name = _ellipsis(store, sf, W - 300)
        nw = sf.getlength(name)
        d.text((W / 2, ys[0]), name, font=sf, fill=c_store, anchor="mm")
        for sgn in (-1, 1):   # 이름 양옆 짧은 선 (좌우 대칭)
            x0 = W / 2 + sgn * (nw / 2 + 18)
            d.line([x0, ys[0], x0 + sgn * 44, ys[0]], fill=c_store, width=3)
    d.text((W / 2, ys[1]), title, font=tf, fill=c_title, anchor="mm")
    sub = f"총 {n}종 · 사진과 옵션 이름을 확인해 주세요"
    d.text((W / 2, ys[2]), sub, font=_font(32, False), fill=c_sub, anchor="mm")
    if style == "i":   # 제목 아래 가운데 강조색 짧은 막대
        d.rounded_rectangle([W / 2 - 36, hd - 8, W / 2 + 36, hd], 4, fill=_deep(acc, .3))


def _fresh_card(im, d, style, acc, x, y, cw, ph, capt, photos, lines, cap_font):
    from PIL import Image, ImageDraw
    L = FRESH_LOOK
    pad, white, ink = L["pad"], (255, 255, 255), (24, 24, 28)
    h = pad + ph + capt
    r = 22
    if style == "g":   # 흰 칸 + 아래 강조색 이름 띠
        d.rounded_rectangle([x, y, x + cw - 1, y + h - 1], r, fill=acc)
        d.rounded_rectangle([x, y, x + cw - 1, y + pad + ph + pad], r, fill=white, corners=(True, True, False, False))
        d.rounded_rectangle([x, y, x + cw - 1, y + h - 1], r, outline=_mix(acc, (0, 0, 0), .15), width=2)
        txt = _on(acc)
    elif style == "i":
        d.rounded_rectangle([x, y, x + cw - 1, y + h - 1], r, fill=white, outline=acc, width=4)
        d.rounded_rectangle([x + 4, y + pad + ph + pad - 2, x + cw - 5, y + h - 5], r - 4, fill=_mix(acc, white, .9),
                            corners=(False, False, True, True))
        txt = ink
    else:   # f, h: 흰 칸
        d.rounded_rectangle([x, y, x + cw - 1, y + h - 1], r, fill=white,
                            outline=_mix(acc, white, .55) if style == "f" else None, width=2)
        txt = ink
    frame = _block(photos, cw - pad * 2, ph, 10)
    m = Image.new("L", frame.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, frame.width - 1, ph - 1], 12, fill=255)
    im.paste(frame, (x + pad, y + pad), m)
    if not lines:
        return
    cy0 = y + pad + ph + (pad if style in ("g", "i") else 0)
    if style in ("f", "h"):   # 사진과 이름 사이 가운데 짧은 강조색 선
        d.rounded_rectangle([x + cw / 2 - 28, cy0 + 6, x + cw / 2 + 28, cy0 + 11], 3, fill=_deep(acc, .3))
    area = y + h - cy0 - (0 if style in ("g", "i") else 4)
    th = len(lines) * L["line"]
    ty = cy0 + (area - th) / 2 + (4 if style in ("f", "h") else 0)
    for ln in lines:
        d.text((x + cw / 2, ty + L["line"] / 2), ln, font=cap_font, fill=txt, anchor="mm")
        ty += L["line"]


def _fresh_foot(d, style, acc, H, store):
    fh = FRESH_LOOK["foot"]
    y = H - fh / 2 - 6
    c = _mix(acc, (0, 0, 0), .35) if style != "h" else _deep(acc, .4)
    if style == "f":
        c = _deep(acc, .5)
    msg = "주문하실 때 옵션 이름을 한 번 더 확인해 주세요"
    f = _font(30, False)
    d.text((W / 2, y), msg, font=f, fill=c, anchor="mm")
    tw = f.getlength(msg)
    for sgn in (-1, 1):
        cx = W / 2 + sgn * (tw / 2 + 26)
        d.ellipse([cx - 4, y - 4, cx + 4, y + 4], fill=_deep(acc, .3))
