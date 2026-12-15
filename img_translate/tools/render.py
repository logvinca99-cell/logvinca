"""Erase Chinese text and draw Korean translations.
Usage: render.py <img_dir> <detect.json> <translations.json> <out_dir> <font_dir>"""
import sys, os, json
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

try:
    import torch
    from simple_lama_inpainting.utils.util import download_model, prepare_img_and_mask
    from simple_lama_inpainting.models.model import LAMA_MODEL_URL
    torch.set_num_threads(int(os.environ.get("RENDER_THREADS", "4")))
    _lama = torch.jit.load(download_model(LAMA_MODEL_URL), map_location="cpu").eval()

    def LAMA(image, mask):
        im, m = prepare_img_and_mask(image, mask, torch.device("cpu"))
        with torch.inference_mode():
            r = _lama(im, m)[0].permute(1, 2, 0).numpy()
        return Image.fromarray(np.clip(r * 255, 0, 255).astype(np.uint8))
except Exception as e:  # fall back to OpenCV if LaMa cannot load
    print("LaMa unavailable, using OpenCV inpaint:", e)
    LAMA = None

src, det_p, tr_p, out_dir, font_dir = sys.argv[1:6]
DET = json.load(open(det_p)); TR = json.load(open(tr_p))
WEIGHTS = [os.path.join(font_dir, f"Pretendard-{w}.otf") for w in ("Regular", "Medium", "Bold", "ExtraBold")]
os.makedirs(out_dir, exist_ok=True)

