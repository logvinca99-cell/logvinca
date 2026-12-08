"""이미지 정리: Fatkun으로 받은 사진을 스마트스토어 일괄등록용으로 만든다.

- 컬러차트(色卡) 한 장을 가로×세로 칸으로 잘라 색상별 사진으로
- 폴더의 사진을 SKU-01.jpg, SKU-02.jpg … 로 이름 바꿔 새 폴더에 저장(원본은 그대로)
- 확장자는 모두 jpg로 통일, 작은 썸네일·아이콘과 똑같은 사진은 걸러냄
- 500장씩 묶음 폴더로 나눔(네이버 일괄등록 이미지 업로드는 한 번에 500장)
- SKU 장부(CSV): SKU ↔ 파일명 ↔ 묶음 ↔ 원본 사진 ↔ 원본 폴더 ↔ 컬러차트 칸 번호
"""

import csv
import io
import os
import re

from PIL import Image, ImageChops, ImageOps, ImageStat

EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
LEDGER = "SKU_장부.csv"
MAX_BYTES = 10 * 1024 * 1024  # 네이버 이미지 한 장 최대 10MB
UPLOAD_BATCH = 500


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def list_images(folder, recursive=True):
    """폴더 안 사진 목록(이름의 숫자 순서대로). 하위 폴더(1688 상품별 폴더)까지 본다."""
    out = []
    for root, dirs, files in os.walk(folder):
        dirs.sort(key=natural_key)
        for f in sorted(files, key=natural_key):
            if f.lower().endswith(EXTS) and not f.startswith("."):
                out.append(os.path.join(root, f))
        if not recursive:
            break
    return out


def open_rgb(path):
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)  # 휴대폰 사진 회전 바로잡기
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, "white")  # 투명 배경은 흰색으로
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


class DupFinder:
    """같은 사진 찾기. 크기·압축만 다른 같은 사진은 같게, 색만 다른 사진(색상 SKU)은 다르게 본다.

    16×16으로 줄인 색 그대로 비교하고(평균 차이가 작으면 같은 사진), 평균 색이 많이 다르면 바로 건너뛴다.
    """

    def __init__(self, tol=4.0):
        self.tol = tol
        self.items = []  # (작은 사진, 평균 색, 원본 경로)

    def find_or_add(self, im, src):
        small = im.resize((16, 16), Image.Resampling.BILINEAR)
        mean = ImageStat.Stat(small).mean
        for s2, m2, p2 in self.items:
            if max(abs(a - b) for a, b in zip(mean, m2)) > self.tol * 3:
                continue
            diff = ImageStat.Stat(ImageChops.difference(small, s2)).mean
            if max(diff) <= self.tol:
                return p2
        self.items.append((small, mean, src))
        return None


def crop_grid(path, rows, cols, inset=0.08, skip_bottom=0.0, out_dir=None):
    """컬러차트를 rows×cols 칸으로 잘라 저장하고 [(파일, 칸 번호)]를 돌려준다.

    inset: 칸마다 테두리를 잘라낼 비율(칸 사이 선·여백 제거)
    skip_bottom: 칸 아래쪽에서 버릴 비율(색 이름 글자가 칸 아래에 있을 때)
    칸 번호는 왼쪽 위부터 오른쪽으로 1, 2, 3 …
    """
    im = open_rgb(path)
    w, h = im.size
    out_dir = out_dir or os.path.join(os.path.dirname(path), "_잘라낸칸")
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    out = []
    cw, ch = w / cols, h / rows
    for r in range(rows):
        for c in range(cols):
            x0, y0 = c * cw, r * ch
            dx, dy = cw * inset, ch * inset
            box = (round(x0 + dx), round(y0 + dy), round(x0 + cw - dx), round(y0 + ch - dy - ch * skip_bottom))
            if box[2] - box[0] < 4 or box[3] - box[1] < 4:
                continue
            n = r * cols + c + 1
            p = os.path.join(out_dir, f"{stem}_칸{n:02d}.jpg")
            im.crop(box).save(p, "JPEG", quality=95)
            out.append((p, n))
    return out


def _save_jpg(im, path, square=False, min_side=0):
    if square and im.width != im.height:
        side = max(im.size)
        bg = Image.new("RGB", (side, side), "white")
        bg.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
        im = bg
    if min_side and min(im.size) < min_side:
        # 너무 작은 칸(컬러차트 조각 등)은 네이버 권장 크기까지 키움
        k = min_side / min(im.size)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.Resampling.LANCZOS)
    for q in (92, 85, 75):
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True)
        if buf.tell() <= MAX_BYTES:
            break
        im = im.resize((im.width * 3 // 4, im.height * 3 // 4), Image.Resampling.LANCZOS)
    with open(path, "wb") as f:
        f.write(buf.getvalue())
    return im.size


def prepare(sources, out_dir, prefix="SKU", start=1, min_side=300, upscale_to=0, square=False,
            dedupe=True, batch=UPLOAD_BATCH, cells=None, on_progress=None):
    """사진들을 SKU 이름으로 정리해 out_dir/묶음N/ 에 저장한다.

    sources: 사진 경로 목록
    min_side: 짧은 변이 이보다 작은 사진은 썸네일·아이콘으로 보고 뺌(0이면 안 뺌)
    upscale_to: 짧은 변을 이 크기까지 키움(컬러차트 조각용, 0이면 안 함)
    cells: {경로: 칸 번호} (컬러차트에서 잘라낸 사진)
    돌려주는 값: (장부 줄 목록, 뺀 사진 목록[(경로, 이유)])
    """
    cells = cells or {}
    dups = DupFinder()
    kept, skipped = [], []
    for i, src in enumerate(sources, 1):
        if on_progress:
            on_progress(i, len(sources))
        try:
            im = open_rgb(src)
        except Exception as e:
            skipped.append((src, f"열 수 없음: {e}"))
            continue
        if min_side and min(im.size) < min_side and src not in cells:
            skipped.append((src, f"작은 사진 {im.width}×{im.height}"))
            continue
        if dedupe:
            same = dups.find_or_add(im, src)
            if same:
                skipped.append((src, f"같은 사진: {os.path.basename(same)}"))
                continue
        kept.append((src, im))
    width = max(2, len(str(start + len(kept) - 1)))
    rows = []
    os.makedirs(out_dir, exist_ok=True)
    for k, (src, im) in enumerate(kept):
        n = start + k
        sku = f"{prefix}-{n:0{width}d}"
        group = k // batch + 1
        folder = os.path.join(out_dir, f"묶음{group}")
        os.makedirs(folder, exist_ok=True)
        fname = sku + ".jpg"
        size = _save_jpg(im, os.path.join(folder, fname), square, upscale_to)
        rows.append({"SKU": sku, "번호": n, "파일명": fname, "묶음": group, "가로": size[0], "세로": size[1],
                     "원본 폴더": os.path.basename(os.path.dirname(src)), "컬러차트 칸": cells.get(src, ""),
                     "원본 사진": src})
    write_ledger(os.path.join(out_dir, LEDGER), rows)
    return rows, skipped


LEDGER_FIELDS = ["SKU", "번호", "파일명", "묶음", "가로", "세로", "원본 폴더", "컬러차트 칸", "원본 사진"]


def write_ledger(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
        w.writeheader()
        w.writerows(rows)


def read_ledger(path):
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["번호"], r["묶음"] = int(r["번호"]), int(r["묶음"])
    return rows
