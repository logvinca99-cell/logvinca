"""Upload rendered images to Naver Commerce image hosting (resumable).
Usage: upload_naver.py <rendered_dir> <urls.json>   |   upload_naver.py --check
Reads NAVER_CLIENT_ID / NAVER_CLIENT_SECRET from the environment. Never prints them.
urls.json: {image_key (file name without extension): "https://shop-phinf.pstatic.net/..."}"""
import sys, os, json, time, base64, glob
import bcrypt, requests

API = "https://api.commerce.naver.com/external"
CID, SECRET = os.environ.get("NAVER_CLIENT_ID"), os.environ.get("NAVER_CLIENT_SECRET")
if not CID or not SECRET:
    sys.exit("NAVER_CLIENT_ID / NAVER_CLIENT_SECRET are not set in this session")

_tok = {"value": None, "exp": 0}

def token():
    if _tok["value"] and time.time() < _tok["exp"] - 300:
        return _tok["value"]
    ts = str(int(time.time() * 1000))
    sign = base64.b64encode(bcrypt.hashpw(f"{CID}_{ts}".encode(), SECRET.encode())).decode()
    r = requests.post(f"{API}/v1/oauth2/token", timeout=30, data={
        "client_id": CID, "timestamp": ts, "client_secret_sign": sign,
        "grant_type": "client_credentials", "type": "SELF"})
    if r.status_code != 200:
        sys.exit(f"token request failed: HTTP {r.status_code} {r.text[:200]}")
    j = r.json()
    _tok["value"], _tok["exp"] = j["access_token"], time.time() + int(j.get("expires_in", 10800))
    return _tok["value"]

def upload(paths):
    for attempt in range(6):
        files = [("imageFiles", (os.path.basename(p), open(p, "rb"), "image/jpeg")) for p in paths]
        try:
            r = requests.post(f"{API}/v1/product-images/upload", files=files, timeout=120,
                              headers={"Authorization": f"Bearer {token()}"})
        finally:
            for _, (_, f, _) in files:
                f.close()
        if r.status_code == 200:
            return [im["url"] for im in r.json()["images"]]
        if r.status_code == 401:
            _tok["value"] = None
        elif r.status_code not in (429, 500, 502, 503, 504):
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
        time.sleep(2 ** attempt)
    raise RuntimeError("upload kept failing")

def save(d, p):
    json.dump(d, open(p + ".tmp", "w"), ensure_ascii=False)
    os.replace(p + ".tmp", p)

if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]:  # only test that this machine's IP may call the API
        token(); print("token ok"); sys.exit(0)
    src, out_p = sys.argv[1:3]
    urls = json.load(open(out_p)) if os.path.exists(out_p) else {}
    todo = sorted(p for p in glob.glob(os.path.join(src, "*.jpg"))
                  if os.path.splitext(os.path.basename(p))[0] not in urls)
    print("to upload", len(todo), flush=True)
    for i in range(0, len(todo), 10):
        batch = todo[i:i + 10]
        try:
            got = upload(batch)
        except RuntimeError as e:
            print("batch failed, skipped:", [os.path.basename(p) for p in batch], e, flush=True)
            continue
        for p, u in zip(batch, got):
            urls[os.path.splitext(os.path.basename(p))[0]] = u
        if (i // 10) % 20 == 0:
            save(urls, out_p)
            print(i + len(batch), len(todo), flush=True)
        time.sleep(0.3)
    save(urls, out_p)
    print("done", len(urls))
