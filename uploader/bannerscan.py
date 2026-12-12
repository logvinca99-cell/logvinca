"""뺀 상하단 전수 조사: 기억한 배너(clean_rule image)가 원본에 아직 남았나 · 네이버에 이미 올라갔을 가능성.

- 배너 묶음: banner.Remover와 같이 묶는다 (같이 기억한 묶음 grp · 같은 그림 해시) → 화면 한 줄 = 배너 하나.
- 원본에 남음: 범위(원본 전체 / 출처 태그 / 상세 정리 묶음)의 원본 상세(sources.data 상세설명)를 주소 열쇠로만 센다
  (내려받지 않음). 압축을 푼 원본 글에서 배너 주소의 파일 이름이 보이는 것만 상세를 읽어 열쇠로 확인 → 16만 개도 몇 초.
- 올릴 때 자동으로 빠짐: 기억한 동안은 등록·최신화·다시 올리기·네이버 상세 바꾸기 때 보낼 상세에서 늘 뺀다 (engine).
- 네이버에 올라갔을 가능성: 판매 중 복사본(origin_no 있음, 내리지 않음)마다 '마지막으로 상세를 보낸 때'
  = max(registered_at 등록·최신화·다시 올리기, detail_at 네이버 상세 바꾸기·덮어쓰기)가 그 배너 주소를 기억한 때(clean_rule.created_at,
  등록 중 기억 규칙을 1분마다 새로 읽으므로 MARGIN초 여유)보다 앞이고, 그때 원본 상세에 그 배너가 있었으면 → 올라갔을 가능성.
  '그때 원본 상세' = 보낸 뒤 원본 상세를 처음 고친 수정 기록(source_edit_log.before — 원본 상세 창·상세 정리 [원본에 반영]·
  [지금 빼기]·판매 중 상품 연결이 고칠 때마다 고치기 전 상세를 남김)의 고치기 전 상세, 고친 적 없으면 지금 원본 상세.
  → 원본을 이미 정리했어도 보낸 때 상세로 판단한다. 따로 '보낸 배너' 표를 두지 않아도 된다.
- [표본 확인]: 스토어마다 몇 개만 네이버에서 지금 상세(detailContent)를 읽어 배너 주소(원래 주소 또는 네이버에 올린 주소)가 있나 본다.
- [빼고 네이버 반영]: 그 복사본만 '네이버 상세 바꾸기 대기'(상세만) → engine.push_details (스토어 템플릿 상단·하단 그대로 다시 붙임).
"""

import hashlib
import json
import random
import re
import secrets
import threading
import time
import zlib
from urllib.parse import quote

from . import apiuse, banner, naver
from .db import unpack

MARGIN = 120          # 기억한 때보다 이만큼 뒤까지 보낸 것도 '가능성'으로 (등록 중 기억 규칙을 1분마다 새로 읽음)
CHUNK = 2000
SAMPLE_MAX = 30
_DETAIL_MSG = re.compile(r"업스타 내용으로 바꿈 \((\d\d)-(\d\d) (\d\d):(\d\d)")


def ensure(db):
    """listings.detail_at: 네이버 상세(·사진)를 마지막으로 바꾼 때 (push_details 성공) — 처음 한 번 예전 결과 글에서 채움.
    수정 기록은 (원본, 때)만 색인으로 읽게 (고치기 전 상세는 필요한 것만)."""
    from . import srcedit
    srcedit.ensure(db)
    with db.tx() as c:
        c.execute("CREATE INDEX IF NOT EXISTS ix_sel_src_at ON source_edit_log(source_id, at)")
        # 원본마다 상세 이미지 주소 열쇠 지문(순서대로) — 조사 때 원본 16만 개를 풀지 않고 SQLite 안에서 거름
        c.execute("""CREATE TABLE IF NOT EXISTS bscan_idx (source_id INTEGER PRIMARY KEY, upd REAL, n INTEGER NOT NULL DEFAULT 0,
            keys TEXT NOT NULL DEFAULT '')""")
        have = {r[1] for r in c.execute("PRAGMA table_info(listings)").fetchall()}
        if not have or "detail_at" in have:
            return
        c.execute("ALTER TABLE listings ADD COLUMN detail_at REAL")
        now = time.time()
        year = time.localtime(now).tm_year
        for r in c.execute("SELECT id, message FROM listings WHERE origin_no!='' AND message LIKE '%업스타 내용으로 바꿈 (%'").fetchall():
            m = _DETAIL_MSG.search(r[1] or "")
            if not m:
                continue
            mo, d, h, mi = (int(x) for x in m.groups())
            try:
                at = time.mktime((year, mo, d, h, mi, 59, 0, 0, -1))
                if at > now + 86400:
                    at = time.mktime((year - 1, mo, d, h, mi, 59, 0, 0, -1))
            except (OverflowError, ValueError):
                continue
            c.execute("UPDATE listings SET detail_at=? WHERE id=?", (at, r[0]))


