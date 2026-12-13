"""List the Chinese strings render.py will actually draw (skips tiny text and labels printed on the product).
Usage: needed.py <img_dir> <det.json> <out_strings.json>
Writes {string: count} sorted by count, most frequent first."""
import sys, os, json, collections
import numpy as np, cv2
from PIL import Image
import concurrent.futures as cf

WEIGHTS = ["R", "M", "B", "X"]  # font files are not needed here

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


def strings_of(item):
    src, name, info = item
    out = []
    try:
        im = Image.open(os.path.join(src, name))
        if getattr(im, "is_animated", False):
            return out  # animated GIFs are not translated
        img = np.array(im.convert("RGB"))
    except Exception:
        return out
    H, W = img.shape[:2]; W0 = info["size"][0]
    for b in info.get("boxes", []):
        if b["score"] < 0.5:
            continue
        x0, y0, x1, y1 = b["box"]; box = [max(0, x0), max(0, y0), min(W, x1), min(H, y1)]
        h = box[3] - box[1]
        if h < 12 or box[2] <= box[0]:
            continue
        _, _, contrast, _ = analyse(img, box)
        if h < 0.033 * W0 and contrast < 120 and busyness(img, box, [o["box"] for o in info["boxes"]]) > 35:
            continue
        out.append(b["text"])
    return out

if __name__ == "__main__":
    src, det_p, out_p = sys.argv[1:4]
    det = json.load(open(det_p))
    items = [(src, k, v) for k, v in det.items() if v.get("boxes")]
    c = collections.Counter()
    with cf.ProcessPoolExecutor(os.cpu_count()) as ex:
        for lst in ex.map(strings_of, items, chunksize=16):
            c.update(lst)
    json.dump(dict(c.most_common()), open(out_p, "w"), ensure_ascii=False, indent=0)
    print("images", len(items), "boxes", sum(c.values()), "unique", len(c))
