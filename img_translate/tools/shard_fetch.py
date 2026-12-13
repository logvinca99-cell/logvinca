"""Download one shard of the detail images from the committed manifest (resumable).
Usage: shard_fetch.py <detail_manifest.json.gz> <k>/<n> <out_dir>
Products are split by position in the sorted product-id list: shard k gets every n-th product."""
import sys, os, json, gzip, urllib.request, concurrent.futures as cf

man_p, shard, out = sys.argv[1:4]
k, n = (int(v) for v in shard.split("/"))
man = json.load(gzip.open(man_p, "rt"))
pids = sorted({v["id"] for v in man.values()}, key=str)
mine = {p for i, p in enumerate(pids) if i % n == k}
keys = [key for key, v in man.items() if v["id"] in mine]
os.makedirs(out, exist_ok=True)
have = {os.path.splitext(f)[0] for f in os.listdir(out)}

def get(key):
    if key in have:
        return None
    try:
        req = urllib.request.Request(man[key]["url"], headers={"User-Agent": "Mozilla/5.0", "Referer": "https://smartstore.naver.com/"})
        d = urllib.request.urlopen(req, timeout=40).read()
        ext = ".png" if d[:4] == b"\x89PNG" else ".gif" if d[:3] == b"GIF" else ".webp" if d[8:12] == b"WEBP" else ".jpg"
        tmp = os.path.join(out, key + ext + ".part")
        open(tmp, "wb").write(d); os.replace(tmp, os.path.join(out, key + ext))
    except Exception as e:
        return f"{key}\t{type(e).__name__}: {e}"

errs = []
with cf.ThreadPoolExecutor(24) as ex:
    for i, e in enumerate(ex.map(get, keys)):
        if e: errs.append(e)
        if i % 2000 == 0: print(i, len(keys), "errors", len(errs), flush=True)
open(os.path.join(os.path.dirname(out.rstrip("/")), "fetch_errors.txt"), "w").write("\n".join(errs))
print("done products", len(mine), "images", len(keys), "errors", len(errs))
