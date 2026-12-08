"""등록 실행. 여러 스토어를 동시에, 스토어마다 몇 개씩 함께 등록한다.

네이버 호출 한도는 애플리케이션(스토어)마다 따로 매겨지므로, 스토어를 나란히 돌리면 그만큼 빨라진다.
같은 이미지는 디스크 캐시로 한 번만 내려받고, 스토어마다 네이버 서버에 올린다(대표·추가 이미지).
상세 이미지는 모든 스토어가 같은 네이버 주소를 함께 쓴다.
"""

import collections
import json
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import activity, apiuse, config, convert, imgfix, naver, nvstate, optimage, orders, templates, videocheck, watermark

IMAGE_DOWNLOAD_THREADS = 16
DETAIL_SCOPE = 0
GUESS_BASE_SEC = 2.0
GUESS_PER_IMAGE_SEC = 0.35


KIND_COND = {   # 시작할 때 고르는 종류
    "create": "(l.status='planned' AND l.op='create')",
    "refresh": "(l.status='planned' AND l.op='refresh')",
    "delete": "(l.status='planned' AND l.op='delete')",
    "reupload": "(l.status='planned' AND l.op='reupload')",
    "fail": "(l.status='fail')",
}


# 눈검수 안 한 원본이라 새로 올리지 않는 복사본: 그 스토어에 한 번도 안 올린 새 등록
UNREVIEWED_NEW = "l.op='create' AND l.origin_no='' AND l.registered_at IS NULL AND s.eye_at IS NULL"


def listing_targets(db, f):
    """처리할 건: 조건에 맞는 대기·실패 건 (새 등록 / 최신화 / 내리기).
    f['kinds']: 고른 종류만 (create·refresh·delete·fail, 없으면 전부). f['ids']: 고른 복사본만.
    f['status'] 등 화면 거르기 조건을 주면 그 조건에 맞는 것만 ('보이는 것만 시작')."""
    from .inventory import listing_where
    where, args = listing_where(f if f.get("visible") else {**f, "status": "all"})
    kinds = [k for k in (f.get("kinds") or KIND_COND) if k in KIND_COND]
    # 후보상품명이 없는(타스토어 원본 상품명 그대로인) 새 등록은 올리지 않는다 → 복사본 화면 '상품명 변경 필요'
    # 눈검수 안 한 원본의 새 등록도 올리지 않는다 — 그 스토어에 한 번도 안 올린 것만 (최신화 실패 뒤 다시 등록·내린 것 다시 올리기는 그대로)
    cond = (f"({' OR '.join(KIND_COND[k] for k in kinds) or '0'}) AND NOT (l.op IN ('create','reupload') AND l.name_id IS NULL)"
            f" AND NOT ({UNREVIEWED_NEW})")
    where = (where + f" AND {cond}") if where else f" WHERE {cond}"
    return db.q(f"""SELECT l.id, l.store_id, l.source_id, l.name, l.price, l.status, l.message, l.op, l.round,
        l.origin_no, l.channel_no, l.seller_code, l.registered_at, l.name_id, l.round_reset, CASE WHEN l.op='delete' THEN 0 ELSE s.image_count END AS image_count
        FROM listings l JOIN sources s ON s.id=l.source_id{where} ORDER BY l.id""", args)


def estimate(db, targets, cfg):
    workers = max(1, int(cfg.get("workers_per_store") or 1))
    parallel = max(1, int(cfg.get("max_parallel_stores") or 1))
    recent = db.recent_seconds()
    # 내리기만 하는 건은 따로 함께 (delete_workers개, 초당 delete_rps개까지) — 이미지 준비 없이 지우기만
    dw = max(1, min(int(cfg.get("delete_workers") or 5), 8))
    del_sec = max(1.0 / max(0.5, float(cfg.get("delete_rps") or 6)), 0.5 / dw)
    del_n = collections.Counter(t["store_id"] for t in targets if t.get("op") == "delete")
    n_all = len(targets)
    all_store = {t["store_id"] for t in targets}
    targets = [t for t in targets if t.get("op") != "delete"]
    per_store = collections.Counter(t["store_id"] for t in targets)
    if len(recent) >= 5:
        per = sum(recent) / len(recent) + float(cfg.get("delay_sec") or 0)
        basis = f"최근 등록 {len(recent)}건 평균 {per:.1f}초"
        store_sec = {sid: n * per / workers for sid, n in per_store.items()}
    else:
        imgs = collections.Counter()
        for t in targets:
            imgs[t["store_id"]] += t["image_count"]
        store_sec = {sid: (GUESS_BASE_SEC * n + GUESS_PER_IMAGE_SEC * imgs[sid]
                           + float(cfg.get("delay_sec") or 0) * n) / workers for sid, n in per_store.items()}
        basis = "어림값 (실제 등록 기록이 쌓이면 정확해집니다)"
    for sid in all_store:
        store_sec[sid] = store_sec.get(sid, 0) + del_n[sid] * del_sec
    # 스토어를 parallel개씩 나란히 돌릴 때 걸리는 시간 (긴 스토어부터 빈 자리에 배정)
    lanes = [0.0] * min(parallel, max(1, len(store_sec)))
    for sec in sorted(store_sec.values(), reverse=True):
        i = lanes.index(min(lanes))
        lanes[i] += sec
    return {"seconds": max(lanes) if store_sec else 0, "basis": basis, "count": n_all,
            "stores": len(all_store), "workers": workers, "parallel": min(parallel, len(per_store) or 1)}


def seller_code(cfg, store, t):
    """스토어에 등록하는 판매자 관리코드. 기본 '스토어코드-원본번호-회차' (예: S07-0012345-2)."""
    fmt = cfg.get("seller_code_format") or "{store}-{source:07d}-{round}"
    try:
        return fmt.format(store=store.get("code") or f"S{store['id']:02d}", source=t["source_id"], round=t["round"])
    except (KeyError, ValueError, IndexError):
        return f"{store.get('code')}-{t['source_id']:07d}-{t['round']}"


def chem_block(db, source_id, categories, cfg):
    """생활화학/살생물제 판정 때문에 올리면 안 되는 이유 ('' 이면 올려도 됨)."""
    from . import chem
    r = db.one("SELECT chem_judge FROM sources WHERE id=?", (source_id,))
    judge = (r or {}).get("chem_judge") or ""
    if judge == "chemical":
        return "생활화학 보류 · 화학제품으로 판정된 원본입니다 (원본 상품 → '생활화학 보류'에서 검수)"
    if judge == "tool":
        return ""
    row = db.source_row(source_id) or {}
    cat_id, _ = convert.find_category(row.get("카테고리"), categories, cfg)
    if chem.is_chemical(cat_id):
        if judge == "unclear":
            return "생활화학 판정 '애매' · 원본 상품 → '생활화학 보류'에서 물건·화학제품을 정해 주세요"
        return ("생활화학/살생물제 인증 대상 카테고리 · 판정이 필요합니다 (복사본 화면 '생활화학 판정' — 물건이면 "
                "'인증 대상 아님'으로 올라감)")
    return ""


class Stopped(Exception):
    pass


# 이번 실행에 넣은 복사본 하나는 늘 아래 칸 중 딱 하나에만 센다 (스토어별·작업 종류별·전체 모두 같은 규칙).
#   waiting 차례 기다림 · working 처리 중 · ok 성공 · fail 실패 · skipped 건너뜀(잠금·네이버 상태·그새 바뀜)
#   held 시간당 한도·자동 작업 멈춤으로 보내지 않고 대기로 남김 · stopped 중단해서 처리 안 하고 원래 상태로
# total = 모든 칸의 합 (같은 복사본을 다시 넣어도 한 번만), done = ok + fail + skipped, left = waiting + working
BUCKETS = ("waiting", "working", "ok", "fail", "skipped", "held", "stopped")

def _counts():
    return {"total": 0, "done": 0, "left": 0, **{b: 0 for b in BUCKETS}}