# ───────────────────────── 배너 묶음

def banners(db):
    """기억한 배너 묶음 {gid: {id, keys, value, created(가장 이른), rule_ids}} + {열쇠: gid} + {열쇠: 기억한 때}."""
    rm = banner.Remover(db)
    rules = db.q("SELECT id, key, value, created_at FROM clean_rule WHERE kind='image' ORDER BY id")
    key_grp, created, groups = {}, {}, {}
    for r in rules:
        k = r["key"] or banner.url_key(r["value"])
        g = rm.key_grp.get(k)
        if not k or not g:
            continue
        key_grp[k] = g
        created[k] = min(created.get(k, r["created_at"]), r["created_at"])
        x = groups.setdefault(g, {"id": g, "keys": [], "value": r["value"], "created": r["created_at"], "rule_ids": []})
        x["keys"].append(k)
        x["rule_ids"].append(r["id"])
        x["created"] = min(x["created"], r["created_at"])
    return groups, key_grp, created


class Finder:
    """원본 글(압축 푼 JSON)에서 기억한 배너 열쇠 찾기 — 상세를 JSON으로 풀지 않고 글 그대로 정규식 한 번:
    '//호스트/경로' 꼴만 보므로('//'가 나오는 곳만 비교) 규칙이 많아도 빠름. 찾은 것은 주소 열쇠로 다시 확인.
    주소 꼴이 아닌 열쇠(data: 그림·호스트 없는 주소)가 있으면 그것만 상세를 풀어 확인."""

    _END = rb"(?=[?#\"'\\\s>&]|$)"

    def __init__(self, keys):
        self.keys = set(keys)
        self._memo = {}
        hosts, self.any_data, self.full = {}, False, False
        for k in self.keys:
            if k.startswith("data:"):
                self.any_data = True
                continue
            host, sep, path = k.partition("/")
            if not sep or "." not in host:
                self.full = True   # 호스트 없는 주소 → 그런 원본은 상세를 풀어 확인
                continue
            ps = hosts.setdefault(host, set())
            for v in {path, quote(path), quote(path, safe="/:@!$&'()*+,;=")}:
                ps.add(v.encode("utf-8"))
        alts = []
        for host, ps in sorted(hosts.items()):
            alts.append(re.escape(host.encode("utf-8")) + rb"/(?:" + b"|".join(re.escape(p) for p in sorted(ps, key=len, reverse=True)) + rb")")
        self.rx = re.compile(rb"//((?:" + b"|".join(alts) + rb"))" + self._END, re.I) if alts else None

    def maybe(self, raw):
        if self.full or (self.any_data and b"data:" in raw):
            return True
        return bool(self.rx and self.rx.search(raw))

    def found(self, html):
        """상세 HTML 속 기억한 열쇠 → {열쇠: 자리(상단/하단/가운데)}."""
        srcs = banner.img_srcs(html)
        n, out = len(srcs), {}
        for j, s in enumerate(srcs):
            k = banner.url_key(s)
            if k in self.keys and k not in out:
                out[k] = "상단" if j < banner.EDGE_N else "하단" if j >= n - banner.EDGE_N else "가운데"
        return out

    def in_raw(self, raw):
        """압축 푼 원본 JSON → {열쇠: 자리} (없으면 빈 dict)."""
        if self.full or (self.any_data and b"data:" in raw):
            try:
                row = json.loads(raw)
            except ValueError:
                return {}
            return self.found((row or {}).get("상세설명") or "")
        if not self.rx:
            return {}
        out, n, memo = {}, None, self._memo
        for m in self.rx.finditer(raw):
            b = m.group(1)
            k = memo.get(b)
            if k is None:
                k = memo[b] = banner.url_key("https://" + b.decode("utf-8", "ignore")) if len(memo) < 100000 else ""
                if not k:
                    k = banner.url_key("https://" + b.decode("utf-8", "ignore"))
            if k not in self.keys or k in out:
                continue
            if n is None:
                n = raw.count(b"<img") + raw.count(b"<IMG")
            i = m.start()
            j = raw.count(b"<img", 0, i) + raw.count(b"<IMG", 0, i) - 1   # 몇 번째 이미지인가 (자리 표시용)
            out[k] = "상단" if 0 <= j < banner.EDGE_N else "하단" if j >= n - banner.EDGE_N else "가운데"
        return out


