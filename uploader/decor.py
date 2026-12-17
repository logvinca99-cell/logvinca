"""스토어 꾸미기 (스토어 템플릿 창, 스토어마다 · 모두 기본 꺼짐).

1. 썸네일 테두리 강조선: 대표·추가 이미지 안에 직접 그림 (두께는 1000px 기준).
2. 썸네일 글자 워터마크: 사진 전체에 아주 연한 글자 (사선 반복 · 가운데 한 줄 · 가장자리 띠 · 큰 글씨).
   (설정의 '로고 워터마크'(watermark.py, 모서리 작은 표시)와 따로 — 둘 다 켜면 둘 다 들어감)
3. 상단·하단 글: 제목·본문을 860px JPG 그림으로 그려 상세 맨 위·맨 아래에 (네이버는 상세의 글자 꾸밈을 지우므로 그림으로).
4. 상세 중간 워터마크: 상세 가운데쯤 사진과 사진 사이에 860px 띠 그림 1장 (상품 사진 위에는 절대 안 그림).

스토어 대표색(stores.tpl_brand): 꾸미기의 모든 색 칸(테두리·글자 워터마크·상단·하단 글 배경/글자·중간 워터마크)과
옵션표 강조색은 기본이 '대표색'(값 "brand", 테두리·옵션표는 빈칸도 대표색)이라 대표색을 바꾸면 함께 바뀐다. 다른 색을 고른 칸은 그대로.
대표색을 안 정한 스토어는 설정의 공통 옵션표 색 → 업스타 초록.

설정은 stores.tpl_deco(JSON) 한 칸. 그린 그림은 JPG(약 300KB 이하)이고, 설정·글자가 바뀌어야만 다시 그려 올린다
(네이버 이미지 기억 키에 설정 해시를 넣음 → 바꾸면 다음 등록부터 새 그림).
'정품'(正品·진품 등)이라는 말은 글자 워터마크·중간 워터마크에 넣을 수 없다 (상표·허위 표시 걱정).
"""

import hashlib
import io
import json
import math
import re

from . import config

VER = "1"            # 그리는 방법을 바꾸면 올려 둔 그림을 다시 만들도록 해시에 넣음
MAX_BYTES = 300_000  # 새로 만드는 그림은 이 크기 안쪽 JPG
BAND_W = 860         # 상세 너비

BORDER_SHAPES = ("solid", "double", "frame", "corner", "round")
TARGETS = ("rep", "all", "extra")     # 대표만 · 대표+추가 · 추가만
TWM_STYLES = ("tile", "center", "band", "huge")
FONTS = ("bold", "regular")
TEXT_SIZES = {"s": (34, 20), "m": (40, 23), "l": (48, 26), "xl": (58, 30)}   # 제목·본문 글자 크기 (860px 기준)
ALIGNS = ("left", "center", "right")
BGS = ("band", "none", "lines")
MID_SHAPES = ("line", "diag", "stamp")
PART_MODES = ("none", "image", "text")

BRAND = "brand"      # 색 칸 값: 스토어 대표색을 따름 (대표색을 바꾸면 같이 바뀜)
GREEN = "#03A94D"

DEFAULTS = {
    "border": {"on": False, "t": 8, "color": "", "shape": "solid", "target": "rep"},   # color '' = 대표색
    "twm": {"on": False, "style": "tile", "text": "", "op": 5, "angle": -30, "size": 100, "font": "bold",
            "color": "", "target": "rep"},   # color '' = 자동(사진 밝기에 맞춤) · "brand" = 대표색
    "top": {"mode": "", "title": "", "body": "", "size": "l", "bold": True, "align": "center", "bg": "band",
            "bgc": BRAND, "fg": "#FFFFFF", "pad": 56},
    "bottom": {"mode": "", "title": "", "body": "", "size": "m", "bold": True, "align": "left", "bg": "band",
               "bgc": BRAND, "fg": "#FFFFFF", "pad": 56},
    "mid": {"on": False, "text": "", "sub": "", "op": 12, "shape": "line", "h": 170, "color": BRAND},
}

# '정품' 금지: 띄어쓰기·기호를 빼고 봄 (정 품, 정.품, 正品, 진품, 眞品 …)
_BANNED = ("정품", "正品", "진품", "真品", "眞品", "GENUINE", "AUTHENTIC")


