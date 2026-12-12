"""Split untranslated strings into numbered chunk files, and merge translated chunks back.
  chunks.py split <needed.json> <dict.json> <chunk_dir> [size]
      -> chunk_dir/c0001.in.tsv ...  (only strings not yet in dict.json)
  chunks.py merge <chunk_dir> <dict.json>
      -> reads every cNNNN.in.tsv + cNNNN.out.tsv pair into dict.json; reports chunks missing lines
"""
import sys, os, json, glob, re

def load(p):
    return json.load(open(p)) if os.path.exists(p) else {}

cmd = sys.argv[1]
if cmd == "split":
    needed_p, dict_p, cdir = sys.argv[2:5]
    size = int(sys.argv[5]) if len(sys.argv) > 5 else 500
    have = load(dict_p)
    os.makedirs(cdir, exist_ok=True)
    pending = set()
    for f in glob.glob(os.path.join(cdir, "c*.in.tsv")):
        if not os.path.exists(f.replace(".in.tsv", ".out.tsv")):
            pending |= {l.split("\t", 1)[1].rstrip("\n") for l in open(f, encoding="utf-8")}
    todo = [s for s in load(needed_p) if s not in have and s not in pending and "\t" not in s and "\n" not in s]
    start = len(glob.glob(os.path.join(cdir, "c*.in.tsv")))
    for i in range(0, len(todo), size):
        n = start + i // size + 1
        with open(os.path.join(cdir, f"c{n:04d}.in.tsv"), "w", encoding="utf-8") as f:
            for j, s in enumerate(todo[i:i + size]):
                f.write(f"{j}\t{s}\n")
    print("new strings", len(todo), "chunks", (len(todo) + size - 1) // size, "from", start + 1)
elif cmd == "merge":
    cdir, dict_p = sys.argv[2:4]
    d = load(dict_p); added = 0; bad = []
    for fin in sorted(glob.glob(os.path.join(cdir, "c*.in.tsv"))):
        fout = fin.replace(".in.tsv", ".out.tsv")
        if not os.path.exists(fout):
            continue
        src = dict(l.rstrip("\n").split("\t", 1) for l in open(fin, encoding="utf-8"))
        got = {}
        for l in open(fout, encoding="utf-8"):
            m = re.match(r"^(\d+)(?:\t(.*))?$", l.rstrip("\n"))  # bare index = empty value
            if m:
                got[m.group(1)] = (m.group(2) or "").strip()
        miss = [k for k in src if k not in got]
        if miss:
            bad.append((os.path.basename(fin), len(miss)))
        for k, ko in got.items():
            if k in src and src[k] not in d:
                d[src[k]] = ko; added += 1
    json.dump(d, open(dict_p, "w"), ensure_ascii=False, indent=0)
    print("added", added, "total", len(d), "incomplete chunks", bad)
