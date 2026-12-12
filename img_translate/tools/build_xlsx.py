"""Write a copy of the Upstar xlsx with translated image URLs swapped in.
Usage: build_xlsx.py <in.xlsx> <out.xlsx> <urls.json> [<text_tr.json>]
- 썸네일: list items replaced by key {id}_tNN
- 상세설명: n-th <img src="..."> replaced by key {id}_dNN (same order fetch.py used)
- text_tr.json (optional): {chinese: korean} replacements for Chinese text inside the HTML itself
Images without a translated version keep their original URL."""
import sys, re, ast, json
import openpyxl

src, dst, urls_p = sys.argv[1:4]
urls = json.load(open(urls_p))
text_tr = json.load(open(sys.argv[4])) if len(sys.argv) > 4 else {}

wb = openpyxl.load_workbook(src)
ws = wb.active
H = [c.value for c in ws[1]]
ii, ti, di = H.index("id"), H.index("썸네일"), H.index("상세설명")
n_t = n_d = n_txt = 0
SRC = re.compile(r'src="(https?://[^"]+)"')

for row in ws.iter_rows(min_row=2):
    pid = row[ii].value
    tc, dc = row[ti], row[di]
    if tc.value:
        lst = ast.literal_eval(tc.value)
        new = [urls.get(f"{pid}_t{n:02d}", u) for n, u in enumerate(lst)]
        if new != lst:
            n_t += sum(a != b for a, b in zip(new, lst))
            tc.value = str(new)
    if dc.value:
        k = [0]
        def rep(m):
            key = f"{pid}_d{k[0]:02d}"; k[0] += 1
            return f'src="{urls[key]}"' if key in urls else m.group(0)
        html = SRC.sub(rep, dc.value)
        n_d += sum(1 for n in range(k[0]) if f"{pid}_d{n:02d}" in urls)
        for zh, ko in text_tr.items():
            if zh in html:
                html = html.replace(zh, ko); n_txt += 1
        dc.value = html

wb.save(dst)
print(f"thumbnails replaced {n_t}, detail images replaced {n_d}, html text fixes {n_txt}")