class Runner:
    def __init__(self, db):
        self.db = db
        self.lock = threading.Lock()
        self.pause_ev = threading.Event()
        self.stop_ev = threading.Event()
        self.log = collections.deque(maxlen=400)
        self._resume = {}   # 시간당 한도로 멈춘 스토어 → 한도가 풀리면 이어서 할 복사본 번호들
        self._resume_thread = None
        self._items = {}    # 이번 실행 복사본 → {sid, k(작업 종류), b(칸)}
        self._orig = {}     # 이번 실행 복사본 → 넣기 전 상태 {status, op, message, origin_no} (중단하면 이대로 되돌림)
        self._held_orig = {}   # 한도·멈춤으로 대기로 남긴 복사본의 처음 상태 (다음 실행에서 이어서 해도 되돌릴 곳은 이것)
        self._stop_at = {}  # 중단한 시각 (None 키 = 모든 스토어, 스토어 번호 = 그 스토어만) — 한 번 중단한 건은 같은 시각으로 묶음
        self._reset(0)

    # ── 시간당 한도로 멈춘 스토어: 풀리면 이어서

    QUOTA_MSG = "시간당 한도 — {hm} 이후 자동으로 이어서 (그때까지 이 스토어로는 네이버에 요청을 보내지 않음)"
    # 네이버가 앱을 시간당 n회로 묶음(gncp-gw-quota-period: HOURS) → 1시간마다 다시 해도 1건 뒤 또 걸리므로 자동으로 이어서 하지 않음
    LIMITED_MSG = ("시간당 한도 — 네이버가 이 앱을 시간당 {n}로 제한 중 · 자동으로 다시 하지 않음 "
                   "(스토어 카드 안내 확인 후 직접 [시작])")

    def _hold(self, lids, msg):
        lids = [int(x) for x in lids]
        for i in range(0, len(lids), 900):
            ch = lids[i:i + 900]
            m = ",".join("?" * len(ch))
            self.db.x(f"UPDATE listings SET status='planned', stage='', message=? WHERE id IN ({m}) AND status IN ('queued','running')",
                      (msg, *ch))
        self._mark_held(lids)
        return lids

    def _mark_held(self, lids):
        """이번 실행 칸: 대기로 남김 (처음 상태는 기억 — 나중에 중단하면 그리로 되돌림)."""
        with self.lock:
            for lid in lids:
                if lid in self._orig:
                    self._held_orig.setdefault(lid, self._orig[lid])
                self._mv(lid, "held")

    def _pause_hold(self, sid, lids, store_name=""):
        """'이 스토어 자동 작업 멈춤'을 켠 스토어: 남은 건은 보내지 않고 대기로 (자동으로 이어서 하지 않음)."""
        lids = self._hold(lids, apiuse.PAUSE_MSG)
        if lids:
            self._log("info", f"{apiuse.PAUSE_MSG} — 이 스토어 {len(lids):,}건은 보내지 않고 대기로 둠", store_name)

    def _quota_hold(self, sid, lids, store_name=""):
        """이 스토어 남은 건을 대기로 두고(처리 중이던 건 포함) 한도가 풀리면 이어서 할 일로 기억.
        네이버가 앱을 시간당 n회로 묶은 스토어(apiuse.limited)는 대기로만 두고 자동으로 이어서 하지 않음."""
        u = apiuse.until(sid)
        if not u:   # (한도 시각을 모름) 대기로만 두고 이어서 하지 않음
            self._hold(lids, "시간당 한도 — 다시 [시작]하면 이어서")
            return
        if apiuse.limited(sid):
            lids = self._hold(lids, self.LIMITED_MSG.format(n=apiuse.limit_text(sid)))
            if lids:
                self._log("err", f"네이버가 이 앱을 시간당 {apiuse.limit_text(sid)}로 제한 중 — {len(lids):,}건은 대기로 두고 "
                                 "자동으로 다시 하지 않음 (스토어 카드 안내 확인)", store_name)
            return
        lids = self._hold(lids, self.QUOTA_MSG.format(hm=apiuse.hm(u)))
        if lids:
            with self.lock:
                self._resume.setdefault(sid, set()).update(lids)
                ss = self.state["stores"].get(sid)
                if ss is not None:
                    ss["quota_until"] = u
            self._log("err", f"시간당 한도에 걸림 — 이 스토어 {len(lids):,}건은 대기로 두고 {apiuse.hm(u)} 이후 자동으로 이어서", store_name)
        self._resume_watch()

    def _resume_watch(self):
        with self.lock:
            if self._resume_thread and self._resume_thread.is_alive():
                return
            self._resume_thread = threading.Thread(target=self._resume_loop, daemon=True)
            self._resume_thread.start()

    def _resume_loop(self):
        while True:
            time.sleep(20)
            with self.lock:
                if not self._resume:
                    self._resume_thread = None
                    return
                ready = [sid for sid in self._resume if not apiuse.until(sid)]
            for sid in ready:
                self.resume_quota(sid)

    def resume_quota(self, sid, manual=False):
        """한도가 풀린 스토어의 남은 건을 한 번 이어서 (설정 quota_auto_resume). 그사이 사용자가 취소·바꾼 건은 빼고.
        자동으로는: 자동 작업 멈춤을 켠 스토어·네이버가 앱을 시간당 n회로 묶은 스토어는 이어서 하지 않음 (대기로 남음)."""
        with self.lock:
            ids = sorted(self._resume.pop(sid, set()))
        if not ids or not (manual or config.load().get("quota_auto_resume", True)):
            return 0
        if apiuse.auto_paused(sid) or (not manual and apiuse.limited(sid)):
            self._log("info", "한도가 풀렸지만 자동으로 이어서 하지 않음 — "
                      + (apiuse.PAUSE_MSG if apiuse.auto_paused(sid) else f"네이버가 이 앱을 시간당 {apiuse.limit_text(sid)}로 제한 중"),
                      (self.db.store(sid) or {}).get("name", ""))
            return 0
        rows = []
        for i in range(0, len(ids), 900):
            ch = ids[i:i + 900]
            rows += self.db.q(f"""SELECT id FROM listings WHERE id IN ({','.join('?' * len(ch))}) AND store_id=?
                AND status IN ('planned','fail') AND message LIKE '%시간당 한도%'""", (*ch, sid))
        left = [r["id"] for r in rows]
        if not left:
            return 0
        try:
            self.start({"ids": left, "kinds": list(KIND_COND)})
            self._log("info", f"시간당 한도가 풀려 {len(left):,}건을 이어서 합니다", (self.db.store(sid) or {}).get("name", ""))
            return len(left)
        except Exception as e:  # noqa: BLE001 - 다음에 다시 (한 번 더만)
            self._log("err", f"한도가 풀렸지만 이어서 하지 못함: {e}")
            return 0

    def quota_info(self):
        """스토어별 한도 멈춤·이어서 할 건 수 (화면용)."""
        with self.lock:
            return {sid: {"until": apiuse.until(sid), "resume": len(v)} for sid, v in self._resume.items()}

    def _banner(self):
        """기억한 배너 빼기 (1분마다 새로 읽음, 등록 중엔 새로 내려받지 않음)."""
        from . import banner
        b = self.__dict__.get("_banner_rm")
        if not b or time.time() - b[0] > 60:
            b = (time.time(), banner.Remover(self.db))
            self.__dict__["_banner_rm"] = b
        return b[1]

    @staticmethod
    def kind_of(t):
        """작업 종류(화면용): refresh 최신화 / delete 내리기 / reupload 다시 올리기 / create 새로 등록."""
        if t["op"] in ("refresh", "delete") and t.get("origin_no"):
            return t["op"]
        if t["op"] == "reupload":
            return "reupload"
        return "create"

    # ── 이번 실행 수 세기 (self.lock 안에서): 복사본마다 칸 하나 → 스토어·작업 종류·전체 수가 늘 맞음

    def _adj(self, sid, k, b, n, total=0):
        ss = self.state["stores"][sid]
        for d in (self.state, ss, ss["ops"].setdefault(k, _counts())):
            d[b] += n
            d["total"] += total
            d["done"] = d["ok"] + d["fail"] + d["skipped"]
            d["left"] = d["waiting"] + d["working"]

    def _track(self, t, sid):
        """이번 실행에 넣음 (차례 기다림). 이미 넣었던 복사본(한도로 대기로 남겼다가 이어서 등)은 수를 늘리지 않고 칸만 옮김."""
        lid = t["id"]
        old = self._items.get(lid)
        if old:
            self._adj(old["sid"], old["k"], old["b"], -1, total=-1)
            if old["b"] != "held":   # 끝났던 복사본에 새 일 → 되돌릴 곳은 지금 상태
                self._orig[lid] = self._orig_of(t)
        else:
            self._orig[lid] = self._held_orig.get(lid) or self._orig_of(t)
        k = self.kind_of(t)
        self._items[lid] = {"sid": sid, "k": k, "b": "waiting"}
        self._adj(sid, k, "waiting", 1, total=1)

    @staticmethod
    def _orig_of(t):
        return {"status": t["status"], "op": t["op"], "message": t.get("message") or "", "origin_no": t.get("origin_no") or ""}

    def _mv(self, lid, b):
        it = self._items.get(lid)
        if b != "working":
            self.state["current"].pop(lid, None)
        if not it or it["b"] == b:
            return
        self._adj(it["sid"], it["k"], it["b"], -1)
        self._adj(it["sid"], it["k"], b, 1)
        it["b"] = b
        if b in ("ok", "fail", "skipped", "stopped"):
            self._held_orig.pop(lid, None)

    def _new_store(self, name):
        return {"name": name, **_counts(), "ops": {}, "status": "대기", "paused": False, "stopping": False}

    def _reset(self, total):
        self.state = {
            "running": False, "paused": False, "stopping": False, **_counts(),
            "images": 0, "images_reused": 0, "started_at": None, "ended_at": None,
            "paused_sec": 0.0, "paused_at": None, "current": {}, "stores": {}, "error": "",
        }

    # ── 조작

    after_run = None    # (쓰지 않음 — 네이버 반영 대기는 자동으로 다시 보내지 않음. [네이버 반영 다시 시도]로만)

    def _after(self):
        try:
            self.after_run()
        except Exception:  # noqa: BLE001
            pass

    busy_check = None   # web이 정함: 지금 등록을 시작하면 안 되는 이유 (예: 판매 중 상품 연결 진행 중) 또는 None

    def start(self, f):
        why = self.busy_check() if self.busy_check else None
        if why:
            raise RuntimeError(why)
        for _ in range(100):   # 실행이 막 끝나는 중이면 끝날 때까지 잠깐 기다렸다가 새로 시작
            with self.lock:
                if not (self.state["running"] and (getattr(self, "_closing", False) or not getattr(self, "_ctx", None))):
                    break
            time.sleep(0.1)
        with self.lock:
            if self.state["running"]:
                return self._add(f)   # 지금 실행에 더함: 다른 스토어는 함께, 같은 스토어는 그 스토어 차례 뒤에 붙음
            self._name_ctx = {}   # 최신화 새 이름용 스토어 정보 (실행마다 새로 읽음)
            self._tpl_cache = {}  # 스토어 템플릿 상단·하단 HTML (실행마다 새로 만듦)
            cfg = config.load()
            targets = listing_targets(self.db, f)
            if f.get("limit"):
                targets = targets[:int(f["limit"])]
            if not targets:
                from .inventory import listing_where
                where, args = listing_where({**f, "status": "noname"})
                n = self.db.one(f"SELECT COUNT(*) AS n FROM listings l JOIN sources s ON s.id=l.source_id{where}", args)["n"]
                if n:
                    raise RuntimeError(f"처리할 건이 없습니다. 상품명을 아직 안 바꾼 복사본 {n:,}건은 올리지 않습니다 "
                                       "— 복사본 화면 '상품명 변경 필요'에서 상품명을 바꾸세요.")
                raise RuntimeError("처리할 건이 없습니다. (고른 범위·종류 안의 대기·실패 건만 처리합니다)")
            by_store = collections.defaultdict(list)
            for t in targets:
                by_store[t["store_id"]].append(t)
            stores = {}
            for sid in by_store:
                s = self.db.store(sid, with_secret=True)
                phone = (s.get("as_phone") or cfg.get("as_phone") or "").strip()
                if not phone:
                    raise RuntimeError(f"'{s['name']}' 스토어의 A/S 전화번호가 없습니다. 스토어나 설정에서 넣어 주세요.")
                stores[sid] = (s, naver.make_client(s))
            targets, by_store = self._queue(targets, by_store)
            if not targets:
                raise RuntimeError("처리할 건이 없습니다. (그새 다른 작업이 바꿈)")
            self._reset(0)
            self._closing = False
            self._items, self._orig, self._stop_at = {}, {}, {}
            self.state.update(running=True, started_at=time.time())
            self.state["stores"] = {sid: self._new_store(stores[sid][0]["name"]) for sid in by_store}
            for sid, v in by_store.items():
                for t in v:
                    self._track(t, sid)
            self.pause_ev.clear()
            self.stop_ev.clear()
            self.log.clear()
            threading.Thread(target=self._main, args=(cfg, stores, by_store), daemon=True).start()

    def _queue(self, targets, by_store):
        """대기·실패 건만 '처리 중 대기'로 (그새 다른 작업이 바꾼 줄은 빼고), 실패 안내 글은 남김. → 실제로 넣은 것만."""
        ids = [t["id"] for t in targets]
        got = set()
        with self.db.tx() as c:
            for i in range(0, len(ids), 900):
                chunk = ids[i:i + 900]
                m = ",".join("?" * len(chunk))
                c.execute(f"UPDATE listings SET status='queued', stage='', stop_at=NULL, stop_op='' WHERE id IN ({m}) AND status IN ('planned','fail')", chunk)
                got |= {r[0] for r in c.execute(f"SELECT id FROM listings WHERE id IN ({m}) AND status='queued'", chunk).fetchall()}
        targets = [t for t in targets if t["id"] in got]
        nb = collections.defaultdict(list)
        for t in targets:
            nb[t["store_id"]].append(t)
        return targets, {k: v for k, v in nb.items() if k in by_store}

    def _add(self, f):
        """실행 중 [시작]·최신화·내리기: 같은 실행에 더한다 (self.lock 안에서 부름).
        다른 스토어는 바로 함께 돌고, 이미 도는 스토어는 그 스토어 차례 뒤에 붙는다 (같은 스토어 안은 순서대로)."""
        ctx = getattr(self, "_ctx", None)
        if not ctx or getattr(self, "_closing", False) or self.state.get("stopping"):
            raise RuntimeError("등록이 끝나는 중입니다. 잠시 뒤 다시 시작하세요.")
        cfg = ctx["cfg"]
        targets = listing_targets(self.db, f)
        if f.get("limit"):
            targets = targets[:int(f["limit"])]
        if not targets:
            raise RuntimeError("처리할 건이 없습니다. (고른 범위·종류 안의 대기·실패 건만 처리합니다)")
        by_store = collections.defaultdict(list)
        for t in targets:
            by_store[t["store_id"]].append(t)
        new_stores = {}
        for sid in by_store:
            ss = self.state["stores"].get(sid)
            if ss and ss.get("stopping") and sid in ctx["active"] and ss["status"] != "중단":   # 처리 중인 건을 마치는 중 → 받지 않음
                raise RuntimeError(f"'{ss['name']}' 스토어를 중단하는 중입니다 (처리 중인 건까지만 마치는 중). 잠시 뒤 다시 시작하세요.")
            if sid in ctx["stores"]:
                continue
            s = self.db.store(sid, with_secret=True)
            phone = (s.get("as_phone") or cfg.get("as_phone") or "").strip()
            if not phone:
                raise RuntimeError(f"'{s['name']}' 스토어의 A/S 전화번호가 없습니다. 스토어나 설정에서 넣어 주세요.")
            new_stores[sid] = (s, naver.make_client(s))
        targets, by_store = self._queue(targets, by_store)
        if not targets:
            raise RuntimeError("처리할 건이 없습니다. (그새 다른 작업이 바꿈)")
        joined, behind = [], []
        for sid, v in by_store.items():
            if sid in new_stores:
                ctx["stores"][sid] = new_stores[sid]
            seen = {t["id"] for t in ctx["all"].get(sid, [])}
            ctx["all"].setdefault(sid, []).extend(t for t in v if t["id"] not in seen)
            ss = self.state["stores"].get(sid)
            if not ss:
                ss = self.state["stores"][sid] = self._new_store(ctx["stores"][sid][0]["name"])
            for t in v:   # 이미 이번 실행에 있던 복사본(한도로 대기로 남겼다가 이어서 등)은 수를 늘리지 않음
                self._track(t, sid)
            if sid in ctx["active"]:   # 이 스토어가 도는 중 → 그 차례 뒤에 붙음
                if ss.get("stopping"):   # 차례가 오기 전에 중단했던 스토어 → 중단을 풀고 새로 넣은 것만 차례대로
                    ss.update(stopping=False, status="대기")
                    self._stop_at.pop(sid, None)
                ctx["pending"].setdefault(sid, []).extend(v)
                behind.append(sid)
                continue
            ctx["pending"][sid] = list(v)
            ctx["active"].add(sid)
            ss.update(status="대기", paused=False, stopping=False)   # 이 실행에서 끝났던 스토어면 다시 돎 (센 수는 이어서)
            self._stop_at.pop(sid, None)
            ctx["store_q"].put(sid)
            joined.append(sid)
        nm = lambda k: ctx["stores"][k][0]["name"]  # noqa: E731
        if joined:
            self._log("info", f"함께 처리 · " + ", ".join(nm(k) for k in joined))
        for k in behind:
            self._log("info", f"{len(by_store[k]):,}건을 이 스토어 차례 뒤에 붙임", nm(k))
        alive = sum(1 for t in ctx["lanes"] if t.is_alive())
        for _ in range(max(0, min(ctx["parallel"] - alive, len(joined)))):
            ctx["spawn"]()
        return {**self.snapshot_unlocked(), "joined": len(joined), "behind": len(behind), "count": len(targets)}

    def snapshot_unlocked(self):
        return {"running": True, "total": self.state["total"], "added": True}

    def busy_ids(self):
        """지금 실행이 맡은 복사본 번호들 (대기·처리 중)."""
        with self.lock:
            ctx = getattr(self, "_ctx", None)
            if not (self.state["running"] and ctx):
                return []
            return [t["id"] for v in ctx["all"].values() for t in v]

    def store_busy(self, sid):
        """이 스토어가 지금 실행에서 처리 중(또는 차례를 기다리는 중)인가."""
        if not sid:
            return False
        with self.lock:
            ctx = getattr(self, "_ctx", None)
            return bool(self.state["running"] and ctx and int(sid) in ctx["active"])

    def _store_ctl(self, sid, **kw):
        with self.lock:
            ss = self.state["stores"].get(int(sid))
            if not self.state["running"] or not ss:
                return False
            ss.update(kw)
            return True

    def pause_store(self, sid):
        if self._store_ctl(sid, paused=True):
            self._log("info", "이 스토어 일시정지. 지금 처리 중인 건까지만 마칩니다.", self.state["stores"][int(sid)]["name"])

    def resume_store(self, sid):
        if self._store_ctl(sid, paused=False):
            self._log("info", "이 스토어 계속합니다.", self.state["stores"][int(sid)]["name"])

    def stop_store(self, sid):
        """이 스토어만 중단: 지금 처리 중인 건까지만 마치고, 남은 건(한도·멈춤으로 대기로 남긴 것 포함)은 넣기 전 상태로."""
        sid = int(sid)
        with self.lock:
            self._stop_at.setdefault(sid, time.time())
        if self._store_ctl(sid, stopping=True, paused=False):
            self._log("info", "이 스토어 중단. 지금 처리 중인 건까지만 마칩니다.", self.state["stores"][sid]["name"])
            self._drop_pending(sid)
            self._revert_held(sid)
            with self.lock:   # 이미 차례가 끝난 스토어면 바로 '중단'으로
                ctx = getattr(self, "_ctx", None)
                ss = self.state["stores"].get(sid)
                if ss and not (ctx and sid in ctx["active"]):
                    ss.update(status="중단", stopping=False)
                elif ss and ss["status"] == "대기":   # 아직 차례가 안 온 스토어: 남은 것은 이미 되돌림 → 화면에는 바로 '중단'
                    ss["status"] = "중단"

    def pause(self):
        with self.lock:
            if self.state["running"] and not self.state["paused"]:
                self.pause_ev.set()
                self.state.update(paused=True, paused_at=time.time())
                self._log("info", "일시정지. 지금 처리 중인 건까지만 마칩니다.")

    def resume(self):
        with self.lock:
            if self.state["paused"]:
                self.state["paused_sec"] += time.time() - self.state["paused_at"]
                self.state.update(paused=False, paused_at=None)
                self.pause_ev.clear()
                self._log("info", "계속합니다.")

    def stop(self):
        with self.lock:
            running = self.state["running"]
            if running:
                self._stop_at.setdefault(None, time.time())
                self.stop_ev.set()
                self.state["stopping"] = True
                self._log("info", "중단합니다. 지금 처리 중인 건까지만 마칩니다.")
        self.resume()
        if running:
            self._drop_pending(None)
            self._revert_held(None)

    def _drop_pending(self, sid=None):
        """중단: 아직 차례가 안 온 건(그 스토어 차례 뒤에 붙은 것 포함)은 바로 넣기 전 상태로 (처리 중인 건만 마저)."""
        with self.lock:
            ctx = getattr(self, "_ctx", None)
            if not ctx:
                return
            rest = {k: ctx["pending"].pop(k) for k in list(ctx["pending"]) if sid is None or k == sid}
        for k, v in rest.items():
            self._unqueue([t["id"] for t in v], self._stop_time(k))

    def _stop_time(self, sid=None):
        with self.lock:
            return self._stop_at.get(sid) or self._stop_at.get(None) or time.time()

    def _revert_held(self, sid=None):
        """중단: 이번 실행에서 한도·멈춤으로 대기로 남긴 건도 넣기 전 상태로 (한도가 풀려도 이어서 하지 않음)."""
        with self.lock:
            ids = [lid for lid, it in self._items.items() if it["b"] == "held" and (sid is None or it["sid"] == sid)]
            gone = set(ids)
            for k in list(self._resume):
                if sid is None or k == sid:
                    self._resume[k] -= gone
                    if not self._resume[k]:
                        self._resume.pop(k)
        if not ids:
            return
        at = self._stop_time(sid)
        back = []
        for lid in ids:
            o = self._orig.get(lid) or {}
            cur = self.db.one("SELECT status, origin_no FROM listings WHERE id=?", (lid,))
            if not cur or cur["status"] != "planned":   # 그새 사용자가 바꿈 → 그대로
                with self.lock:
                    self._mv(lid, "stopped")
                continue
            if o.get("origin_no") and not cur["origin_no"]:   # 최신화하다 네이버에서 지운 뒤 한도에 걸림 → 판매 중으로는 못 돌림
                self.db.set_listing(lid, None, message="네이버에서 지워짐 — 다시 등록 필요 (중단해서 처리 안 함)", stop_at=at, stop_op="create")
                with self.lock:
                    self._mv(lid, "stopped")
                continue
            self.db.set_listing(lid, "queued", message=o.get("message", ""))
            back.append(lid)
        self._unqueue(back, at)

    # ── 진행 상황

    def _log(self, level, msg, store=""):
        self.log.append({"t": time.time(), "level": level, "msg": msg, "store": store})

    def snapshot(self):
        with self.lock:
            s = dict(self.state)
            s["current"] = [{"lid": k, **v} for k, v in self.state["current"].items()]
            s["stores"] = [{"id": k, **v} for k, v in self.state["stores"].items()]
            now = s["ended_at"] or time.time()
            paused = s["paused_sec"] + ((now - s["paused_at"]) if s["paused_at"] else 0)
            elapsed = (now - s["started_at"] - paused) if s["started_at"] else 0
            s["elapsed"] = elapsed
            s["rate_per_min"] = (s["done"] / elapsed * 60) if elapsed > 0 and s["done"] else None
            s["eta"] = (s["left"] / s["done"] * elapsed) if s["done"] and s["running"] else None
            s["stores"] = [{**x, "ops": {k: dict(v) for k, v in x["ops"].items()}} for x in s["stores"]]
            s["log"] = list(self.log)[-150:]
            s["quota"] = {str(k): {"until": apiuse.until(k), "resume": len(v)} for k, v in self._resume.items()}
            return s

    # ── 실행

    def _main(self, cfg, stores, by_store):
        run_id = self.db.start_run(self.state["total"], len(stores),
                                   note=f"스토어 {len(stores)}곳 · 스토어당 {cfg.get('workers_per_store')}개")
        names = [stores[k][0].get("name") or "" for k in list(stores)[:3]]
        act = activity.add(self.db, "복사·등록", "upload", f"네이버 등록 · 스토어 {len(stores)}곳", count=self.state["total"],
                           status="running", store=", ".join(n for n in names if n) + (" 외" if len(stores) > 3 else ""))
        try:
            self._log("info", f"{self.state['total']:,}건 등록 시작 · 스토어 {len(stores)}곳")
            categories = naver.cached_categories()
            if not categories:
                first = next((c for k, (_, c) in stores.items() if not apiuse.blocked(k)), next(iter(stores.values()))[1])
                categories = first.categories()
            cache = naver.image_cache(cfg)
            parallel = max(1, min(int(cfg.get("max_parallel_stores") or 1), 64))
            store_q = queue.Queue()
            # 할 일이 많은 스토어부터
            for sid in sorted(by_store, key=lambda k: -len(by_store[k])):
                store_q.put(sid)
            with ThreadPoolExecutor(IMAGE_DOWNLOAD_THREADS) as pool:
                lanes = []

                def spawn():
                    t = threading.Thread(target=self._lane, daemon=True, args=(cfg, stores, store_q, categories, pool, cache))
                    lanes.append(t)
                    t.start()
                with self.lock:   # 실행 중 [시작]으로 스토어를 더할 수 있게 (같은 줄·같은 이미지 묶음 공유)
                    self._ctx = {"cfg": cfg, "stores": stores, "store_q": store_q, "lanes": lanes, "spawn": spawn,
                                 "parallel": parallel, "pending": {k: list(v) for k, v in by_store.items()},
                                 "active": set(by_store), "all": {k: list(v) for k, v in by_store.items()}}
                    for _ in range(min(parallel, len(by_store))):
                        spawn()
                while True:   # 모든 줄(스토어 차례)이 끝날 때까지 — 도중에 더한 스토어도
                    with self.lock:
                        alive = [t for t in lanes if t.is_alive()]
                        if not alive:
                            if not store_q.empty() and not self.stop_ev.is_set():
                                spawn()
                                continue
                            self._closing = True   # 이제 더하지 않음
                            break
                    alive[0].join(timeout=0.5)
        except Exception as e:  # noqa: BLE001
            self.state["error"] = str(e)
            self._log("err", f"등록을 시작하지 못했습니다: {e}")
        finally:
            # 중단·오류로 남은 건은 원래 상태로 (실패였던 건은 실패로 — 안내 글 그대로)
            with self.lock:
                self._closing = True
                ctx_ = self._ctx
                self._ctx = None
            if ctx_:
                by_store = ctx_["all"]
            if self.stop_ev.is_set():   # 모두 중단: 한도·멈춤으로 대기로 남긴 건도 넣기 전 상태로
                self._revert_held(None)
            self._back(None, self._stop_time(None))
            with self.lock:   # 처리하지 않고 원래 상태로 돌린 건 → '중단' 칸
                for lid, it in list(self._items.items()):
                    if it["b"] in ("waiting", "working"):
                        self._mv(lid, "stopped")
                for ss_ in self.state["stores"].values():
                    if ss_["status"] not in ("끝", "중단") or (self.stop_ev.is_set() and ss_["stopped"]):
                        ss_["status"] = "중단" if self.stop_ev.is_set() or ss_["stopped"] else "끝"
                    ss_["stopping"] = False
            touched = {t["source_id"] for v in by_store.values() for t in v}
            self.db.recount_sources(touched)
            try:   # '원본·복사본 모두 삭제' 중이던 원본: 남은 것이 없으면 마무리 (중단으로 대기로 돌아간 건 등)
                from . import chem
                for sid_ in touched:
                    if (self.db.one("SELECT drop_pending FROM sources WHERE id=?", (sid_,)) or {}).get("drop_pending"):
                        chem.after_drop(self.db, sid_)
            except Exception:  # noqa: BLE001
                pass
            try:
                orders.rematch(self.db)  # 새로 올린 복사본에 이미 받아 둔 주문이 맞는지
            except Exception:  # noqa: BLE001
                pass
            with self.lock:
                s = self.state
                if s["paused_at"]:
                    s["paused_sec"] += time.time() - s["paused_at"]
                s.update(running=False, paused=False, paused_at=None, stopping=False,
                         ended_at=time.time(), current={})
                self.db.end_run(run_id, s["ok"], s["fail"], s["images"])
                extra = ((f" · 건너뜀 {s['skipped']:,}건" if s["skipped"] else "")
                         + (f" · 시간당 한도·멈춤으로 대기로 남김 {s['held']:,}건" if s["held"] else "")
                         + (f" · 중단해서 원래대로 {s['stopped']:,}건" if s["stopped"] else ""))
                try:
                    self.db.x("UPDATE activity SET ended_at=?, status=?, result=?, error=?, count=? WHERE id=?",
                              (s["ended_at"], "error" if s.get("error") else "stopped" if self.stop_ev.is_set() else "done",
                               f"성공 {s['ok']:,}건 · 실패 {s['fail']:,}건" + extra
                               + f" · 새 이미지 {s['images']:,}장", str(s.get("error") or "")[:500], s["total"], act))
                    activity.set_counts(self.db, act, s["ok"], s["fail"], s["held"],
                                        {str(k): {"id": k, "name": v["name"], "total": v["total"], "done": v["done"], "ok": v["ok"],
                                                  "fail": v["fail"], "held": v["held"]} for k, v in s["stores"].items()})
                    self.db.x("UPDATE runs SET held=? WHERE id=?", (s["held"], run_id))
                except Exception:  # noqa: BLE001
                    pass
                if self.after_run:
                    threading.Thread(target=self._after, daemon=True).start()
                self._log("ok" if not s["fail"] else "info",
                          f"끝: 이번 실행 {s['total']:,}건 — 성공 {s['ok']:,}건, 실패 {s['fail']:,}건" + extra.replace(" · ", ", ")
                          + f", 새로 올린 이미지 {s['images']:,}장")

    def _lane(self, cfg, stores, store_q, categories, pool, cache):
        """스토어 하나씩 맡아 끝까지 처리하고 다음 스토어로. 처리하는 동안 그 스토어에 붙은 건은 이어서 (차례 뒤에)."""
        while not self.stop_ev.is_set():
            try:
                sid = store_q.get_nowait()
            except queue.Empty:
                return
            store0, client = stores[sid]
            synced = False
            while True:
                with self.lock:
                    ctx = self._ctx
                    batch = ctx["pending"].pop(sid, []) if ctx else []
                    ss = self.state["stores"][sid]
                    stopped = self.stop_ev.is_set() or ss.get("stopping")
                    if not batch or stopped:
                        if ctx:
                            ctx["active"].discard(sid)
                        ss["status"] = "중단" if stopped else "끝"
                        ss["stopping"] = False
                        rest = batch
                        break
                rest = []
                paused = apiuse.auto_paused(sid)
                if paused or apiuse.until(sid):   # 자동 작업 멈춤·시간당 한도로 멈춘 스토어 → 보내지 않고 대기로
                    if paused:
                        self._pause_hold(sid, [t["id"] for t in batch], store0["name"])
                    else:
                        self._quota_hold(sid, [t["id"] for t in batch], store0["name"])
                    with self.lock:
                        ss = self.state["stores"][sid]
                        ss["note"] = apiuse.PAUSE_MSG if paused else (
                            f"앱 제한(시간당 {apiuse.limit_text(sid)}) · 대기" if apiuse.limited(sid) else
                            f"한도 걸림 · {apiuse.hm(apiuse.until(sid))} 이후 이어서")
                    continue
                store = self._prepare_batch(cfg, sid, store0, client, batch, synced)
                synced = synced or store.get("_synced")
                with self.lock:
                    self.state["stores"][sid]["status"] = "처리 중"
                # 내리기만 하는 건(이미지 준비 없음)은 따로 여러 개를 함께 (delete_workers, 초당 delete_rps까지 — 거절되면 자동으로 느리게),
                # 나머지(새 등록·최신화·다시 올리기)는 workers_per_store개씩
                dels = [t for t in batch if t["op"] == "delete"]
                rest_b = [t for t in batch if t["op"] != "delete"]
                left = []
                for grp, workers in ((dels, max(1, min(int(cfg.get("delete_workers") or 5), 8))),
                                     (rest_b, max(1, min(int(cfg.get("workers_per_store") or 1), 8)))):
                    if not grp:
                        continue
                    q = queue.Queue()
                    for t in grp:
                        q.put(t)
                    if not left:
                        ths = [threading.Thread(target=self._worker, daemon=True,
                                                args=(cfg, store, client, categories, q, pool, cache)) for _ in range(min(workers, len(grp)))]
                        for t in ths:
                            t.start()
                        for t in ths:
                            t.join()
                    while not q.empty():
                        left.append(q.get_nowait())
                if left and (apiuse.until(sid) or apiuse.auto_paused(sid)):   # 한도·자동 작업 멈춤 → 남은 건은 대기로
                    if apiuse.auto_paused(sid):
                        self._pause_hold(sid, [t["id"] for t in left], store0["name"])
                    else:
                        self._quota_hold(sid, [t["id"] for t in left], store0["name"])
                    left = []
                if left:   # 중단으로 남은 건 → 원래 상태로
                    self._unqueue([t["id"] for t in left], self._stop_time(sid))
            if rest:
                self._unqueue([t["id"] for t in rest], self._stop_time(sid))
            if self.stop_ev.is_set() or self.state["stores"][sid].get("status") == "중단":
                self._revert_held(sid)   # 이 스토어에서 한도·멈춤으로 남긴 것도 넣기 전 상태로

    # 중단으로 처리하지 않은 건: 네이버에 올라가 있던 최신화·내리기·다시 올리기 → 판매 중(성공)으로 되돌림
    # (대기로 남기면 다음 [내리기]·[최신화] 고르기에 끼어 수가 불어남). 실패였던 건은 실패, 새로 올릴 건은 대기.
    # 지우다 끊긴 건(del_mark)·'원본·복사본 모두 삭제' 중인 건은 그대로 대기.
    LIVE_BACK = ("UPDATE listings SET status='success', stop_op=op, op='create', stage='', stop_at=?, message=? "
                 "WHERE status='queued' AND op IN ('refresh','delete','reupload') AND origin_no<>'' AND del_mark IS NULL "
                 "AND source_id NOT IN (SELECT id FROM sources WHERE drop_pending=1)")

    def _back(self, ids=None, at=None):
        """처리하지 않은 건을 원래 상태로: 실패였던 건은 실패, 네이버에 올라가 있던 건은 판매 중(할일 지움), 새로 올릴 건은 등록 대기.
        모두 중단 시각(stop_at)·그때 할일(stop_op)을 남겨 복사본 화면에서 [다시 고르기]로 같은 건을 다시 고를 수 있게.
        at: 중단을 누른 시각 (한 번 중단으로 돌린 건은 모두 같은 시각 → '방금 중단'에 한꺼번에)."""
        now = at or time.time()
        msg = "중단해서 처리 안 함 · " + time.strftime("%m-%d %H:%M", time.localtime(now))
        with self.lock:
            of = {lid for lid, o in self._orig.items() if o["status"] == "fail"}
        chunks = [ids[i:i + 900] for i in range(0, len(ids), 900)] if ids is not None else [None]
        for ch in chunks:
            if ch is not None and not ch:
                continue
            w = f" AND id IN ({','.join('?' * len(ch))})" if ch is not None else ""
            a = list(ch) if ch is not None else []
            fails = [x for x in (ch if ch is not None else of) if x in of]
            for j in range(0, len(fails), 900):
                fc = fails[j:j + 900]
                self.db.x(f"UPDATE listings SET status='fail', stop_at=?, stop_op=op WHERE status='queued' AND id IN ({','.join('?' * len(fc))})",
                          (now, *fc))
            self.db.x(self.LIVE_BACK + w, (now, msg, *a))
            self.db.x("UPDATE listings SET status='planned', stop_at=?, stop_op=op WHERE status='queued'" + w, (now, *a))

    def _unqueue(self, ids, at=None):
        """처리하지 않은 건을 원래 상태로 (실패였던 건은 실패, 올라가 있던 건은 판매 중, 나머지는 대기) → '중단' 칸."""
        ids = list(ids)
        if not ids:
            return
        self._back(ids, at)
        with self.lock:
            for lid in ids:
                self._mv(lid, "stopped")

    def _prepare_batch(self, cfg, sid, store, client, batch, synced):
        """지우는 일(최신화·내리기·다시 올리기)이 있으면: 사장님이 넣은 판매 현황 파일·[판매 이력 확인 완료]가 유효 시간 안인지 본다
        (네이버에 주문은 묻지 않음). 최신화·다시 올리기가 있으면 네이버 상태(판매중지·판매금지·스토어에서 지움)를
        마지막 확인이 재사용 시간(기본 6시간)보다 오래된 때만 스토어마다 한 번 자동으로 확인 — 실패해도 막지 않고 마지막 확인 결과로 진행."""
        sales_ok, sales_err, nv_err = True, "", ""
        if any(t["op"] in ("refresh", "delete", "reupload") and t["origin_no"] for t in batch):
            sales_ok, sales_err = orders.sales_fresh(self.db, sid, cfg)
            if not sales_ok:
                self._log("err", f"{sales_err} — 이 스토어의 최신화·내리기는 하지 않습니다 (판매 현황 파일을 넣고 다시)", store["name"])
        if sales_ok and not synced and any(t["op"] in ("refresh", "reupload") and t["origin_no"] for t in batch):
            need, at, hours = nvstate.due(self.db, sid, cfg)
            if need and not apiuse.until(sid):
                self.db.x("UPDATE stores SET nv_tried_at=? WHERE id=?", (time.time(), sid))   # 실패해도 이 시간 안에는 다시 안 함
                with self.lock:
                    self.state["stores"][sid]["status"] = "네이버 상태 확인 중"
                try:
                    res = nvstate.check_store(self.db, sid, client, should_stop=self.stop_ev.is_set)
                    self._log("info", "네이버 상태 · " + nvstate.summary(res), store["name"])
                except Exception as e:  # noqa: BLE001 - 막지 않음: 적어 둔 상태로 진행
                    nv_err = f"네이버 상태 확인 실패({naver.explain(e)}) — 마지막 확인 결과({nvstate.ago(at)})로 진행"
                    self.db.x("UPDATE stores SET nv_check_err=? WHERE id=?", (nv_err[:500], sid))
                    self._log("warn", nv_err, store["name"])
            synced = True   # 이번 실행에서는 이 스토어를 다시 확인하지 않음 (성공·실패·재사용 모두)
        return {**store, "_sales_ok": sales_ok, "_sales_err": sales_err, "_nv_err": nv_err, "_synced": synced}

    def _wait_if_paused(self, sid=None):
        ss = self.state["stores"].get(sid) if sid is not None else None
        while (self.pause_ev.is_set() or (ss and ss.get("paused"))) and not self.stop_ev.is_set() and not (ss and ss.get("stopping")):
            time.sleep(0.3)
        if self.stop_ev.is_set() or (ss and ss.get("stopping")):
            raise Stopped

    def _worker(self, cfg, store, client, categories, q, pool, cache):
        delay = float(cfg.get("delay_sec") or 0)
        while True:
            if apiuse.until(store["id"]) or apiuse.auto_paused(store["id"]):   # 한도·자동 작업 멈춤 → 더 꺼내지 않음 (남은 건은 레인이 대기로)
                return
            try:
                self._wait_if_paused(store["id"])
                t = q.get_nowait()
            except (Stopped, queue.Empty):
                return
            self._one(cfg, store, client, categories, pool, cache, t)
            self._drop_follow(t, store)
            if delay and t["op"] != "delete":   # 내리기는 초당 속도(delete_rps)로 간격을 맞춤
                time.sleep(delay)

    def _stage(self, lid, label, stage):
        with self.lock:
            it = self._items.get(lid) or {}
            self.state["current"][lid] = {"name": label, "stage": stage, "op": it.get("k", "create"), "store_id": it.get("sid")}

    def _drop_follow(self, t, store):
        """'원본·복사본 모두 삭제'를 이 복사본이 처리 중일 때 걸었으면: 끝난 뒤 올라가 있으면 내리기 대기로, 안 올라갔으면 휴지통으로."""
        from . import chem, trash
        try:
            s = self.db.one("SELECT drop_pending FROM sources WHERE id=?", (t["source_id"],))
            if not s or not s["drop_pending"]:
                return
            l = self.db.one("SELECT id, status, op, origin_no, locked, message FROM listings WHERE id=?", (t["id"],))
            if not l or l["status"] in ("queued", "running") or l["locked"]:
                chem.after_drop(self.db, t["source_id"])
                return
            if l["origin_no"] and l["status"] != "deleted":
                if not (l["status"] == "planned" and l["op"] == "delete"):
                    why = f" · 지난 시도: {l['message'][:120]}" if l["status"] == "fail" and l["message"] else ""   # 못 내린 까닭(판매 이력 확인 전 등)은 남김
                    self.db.set_listing(l["id"], "planned", op="delete", stage="", message="원본·복사본 모두 삭제 — 처리가 끝나 내리기 대기 (다시 시작하면 내림)" + why)
                    self._log("info", f"내리기 대기로 · {t['name'][:40]} (원본·복사본 모두 삭제 중)", store["name"])
                return
            if l["status"] != "deleted" or not l["origin_no"]:
                trash.trash_listings(self.db, [l["id"]])
            chem.after_drop(self.db, t["source_id"])
        except Exception as e:  # noqa: BLE001 - 따라가기 실패는 기록만
            self._log("error", f"원본·복사본 모두 삭제 이어서 하기 실패 · #{t['source_id']}: {e}", store["name"])

    def _one(self, cfg, store, client, categories, pool, cache, t):
        """한 건 처리. op: create(새로 등록) / refresh(지우고 다시 등록) / reupload(다시 올리기) / delete(내리기).
        지우고 다시 올리는 일은 올릴 내용(이미지·템플릿·옵션 그림·등록 내용)을 모두 준비한 뒤에 지우고, 지운 뒤에는 등록만 한다."""
        lid, sid, op = t["id"], store["id"], t["op"]
        label = f"[{store['name']}] {t['name']}"
        t0 = time.time()
        # 보험: 처리 직전에 이 복사본이 정말 이 스토어 것이고 아직 이 실행이 맡은 건인지 다시 확인 (다르면 손대지 않음)
        cur0 = self.db.one("SELECT store_id, status FROM listings WHERE id=?", (lid,))
        if not cur0 or cur0["store_id"] != sid or cur0["status"] != "queued":
            why = ("없어짐" if not cur0 else f"다른 스토어 복사본(#{cur0['store_id']})" if cur0["store_id"] != sid
                   else f"상태가 바뀜({cur0['status']})")
            self._log("err", f"건너뜀 · {t['name'][:40]} · {why} — 이 스토어로 처리하지 않음", store["name"])
            try:
                activity.add(self.db, "복사·등록", "guard", f"처리 직전 확인으로 건너뜀 · #{lid} · {why}", count=1, status="done",
                             store=store["name"])
            except Exception:  # noqa: BLE001
                pass
            self._count(sid, lid, None)
            return
        self.db.set_listing(lid, "running", stage="준비")
        with self.lock:
            self._mv(lid, "working")
        self._stage(lid, label, "준비")
        on_wait = lambda m: self._stage(lid, label, m)  # noqa: E731
        notes = []
        deleted_now = False
        try:
            # 지금 DB 값으로 (실행을 시작한 뒤 이름 바꾸기 등이 끼어들었을 수 있음)
            cur = self.db.one("SELECT name, name_id FROM listings WHERE id=?", (lid,)) or {}
            t = {**t, "name": cur.get("name") or t["name"], "name_id": cur.get("name_id")}
            if op != "delete" and (self.db.one("SELECT drop_pending FROM sources WHERE id=?", (t["source_id"],)) or {}).get("drop_pending"):
                if t["origin_no"] and op in ("refresh", "reupload"):
                    op = "delete"   # 원본·복사본 모두 삭제 중 → 최신화 대신 내리기
                    t = {**t, "op": op}
                else:
                    self.db.set_listing(lid, "fail", stage="", message="원본·복사본 모두 삭제 중이라 올리지 않음")
                    self._count(sid, lid, None)
                    return
            live = op in ("refresh", "delete", "reupload") and bool(t["origin_no"])
            if op != "delete" and not t.get("name_id"):
                raise naver.ApiError("상품명 변경 필요 · 후보상품명이 없습니다 — 타스토어 원본 상품명 그대로는 올리지 않습니다 (복사본 화면에서 상품명 바꾸기)"
                                     + (" — 올라가 있는 상품은 지우지 않았습니다" if live else ""))
            if op in ("create", "reupload"):
                from . import lexicon
                rw = lexicon.repeated_word(str(t["name"] or "").split(), lexicon.get(self.db))
                if rw:
                    raise naver.ApiError(f"상품명에 '{rw}'가 3번 이상 나옵니다 · 복사본 화면에서 상품명 바꾸기로 다시 만드세요")
            if op != "delete":   # 생활화학 판정 (올라가 있는 상품을 지우기 전에 확인)
                why = chem_block(self.db, t["source_id"], categories, cfg)
                if why:
                    raise naver.ApiError(why)
            if live:
                # 판매된 상품은 지우지 않는다: 지우기 직전에 주문을 다시 받고(5분 넘게 지났으면) 잠금을 다시 확인
                if not store.get("_sales_ok", True):
                    raise naver.ApiError(f"판매 이력 확인이 필요해 지우지 않았습니다 · {store.get('_sales_err') or ''} → 복사본 화면 위 "
                                         "[판매 이력 확인]에서 판매 현황 파일을 넣고(또는 [판매 이력 확인 완료]) 같은 버튼을 다시 누르세요")
                lk = self.db.one("SELECT locked, lock_note, price, price_push, nv_status, nv_at, del_mark FROM listings WHERE id=?", (lid,))
                if lk["locked"]:
                    self.db.set_listing(lid, "success", op="create", stage="",
                                        message=f"잠금이라 지우지 않음 ({lk['lock_note']})")
                    # '원본·복사본 모두 삭제' 중이었으면 판매 이력이 있으니 이 줄과 원본은 남김 (나머지는 after_drop이 정리)
                    self._log("info", f"건너뜀 · {t['name'][:40]} · 잠금 ({lk['lock_note']})", store["name"])
                    self._count(sid, lid, None)
                    return
                # 모든 상품: 그 상품이 올라간 날부터 판매 이력을 알아야 지운다
                self._need_sales_history(sid, t)
                if op in ("refresh", "reupload"):
                    # 네이버 상태: 묶음 앞에서 (재사용 시간이 지났으면) 한 번 확인해 적어 둔 값으로 — 모르면 그대로 진행
                    if store.get("_nv_err"):
                        notes.append(store["_nv_err"])
                    nv = lk["nv_status"]
                    if nv == "GONE" and lk["del_mark"]:
                        pass   # 지난번에 지우기를 시작한 뒤 끊김 → 이미 지워진 것: 지우기(없으면 넘어감) 뒤 등록만 이어서
                    elif nv == "GONE":   # 네이버 스토어에 없음 → 판매 중으로 두지 않고 '내림'으로 (다시 올리기로 올릴 수 있음)
                        self._archive(t, op, counted=False)
                        self.db.set_listing(lid, "deleted", op="create", stage="", origin_no="", channel_no="", deleted_at=time.time(),
                                            nv_status="", nv_disp="", message="네이버 스토어에 없는 상품 — '내림'으로 바꿈 (다시 올리기로 올릴 수 있음)")
                        self._log("info", f"내림으로 바꿈 · {t['name'][:40]} · 네이버 스토어에 없음", store["name"])
                        self._count(sid, lid, None)
                        return
                    elif nv and nv not in nvstate.REFRESH_OK:
                        msg = (f"네이버 '{nvstate.label(nv)}' 상태라 {'최신화' if op == 'refresh' else '다시 올리기'}하지 않음"
                               f" (마지막 상태 확인 {nvstate.ago(lk['nv_at'])})")
                        self.db.set_listing(lid, "success", op="create", stage="", message=msg)
                        self._log("info", f"건너뜀 · {t['name'][:40]} · {msg}", store["name"])
                        self._count(sid, lid, None)
                        return
            if op == "delete":
                if live:
                    self._stage(lid, label, "내리는 중")
                    apiuse.pace_wait(sid, cfg.get("delete_rps") or 6)   # 스토어마다 초당 delete_rps개까지 (거절되면 자동으로 느리게)
                    removed = client.delete_product(t["origin_no"], on_wait=on_wait)
                    apiuse.pace_ok(sid)
                    self._archive(t, op, counted=removed is not False)
                    self.db.set_listing(lid, "deleted", op="create", stage="", message="", origin_no="",
                                        channel_no="", deleted_at=time.time(), seconds=time.time() - t0,
                                        nv_status="", nv_disp="")
                    self._log("ok", f"내림 · {t['name'][:40]}", store["name"])
                    self._count(sid, lid, True)
                    from . import chem
                    if chem.after_drop(self.db, t["source_id"]):   # '원본·복사본 모두 삭제'로 내린 것 → 다 내려가면 원본도 휴지통으로
                        self._log("info", f"원본 휴지통으로 (다 내림) · #{t['source_id']}", store["name"])
                else:
                    self.db.set_listing(lid, "deleted", op="create", stage="", deleted_at=time.time())
                    self._count(sid, lid, True)
                return

            # 새 회차 (지우고 다시 올리면 다음 회차, 회차 초기화한 건은 1회차)
            tn = {**t, "round": (1 if t.get("round_reset") else t["round"] + 1), "origin_no": ""} if live else t
            self._stage(lid, label, "올릴 내용 준비")
            row, cat_id, kw = self._prepare(cfg, store, categories, tn)   # 이미지 올리기 전에 빠진 값부터 확인
            tn = {**tn, "price": kw["price"]}
            code = kw["seller_code"]
            # 스토어 템플릿 상단·하단 (이미지는 이 스토어 이름으로 한 번만 올리고 이번 실행 동안 같이 씀)
            tpl = self.__dict__.setdefault("_tpl_cache", {})
            if store["id"] not in tpl:
                self._stage(lid, label, "스토어 상단·하단 이미지 올리는 중")
                tpl[store["id"]] = templates.html(self.db, client, store, on_wait)
            kw["store"] = {**store, "_tpl_top": tpl[store["id"]][0], "_tpl_bottom": tpl[store["id"]][1]}

            thumbs = convert.thumbnails(row)[:10]
            wm = None
            if watermark.enabled(cfg) and thumbs:
                marked = set(thumbs if cfg.get("wm_scope") == "all" else thumbs[:1])
                wm = (marked, lambda data: watermark.apply(data, store, cfg), watermark.signature(cfg, store))
            url_map, n1, _ = self._images(client, pool, cache, sid, thumbs, True, lid, label, on_wait, wm=wm)
            details = convert.detail_images_to_upload(row, cfg)
            tiny = []
            dmap, n2, failed = self._images(client, pool, cache, DETAIL_SCOPE, details, False, lid, label, on_wait, tiny=tiny)
            url_map.update(dmap)
            n_trk = convert.strip_trackers_count(row.get("상세설명") or "")[1] + len(tiny)
            if failed and cfg.get("detail_bad_image") == "fail":
                raise naver.ApiError(f"상세 이미지 {len(failed)}장을 받지 못했거나 그림이 아님 (설정: 그 상품 실패) — 예: {failed[0]}")
            # 옵션 사진 묶음 → 2열 그림 (표·CSS 없이: 모바일에서도 선명하고 늘 2열)
            boxes = convert.option_boxes(row, cfg, store)
            if boxes:
                kw["opt_urls"] = self._option_images(client, cache, boxes, convert.option_look(cfg, store), lid, label, on_wait)
            body = convert.build_body(row, cfg, cat_id, url_map, **kw)
            if failed or tiny:   # 못 받거나 그림이 아닌 상세 이미지·추적 그림은 그 한 장만 빼고 올림 (네이버 밖 주소가 남지 않게)
                body["originProduct"]["detailContent"] = drop_images(body["originProduct"]["detailContent"], failed + tiny)
            if failed:
                notes.append(f"상세 이미지 {len(failed)}장 빼고 올림 (못 받음·그림 아님)")
            if n_trk:
                notes.append(f"추적 그림 {n_trk}개 뺌")
            n_vid = self.__dict__.get("_vid_n", {}).pop(lid, 0)
            if n_vid:
                notes.append(f"열리지 않는 동영상 {n_vid}개 뺌")
            iss = convert.mobile_issues(body["originProduct"]["detailContent"])
            if iss:   # 스토어 상단·하단 HTML 등에 남은 것
                notes.append("모바일에서 흐린 캡처로 보일 수 있음: " + ", ".join(iss))

            if live:   # 여기까지 모두 준비됨 → 이제 지우고, 지운 뒤에는 등록만
                # 준비하는 동안 판매 현황 파일로 잠겼을 수 있음 → 지우기 바로 앞에서 잠금을 한 번 더 확인
                lk2 = self.db.one("SELECT locked, lock_note FROM listings WHERE id=?", (lid,))
                if lk2 and lk2["locked"]:
                    self.db.set_listing(lid, "success", op="create", stage="", message=f"잠금이라 지우지 않음 ({lk2['lock_note']})")
                    self._log("info", f"건너뜀 · {t['name'][:40]} · 잠금 ({lk2['lock_note']})", store["name"])
                    self._count(sid, lid, None)
                    return
                # 최신화 = [내리기] 그대로 → 바로 이어서 [다시 올리기] 그대로 (올릴 내용은 위에서 이미 다 준비함)
                had_mark = (self.db.one("SELECT del_mark FROM listings WHERE id=?", (lid,)) or {}).get("del_mark")
                self._stage(lid, label, "내리는 중")
                self.db.set_listing(lid, None, del_mark=had_mark or time.time())
                removed = client.delete_product(t["origin_no"], on_wait=on_wait)
                if removed is False and not had_mark:
                    # 네이버에 이 번호가 없음(404) → 저장된 번호가 틀렸을 수 있어 다시 올리지 않음 (같은 상품이 두 개 되지 않게)
                    msg = f"네이버에 이 상품번호({t['origin_no']})가 없어 다시 올리지 않음 — 중복 방지, 확인 필요"
                    self.db.set_listing(lid, "fail", stage="", message=msg, del_mark=None, seconds=time.time() - t0)
                    self._log("err", f"멈춤 · {t['name'][:40]} · {msg}", store["name"])
                    self._count(sid, lid, False)
                    return
                if had_mark:
                    self._log("info", f"지난번 내리다 끊긴 건 이어서 다시 올림 ({time.strftime('%m-%d %H:%M', time.localtime(had_mark))}에 내리기 시작"
                              + (", 네이버에 이미 없음" if removed is False else "") + f") · {t['name'][:40]}", store["name"])
                # 이미 스토어에서 지운 상품이면 지난 연결 확인 수에 이미 빠져 있을 수 있어, 남은 자리 계산에 '지움'으로 세지 않는다
                self._archive(t, op, counted=removed is not False)
                deleted_now = True
                self.db.set_listing(lid, None, op="create", round=tn["round"], origin_no="", channel_no="",
                                    deleted_at=time.time(), round_reset=0, nv_status="", nv_disp="", del_mark=None)
                self._log("ok", f"내림 · {t['name'][:40]} ({t['origin_no']})", store["name"])
                old_no = str(t["origin_no"])
            self._stage(lid, label, "다시 올리는 중" if live else "등록 중")
            res, tries = None, (3 if deleted_now else 1)
            for k in range(tries):   # 지운 뒤라면 등록을 몇 번 다시 시도 (상품이 비어 있지 않게)
                try:
                    res = client.create_product(body, on_wait=on_wait)
                    break
                except Exception:  # noqa: BLE001
                    if k == tries - 1:
                        raise
                    self._stage(lid, label, f"등록 다시 시도 {k + 2}/{tries}")
                    time.sleep(3)
            if ((body["originProduct"].get("detailAttribute") or {}).get("unitCapacity") or {}).get("unitPriceYn") is False:
                notes.append("가격표시제 대상 카테고리 → 단위가격 '사용 안 함'으로 등록")
            shown = int(body["originProduct"]["salePrice"])
            sec = time.time() - t0
            new_no = str(res.get("originProductNo", ""))
            if live:
                swap = f"내림({old_no}) → 다시 올림({new_no})"
                if new_no == old_no:
                    swap += " — 주의: 새 번호가 예전 번호와 같음 (확인 필요)"
                notes.insert(0, swap)
            self.db.set_listing(lid, "success", op="create", stage="", message=" / ".join(notes), seconds=sec,
                                seller_code=code, registered_at=time.time(),
                                sale_shown=shown, nv_status="SALE", nv_disp="ON", nv_at=time.time(), price=tn["price"], nv_price=tn["price"], price_push=None, detail_push=None,
                                origin_no=str(res.get("originProductNo", "")),
                                channel_no=str(res.get("smartstoreChannelProductNo", "")))
            what = {"refresh": "최신화", "reupload": "다시 올리기"}.get(op, "등록")
            self._log("ok", f"{what} 완료 · {tn['name'][:40]} ({sec:.1f}초, 새 이미지 {n1 + n2}장)"
                      + (f" · {notes[0]}" if live else ""), store["name"])
            self._count(sid, lid, True)
        except apiuse.StorePaused:   # 자동 작업 멈춤을 켬: 실패로 두지 않고 대기
            if deleted_now:
                self.db.set_listing(lid, None, message="네이버에서 지워짐 — 멈춤을 끄면 다시 등록")
            self.db.set_listing(lid, "queued", stage="")
            self._pause_hold(sid, [lid], store["name"])
            if deleted_now:
                self.db.set_listing(lid, None, message=f"네이버에서 지워짐 — {apiuse.PAUSE_MSG} (멈춤을 끄면 다시 등록)")
        except apiuse.QuotaPaused as e:   # 시간당 한도: 실패로 두지 않고 대기 → 한도가 풀리면 이어서
            if deleted_now:
                self.db.set_listing(lid, None, message="네이버에서 지워짐 — 한도가 풀리면 다시 등록")
            self.db.set_listing(lid, "queued", stage="")
            self._quota_hold(sid, [lid], store["name"])
            if deleted_now:
                self.db.set_listing(lid, None, message="네이버에서 지워짐 — " + self.QUOTA_MSG.format(hm=apiuse.hm(e.until)) + " (다시 등록)")
        except Exception as e:  # noqa: BLE001 - 한 건의 실패는 기록하고 다음으로
            msg = naver.explain(e)[:900]
            if deleted_now:   # 네이버에서는 이미 지워짐 → 눈에 띄게
                msg = "네이버에서 지워짐 — 다시 등록 필요 (실패 재시도로 다시 올리세요): " + msg
            self.db.set_listing(lid, "fail", stage="", message=msg, seconds=time.time() - t0)
            self._log("err", f"실패 · {t['name'][:40]} · {msg}", store["name"])
            self._count(sid, lid, False)

    def _prepare(self, cfg, store, categories, t):
        """올릴 내용 준비·확인 (row, 카테고리 번호, build_body 인자). 막히는 게 있으면 여기서 예외 — 최신화는 지우기 전에 부른다.
        가격은 올리는 이 순간의 기준으로 다시 정한다 (기준 가격 × 스토어 가격 차이 %). 등록·최신화·다시 올리기 모두 같게.
        모든 복사본 같은 규칙: 손님 가격 = 기준 가격 × (1 + 그 스토어 가격 차이 %), 옵션 추가금도 같은 %."""
        sid, lid = store["id"], t["id"]
        row = self.db.source_row(t["source_id"])
        row, _ = self._banner().strip_row(row)   # 기억한 배너(다른 스토어 상하단)는 보낼 상세에서 뺌 — 원본은 그대로, 내 템플릿은 안 뺌
        row, nv = videocheck.strip_row(self.db, row, cfg)   # 열리지 않는(지워진·막힌) 동영상은 뺌 — 열리는 것·모르는 것은 그대로
        self.__dict__.setdefault("_vid_n", {})[lid] = nv
        cat_id, _ = convert.find_category(row.get("카테고리"), categories, cfg)
        if not cat_id:
            raise convert.ConvertError(f"카테고리 '{row.get('카테고리')}'를 스마트스토어에서 찾지 못했습니다.")
        base = (self.db.one("SELECT price FROM sources WHERE id=?", (t["source_id"],)) or {}).get("price") or convert.net_price(row)
        price = convert.store_price(base, cfg, store)   # 기준 가격 × 그 스토어 가격 차이 %
        if price != t["price"]:
            self.db.set_listing(lid, None, price=price)
        kw = dict(name=t["name"], price=price, importer=convert.importer_for(store, cfg),
                  as_phone=store.get("as_phone") or cfg.get("as_phone"), seller_code=seller_code(cfg, store, t), store=store)
        convert.build_body(row, cfg, cat_id, **kw)
        return row, cat_id, kw

    def _need_sales_history(self, sid, t):
        """모든 상품: 그 상품이 올라간 날부터 그 스토어 판매 이력(주문)을 빈틈없이 알고 있을 때만 지운다
        (처음 주문을 받는 스토어는 최근 며칠치뿐이라 그 전에 팔린 상품을 모르고 지울 수 있음)."""
        st = self.db.one("SELECT orders_from, orders_synced_to FROM stores WHERE id=?", (sid,)) or {}
        kf = orders.known_from(st)
        reg = t.get("registered_at") or 0
        if not kf or kf > reg + 3600:
            d = time.strftime("%Y-%m-%d", time.localtime(reg)) if reg else "올라간 날"
            have = f"지금은 {time.strftime('%Y-%m-%d', time.localtime(kf))}부터만 있음" if kf else "아직 받은 주문 없음"
            raise naver.ApiError(f"판매 이력 확인 전이라 지우지 않음 · 이 상품은 {d}에 올라갔는데 주문은 {have} → "
                                 f"복사본 화면 위 [판매 이력 확인]에서 판매자센터 주문 파일을 넣거나 팔린 것을 직접 잠근 뒤 "
                                 f"'판매 이력 확인 완료' 후 같은 버튼([내리기]/[최신화])을 다시 누르면 다시 시도합니다")

    def _count(self, sid, lid, ok):
        """ok: True 성공 / False 실패 / None 건너뜀"""
        with self.lock:
            self._mv(lid, "skipped" if ok is None else "ok" if ok else "fail")

    def _archive(self, t, reason, counted=True):
        """지운 회차를 기록에 남긴다. counted=False면 남은 자리 계산(연결 확인 뒤 지운 수)에 넣지 않는다."""
        self.db.x("""INSERT INTO listing_history(listing_id, round, name, price, seller_code, origin_no, channel_no,
            registered_at, deleted_at, reason) VALUES(?,?,?,?,?,?,?,?,?,?)""",
                  (t["id"], t["round"], t["name"], t["price"], t["seller_code"] or "", t["origin_no"],
                   t["channel_no"] or "", t["registered_at"], time.time() if counted else 0, reason))

    def _option_images(self, client, cache, boxes, look, lid, label, on_wait):
        """옵션 사진 묶음마다 2열 그림을 그려 네이버에 올린 주소들. 같은 그림은 한 번만 올리고 모든 스토어가 같이 쓴다.
        못 만들면(옵션 사진을 못 받음, 글꼴 없음) 등록하지 않는다 — 한 줄에 하나씩 쌓이거나 흐린 상세로 올라가지 않게."""
        style, color, sname = (tuple(look) + ("",))[:3]
        dl = naver.downloader()
        out = []
        for box in boxes:
            k = optimage.key(box, style, color, sname)
            keys = [f"optimg:{k}:{i}" for i in range(optimage.count(len(box["cards"])))]
            saved = self.db.image_map(DETAIL_SCOPE, keys)
            if len(saved) < len(keys):
                self._stage(lid, label, "옵션표 그림 만드는 중")
                try:
                    imgs = optimage.build(box, style, color, lambda u: dl(u, cache)[0], sname)
                except Exception as e:  # noqa: BLE001 - 사진 받기·그리기 실패는 이 건만 실패로
                    raise convert.ConvertError(f"옵션표 그림을 만들지 못했습니다 ({e}). 다시 시도해 주세요.") from None
                need = [(kk, data) for kk, data in zip(keys, imgs) if kk not in saved]
                for j in range(0, len(need), naver.IMAGES_PER_CALL):
                    chunk = need[j:j + naver.IMAGES_PER_CALL]
                    urls = client.upload_images([(kk, data, "image/jpeg") for kk, data in chunk], on_wait=on_wait)
                    pairs = [(kk, u) for (kk, _), u in zip(chunk, urls)]
                    self.db.save_images(DETAIL_SCOPE, pairs)
                    saved.update(pairs)
                    with self.lock:
                        self.state["images"] += len(chunk)
            out.append([saved[kk] for kk in keys])
        return out

    def _images(self, client, pool, cache, scope, srcs, required, lid, label, on_wait, wm=None, tiny=None):
        """(원본→네이버 주소, 새로 올린 수, 못 받은 주소). required면 하나라도 못 받으면 실패.
        wm=(워터마크 넣을 원본 주소들, 변환 함수, 서명): 그 이미지는 워터마크를 넣어 따로 올리고 따로 기억한다."""
        if not srcs:
            return {}, 0, []
        marked, fn, sig = wm or (set(), None, "")
        key = {u: (f"{u}#wm{sig}" if u in marked else u) for u in srcs}
        saved = self.db.image_map(scope, list(key.values()))
        url_map = {u: saved[k] for u, k in key.items() if k in saved}
        need = [u for u in srcs if u not in url_map]
        with self.lock:
            self.state["images_reused"] += len(srcs) - len(need)
        if not need:
            return url_map, 0, []
        kind = "대표·추가" if required else "상세"
        self._stage(lid, label, f"{kind} 이미지 받는 중 0/{len(need)}")
        dl = naver.downloader()
        futures = [(u, pool.submit(dl, u, cache)) for u in need]
        got, failed = [], []
        for i, (u, fut) in enumerate(futures, 1):
            try:
                data, ctype = fut.result()
                data, ctype = imgfix.normalize(data, ctype, u)   # WEBP·AVIF·CMYK·너무 큰 그림 → JPG
                if u in marked and fn:
                    try:
                        data, ctype = fn(data), "image/jpeg"
                    except Exception as e:  # noqa: BLE001 - 그림이 아니면(시연 모드 등) 워터마크 없이
                        self._log("warn", f"워터마크 못 넣음 · {e}")
                got.append((u, data, ctype))
            except Exception as e:  # noqa: BLE001
                if isinstance(e, imgfix.TinyImage) and not required and tiny is not None:
                    tiny.append(u)   # 보이지 않는 추적 그림 → 실패가 아니라 그냥 뺌
                    continue
                if required:
                    if isinstance(e, imgfix.BadImage):
                        raise naver.ApiError(f"대표/추가 이미지: {e}") from None
                    raise naver.ApiError(f"대표/추가 이미지를 내려받지 못했습니다: {e}")
                failed.append(u)
            if i % 5 == 0 or i == len(need):
                self._stage(lid, label, f"{kind} 이미지 받는 중 {i}/{len(need)}")
        sent = 0
        for i in range(0, len(got), naver.IMAGES_PER_CALL):
            chunk = got[i:i + naver.IMAGES_PER_CALL]
            self._stage(lid, label, f"{kind} 이미지 올리는 중 {sent}/{len(got)}")
            new_urls = client.upload_images(chunk, on_wait=on_wait)
            pairs = list(zip([u for u, _, _ in chunk], new_urls))
            self.db.save_images(scope, [(key[u], n) for u, n in pairs])
            url_map.update(pairs)
            sent += len(chunk)
            with self.lock:
                self.state["images"] += len(chunk)
        return url_map, sent, failed


