"""PC side: upload detail-image batches to Naver as the cloud sessions push them.
Run from the img_translate folder of a clone of the work branch:
    python tools/pc_detail_loop.py <temp_dir>
Each batch is a branch claude/compassionate-tesla-t3zvx1-d<k>-b<NNNN> holding batch/*.jpg.
For each batch: shallow-clone it, upload with upload_naver.py into data/detail_urls/d<k>-b<NNNN>.json,
commit + push that file to the work branch, then delete the batch branch. Stops after 48 h with no batches."""
import sys, os, re, json, time, shutil, subprocess

WORK = "claude/compassionate-tesla-t3zvx1"
PAT = re.compile(r"refs/heads/(claude/compassionate-tesla-t3zvx1-(d\d+-b\d{4}))$")
tmp_root = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.expanduser("~"), "naver_batches")
os.makedirs(tmp_root, exist_ok=True); os.makedirs("data/detail_urls", exist_ok=True)
url = subprocess.check_output(["git", "remote", "get-url", "origin"], text=True).strip()

def rmtree(p):  # Windows: git pack files are read-only
    import stat
    shutil.rmtree(p, onerror=lambda f, x, e: (os.chmod(x, stat.S_IWRITE), f(x)))

def git(*a, check=True, timeout=600):
    # a hung git (network stall) must not freeze the loop forever
    try:
        return subprocess.run(["git", *a], check=check, text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print("git timed out:", a[0], flush=True)
        return subprocess.CompletedProcess(a, 124, "", "timeout")

def batches():
    out = git("ls-remote", "origin", "refs/heads/" + WORK + "-d*", check=False).stdout
    return sorted((m.group(1), m.group(2)) for l in out.splitlines() if (m := PAT.search(l.split("\t")[-1])))

def push_urls(path, tag):
    for t in range(5):
        git("add", path); git("commit", "-q", "-m", f"상세 이미지 네이버 URL {tag}", check=False)
        git("pull", "-q", "--rebase", "origin", WORK, check=False)
        if git("push", "-q", "origin", "HEAD:" + WORK, check=False).returncode == 0:
            return True
        time.sleep(20 * (t + 1))
    return False

def handle(branch, tag):
        d = os.path.join(tmp_root, f"{tag}-{int(time.time())}")
        if git("clone", "-q", "--depth", "1", "--single-branch", "-b", branch, url, d, check=False, timeout=1800).returncode:
            print("clone failed", branch, flush=True)
            try: rmtree(d)
            except Exception: pass
            return
        out = f"data/detail_urls/{tag}.json"
        bdir = os.path.join(d, "batch")
        files = [f for f in os.listdir(bdir) if f.endswith(".jpg")] if os.path.isdir(bdir) else []
        if not files:  # empty batch (e.g. test branch): nothing to upload, just remove the branch
            r = git("push", "-q", "origin", "--delete", branch, check=False)
            print(tag, "empty batch, branch delete", "ok" if r.returncode == 0 else "FAILED: " + r.stderr.strip()[:200], flush=True)
            try: rmtree(d)
            except Exception: pass
            return
        for attempt in range(3):
            try:
                subprocess.run([sys.executable, "tools/upload_naver.py", os.path.join(d, "batch"), out], timeout=3600)
            except subprocess.TimeoutExpired:
                print(tag, "upload timed out", flush=True)
            got = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
            missing = [f for f in files if os.path.splitext(f)[0] not in got]
            if not missing: break
            time.sleep(60)
        print(tag, "uploaded", len(files) - len(missing), "/", len(files), flush=True)
        if missing:
            try: rmtree(d)
            except Exception: pass
            return  # leave the branch; next pass retries the rest
        if push_urls(out, tag):
            r = git("push", "-q", "origin", "--delete", branch, check=False)
            if r.returncode:
                print(tag, "branch delete FAILED:", r.stderr.strip()[:200], flush=True)
        else:
            print(tag, "push of urls FAILED, branch kept", flush=True)
        try: rmtree(d)
        except Exception as e: print("cleanup skipped", d, e, flush=True)

idle_since = time.time(); last_beat = 0
while True:
    todo = batches()
    if not todo:
        if time.time() - idle_since > 48 * 3600:
            print("no batches for 48 h, stopping", flush=True); break
        if time.time() - last_beat > 3600:  # hourly heartbeat so a silent stop is visible in the log
            print("waiting, no batches", flush=True); last_beat = time.time()
        time.sleep(300); continue
    idle_since = time.time()
    print("batches waiting:", len(todo), flush=True)
    for branch, tag in todo:
        try:
            handle(branch, tag)
        except Exception as e:  # one bad batch must not stop the loop
            print(tag, "error:", repr(e)[:300], flush=True)