# ───────────────────────── 범위

def scope_where(scope):
    """→ (sources 조건 SQL, 값들, 보여 줄 이름). scope: {kind: all|tag|batch, tags:[…] 또는 tag, batch_id}."""
    scope = scope or {}
    kind = scope.get("kind") or "all"
    if kind == "tag":
        from . import srctags
        tags = scope.get("tags")
        if tags is None:
            tags = scope.get("tag")
        w, args = srctags.where({"src_tag": tags, "src_tag_mode": scope.get("mode") or "any"})
        if not w:
            raise ValueError("출처 태그를 골라 주세요.")
        names = ["태그 없음" if t == "__none__" else t for t in srctags.wanted(tags)]
        return w, args, "출처 태그 " + (" + " if scope.get("mode") == "all" else ", ").join(names)
    if kind == "batch":
        bid = int(scope.get("batch_id") or 0)
        if not bid:
            raise ValueError("상세 정리 묶음을 골라 주세요.")
        return ("id IN (SELECT source_id FROM clean_item WHERE batch_id=? AND source_id IS NOT NULL AND status!='deleted')",
                [bid], f"상세 정리 묶음 #{bid}")
    return "1", [], "원본 전체"


def options(db):
    """범위 고르기용: 출처 태그(원본 수 많은 순) · 원본이 있는 상세 정리 묶음(최근 순) · 스토어."""
    from . import srctags
    tags = srctags.counts(db)
    bs = db.q("""SELECT b.id, b.file_name, b.kind, b.created_at, b.done_at, COUNT(i.source_id) AS n
        FROM clean_batch b JOIN clean_item i ON i.batch_id=b.id AND i.source_id IS NOT NULL AND i.status!='deleted'
        GROUP BY b.id ORDER BY b.id DESC LIMIT 60""")
    stores = [{"id": s["id"], "name": s["name"], "code": s["code"]} for s in db.stores()]
    n_rules = db.one("SELECT COUNT(*) AS n FROM clean_rule WHERE kind='image'")["n"]
    return {"tags": tags, "batches": bs, "stores": stores, "rules": n_rules}


# ───────────────────────── 조사

_cache = {"lock": threading.Lock(), "runs": {}}


def _remember(res):
    with _cache["lock"]:
        runs = _cache["runs"]
        runs[res["token"]] = res
        for k in sorted(runs, key=lambda k: runs[k]["at"])[:-6]:
            runs.pop(k, None)


def _sent_at(lst):
    return max(lst.get("registered_at") or 0, lst.get("detail_at") or 0)


def _h(key):
    """주소 열쇠 지문 (10자리 — 16만 원본·수백 규칙에서도 겹칠 일 없음)."""
    return hashlib.blake2b(key.encode("utf-8", "ignore"), digest_size=5).hexdigest()


def _index_row(sid, data, upd):
    try:
        row = json.loads(zlib.decompress(data))
    except (ValueError, zlib.error):
        row = {}
    srcs = banner.img_srcs((row or {}).get("상세설명") or "")
    keys = [_h(banner.url_key(x)) for x in srcs]
    return (sid, upd, len(keys), "|" + "|".join(keys) + "|" if keys else "")


def refresh_index(db, where="1", args=(), progress=None):
    """원본 상세 이미지 지문 표(bscan_idx)를 범위 안에서 바뀐 원본만 새로 (sources.updated_at이 다르면).
    처음 한 번은 원본 전체를 읽어 오래 걸리지만(16만 개 약 20초), 그 뒤로는 바뀐 것만."""
    stale = [r["id"] for r in db.q(f"""SELECT sources.id FROM sources LEFT JOIN bscan_idx x ON x.source_id=sources.id
        WHERE (x.upd IS NULL OR x.upd!=sources.updated_at) AND {where}""", list(args))]
    if not stale:
        return 0
    for i in range(0, len(stale), CHUNK):
        ch = stale[i:i + CHUNK]
        rows = db.q(f"SELECT id, data, updated_at FROM sources WHERE id IN ({','.join('?' * len(ch))})", ch)
        vals = [_index_row(r["id"], r["data"], r["updated_at"]) for r in rows]
        with db.tx() as c:
            c.executemany("INSERT OR REPLACE INTO bscan_idx(source_id, upd, n, keys) VALUES(?,?,?,?)", vals)
        if progress:
            progress(min(i + CHUNK, len(stale)), len(stale), f"원본 상세 이미지 목록 만드는 중 {min(i + CHUNK, len(stale)):,}/{len(stale):,}")
    return len(stale)