def banned_word(text):
    """금지된 말이 있으면 그 말, 없으면 ''."""
    s = re.sub(r"[\W_]+", "", str(text or ""), flags=re.UNICODE).upper()
    for w in _BANNED:
        if w in s:
            return w
    return ""


class DecoError(ValueError):
    pass


def _hex(v, default=""):
    v = str(v or "").strip()
    if v and len(v) == 4 and v[0] == "#":
        v = "#" + "".join(c * 2 for c in v[1:])
    if len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:]):
        return v.upper()
    return default


def _col(v, default=""):
    """색 칸: 'brand'(대표색) 또는 #RRGGBB, 아니면 default."""
    return BRAND if str(v or "").strip().lower() == BRAND else _hex(v, default)


def _num(v, lo, hi, d):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return d
    if not math.isfinite(x):
        return d
    return min(hi, max(lo, x))


def normalize(raw):
    """저장된/보낸 값 → 빈칸을 기본값으로 채우고 범위·목록 안으로 맞춘 dict (검사는 check)."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except ValueError:
            raw = {}
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    b = {**DEFAULTS["border"], **(raw.get("border") or {})}
    bc = _col(b["color"])
    out["border"] = {"on": bool(b["on"]), "t": int(round(_num(b["t"], 2, 24, 8))), "color": "" if bc == BRAND else bc,   # '' = 대표색
                     "shape": b["shape"] if b["shape"] in BORDER_SHAPES else "solid",
                     "target": b["target"] if b["target"] in TARGETS else "rep"}
    t = {**DEFAULTS["twm"], **(raw.get("twm") or {})}
    out["twm"] = {"on": bool(t["on"]), "style": t["style"] if t["style"] in TWM_STYLES else "tile",
                  "text": str(t["text"] or "").strip()[:40], "op": round(_num(t["op"], 2, 20, 5), 1),
                  "angle": int(round(_num(t["angle"], -60, 60, -30))), "size": int(round(_num(t["size"], 50, 200, 100))),
                  "font": t["font"] if t["font"] in FONTS else "bold", "color": _col(t["color"]),
                  "target": t["target"] if t["target"] in TARGETS else "rep"}
    for part in ("top", "bottom"):
        p = {**DEFAULTS[part], **(raw.get(part) or {})}
        out[part] = {"mode": p["mode"] if p["mode"] in PART_MODES else "",
                     "title": str(p["title"] or "").strip()[:60], "body": str(p["body"] or "").replace("\r", "").strip()[:600],
                     "size": p["size"] if p["size"] in TEXT_SIZES else DEFAULTS[part]["size"], "bold": bool(p["bold"]),
                     "align": p["align"] if p["align"] in ALIGNS else "center", "bg": p["bg"] if p["bg"] in BGS else "band",
                     "bgc": _col(p["bgc"], DEFAULTS[part]["bgc"]), "fg": _col(p["fg"], DEFAULTS[part]["fg"]),
                     "pad": int(round(_num(p["pad"], 16, 120, 56)))}
    m = {**DEFAULTS["mid"], **(raw.get("mid") or {})}
    out["mid"] = {"on": bool(m["on"]), "text": str(m["text"] or "").strip()[:30], "sub": str(m["sub"] or "").strip()[:40],
                  "op": round(_num(m["op"], 4, 40, 12), 1), "shape": m["shape"] if m["shape"] in MID_SHAPES else "line",
                  "h": int(round(_num(m["h"], 100, 400, 170))), "color": _col(m["color"], BRAND)}
    return out


def check(d, store_name=""):
    """저장 전에 확인: 금지된 말이 있으면 DecoError (손님에게 보일 글자만)."""
    for what, txt in (("글자 워터마크", d["twm"]["text"] or (store_name if d["twm"]["on"] else "")),
                      ("상세 중간 워터마크", d["mid"]["text"] or (store_name if d["mid"]["on"] else "")),
                      ("상세 중간 워터마크 둘째 줄", d["mid"]["sub"])):
        w = banned_word(txt)
        if w:
            raise DecoError(f"{what}에는 '{w}'이라는 말을 넣을 수 없습니다 — 네이버에서 허위·과장 표시로 막힐 수 있어요. "
                            "스토어 이름이나 'OFFICIAL STORE'처럼 써 주세요.")
    return d


def of(store):
    return normalize((store or {}).get("tpl_deco") or "")


def brand(store, cfg=None):
    """스토어 대표색: 템플릿에서 정한 대표색 → 설정 공통 옵션표 색 → 업스타 초록."""
    store = store or {}
    if _hex(store.get("tpl_brand")):
        return _hex(store.get("tpl_brand"))
    cfg = cfg if cfg is not None else config.load()
    return _hex(cfg.get("option_table_color")) or GREEN


accent = brand   # 예전 이름


def resolved(d, store, cfg=None):
    """꾸미기 값 d의 'brand'(대표색) 칸을 실제 색(#RRGGBB)으로 바꾼 사본 — 그릴 때·이미지 기억 키에 씀
    (대표색을 바꾸면 키가 바뀌어 다음 등록부터 새 그림). 테두리 빈칸도 대표색, 글자 워터마크 빈칸은 자동 그대로."""
    c = brand(store, cfg)
    out = {k: dict(v) if isinstance(v, dict) else v for k, v in d.items()}
    pick = lambda v: c if v == BRAND else v   # noqa: E731
    out["border"]["color"] = pick(out["border"]["color"]) or c
    out["twm"]["color"] = pick(out["twm"]["color"])
    for part in ("top", "bottom"):
        out[part]["bgc"], out[part]["fg"] = pick(out[part]["bgc"]), pick(out[part]["fg"])
    out["mid"]["color"] = pick(out["mid"].get("color") or BRAND)
    return out


def drawn(store, cfg=None):
    """그릴 때 쓰는 꾸미기 값 (대표색을 실제 색으로)."""
    return resolved(of(store), store, cfg)


def _h(*parts):
    return hashlib.md5(json.dumps([VER, *parts], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:10]


def _rgb(h):
    h = _hex(h, "#000000")
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


# ───────────── 글꼴

_fonts = {}


def font(size, bold=True):
    from PIL import ImageFont
    from . import optimage
    k = (int(size), bool(bold))
    if k not in _fonts:
        lst = ([config.load().get("wm_font")] if bold else []) + (optimage.BOLD if bold else optimage.REGULAR)
        for f in lst:
            if f:
                try:
                    _fonts[k] = ImageFont.truetype(f, int(size))
                    break
                except OSError:
                    continue
        else:
            raise DecoError("한글 글꼴(맑은 고딕)을 찾지 못해 글 그림을 만들 수 없습니다.")
    return _fonts[k]


def jpeg(im, limit=MAX_BYTES):
    """RGB 그림 → JPG 바이트 (limit 안쪽이 되도록 화질을 낮추고, 그래도 크면 조금 줄임)."""
    im = im.convert("RGB")
    for _ in range(4):
        for q in (90, 84, 78, 72, 66):
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=q, optimize=True, progressive=True)
            if buf.tell() <= limit:
                return buf.getvalue()
        im = im.resize((max(1, int(im.width * .85)), max(1, int(im.height * .85))))
    return buf.getvalue()


# ───────────── 1. 썸네일 테두리

def draw_border(im, b, color):
    """im(RGB)에 테두리를 그려 돌려줌. b = normalize()['border'], color = '#RRGGBB'."""
    from PIL import Image, ImageDraw
    W, H = im.size
    s = min(W, H) / 1000
    t = max(1, round(b["t"] * s))
    c = _rgb(color)
    d = ImageDraw.Draw(im)
    shape = b["shape"]
    if shape == "solid":
        d.rectangle([0, 0, W - 1, H - 1], outline=c, width=t)
    elif shape == "double":
        o, gap, i = max(1, round(t * .55)), max(1, round(t * .45)), max(1, round(t * .3))
        d.rectangle([0, 0, W - 1, H - 1], outline=c, width=o)
        k = o + gap
        d.rectangle([k, k, W - 1 - k, H - 1 - k], outline=c, width=i)
    elif shape == "frame":   # 액자: 가장자리에서 조금 안쪽에 선 (바깥은 흰 여백)
        m = max(2, round(30 * s))
        d.rectangle([m, m, W - 1 - m, H - 1 - m], outline=c, width=t)
    elif shape == "corner":   # 네 모서리만 L자
        L = max(t * 2, round(180 * s))
        for (x, y, dx, dy) in ((0, 0, 1, 1), (W - 1, 0, -1, 1), (0, H - 1, 1, -1), (W - 1, H - 1, -1, -1)):
            xs = sorted([x, x + dx * L]); ys = sorted([y, y + dy * (t - 1)])
            d.rectangle([xs[0], ys[0], xs[1], ys[1]], fill=c)
            xs = sorted([x, x + dx * (t - 1)]); ys = sorted([y, y + dy * L])
            d.rectangle([xs[0], ys[0], xs[1], ys[1]], fill=c)
    elif shape == "round":   # 둥근 모서리: 바깥 모서리는 흰색으로
        r = max(t * 2, round(60 * s))
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H - 1], radius=r, fill=255)
        white = Image.new("RGB", im.size, (255, 255, 255))
        im = Image.composite(im, white, mask)
        d = ImageDraw.Draw(im)
        h = t / 2
        d.rounded_rectangle([h, h, W - 1 - h, H - 1 - h], radius=max(1, r - h), outline=c, width=t)
    return im


# ───────────── 2. 썸네일 글자 워터마크

def auto_color(im):
    """밝은 바탕 → 진회색, 어두운 바탕 → 연회색."""
    from PIL import ImageStat
    lum = ImageStat.Stat(im.convert("L").resize((64, 64))).mean[0]
    return (70, 70, 70) if lum >= 110 else (232, 232, 232)


def _text_img(text, f, rgba):
    from PIL import Image, ImageDraw
    box = ImageDraw.Draw(Image.new("RGBA", (1, 1))).textbbox((0, 0), text, font=f)
    w, h = box[2] - box[0], box[3] - box[1]
    pad = max(2, h // 6)
    im = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((pad - box[0], pad - box[1]), text, font=f, fill=rgba)
    return im


def _fit(text, bold, target_w, max_h):
    """글자 폭이 target_w쯤 되는 글꼴 (높이 max_h 넘지 않게)."""
    size = 40
    w = font(size, bold).getlength(text) or 1
    size = max(8, min(int(size * target_w / w), int(max_h)))
    return font(size, bold)


def draw_twm(im, t, text):
    """im(RGB)에 글자 워터마크를 그려 돌려줌. t = normalize()['twm']."""
    from PIL import Image, ImageDraw
    text = (text or "").strip()
    if not text or banned_word(text):
        return im
    W, H = im.size
    S = min(W, H)
    k = t["size"] / 100
    col = _rgb(t["color"]) if t["color"] else auto_color(im)
    a = int(255 * t["op"] / 100)
    bold = t["font"] == "bold"
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    st = t["style"]
    if st == "tile":   # 사선 반복
        f = font(max(10, int(S * .045 * k)), bold)
        one = _text_img(text, f, (*col, a))
        D = int(math.hypot(W, H)) + one.width * 2
        big = Image.new("RGBA", (D, D), (0, 0, 0, 0))
        gx, gy = int(one.width + S * .09 * k), int(one.height + S * .12 * k)
        for row, y in enumerate(range(0, D, gy)):
            off = (gx // 2) if row % 2 else 0
            for x in range(-gx + off, D, gx):
                big.alpha_composite(one, (x, y))
        big = big.rotate(-t["angle"], resample=Image.BICUBIC)
        layer.alpha_composite(big, (-(D - W) // 2, -(D - H) // 2))
    elif st in ("center", "huge"):   # 가운데 한 줄 · 큰 글씨
        frac = .62 if st == "center" else .92
        f = _fit(text, bold, S * frac * (k if st == "center" else min(k, 1.15)), S * (.16 if st == "center" else .42) * k)
        one = _text_img(text, f, (*col, a)).rotate(-t["angle"], resample=Image.BICUBIC, expand=True)
        if one.width > W or one.height > H:   # 돌려서 넘치면 줄임
            r = min(W / one.width, H / one.height) * .98
            one = one.resize((max(1, int(one.width * r)), max(1, int(one.height * r))), Image.LANCZOS)
        layer.alpha_composite(one, ((W - one.width) // 2, (H - one.height) // 2))
    elif st == "band":   # 가장자리 띠 (아래쪽, 글자를 반복)
        bh = max(14, int(S * .075 * k))
        d = ImageDraw.Draw(layer)
        d.rectangle([0, H - bh, W, H], fill=(*col, min(255, int(a * 1.2))))
        f = font(max(8, int(bh * .46)), bold)
        ta = min(230, int(a * 5))
        txt = "   ·   ".join([text] * 12)
        tw = f.getlength(txt)
        x = (W - tw) / 2
        bb = d.textbbox((0, 0), "가", font=f)
        d.text((x, H - bh + (bh - (bb[3] - bb[1])) / 2 - bb[1]), txt, font=f, fill=(*col, ta))
    out = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
    return out


# ───────────── 대표·추가 이미지에 넣기 (엔진이 부름)

def _targets(target, thumbs):
    return set({"rep": thumbs[:1], "all": thumbs, "extra": thumbs[1:]}[target])


def decorate(im, d, store, role="rep"):
    """미리보기용: 그릴 값 d(resolved)의 글자 워터마크·테두리 중 role(rep·extra)에 들어가는 것을 올릴 때와 같은 순서로 그림."""
    t, b = d["twm"], d["border"]
    ttext = (t.get("text") or (store or {}).get("name") or "").strip()
    if t["on"] and ttext and not banned_word(ttext) and role in _role_set(t["target"]):
        im = draw_twm(im, t, ttext)
    if b["on"] and role in _role_set(b["target"]):
        im = draw_border(im, b, b["color"])
    return im


def _role_set(target):
    return {"rep": {"rep"}, "all": {"rep", "extra"}, "extra": {"extra"}}[target]


def square_pad(im):
    """직사각형 사진 → 흰색으로 양옆(또는 위아래)을 채운 정사각형 (사진은 가운데, 줄이지 않음). 정사각형이면 그대로."""
    from PIL import Image
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, (0, 0), im)
        im = bg
    im = im.convert("RGB")
    if im.width == im.height:
        return im
    side = max(im.width, im.height)
    bg = Image.new("RGB", (side, side), (255, 255, 255))
    bg.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    return bg


def thumb_plan(cfg, store, thumbs):
    """엔진 _images의 wm 인자 (손볼 원본 주소들, fn(data, u), 주소별 서명) 또는 None(사진 없음).
    대표·추가 이미지 전부: 직사각형이면 먼저 흰 여백으로 정사각형 → 로고 워터마크(설정에서 켬)·글자 워터마크·테두리(스토어 템플릿에서 켬)."""
    from . import watermark
    thumbs = list(thumbs or [])
    if not thumbs:
        return None
    logo = watermark.enabled(cfg)
    lset = set(thumbs if cfg.get("wm_scope") == "all" else thumbs[:1]) if logo else set()
    lsig = watermark.signature(cfg, store) if logo else ""
    d = drawn(store, cfg)
    b = d["border"] if d["border"]["on"] else None
    t = d["twm"] if d["twm"]["on"] else None
    ttext = ((t or {}).get("text") or (store or {}).get("name") or "").strip()
    if t and (not ttext or banned_word(ttext)):
        t = None
    bset = _targets(b["target"], thumbs) if b else set()
    tset = _targets(t["target"], thumbs) if t else set()
    color = b["color"] if b else ""
    bsig, tsig = (_h("b", of(store)["border"], color) if b else ""), (_h("t", t, ttext) if t else "")
    # 서명: 정사각형 맞춤(sq1)이 들어간 뒤의 그림이라 예전 기억과 따로 (예전 그림을 다시 쓰지 않음)
    sig = {u: _h("sq1", lsig if u in lset else "", bsig if u in bset else "", tsig if u in tset else "") for u in thumbs}

    def fn(data, u):
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        square = im.width == im.height and im.mode not in ("RGBA", "LA", "P")
        if square and data[:3] == b"\xff\xd8\xff" and u not in lset and u not in bset and u not in tset:
            return data   # 이미 정사각형이고 꾸밀 것도 없음 → 원래 그림 그대로 (다시 압축하지 않음)
        im = square_pad(im)
        if u in lset:
            data = watermark.apply(jpeg(im), store, cfg)
            if u not in bset and u not in tset:
                return data
            im = Image.open(io.BytesIO(data)).convert("RGB")
        if u in tset:
            im = draw_twm(im, t, ttext)
        if u in bset:
            im = draw_border(im, b, color)
        return jpeg(im)
    return set(thumbs), fn, sig


# ───────────── 3. 상단·하단 글 그림

def _wrap(text, f, width):
    out = []
    for para in str(text or "").split("\n"):
        para = para.rstrip()
        if not para:
            out.append("")
            continue
        line = ""
        for word in re.split(r"(\s+)", para):
            if f.getlength(line + word) <= width or not line:
                line += word
                while f.getlength(line) > width and len(line) > 1:   # 한 낱말이 너무 길면 글자 단위로
                    cut = len(line)
                    while cut > 1 and f.getlength(line[:cut]) > width:
                        cut -= 1
                    out.append(line[:cut])
                    line = line[cut:]
            else:
                out.append(line.rstrip())
                line = word.lstrip()
        out.append(line.rstrip())
    while out and not out[-1]:
        out.pop()
    return out


def part_on(d, part, has_images=False):
    """그 칸에 무엇이 들어가나: 'text' · 'image' · ''(없음)."""
    p = d[part]
    mode = p["mode"] or ("image" if has_images else "none")
    if mode == "text" and (p["title"] or p["body"]):
        return "text"
    if mode == "image":
        return "image"
    return ""


def band_key(p, store_name=""):
    return _h("band", p)


def render_band(p):
    """상단·하단 글 → (JPG 바이트, (가로, 세로)). p = normalize()['top'|'bottom']."""
    from PIL import Image, ImageDraw
    W = BAND_W
    ts, bs = TEXT_SIZES[p["size"]]
    ft, fb = font(ts, p["bold"]), font(bs, False)
    side = 56 if p["bg"] != "none" else 40
    inner = W - side * 2
    tl = _wrap(p["title"], ft, inner) if p["title"] else []
    bl = _wrap(p["body"], fb, inner - (0 if p["align"] != "left" else 0)) if p["body"] else []
    th, bh = int(ts * 1.32), int(bs * 1.62)
    gap = int(bs * .9) if tl and bl else 0
    line_w = max(2, round(ts / 12)) if p["bg"] == "lines" else 0
    pad = p["pad"]
    H = pad * 2 + len(tl) * th + gap + len(bl) * bh + line_w * 2
    bgc = _rgb(p["bgc"]) if p["bg"] == "band" else (255, 255, 255)
    im = Image.new("RGB", (W, max(40, H)), bgc)
    d = ImageDraw.Draw(im)
    fg = _rgb(p["fg"])
    if p["bg"] == "lines":
        lc = _rgb(p["bgc"])
        d.rectangle([side - 16, 0, W - side + 16, line_w - 1], fill=lc)
        d.rectangle([side - 16, H - line_w, W - side + 16, H - 1], fill=lc)
    y = pad + line_w

    def put(line, f, y, h, color):
        w = f.getlength(line)
        x = {"left": side, "center": (W - w) / 2, "right": W - side - w}[p["align"]]
        bb = d.textbbox((0, 0), "가Ag", font=f)
        d.text((x, y + (h - (bb[3] - bb[1])) / 2 - bb[1]), line, font=f, fill=color)
    for ln in tl:
        put(ln, ft, y, th, fg)
        y += th
    y += gap
    soft = tuple(int(c * .88 + b * .12) for c, b in zip(fg, bgc))   # 본문은 조금 옅게
    for ln in bl:
        if ln:
            put(ln, fb, y, bh, soft)
        y += bh
    return jpeg(im), im.size


# ───────────── 4. 상세 중간 워터마크 (띠 그림 1장)

def mid_on(store):
    d = of(store)
    m = d["mid"]
    txt = (m["text"] or (store or {}).get("name") or "").strip()
    return bool(m["on"] and txt and not banned_word(txt) and not banned_word(m["sub"]))


def mid_key(store):
    d = drawn(store)
    m = d["mid"]
    return _h("mid", m, (m["text"] or (store or {}).get("name") or "").strip())


def render_mid(m, name):
    """→ JPG 바이트 (860 × 높이). m = normalize()['mid'], name = 비었을 때 쓸 스토어 이름."""
    from PIL import Image, ImageDraw
    W, H = BAND_W, m["h"]
    text = (m["text"] or name or "").strip()
    sub = m["sub"]
    a = int(255 * m["op"] / 100)
    col = _rgb(m["color"]) if _hex(m.get("color")) else (90, 90, 90)
    base = Image.new("RGB", (W, H), (255, 255, 255))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if m["shape"] == "line":   # 가로 한 줄: 가운데 이름 + 둘째 줄, 양옆 가는 선
        f = _fit(text, True, W * .32, H * .34)
        fs = font(max(10, int(f.size * .32)), False) if sub else None
        tb = d.textbbox((0, 0), text, font=f)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        sh = (int(f.size * .32 * 1.2) + int(f.size * .18)) if sub else 0
        y0 = (H - th - sh) / 2
        d.text(((W - tw) / 2 - tb[0], y0 - tb[1]), text, font=f, fill=(*col, a))
        if sub:
            sw = fs.getlength(sub)
            sb = d.textbbox((0, 0), sub, font=fs)
            d.text(((W - sw) / 2, y0 + th + f.size * .18 - sb[1]), sub, font=fs, fill=(*col, a))
        lw = max(1, H // 120)
        ly = int(y0 + th / 2)
        g = int(f.size * .6)
        d.rectangle([W * .1, ly, (W - tw) / 2 - g, ly + lw], fill=(*col, max(4, a // 2)))
        d.rectangle([(W + tw) / 2 + g, ly, W * .9, ly + lw], fill=(*col, max(4, a // 2)))
    elif m["shape"] == "diag":   # 사선: 이름(+둘째 줄)을 비스듬히 반복
        one_t = text + (f"  {sub}" if sub else "")
        f = font(max(12, int(H * .2)), True)
        one = _text_img(one_t, f, (*col, a))
        D = int(math.hypot(W, H)) + one.width * 2
        big = Image.new("RGBA", (D, D), (0, 0, 0, 0))
        gx, gy = one.width + int(H * .5), one.height + int(H * .35)
        for row, y in enumerate(range(0, D, gy)):
            off = gx // 2 if row % 2 else 0
            for x in range(-gx + off, D, gx):
                big.alpha_composite(one, (x, y))
        big = big.rotate(18, resample=Image.BICUBIC)
        layer.alpha_composite(big, (-(D - W) // 2, -(D - H) // 2))
    else:   # 도장형 원
        R = int(H * .42)
        cx, cy = W // 2, H // 2
        lw = max(2, R // 22)
        d.ellipse([cx - R, cy - R, cx + R, cy + R], outline=(*col, a), width=lw)
        d.ellipse([cx - R + lw * 3, cy - R + lw * 3, cx + R - lw * 3, cy + R - lw * 3], outline=(*col, a), width=max(1, lw // 2))
        f = _fit(text, True, R * 1.3, R * .55)
        tb = d.textbbox((0, 0), text, font=f)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        yoff = -th * .18 if sub else 0
        d.text((cx - tw / 2 - tb[0], cy - th / 2 - tb[1] + yoff), text, font=f, fill=(*col, a))
        if sub:
            fs = _fit(sub, False, R * 1.1, R * .2)
            sb = d.textbbox((0, 0), sub, font=fs)
            d.text((cx - (sb[2] - sb[0]) / 2 - sb[0], cy + th / 2 + yoff + R * .08 - sb[1]), sub, font=fs, fill=(*col, a))
    return jpeg(Image.alpha_composite(base.convert("RGBA"), layer).convert("RGB"))


def mid_block(src):
    """상세에 끼울 HTML (가운데 정렬 그림 한 장)."""
    return f'<p style="text-align:center"><img src="{src}" style="max-width:100%"></p>'


# ───────────── 미리보기용 예시 상품 사진

def sample_product(side=1000):
    """회색 바탕 없는 흰 배경 텀블러 그림 (미리보기용)."""
    from PIL import Image, ImageDraw, ImageFilter
    s = side / 1000
    im = Image.new("RGB", (side, side), (255, 255, 255))
    sh = Image.new("L", (side, side), 0)
    ImageDraw.Draw(sh).ellipse([300 * s, 830 * s, 700 * s, 880 * s], fill=90)
    sh = sh.filter(ImageFilter.GaussianBlur(18 * s))
    im.paste((200, 204, 210), (0, 0), sh)
    body = Image.new("RGB", (int(340 * s), int(620 * s)))
    bd = ImageDraw.Draw(body)
    for x in range(body.width):   # 금속 느낌 가로 그라데이션
        r = x / max(1, body.width - 1)
        k = 1 - abs(r - .42) * 1.6
        c = (int(40 + 110 * max(0, k) ** 3), int(95 + 100 * max(0, k) ** 3), int(125 + 90 * max(0, k) ** 3))
        bd.line([(x, 0), (x, body.height)], fill=c)
    m = Image.new("L", body.size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, body.width - 1, body.height - 1], radius=int(40 * s), fill=255)
    im.paste(body, (int(330 * s), int(230 * s)), m)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([315 * s, 170 * s, 685 * s, 250 * s], radius=int(10 * s), fill=(60, 62, 68))
    d.rectangle([350 * s, 380 * s, 650 * s, 400 * s], fill=(170, 196, 210))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()
