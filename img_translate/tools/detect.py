"""Find Chinese text boxes in images. Usage: detect.py <img_dir> <out.json>"""
import sys, os, re, json, glob
from PIL import Image
import numpy as np
from rapidocr_onnxruntime import RapidOCR

HAN = re.compile(r"[一-鿿]")
HANGUL = re.compile(r"[가-힣]")
MAX_SIDE = 4000  # very tall detail images are processed in vertical tiles

ocr = RapidOCR()

def run(arr):
    res, _ = ocr(arr)
    return [(t, float(s), p) for p, t, s in (res or [])]

def detect(path):
    im = Image.open(path)
    if getattr(im, "is_animated", False):
        im.seek(0)
    arr = np.array(im.convert("RGB"))[:, :, ::-1]
    h = arr.shape[0]
    boxes = []
    if min(arr.shape[:2]) < 20:  # slivers (e.g. 3x780) make RapidOCR's resize explode in memory (OOM)
        return {"size": [arr.shape[1], h], "boxes": boxes}
    step = 2000
    starts = [0] if h <= MAX_SIDE else list(range(0, h, step))
    for y0 in starts:
        tile = arr[y0:y0 + step + 200] if h > MAX_SIDE else arr
        for text, score, poly in run(tile):
            if score < 0.6 or not HAN.search(text) or HANGUL.search(text):
                continue
            xs = [int(p[0]) for p in poly]; ys = [int(p[1]) + y0 for p in poly]
            b = [min(xs), min(ys), max(xs), max(ys)]
            if any(abs(b[0]-o["box"][0]) < 4 and abs(b[1]-o["box"][1]) < 4 for o in boxes):
                continue  # duplicate from tile overlap
            boxes.append({"text": text, "score": round(float(score), 3), "box": b})
    return {"size": [arr.shape[1], h], "boxes": boxes}

def save(data, out):
    tmp = out + ".tmp"
    json.dump(data, open(tmp, "w"), ensure_ascii=False)
    os.replace(tmp, out)  # atomic: readers never see a half-written file

if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2]
    data = json.load(open(out)) if os.path.exists(out) else {}
    files = sorted(glob.glob(os.path.join(src, "*")))
    si, sn = (int(v) for v in os.environ.get("DETECT_SHARD", "0/1").split("/"))
    files = [f for i, f in enumerate(files) if i % sn == si and not f.endswith(".tmp")]
    for i, f in enumerate(files):
        k = os.path.basename(f)
        if k in data:
            continue
        try:
            data[k] = detect(f)
        except Exception as e:
            data[k] = {"error": str(e)}
        if i % 10 == 0:
            save(data, out)
            print(i, len(files), flush=True)
    save(data, out)