def warm_async(db, delay=30):
    """프로그램을 켠 뒤 뒤에서 지문 표를 미리 만들어 둠 (첫 조사도 빠르게) — 조금씩 쉬며."""
    def run():
        time.sleep(delay)
        try:
            db.x("DELETE FROM bscan_idx WHERE source_id NOT IN (SELECT id FROM sources)")
            while True:
                ids = [r["id"] for r in db.q("""SELECT sources.id FROM sources LEFT JOIN bscan_idx x ON x.source_id=sources.id
                    WHERE x.upd IS NULL OR x.upd!=sources.updated_at LIMIT 500""")]
                if not ids:
                    return
                refresh_index(db, f"sources.id IN ({','.join(map(str, ids))})")
                time.sleep(0.2)
        except Exception:  # noqa: BLE001 - 미리 만들기는 실패해도 조사 때 다시
            pass
    threading.Thread(target=run, daemon=True).start()


def audit(db, scope=None, progress=None):
    """→ {token, scope_label, total 범위 원본 수, live 범위 판매 중 복사본 수, banners:[{id, src, keys, n_keys, created, pos,
    remain 원본에 남음, likely 네이버에 올라갔을 가능성, by_store:[{id, code, name, n}], live_with 지금 원본에 남은 것의 판매 중 복사본}],
    seconds}. 원본 번호·복사본 번호는 서버에 잠깐 기억 (보기·지금 빼기·표본 확인·네이버 반영에서 씀)."""
    t0 = time.time()
    where, args, label = scope_where(scope)
    groups, key_grp, created = banners(db)
    res = {"token": secrets.token_hex(8), "at": time.time(), "scope": scope or {"kind": "all"}, "scope_label": label,
           "total": 0, "live": 0, "banners": [], "seconds": 0, "rules": len(key_grp)}
    if not key_grp:
        res["total"] = db.one(f"SELECT COUNT(*) AS n FROM sources WHERE {where}", args)["n"]
        res["seconds"] = round(time.time() - t0, 2)
        res["_sids"], res["_lids"] = {}, {}
        _remember(res)
        return res
    fd = Finder(key_grp)
    newest = max(created.values()) + MARGIN
    # 판매 중 복사본 (원본별) — 기억한 때보다 앞에 보낸 것만 '가능성' 후보
    live_by = {}
    n_live = 0
    for r in db.q("SELECT id, store_id, source_id, registered_at, detail_at FROM listings WHERE origin_no!='' AND status!='deleted'"):
        live_by.setdefault(r["source_id"], []).append(r)
    now_keys = {}     # 원본 → {열쇠: 자리} (지금)
    pos = {}          # gid → [상단, 하단, 가운데]
    in_scope_live = []
    total = db.one(f"SELECT COUNT(*) AS n FROM sources WHERE {where}", args)["n"]
    res["total"] = total
    refresh_index(db, where, args, progress)
    hk = {}   # 열쇠 지문 → 열쇠
    for k in key_grp:
        hk.setdefault(_h(k), k)
    hl = list(hk)
    for i in range(0, len(hl), 200):   # 기억한 배너 지문이 든 원본만 (SQLite 안에서 거름)
        ch = hl[i:i + 200]
        cond = " OR ".join("instr(x.keys, ?)>0" for _ in ch)
        for r in db.q(f"""SELECT x.source_id, x.n, x.keys FROM bscan_idx x JOIN sources ON sources.id=x.source_id
                WHERE ({cond}) AND {where}""", [f"|{h}|" for h in ch] + list(args)):
            f = now_keys.setdefault(r["source_id"], {})
            hs = r["keys"].strip("|").split("|")
            n = r["n"]
            for j, h in enumerate(hs):
                k = hk.get(h)
                if k and k not in f:
                    f[k] = "상단" if j < banner.EDGE_N else "하단" if j >= n - banner.EDGE_N else "가운데"
    for sid, f in now_keys.items():
        seen = set()
        for k, p in f.items():
            g = key_grp[k]
            if g not in seen:
                seen.add(g)
                c = pos.setdefault(g, [0, 0, 0])
                c[0 if p == "상단" else 1 if p == "하단" else 2] += 1
    for r in db.q(f"SELECT id FROM sources WHERE {where}", args) if live_by else ():
        ls = live_by.get(r["id"])
        if ls:
            in_scope_live.extend(ls)
    n_live = len(in_scope_live)
    res["live"] = n_live
    # 보낸 때 원본 상세: 보낸 뒤 처음 고친 기록의 '고치기 전 상세' (없으면 지금 상세)
    cand = [l_ for l_ in in_scope_live if _sent_at(l_) < newest]
    logs = {}
    sids = sorted({l_["source_id"] for l_ in cand})
    for i in range(0, len(sids), 900):
        ch = sids[i:i + 900]
        for r in db.q(f"SELECT id, source_id, at FROM source_edit_log WHERE source_id IN ({','.join('?' * len(ch))}) ORDER BY at", ch):
            logs.setdefault(r["source_id"], []).append((r["at"] or 0, r["id"]))
    before_keys = {}

    def keys_before(log_id):
        if log_id not in before_keys:
            r = db.one("SELECT before FROM source_edit_log WHERE id=?", (log_id,))
            try:
                html = (json.loads((r or {}).get("before") or "{}") or {}).get("상세설명") or ""
            except ValueError:
                html = ""
            before_keys[log_id] = fd.found(html) if html and fd.maybe(html.encode("utf-8", "ignore")) else {}
        return before_keys[log_id]

    likely = {}       # gid → [(lid, store_id)]
    pos_old = {}      # gid → 자리 (보낸 때 상세에서)
    for l_ in cand:
        sent = _sent_at(l_)
        lg = next((lid_ for at, lid_ in logs.get(l_["source_id"], ()) if at > sent), None)
        ks = keys_before(lg) if lg else now_keys.get(l_["source_id"], {})
        if not ks:
            continue
        if lg:   # 원본에서 이미 뺀 배너도 자리(상단·하단)를 알 수 있게
            for k, p in ks.items():
                c = pos_old.setdefault(key_grp[k], [0, 0, 0])
                c[0 if p == "상단" else 1 if p == "하단" else 2] += 1
        hit = set()
        for k in ks:   # 기억한 뒤 보낸 상세에는 빠져 있음: 네이버 상세 바꾸기는 그때 규칙을 새로 읽고, 등록은 1분마다 새로 읽음(MARGIN)
            if (l_.get("detail_at") or 0) <= created[k] and (l_.get("registered_at") or 0) < created[k] + MARGIN:
                hit.add(key_grp[k])
        for g in hit:
            likely.setdefault(g, []).append((l_["id"], l_["store_id"]))
    remain = {}
    for sid, f in now_keys.items():
        for g in {key_grp[k] for k in f}:
            remain.setdefault(g, []).append(sid)
    live_with = {}
    for g, ss in remain.items():
        live_with[g] = sum(len(live_by.get(s, ())) for s in ss)
    stores = {s["id"]: s for s in db.stores()}
    out = []
    for g, x in groups.items():
        p = pos.get(g) or pos_old.get(g) or [0, 0, 0]
        lk = likely.get(g, [])
        by = {}
        for _, st in lk:
            by[st] = by.get(st, 0) + 1
        label = ("상단" if p[0] >= p[1] and p[0] >= p[2] else "하단" if p[1] >= p[2] else "가운데") if any(p) else ""
        out.append({"id": g, "src": x["value"], "keys": x["keys"][:50], "n_keys": len(x["keys"]), "rule_ids": x["rule_ids"],
                    "created": x["created"], "pos": label, "pos_n": p, "remain": len(remain.get(g, [])), "likely": len(lk),
                    "live_with": live_with.get(g, 0),
                    "by_store": [{"id": s, "code": (stores.get(s) or {}).get("code") or f"S{s:02d}", "name": (stores.get(s) or {}).get("name") or f"#{s}", "n": n}
                                 for s, n in sorted(by.items(), key=lambda kv: -kv[1])]})
    out.sort(key=lambda b: (-(b["remain"] + b["likely"]), -b["created"]))
    res["banners"] = out
    res["_sids"] = {g: sorted(v) for g, v in remain.items()}
    res["_lids"] = likely
    res["seconds"] = round(time.time() - t0, 2)
    _remember(res)
    return res