def inpaint(img, mask):
    """Inpaint only around masked regions, in crops, to keep CPU time low."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(mask, np.ones((41, 41), np.uint8)))
    out = img.copy()
    H, W = mask.shape
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        c = max(24, h // 2)  # surrounding context the inpainter sees
        x0, y0 = max(0, x - c), max(0, y - c); x1, y1 = min(W, x + w + c), min(H, y + h + c)
        crop, m = out[y0:y1, x0:x1], mask[y0:y1, x0:x1]
        if not m.any():
            continue
        if LAMA is not None:
            r = np.array(LAMA(Image.fromarray(crop), Image.fromarray(m)))[: y1 - y0, : x1 - x0]
        else:
            r = cv2.inpaint(crop, m, 5, cv2.INPAINT_TELEA)
        out[y0:y1, x0:x1] = np.where(m[..., None] > 0, r, crop)
    return out

def analyse(img, b):
    """Return (text colour, font file matching stroke weight)."""
    x0, y0, x1, y1 = b
    reg = img[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
    if len(reg) < 10:
        return (0, 0, 0), WEIGHTS[2], 255.0, (255, 255, 255)
    _, lab, cen = cv2.kmeans(reg, 2, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1), 3, cv2.KMEANS_PP_CENTERS)
    lab = lab.reshape(y1 - y0, x1 - x0)
    border = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    bg = np.bincount(border, minlength=2).argmax()
    inkm = (lab != bg).astype(np.uint8)
    rows = np.where(inkm.mean(axis=1) > 0.02)[0]
    ink_h = (rows[-1] - rows[0] + 1) if len(rows) else (y1 - y0)
    dt = cv2.distanceTransform(inkm, cv2.DIST_L2, 3)
    stroke = 2 * float(dt[inkm > 0].mean()) / max(1, ink_h) if inkm.any() else 0.08
    if ink_h < 32:
        stroke -= 0.02  # anti-aliasing makes small text measure thicker
    level = 0 if stroke < 0.058 else 1 if stroke < 0.07 else 2 if stroke < 0.088 else 3
    if inkm.mean() > 0.42:
        level = min(3, level + 1)  # densely filled box = heavy display type
    font = WEIGHTS[level]
    return (tuple(int(c) for c in cen[1 - bg]), font, float(np.abs(cen[0] - cen[1]).mean()),
            tuple(int(c) for c in cen[bg]))

def busyness(img, b, allb):
    """Colour variation around the box (other text masked out): high = text sits on a product photo."""
    x0, y0, x1, y1 = b; h = y1 - y0; H, W = img.shape[:2]
    X0, Y0, X1, Y1 = max(0, x0 - h), max(0, y0 - h), min(W, x1 + h), min(H, y1 + h)
    win = img[Y0:Y1, X0:X1].astype(np.float32)
    m = np.ones(win.shape[:2], bool)
    for a0, c0, a1, c1 in allb:
        m[max(0, c0 - Y0):max(0, c1 - Y0), max(0, a0 - X0):max(0, a1 - X0)] = False
    return float(win[m].std(axis=0).mean()) if m.sum() >= 20 else 0.0

def fit(draw, text, font, w, h, vertical):
    size = int((w if vertical else h) * 0.9)
    while size > 8:
        f = ImageFont.truetype(font, size)
        if vertical:
            tw, th = size, size * 1.05 * len(text)
        else:
            l, t, r, bt = draw.textbbox((0, 0), text, font=f); tw, th = r - l, bt - t
        if tw <= w and th <= h * 1.15:
            return f
        size -= 1
    return ImageFont.truetype(font, 9)

def draw_text(pil, b, room, text, color, font, bgc=None):
    d = ImageDraw.Draw(pil)
    x0, y0, x1, y1 = b; h = y1 - y0
    under = np.array(pil.crop((x0, y0, x1, y1))).reshape(-1, 3).astype(np.float32)
    sk = {}
    if len(under) and np.abs(under.mean(0) - np.array(color)).mean() < 90:
        lum = 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]
        sf = bgc if bgc is not None and np.abs(np.array(bgc) - np.array(color)).mean() >= 60 else \
            ((0, 0, 0) if lum > 128 else (255, 255, 255))
        sk = {"stroke_width": max(1, int(h * 0.05)), "stroke_fill": tuple(int(c) for c in sf)}
    cx, w = (room[0] + room[1]) / 2, room[1] - room[0]
    vertical = h > (x1 - x0) * 2.2 and len(text.replace(" ", "")) > 1
    if vertical:
        text = text.replace(" ", ""); w = x1 - x0; cx = x0 + w / 2
        f = fit(d, text, font, w, h, True); s = f.size
        y = y0 + (h - s * 1.05 * len(text)) / 2
        for ch in text:
            d.text((cx, y), ch, font=f, fill=color, anchor="mt", **sk); y += s * 1.05
        return
    f = fit(d, text, font, w, h, False)
    if f.size < h * 0.55 and " " in text:  # too small on one line: try two lines
        words = text.split(" "); mid = len(words) // 2
        two = " ".join(words[:mid]) + "\n" + " ".join(words[mid:])
        size = int(h * 0.45)
        while size > 8:
            f2 = ImageFont.truetype(font, size)
            l, t, r, bt = d.multiline_textbbox((0, 0), two, font=f2, spacing=2)
            if r - l <= w and bt - t <= h * 1.1:
                break
            size -= 1
        if size > f.size:
            d.multiline_text((cx, y0 + h / 2), two, font=f2, fill=color, anchor="mm", align="center", spacing=2, **sk)
            return
    d.text((cx, y0 + h / 2), text, font=f, fill=color, anchor="mm", **sk)

def rooms(boxes, W):
    """Horizontal space each box may use: its own width, widened by up to 3% each side into free space,
    but never past the midpoint to a neighbouring box on the same line."""
    out = []
    for i, b in enumerate(boxes):
        x0, y0, x1, y1 = b["box"]; w = x1 - x0
        m = 0.04 * W  # keep a side margin
        lo, hi = max(min(x0, m), x0 - 0.03 * w), min(max(x1, W - m), x1 + 0.03 * w)
        for j, o in enumerate(boxes):
            if i == j:
                continue
            ox0, oy0, ox1, oy1 = o["box"]
            if min(y1, oy1) - max(y0, oy0) < 0.4 * min(y1 - y0, oy1 - oy0):
                continue  # not on the same line
            if (ox0 + ox1) / 2 < (x0 + x1) / 2:
                lo = max(lo, (ox1 + x0) / 2)
            else:
                hi = min(hi, (x1 + ox0) / 2)
        cx = (x0 + x1) / 2; half = min(cx - lo, hi - cx)  # keep text centred on the box
        out.append((cx - half, cx + half))
    return out

# RENDER_SHARD=i/n renders every n-th image starting at i (run n processes side by side)
_si, _sn = (int(v) for v in os.environ.get("RENDER_SHARD", "0/1").split("/"))
for _k, (name, info) in enumerate(DET.items()):
    if _k % _sn != _si or os.path.exists(os.path.join(out_dir, os.path.splitext(name)[0] + ".jpg")):
        continue  # other shard, or already rendered (resume)
    if "size" not in info:
        continue  # detector could not open the image (e.g. corrupt download): keep the original URL
    W0 = info["size"][0]
    cand = [b for b in info.get("boxes", []) if TR.get(b["text"], "").strip() and b["score"] >= 0.5]
    if not cand:
        continue
    im = Image.open(os.path.join(src, name))
    if getattr(im, "is_animated", False):
        continue  # animated GIFs keep their original URL (user's choice)
    img = np.array(im.convert("RGB"))
    H, W = img.shape[:2]
    boxes, styles, bgs = [], [], []
    for b in cand:
        x0, y0, x1, y1 = b["box"]
        b["box"] = [max(0, x0), max(0, y0), min(W, x1), min(H, y1)]
        h = b["box"][3] - b["box"][1]
        if h < 12:
            continue
        color, font, contrast, bgc = analyse(img, b["box"])
        # small, low-contrast text sitting on a busy photo = label printed on the product: leave it
        if h < 0.033 * W0 and contrast < 85 and busyness(img, b["box"], [o["box"] for o in info["boxes"]]) > 35:
            continue
        boxes.append(b); styles.append((color, font, bgc)); bgs.append((bgc, contrast))
    if not boxes:
        continue
    mask = np.zeros((H, W), np.uint8)
    for b, (bgc, contrast) in zip(boxes, bgs):
        x0, y0, x1, y1 = b["box"]; h = y1 - y0
        p = max(4, int(0.12 * h))
        # erase what is not background (glyphs, outlines, shadows) and keep the badge / banner behind them;
        # if most of the box differs from the background colour (text on a photo), erase the whole box
        X0, Y0, X1, Y1 = max(0, x0 - p), max(0, y0 - p), min(W, x1 + p), min(H, y1 + p)
        notbg = (np.abs(img[Y0:Y1, X0:X1].astype(np.int16) - np.array(bgc, np.int16)).mean(axis=2)
                 > max(25, 0.3 * contrast)).astype(np.uint8)
        if notbg[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0].mean() > 0.6:
            mask[Y0:Y1, X0:X1] = 255
        else:
            k = 2 * (int(0.1 * h) + 3) + 1
            mask[Y0:Y1, X0:X1] = np.maximum(mask[Y0:Y1, X0:X1], cv2.dilate(notbg, np.ones((k, k), np.uint8)) * 255)
        # strokes that stick out of the OCR box: text-coloured pixels just around it
        q = int(0.35 * h)
        X0, Y0, X1, Y1 = max(0, x0 - q), max(0, y0 - q), min(W, x1 + q), min(H, y1 + q)
        near = np.abs(img[Y0:Y1, X0:X1].astype(np.int16) - np.array(bgc, np.int16)).mean(axis=2) > max(30, 0.4 * contrast)
        n, lab, st, _ = cv2.connectedComponentsWithStats(near.astype(np.uint8))
        inner = np.zeros_like(near); inner[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0] = True
        keep_ids = np.unique(lab[inner & near])
        # only blobs that start inside the box and are not huge (a product edge, a frame line)
        ok = [i for i in keep_ids if i and st[i, 2] < 1.6 * (x1 - x0 + 2 * q) and st[i, 3] < 1.6 * h]
        sel = np.isin(lab, ok).astype(np.uint8) * 255
        sel = cv2.dilate(sel, np.ones((5, 5), np.uint8))
        mask[Y0:Y1, X0:X1] = np.maximum(mask[Y0:Y1, X0:X1], sel)
    # a few extra pixels so JPEG ringing / anti-aliased edges around the glyphs are erased too;
    # left in, LaMa extends them into text-like smudges
    mask = cv2.dilate(mask, np.ones((9, 9), np.uint8))
    pil = Image.fromarray(inpaint(img, mask))
    if os.environ.get("RENDER_DEBUG"):
        b0 = os.path.splitext(name)[0]
        cv2.imwrite(os.path.join(out_dir, b0 + "_mask.png"), mask)
        pil.save(os.path.join(out_dir, b0 + "_clean.jpg"))
    keep = [(b, s) for b, s in zip(boxes, styles) if TR[b["text"]].strip() != "<DEL>"]
    for (b, (color, font, bgc)), room in zip(keep, rooms([b for b, _ in keep], W)):
        draw_text(pil, b["box"], room, TR[b["text"]].strip(), color, font, bgc)
    base = os.path.splitext(name)[0]
    pil.save(os.path.join(out_dir, base + ".jpg.tmp"), "JPEG", quality=92)
    os.replace(os.path.join(out_dir, base + ".jpg.tmp"), os.path.join(out_dir, base + ".jpg"))
    print("done", name, len(boxes), flush=True)