# ───────────────────────── 네이버 상세 바꾸기 (원본 상세를 고친 뒤, 판매 중 복사본의 상세만 — 지우지 않음)

def detail_pending_count(db, store_id=None):
    w, a = "detail_push IS NOT NULL AND origin_no!='' AND status!='deleted'", []
    if store_id:
        w += " AND store_id=?"
        a.append(int(store_id))
    return db.one(f"SELECT COUNT(*) AS n FROM listings WHERE {w}", a)["n"]


OVERWRITE = "스스에 업스타 상세·사진 덮어쓰기"


def mark_info_push(db, lids, info=False):
    """[스스에 업스타 상세·사진 덮어쓰기]: 고른 복사본 중 판매 중(잠긴 것 포함, 등록 중 제외)에 '네이버 반영 대기 — 상세·사진'.
    info: 브랜드·제조사·모델명도 지금 설정대로 맞추기 (기본 안 함). 이미 대기 중이던 것에 '맞추기'가 걸려 있었으면 그대로 둠. → 건 복사본 번호들"""
    out, now = [], time.time()
    lids = [int(x) for x in lids]
    for i in range(0, len(lids), 900):
        ch = lids[i:i + 900]
        rows = db.q(f"""SELECT id FROM listings WHERE id IN ({','.join('?' * len(ch))}) AND origin_no!=''
            AND status NOT IN ('queued','running','deleted')""", ch)
        ids = [r["id"] for r in rows]
        if ids:
            with db.tx() as c:
                c.execute(f"""UPDATE listings SET detail_push=?,
                    push_opt=CASE WHEN ? OR (detail_push IS NOT NULL AND push_opt LIKE '%info%') THEN 'img,info' ELSE 'img' END
                    WHERE id IN ({','.join('?' * len(ids))})""", (now, int(bool(info)), *ids))
        out += ids
    return out