def public(res):
    return {k: v for k, v in res.items() if not k.startswith("_")}


def get(db, token, scope=None):
    """기억한 조사 결과 (없으면 다시 조사)."""
    with _cache["lock"]:
        r = _cache["runs"].get(str(token or ""))
    return r or audit(db, scope)


def summary_text(res):
    rem = sum(1 for b in res["banners"] if b["remain"])
    lk = sum(b["likely"] for b in res["banners"])
    return (f"{res['scope_label']} 원본 {res['total']:,}개 · 기억한 배너 {len(res['banners']):,}개 중 원본에 남은 배너 {rem:,}개"
            f" (원본 {sum(b['remain'] for b in res['banners']):,}곳) · 네이버에 올라갔을 가능성 {lk:,}건")


# ───────────────────────── 보기 · 지금 빼기

def source_list(db, res, gid, page=1, size=100):
    sids = res["_sids"].get(gid, [])
    page = max(1, int(page or 1))
    part = sids[(page - 1) * size: page * size]
    rows = []
    if part:
        m = ",".join("?" * len(part))
        live = {r["source_id"]: r["n"] for r in db.q(f"""SELECT source_id, COUNT(*) AS n FROM listings WHERE source_id IN ({m})
            AND origin_no!='' AND status!='deleted' GROUP BY source_id""", part)}
        for r in db.q(f"SELECT id, name, price, thumb, src_tags FROM sources WHERE id IN ({m}) ORDER BY id", part):
            rows.append({"id": r["id"], "name": r["name"], "price": r["price"], "thumb": r["thumb"],
                         "tags": [t for t in str(r["src_tags"] or "").split("|") if t], "live": live.get(r["id"], 0)})
    return {"total": len(sids), "page": page, "size": size, "items": rows}


