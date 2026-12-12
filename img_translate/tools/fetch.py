"""Download product images listed in the Upstar xlsx (resumable).
Usage: fetch.py <xlsx> <out_dir> <thumbs|detail|all> [manifest.json]
Writes manifest.json: {file_name: {"url": ..., "id": product id, "kind": "t"|"d", "idx": n}}"""
import sys, os, re, ast, json, urllib.request, concurrent.futures as cf
import openpyxl

xlsx, out, which = sys.argv[1:4]
man_p = sys.argv[4] if len(sys.argv) > 4 else os.path.join(out, "manifest.json")
os.makedirs(out, exist_ok=True)

ws = openpyxl.load_workbook(xlsx, read_only=True).active
rows = ws.iter_rows(values_only=True)
H = list(next(rows))
ii, ti, di = H.index("id"), H.index("썸네일"), H.index("상세설명")

man = {}
for r in rows:
    pid = r[ii]
    if which in ("thumbs", "all") and r[ti]:
        for n, u in enumerate(ast.literal_eval(r[ti])):
            man[f"{pid}_t{n:02d}"] = {"url": u, "id": pid, "kind": "t", "idx": n}
    if which in ("detail", "all") and r[di]:
        for n, u in enumerate(re.findall(r'src="(https?://[^"]+)"', r[di])):
            man[f"{pid}_d{n:02d}"] = {"url": u, "id": pid, "kind": "d", "idx": n}

have = {os.path.splitext(f)[0]: f for f in os.listdir(out)}

def get(key):
    if key in have:
        return key, have[key], None
    u = man[key]["url"]
    try:
        req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://smartstore.naver.com/"})
        d = urllib.request.urlopen(req, timeout=40).read()
        ext = ".png" if d[:4] == b"\x89PNG" else ".gif" if d[:3] == b"GIF" else ".webp" if d[8:12] == b"WEBP" else ".jpg"
        with open(os.path.join(out, key + ext), "wb") as f:
            f.write(d)
        return key, key + ext, None
    except Exception as e:
        return key, None, f"{type(e).__name__}: {e}"

errs = {}
with cf.ThreadPoolExecutor(24) as ex:
    for n, (key, fname, err) in enumerate(ex.map(get, list(man))):
        if fname:
            man[key]["file"] = fname
        else:
            errs[key] = err
        if n % 1000 == 0:
            print(n, len(man), "errors", len(errs), flush=True)
json.dump(man, open(man_p, "w"), ensure_ascii=False)
json.dump(errs, open(man_p.replace(".json", "_errors.json"), "w"), ensure_ascii=False, indent=0)
print("done", len(man), "errors", len(errs))
