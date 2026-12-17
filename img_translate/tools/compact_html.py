"""Shrink bloated smartstore editor HTML so it fits the upload limit.
Keeps, in order: images, videos, text paragraphs and table rows; drops classes, wrappers and tracking pixels.
Usage: compact_html.py <in.xlsx> <out.xlsx> [min_len=20000]   (only details longer than min_len are rewritten)"""
import sys, re, html as H
from html.parser import HTMLParser
import openpyxl

class C(HTMLParser):
    BLOCK = {"p", "div", "li", "h1", "h2", "h3", "h4", "br"}
    def __init__(s):
        super().__init__(convert_charrefs=True); s.out = []; s.buf = []; s.row = None; s.cell = None
    def flush(s):
        t = " ".join("".join(s.buf).split()); s.buf = []
        if t: s.out.append(f'<p style="text-align:center;">{H.escape(t)}</p>')
    def handle_starttag(s, tag, a):
        a = dict(a)
        if tag == "img" and a.get("src", "").startswith("http"):
            s.flush(); s.out.append(f'<img src="{a["src"]}" style="max-width:100%;">')
        elif tag == "video" and a.get("src", "").startswith("http"):
            s.flush(); s.out.append(f'<video src="{a["src"]}" controls muted loop autoplay style="max-width:100%;"></video>')
        elif tag == "tr":
            s.flush(); s.row = []
        elif tag in ("td", "th") and s.row is not None:
            s.cell = []
        elif tag in s.BLOCK and s.cell is None:
            s.flush()
    def handle_endtag(s, tag):
        if tag in ("td", "th") and s.cell is not None and s.row is not None:
            t = " ".join("".join(s.cell).split());  s.cell = None
            if t: s.row.append(t)
        elif tag == "tr" and s.row is not None:
            if s.row: s.out.append(f'<p style="text-align:center;">{H.escape(" | ".join(s.row))}</p>')
            s.row = None
        elif tag in s.BLOCK and s.cell is None:
            s.flush()
    def handle_data(s, d):
        (s.cell if s.cell is not None else s.buf).append(d)

TAIL = re.compile(r'<(img|video)\b[^>]*?src="(https?://[^"]+)"[^>]*$')

def compact(h):
    c = C(); c.feed(h); c.close(); c.flush()
    m = TAIL.search(h)  # cell was cut mid-tag by the 32,767-char limit: keep that last image
    if m and (not c.out or m.group(2) not in c.out[-1]):
        c.out.append(f'<img src="{m.group(2)}" style="max-width:100%;">')
    return '<div style="text-align:center;">' + "".join(c.out) + "</div>"

if __name__ == "__main__":
    src, dst = sys.argv[1:3]; lim = int(sys.argv[3]) if len(sys.argv) > 3 else 20000
    wb = openpyxl.load_workbook(src); ws = wb.active
    di = [c.value for c in ws[1]].index("상세설명"); n = 0; mx = 0
    for r in range(2, ws.max_row + 1):
        cell = ws.cell(r, di + 1)
        if cell.value and len(cell.value) > lim:
            cell.value = compact(cell.value); n += 1
        mx = max(mx, len(cell.value or ""))
    wb.save(dst); print("compacted", n, "max length now", mx)