def strip_now(db, res, gids, progress=None, should_stop=None):
    """고른 배너를 그 원본 상세에서 지금 뺀다 (원본 상세 창과 같은 수정 기록 → [마지막 수정 되돌리기] 가능).
    지금 등록 중인 원본은 건너뜀. 네이버 상세는 바꾸지 않음 (그건 [빼고 네이버 반영])."""
    from . import srcedit
    groups, key_grp, _ = banners(db)
    gids = [g for g in gids if g in groups]
    keys = {k for g in gids for k in groups[g]["keys"]}
    sids = sorted({s for g in gids for s in res["_sids"].get(g, [])})
    st = {"ok": 0, "same": 0, "busy": 0, "gone": 0, "images": 0, "fail": 0, "total": len(sids)}
    if not keys or not sids:
        st["message"] = "뺄 원본이 없습니다 (이미 다 빠졌음)"
        return st
    busy = set()
    for i in range(0, len(sids), 900):
        ch = sids[i:i + 900]
        busy |= {r["source_id"] for r in db.q(f"SELECT DISTINCT source_id FROM listings WHERE source_id IN ({','.join('?' * len(ch))}) AND status IN ('queued','running')", ch)}
    labels = ", ".join(f"{(groups[g].get('value') or '')[-40:]}" for g in gids[:2])
    for n, sid in enumerate(sids, 1):
        if should_stop and should_stop():
            break
        if sid in busy:
            st["busy"] += 1
            continue
        s = db.one("SELECT data FROM sources WHERE id=?", (sid,))
        if not s:
            st["gone"] += 1
            continue
        row = unpack(s["data"])
        old = str(row.get("상세설명") or "")
        html, k = banner.remove_where(old, lambda src: banner.url_key(src) in keys)
        if not k:
            st["same"] += 1
            continue
        try:
            srcedit._write(db, sid, {**row, "상세설명": html}, "상세(뺀 상하단 빼기)", {"상세설명": old, "옵션상품": row.get("옵션상품")},
                           f"뺀 상하단 전수 조사 · {labels}"[:200])
            st["ok"] += 1
            st["images"] += k
        except Exception:  # noqa: BLE001 - 이 원본만 실패
            st["fail"] += 1
        if progress and (n % 50 == 0 or n == len(sids)):
            progress(n, len(sids), f"원본 상세에서 배너 빼는 중 {n:,}/{len(sids):,}")
    st["message"] = (f"원본 {st['ok']:,}개 상세에서 배너 {st['images']:,}장 뺌 (원본 상세 창 [마지막 수정 되돌리기]로 되돌릴 수 있음)"
                     + (f" · 이미 빠져 있던 {st['same']:,}개" if st["same"] else "")
                     + (f" · 지금 등록 중이라 건너뜀 {st['busy']:,}개 (끝난 뒤 다시)" if st["busy"] else "")
                     + (f" · 실패 {st['fail']:,}개" if st["fail"] else "")
                     + " · 네이버 상세는 그대로 ([빼고 네이버 반영]으로)")
    return st