def mark_detail_push(db, sids):
    """원본 상세를 고쳤을 때: 그 원본의 판매 중 복사본(잠긴 것 포함 — 지우지 않으니까)에 '네이버 상세 바꾸기 대기'. → 건 복사본 번호들"""
    sids = [int(s) for s in sids]
    out, now = [], time.time()
    for i in range(0, len(sids), 900):
        ch = sids[i:i + 900]
        m = ",".join("?" * len(ch))
        rows = db.q(f"SELECT id FROM listings WHERE source_id IN ({m}) AND origin_no!='' AND status!='deleted'", ch)
        ids = [r["id"] for r in rows]
        if ids:   # 상세만 (이미 '상세·사진 덮어쓰기'를 기다리던 것은 그대로 — 사진도 함께)
            with db.tx() as c:
                c.execute(f"""UPDATE listings SET push_opt=CASE WHEN detail_push IS NULL THEN '' ELSE push_opt END, detail_push=?
                    WHERE id IN ({','.join('?' * len(ids))})""", (now, *ids))
        out += ids
    return out


def push_details(db, lids=None, store_id=None, progress=None, should_stop=None):
    """'네이버 반영 대기 — 상세(·사진)'인 판매 중 복사본을 네이버에서 지금 업스타 내용으로 덮어쓴다 (지우지 않음 → 상품번호·리뷰·판매 기록 그대로).
    상세는 등록 때와 똑같이 만든다: 스토어 상단·하단 템플릿, 상세 이미지는 네이버 주소로 올림(이미 올린 것은 다시 씀), 옵션표 그림.
    push_opt에 'img'면 대표·추가 이미지도 등록 때와 똑같이 (원본 이미지 → JPG로 맞춤 → 스토어 워터마크 → 네이버 이미지 서버, 올린 것은 다시 씀),
    'info'면 브랜드·제조사·모델명도 지금 설정대로. 상품명·가격·옵션·카테고리·배송은 건드리지 않음.
    지금 등록·최신화 중인 것은 건너뛰고 대기로 남김. 실패하면 대기로 남아 [네이버 반영 다시 시도]로만 다시 (자동으로 다시 보내지 않음).
    시간당 한도·자동 작업 멈춤인 스토어는 보내지 않음 (대기로 남음)."""
    w, a = "l.detail_push IS NOT NULL AND l.origin_no!='' AND l.status NOT IN ('queued','running','deleted')", []
    if lids:
        lids = [int(x) for x in lids]
        w += f" AND l.id IN ({','.join('?' * len(lids))})"
        a += lids
    if store_id:
        w += " AND l.store_id=?"
        a.append(int(store_id))
    rows = db.q(f"""SELECT l.id, l.store_id, l.source_id, l.name, l.price, l.round, l.seller_code, l.origin_no, l.registered_at, l.push_opt
        FROM listings l WHERE {w} ORDER BY l.store_id, l.id""", a)
    out = {"ok": 0, "fail": 0, "quota": 0, "held": 0, "errors": [], "images": 0}
    if not rows:
        out["message"] = "덮어쓸 판매 중 상품이 없습니다 (지금 등록 중인 것은 끝난 뒤 [네이버 반영 다시 시도])"
        return out
    from .tasks import store_tally
    tally = store_tally(progress, db)   # 화면 위 진행 상자: 스토어별 n/전체 · 성공·실패·한도로 남음
    tally.plan([t["store_id"] for t in rows])
    cfg = config.load()
    categories = naver.cached_categories() or {}
    helper = Runner(db)   # 등록에 쓰는 이미지 올리기·옵션표 그림을 그대로 씀 (실행 상태와는 따로)
    cache = naver.image_cache(cfg)
    clients, tpl = {}, {}
    with ThreadPoolExecutor(IMAGE_DOWNLOAD_THREADS) as pool:
        for n, t in enumerate(rows, 1):
            if should_stop and should_stop():
                break
            lid = t["id"]
            opt = set(str(t.get("push_opt") or "").split(","))
            what = "상세·사진" if "img" in opt else "상세"
            if "info" in opt:
                what += "·브랜드·제조사·모델명"
            cur = db.one("SELECT store_id, status, origin_no FROM listings WHERE id=?", (lid,))
            if not cur or cur["store_id"] != t["store_id"] or cur["origin_no"] != t["origin_no"] or cur["status"] in ("queued", "running", "deleted"):
                tally(t["store_id"], skip=1)
                continue   # 보험: 그새 다른 스토어로 옮겨졌거나 처리 중·내림 → 이 스토어로 보내지 않음
            if apiuse.blocked(t["store_id"]):   # 시간당 한도·자동 작업 멈춤 스토어 → 보내지 않고 대기로 남김
                out["quota"] = out.get("quota", 0) + 1
                tally(t["store_id"], held=1)
                continue
            try:
                store = db.store(t["store_id"], with_secret=True)
                if not store:
                    raise naver.ApiError("스토어가 없습니다")
                if t["store_id"] not in clients:
                    clients[t["store_id"]] = naver.make_client(store)
                client = clients[t["store_id"]]
                row = db.source_row(t["source_id"])
                if row is None:
                    raise naver.ApiError("원본이 없습니다")
                row, _ = helper._banner().strip_row(row)   # 기억한 배너는 보낼 상세에서 뺌
                row, _ = videocheck.strip_row(db, row, cfg)   # 열리지 않는 동영상도 뺌
                cat_id, _ = convert.find_category(row.get("카테고리"), categories, cfg)
                if t["store_id"] not in tpl:
                    tpl[t["store_id"]] = templates.html(db, client, store, None)
                st = {**store, "_tpl_top": tpl[t["store_id"]][0], "_tpl_bottom": tpl[t["store_id"]][1]}
                kw = dict(name=t["name"], price=t["price"], importer=convert.importer_for(store, cfg),
                          as_phone=store.get("as_phone") or cfg.get("as_phone"), seller_code=t["seller_code"] or seller_code(cfg, store, t), store=st)
                label = (t["name"] or "")[:40]
                url_map, images = {}, None
                if "img" in opt:   # 대표·추가 이미지: 등록과 똑같이 (최대 10장, 워터마크는 스토어·설정대로)
                    thumbs = convert.thumbnails(row)[:10]
                    if not thumbs:
                        raise naver.ApiError("원본에 대표 이미지가 없습니다 (사진은 덮어쓰지 않음)")
                    wm = None
                    if watermark.enabled(cfg):
                        marked = set(thumbs if cfg.get("wm_scope") == "all" else thumbs[:1])
                        wm = (marked, lambda data, _s=store: watermark.apply(data, _s, cfg), watermark.signature(cfg, store))
                    url_map, n_img, _ = helper._images(client, pool, cache, t["store_id"], thumbs, True, lid, label, None, wm=wm)
                    out["images"] += n_img
                details = convert.detail_images_to_upload(row, cfg)
                dmap, _, bad = helper._images(client, pool, cache, DETAIL_SCOPE, details, False, lid, label, None)
                url_map = {**dmap, **url_map}
                boxes = convert.option_boxes(row, cfg, store)
                if boxes:
                    kw["opt_urls"] = helper._option_images(client, cache, boxes, convert.option_look(cfg, store), lid, label, None)
                body = convert.build_body(row, cfg, cat_id or "0", url_map, **kw)
                if bad:
                    body["originProduct"]["detailContent"] = drop_images(body["originProduct"]["detailContent"], bad)
                if "img" in opt:
                    images = body["originProduct"]["images"]
                info = None
                if "info" in opt:
                    ns = (body["originProduct"].get("detailAttribute") or {}).get("naverShoppingSearchInfo") or {}
                    model, brand, maker = convert.info_fields(row, cfg)
                    info = {"model": ns.get("modelName") or model, "brand": ns.get("brandName") or brand, "maker": ns.get("manufacturerName") or maker}
                client.update_detail(t["origin_no"], body["originProduct"]["detailContent"], info=info, images=images)
                josa = "를" if what.endswith("상세") else "을"
                db.set_listing(lid, None, detail_push=None, push_opt="",
                               message=(f"{OVERWRITE} — " if "img" in opt else "") + f"네이버 {what}{josa} 업스타 내용으로 바꿈 "
                               f"({time.strftime('%m-%d %H:%M')}, 상품번호·리뷰 그대로)")
                out["ok"] += 1
                tally(t["store_id"], ok=1)
            except apiuse.QuotaPaused as e:
                db.set_listing(lid, None, message=f"네이버 반영 대기({what}) — {e} · [네이버 반영 다시 시도]로 다시"[:600])
                out["quota"] = out.get("quota", 0) + 1
                tally(t["store_id"], held=1)
            except Exception as e:  # noqa: BLE001 - 이 건만 실패, 대기로 남김
                db.set_listing(lid, None, message=f"네이버 반영 대기({what}) — 덮어쓰기 실패, 복사본 화면 [네이버 반영 다시 시도]로 다시: {e}"[:600])
                out["fail"] += 1
                tally(t["store_id"], fail=1)
                if len(out["errors"]) < 5:
                    out["errors"].append(str(e)[:80])
            if progress:
                progress(n, len(rows), f"네이버 상세·사진 덮어쓰는 중 {n:,}/{len(rows):,}")
    out["held"] = out["quota"]
    any_img = any("img" in str(t.get("push_opt") or "") for t in rows)
    out["message"] = (f"네이버에 업스타 상세·사진 덮어씀 {out['ok']:,}건" if any_img else f"네이버 상세 바꿈 {out['ok']:,}건") + " (상품번호·리뷰 그대로)" + (
        f" · 새로 올린 사진 {out['images']:,}장" if out["images"] else "") + (
        f" · 실패 {out['fail']:,}건 — 네이버 반영 대기로 남음 ([네이버 반영 다시 시도])" if out["fail"] else "") + (
        f" · 시간당 한도·자동 작업 멈춤 스토어라 안 보낸 {out['quota']:,}건 (대기로 남음)" if out.get("quota") else "")
    return out


def drop_images(html, srcs):
    """상세 HTML에서 이 주소들의 이미지(빈 감싸개 포함)를 뺀다 — 못 받거나 그림이 아닌 상세 이미지."""
    from . import clean
    variants = set()
    for u in srcs:
        u = str(u)
        variants.add(u)
        if u.startswith("https:"):
            variants.add(u[6:])
        elif u.startswith("http:"):
            variants.add(u[5:])
    return clean.remove_images(html, sorted(variants))[0]
