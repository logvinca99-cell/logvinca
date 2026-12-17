"""Delete products whose detail page is mostly broken, and strip broken <img>/<video> tags from the rest.
Usage: finalize_xlsx.py <built.xlsx> <out.xlsx> <detail_manifest.json.gz> <linkcheck.json> <deleted_ids.txt>
linkcheck.json: {image_key: "ok" | "httpNNN" | "proxy"}; httpNNN = gone at the origin server.
A product is deleted if >30% of its detail images are gone or fewer than 6 remain."""
import sys, re, json, gzip, collections
import openpyxl

built, out, man_p, lc_p, del_p = sys.argv[1:6]
man = json.load(gzip.open(man_p, "rt")); lc = json.load(open(lc_p))
gone = {k for k, s in lc.items() if s.startswith("http")}
tot = collections.Counter(v["id"] for v in man.values())
bad = collections.Counter(man[k]["id"] for k in gone)
drop = {p for p in bad if bad[p] / tot[p] > 0.3 or tot[p] - bad[p] < 6}

wb = openpyxl.load_workbook(built); ws = wb.active
H = [c.value for c in ws[1]]; ii, di = H.index("id"), H.index("상세설명")
SRC = re.compile(r'src="(https?://[^"]+)"')
rows_del, stripped = [], 0
for r in range(2, ws.max_row + 1):
    pid = ws.cell(r, ii + 1).value
    if pid in drop:
        rows_del.append(r); continue
    html = ws.cell(r, di + 1).value
    if not html or pid not in bad: continue
    cut = []
    for n, m in enumerate(SRC.finditer(html)):
        if f"{pid}_d{n:02d}" in gone:
            a = html.rfind("<", 0, m.start())
            tag = re.match(r"<(img|video)\b", html[a:a + 7]) if a != -1 else None
            if tag:
                b = html.find("</video>", m.end()) + 8 if tag.group(1) == "video" else html.find(">", m.end()) + 1
                if b > 0: cut.append((a, b))
    for a, b in reversed(cut):
        html = html[:a] + html[b:]; stripped += 1
    ws.cell(r, di + 1).value = html
for r in reversed(rows_del):
    ws.delete_rows(r)
wb.save(out)
open(del_p, "w").write("\n".join(str(p) for p in sorted(drop, key=str)))
print("deleted products", len(rows_del), "broken img tags removed", stripped, "rows left", ws.max_row - 1)