# ───────────────────────── 네이버 쪽

def _targets(res, gids, store_ids=None):
    """고른 배너가 올라갔을 가능성이 있는 복사본 [(lid, store_id)] (겹치지 않게)."""
    want = {int(s) for s in store_ids or [] if str(s).strip()}
    seen, out = set(), []
    for g in gids:
        for lid, st in res["_lids"].get(g, []):
            if lid in seen or (want and st not in want):
                continue
            seen.add(lid)
            out.append((lid, st))
    return out


def push_preview(db, res, gids, store_ids=None):
    """[빼고 네이버 반영] 확인 창: 스토어별 수 · 잠긴(판매 이력) 수 · 지금 등록 중이라 빠질 수."""
    t = _targets(res, gids, store_ids)
    lids = [lid for lid, _ in t]
    stores = {s["id"]: s for s in db.stores()}
    by, locked, busy = {}, 0, 0
    for i in range(0, len(lids), 900):
        ch = lids[i:i + 900]
        for r in db.q(f"SELECT id, store_id, status, locked, origin_no FROM listings WHERE id IN ({','.join('?' * len(ch))})", ch):
            if not r["origin_no"] or r["status"] == "deleted":
                continue
            if r["status"] in ("queued", "running"):
                busy += 1
                continue
            by[r["store_id"]] = by.get(r["store_id"], 0) + 1
            locked += int(bool(r["locked"]))
    return {"total": sum(by.values()), "busy": busy, "locked": locked,
            "by_store": [{"id": s, "code": (stores.get(s) or {}).get("code") or f"S{s:02d}", "name": (stores.get(s) or {}).get("name") or f"#{s}", "n": n,
                          "blocked": apiuse.blocked(s)} for s, n in sorted(by.items(), key=lambda kv: -kv[1])]}


def mark_push(db, res, gids, store_ids=None):
    """그 복사본만 '네이버 상세 바꾸기 대기'(상세만 — 사진·상품명·가격·옵션 그대로). 판매 중(잠긴 것 포함), 등록 중·내린 것 빼고. → 복사본 번호들"""
    lids = [lid for lid, _ in _targets(res, gids, store_ids)]
    out, now = [], time.time()
    for i in range(0, len(lids), 900):
        ch = lids[i:i + 900]
        ids = [r["id"] for r in db.q(f"""SELECT id FROM listings WHERE id IN ({','.join('?' * len(ch))}) AND origin_no!=''
            AND status NOT IN ('queued','running','deleted')""", ch)]
        if ids:   # 이미 '상세·사진 덮어쓰기'를 기다리던 것은 그대로 (사진도 함께)
            with db.tx() as c:
                c.execute(f"""UPDATE listings SET push_opt=CASE WHEN detail_push IS NULL THEN '' ELSE push_opt END, detail_push=?
                    WHERE id IN ({','.join('?' * len(ids))})""", (now, *ids))
        out += ids
    return out


def _look_keys(db, groups, gids):
    """네이버 상세에서 찾을 열쇠: 기억한 주소 열쇠 + 그 이미지를 네이버에 올린 주소 열쇠 (등록 때 상세 이미지를 네이버로 옮김)."""
    from .engine import DETAIL_SCOPE
    look = {}
    for g in gids:
        for k in groups[g]["keys"]:
            look[k] = g
    want = dict(look)
    for r in db.q("SELECT src, naver_url FROM images WHERE scope=?", (DETAIL_SCOPE,)):
        g = want.get(banner.url_key(r["src"]))
        if g and r["naver_url"]:
            look[banner.url_key(r["naver_url"])] = g
    return look


def sample(db, res, gids, store_ids, n=5, progress=None, should_stop=None):
    """스토어마다 n개(최대 30)만 네이버에서 지금 상세를 읽어 배너가 있나 본다 (상품을 바꾸지 않음).
    올라갔을 가능성이 있는 복사본에서 고르고, 없으면 원본에 아직 남은 것의 판매 중 복사본에서.
    시간당 한도·자동 작업 멈춤 스토어는 읽지 않음. 실패해도 자동으로 다시 읽지 않음."""
    from .tasks import store_tally
    groups, _, _ = banners(db)
    gids = [g for g in gids if g in groups]
    if not gids:
        raise ValueError("배너를 골라 주세요.")
    n = max(1, min(SAMPLE_MAX, int(n or 5)))
    store_ids = [int(s) for s in store_ids or []]
    if not store_ids:
        raise ValueError("스토어를 골라 주세요.")
    look = _look_keys(db, groups, gids)
    likely = {}
    for lid, st in _targets(res, gids):
        likely.setdefault(st, []).append(lid)
    rng = random.Random()
    plan = {}
    for st in store_ids:
        pool = likely.get(st, [])
        kind = "likely"
        if not pool:   # 가능성 없음 → 원본에 남은 것의 판매 중 복사본으로 (올릴 때 빠졌는지 확인)
            sids = sorted({s for g in gids for s in res["_sids"].get(g, [])})
            pool = []
            for i in range(0, len(sids), 900):
                ch = sids[i:i + 900]
                pool += [r["id"] for r in db.q(f"""SELECT id FROM listings WHERE store_id=? AND origin_no!='' AND status!='deleted'
                    AND source_id IN ({','.join('?' * len(ch))})""", [st, *ch])]
            kind = "remain"
        plan[st] = (kind, rng.sample(pool, min(n, len(pool))))
    tally = store_tally(progress, db)
    tally.plan([st for st, (_, ids) in plan.items() for _ in ids])
    stores = {s["id"]: s for s in db.stores(True)}
    out = {"ok": 0, "fail": 0, "held": 0, "found": 0, "stores": [], "n": n}
    total = sum(len(ids) for _, ids in plan.values())
    done = 0
    for st, (kind, ids) in plan.items():
        s = stores.get(st) or {}
        row = {"id": st, "code": s.get("code") or f"S{st:02d}", "name": s.get("name") or f"#{st}", "kind": kind, "checked": 0,
               "found": 0, "clean": 0, "held": 0, "fail": 0, "items": [], "why": ""}
        out["stores"].append(row)
        if not ids:
            row["why"] = "판매 중 복사본이 없음"
            continue
        client = None
        for lid in ids:
            if should_stop and should_stop():
                break
            done += 1
            l_ = db.one("SELECT id, name, origin_no, status FROM listings WHERE id=?", (lid,)) or {}
            why = apiuse.blocked(st)
            if why:
                row["held"] += 1
                row["why"] = why
                out["held"] += 1
                tally(st, held=1)
                continue
            if not l_.get("origin_no") or l_.get("status") == "deleted":
                tally(st, skip=1)
                continue
            try:
                if client is None:
                    client = naver.make_client(s)
                body = client._get_origin(l_["origin_no"])
                html = ((body or {}).get("originProduct") or {}).get("detailContent") or ""
                hit = sorted({look[k] for k in (banner.url_key(x) for x in banner.img_srcs(html)) if k in look})
                row["checked"] += 1
                out["ok"] += 1
                if hit:
                    row["found"] += 1
                    out["found"] += 1
                else:
                    row["clean"] += 1
                row["items"].append({"lid": lid, "name": (l_.get("name") or "")[:60], "origin_no": l_["origin_no"], "found": bool(hit)})
                tally(st, ok=1)
            except apiuse.QuotaPaused as e:
                row["held"] += 1
                row["why"] = str(e)[:120]
                out["held"] += 1
                tally(st, held=1)
            except Exception as e:  # noqa: BLE001 - 이 건만 실패 (다시 읽지 않음)
                row["fail"] += 1
                out["fail"] += 1
                row["items"].append({"lid": lid, "name": (l_.get("name") or "")[:60], "origin_no": l_.get("origin_no"), "error": str(e)[:120]})
                tally(st, fail=1)
            if progress:
                progress(done, total, f"네이버 상세 읽는 중 {done:,}/{total:,}")
    out["gids"] = gids
    out["message"] = (f"표본 확인: 네이버 상세 {out['ok']:,}개 읽음 → 배너 있음 {out['found']:,}개 · 없음 {out['ok'] - out['found']:,}개"
                      + (f" · 한도·멈춤으로 못 읽음 {out['held']:,}" if out["held"] else "") + (f" · 실패 {out['fail']:,}" if out["fail"] else "")
                      + " — " + " · ".join(f"{r['code']} {r['found']}/{r['checked']}" for r in out["stores"]))
    return out
