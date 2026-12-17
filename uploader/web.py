"""조작 화면 서버. 이 PC(127.0.0.1)에서만 열린다."""

import csv
import io
import json
import os
import tempfile
import threading
import time
import uuid

from flask import Flask, Response, jsonify, request, send_from_directory

from . import custom
from . import decor, imgfix   # 스토어 꾸미기 (썸네일 테두리·글자 워터마크·상하단 글·상세 중간 워터마크)
from . import VERSION, activity, adopt, slowlog, dups, baseprice, bulkedit, rename, srcedit, chem, chrome, clean, eye, excel, nvgone, nvstate, srctags, ctxkw, templates, trash, config, convert, engine, inventory, lexicon, naver, optimage, orders, videocheck, watermark
from .db import CAP_LEVELS, CAP_STATE_KEYS, DB
from .tasks import Tasks

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
FILTER_KEYS = ("q", "status", "stop_at", "category", "ai", "chem", "src_tag", "src_tag_mode", "eye", "adopted", "store_missing", "store_has", "import_id", "max_listings", "price_min", "price_max", "copies",
               "min_names", "store_id", "plan_id", "op", "age_days", "sold", "locked", "nv", "next_name", "wait", "len_min", "len_max", "sort")
STORE_FIELDS = ("name", "code", "client_id", "client_secret", "store_url", "as_phone", "capacity", "enabled", "memo", "wm_text", "importer",
                "business_id", "chrome_profile")


def _filter_from(src):
    f = {k: src.get(k) for k in FILTER_KEYS if src.get(k) not in (None, "")}
    if hasattr(src, "getlist") and len(src.getlist("src_tag")) > 1:   # ?src_tag=a&src_tag=b 도 (쉼표로 이은 것과 같음)
        f["src_tag"] = ",".join(src.getlist("src_tag"))
    if "ids" in src and src["ids"] is not None:
        ids = src["ids"]
        # 빈 목록이 오면 '전부'가 아니라 '아무것도 아님' (고른 것 없이 지우기 등이 전체로 번지지 않게)
        f["ids"] = [int(i) for i in (ids.split(",") if isinstance(ids, str) else ids) if str(i).strip()] or [-1]
    if src.get("kinds"):
        f["kinds"] = [str(k) for k in src["kinds"]]
    if src.get("visible"):
        f["visible"] = True
    return f


def _save_upload(f):
    """올린 파일을 임시 파일로 저장 (뒤에서 천천히 읽기 위해)."""
    suffix = os.path.splitext(f.filename)[1].lower()
    fd, path = tempfile.mkstemp(suffix=suffix, dir=config.DATA_DIR)
    with os.fdopen(fd, "wb") as out:
        f.save(out)
    return path


def _img_advice(data, filename, kind):
    """올린 이미지가 권장 크기가 아니면 알림 글 (그대로 올라감 — 알리기만).
    상단·하단: 가로 1000px, 장당 세로 2000px 이하·500KB 이하 / 로고: 가로 500px 안팎, 배경 투명 PNG, 100KB 이하."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data))
        w, h = im.size
    except Exception:  # noqa: BLE001
        return []
    kb = len(data) / 1024
    out = []
    if kind == "tpl":
        if w < 860:
            out.append(f"가로 {w}px — 860px보다 좁아 PC·휴대폰에서 흐리게 보일 수 있음 (권장 1000px)")
        elif w > 1600:
            out.append(f"가로 {w}px — 너무 넓어 용량만 큼 (권장 1000px, 줄여도 선명함 같음)")
        if h > 2500:
            out.append(f"세로 {h}px — 너무 길어 휴대폰에서 늦게 뜸 (장당 2000px 이하로 나눠 여러 장 올리기 권장)")
        if kb > 800:
            out.append(f"용량 {kb:,.0f}KB — 무거움 (장당 300~500KB 권장: 사진은 JPG 80~85%)")
    else:
        if w < 300:
            out.append(f"가로 {w}px — 작아서 대표 이미지 위에서 흐릴 수 있음 (권장 500px)")
        elif w > 1500:
            out.append(f"가로 {w}px — 필요보다 큼 (권장 500px, 더 크게 해도 선명함 같음)")
        if im.mode not in ("RGBA", "LA", "P") or (im.mode == "P" and "transparency" not in im.info) or \
                (im.mode in ("RGBA", "LA") and im.getchannel("A").getextrema()[0] == 255):
            out.append("배경이 투명하지 않음 — 상품 사진 위에 네모 배경이 생김 (배경 투명 PNG 권장)")
        if kb > 300:
            out.append(f"용량 {kb:,.0f}KB — 필요보다 큼 (100KB 이하 권장)")
    return out


def _clean_old_uploads(hours=6):
    """예전에 올리다 남은 임시 파일(경고 창을 닫았거나 프로그램을 껐을 때) 정리."""
    import glob
    now = time.time()
    for p in glob.glob(os.path.join(config.DATA_DIR, "tmp*")):
        try:
            if p.lower().endswith((".xlsx", ".xlsm", ".csv")) and now - os.path.getmtime(p) > hours * 3600:
                os.remove(p)
        except OSError:
            pass


def create_app(db=None):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 ** 3
    os.makedirs(config.DATA_DIR, exist_ok=True)
    _clean_old_uploads()
    db = db or DB()
    runner = engine.Runner(db)

    def _adopt_running():
        return any(t.get("kind") in ("adopt",) and t.get("status") == "running" for t in tasks.list())
    runner.busy_check = lambda: ("판매 중 상품 연결가 진행 중입니다. 가져오기가 끝난 뒤에 등록을 시작하세요." if _adopt_running() else None)
    if getattr(db, "_v3", False):
        orders.recount_sold(db)
        db.x("PRAGMA user_version=3")
    tasks = Tasks(*activity.task_hooks(db))
    slowlog.install(app, tasks, runner)   # 10초 넘는 요청·전체 멈춤 → 느림 기록 (감시는 __main__에서 켬)

    def _store_names(b, va):
        """요청이 다룬 스토어 이름 (작업 기록용): 주소·본문의 스토어, 아니면 고른 복사본들의 스토어 (최대 3곳)."""
        sid = va.get("sid") or b.get("store_id") or ((b.get("listing_filter") or {}).get("store_id") if isinstance(b.get("listing_filter"), dict) else None)
        if sid and str(sid).isdigit():
            return (db.store(int(sid)) or {}).get("name") or ""
        lids = [int(x) for x in (b.get("ids") or [])[:2000] if str(x).isdigit()] if request.path.startswith("/api/listings") else []
        if va.get("lid"):
            lids = [int(va["lid"])]
        if not lids:
            return ""
        names = [r["name"] for r in db.q(f"""SELECT DISTINCT t.name FROM listings l JOIN stores t ON t.id=l.store_id
            WHERE l.id IN ({','.join('?' * len(lids))}) LIMIT 4""", lids)]
        return ", ".join(names[:3]) + (" 외" if len(names) > 3 else "")

    @app.after_request
    def log_action(resp):
        """성공한 요청(복사본 삭제·최신화 시작·카테고리 저장 …)을 작업 기록에 한 줄 (작업을 시작한 요청은 작업 쪽에서)."""
        if request.method in ("POST", "PUT", "DELETE") and resp.status_code < 400 and request.endpoint:
            try:
                b = request.get_json(silent=True) or {k: v for k, v in request.form.items()}
                b = b if isinstance(b, dict) else {}
                va = request.view_args or {}
                r = resp.get_json(silent=True) if resp.is_json else None
                store = _store_names(b, va)
                if isinstance(r, dict) and r.get("task"):   # 작업을 시작한 요청: 작업 기록 줄에 스토어·대상 수만 채움
                    n = next((len(b[k]) for k in ("ids", "listing_ids", "source_ids") if isinstance(b.get(k), list)), None)
                    db.x("UPDATE activity SET store=CASE WHEN store='' THEN ? ELSE store END, count=COALESCE(count, ?) WHERE task_id=? "
                         "AND id=(SELECT MAX(id) FROM activity WHERE task_id=?)", (store, n, r["task"], r["task"]))
                else:
                    activity.from_request(db, request.endpoint, va, b, r, store)
            except Exception:  # noqa: BLE001 - 기록 실패로 응답을 막지 않는다
                pass
        return resp

    def fail(msg, code=400):
        return jsonify({"error": msg}), code

    def body():
        return request.get_json(force=True, silent=True) or {}

    @app.errorhandler(Exception)
    def on_error(e):
        code = getattr(e, "code", 500)
        return jsonify({"error": str(e)}), code if isinstance(code, int) else 500

    price_hold = {}   # 가격 칸 확인으로 잡아 둔 파일: 토큰 → (경로, 파일 이름, 잡은 때)

    def _upload_or_held(price_check):
        """올린 파일(또는 가격 확인 뒤 다시 보낸 토큰) → ((경로, 이름), None) 또는 (None, 돌려줄 응답)."""
        tok = request.form.get("token") or ""
        if tok:
            v = price_hold.pop(tok, None)
            if not v or not os.path.exists(v[0]):
                return None, fail("잡아 둔 파일이 없습니다. 파일을 다시 올려 주세요.")
            return (v[0], v[1]), None
        f = request.files.get("file")
        if not f or not f.filename:
            return None, fail("파일을 골라 주세요.")
        if not f.filename.lower().endswith((".xlsx", ".xlsm", ".csv")):
            return None, fail("xlsx 또는 csv 파일만 불러올 수 있습니다.")
        path = _save_upload(f)
        if price_check and request.form.get("price_ok") != "1":
            try:   # 가격 칸 + 대표 이미지 주소 겹침 (상품명이 다른데 이미지가 같은 줄)
                excel.need_name_column(path, f.filename)
                scan = inventory.upload_scan(db, excel.iter_rows(path, f.filename, lines=True), ready=request.form.get("mode") == "ready")
            except ValueError as e:   # 상품명 열이 없음 등 → 바로 알림 (작업을 돌리지 않음)
                try:
                    os.remove(path)
                except OSError:
                    pass
                return None, fail(str(e))
            except Exception:  # noqa: BLE001 - 읽기 오류는 불러오기 작업에서 알림
                scan = {"price": {"n": 0}, "img": {"n": 0}, "dup": {"n": 0}}
            if scan["price"]["n"] or scan["img"]["n"] or scan["dup"]["n"] or request.form.get("always") == "1":
                now = time.time()
                for k, v in list(price_hold.items()):   # 한 시간 넘게 둔 것은 지움
                    if now - v[2] > 3600:
                        price_hold.pop(k, None)
                        try:
                            os.remove(v[0])
                        except OSError:
                            pass
                tok = uuid.uuid4().hex
                price_hold[tok] = (path, f.filename, now)
                return None, jsonify({"price_warn": scan["price"], "img_dup": scan["img"], "name_dup": scan["dup"], "token": tok, "file": f.filename})
        return (path, f.filename), None

    @app.post("/api/upload/drop")
    def upload_drop():
        v = price_hold.pop(str(body().get("token") or ""), None)
        if v:
            try:
                os.remove(v[0])
            except OSError:
                pass
        return jsonify({"ok": True})

    def file_task(kind, title, fn, price_check=False):
        got, resp = _upload_or_held(price_check)
        if resp is not None:
            return resp
        path, name = got

        def job(progress, should_stop):
            try:
                with open(path, "rb") as fh:
                    return fn(db, fh, name, progress=progress, should_stop=should_stop)
            finally:
                os.remove(path)
        try:
            return jsonify({"task": tasks.start(kind, f"{title} · {name}", job)})
        except RuntimeError as e:
            os.remove(path)
            return fail(str(e))

    # ── 화면

    @app.get("/")
    def index():
        return send_from_directory(STATIC, "index.html", max_age=0)

    @app.get("/static/<path:name>")
    def static_file(name):
        return send_from_directory(STATIC, name, max_age=0)

    # ── 전체 상태

    @app.get("/api/state")
    def state():
        cfg = config.load()
        cats = naver.cached_categories()
        return jsonify({
            "settings": config.public(cfg),
            "fake_api": os.environ.get("UPLOADER_FAKE_API") == "1",
            "data_dir": config.DATA_DIR,
            "version": VERSION, "program_dir": config.ROOT,
            "categories": len(cats) if cats else 0,
            "stats": db.stats(),
            "tasks": tasks.list(),
            "running": runner.state["running"],
            "ctx": ctxkw.live_status(db),   # AI 키워드 일괄 처리·실패 현황 (오른쪽 아래)
        })

    # ── 상세 정리 (셀업 엑셀 → 정리함 → 원본)

    @app.post("/api/clean/import")
    def clean_import():
        got, resp = _upload_or_held(True)
        if resp is not None:
            return resp
        path, name = got
        opts = {k: request.form.get(k, "1") == "1" for k in ("price", "code", "info", "store_tag")}
        opts["tags"] = request.form.get("tags") or ""
        opts["skip_img_dup"] = request.form.get("img_dup") == "drop"
        opts["eye"] = request.form.get("eye") == "1"          # 수집 상품 넣기 → 상세 정리: 검수 완료로 넣기
        opts["mode"] = request.form.get("mode") or ""         # ready: 이름 완성 상품 넣기 → 상세 정리

        def job(**kw):
            try:
                return clean.import_excel(db, path, name, opts, **kw)
            finally:
                try:
                    os.remove(path)
                except OSError:
                    pass
        try:
            return jsonify({"task": tasks.start("clean_import", f"상세 정리 · 엑셀 올리기 · {name}", job)})
        except RuntimeError as e:
            try:
                os.remove(path)
            except OSError:
                pass
            return fail(str(e))

    @app.get("/api/clean/<int:bid>/tags")
    def clean_tags_get(bid):
        return jsonify(clean.batch_tags(db, bid))

    @app.post("/api/clean/<int:bid>/tags")
    def clean_tags(bid):
        b = body()
        return jsonify(clean.set_batch_tags(db, bid, b.get("tags"), b.get("store_tag", True), b.get("remove")))

    @app.get("/api/clean/last_tags")
    def clean_last_tags():
        return jsonify({"tags": clean.last_tags(db)})

    @app.get("/api/clean/batches")
    def clean_batches():
        return jsonify(clean.batches(db, 200 if request.args.get("done") == "1" else 50, done=request.args.get("done") == "1"))

    @app.get("/api/clean/<int:bid>")
    def clean_batch(bid):
        b = db.one(f"SELECT {clean.BATCH_COLS} FROM clean_batch WHERE id=?", (bid,))
        if not b:
            return fail("정리함 묶음이 없습니다.", 404)
        return jsonify({**b, "done": bool(b["done_at"]), "counts": clean.counts(db, bid)})

    @app.post("/api/clean/<int:bid>/finish")
    def clean_finish(bid):
        try:
            clean.finish(db, bid)
        except ValueError as e:
            return fail(str(e))
        return jsonify({"ok": True})

    @app.post("/api/clean/<int:bid>/reopen")
    def clean_reopen(bid):
        try:
            clean.reopen(db, bid)
        except ValueError as e:
            return fail(str(e))
        return jsonify({"ok": True})

    @app.get("/api/clean/<int:bid>/videos")
    def clean_videos(bid):
        """이 묶음 상세 동영상의 열림·막힘·모름 (막힌 것은 수집 날짜별)."""
        cfg = config.load()
        return jsonify({**videocheck.stats(db, clean.video_urls(db, bid)), "enabled": videocheck.enabled(cfg),
                        "removing": cfg.get("detail_video") == "remove"})

    @app.post("/api/clean/<int:bid>/videos/recheck")
    def clean_videos_recheck(bid):
        """[지금 다시 확인]: 7일 기다리지 않고 이 묶음 동영상을 모두 다시 확인."""
        urls = clean.video_urls(db, bid)
        if not urls:
            return fail("이 묶음 상세에 확인할 동영상이 없습니다.")
        try:
            return jsonify({"task": tasks.start("clean_video", f"상세 정리 · 동영상 다시 확인 · 묶음 #{bid}",
                                                lambda **kw: {"checked": videocheck.ensure_checked(db, urls, force=True, **kw), "batch_id": bid})})
        except RuntimeError as e:
            return fail(str(e))

    _CLEAN_EDIT = __import__("re").compile(r"^/api/clean/(?:(\d+)/(?:send|apply|common/remove|category|chem|tags)|item/(\d+)/(?:detail|revert)|items/(?:delete|restore|chem)|phones/remove)$")

    @app.before_request
    def clean_done_guard():
        """끝난 묶음은 보기만 (고치기·넣기·반영은 [다시 열기] 뒤에) — 다른 묶음과 섞이지 않게."""
        if request.method != "POST" or not request.path.startswith("/api/clean/"):
            return None
        m = _CLEAN_EDIT.match(request.path)
        if not m:
            return None
        bid = int(m.group(1)) if m.group(1) else None
        if bid is None:
            iid = int(m.group(2)) if m.group(2) else None
            if iid is None:
                b = body()
                ids = b.get("ids") or [p.get("id") for p in (b.get("picks") or []) if isinstance(p, dict)]
                iid = int(ids[0]) if ids and str(ids[0]).isdigit() else None
            if iid is None:
                return None
            bid = (db.one("SELECT batch_id FROM clean_item WHERE id=?", (iid,)) or {}).get("batch_id")
        if bid and clean.is_done(db, bid):
            return fail(f"끝난 묶음 #{bid}입니다 — 보기만 할 수 있어요. 고치려면 [다시 열기]를 누르세요.")
        return None

    @app.get("/api/clean/<int:bid>/items")
    def clean_items(bid):
        a = request.args
        return jsonify(clean.items(db, bid, a.get("status") or "", (a.get("q") or "").strip(), int(a.get("page") or 1),
                                   min(500, int(a.get("size") or 100))))

    @app.get("/api/clean/item")
    def clean_item_get():
        a = request.args
        r = clean.item(db, int(a.get("id") or 0) or None, int(a.get("batch_id") or 0) or None, int(a.get("ord") or 0) or None)
        return jsonify(r) if r else fail("그 행의 상품이 없습니다.", 404)

    @app.post("/api/clean/item/<int:iid>/detail")
    def clean_item_detail(iid):
        try:
            return jsonify(clean.save_detail(db, iid, body().get("html")))
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/clean/item/<int:iid>/revert")
    def clean_item_revert(iid):
        return jsonify({"ok": clean.revert_detail(db, iid)})

    @app.post("/api/clean/items/delete")
    def clean_items_delete():
        return jsonify({"count": clean.delete_items(db, body().get("ids") or [])})

    @app.post("/api/clean/items/restore")
    def clean_items_restore():
        return jsonify({"count": clean.restore_items(db, body().get("ids") or [])})

    @app.post("/api/clean/<int:bid>/common")
    def clean_common(bid):
        b = body()
        return jsonify(clean.common_images(db, bid, int(b.get("min") or 2), scope="edge" if b.get("scope") == "edge" else "all",
                                           use_hash=bool(b.get("hash")), offset=int(b.get("offset") or 0)))

    @app.get("/api/clean/<int:bid>/dupthumbs")
    def clean_dupthumbs(bid):
        """대표 썸네일이 같은 상품 묶음 (이 묶음 안 + 이미 있는 원본과)."""
        return jsonify(clean.dup_thumbs(db, bid, same_cat=request.args.get("same_cat", "1") != "0"))

    @app.post("/api/clean/<int:bid>/hash")
    def clean_hash(bid):
        """그림 비교용으로 상세 이미지(상하단 자리 또는 전부)를 내려받아 그림 해시를 남김 (작업)."""
        scope = "all" if body().get("scope") == "all" else "edge"
        try:
            return jsonify({"task": tasks.start("clean_hash", f"상세 정리 · 그림 비교용 이미지 받기 · 묶음 #{bid}",
                                                lambda **kw: clean.hash_images(db, bid, scope, **kw))})
        except RuntimeError as e:
            return fail(str(e))

    @app.get("/api/clean/<int:bid>/edges")
    def clean_edges(bid):
        a = request.args
        return jsonify(clean.edges(db, bid, int(a.get("page") or 1), int(a.get("size") or 60)))

    @app.post("/api/clean/<int:bid>/common/remove")
    def clean_common_remove(bid):
        b = body()
        try:
            return jsonify(clean.remove_common(db, bid, b.get("srcs") or [], bool(b.get("remember")), keys=b.get("keys") or [],
                                               expand=bool(b.get("expand")), groups=b.get("groups") or None))
        except ValueError as e:
            return fail(str(e))

    @app.get("/api/clean/rules")
    def clean_rules():
        return jsonify(clean.rules(db))

    @app.post("/api/clean/rules/delete")
    def clean_rules_delete():
        return jsonify({"count": clean.delete_rules(db, body().get("ids") or [])})

    @app.post("/api/clean/<int:bid>/phones")
    def clean_phones(bid):
        return jsonify(clean.find_phones(db, bid))

    @app.post("/api/clean/phones/remove")
    def clean_phones_remove():
        return jsonify(clean.remove_phones(db, body().get("picks") or []))

    @app.post("/api/clean/<int:bid>/broken")
    def clean_broken(bid):
        return jsonify(clean.broken_details(db, bid))

    @app.post("/api/clean/<int:bid>/missing")
    def clean_missing(bid):
        return jsonify(clean.missing_fields(db, bid, body().get("cols")))

    @app.post("/api/clean/<int:bid>/categories")
    def clean_categories(bid):
        return jsonify(clean.categories(db, bid))

    @app.post("/api/clean/<int:bid>/category")
    def clean_category(bid):
        b = body()
        try:
            return jsonify({"count": clean.set_category(db, bid, b.get("to"), b.get("from"), b.get("ids"))})
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/clean/<int:bid>/chem")
    def clean_chem(bid):
        try:
            return jsonify({"task": tasks.start("clean_chem", f"상세 정리 · 생활화학 판정 · 묶음 #{bid}",
                                                lambda **kw: clean.judge_chem(db, bid, **kw))})
        except RuntimeError as e:
            return fail(str(e))

    @app.get("/api/clean/<int:bid>/hold")
    def clean_hold(bid):
        return jsonify(clean.hold_list(db, bid))

    @app.post("/api/clean/items/chem")
    def clean_items_chem():
        b = body()
        try:
            return jsonify({"count": clean.set_chem(db, b.get("ids") or [], b.get("kind"))})
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/clean/<int:bid>/send")
    def clean_send(bid):
        b = body()
        try:
            fn = (db.one("SELECT file_name FROM clean_batch WHERE id=?", (bid,)) or {}).get("file_name") or f"묶음 #{bid}"
            return jsonify({"task": tasks.start("clean_send", f"수집 상품 넣기(상세 정리) · {fn}",
                                                lambda **kw: clean.to_sources(db, bid, b.get("ids"), **kw))})
        except RuntimeError as e:
            return fail(str(e))

    @app.post("/api/clean/from_sources")
    def clean_from_sources():
        """원본 상품·복사본 화면에서 고른 원본 → 상세 정리 새 묶음 (상세만 정리해 [원본에 반영]). 작업으로 돌려 바로 진행 창을 보여 줌."""
        t0 = time.time()
        sids = _ctx_sources(body())
        if not sids:
            return fail("고른 원본이 없습니다.")
        pick_s = time.time() - t0

        def job(progress=None, should_stop=None):
            r = clean.from_sources(db, sids, progress=progress, should_stop=should_stop)
            r["pick_seconds"] = round(pick_s, 2)
            return r
        try:
            return jsonify({"task": tasks.start("clean_from", f"상세 정리로 보내기 · 원본 {len(sids):,}개", job), "total": len(sids)})
        except RuntimeError as e:
            return fail(str(e))

    @app.post("/api/clean/<int:bid>/apply_preview")
    def clean_apply_preview(bid):
        return jsonify(clean.apply_preview(db, bid, body().get("ids")))

    # ── 네이버 반영(가격·상품명·상세) 작업: 하나씩 돌고, 끝날 때 남은 대기를 이어 보냄. 이미 돌고 있으면 끝난 뒤 이어서.
    push_wait = {"on": False}
    push_lock = threading.Lock()

    def _pending_push_ids():
        return {r["id"] for r in db.q("""SELECT id FROM listings WHERE origin_no!='' AND status NOT IN ('queued','running','deleted')
            AND (price_push IS NOT NULL OR name_push IS NOT NULL OR detail_push IS NOT NULL)""")}

    def _push(title, fn):
        """fn(progress, should_stop) → 결과. (작업 번호, 이어서 보낼 예정인가)
        네이버 반영은 사장님이 누른 그 순간 한 번만 보낸다 — 실패·한도로 남은 대기는 자동으로 다시 보내지 않음
        ([네이버 반영 다시 시도]로만). 다른 반영이 돌고 있으면 그게 끝난 뒤 이 한 번만 보냄."""
        def job(progress=None, should_stop=None):
            return fn(progress=progress, should_stop=should_stop) or {}
        try:
            return tasks.start("baseprice", title, job), False
        except RuntimeError:
            with push_lock:
                if push_wait["on"]:
                    return None, True
                push_wait["on"] = True

            def later():   # 돌고 있는 반영이 끝나면 방금 누른 이것만 한 번 (대기 전부를 다시 보내지 않음)
                try:
                    for _ in range(1200):
                        time.sleep(1)
                        if not any(t["kind"] == "baseprice" and t["status"] == "running" for t in tasks.list()):
                            break
                    with push_lock:
                        push_wait["on"] = False
                    _push(title, fn)
                except Exception:  # noqa: BLE001
                    with push_lock:
                        push_wait["on"] = False
            threading.Thread(target=later, daemon=True).start()
            return None, True

    runner.after_run = None   # 실행이 끝나도 네이버 반영 대기를 자동으로 다시 보내지 않음 (한도를 다시 다 쓰지 않게)

    @app.post("/api/clean/<int:bid>/apply")
    def clean_apply(bid):
        """원본에 반영(상세만) → 판매 중 복사본은 이어서 네이버 상세만 바꿈 (지우지 않음)."""
        b = body()
        fn = (db.one("SELECT file_name FROM clean_batch WHERE id=?", (bid,)) or {}).get("file_name") or f"묶음 #{bid}"

        def job(progress=None, should_stop=None):
            st = clean.apply_to_sources(db, bid, b.get("ids"), progress=progress, should_stop=should_stop)
            lids = st.pop("detail_push")
            msg = f"원본 상세 반영 {st['applied']:,}개" + (f" · 바뀐 것 없음 {st['same']:,}" if st["same"] else "") \
                + (f" · 지금 등록 중이라 건너뜀 {st['busy']:,} (끝난 뒤 다시 반영)" if st["busy"] else "") \
                + (f" · 원본 없음 {st['gone']:,}" if st["gone"] else "") + (f" · 빈 상세라 안 함 {st['empty']:,}" if st.get("empty") else "")
            if lids:
                d = engine.push_details(db, lids, progress=progress, should_stop=should_stop)
                st.update(detail_ok=d["ok"], detail_fail=d["fail"])
                msg += f" · 판매 중 {len(lids):,}건 네이버 상세 바꿈 {d['ok']:,}" + (f" · 실패 {d['fail']:,} (네이버 반영 대기 — 복사본 화면 [네이버 반영 다시 시도])" if d["fail"] else "")
            st["message"] = msg
            return st
        try:
            return jsonify({"task": tasks.start("clean_send", f"상세 정리 → 원본에 반영 · {fn}", job)})
        except RuntimeError as e:
            return fail(str(e))

    @app.get("/api/clean/<int:bid>/export")
    def clean_export(bid):
        try:
            data, name = clean.export_xlsx(db, bid)
        except ValueError as e:
            return fail(str(e))
        from urllib.parse import quote
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

    # ── 생활화학/살생물제 인증 판정 (이미 넣은 원본·실패한 복사본)

    @app.post("/api/chem/judge")
    def chem_judge():
        ids = _ctx_sources(body())
        if not ids:
            return fail("고른 원본이 없습니다.")
        try:
            return jsonify({"task": tasks.start("chem", f"생활화학 판정 · 원본 {len(ids):,}개",
                                                lambda **kw: chem.judge_sources(db, ids, **kw))})
        except RuntimeError as e:
            return fail(str(e))

    @app.post("/api/chem/set")
    def chem_set():
        b = body()
        ids = _ctx_sources(b)
        if not ids:
            return fail("고른 원본이 없습니다.")
        try:
            return jsonify({"count": chem.set_judge(db, ids, b.get("kind") or "")})
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/chem/delete_preview")
    def chem_delete_preview():
        ids = _ctx_sources(body())
        # 실제 삭제와 같은 판정: 잠긴 줄(상태 상관없음)이 있는 원본은 남김, 잠기지 않은 판매 중(·처리 중) 복사본은 내림
        agg = {r["source_id"]: r for r in db.q(f"""SELECT source_id, MAX(locked) AS locked,
            SUM(locked=0 AND status!='deleted' AND (origin_no!='' OR status IN ('queued','running'))) AS n FROM listings
            WHERE source_id IN ({','.join('?' * len(ids)) or 'NULL'}) GROUP BY source_id""", ids)} if ids else {}
        kept = sum(1 for r in agg.values() if r["locked"])
        later = [r for r in agg.values() if r["locked"] or r["n"]]
        return jsonify({"sources": len(ids), "now": len(ids) - len(later), "drop_sources": sum(1 for r in later if not r["locked"]),
                        "drop_listings": sum(r["n"] or 0 for r in later), "kept_sold": kept})

    @app.post("/api/chem/delete")
    def chem_delete():
        """원본·복사본 모두 삭제: 안 올라간 것은 바로 휴지통, 판매 중인 복사본은 네이버에서 내린 뒤 원본도 휴지통 (판매 이력·잠금은 남김).
        등록이 도는 중이면 지금 처리 중인 것은 건드리지 않고, 내리기는 그 스토어 차례에 함께 붙는다."""
        b = body()
        ids = _ctx_sources(b)
        if not ids:
            return fail("고른 원본이 없습니다.")
        t0 = _trash_top()
        out = chem.delete_sources_everywhere(db, ids)
        out.update(trash_from=t0, trash_to=_trash_top())
        drop = out.pop("drop_scheduled")
        out.update(dropping=len(drop), started=False, queued=False, drop_ids=drop)
        if drop and b.get("now", True):   # 등록이 돌고 있으면 그 스토어 차례에 합류 (눈검수는 now=false로 미뤘다가 commit)
            try:
                runner.start({"ids": drop, "kinds": ["delete"]})
                out["started"] = True
            except (RuntimeError, naver.ApiError) as e:
                out["error"] = str(e)
        return jsonify(out)

    # ── 판매자센터를 스토어별 크롬 프로필로 열기

    @app.get("/api/chrome/profiles")
    def chrome_profiles():
        return jsonify({"profiles": chrome.profiles(), "chrome": chrome.find_chrome()})

    @app.post("/api/stores/<int:sid>/open_seller")
    def store_open_seller(sid):
        st = db.store(sid)
        if not st:
            return fail("스토어를 찾지 못했습니다.", 404)
        url = str(body().get("url") or "https://sell.smartstore.naver.com/")
        if not url.startswith("https://sell.smartstore.naver.com/"):
            return fail("판매자센터 주소만 열 수 있습니다.")
        if not st.get("chrome_profile"):
            return jsonify({"opened": False, "reason": "이 스토어에 크롬 프로필이 정해져 있지 않습니다 (스토어 '수정')."})
        return jsonify(chrome.open_url(url, st["chrome_profile"]))

    @app.get("/api/activity")
    def activity_list():
        a = request.args
        return jsonify(activity.query(db, a.get("grp") or "", (a.get("q") or "").strip(), a.get("days") or None,
                                      int(a.get("page") or 1), min(500, int(a.get("size") or 100)), a.get("st") or ""))

    @app.get("/api/home/jobs")
    def home_jobs():
        """한눈에 보기 '밤사이 끝난 작업': 지난번 [확인했어요] 뒤에 끝난 작업 (껐다 켜도 남음)."""
        return jsonify(activity.finished_since(db))

    @app.post("/api/home/jobs/seen")
    def home_jobs_seen():
        """[확인했어요]: 화면에 보여 준 때(at)까지 끝난 것을 확인함으로 (그 사이 끝난 것은 다음에 보임)."""
        at = body().get("at")
        return jsonify({"seen": activity.mark_seen(db, float(at) if at else None)})

    @app.get("/api/tasks")
    def task_list():
        return jsonify(tasks.list())

    @app.post("/api/tasks/<int:tid>/stop")
    def task_stop(tid):
        tasks.stop(tid)
        return jsonify({"ok": True})

    # ── 설정

    @app.post("/api/settings")
    def save_settings():
        v = body()
        ints = ("kipris_limit", "return_fee", "exchange_fee", "workers_per_store", "delete_workers", "max_parallel_stores", "price_round",
                "name_max_len", "ai_products_per_call", "ai_workers", "sales_valid_hours", "nv_reuse_hours")
        floats = ("wm_size_pct", "wm_opacity", "wm_margin_pct", "delay_sec", "delete_rps", "display_discount_pct", "image_cache_gb")
        for k in ints:
            if k in v:
                v[k] = convert.to_int(v[k], config.DEFAULTS[k])
        for k in floats:
            if k in v:
                try:
                    f = float(v[k])
                    v[k] = max(0.0, f)
                except (TypeError, ValueError):
                    v[k] = config.DEFAULTS[k]
        if "stock_fixed" in v:
            v["stock_fixed"] = max(0, convert.to_int(v["stock_fixed"], 1000))
        if "cap_states" in v:   # 상품 한도에 들어가는 판매 상태 (판매 중·판매대기·품절·판매중지 중 고른 것)
            v["cap_states"] = [k for k in CAP_STATE_KEYS if k in (v["cap_states"] if isinstance(v["cap_states"], list) else [])]
        if "display_discount_pct" in v and not 0 <= v["display_discount_pct"] < 90:
            return fail("표시 할인율은 0~89% 사이로 넣어 주세요.")
        before = config.load()
        cfg = config.save(v)
        activity.settings_changed(db, before, cfg)
        if any(before.get(k) != cfg.get(k) for k in ("lock_sold", "lock_canceled_too")):
            orders.recount_sold(db)  # 잠금 기준이 바뀌었으면 전체 다시 계산
        if any(before.get(k) != cfg.get(k) for k in ("origin_force", "origin_country", "origin_codes", "origin_default")):
            try:  # 원산지 기준이 바뀌었으면 전체 원본을 다시 검사 (오류 표시가 바로 바뀌게)
                tasks.start("revalidate", "원산지 설정이 바뀌어 전체 다시 검사", lambda **kw: inventory.revalidate(db, **kw))
            except RuntimeError:
                pass
        if before.get("price_round") != cfg.get("price_round"):
            inventory.reprice_pending(db)   # 가격 기본값이 바뀌면 아직 안 올린 복사본 가격도 바로 (템플릿을 바꿀 때와 같게)
        if before.get("kipris_block_pending") != cfg.get("kipris_block_pending"):
            with db.tx() as c:
                lexicon._bump(c)  # 상표 단어 기준이 바뀌었으면 사전 다시 읽게
        return jsonify({"settings": config.public(cfg)})

    @app.post("/api/settings/reapply")
    def settings_reapply():
        """바꾼 설정을 이미 만든 것에 다시 적용: names(안 쓴 이름 후보 지우기). 가격은 바꿀 때 바로 다시 계산함."""
        what = body().get("what")
        if what == "names":
            n = db.one("SELECT COUNT(*) AS n FROM names WHERE listing_id IS NULL AND origin IN ('ai','ctx','shuffle')")["n"]
            db.x("DELETE FROM names WHERE listing_id IS NULL AND origin IN ('ai','ctx','shuffle')")
            db.x("UPDATE ctx_kw SET names_made=0 WHERE status='ok'")   # 맥락 키워드는 그대로, 이름은 다음에 다시 만듦
            db.recount_sources()
            return jsonify({"count": n})
        return fail("알 수 없는 작업입니다.")

    @app.post("/api/categories/refresh")
    def refresh_categories():
        s = next((x for x in db.stores(with_secret=True) if x["has_keys"]), None)
        if not s and os.environ.get("UPLOADER_FAKE_API") != "1":
            return fail("API 키가 있는 스토어가 하나 이상 있어야 카테고리를 받을 수 있습니다.")
        try:
            cats = naver.make_client(s or {}).categories(refresh=True)
        except naver.ApiError as e:
            return fail(str(e))
        tid = tasks.start("revalidate", "카테고리 받은 뒤 전체 다시 검사", lambda **kw: inventory.revalidate(db, **kw))
        return jsonify({"categories": len(cats), "task": tid})

    @app.get("/api/categories/unmatched")
    def categories_unmatched():
        """원본 카테고리 중 네이버에서 못 찾은 것 (개수 많은 순) + 비슷한 네이버 카테고리."""
        cats = naver.cached_categories()
        info = {"cached": len(cats or {}), "cached_at": naver.category_cache_time()}
        if not cats:
            return jsonify({**info, "items": []})
        cfg = config.load()
        items = []
        for r in db.q("SELECT category, COUNT(*) AS n FROM sources WHERE category_fix='' GROUP BY category ORDER BY n DESC"):
            if not r["category"]:
                continue
            cid, _ = convert.find_category(r["category"], cats, cfg)
            if not cid:
                g, gname = convert.find_category(r["category"], cats, cfg, guess=True)
                sug = convert.category_suggestions(r["category"], cats)
                if g:   # 이름이 거의 같은 네이버 카테고리 → 맨 앞에 두고 미리 골라 둠 (저장해야 등록됨)
                    sug = [gname] + [x for x in sug if x != gname]
                items.append({"category": r["category"], "count": r["n"], "how": "", "guess": gname if g else "", "suggest": sug})
        return jsonify({**info, "items": items})

    @app.post("/api/sources/category")
    def sources_category():
        """원본의 네이버 카테고리를 직접 정함 (복사본 화면에서 고르면 그 원본에) — set_category가 비면 엑셀 카테고리로 되돌림.
        (category는 화면 거르기 조건이라 고른 값은 set_category로 받음)"""
        b = body()
        path = str(b.get("set_category") or "").strip()
        ids = _ctx_sources(b)
        if not ids:
            return fail("고른 원본이 없습니다.")
        try:
            n = inventory.set_category_fix(db, ids, path)
        except ValueError as e:
            return fail(str(e))
        return jsonify({"count": n, "category": path})

    _optprev_cache = {}

    def _opt_sample_box():
        """예시 옵션 6개 (사진은 이 PC에서 그린 그림) — 스토어 템플릿 옵션표 미리보기용."""
        import io as _io
        from PIL import Image, ImageDraw
        cols = [(40, 40, 46), (235, 235, 232), (140, 145, 150), (214, 196, 168), (36, 52, 92), (190, 50, 50)]
        names = ["블랙 / 기본형", "화이트 / 기본형", "그레이 / 대형", "베이지 / 대형 + 커버", "네이비 / 특대형", "레드 / 특대형 + 바퀴"]
        photos = {}
        for i, c in enumerate(cols):
            im = Image.new("RGB", (600, 600), (247, 247, 245))
            d = ImageDraw.Draw(im)
            d.ellipse([140, 470, 460, 520], fill=(225, 225, 222))
            d.rounded_rectangle([170, 140, 430, 490], 40, fill=c)
            d.rounded_rectangle([200, 100, 400, 160], 20, fill=tuple(max(0, x - 30) for x in c))
            buf = _io.BytesIO()
            im.save(buf, "JPEG", quality=90)
            photos[f"sample:{i}"] = buf.getvalue()
        return {"title": "", "cards": [[[f"sample:{i}"], n] for i, n in enumerate(names)]}, photos.__getitem__

    @app.get("/api/stores/<int:sid>/optprev.jpg")
    def store_opt_preview(sid):
        """스토어 템플릿: 옵션표 모양 미리보기 (실제로 그려 봄). style·color가 비면 설정 공통값.
        small=1: 예시 옵션으로 작게(모양 고르기 썸네일). 아니면 그 스토어 상품의 실제 옵션 묶음이 있으면 그것, 없으면 예시."""
        from PIL import Image
        import io as _io
        cfg = config.load()
        store = db.store(sid)
        if not store:
            return fail("스토어를 찾지 못했습니다.", 404)
        a = request.args
        style = convert.option_style(a.get("style")) or cfg.get("option_table_style") or "strong"
        color = a.get("color") or decor.brand(store, cfg)   # 비우면 스토어 대표색
        if style not in convert.OPTION_STYLES:
            return fail("옵션표 모양을 목록에서 골라 주세요.")
        if not (len(color) == 7 and color[0] == "#" and all(ch in "0123456789abcdefABCDEF" for ch in color[1:])):
            color = convert.OPTION_COLOR
        small = a.get("small") == "1"
        sname = store["name"] if style in optimage.NEW_STYLES else ""
        ck = (style, color.upper(), sname, small, sid)
        if ck in _optprev_cache:
            return Response(_optprev_cache[ck], mimetype="image/jpeg", headers={"Cache-Control": "no-store"})
        box, fetch = None, None
        if not small:   # 그 스토어 복사본 중 옵션 사진 묶음이 있는 상품 (앞에서 30개만 봄)
            look_store = {**store, "tpl_opt_style": style, "tpl_opt_color": color}
            for r in db.q("SELECT source_id FROM listings WHERE store_id=? AND status!='deleted' ORDER BY id DESC LIMIT 30", (sid,)):
                try:
                    bxs = convert.option_boxes(db.source_row(r["source_id"]), cfg, look_store)
                except Exception:  # noqa: BLE001
                    continue
                if bxs:
                    box = bxs[0]
                    dl = naver.downloader()
                    fetch = lambda u: dl(u, naver.image_cache(cfg))[0]   # noqa: E731
                    break
        try:
            if box is None:
                raise LookupError
            data = optimage.render(box, style, color, fetch, sname)[0]
        except Exception:  # noqa: BLE001 - 실제 상품 사진을 못 받으면 예시로
            box, fetch = _opt_sample_box()
            data = optimage.render(box, style, color, fetch, sname)[0]
        if small:
            im = Image.open(_io.BytesIO(data))
            im = im.resize((240, max(1, round(im.height * 240 / im.width))), Image.LANCZOS)
            buf = _io.BytesIO()
            im.save(buf, "JPEG", quality=85)
            data = buf.getvalue()
        if len(_optprev_cache) > 200:
            _optprev_cache.clear()
        _optprev_cache[ck] = data
        return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/optimg/<k>/<int:i>.jpg")
    def option_image(k, i):
        """상세 옵션표 그림 미리보기 (올리기 전, 이 PC에서 그림)."""
        try:
            data = optimage.preview(k, i, lambda u: naver.downloader()(u, naver.image_cache(config.load()))[0])
        except Exception as e:  # noqa: BLE001
            return Response(f"옵션표 그림을 만들지 못했습니다: {e}", status=500, mimetype="text/plain")
        if data is None:
            return fail("옵션표 그림이 없습니다.", 404)
        return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    @app.get("/api/categories/search")
    def categories_search():
        cats = naver.cached_categories() or {}
        words = [w for w in (request.args.get("q") or "").split() if w]
        if not words:
            return jsonify([])
        out = [n for n in cats if all(w in n for w in words)]
        out.sort(key=len)
        return jsonify(out[:40])

    @app.post("/api/categories/map")
    def categories_map():
        """엑셀 카테고리를 네이버 카테고리로 맞춰 두기 (to를 비우면 지움). 저장 뒤 전체 다시 검사."""
        b = body()
        pairs = b.get("items") or [{"from": b.get("from"), "to": b.get("to")}]
        cats = naver.cached_categories() or {}
        m = dict(config.load().get("category_map") or {})
        for p in pairs:
            src, to = str(p.get("from") or "").strip(), str(p.get("to") or "").strip()
            if not src:
                continue
            if to and to not in cats:
                return fail(f"네이버 카테고리 '{to}'가 목록에 없습니다.")
            if to:
                m[src] = to
            else:
                m.pop(src, None)
        config.save({"category_map": m})
        try:
            tasks.start("revalidate", "카테고리 맞춘 뒤 전체 다시 검사", lambda **kw: inventory.revalidate(db, **kw))
        except RuntimeError:
            pass
        return jsonify({"ok": True, "count": len(m)})

    # ── 스토어

    @app.get("/api/stores")
    def stores():
        return jsonify(db.stores())

    @app.post("/api/stores")
    def save_store():
        v = {k: body().get(k) for k in STORE_FIELDS if k in body()}
        sid = body().get("id")
        if "capacity" in v:   # 상품 한도: 1,000·5,000·10,000·20,000·50,000 중 하나, 그 밖(빈칸 포함)은 0 = 정하지 않음
            v["capacity"] = convert.to_int(v["capacity"] or 0, 0)
            if v["capacity"] not in CAP_LEVELS:
                v["capacity"] = 0
        if "enabled" in v:
            v["enabled"] = int(bool(v["enabled"]))
        if "business_id" in v:
            v["business_id"] = int(v["business_id"]) if str(v["business_id"] or "").isdigit() else None
            if v["business_id"]:
                n = db.one("SELECT COUNT(*) AS n FROM stores WHERE business_id=? AND id!=?", (v["business_id"], int(sid or 0)))["n"]
                if n >= 3:
                    return fail("이 사업자에는 이미 스토어가 3개 있습니다 (사업자 하나에 최대 3개).")
        for k in ("name", "code", "client_id", "client_secret", "store_url", "as_phone", "memo", "wm_text", "importer", "chrome_profile"):
            if k in v:
                v[k] = str(v[k] or "").strip()
        if sid:
            if not v.get("client_secret"):
                v.pop("client_secret", None)  # 빈칸이면 기존 시크릿 유지
            if v:
                db.x(f"UPDATE stores SET {', '.join(f'{k}=?' for k in v)} WHERE id=?", (*v.values(), int(sid)))
        else:
            if not v.get("name"):
                return fail("스토어 이름을 넣어 주세요.")
            v["created_at"] = time.time()
            sid = db.x(f"INSERT INTO stores({', '.join(v)}) VALUES({', '.join('?' * len(v))})", tuple(v.values()))
        if "auto_paused" in body():   # 수정 창의 '이 스토어 자동 작업 멈춤'
            from . import apiuse
            apiuse.set_auto_paused(int(sid), bool(body().get("auto_paused")))
        return jsonify(db.store(int(sid)))

    @app.post("/api/stores/<int:sid>/auto_pause")
    def store_auto_pause(sid):
        """이 스토어 자동 작업 멈춤 켜기·끄기 (켜면 업스타가 이 스토어로는 아무 요청도 보내지 않음 — 남은 건은 대기)."""
        from . import apiuse
        if not db.store(sid):
            return fail("스토어가 없습니다.", 404)
        on = bool(body().get("on"))
        apiuse.set_auto_paused(sid, on)
        # 지금 실행 중이면 이 스토어는 처리 중인 건까지만 (엔진이 건마다 보고 남은 건은 '자동 작업 멈춤' 대기로)
        return jsonify(db.store(sid))

    @app.post("/api/stores/<int:sid>/token_check")
    def store_token_check(sid):
        """[토큰 규격 점검]: 쓸 토큰이 있으면 새로 받지 않고 기록만 보여 줌. 없을 때만 표준 규격으로 한 번 받고 기록.
        토큰 값·시크릿은 돌려주지 않음."""
        from . import apiuse
        s = db.store(sid, with_secret=True)
        if not s:
            return fail("스토어가 없습니다.", 404)
        def run(progress=None, should_stop=None):
            res = {"reused": False, "issued": False, "until": None, "error": ""}
            if progress:
                progress(0, None, f"{s['name']} · 토큰 확인 중")
            if issue:
                try:
                    res = naver.make_client(s).check_token()
                except (naver.ApiError, apiuse.QuotaPaused) as e:
                    res["error"] = str(e)
            return {**res, "rows": apiuse.token_log_rows(db, sid, 20), "quota": apiuse.quota_view(sid),
                    "quota_until": apiuse.until(sid), "token_url": naver.TOKEN_URL,
                    "message": f"{s['name']}: 토큰 규격 점검 끝" + (f" — {res['error']}" if res.get("error") else "")}
        issue = body().get("issue", True)
        if body().get("bg"):   # 뒤에서 (오른쪽 아래 진행 현황)
            try:
                return jsonify({"task": tasks.start(f"storetok_{sid}", f"토큰 규격 점검 · {s['name']}", run)})
            except RuntimeError as e:
                return fail(str(e))
        return jsonify(run())

    @app.post("/api/stores/<int:sid>/token_limited/clear")
    def store_token_limited_clear(sid):
        """'네이버가 이 앱을 시간당 n회로 제한 중' 표시 지우기 (제한이 풀린 걸 확인했을 때)."""
        from . import apiuse
        apiuse.clear_limited(sid)
        return jsonify(db.store(sid))

    @app.post("/api/stores/bulk")
    def bulk_stores():
        """한 줄에 한 스토어: 이름, 애플리케이션 ID, 시크릿, 스토어 주소, A/S 전화, 코드 (쉼표나 탭으로 구분)."""
        text = body().get("text") or ""
        existing = {s["name"]: s["id"] for s in db.stores()}
        added = updated = 0
        for line in text.splitlines():
            parts = [p.strip() for p in (line.split("\t") if "\t" in line else line.split(","))]
            if not parts or not parts[0] or parts[0] in ("이름", "스토어"):
                continue
            parts += [""] * (6 - len(parts))
            name, cid, sec, url, phone, code = parts[:6]
            if name in existing:
                fields = {k: v for k, v in (("client_id", cid), ("client_secret", sec), ("store_url", url),
                                            ("as_phone", phone), ("code", code)) if v}
                if fields:
                    db.x(f"UPDATE stores SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?",
                         (*fields.values(), existing[name]))
                updated += 1
            else:
                db.x("INSERT INTO stores(name, code, client_id, client_secret, store_url, as_phone, created_at) "
                     "VALUES(?,?,?,?,?,?,?)", (name, code, cid, sec, url, phone, time.time()))
                added += 1
        return jsonify({"added": added, "updated": updated})

    # ── 사업자: 스토어를 사업자별로 묶고 순서를 정한다

    @app.get("/api/businesses")
    def businesses():
        return jsonify(db.q("SELECT * FROM businesses ORDER BY sort, id"))

    @app.post("/api/businesses")
    def save_business():
        b = body()
        name = str(b.get("name") or "").strip()
        if not name:
            return fail("사업자 이름을 넣어 주세요.")
        vals = (name, str(b.get("reg_no") or "").strip(), str(b.get("memo") or "").strip())
        if b.get("id"):
            db.x("UPDATE businesses SET name=?, reg_no=?, memo=? WHERE id=?", (*vals, int(b["id"])))
            bid = int(b["id"])
        else:
            mx = db.one("SELECT COALESCE(MAX(sort), 0) AS m FROM businesses")["m"]
            bid = db.x("INSERT INTO businesses(name, reg_no, memo, sort, created_at) VALUES(?,?,?,?,?)", (*vals, mx + 1, time.time()))
        return jsonify(db.one("SELECT * FROM businesses WHERE id=?", (bid,)))

    @app.delete("/api/businesses/<int:bid>")
    def delete_business(bid):
        db.x("UPDATE stores SET business_id=NULL WHERE business_id=?", (bid,))   # 스토어는 '사업자 없음'으로
        db.x("DELETE FROM businesses WHERE id=?", (bid,))
        return jsonify({"ok": True})

    @app.post("/api/businesses/order")
    def order_businesses():
        with db.tx() as c:
            for i, bid in enumerate(body().get("ids") or [], 1):
                c.execute("UPDATE businesses SET sort=? WHERE id=?", (i, int(bid)))
        return jsonify({"ok": True})

    @app.post("/api/stores/order")
    def order_stores():
        """스토어 순서 (사업자 안에서). ids: 그 사업자의 스토어 id를 원하는 순서로. business_id를 주면 그 사업자로 옮김."""
        b = body()
        ids = [int(i) for i in b.get("ids") or []]
        bid = b.get("business_id", "keep")
        if bid != "keep":
            bid = int(bid) if bid not in (None, "") else None
            if bid and db.one(f"SELECT COUNT(*) AS n FROM stores WHERE business_id=? AND id NOT IN ({','.join('?' * len(ids)) or 'NULL'})",
                              (bid, *ids))["n"] + len(ids) > 3:
                return fail("사업자 하나에 스토어는 최대 3개입니다.")
        with db.tx() as c:
            for i, sid in enumerate(ids, 1):
                if bid == "keep":
                    c.execute("UPDATE stores SET sort=? WHERE id=?", (i, sid))
                else:
                    c.execute("UPDATE stores SET sort=?, business_id=? WHERE id=?", (i, bid, sid))
        return jsonify({"ok": True})

    @app.delete("/api/stores/<int:sid>")
    def delete_store(sid):
        n = db.one("SELECT COUNT(*) AS n FROM listings WHERE store_id=? AND (origin_no!='' OR status IN ('queued','running'))",
                   (sid,))["n"]
        if n:
            return fail(f"이 스토어에 등록된 상품 기록이 {n:,}건 있어 지울 수 없습니다. '사용 안 함'으로 바꾸세요.")
        inventory.cancel_listings(db, "store_id=?", (sid,))
        db.x("DELETE FROM stores WHERE id=?", (sid,))
        return jsonify({"ok": True})

    @app.post("/api/stores/<int:sid>/test")
    def test_store(sid):
        """[연결 확인]: 뒤에서 돌림 (오른쪽 아래에 읽은 상품 수 / 전체). 상품 목록을 끝까지 받아 판매 상태·전시 상태별로 셈 → {task}."""
        from . import apiuse, storecheck
        s = db.store(sid)
        if not s:
            return fail("스토어가 없습니다.", 404)
        try:   # 한도로 멈춘 스토어·'자동 작업 멈춤'을 켠 스토어는 바로 알림 (작업을 만들지 않음)
            apiuse.check(sid)
        except Exception as e:  # noqa: BLE001
            return fail(naver.explain(e))
        if any(t["status"] == "running" and t["kind"] == "storetest_all" for t in tasks.list()):
            return fail("[모두 연결 확인]이 진행 중입니다. 끝난 뒤에 다시 누르세요 (오른쪽 아래 진행 현황).")
        try:
            tid = tasks.start(f"storetest_{sid}", f"연결 확인 · {s['name']}",
                              lambda **kw: storecheck.check_one(db, tasks, sid, **kw))
        except RuntimeError:
            return fail(f"{s['name']}: 연결 확인이 이미 진행 중입니다 (오른쪽 아래 진행 현황).")
        return jsonify({"task": tid})

    @app.post("/api/stores/test_all")
    def test_all_stores():
        """[모두 연결 확인]: 사용 중인 스토어를 차례로 (하나가 실패해도 계속) → {task}."""
        from . import storecheck
        ids = [s["id"] for s in db.stores() if s["enabled"]]
        if not ids:
            return fail("사용 중인 스토어가 없습니다.")
        if any(t["status"] == "running" and t["kind"].startswith("storetest_") for t in tasks.list()):
            return fail("연결 확인이 진행 중인 스토어가 있습니다. 끝난 뒤에 다시 누르세요 (오른쪽 아래 진행 현황).")
        try:
            tid = tasks.start("storetest_all", f"모두 연결 확인 · 스토어 {len(ids)}곳",
                              lambda **kw: storecheck.check_all(db, tasks, ids, **kw))
        except RuntimeError as e:
            return fail(str(e))
        return jsonify({"task": tid})

    @app.post("/api/stores/<int:sid>/goguma")
    def store_goguma(sid):
        """고구마(전시중지) 상품 수를 직접 넣기. 비우면 연결 확인 때 받은 수를 씀."""
        v = body().get("count")
        db.x("UPDATE stores SET goguma_manual=? WHERE id=?", (None if v in (None, "") else max(0, int(v)), sid))
        return jsonify(db.store(sid))

    @app.post("/api/stores/<int:sid>/memo")
    def store_memo(sid):
        """스토어 메모 (이 스토어를 무슨 상품으로 채웠고 앞으로 어떻게 할지 — 나만 보는 메모, 적는 대로 저장)."""
        now = time.time()
        db.x("UPDATE stores SET memo=?, memo_at=? WHERE id=?", (str(body().get("memo") or "")[:20000], now, sid))
        return jsonify({"memo_at": now})

    # ── 판매 중 상품 연결 (이미 올린 상품: 업로드했던 엑셀 + 스토어 상품 목록 → 원본 + 판매 중 복사본)

    @app.post("/api/adopt/prepare")
    def adopt_prepare():
        f = request.files.get("file")
        if not f or not f.filename:
            return fail("업로드했던 엑셀 파일을 골라 주세요.")
        if not f.filename.lower().endswith((".xlsx", ".xlsm", ".csv")):
            return fail("xlsx 또는 csv 파일만 됩니다.")
        token, path = adopt.save_upload(f, f.filename)
        try:
            return jsonify({"token": token, "file": f.filename, **adopt.prepare(db, path, f.filename)})
        except Exception as e:  # noqa: BLE001
            return fail(f"파일을 읽지 못했습니다: {e}")

    @app.post("/api/adopt/check")
    def adopt_check():
        """가져오기 전에 맞춰 보기 (아무것도 바꾸지 않음): 스토어 상품 목록을 받아 연결될 수·버릴 수·예시."""
        b = body()
        try:
            return jsonify({"task": adopt.check(db, tasks, b.get("token"), b.get("store_id"), b)})
        except (ValueError, RuntimeError) as e:
            return fail(str(e))

    @app.post("/api/adopt/start")
    def adopt_start():
        b = body()
        if runner.store_busy(b.get("store_id")):
            return fail("이 스토어가 지금 등록·최신화 중입니다 (처리 중인 복사본과 겹치지 않게). 이 스토어가 끝난 뒤에 다시 시도하세요. 다른 스토어는 상관없습니다.")
        try:
            return jsonify({"task": adopt.start(db, tasks, b.get("token"), b.get("store_id"), b)})
        except (ValueError, RuntimeError) as e:
            return fail(str(e))

    @app.get("/api/adopt/<int:rid>/undo")
    def adopt_undo_preview(rid):
        try:
            return jsonify(adopt.undo_preview(db, rid))
        except ValueError as e:
            return fail(str(e), 404)

    @app.post("/api/adopt/<int:rid>/undo")
    def adopt_undo(rid):
        """가져오기 되돌리기: 이 프로그램에서만 뺌 (네이버 상품은 그대로)."""
        r_ = db.one("SELECT store_id FROM adopt_run WHERE id=?", (rid,)) or {}
        if runner.store_busy(r_.get("store_id")) or _adopt_running():
            return fail("이 스토어가 지금 등록 중이거나 판매 중 상품 연결이 진행 중이라 되돌릴 수 없습니다. 끝난 뒤에 다시 시도하세요.")
        try:
            return jsonify(adopt.undo_run(db, rid))
        except ValueError as e:
            return fail(str(e))

    @app.get("/api/adopt/runs")
    def adopt_runs():
        return jsonify(adopt.runs(db))

    # ── 기준 가격 수정 (역마진 등) — 원본 상세 창·엑셀

    @app.get("/api/baseprice/template.xlsx")
    def baseprice_template():
        from urllib.parse import quote
        return Response(baseprice.template_xlsx(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote('기준가격_수정양식.xlsx')}"})

    @app.post("/api/baseprice/preview")
    def baseprice_preview():
        """수정 엑셀 미리보기 (아무것도 안 바꿈) — 또는 json {source_id, price}로 한 개."""
        if request.files.get("file"):
            f = request.files["file"]
            path = _save_upload(f)
            try:
                return jsonify(baseprice.preview(db, path, f.filename))
            except Exception as e:  # noqa: BLE001
                return fail(f"파일을 읽지 못했습니다: {e}")
            finally:
                try:
                    os.remove(path)
                except OSError:
                    pass
        b = body()
        new = convert.to_int(b.get("price"))
        if new <= 0 or not db.one("SELECT 1 FROM sources WHERE id=?", (int(b.get("source_id") or 0),)):
            return fail("새 기준 가격을 넣어 주세요.")
        it = {"line": 0, "key": "", "how": "원본 상세", "new": new, "target": new, "memo": str(b.get("memo") or ""), "status": "ok",
              **baseprice.effect(db, int(b["source_id"]), new)}
        return jsonify({"items": [it], "ok": 1, "bad": 0, "live": it["n_live"], "pending": it["n_pending"], "file": ""})

    @app.post("/api/baseprice/apply")
    def baseprice_apply():
        """기준 가격 바꾸기 → 안 올린 복사본은 바로, 판매 중 복사본은 네이버 가격만 바로 바꾸는 작업."""
        b = body()
        items = [x for x in (b.get("items") or []) if x.get("source_id") and convert.to_int(x.get("price")) > 0]
        if not items:
            return fail("바꿀 원본이 없습니다.")
        st = baseprice.apply(db, items, str(b.get("how") or ""))
        out = {"sources": st["sources"], "pending": st["pending"], "live": len(st["live"]), "task": None}
        if st["live"]:
            out["task"], out["queued"] = _push(f"네이버 가격 바꾸기 · {len(st['live']):,}건",
                                               lambda **kw: baseprice.push_live(db, st["live"], **kw))   # 돌고 있으면 끝난 뒤 이어서
        return jsonify(out)

    # ── 가격 수정 (복사본·원본 화면에서 고른 것): 직접 입력 / n원 / n% 올리기·내리기 → 기준 가격 변경

    def _price_ids(b):
        level = "listing" if b.get("level") == "listing" else "source"
        if level == "listing":
            f = _filter_from(b.get("target") or {})
            f.pop("op", None)
            return level, inventory.listing_ids(db, f)
        return level, _ctx_sources(b.get("target") or {})

    @app.post("/api/price/preview")
    def price_preview():
        b = body()
        level, ids = _price_ids(b)
        if not ids:
            return fail("고른 것이 없습니다.")
        mode = b.get("mode") if b.get("mode") in ("set", "won", "pct") else "won"
        if mode == "set" and not b.get("prices"):   # 직접 입력 칸을 그리려고 지금 가격만 (최대 300개)
            if len(ids) > 300:
                return jsonify({"too_many": len(ids)})
            pv = baseprice.bulk_plan(db, level, ids, "set", prices={i: 0 for i in ids})
            return jsonify({"rows": [{k: x.get(k) for k in ("id", "name", "store", "old", "source_id", "store_old", "pct")} for x in pv["items"]], "count": len(ids)})
        try:
            value = float(b.get("value") or 0)
        except ValueError:
            return fail("숫자를 넣어 주세요.")
        if mode != "set" and value <= 0:
            return fail("올리거나 내릴 값을 넣어 주세요.")
        pv = baseprice.bulk_plan(db, level, ids, mode, value, b.get("dir") or "up", b.get("prices"))
        pv["items"] = pv["items"][:500]
        return jsonify({**pv, "count": len(ids)})

    @app.post("/api/price/apply")
    def price_apply():
        b = body()
        level, ids = _price_ids(b)
        mode = b.get("mode") if b.get("mode") in ("set", "won", "pct") else "won"
        pv = baseprice.bulk_plan(db, level, ids, mode, float(b.get("value") or 0), b.get("dir") or "up", b.get("prices"))
        items = [{"source_id": x["source_id"], "price": x["new_base"],
                  "memo": f"{'복사본에서' if level == 'listing' else '원본'} 기준 가격 수정 {x['old']:,} → {x['new']:,}"} for x in pv["items"] if x.get("new_base")]
        if not items:
            return fail("바꿀 것이 없습니다.")
        how = {"set": "직접 입력", "won": f"{float(b.get('value') or 0):,.0f}원 {'올리기' if b.get('dir') == 'up' else '내리기'}",
               "pct": f"{float(b.get('value') or 0):g}% {'올리기' if b.get('dir') == 'up' else '내리기'}"}[mode]
        st = baseprice.apply(db, items, f"{'복사본' if level == 'listing' else '원본'} 가격 수정 · {how}")
        out = {"sources": st["sources"], "pending": st["pending"], "live": len(st["live"]), "skipped": pv["skipped"], "task": None}
        if st["live"]:
            out["task"], out["queued"] = _push(f"네이버 가격 바꾸기 · {len(st['live']):,}건",
                                               lambda **kw: baseprice.push_live(db, st["live"], **kw))
        return jsonify(out)

    # ── 복사본 일괄 수정 (한 스토어: 새 손님 가격·새 상품명) · 네이버 반영 대기 다시 보내기

    bulk_hold = {}   # 미리보기 토큰 → (결과, 때)

    @app.get("/api/listings/bulk_template.xlsx")
    def listings_bulk_template():
        from urllib.parse import quote
        try:
            data, name = bulkedit.template_xlsx(db, int(request.args.get("store_id") or 0))
        except ValueError as e:
            return fail(str(e))
        fn = f"일괄수정_{name}_{time.strftime('%Y%m%d')}.xlsx"
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fn)}"})

    @app.post("/api/listings/bulk_preview")
    def listings_bulk_preview():
        f = request.files.get("file")
        if not f or not f.filename:
            return fail("파일을 골라 주세요.")
        path = _save_upload(f)
        try:
            pv = bulkedit.preview(db, path, f.filename, int(request.form.get("store_id") or 0))
        except ValueError as e:
            return fail(str(e))
        except Exception as e:  # noqa: BLE001
            return fail(f"파일을 읽지 못했습니다: {e}")
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        now = time.time()
        for k, v in list(bulk_hold.items()):
            if now - v[1] > 3600:
                bulk_hold.pop(k, None)
        tok = uuid.uuid4().hex
        bulk_hold[tok] = (pv, now)
        return jsonify({**pv, "token": tok})

    @app.post("/api/listings/bulk_apply")
    def listings_bulk_apply():
        b = body()
        v = bulk_hold.pop(str(b.get("token") or ""), None)
        if not v:
            return fail("미리보기가 없습니다. 파일을 다시 올려 주세요.")
        out = bulkedit.apply(db, v[0], f"복사본 일괄 수정 · {v[0].get('store', '')} · {v[0].get('file', '')}")
        out["task"] = None
        if out["price_live"] or out["name_live"]:
            ids = out["price_live"]
            out["task"], out["queued"] = _push(f"네이버 반영 (가격·상품명) · {v[0].get('store', '')}",
                                               lambda **kw: bulkedit.push_all(db, ids, **kw))
        out["price_live"] = len(out["price_live"])
        return jsonify(out)

    @app.get("/api/listings/price_check")
    def listings_price_check():
        """가격 확인 필요: 판매 중인데 네이버 가격(연결 확인 때 읽음)이 업스타 가격(기준 가격 × 스토어 가격 차이 %)과 다른 것."""
        rows = baseprice.price_checks(db, request.args.get("store_id") or None)
        return jsonify({"total": len(rows), "rows": rows[:10000]})

    @app.post("/api/listings/price_check/fix")
    def listings_price_fix():
        """고른 '가격 확인 필요' 맞추기: mode=upstar(네이버 가격을 업스타 가격으로) / naver(네이버 가격을 새 기준 가격으로)."""
        b = body()
        try:
            st = baseprice.check_fix(db, b.get("ids") or [], b.get("mode"))
        except ValueError as e:
            return fail(str(e))
        out = {"mode": st["mode"], "count": st["count"], "sources": st["sources"], "live": len(st["live"]), "task": None}
        if st["live"]:
            out["task"], out["queued"] = _push(f"네이버 가격 바꾸기 · {len(st['live']):,}건",
                                               lambda **kw: baseprice.push_live(db, st["live"], **kw))   # 돌고 있으면 끝난 뒤 이어서
        return jsonify(out)

    @app.get("/api/listings/push_pending")
    def listings_push_pending():
        sid = request.args.get("store_id")
        w, a = inventory.listing_where({"store_id": sid, "wait": "push"})
        items = db.one(f"SELECT COUNT(*) AS n FROM listings l{w}", a)["n"]   # 복사본 수 (가격·상품명을 함께 기다리는 것도 한 번)
        return jsonify({"price": baseprice.pending_count(db, sid), "name": bulkedit.name_pending_count(db, sid),
                        "detail": engine.detail_pending_count(db, sid), "items": items})

    @app.post("/api/listings/info_preview")
    def listings_info_preview():
        """[스스에 업스타 상세·사진 덮어쓰기] 대상: 고른 복사본 중 판매 중(잠긴 것 포함)·등록 중·안 올린 것 수."""
        f = _filter_from(body())
        f.pop("op", None)
        ids = inventory.listing_ids(db, f)
        n = {"live": 0, "busy": 0, "other": 0, "locked": 0}
        for i in range(0, len(ids), 900):
            ch = ids[i:i + 900]
            for r in db.q(f"SELECT origin_no, status, locked FROM listings WHERE id IN ({','.join('?' * len(ch))})", ch):
                if not r["origin_no"] or r["status"] == "deleted":
                    n["other"] += 1
                elif r["status"] in ("queued", "running"):
                    n["busy"] += 1
                else:
                    n["live"] += 1
                    n["locked"] += int(bool(r["locked"]))
        return jsonify({**n, "info_force": bool(config.load().get("info_force", True))})

    @app.post("/api/listings/info_push")
    def listings_info_push():
        """[스스에 업스타 상세·사진 덮어쓰기]: 고른 판매 중 복사본의 상세페이지·대표·추가 이미지를 지금 업스타(원본·스토어 템플릿) 내용으로
        네이버에서 덮어씀 (지우지 않음 → 상품번호·리뷰 그대로). info=true면 브랜드·제조사·모델명도 지금 설정대로 맞춤 (기본 안 함)."""
        b = body()
        f = _filter_from(b)
        f.pop("op", None)
        lids = engine.mark_info_push(db, inventory.listing_ids(db, f), info=bool(b.get("info")))
        if not lids:
            return fail("덮어쓸 판매 중 복사본이 없습니다 (아직 안 올린 것·내린 것·지금 등록 중인 것은 빠짐).")
        return jsonify({"count": len(lids), **_start_detail_push(lids, overwrite=True)})

    @app.post("/api/listings/push_retry")
    def listings_push_retry():
        sid = body().get("store_id")
        tid, later = _push("네이버 반영 다시 시도 (가격·상품명·상세·사진)", lambda **kw: bulkedit.push_all(db, None, store_id=sid, **kw))
        return jsonify({"task": tid, "queued": later})

    # ── 원본 상세·옵션 고치기 (원본 상세 창)

    @app.get("/api/sources/<int:sid>/content")
    def source_content(sid):
        try:
            return jsonify(srcedit.content(db, sid))
        except ValueError as e:
            return fail(str(e), 404)

    @app.post("/api/sources/<int:sid>/content")
    def source_content_save(sid):
        b = body()
        try:
            out = srcedit.save(db, sid, detail=b.get("detail"), options=b.get("options"), memo=b.get("memo") or "")
        except ValueError as e:
            return fail(str(e))
        return jsonify({**out, **_start_detail_push(out.get("detail_push"))})

    def _start_detail_push(lids, overwrite=False):
        """판매 중 복사본 상세(·사진)를 네이버에서 바로 바꾸기 (작업으로). 다른 반영 작업이 돌고 있으면 대기로 남김."""
        if not lids:
            return {"detail_push": 0}
        tid, later = _push(f"{engine.OVERWRITE} · {len(lids):,}건" if overwrite else f"네이버 상세 바꾸기 (원본 상세를 고침) · {len(lids):,}건",
                           lambda **kw: engine.push_details(db, lids, **kw))
        return {"detail_push": len(lids), "detail_task": tid, "detail_queued": later}

    # ── 뺀 상하단 전수 조사 (기억한 배너가 원본에 남았나 · 네이버에 올라갔을 가능성)
    from . import bannerscan
    bannerscan.warm_async(db)   # 원본 상세 이미지 지문 표를 뒤에서 미리 (첫 조사도 빠르게)

    def _bscan():
        b = body()
        return b, bannerscan.get(db, b.get("token"), b.get("scope"))

    @app.get("/api/bannerscan/options")
    def bannerscan_options():
        return jsonify(bannerscan.options(db))

    @app.post("/api/bannerscan/run")
    def bannerscan_run():
        b = body()
        try:
            res = bannerscan.audit(db, b.get("scope"))
        except ValueError as e:
            return fail(str(e))
        lk = sum(x["likely"] for x in res["banners"])
        activity.add(db, "상세 정리", "banner_audit", f"뺀 상하단 전수 조사 · {res['scope_label']}", count=res["total"],
                     result=bannerscan.summary_text(res) + f" ({res['seconds']}초)",
                     detail={"scope": res["scope_label"], "total": res["total"], "live": res["live"], "seconds": res["seconds"],
                             "banners": [{**{k: x[k] for k in ("pos", "remain", "likely", "src")}, "by_store": " · ".join(f"{s['code']} {s['n']:,}" for s in x["by_store"])}
                                         for x in res["banners"][:40]]})
        res["likely_total"] = lk
        return jsonify(bannerscan.public(res))

    @app.post("/api/bannerscan/sources")
    def bannerscan_sources():
        b, res = _bscan()
        return jsonify(bannerscan.source_list(db, res, str(b.get("gid") or ""), b.get("page") or 1))

    @app.post("/api/bannerscan/strip")
    def bannerscan_strip():
        b, res = _bscan()
        gids = [str(g) for g in b.get("gids") or []]
        if not gids:
            return fail("뺄 배너를 골라 주세요.")
        n = len({s for g in gids for s in res["_sids"].get(g, [])})
        try:
            return jsonify({"task": tasks.start("banner_strip", f"뺀 상하단 지금 빼기 · 원본 {n:,}개",
                                                lambda **kw: bannerscan.strip_now(db, res, gids, **kw))})
        except RuntimeError as e:
            return fail(str(e))

    @app.post("/api/bannerscan/sample")
    def bannerscan_sample():
        b, res = _bscan()
        gids = [str(g) for g in b.get("gids") or []]
        sids = [int(s) for s in b.get("store_ids") or []]
        if not gids or not sids:
            return fail("배너와 스토어를 골라 주세요.")
        n = max(1, min(bannerscan.SAMPLE_MAX, int(b.get("n") or 5)))
        try:
            return jsonify({"task": tasks.start("banner_sample", f"뺀 상하단 표본 확인 · 스토어 {len(sids)}곳 × {n}개",
                                                lambda **kw: bannerscan.sample(db, res, gids, sids, n, **kw))})
        except RuntimeError as e:
            return fail(str(e))

    @app.post("/api/bannerscan/push_preview")
    def bannerscan_push_preview():
        b, res = _bscan()
        return jsonify(bannerscan.push_preview(db, res, [str(g) for g in b.get("gids") or []], b.get("store_ids")))

    @app.post("/api/bannerscan/push")
    def bannerscan_push():
        """고른 배너가 올라갔을 가능성이 있는 판매 중 복사본의 네이버 상세만 다시 만들어 바꿈 (지우지 않음 → 상품번호·리뷰 그대로)."""
        b, res = _bscan()
        lids = bannerscan.mark_push(db, res, [str(g) for g in b.get("gids") or []], b.get("store_ids"))
        if not lids:
            return fail("네이버에 반영할 판매 중 복사본이 없습니다 (지금 등록 중인 것·내린 것은 빠짐).")
        tid, later = _push(f"뺀 상하단 네이버 반영 (상세만) · {len(lids):,}건",
                           lambda **kw: {**engine.push_details(db, lids, **kw), "head": "뺀 상하단 네이버 반영"})
        return jsonify({"count": len(lids), "task": tid, "queued": later})

    @app.post("/api/sources/<int:sid>/content_undo")
    def source_content_undo(sid):
        try:
            out = srcedit.undo_last(db, sid)
        except ValueError as e:
            return fail(str(e))
        return jsonify({**out, **_start_detail_push(out.get("detail_push"))})

    @app.get("/api/sources/<int:sid>/price_log")
    def source_price_log(sid):
        return jsonify(baseprice.log(db, sid))

    @app.get("/api/adopt/<int:rid>/drop_sources")
    def adopt_drop_sources(rid):
        return jsonify({"ids": adopt.drop_source_ids(db, rid)})

    @app.get("/api/adopt/<int:rid>/items.xlsx")
    def adopt_items_csv(rid):
        try:
            data, name = adopt.items_csv(db, rid, request.args.get("kind") or "store_only")
        except ValueError as e:
            return fail(str(e), 404)
        from urllib.parse import quote
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

    @app.get("/api/home/memo")
    def home_memo_get():
        r = {x["k"]: x["v"] for x in db.q("SELECT k, v FROM meta WHERE k IN ('home_memo','home_memo_at')")}
        return jsonify({"memo": r.get("home_memo") or "", "at": float(r["home_memo_at"]) if r.get("home_memo_at") else None})

    @app.post("/api/home/memo")
    def home_memo_set():
        """한눈에 보기 맨 위 업무 메모 (매일 할 일·하고 있는 일 — 적는 대로 저장)."""
        now = time.time()
        with db.tx() as c:
            c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('home_memo', ?)", (str(body().get("memo") or "")[:50000],))
            c.execute("INSERT OR REPLACE INTO meta(k, v) VALUES('home_memo_at', ?)", (str(now),))
        return jsonify({"at": now})

    @app.post("/api/stores/<int:sid>/region")
    def store_region(sid):
        """스토어 출고 형태 표시 (해외·국내·안 정함)."""
        v = str(body().get("region") or "")
        if v not in ("", "overseas", "domestic"):
            return fail("해외·국내 중에서 골라 주세요.")
        db.x("UPDATE stores SET ship_region=? WHERE id=?", (v, sid))
        return jsonify(db.store(sid))

    # ── 원본 (인벤토리)

    @app.get("/api/sources")
    def sources():
        f = _filter_from(request.args)
        page, size = int(request.args.get("page", 0)), min(int(request.args.get("size", 100)), 500)
        return jsonify({**inventory.query_sources(db, f, page, size), "counts": inventory.source_counts(db)})

    def _source_url(row):
        u = str(row.get("수집URL") or row.get("상품URL") or row.get("원본URL") or "").strip()
        return u if u.lower().startswith(("http://", "https://")) else ""

    @app.get("/api/sources/<int:sid>/origin")
    def source_origin(sid):
        """원본 상품 페이지(엑셀 '수집URL')로 바로 이동."""
        row = db.source_row(sid)
        url = _source_url(row or {})
        if not url:
            return Response("<meta charset=utf-8><p>이 원본에는 수집URL이 없습니다.</p>", status=404, mimetype="text/html")
        return Response(status=302, headers={"Location": url})

    def _detail_preview(row):
        """원본 상세를 올릴 때와 같은 정리 결과로 (스토어 상하단은 없음 — 원본엔 스토어가 없음).
        기억한 배너 빼기·추적 그림·사진 사이 빈 줄·표 옵션 → 옵션표 그림(설정 공통 모양, 이 PC에서 그린 미리보기 주소).
        이미지는 원래 주소 그대로 (네이버에 올리지 않음)."""
        try:
            cfg = config.load()
            row, _ = runner._banner().strip_row(row)
            row, _ = videocheck.strip_row(db, row, cfg, check=False)   # 막힌 동영상도 올릴 때처럼 뺌 (저장된 확인 결과로)
            look = convert.option_look(cfg, None)
            opt_urls = []
            for box in convert.option_boxes(row, cfg, None):
                k = optimage.remember(box, *look)
                opt_urls.append([f"/api/optimg/{k}/{i}.jpg" for i in range(optimage.count(len(box["cards"])))])
            return convert.detail_html(row, cfg, {}, store=None, opt_urls=opt_urls)
        except Exception:  # noqa: BLE001 - 미리보기만: 정리하다 막히면 원래 상세
            return row.get("상세설명") or ""

    @app.post("/api/sources/preview_detail")
    def source_preview_detail():
        """상세·옵션 고치기 창의 미리보기: 고치는 중인 HTML을 올릴 때 모양으로."""
        b = body()
        row = {"상세설명": str(b.get("html") or ""), "상품명": ""}
        sid = int(b.get("source_id") or 0)
        if sid:
            src = db.source_row(sid) or {}
            row = {**src, "상세설명": row["상세설명"]}   # 옵션표 그림은 원본 옵션 기준 (상세만 고친 내용으로)
        return jsonify({"html": _detail_preview(row)})

    @app.get("/api/sources/<int:sid>")
    def source(sid):
        s = inventory.source_detail(db, sid)
        if not s:
            return fail("상품이 없습니다.", 404)
        row = s.pop("row")
        opts = convert.options(row) or {}
        s.update({
            "thumbnails": convert.thumbnails(row),
            "detail_images": convert.detail_images(row),
            "tags_list": convert.tags(row),
            "options": opts.get("optionCombinations") or [],
            "option_group": (opts.get("optionCombinationGroupNames") or {}).get("optionGroupName1", ""),
            "fields": {k: row.get(k) for k in ("브랜드", "제조사", "모델명", "원산지", "재고수", "배송비", "판매상태")
                       if row.get(k) not in (None, "")},
            "detail_html": row.get("상세설명") or "",
            "detail_preview": _detail_preview(row),   # 올릴 때 모양 (사진 사이 틈·추적 그림·표 옵션·기억한 배너 정리)
            "source_url": _source_url(row),
        })
        s["ctx"] = ctxkw.source_info(db, sid)
        return jsonify(s)

    @app.post("/api/sources/import")
    def import_sources():
        """수집 상품 넣기(셀업 원본 — 타스토어 원본 상품명 그대로) / mode=ready: 이름 완성 상품 넣기(바꿔 둔 이름 → 후보상품명①번).
        eye=1: 넣으면서 검수 완료로 표시."""
        tags, store = request.form.get("tags") or "", request.form.get("store_tag", "0") == "1"
        skip = request.form.get("img_dup") == "drop"   # 대표 이미지 주소 겹치는 줄 버리기 (올릴 때 창에서 고름)
        ready, eye_ok = request.form.get("mode") == "ready", request.form.get("eye") == "1"
        return file_task("import", "상품명 완성 상품 넣기" if ready else "수집 상품 넣기", lambda db_, fh, name, **kw: inventory.import_products(
            db_, fh, name, src_tags=tags, store_tag=store, skip_img_dup=skip, ready=ready, mark_eye=eye_ok, **kw), price_check=True)

    # ── 출처 태그 (어디서·언제 가져온 원본인지)

    @app.get("/api/srctags")
    def srctags_list():
        return jsonify(srctags.counts(db))

    @app.post("/api/srctags/apply")
    def srctags_apply():
        b = body()
        ids = inventory.source_ids(db, _filter_from(b))
        if not ids:
            return fail("고른 원본이 없습니다.")
        try:
            add, remove = srctags.parse(b.get("add") or []), srctags.parse(b.get("remove") or [])
            return jsonify({"count": srctags.apply(db, ids, add, remove), "target": len(ids), "add": add, "remove": remove})
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/srctags/rename")
    def srctags_rename():
        b = body()
        try:
            return jsonify({"count": srctags.rename(db, b.get("old"), b.get("new"))})
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/srctags/backfill")
    def srctags_backfill():
        b = body()
        try:
            return jsonify({"task": tasks.start("srctags", "예전 원본에 출처 태그 채우기", lambda **kw: srctags.backfill(
                db, bool(b.get("store", True)), bool(b.get("date", True)), **kw))})
        except RuntimeError as e:
            return fail(str(e))

    @app.post("/api/sources/revalidate")
    def revalidate():
        try:
            return jsonify({"task": tasks.start("revalidate", "전체 다시 검사",
                                                lambda **kw: inventory.revalidate(db, **kw))})
        except RuntimeError as e:
            return fail(str(e))

    @app.post("/api/sources/count")
    def count_matching():
        return jsonify({"count": len(inventory.source_ids(db, _filter_from(body())))})

    @app.get("/api/imports")
    def imports():
        return jsonify(db.q("SELECT * FROM imports ORDER BY id DESC LIMIT 50"))

    # ── 상품명

    @app.post("/api/names/import")
    def names_import():
        return file_task("names", "상품명 가져오기", inventory.import_names)

    @app.post("/api/names/generate")
    def names_generate():
        b = body()
        ids = inventory.source_ids(db, {**_filter_from(b), "status": b.get("status") or "valid"})
        if not ids:
            return fail("대상 상품이 없습니다.")
        per = max(1, min(int(b.get("per_source") or 5), 100))
        if not config.load().get("anthropic_api_key") and os.environ.get("UPLOADER_FAKE_API") != "1":
            return fail("설정 → AI 상품명에서 Anthropic API 키를 먼저 넣어 주세요.")
        try:
            tid = tasks.start("names", f"AI 상품명 · {len(ids):,}개 상품",
                              lambda **kw: inventory.generate_ai(db, ids, per, **kw))
        except RuntimeError as e:
            return fail(str(e))
        return jsonify({"task": tid, "count": len(ids)})

    @app.post("/api/names")
    def add_name():
        b = body()
        cfg = {**config.load(), "_lex": lexicon.get(db)}
        rejected = []
        with db.tx() as c:
            added, dup = inventory.add_names(c, int(b["source_id"]), [b.get("name", "")], "manual", cfg=cfg, rejected=rejected)
        db.recount_sources([int(b["source_id"])])
        if not added:
            if rejected:
                return fail(f"쓸 수 없는 상품명입니다: {rejected[0]}")
            return fail("이미 다른 상품이나 스토어에서 쓰는(또는 후보에 있는) 상품명입니다." if dup else "상품명을 넣어 주세요.")
        return jsonify({"ok": True})

    @app.delete("/api/names/<int:nid>")
    def delete_name(nid):
        n = db.one("SELECT source_id, listing_id FROM names WHERE id=?", (nid,))
        if not n:
            return fail("상품명 후보가 없습니다.", 404)
        if n["listing_id"]:
            return fail("등록에 쓰인 상품명은 지울 수 없습니다.")
        db.x("DELETE FROM names WHERE id=?", (nid,))
        db.recount_sources([n["source_id"]])
        return jsonify({"ok": True})

    # ── 계획

    @app.post("/api/plans")
    def make_plan():
        b = body()
        f = _filter_from(b)
        if b.get("reviewed_only"):   # 검수 완료한 원본만 복사
            f["eye"] = "done"
        ids = inventory.source_ids(db, f)
        store_ids = [int(i) for i in b.get("store_ids") or []]
        if not ids:
            return fail("대상 상품이 없습니다." + (" (검수 완료한 원본이 없습니다 — 눈검수를 하거나 '검수 완료로 표시')" if b.get("reviewed_only") else ""))
        if not store_ids:
            return fail("스토어를 하나 이상 골라 주세요.")
        mode = "spread" if b.get("mode") == "spread" else "all"
        per = max(1, int(b.get("per_product") or 1))
        seed = b.get("seed")   # 미리보기와 같은 배정이 나오게
        try:
            tid = tasks.start("plan", f"등록 계획 · 상품 {len(ids):,}개 × 스토어 {len(store_ids)}곳",
                              lambda **kw: inventory.create_plan(db, ids, store_ids, mode, per,
                                                                 b.get("title") or "", seed=seed, **kw))
        except RuntimeError as e:
            return fail(str(e))
        return jsonify({"task": tid})

    @app.post("/api/plans/preview")
    def plan_preview():
        """'원본마다 N곳 골고루' 미리보기: 스토어별 배정 수, 두 스토어가 같은 원본을 공유하는 비율 (계획은 만들지 않음)."""
        b = body()
        ids = inventory.source_ids(db, _filter_from(b))
        store_ids = [int(i) for i in b.get("store_ids") or []]
        if not ids or not store_ids:
            return fail("상품과 스토어를 골라 주세요.")
        seed = int(time.time() * 1000) % 1_000_000_007
        try:
            _, pv = inventory.plan_spread(db, ids, store_ids, max(1, int(b.get("per_product") or 1)), seed)
        except ValueError as e:
            return fail(str(e))
        return jsonify(pv)

    # ── 맥락 키워드 (AI): 실행 전 비용 안내 → 일괄(기본)/즉시

    def _ctx_sources(b):
        if b.get("retry"):   # 실패(재시도 대기)한 원본만 다시
            return [r["source_id"] for r in db.q("SELECT source_id FROM ctx_kw WHERE status='retry' ORDER BY source_id")]
        if "listing_filter" in b:
            f = _filter_from(b["listing_filter"] or {})
            f.pop("op", None)
            lids = inventory.listing_ids(db, f)
            out = []
            for i in range(0, len(lids), 900):
                chunk = lids[i:i + 900]
                out += [r["source_id"] for r in db.q(f"SELECT DISTINCT source_id FROM listings WHERE id IN ({','.join('?' * len(chunk))})", chunk)]
            return sorted(set(out))
        return inventory.source_ids(db, _filter_from(b))

    @app.post("/api/ctx/estimate")
    def ctx_estimate():
        b = body()
        cfg = config.load()
        ids, full = _ctx_targets(b)
        est = ctxkw.estimate(db, cfg, ids, b.get("mode"), bool(b.get("refresh")), bool(b.get("again")))
        return jsonify({**est, "full": len(full), "selected": est["selected"] + len(full)})

    @app.post("/api/names/fail_list")
    def names_fail_list():
        """상품명 바꾸기 창: 고른 복사본 중 아직 이름을 못 만든 것(원본별 까닭)과 이름이 붙은 것 — 처리한 뒤 창을 새로 그릴 때."""
        b = body()
        return jsonify(inventory.fail_list(db, [int(i) for i in b.get("ids") or []], method=b.get("method") or "ctx"))

    @app.post("/api/names/mark_check")
    def names_mark_check():
        """고른 원본(또는 복사본의 원본)의 업스타 기준상품명에 든 상표 단어 — 상품명 만들기 전에 물어보려고."""
        return jsonify(ctxkw.mark_check(db, _ctx_sources(body())))   # 복사본 화면은 {listing_filter: …}, 원본 화면은 원본 거르기 조건

    def _ctx_targets(b):
        """AI 키워드를 받을 원본 — 원본 화면에서 고르면 후보상품명 칸이 다 찬 원본은 뺀다(비용 아낌).
        복사본 화면에서 고른 것(이름 다시 바꾸기)은 빼지 않는다. → (원본 번호들, 뺀 원본 번호들)"""
        ids = _ctx_sources(b)
        if "listing_filter" in b or b.get("again"):   # 새로 받기는 사람이 고른 것 — 칸이 다 찬(안 올린 이름이 붙은) 원본도
            return ids, set()
        full = ctxkw.full_slots(db, ids)
        return [i for i in ids if i not in full], full

    @app.post("/api/ctx/start")
    def ctx_start():
        b = body()
        ids, full = _ctx_targets(b)
        mode = b.get("mode") or config.load().get("ctx_mode") or "batch"
        refresh, again = bool(b.get("refresh")), bool(b.get("again"))
        if b.get("mark_mode"):   # 상표 단어 확인 창에서 고른 방식 (키워드가 오면 그대로 적용)
            ctxkw.set_mark_mode(db, ids, b["mark_mode"])
        if not ctxkw.targets(db, ids, refresh, again):
            return jsonify({"started": False, "message": "고른 원본은 모두 키워드가 있거나 후보상품명 칸이 다 찼습니다 (요청 0건). AI를 부르지 않습니다."})
        try:
            if mode == "instant":
                tid = tasks.start("ctxkw", f"AI 키워드 받기(즉시) · 원본 {len(ids):,}개",
                                  lambda **kw: ctxkw.run_instant(db, ids, refresh=refresh, again=again, **kw))
                return jsonify({"task": tid})
            r = ctxkw.start_batch(db, ids, refresh, again)
        except RuntimeError as e:
            return fail(str(e))
        return jsonify({"started": True, **r})

    @app.post("/api/ctx/cancel")
    def ctx_cancel():
        return jsonify(ctxkw.cancel(db))

    @app.post("/api/ctx/check")
    def ctx_check():
        return jsonify(ctxkw.poll(db))

    @app.get("/api/ctx/review")
    def ctx_review():
        kind = request.args.get("kind") if request.args.get("kind") in ("core", "core2", "ctx") else "core"
        return jsonify(ctxkw.core_review(db, kind))

    @app.post("/api/ctx/block")
    def ctx_block():
        b = body()
        try:
            return jsonify(ctxkw.set_block(db, b.get("word"), bool(b.get("block", True))))
        except ValueError as e:
            return fail(str(e))

    @app.get("/api/ctx/status")
    def ctx_status():
        return jsonify({**ctxkw.status(db), "runs": ctxkw.runs(db, 20)})

    @app.get("/api/ctx/runs")
    def ctx_runs():
        return jsonify(ctxkw.runs(db))

    @app.post("/api/lexicon/blocked")
    def lexicon_blocked_save():
        n = lexicon.save_blocked(db, body().get("text") or "")
        return jsonify({"count": n, **lexicon.export_text(db)})

    @app.post("/api/lexicon/blocked/import")
    def lexicon_blocked_import():
        f = request.files.get("file")
        if not f:
            return fail("파일을 골라 주세요.")
        raw = f.read()
        for enc in ("utf-8-sig", "cp949"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            return fail("파일 글자 인코딩을 읽지 못했습니다 (UTF-8 또는 CP949 텍스트 파일).")
        added, existed = lexicon.import_blocked(db, text)
        return jsonify({"added": added, "existed": existed, **lexicon.export_text(db)})

    @app.get("/api/plans")
    def plans():
        return jsonify(db.q("""SELECT p.*, COUNT(l.id) AS total, SUM(l.status='success') AS success,
            SUM(l.status='fail') AS fail, SUM(l.status IN ('planned','queued','running')) AS pending,
            COUNT(DISTINCT l.store_id) AS stores
            FROM plans p LEFT JOIN listings l ON l.plan_id=p.id GROUP BY p.id ORDER BY p.id DESC LIMIT 200"""))

    # ── 등록 건

    # ── 고객 맞춤 상품 (보통 복사본과 따로 — 복사 수·후보상품명·일괄 작업에 안 들어감, 자동으로 내리지 않음)

    @app.get("/api/custom")
    def custom_list():
        sid = int(request.args.get("store_id") or 0)
        if not sid:
            return fail("스토어를 골라 주세요.")
        return jsonify({"rows": custom.listing(db, sid, (request.args.get("q") or "").strip())})

    @app.get("/api/custom/all")
    def custom_all():
        """맞춤 상품 화면: 모든 스토어 맞춤 상품 (스토어·상태·올린 지 n일·검색, 쪽)."""
        a = request.args
        return jsonify(custom.listing_all(db, int(a.get("store_id") or 0) or None, (a.get("status") or "").strip(),
                                          int(a.get("days") or 0) or None, (a.get("q") or "").strip(),
                                          max(0, int(a.get("page") or 0)), max(1, min(500, int(a.get("size") or 100)))))

    @app.post("/api/custom/<int:cid>/mlink")
    def custom_mlink(cid):
        """판매자센터에서 만든 마케팅 링크를 붙여넣어 저장 (비우면 지움)."""
        try:
            return jsonify(custom.set_mlink(db, cid, body().get("link")))
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/listings/<int:lid>/mlink")
    def listing_mlink(lid):
        """복사본(판매 중)의 마케팅 링크 저장 (비우면 지움)."""
        try:
            link = custom.clean_link(body().get("link"))
        except ValueError as e:
            return fail(str(e))
        if not db.one("SELECT 1 FROM listings WHERE id=?", (lid,)):
            return fail("복사본이 없습니다.", 404)
        db.x("UPDATE listings SET marketing_link=? WHERE id=?", (link, lid))
        return jsonify({"marketing_link": link})

    @app.get("/api/custom/start")
    def custom_start():
        a = request.args
        try:
            return jsonify(custom.start(db, int(a.get("source_id") or 0) or None, int(a.get("listing_id") or 0) or None,
                                        int(a.get("store_id") or 0) or None))
        except ValueError as e:
            return fail(str(e))

    @app.get("/api/custom/<int:cid>")
    def custom_get(cid):
        try:
            return jsonify(custom.get(db, cid))
        except ValueError as e:
            return fail(str(e), 404)

    @app.post("/api/custom/save")
    def custom_save():
        try:
            return jsonify(custom.save(db, body()))
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/custom/<int:cid>/send")
    def custom_send(cid):
        c = db.one("SELECT name, store_id, origin_no, status FROM custom_products WHERE id=?", (cid,))
        if not c:
            return fail("맞춤 상품이 없습니다.", 404)
        what = "수정해서 다시 보내기" if c["origin_no"] and c["status"] != "deleted" else "올리기"
        try:
            return jsonify({"task": tasks.start("custom", f"맞춤 상품 {what} · {c['name'][:30]}",
                                                lambda **kw: custom.send(db, cid, **kw))})
        except RuntimeError as e:
            return fail(str(e))

    def _bulk_ids(b):
        kind = "source" if b.get("kind") == "source" else "listing"
        t = b.get("target") or {}
        f = _filter_from(t)
        ids = inventory.source_ids(db, f) if kind == "source" else inventory.listing_ids(db, {k: v for k, v in f.items() if k != "op"})
        if not ids:
            raise ValueError("고른 상품이 없습니다.")
        if len(ids) > custom.BULK_MAX:
            raise ValueError(f"한 번에 {custom.BULK_MAX}개까지 맞춤 상품으로 복사할 수 있습니다 (고른 {len(ids):,}개).")
        return kind, ids

    @app.post("/api/custom/bulk_preview")
    def custom_bulk_preview():
        b = body()
        try:
            kind, ids = _bulk_ids(b)
            plan = custom.bulk_plan(db, kind, ids, b.get("opts") or {})
        except ValueError as e:
            return fail(str(e))
        return jsonify({"count": len(plan), "errors": sum(1 for x in plan if x.get("error")),
                        "items": [{k: x.get(k) for k in ("from_id", "name", "store_name", "before", "after", "error")} for x in plan]})

    @app.post("/api/custom/bulk_create")
    def custom_bulk_create():
        b = body()
        try:
            kind, ids = _bulk_ids(b)
            r = custom.bulk_create(db, kind, ids, b.get("opts") or {})
        except ValueError as e:
            return fail(str(e))
        if b.get("send") and r["made"]:
            cids = [m["id"] for m in r["made"]]
            try:
                r["task"] = tasks.start("custom", f"맞춤 상품 {len(cids):,}개 올리기", lambda **kw: custom.send_many(db, cids, **kw))
            except RuntimeError as e:
                r["task_error"] = str(e)
        return jsonify(r)

    @app.post("/api/custom/<int:cid>/drop")
    def custom_drop(cid):
        try:
            return jsonify(custom.drop(db, cid))
        except (ValueError, naver.ApiError) as e:
            return fail(naver.explain(e) if isinstance(e, naver.ApiError) else str(e))

    @app.post("/api/custom/<int:cid>/remove")
    def custom_remove(cid):
        try:
            return jsonify(custom.remove(db, cid))
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/custom/img")
    def custom_img_up():
        f = request.files.get("file")
        if not f:
            return fail("그림 파일을 골라 주세요.")
        try:
            return jsonify({"url": custom.save_image(f.filename, f.read())})
        except ValueError as e:
            return fail(str(e))

    @app.get("/api/custom/img/<path:name>")
    def custom_img(name):
        p = custom.image_path(name)
        if not p:
            return fail("그림이 없습니다.", 404)
        return send_from_directory(os.path.dirname(p), os.path.basename(p), max_age=3600)

    @app.get("/api/listings")
    def listings():
        f = _filter_from(request.args)
        page, size = int(request.args.get("page", 0)), min(int(request.args.get("size", 100)), 500)
        counts = inventory.listing_counts(db, f.get("store_id"), f.get("plan_id"))
        if f.get("store_id"):
            counts["custom"] = custom.count(db, f["store_id"])   # 고객 맞춤 상품 (복사본과 따로)
        return jsonify({**inventory.query_listings(db, f, page, size), "counts": counts})

    # ── 휴지통: 지우면 휴지통으로 옮기고, 되살리거나 완전히 지운다

    @app.post("/api/sources/bulk_edit")
    def sources_bulk_edit():
        """원본 일괄 수정: 판매자코드 비우기, 재고수(상품·옵션 모두) 바꾸기."""
        b = body()
        ids = inventory.source_ids(db, _filter_from(b))
        if not ids:
            return fail("고른 원본이 없습니다.")
        stock = b.get("stock")
        stock = None if stock in (None, "") else max(0, int(stock))
        clear = bool(b.get("clear_seller_code"))
        if stock is None and not clear:
            return fail("바꿀 항목을 고르세요.")
        return jsonify(inventory.bulk_edit_sources(db, ids, clear, stock))

    @app.post("/api/sources/delete")
    def sources_delete():
        """원본을 휴지통으로. keep_naver: 판매 중인 복사본이 있어도 이 프로그램에서만 뺌 (네이버 상품은 그대로 — 내리지 않음).
        listing_filter: 복사본 화면에서 고른 복사본의 원본."""
        b = body()   # 등록 중에도 됨: 지금 처리 중인 복사본이 있는 원본은 trash 쪽에서 빼고 수를 알림(skipped_live)
        ids = _ctx_sources(b) if "listing_filter" in b else inventory.source_ids(db, _filter_from(b))
        if not ids:
            return fail("고른 원본이 없습니다.")
        t0 = _trash_top()
        out = trash.trash_sources(db, ids, keep_naver=bool(b.get("keep_naver")))
        return jsonify({**out, "trash_from": t0, "trash_to": _trash_top()})

    def _trash_top():
        return db.one("SELECT COALESCE(MAX(id), 0) AS n FROM trash")["n"]

    # ── 중복 골라내기: 대표 썸네일·상품명이 같은 원본 묶음 → 하나만 남기고 정리

    @app.get("/api/dups/summary")
    def dups_summary():
        return jsonify(dups.summary(db))

    @app.get("/api/dups/groups")
    def dups_groups():
        a = request.args
        kind = a.get("kind") if a.get("kind") in dups.KINDS else "img"
        return jsonify(dups.page(db, kind, max(0, int(a.get("page") or 0)), max(1, min(int(a.get("size") or 20), 100)),
                                 show_hidden=a.get("hidden") == "1"))

    @app.post("/api/dups/preview")
    def dups_preview():
        b = body()
        try:
            out = dups.plan(db, b.get("kind"), b.get("keys"), b.get("keeps"), bool(b.get("all")))
        except ValueError as e:
            return fail(str(e))
        out.pop("ids")
        return jsonify(out)

    @app.post("/api/dups/clean")
    def dups_clean():
        """고른 묶음에서 남길 것 하나만 두고 나머지 원본 정리 (판매 이력·잠금이 있는 원본은 남김).
        mode: drop(판매 중 복사본은 네이버에서 내리고 같이 정리, 기본) / skip(판매 중 복사본이 있는 원본은 남김) / keep(네이버 상품은 그대로, 업스타에서만 뺌)"""
        b = body()
        mode = b.get("mode") if b.get("mode") in ("drop", "skip", "keep") else "drop"
        try:
            p = dups.plan(db, b.get("kind"), b.get("keys"), b.get("keeps"), bool(b.get("all")))
        except ValueError as e:
            return fail(str(e))
        ids = p["ids"]
        if not ids:
            return jsonify({"trashed": 0, "dropping": 0, "kept_sold": p["locked"], "skipped_live": 0, "groups": p["groups"]})
        t0 = _trash_top()
        out = {"groups": p["groups"], "kept_sold": p["locked"], "dropping": 0, "skipped_live": 0, "started": False}
        if mode == "drop":
            r = chem.delete_sources_everywhere(db, ids)
            drop = r.pop("drop_scheduled")
            out.update(trashed=r["trashed"], dropping=len(drop), busy=r.get("busy", 0), drop_sources=r.get("drop_sources", 0))
            try:
                for i in range(0, len(drop), 20000):   # 아주 많으면 나눠 붙임 (첫 묶음이 실행을 시작, 나머지는 그 실행에 더함)
                    runner.start({"ids": drop[i:i + 20000], "kinds": ["delete"]})
                    out["started"] = True
            except (RuntimeError, naver.ApiError) as e:
                out["error"] = str(e)
        else:
            r = trash.trash_sources(db, ids, keep_naver=mode == "keep")
            out.update(trashed=r["moved"], skipped_live=r["skipped_live"])
        out.update(trash_from=t0, trash_to=_trash_top())
        how = {"drop": "판매 중 복사본은 네이버에서 내리고 같이", "skip": "판매 중인 원본은 남김", "keep": "네이버 상품은 그대로, 업스타에서만"}[mode]
        activity.add(db, "원본", "dups_clean", f"중복 골라내기 · {dups.LABEL.get(b.get('kind'), '')} 묶음 {p['groups']:,}개 정리 ({how})",
                     count=out["trashed"], result=f"원본 {out['trashed']:,}개 휴지통" + (f" · 판매 중 {out['dropping']:,}건 내리는 중" if out["dropping"] else "")
                     + (f" · 판매 중이라 남긴 원본 {out['skipped_live']:,}개" if out["skipped_live"] else "")
                     + (f" · 판매 이력·잠금이라 남김 {out['kept_sold']:,}개" if out["kept_sold"] else ""))
        return jsonify(out)

    @app.post("/api/dups/ignore")
    def dups_ignore():
        b = body()
        try:
            return jsonify(dups.ignore(db, b.get("kind"), str(b.get("key") or ""), b.get("on", True) is not False))
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/listings/delete")
    def listings_delete():
        # 등록이 도는 중에도 됨: 지금 처리 중(queued·running)이거나 네이버에 올라간 것은 trash 쪽에서 건너뜀
        b = body()
        f = _filter_from(b)
        f.pop("op", None)
        ids = inventory.listing_ids(db, f)
        if not ids:
            return fail("고른 복사본이 없습니다.")
        sids = _source_ids_of(ids)
        keep = bool(b.get("keep_naver"))   # 판매 중인 것도 이 프로그램에서만 뺌 (네이버 상품은 그대로)
        t0 = _trash_top()
        out = trash.trash_listings(db, ids, keep_naver=keep)
        if b.get("with_source"):   # 원본도 휴지통으로 (그 원본의 다른 스토어 복사본도 함께 — 네이버에 올라가 있는 원본은 뺌)
            s = trash.trash_sources(db, sids, keep_naver=keep)
            out.update(sources_moved=s["moved"], sources_skipped_live=s["skipped_live"])
        out.update(trash_from=t0, trash_to=_trash_top())
        return jsonify(out)

    def _source_ids_of(ids):
        out = set()
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            out |= {r["source_id"] for r in db.q(f"SELECT DISTINCT source_id FROM listings WHERE id IN ({','.join('?' * len(chunk))})", chunk)}
        return sorted(out)

    # ── 눈검수 (복사본 썸네일 그리드)

    @app.get("/api/eye/page")
    def eye_page():
        """눈검수 한 쪽: 번호 순으로 from_id부터 size개 (before_id면 그 앞 size개). kind=listing(복사본)·source(원본).
        번호로 넘기므로 쪽에서 지운 것이 있어도 다음 쪽이 밀리거나 건너뛰지 않는다.
        눈검수에서 지운 것(eye_dead)은 그 자리에 '삭제됨'으로 계속 넣는다 ('안 한 것만'이면 이번에 지운 것만)."""
        a = request.args
        f = _filter_from(a)
        kind = "source" if a.get("kind") == "source" else "listing"
        size = max(1, min(int(a.get("size", 48)), 500))
        if kind == "source":
            f.pop("store_id", None)
            where, args = inventory.source_where(f)
            base, idc, store = "FROM sources", "id", 0
        else:
            where, args = inventory.listing_where(f)
            base, idc, store = "FROM listings l JOIN sources s ON s.id=l.source_id", "l.id", int(f.get("store_id") or 0)
        cond = lambda c: where + (" AND " if where else " WHERE ") + c   # noqa: E731
        since = float(a.get("dead_since") or 0) if f.get("eye") == "todo" else 0
        tomb = eye.dead_map(db, kind, store, since)
        # 지운 것 중 아직 남아 있는 것(내리기 대기 등)은 살아 있는 줄과 겹침 → 겹치지 않는 것만 따로 넣음
        live_dead = set()
        tids = list(tomb)
        for i in range(0, len(tids), 900):
            ch = tids[i:i + 900]
            live_dead |= {r["id"] for r in db.q(f"SELECT {idc} AS id {base}{cond(f'{idc} IN ({chr(44).join(chr(63) * len(ch))})')}", (*args, *ch))}
        only_dead = sorted(set(tids) - live_dead)

        def live(op, val, desc):
            return [r["id"] for r in db.q(f"SELECT {idc} AS id {base}{cond(f'{idc}{op}?') if val is not None else where} "
                                          f"ORDER BY {idc} {'DESC' if desc else ''} LIMIT ?", (*args, *(() if val is None else (val,)), size))]
        if a.get("before_id"):
            v = int(a["before_id"])
            ids = sorted(set(live("<", v, True)) | {x for x in only_dead if x < v}, reverse=True)[:size][::-1]
        else:
            v = int(a.get("from_id") or 0)
            ids = sorted(set(live(">=", v, False)) | {x for x in only_dead if x >= v})[:size]
            if not ids and a.get("from_id"):   # 끝을 넘었으면 마지막 쪽
                ids = sorted(set(live(None, None, True)) | set(only_dead), reverse=True)[:size][::-1]
        total = db.one(f"SELECT COUNT(*) AS n {base}{where}", args)["n"] + len(only_dead)
        before = (db.one(f"SELECT COUNT(*) AS n {base}{cond(f'{idc}<?')}", (*args, ids[0]))["n"] + sum(1 for x in only_dead if x < ids[0])) if ids else 0
        after = (db.one(f"SELECT COUNT(*) AS n {base}{cond(f'{idc}>?')}", (*args, ids[-1]))["n"] + sum(1 for x in only_dead if x > ids[-1])) if ids else 0
        live_ids = [i for i in ids if i not in only_dead]
        if kind == "source":
            got = {r["id"]: r for r in db.q(f"""SELECT id, id AS source_id, name, thumb, price, category, eye_at, n_listings, drop_pending, valid
                FROM sources WHERE id IN ({','.join('?' * len(live_ids)) or 'NULL'})""", live_ids)} if live_ids else {}
        else:
            got = {r["id"]: r for r in inventory.query_listings(db, {"ids": live_ids}, 0, size)["rows"]} if live_ids else {}
        rows, stale = [], []
        for i in ids:
            t = tomb.get(i)
            r = got.get(i)
            if r is None:   # 지워져 없어진 것 → '삭제됨' 칸
                r = {"id": i, "source_id": t["source_id"], "name": t["name"], "thumb": t["thumb"], "eye_at": None, "status": "", "op": ""}
                r["dead"] = {"label": "삭제됨", "cls": "gone", "at": t["at"], "ticket": t["ticket"]}
            elif t:
                going = r.get("drop_pending") if kind == "source" else (r.get("op") == "delete" and r.get("status") in ("planned", "queued", "running"))
                if going:
                    r["dead"] = {"label": "삭제됨", "sub": "네이버에서 내릴 예정", "cls": "gone", "at": t["at"], "ticket": t["ticket"]}
                else:
                    stale.append(i)   # 휴지통에서 되살린 것 등 → 다시 보통 칸으로
            rows.append(r)
        if stale:
            eye.drop_dead(db, kind, stale)
        page = -(-before // size) + 1   # 앞에 남은 것 기준 (이 앞 쪽에서 지운 것이 있어도 쪽 번호가 줄지 않게)
        lex = lexicon.get(db)
        for r in rows:   # 사진 밑 키워드 4개: 금지어·상표 단어 표시
            r["kw"] = _eye_words(r["name"], lex)
        live_rows = [r for r in rows if not r.get("dead")]
        return jsonify({"rows": rows, "total": total, "after": after, "page": page, "pages": page + -(-after // size) if ids else 1,
                        "has_prev": before > 0, "has_next": after > 0, "done": bool(live_rows) and all(r["eye_at"] for r in live_rows)})

    @app.post("/api/eye/dead")
    def eye_dead_add():
        """눈검수에서 지운 것을 기록 → 눈검수 쪽에 '삭제됨'으로 계속 남김."""
        b = body()
        rows = b.get("rows") or []
        sid = int(b.get("store_id") or 0)
        ticket = eye.make_ticket(db, sid, [r.get("source_id") or r.get("id") for r in rows], b.get("trash_from"), b.get("trash_to"),
                                 b.get("drop_ids") or [])
        eye.add_dead(db, "source" if b.get("kind") == "source" else "listing", sid, rows, ticket)
        return jsonify({"ok": True, "ticket": ticket})

    def _eye_words(name, lex):
        """상품명 앞 키워드 4개와 표시: blocked(금지어) / mark(상표). 붙여 쓴 두 단어 상표도 둘 다 표시."""
        words = str(name or "").split()[:4]
        out = []
        for i, w in enumerate(words):
            why = ""
            if lexicon.blocked_in(w, lex):
                why = "blocked"
            elif lex and lex.marks and (lex.mark_of(w) or (i + 1 < len(words) and lex.mark_of(w + words[i + 1]))
                                        or (i > 0 and lex.mark_of(words[i - 1] + w))):
                why = "mark"
            out.append([w, why])
        return out

    @app.get("/api/eye/state")
    def eye_state():
        return jsonify(eye.state(db, int(request.args.get("store_id") or 0)))

    @app.post("/api/eye/memo")
    def eye_memo():
        b = body()
        return jsonify(eye.save_memo(db, int(b.get("store_id") or 0), b.get("memo")))

    @app.post("/api/eye/reset")
    def eye_reset():
        eye.reset_pos(db, int(body().get("store_id") or 0))
        return jsonify({"ok": True})

    @app.post("/api/eye/deleted")
    def eye_deleted():
        b = body()
        eye.log(db, int(b.get("store_id") or 0), "deleted", int(b.get("n") or 0))
        return jsonify(eye.stats(db, int(b.get("store_id") or 0)))

    @app.post("/api/eye/undo")
    def eye_undo():
        b = body()
        sid = int(b.get("store_id") or 0)
        out = eye.undo(db, sid, b.get("ticket"), b.get("source_ids") or None, int(b.get("n") or 0))
        return jsonify({**out, **eye.stats(db, sid)})

    @app.post("/api/eye/commit")
    def eye_commit():
        """눈검수에서 미뤄 둔 네이버 내리기 시작 ('이 쪽 완료·다음'이나 닫을 때). 등록이 도는 중이면 대기로 남김."""
        ids = [int(i) for i in body().get("ids") or []]
        live = [r["id"] for i in range(0, len(ids), 900) for r in db.q(
            f"SELECT id FROM listings WHERE id IN ({','.join('?' * len(ids[i:i + 900]))}) AND op='delete' AND status='planned'", ids[i:i + 900])]
        if not live:
            return jsonify({"started": False, "count": 0})
        try:   # 등록이 돌고 있으면 그 스토어 차례에 합류
            runner.start({"ids": live, "kinds": ["delete"]})
        except (RuntimeError, naver.ApiError) as e:
            return jsonify({"started": False, "count": len(live), "error": str(e)})
        return jsonify({"started": True, "count": len(live)})

    @app.post("/api/eye/set")
    def eye_set():
        """검수 완료로 표시(done=true) / 풀기. 대상: 고른 원본·원본 거르기 조건, 또는 listing_filter(복사본)의 원본."""
        b = body()
        sids = _ctx_sources(b)
        if not sids:
            return fail("고른 상품이 없습니다.")
        val = time.time() if b.get("done", True) else None
        n = 0
        with db.tx() as c:
            for i in range(0, len(sids), 900):
                chunk = sids[i:i + 900]
                n += c.execute(f"UPDATE sources SET eye_at=? WHERE id IN ({','.join('?' * len(chunk))}) AND (eye_at IS NULL) = ?",
                               (val, *chunk, int(val is not None))).rowcount
        return jsonify({"count": n, "target": len(sids)})

    @app.post("/api/eye/mark")
    def eye_mark():
        """이 쪽 눈검수 완료 (복사본 번호들 → 그 원본에 표시). clear면 표시 지움. store_id·last_id가 오면 이어서 시작할 자리로."""
        b = body()
        ids = [int(i) for i in b.get("ids") or []]
        sids = ids if b.get("kind") == "source" else _source_ids_of(ids)
        val = None if b.get("clear") else time.time()
        with db.tx() as c:
            for i in range(0, len(sids), 900):
                chunk = sids[i:i + 900]
                c.execute(f"UPDATE sources SET eye_at=? WHERE id IN ({','.join('?' * len(chunk))})", (val, *chunk))
        if b.get("store_id") is not None and b.get("last_id") and not b.get("clear"):
            eye.page_done(db, int(b["store_id"]), int(b["last_id"]), len(b.get("ids") or []), b.get("size"), b.get("todo"))
            return jsonify({"count": len(sids), **eye.stats(db, int(b["store_id"]))})
        return jsonify({"count": len(sids)})

    @app.post("/api/listings/nvcheck")
    def listings_nvcheck():
        """그 스토어 판매 중 복사본의 네이버 상태(판매 중·품절·판매중지·판매금지·스토어에 없음)를 확인한다."""
        st = db.store(int(body().get("store_id") or 0), with_secret=True)
        if not st:
            return fail("스토어를 골라 주세요.")
        if not st.get("has_keys") and os.environ.get("UPLOADER_FAKE_API") != "1":
            return fail(f"'{st['name']}' 스토어의 API 키가 없습니다.")

        def job(progress=None, should_stop=None):
            try:
                res = nvstate.check_store(db, st["id"], naver.make_client(st), progress=progress, should_stop=should_stop)
            except RuntimeError:
                raise
            except Exception as e:  # noqa: BLE001 - 실제 이유를 쉬운 말로 (시간당 한도 등)
                why = f"네이버 상태 확인 실패({naver.explain(e)})"
                db.x("UPDATE stores SET nv_check_err=? WHERE id=?", (why[:500], st["id"]))
                raise RuntimeError(why) from None
            res["message"] = f"{st['name']} · " + nvstate.summary(res)
            lo = res.get("leftover") or {}
            if lo.get("old") or lo.get("unknown"):
                res["message"] += (f" · 남아 있는 예전 상품 {lo.get('old', 0):,}개"
                                   + (f" · 업스타가 모르는 업스타 코드 상품 {lo['unknown']:,}개" if lo.get("unknown") else "")
                                   + " (복사본 화면 위 알림)")
            if res.get("gone"):
                res["message"] += f" · 판매자센터에서 지워진 상품 {res['gone']:,}건 (복사본 화면 위 알림 [보기]에서 정리 — 자동으로 바꾸지 않음)"
            return res
        try:
            return jsonify({"task": tasks.start("nvcheck", f"네이버 상태 확인 · {st['name']}", job)})
        except RuntimeError as e:
            return fail(str(e))

    @app.post("/api/listings/nv_preview")
    def listings_nv_preview():
        """최신화·다시 올리기 창: 저장된 네이버 상태로 빠질 건수·마지막 상태 확인 시각 (네이버에 묻지 않음)."""
        f = _filter_from(body())
        f.pop("op", None)
        return jsonify(inventory.nv_preview(db, f))

    @app.post("/api/listings/revert")
    def listings_revert():
        """복사본 → 원본으로 되돌리기 (아직 안 올린 것·내린 것만)."""
        f = _filter_from(body())
        f.pop("op", None)
        ids = inventory.listing_ids(db, f)
        if not ids:
            return fail("고른 복사본이 없습니다.")
        return jsonify(inventory.revert_listings(db, ids))

    @app.post("/api/listings/move")
    def listings_move():
        """복사본을 다른 스토어로 보내기 (아직 안 올린 것·내린 것만, 받는 스토어 남은 자리만큼)."""
        b = body()
        f = _filter_from(b)
        f.pop("op", None)
        ids = inventory.listing_ids(db, f)
        if not ids:
            return fail("고른 복사본이 없습니다.")
        try:
            return jsonify(inventory.move_listings(db, ids, b.get("to_store")))
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/listings/delete_preview")
    def listings_delete_preview():
        """삭제 창에 보여 줄 수: 고른 복사본의 원본 수, 그 원본의 다른 복사본 수, 다른 스토어에 올라가 있어 원본은 못 지우는 수."""
        f = _filter_from(body())
        f.pop("op", None)
        ids = inventory.listing_ids(db, f)
        sids = _source_ids_of(ids)
        other = live = 0
        idset = set(ids)
        for i in range(0, len(sids), 900):
            chunk = sids[i:i + 900]
            rows = db.q(f"""SELECT id, source_id, origin_no, status FROM listings WHERE source_id IN ({','.join('?' * len(chunk))})""", chunk)
            other += sum(1 for r in rows if r["id"] not in idset)
            live += len({r["source_id"] for r in rows if r["status"] != "deleted" and (r["origin_no"] or r["status"] in ("queued", "running"))})
        return jsonify({"copies": len(ids), "sources": len(sids), "other_copies": other, "live_sources": live})

    @app.post("/api/listings/reset_round")
    def listings_reset_round():
        b = body()
        if b.get("all"):
            ids = [r["id"] for r in db.q("SELECT id FROM listings")]
        else:
            f = _filter_from(b)
            f.pop("op", None)
            ids = inventory.listing_ids(db, f)
        if not ids:
            return fail("고른 복사본이 없습니다.")
        ids, busy = _not_busy(ids)
        return jsonify({"count": inventory.reset_rounds(db, ids) if ids else 0, "busy": busy})

    def _not_busy(ids):
        """지금 등록·최신화로 처리 중(queued·running)인 복사본은 빼기 → (남은 번호들, 뺀 수)"""
        busy = set()
        for i in range(0, len(ids), 900):
            ch = ids[i:i + 900]
            busy |= {r["id"] for r in db.q(f"SELECT id FROM listings WHERE id IN ({','.join('?' * len(ch))}) AND status IN ('queued','running')", ch)}
        return [i for i in ids if i not in busy], len(busy)

    @app.get("/api/trash")
    def trash_list():
        a = request.args
        page, size = int(a.get("page", 0)), min(int(a.get("size", 100)), 500)
        return jsonify(trash.listing(db, a.get("kind") or "source", (a.get("q") or "").strip(), page, size))

    @app.get("/api/trash/<int:tid>")
    def trash_detail(tid):
        d = trash.detail(db, tid)
        return jsonify(d) if d else fail("휴지통에 없습니다.", 404)

    def _trash_ids(b):
        if b.get("all"):
            return trash.ids(db, b.get("kind") or "source", (b.get("q") or "").strip())
        return [int(i) for i in b.get("ids") or []]

    @app.post("/api/trash/restore")
    def trash_restore():
        if _adopt_running():
            return fail("판매 중 상품 연결이 진행 중일 때는 되살릴 수 없습니다. 끝난 뒤에 다시 시도하세요.")
        ids = _trash_ids(body())
        if not ids:
            return fail("고른 항목이 없습니다.")
        return jsonify(trash.restore(db, ids))

    @app.post("/api/trash/purge")
    def trash_purge():
        b = body()
        if b.get("empty"):
            return jsonify(trash.purge(db))
        ids = _trash_ids(b)
        if not ids:
            return fail("고른 항목이 없습니다.")
        return jsonify(trash.purge(db, ids))

    @app.get("/api/listings/stores")
    def listing_stores():
        return jsonify(inventory.store_summaries(db))

    @app.get("/api/listings/<int:lid>")
    def listing(lid):
        l = db.one("SELECT l.*, t.name AS store_name, t.store_url, t.as_phone, t.code AS store_code FROM listings l "
                   "JOIN stores t ON t.id=l.store_id WHERE l.id=?", (lid,))
        if not l:
            return fail("등록 건이 없습니다.", 404)
        cfg = config.load()
        row = db.source_row(l["source_id"])
        try:   # 기억한 배너(다른 스토어 상하단)는 올릴 때처럼 빼고 보여 줌 (원본은 그대로)
            row, _ = runner._banner().strip_row(row)
            row, _ = videocheck.strip_row(db, row, cfg, check=False)
        except Exception:  # noqa: BLE001 - 미리보기만
            pass
        cats = naver.cached_categories() or {}
        cat = str(row.get("카테고리") or "").strip()
        url_map = {**db.image_map(l["store_id"], convert.thumbnails(row)[:10]),
                   **db.image_map(engine.DETAIL_SCOPE, convert.detail_images_to_upload(row, cfg))}
        store = db.store(l["store_id"])
        nxt = {**l, "round": l["round"] + (1 if l["op"] in ("refresh", "reupload") and l["origin_no"] else 0)}
        l["next_seller_code"] = engine.seller_code(cfg, store, nxt)
        unit = max(1, convert.to_int(cfg.get("price_round"), 100))
        l["disc_pct"] = convert.store_discount_pct(store, cfg)
        l["shown"], l["off"], l["final"] = convert.display_prices(l["price"], l["disc_pct"], unit)
        l["history"] = db.q("SELECT * FROM listing_history WHERE listing_id=? ORDER BY round DESC", (lid,))
        l["orders"] = db.q("SELECT * FROM orders WHERE listing_id=? ORDER BY ordered_at DESC LIMIT 50", (lid,))
        l["siblings"] = db.q("""SELECT l.id, l.name, l.status, l.round, l.store_id, t.name AS store_name FROM listings l
            JOIN stores t ON t.id=l.store_id WHERE l.source_id=? AND l.id!=? AND l.status!='deleted'""",
                             (l["source_id"], lid))
        nm = db.one("SELECT origin FROM names WHERE id=?", (l["name_id"],)) if l["name_id"] else None
        l["name_origin"] = nm["origin"] if nm else ""
        pn = db.one("SELECT name FROM names WHERE id=?", (l["name_push"],)) if l.get("name_push") else None
        l["push_name"] = pn["name"] if pn else ""
        k = db.one("SELECT words FROM ctx_kw WHERE source_id=?", (l["source_id"],))
        src = db.one("SELECT name FROM sources WHERE id=?", (l["source_id"],))["name"]
        l["nd"] = ctxkw.name_parts(l["name"], src, ctxkw.kw_of(k["words"]) if k and k["words"] else {}, l["name_origin"])
        # 옵션표 그림: 이미 올린 것은 네이버 주소, 아니면 이 PC에서 그려 보여 줄 주소 (올릴 때 그려서 올림)
        look = convert.option_look(cfg, store)
        opt_urls = []
        for box in convert.option_boxes(row, cfg, store):
            k = optimage.remember(box, *look)
            keys = [f"optimg:{k}:{i}" for i in range(optimage.count(len(box["cards"])))]
            up = db.image_map(engine.DETAIL_SCOPE, keys)
            opt_urls.append([up.get(kk) or f"/api/optimg/{k}/{i}.jpg" for i, kk in enumerate(keys)])
        try:
            l["body"] = convert.build_body(row, cfg, cats.get(cat) or f"(카테고리 번호 확인 필요) {cat}", url_map,
                                           name=l["name"], price=l["price"], seller_code=l["next_seller_code"],
                                           as_phone=l["as_phone"] or cfg.get("as_phone"),
                                           importer=convert.importer_for(store, cfg), store=store, opt_urls=opt_urls)
            # 네이버 모바일이 흐린 캡처로 보여 주게 만드는 것 (스토어 상단·하단 HTML 포함)
            l["mobile_issues"] = convert.mobile_issues(l["body"]["originProduct"]["detailContent"])
        except convert.ConvertError as e:
            l["body"] = {"검사 오류": str(e)}
        l["thumb"] = (convert.thumbnails(row) or [""])[0]
        l["source_name"] = row.get("상품명")
        l["source_price"] = convert.net_price(row)
        l["category"] = cat
        l["category_excel"] = row.get("엑셀카테고리") or cat
        l["category_fixed"] = bool(row.get("엑셀카테고리"))
        return jsonify(l)

    @app.get("/api/listings/stopped")
    def listings_stopped():
        """이 스토어 방금 중단(처리 안 하고 원래 상태로 돌린 건) · 예전 중단으로 걸려 남은 할일."""
        sid = int(request.args.get("store_id") or 0)
        busy = runner.busy_ids() if hasattr(runner, "busy_ids") else []
        sk = inventory.stuck_info(db, sid, busy)
        sk.pop("ids", None)
        return jsonify({"stopped": inventory.stopped_info(db, sid), "stuck": sk})

    @app.post("/api/listings/stopped_clear")
    def listings_stopped_clear():
        inventory.stopped_clear(db, int(body().get("store_id") or 0))
        return jsonify({"ok": True})

    @app.post("/api/listings/stuck")
    def listings_stuck():
        """예전 중단으로 걸려 남은 최신화·내리기·다시 올리기: restore(판매 중으로) / continue(이어서 하기)."""
        b = body()
        sid = int(b.get("store_id") or 0)
        if b.get("action") == "restore":
            return jsonify({"count": inventory.stuck_restore(db, sid)})
        sk = inventory.stuck_info(db, sid, runner.busy_ids())
        if not sk["ids"]:
            return fail("이어서 할 건이 없습니다.")
        try:
            runner.start({"ids": sk["ids"], "kinds": ["refresh", "delete", "reupload"]})
        except (RuntimeError, naver.ApiError) as e:
            return fail(str(e))
        return jsonify({"count": len(sk["ids"])})

    @app.get("/api/listings/leftover")
    def listings_leftover():
        """[네이버 상태 확인]에서 찾은 '남아 있는 예전 상품' (지난 회차 번호가 아직 네이버에 있음 · 업스타가 모르는 업스타 관리코드 상품)."""
        sid = int(request.args.get("store_id") or 0)
        rows = db.q("SELECT * FROM nv_leftover WHERE store_id=? ORDER BY kind, id", (sid,))
        for r in rows:
            r["seller_url"] = f"https://sell.smartstore.naver.com/#/products/edit/{r['origin_no']}" if r["origin_no"] else ""
        st = db.store(sid) or {}
        return jsonify({"rows": rows, "old": sum(r["kind"] == "old" for r in rows), "unknown": sum(r["kind"] == "unknown" for r in rows),
                        "checked_at": st.get("nv_checked_at")})

    @app.get("/api/listings/gone")
    def listings_gone():
        """판매자센터에서 지워진 상품: 업스타는 판매 중인데 [네이버 상태 확인]에서 네이버에 없거나 '삭제'로 나온 복사본 (판매중지·판매금지 제외)."""
        sid = int(request.args.get("store_id") or 0)
        out = nvgone.summary(db, sid, runner.busy_ids())
        cfg = config.load()
        out["reuse_hours"] = float(cfg.get("nv_reuse_hours") if cfg.get("nv_reuse_hours") is not None else 24)
        out["ago"] = nvstate.ago(out["checked_at"])
        out["hours"] = (time.time() - float(out["checked_at"])) / 3600 if out["checked_at"] else None
        for r in out["rows"]:
            r["nv_ago"] = nvstate.ago(r["nv_at"])
        return jsonify(out)

    @app.post("/api/listings/gone_action")
    def listings_gone_action():
        """판매자센터에서 지워진 상품 정리 (사장님이 누를 때만). action: tidy(내림으로 정리) · remove(업스타에서 삭제)
        · drop_preview / drop(원본까지 삭제 — 다른 스토어 판매 중 복사본은 네이버에서 내림). tidy·remove는 네이버에 보내지 않음."""
        b = body()
        sid = int(b.get("store_id") or 0)
        if not db.store(sid):
            return fail("스토어를 골라 주세요.")
        busy = runner.busy_ids()
        ids = [r["id"] for r in nvgone.rows(db, sid, busy)] if b.get("all") else [int(x) for x in b.get("ids") or []]
        if not ids:
            return fail("고른 상품이 없습니다.")
        act = b.get("action")
        if act == "tidy":
            return jsonify(nvgone.tidy(db, sid, ids, busy))
        if act == "remove":
            t0 = _trash_top()
            out = nvgone.remove(db, sid, ids, include_locked=bool(b.get("include_locked")), busy=busy)
            return jsonify({**out, "trash_from": t0, "trash_to": _trash_top()})
        if act == "drop_preview":
            return jsonify(nvgone.drop_preview(db, sid, ids, busy))
        if act == "drop":
            t0 = _trash_top()
            out = nvgone.drop(db, sid, ids, busy)
            drop = out.pop("drop_scheduled")
            out.update(trash_from=t0, trash_to=_trash_top(), dropping=len(drop), started=False)
            if drop:   # 다른 스토어 판매 중 복사본 내리기 (판매 이력 확인·잠금·시간당 한도 멈춤은 엔진이 그대로)
                try:
                    runner.start({"ids": drop, "kinds": ["delete"]})
                    out["started"] = True
                except (RuntimeError, naver.ApiError) as e:
                    out["error"] = str(e)
            return jsonify(out)
        return fail("알 수 없는 정리 방법입니다.")

    @app.post("/api/listings/leftover_delete")
    def listings_leftover_delete():
        """남아 있는 예전 상품 내리기: 예전 원상품번호만 지움 (판매 이력·잠금·그 번호 주문 확인)."""
        b = body()
        st = db.store(int(b.get("store_id") or 0), with_secret=True)
        if not st:
            return fail("스토어를 골라 주세요.")
        ids = [int(x) for x in b.get("ids") or []]
        if not ids:
            return fail("내릴 예전 상품을 골라 주세요.")

        def job(progress=None, should_stop=None):
            res = nvstate.delete_leftover(db, st["id"], ids, naver.make_client(st), progress=progress, should_stop=should_stop)
            res["message"] = (f"{st['name']} · 예전 상품 {res['deleted']:,}개 내림" + (f" · 안 지움 {res['skipped']:,}개" if res["skipped"] else "")
                              + (f" ({res['reasons'][0]})" if res["reasons"] else ""))
            return res
        try:
            return jsonify({"task": tasks.start("leftover", f"남은 예전 상품 내리기 · {st['name']}", job)})
        except RuntimeError as e:
            return fail(str(e))

    @app.post("/api/listings/schedule_preview")
    def schedule_preview():
        """누르기 전 확인 창: 새로 거는 것 n건 / 이미 걸려 있던 것 m건(종류별)."""
        b = body()
        f = _filter_from(b)
        f.pop("op", None)
        return jsonify(inventory.schedule_preview(db, f, b.get("op")))

    @app.post("/api/listings/schedule")
    def schedule():
        """올라가 있는 건에 최신화(지우고 다시 올리기) 또는 내리기를 예약한다."""
        b = body()
        op = b.get("op")
        if op not in ("refresh", "delete", "reupload"):
            return fail("알 수 없는 작업입니다.")
        f = _filter_from(b)
        f.pop("op", None)  # 'op'는 여기서 거르기 조건이 아니라 걸 작업
        pre = inventory.schedule_preview(db, f, op)
        n, skipped, ids = inventory.schedule_op(db, f, op)
        out = {"scheduled": n, "skipped_sold": skipped, "started": False, "new": pre["new"], "overwrote": pre["already"]}
        if ids:   # 늘 바로: 방금 건 것만 처리 — 등록이 돌고 있으면 다른 스토어는 함께, 같은 스토어는 그 차례 뒤에 붙음
            try:
                r_ = runner.start({"ids": ids, "kinds": [op]})
                out["started"] = True
                if isinstance(r_, dict):
                    out.update(joined=r_.get("joined", 0), behind=r_.get("behind", 0))
            except (RuntimeError, naver.ApiError) as e:
                out["error"] = str(e)
        return jsonify(out)

    # ── 판매 이력

    @app.get("/api/stores/<int:sid>/sales")
    def store_sales(sid):
        try:
            return jsonify(orders.sales_status(db, sid))
        except ValueError as e:
            return fail(str(e), 404)

    @app.post("/api/stores/<int:sid>/sales_confirm")
    def store_sales_confirm(sid):
        """가져온 상품의 판매 이력을 직접 확인함 (주문 파일·직접 잠금) → 그 날부터 판매 이력을 아는 것으로."""
        try:
            return jsonify(orders.confirm_sales(db, sid, _date_ts(body().get("from"))))
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/orders/import")
    def orders_import():
        sid = request.form.get("store_id")
        from_ts = _date_ts(request.form.get("from")) if request.form.get("from") else None
        return file_task("orders", "판매 이력 파일 가져오기", lambda db_, fh, name, **kw: orders.import_sales_file(
            db_, fh, name, store_id=int(sid) if sid else None, from_ts=from_ts, **kw))

    @app.get("/api/orders/unmatched")
    def orders_unmatched():
        """못 맞춘 파일 주문 목록: import_id(주문 파일) 또는 store_id."""
        a = request.args
        if not a.get("import_id") and not a.get("store_id"):
            return fail("주문 파일이나 스토어를 골라 주세요.")
        return jsonify(orders.unmatched_orders(db, a.get("import_id"), a.get("store_id")))

    @app.post("/api/listings/rename")
    def listings_rename():
        """고른 복사본(아직 안 올린 것)의 상품명 바꾸기: AI 맥락 키워드(기본) / AI로 짓기 / 셔플."""
        b = body()
        f = _filter_from(b)
        f.pop("op", None)
        ids = inventory.listing_ids(db, f)
        if not ids:
            return fail("고른 복사본이 없습니다.")
        method = b.get("method") if b.get("method") in ("ctx", "ai", "shuffle") else "ctx"
        if method == "shuffle":
            fixed = max(0, int(b.get("fixed_n") if b.get("fixed_n") not in (None, "") else config.load().get("shuffle_fixed") or 3))
            extra = [w for w in str(b.get("extra") or "").replace(",", " ").split() if w]
            try:
                tid = tasks.start("rename", f"상품명 바꾸기(셔플, 앞 {fixed}단어 고정) · 복사본 {len(ids):,}건",
                                  lambda **kw: inventory.rename_shuffle(db, ids, fixed, extra, mark_mode=b.get("mark_mode"), **kw))
            except RuntimeError as e:
                return fail(str(e))
            return jsonify({"task": tid})
        if method == "ctx":
            try:
                tid = tasks.start("rename", f"상품명 바꾸기(AI 키워드) · 복사본 {len(ids):,}건",
                                  lambda **kw: inventory.rename_ctx(db, ids, redo=bool(b.get("redo", False)),
                                                                    mark_mode=b.get("mark_mode"), **kw))
            except RuntimeError as e:
                return fail(str(e))
            return jsonify({"task": tid})
        if method == "ai" and not config.load().get("anthropic_api_key") and os.environ.get("UPLOADER_FAKE_API") != "1":
            return fail("설정 → AI 상품명에서 Anthropic API 키를 먼저 넣어 주세요.")
        try:
            tid = tasks.start("rename", f"상품명 바꾸기(AI로 짓기) · 복사본 {len(ids):,}건",
                              lambda **kw: inventory.rename_listings(db, ids, **kw))
        except RuntimeError as e:
            return fail(str(e))
        return jsonify({"task": tid})

    @app.post("/api/listings/<int:lid>/name")
    def listing_set_name(lid):
        try:
            name = inventory.set_listing_name(db, lid, (body().get("name") or "").strip())
        except ValueError as e:
            return fail(str(e))
        return jsonify({"ok": True, "name": name})

    @app.post("/api/names/check")
    def names_check():
        """상품명 바꾸기 창의 바로 검사: kind=copy(복사본 새 상품명, listing_id) / source(업스타 기준상품명, source_id)."""
        b = body()
        try:
            if b.get("kind") == "source":
                name, why = rename.source_problem(db, str(b.get("name") or ""), int(b.get("source_id") or 0))
            else:
                name, why = rename.copy_problem(db, str(b.get("name") or ""), int(b.get("listing_id") or 0))
        except (TypeError, ValueError) as e:
            return fail(str(e))
        return jsonify({"name": name, "ok": not why, "why": why or ""})

    @app.post("/api/listings/<int:lid>/live_name")
    def listing_live_name(lid):
        """판매 중 복사본 상품명 바꾸기: 지우지 않고 네이버 상품명만 지금 바꿈 (실패·한도면 네이버 반영 대기).
        source_name을 주면 업스타 기준상품명도 같이 고침 (복사본 먼저 — 겹침 검사가 복사본 몫을 먼저 봄)."""
        b = body()
        src_new = str(b.get("source_name") or "").strip()
        l = db.one("SELECT source_id FROM listings WHERE id=?", (lid,))
        if not l:
            return fail("복사본이 없습니다.", 404)
        if src_new:   # 둘 다 고칠 때는 먼저 둘 다 검사 (하나만 바뀌고 멈추지 않게)
            _, why = rename.source_problem(db, src_new, l["source_id"])
            if why and why != "지금 상품명과 같습니다.":
                return fail(f"원본 상품명: {why}")
        try:
            r = rename.rename_live(db, lid, str(b.get("name") or ""))
        except ValueError as e:
            return fail(str(e))
        out = {**r, "source": None}
        if src_new:
            try:
                out["source"] = rename.rename_source(db, l["source_id"], src_new, how=f"복사본 상품명 바꾸기 창 · {r['store']}")
            except ValueError as e:
                if str(e) != "지금 상품명과 같습니다.":
                    out["source_error"] = str(e)
        activity.add(db, "상품명", "live_rename", f"판매 중 복사본 상품명 바꾸기 · 복사본 #{lid}", count=1, store=r["store"],
                     result=f"{r['name_old']} → {r['name_new']} (네이버로 보냄 — 실패·한도면 네이버 반영 대기)",
                     detail={"items": [{"kind": "live", "id": lid, "store": r["store"], "before": r["name_old"], "after": r["name_new"]}]})
        lbl = f"상품명 바꾸기 · {r['store']} 복사본 #{lid}"
        out["task"], out["queued"] = _push(lbl, lambda **kw: rename.push_one(db, [lid], lbl, **kw))
        return jsonify(out)

    @app.post("/api/sources/<int:sid>/name")
    def source_set_name(sid):
        """원본 상품명(업스타 기준상품명) 직접 고치기 — 원본 상품명만 (복사본 상품명은 그대로)."""
        try:
            return jsonify(rename.rename_source(db, sid, str(body().get("name") or "")))
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/lexicon/blocked/find")
    def lexicon_blocked_find():
        """나중에 찾은 금지어: 그 단어가 든 원본·복사본·후보와 빼고 고친 모양 (미리보기)."""
        try:
            pv = rename.blocked_scan(db, body().get("word"))
        except ValueError as e:
            return fail(str(e))
        pv["total_items"] = len(pv["items"])
        pv["items"] = pv["items"][:3000]
        return jsonify(pv)

    @app.post("/api/lexicon/blocked/fix")
    def lexicon_blocked_fix():
        """[이 단어 빼고 고치기]: 미리보기를 다시 만들어 통과한 것만 고침. 판매 중은 네이버 상품명만 바꿈 (실패·한도면 대기)."""
        try:
            out = rename.blocked_apply(db, body().get("word"))
        except ValueError as e:
            return fail(str(e))
        ids = out.pop("live_ids")
        out["task"] = None
        if ids:
            lbl = f"금지어 '{out['word']}' 빼고 고치기 · 판매 중 {len(ids):,}건"
            out["task"], out["queued"] = _push(lbl, lambda **kw: rename.push_one(db, ids, lbl, **kw))
        return jsonify(out)

    # ── 잘못 넣은 판매 이력 바로잡기 (주문 파일째 되돌리기 · 복사본 단위로 판매 이력 무시하고 잠금 풀기)

    @app.get("/api/orders/imports")
    def orders_imports():
        return jsonify(orders.imports_list(db))

    @app.get("/api/orders/imports/<int:iid>/undo_preview")
    def orders_import_undo_preview(iid):
        try:
            return jsonify(orders.undo_preview(db, iid))
        except ValueError as e:
            return fail(str(e))

    @app.post("/api/orders/imports/<int:iid>/undo")
    def orders_import_undo(iid):
        try:
            return jsonify(orders.undo_import(db, iid))
        except ValueError as e:
            return fail(str(e))

    @app.get("/api/listings/<int:lid>/orders")
    def listing_orders(lid):
        return jsonify(orders.listing_orders(db, lid))

    @app.post("/api/listings/<int:lid>/ignore_orders")
    def listing_ignore_orders(lid):
        on = bool(body().get("on", True))
        n, locked, note = orders.ignore_listing_orders(db, lid, on)
        return jsonify({"count": n, "locked": locked, "lock_note": note, "on": on})

    @app.post("/api/listings/lock")
    def lock():
        """직접 잠금/풀기 (판매 이력과 상관없이). 판매 이력으로 걸린 잠금은 풀리지 않는다."""
        b = body()
        ids = inventory.listing_ids(db, _filter_from(b))
        n, still = orders.set_manual_lock(db, ids, bool(b.get("lock")))
        return jsonify({"count": n, "still_locked": still})

    # ── 단어 사전 (금지 단어·일반명사 묶음·속성 단어)

    @app.get("/api/lexicon")
    def lexicon_get():
        return jsonify(lexicon.export_text(db))

    @app.post("/api/lexicon")
    def lexicon_save():
        b = body()
        lexicon.save_text(db, b.get("groups", ""), b.get("blocked", ""), b.get("attrs"))
        return jsonify(lexicon.export_text(db))

    @app.post("/api/lexicon/dictfolder")
    def lexicon_dictfolder():
        try:
            tid = tasks.start("dictfile", "사전 폴더 읽기", lambda **kw: lexicon.import_dict_folder(db, **kw))
        except RuntimeError as e:
            return fail(str(e))
        return jsonify({"task": tid})

    @app.post("/api/lexicon/dictfile")
    def lexicon_dictfile():
        """국어사전 '사전 내려받기' 파일 (zip / xml / json)."""
        f = request.files.get("file")
        if not f or not f.filename:
            return fail("파일을 골라 주세요.")
        if not f.filename.lower().endswith((".zip", ".xml", ".json")):
            return fail("사전 내려받기 파일(zip, xml, json)만 넣을 수 있습니다.")
        path = _save_upload(f)
        name = f.filename

        def job(progress, should_stop):
            try:
                with open(path, "rb") as fh:
                    return lexicon.import_dictionary(db, fh, name, progress=progress, should_stop=should_stop)
            finally:
                os.remove(path)
        try:
            return jsonify({"task": tasks.start("dictfile", f"사전 파일 넣기 · {name}", job)})
        except RuntimeError as e:
            os.remove(path)
            return fail(str(e))

    # ── 상표 확인 (키프리스)

    @app.get("/api/trademark")
    def trademark_list():
        from . import kipris
        cfg = config.load()
        st = db.one("""SELECT COUNT(*) AS checked, SUM(verdict='registered') AS registered, SUM(verdict='pending') AS pending,
            SUM(verdict='error') AS errors, SUM(allowed) AS allowed FROM trademark_check""")
        generic, dict_words = kipris._generic(db), kipris._dict_words(db)
        rows = [r for r in db.q("""SELECT word, verdict, allowed, marks, classes, titles, message, checked_at FROM trademark_check
            WHERE verdict IN ('registered','pending','error') ORDER BY allowed, verdict DESC, checked_at DESC LIMIT 2000""")
                if len(r["word"]) >= 3 and r["word"] not in generic and not lexicon.is_dict_word(r["word"], dict_words)][:500]
        fake = os.environ.get("UPLOADER_FAKE_API") == "1"
        return jsonify({
            "stats": {k: st[k] or 0 for k in ("checked", "registered", "pending", "errors", "allowed")},
            "in_dict": db.one("SELECT COUNT(*) AS n FROM word_dict WHERE in_dict=1")["n"],
            "todo": len(kipris.words_to_check(db, "all", 10 ** 6)),
            "has_key": bool(cfg.get("kipris_key")) or fake,
            "rows": rows,
        })

    @app.post("/api/trademark/check")
    def trademark_check():
        from . import kipris
        b = body()
        scope = b.get("scope") if b.get("scope") in ("original", "names", "all") else "all"
        cfg = config.load()
        if not cfg.get("kipris_key") and os.environ.get("UPLOADER_FAKE_API") != "1":
            return fail("설정 → 상표 확인에 키프리스(KIPRIS Plus) 키를 먼저 넣어 주세요.")
        try:
            tid = tasks.start("kipris", "키프리스 상표 확인", lambda **kw: kipris.check_words(db, cfg, scope, **kw))
        except RuntimeError as e:
            return fail(str(e))
        return jsonify({"task": tid})

    @app.post("/api/trademark/allow")
    def trademark_allow():
        b = body()
        word = (b.get("word") or "").strip()
        with db.tx() as c:
            c.execute("UPDATE trademark_check SET allowed=? WHERE word=?", (1 if b.get("allowed") else 0, word))
            lexicon._bump(c)
        return jsonify({"ok": True})

    # ── 스토어 템플릿: 상세 상단·하단(이미지 + HTML), 관부가세 코드, 스토어 가격 차이 %, 표시 할인율 %

    @app.get("/api/stores/<int:sid>/template")
    def store_template(sid):
        st = db.store(sid)
        if not st:
            return fail("스토어가 없습니다.", 404)
        return jsonify({**templates.summary(st), "name": st["name"]})

    @app.get("/api/stores/<int:sid>/addresses")
    def store_addresses(sid):
        """판매자센터 주소록 (템플릿에서 출고지·반품지 고르기)."""
        s = db.store(sid, with_secret=True)
        if not s:
            return fail("스토어가 없습니다.", 404)
        if request.args.get("bg"):   # 뒤에서 (오른쪽 아래 진행 현황) → {task}, 결과는 {rows, message}
            def run(progress=None, should_stop=None):
                if progress:
                    progress(0, None, f"{s['name']} · 네이버 주소록 받는 중")
                rows = naver.make_client(s).address_books()
                return {"rows": rows, "message": f"{s['name']}: 주소록 {len(rows)}곳 불러옴"}
            try:
                return jsonify({"task": tasks.start(f"storeaddr_{sid}", f"주소록 불러오기 · {s['name']}", run)})
            except RuntimeError as e:
                return fail(str(e))
        try:
            return jsonify(naver.make_client(s).address_books())
        except Exception as e:
            return fail(f"{s['name']}: {e}")

    @app.post("/api/stores/<int:sid>/template")
    def store_template_save(sid):
        b = body()

        def num_or_none(v):
            if v in (None, ""):
                return None
            try:
                return float(v)
            except (TypeError, ValueError):
                raise ValueError(f"숫자를 넣어 주세요: {v}") from None
        try:
            price_pct, disc = num_or_none(b.get("price_pct")), num_or_none(b.get("discount_pct"))
        except ValueError as e:
            return fail(str(e))
        import math
        if price_pct is not None and (not math.isfinite(price_pct) or not -50 <= price_pct <= 300):
            return fail("스토어 가격 차이 %는 -50 ~ +300 사이로 넣어 주세요.")
        if disc is not None and not 0 <= disc < 90:
            return fail("표시 할인율은 0~89% 사이로 넣어 주세요.")
        try:
            ship, ret = (int(num_or_none(b.get(k)) or 0) or None for k in ("ship_addr", "return_addr"))
        except ValueError:
            return fail("출고지·반품지는 주소록 번호(숫자)로 넣어 주세요.")
        old = db.store(sid) or {}
        # 옵션표 모양·색 (보내지 않으면 그대로, 비우면 설정 공통값)
        opt_style = str((b.get("opt_style") if "opt_style" in b else old.get("tpl_opt_style")) or "")
        opt_style = convert.option_style(opt_style)   # 없앤 모양(예전 '원본 그대로' 등) → 가까운 모양
        opt_color = str((b.get("opt_color") if "opt_color" in b else old.get("tpl_opt_color")) or "").strip()
        if opt_style and opt_style not in convert.OPTION_STYLES:
            return fail("옵션표 모양을 목록에서 골라 주세요.")
        if opt_color and not (len(opt_color) == 7 and opt_color[0] == "#" and all(ch in "0123456789abcdefABCDEF" for ch in opt_color[1:])):
            return fail("옵션표 색은 #1F2937처럼 # 뒤에 6자리로 넣어 주세요.")
        db.x("UPDATE stores SET tpl_opt_style=?, tpl_opt_color=? WHERE id=?", (opt_style, opt_color.upper(), sid))
        if "brand" in b:   # 스토어 대표색 (비우면 설정 공통 옵션표 색)
            brand = str(b.get("brand") or "").strip()
            if brand and not decor._hex(brand):
                return fail("스토어 대표색은 #1F2937처럼 # 뒤에 6자리로 넣어 주세요.")
            db.x("UPDATE stores SET tpl_brand=? WHERE id=?", (decor._hex(brand), sid))
        repriced = old.get("tpl_price_pct") != price_pct
        db.x("""UPDATE stores SET wm_text=? WHERE id=?""",
             (str((b.get("wm_text") if "wm_text" in b else old.get("wm_text")) or "").strip(), sid))
        if "deco" in b:   # 스토어 꾸미기 (썸네일 테두리·글자 워터마크·상단·하단 글·상세 중간 워터마크) — '정품' 같은 말은 막음
            try:
                deco = decor.check(decor.normalize(b.get("deco") or {}), old.get("name") or "")
            except ValueError as e:
                return fail(str(e))
            deco_s = json.dumps(deco, ensure_ascii=False, sort_keys=True)
            if deco_s != (old.get("tpl_deco") or ""):
                db.x("UPDATE stores SET tpl_deco=? WHERE id=?", (deco_s, sid))
                on = [n for n, k in (("썸네일 테두리", deco["border"]["on"]), ("글자 워터마크", deco["twm"]["on"]),
                                     ("상단 글", deco["top"]["mode"] == "text"), ("하단 글", deco["bottom"]["mode"] == "text"),
                                     ("상세 중간 워터마크", deco["mid"]["on"])) if k]
                activity.add(db, "스토어", "store_template", "스토어 꾸미기 변경 (" + (" · ".join(on) + " 켬" if on else "모두 끔") + ")",
                             store=old.get("name") or "")
        if "wm" in b:   # 워터마크 스토어별 값 (빈 값 = 설정 공통값)
            try:
                wm = _wm_values(b.get("wm") or {})
            except ValueError as e:
                return fail(str(e))
            db.x("UPDATE stores SET wm_pos=?, wm_x=?, wm_y=?, wm_size=?, wm_opacity=?, wm_margin=? WHERE id=?",
                 (wm["wm_pos"], wm["wm_x"], wm["wm_y"], wm["wm_size"], wm["wm_opacity"], wm["wm_margin"], sid))
        db.x("""UPDATE stores SET tpl_top_html=?, tpl_bottom_html=?, tpl_customs=?, tpl_price_pct=?, tpl_discount_pct=?,
            tpl_ship_addr=?, tpl_return_addr=? WHERE id=?""",
             (str(b.get("top_html") or ""), str(b.get("bottom_html") or ""), config.customs_code(b.get("customs")),
              price_pct, disc, ship, ret, sid))
        activity.template_changed(db, old, old, db.store(sid) or {})
        n = inventory.reprice_pending(db, sid) if repriced else 0   # 스토어 가격 차이 %를 바꾸면 아직 안 올린 복사본 가격도 다시
        return jsonify({**templates.summary(db.store(sid)), "repriced": n})

    @app.post("/api/stores/<int:sid>/template/image")
    def store_template_image(sid):
        f = request.files.get("file")
        part = request.form.get("part") or "top"
        if not f:
            return fail("이미지를 골라 주세요.")
        data = f.read()
        try:
            templates.save_image(sid, part, f.filename, data)
        except ValueError as e:
            return fail(str(e))
        return jsonify({**templates.summary(db.store(sid)), "advice": _img_advice(data, f.filename, "tpl")})

    @app.delete("/api/stores/<int:sid>/template/image/<name>")
    def store_template_image_del(sid, name):
        templates.delete_image(sid, name)
        return jsonify(templates.summary(db.store(sid)))

    @app.get("/api/stores/<int:sid>/template/image/<name>")
    def store_template_image_get(sid, name):
        from flask import send_file
        p = templates.path_of(sid, name)
        if not p:
            return fail("이미지가 없습니다.", 404)
        return send_file(p)

    @app.post("/api/stores/<int:sid>/watermark")
    def store_watermark(sid):
        f = request.files.get("file")
        if not f or not f.filename.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
            return fail("로고 이미지(PNG 권장, 투명 배경)를 골라 주세요.")
        from PIL import Image
        os.makedirs(watermark.WM_DIR, exist_ok=True)
        data = f.read()
        try:
            Image.open(io.BytesIO(data)).convert("RGBA").save(watermark.logo_path(sid), "PNG")
        except Exception as e:  # noqa: BLE001
            return fail(f"이미지를 읽지 못했습니다: {e}")
        return jsonify({"ok": True, "advice": _img_advice(data, f.filename, "logo")})

    @app.delete("/api/stores/<int:sid>/watermark")
    def store_watermark_del(sid):
        p = watermark.logo_path(sid)
        if os.path.exists(p):
            os.remove(p)
        return jsonify({"ok": True})

    def _wm_values(w):
        """템플릿 창의 워터마크 값 검사 → 저장할 값 (빈 값은 None·'' = 설정 공통값)."""
        def num(k, lo, hi, scale=1.0):
            v = w.get(k)
            if v in (None, ""):
                return None
            try:
                x = float(v) * scale
            except (TypeError, ValueError):
                raise ValueError("워터마크 값은 숫자로 넣어 주세요.") from None
            if not lo <= x <= hi:
                raise ValueError(f"워터마크 값이 범위를 벗어났습니다 ({k}).")
            return round(x, 4)
        pos = str(w.get("wm_pos") or "")
        if pos and pos not in watermark.POSITIONS + ["custom"]:
            raise ValueError("워터마크 위치를 골라 주세요.")
        out = {"wm_pos": pos, "wm_size": num("wm_size", 5, 60), "wm_margin": num("wm_margin", 0, 20),
               "wm_opacity": num("wm_opacity", 0.1, 1.0), "wm_x": None, "wm_y": None}
        if pos == "custom":
            out["wm_x"] = num("wm_x", 0, 100) if w.get("wm_x") not in (None, "") else 50.0
            out["wm_y"] = num("wm_y", 0, 100) if w.get("wm_y") not in (None, "") else 50.0
        return out

    @app.get("/api/watermark/preview")
    def watermark_preview():
        """워터마크 미리보기: 원본 번호가 있으면 그 대표 이미지, 없으면 w×h 예시 이미지 (초록 테두리 = 잘려 보이는 정사각형)."""
        from flask import Response
        a = request.args
        cfg = {**config.load(), **{k: a[k] for k in ("wm_position",) if a.get(k)}}
        for k in ("wm_size_pct", "wm_opacity", "wm_margin_pct"):
            if a.get(k):
                cfg[k] = float(a[k])
        st = db.store(int(a["store_id"])) if a.get("store_id") else (db.stores() or [{"id": 0, "name": "내 스토어"}])[0]
        if a.get("wm_text") is not None and a.get("wm_text") != "":
            st = {**st, "wm_text": a["wm_text"]}
        deco = None
        if a.get("tpl") == "1":   # 템플릿 창에서 고치는 중인 값(저장 전)으로 미리보기
            try:
                st = {**st, **_wm_values({k: a.get(k) for k in ("wm_pos", "wm_x", "wm_y", "wm_size", "wm_opacity", "wm_margin")})}
                if a.get("brand") is not None:
                    st["tpl_brand"] = decor._hex(a.get("brand"))
                if a.get("d"):   # 글자 워터마크·테두리도 함께 (올릴 때처럼 한 장에)
                    deco = decor.resolved(decor.check(decor.normalize(a.get("d")), st.get("name") or ""), st)
            except ValueError as e:
                return fail(str(e))
            if not a.get("source_id") and a.get("store_id"):   # 그 스토어 상품 대표 이미지 하나
                r = db.one("SELECT source_id FROM listings WHERE store_id=? ORDER BY origin_no='' , id LIMIT 1", (int(a["store_id"]),))
                if r:
                    a = {**a, "source_id": r["source_id"]}
        data = None
        if a.get("source_id"):
            row = db.source_row(int(a["source_id"]))
            thumbs = convert.thumbnails(row or {})
            if thumbs:
                try:
                    data, _ = naver.downloader()(thumbs[0], naver.image_cache(config.load()))
                    from PIL import Image
                    if min(Image.open(io.BytesIO(data)).size) < 200:   # 아주 작은 그림(시연 회색 그림 등)이면 예시로
                        data = None
                except Exception:  # noqa: BLE001
                    data = None
        if not data or data == b"fake":
            data = watermark.sample(int(a.get("w") or 1000), int(a.get("h") or 1000))
        try:
            from PIL import Image, ImageOps
            data = decor.jpeg(decor.square_pad(ImageOps.exif_transpose(Image.open(io.BytesIO(data)))))   # 올릴 때처럼 먼저 정사각형
            out = watermark.apply(data, st, cfg)
            if deco:
                from PIL import Image
                out = decor.jpeg(decor.decorate(Image.open(io.BytesIO(out)).convert("RGB"), deco, st), 900_000)
        except Exception as e:  # noqa: BLE001
            return fail(f"워터마크를 넣지 못했습니다: {e}")
        hdr = {"Cache-Control": "no-store"}
        if a.get("guide") == "1":   # 기준 영역(목록에서 잘려 보이는 정사각형)을 옅게 표시 + 크기 알려 주기 (직접 위치 끌기용)
            from PIL import Image, ImageDraw
            im = Image.open(io.BytesIO(out)).convert("RGB")
            ef = watermark.effective(cfg, st)
            x0, y0, sw, sh = watermark.area(im.width, im.height, ef)
            ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            d.rectangle([0, 0, im.width, im.height], fill=(255, 255, 255, 70))
            d.rectangle([x0, y0, x0 + sw - 1, y0 + sh - 1], fill=(0, 0, 0, 0), outline=(30, 160, 90, 200), width=max(2, sw // 200))
            if (x0, y0, sw, sh) != (0, 0, im.width, im.height):
                im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
            out = buf.getvalue()
            hdr.update({"X-WM-Area": f"{x0},{y0},{sw},{sh}", "X-WM-Size": f"{im.width},{im.height}",
                        "Access-Control-Expose-Headers": "X-WM-Area, X-WM-Size"})
        return Response(out, mimetype="image/jpeg", headers=hdr)

    # ── 스토어 꾸미기 미리보기 (decor.py): 썸네일 테두리·글자 워터마크, 상단·하단 글 그림, 상세 중간 워터마크
    #    d=고치는 중인 꾸미기 값(JSON, 저장 전) — 없으면 저장된 값. 올릴 때와 같은 함수로 그림.

    def _deco_st(st, a):
        """템플릿 창에서 고치는 중인 값(저장 전)을 덮은 스토어: brand(대표색)·wm(로고 위치 등, JSON)·wm_text."""
        st = dict(st)
        if a.get("brand") is not None:
            st["tpl_brand"] = decor._hex(a.get("brand"))
        if a.get("wm"):
            try:
                st.update(_wm_values(json.loads(a["wm"]) or {}))
            except (ValueError, TypeError, AttributeError) as e:
                raise ValueError(str(e)) from None
        if a.get("wm_text") is not None:
            st["wm_text"] = a.get("wm_text")
        return st

    def _deco_req(sid):
        """→ (고치는 중인 값을 덮은 스토어, 그릴 꾸미기 값(대표색을 실제 색으로))."""
        st = db.store(sid)
        if not st:
            raise LookupError("스토어를 찾지 못했습니다.")
        raw = request.args.get("d")
        d = decor.normalize(raw) if raw else decor.of(st)
        decor.check(d, st.get("name") or "")
        st = {**_deco_st(st, request.args), "tpl_deco": json.dumps(d, ensure_ascii=False)}
        return st, decor.resolved(d, st)

    def _deco_fail(e):
        return fail(str(e), 404 if isinstance(e, LookupError) else 400)

    _deco_src_cache = {}

    def _deco_photo(st, role):
        """미리보기 바탕 사진: 그 스토어 상품의 대표(또는 추가) 이미지, 없거나 작으면 예시 그림."""
        from PIL import Image
        r = db.one("SELECT source_id FROM listings WHERE store_id=? AND status!='deleted' ORDER BY origin_no='', id DESC LIMIT 1", (st["id"],))
        thumbs = convert.thumbnails(db.source_row(r["source_id"]) or {}) if r else []
        u = (thumbs[1] if role == "extra" and len(thumbs) > 1 else thumbs[0]) if thumbs else ""
        if u:
            if u not in _deco_src_cache:
                try:
                    data, ct = naver.downloader()(u, naver.image_cache(config.load()))
                    data, _ = imgfix.normalize(data, ct, u)
                    if min(Image.open(io.BytesIO(data)).size) < 300:
                        raise ValueError("작음")
                except Exception:  # noqa: BLE001 - 못 받으면 예시
                    data = None
                if len(_deco_src_cache) > 50:
                    _deco_src_cache.clear()
                _deco_src_cache[u] = data
            if _deco_src_cache[u]:
                return _deco_src_cache[u], True
        return decor.sample_product(1000), False

    @app.get("/api/stores/<int:sid>/deco/thumb.jpg")
    def store_deco_thumb(sid):
        """썸네일 미리보기: role=rep(대표)·extra(추가). 로고 워터마크(설정에서 켰을 때)·테두리·글자 워터마크를 올릴 때처럼."""
        try:
            st, _ = _deco_req(sid)
        except (LookupError, ValueError) as e:
            return _deco_fail(e)
        role = "extra" if request.args.get("role") == "extra" else "rep"
        data, real = _deco_photo(st, role)
        plan = decor.thumb_plan(config.load(), st, ["rep", "extra"])
        try:
            if plan and role in plan[0]:
                data = plan[1](data, role)
            from PIL import Image
            im = Image.open(io.BytesIO(data)).convert("RGB")
            if max(im.size) > 1000:
                r = 1000 / max(im.size)
                im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
            out = decor.jpeg(im)
        except Exception as e:  # noqa: BLE001
            return fail(f"미리보기를 그리지 못했습니다: {e}")
        return Response(out, mimetype="image/jpeg", headers={"Cache-Control": "no-store", "X-Deco-Real": "1" if real else "0",
                                                              "Access-Control-Expose-Headers": "X-Deco-Real"})

    @app.get("/api/stores/<int:sid>/deco/band.jpg")
    def store_deco_band(sid):
        """상단·하단 '글 쓰기' 미리보기 (실제로 올라가는 그림 그대로)."""
        try:
            st, d = _deco_req(sid)
            part = "bottom" if request.args.get("part") == "bottom" else "top"
            data, (w, h) = decor.render_band(d[part])
        except (LookupError, ValueError) as e:
            return _deco_fail(e)
        return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "no-store", "X-Deco-Size": f"{w}x{h}",
                                                               "X-Deco-Bytes": str(len(data)),
                                                               "Access-Control-Expose-Headers": "X-Deco-Size, X-Deco-Bytes"})

    @app.get("/api/stores/<int:sid>/deco/mid.jpg")
    def store_deco_mid(sid):
        """상세 중간 워터마크 그림 (템플릿 창 미리보기 · 복사본 상세 미리보기에서도 이 주소)."""
        try:
            st, d = _deco_req(sid)
            data = decor.render_mid(d["mid"], st.get("name") or "")   # d = 대표색을 실제 색으로 바꾼 값
        except (LookupError, ValueError) as e:
            return _deco_fail(e)
        return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "no-store" if request.args.get("d") else "max-age=600"})

    @app.get("/api/orders/list")
    def order_rows():
        a = request.args
        f = {k: a.get(k) for k in ("store_id", "matched", "status", "q", "source_id") if a.get(k)}
        if a.get("from"):
            f["from_ts"] = _date_ts(a.get("from"))
        if a.get("to"):
            f["to_ts"] = _date_ts(a.get("to"), end=True)
        page, size = int(a.get("page", 0)), min(int(a.get("size", 100)), 500)
        res = orders.query_orders(db, f, page, size)
        chk = {r["id"]: r["sales_checked_at"] for r in db.q("SELECT id, sales_checked_at FROM stores")}
        res["stores"] = [{"id": s["id"], "name": s["name"], "code": s["code"], "synced_to": s["orders_synced_to"], "checked_at": chk.get(s["id"]),
                          "known_from": orders.known_from(s), "has_keys": s["has_keys"]} for s in db.stores()]
        return jsonify(res)

    @app.post("/api/orders/rematch")
    def order_rematch():
        return jsonify({"matched": orders.rematch(db)})

    @app.get("/api/orders")
    def order_list():
        lid = request.args.get("listing_id")
        if lid:
            return jsonify(db.q("SELECT * FROM orders WHERE listing_id=? ORDER BY ordered_at DESC LIMIT 200", (int(lid),)))
        return jsonify(db.one("""SELECT COUNT(*) AS orders, SUM(listing_id IS NOT NULL) AS matched,
            SUM(listing_id IS NULL) AS unmatched, MAX(created_at) AS last_at FROM orders"""))

    @app.post("/api/listings/cancel")
    def cancel():
        f = _filter_from(body())
        where, args = inventory.listing_where(f)
        ids = inventory.listing_ids(db, f)   # 대기·실패만 취소 (지금 처리 중인 건은 cancel_listings가 건드리지 않음)
        if not ids:
            return jsonify({"cancelled": 0})
        n = 0
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            n += inventory.cancel_listings(db, f"id IN ({','.join('?' * len(chunk))})", chunk)
        return jsonify({"cancelled": n})

    @app.get("/api/listings/export.xlsx")
    def export():
        """복사본 목록 엑셀 (서식: 머리줄·첫 줄 고정·코드는 글자·상태·할 일은 한국어)."""
        from urllib.parse import quote
        from . import xlsxout
        f = _filter_from(request.args)
        ST = {"planned": "대기", "queued": "처리 중", "running": "처리 중", "success": "판매 중", "fail": "실패", "deleted": "내림"}
        OP = {"create": "새 등록", "refresh": "최신화", "reupload": "다시 올리기", "delete": "내리기"}
        rows, page = [], 0
        while True:
            res = inventory.query_listings(db, f, page, 500)
            for r in res["rows"]:
                rows.append([r["store_name"], r["seller_code"], r["round"], r["name"], r["source_id"], r["source_code"],
                             r["source_name"], r["price"], r.get("sale_shown") or "", r["source_price"], ST.get(r["status"], r["status"]),
                             OP.get(r["op"], r["op"]) if r["status"] in ("planned", "fail", "queued", "running") else "",
                             "잠김" if r.get("locked") else "",
                             time.strftime("%Y-%m-%d", time.localtime(r["registered_at"])) if r["registered_at"] else "",
                             r["origin_no"], r["channel_no"], r["message"]])
            if len(res["rows"]) < 500:
                break
            page += 1
        data = xlsxout.build("복사본", ["스토어", "판매자 관리코드", "회차", "등록 상품명", "원본 번호", "원본 판매자코드", "업스타 기준상품명",
                                     "손님 가격", "네이버 판매가", "기준 가격", "상태", "할 일", "잠금", "올린 날", "원상품번호", "채널상품번호", "메시지"],
                             rows, (14, 18, 6, 50, 9, 18, 50, 12, 12, 12, 9, 11, 6, 11, 16, 16, 40), text_cols=(1, 5, 14, 15), money_cols=(7, 8, 9))
        name = f"복사본_{time.strftime('%Y%m%d_%H%M')}.xlsx"
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

    # ── 등록 실행

    @app.post("/api/run/estimate")
    def run_estimate():
        f = _filter_from(body())
        targets = engine.listing_targets(db, f)
        where, args = inventory.listing_where({**f, "status": "noname"} if not f.get("visible") else f)
        noname = db.one(f"""SELECT COUNT(*) AS n FROM listings l JOIN sources s ON s.id=l.source_id{where}
            {'AND' if where else 'WHERE'} l.name_id IS NULL AND l.status!='deleted' AND l.origin_no=''""", args)["n"]
        # 눈검수 안 한 원본이라 새 등록을 안 하는 복사본 (상품명은 바꾼 것)
        uw, ua = inventory.listing_where({**f, "status": "all"} if not f.get("visible") else f)
        unreviewed = db.one(f"""SELECT COUNT(*) AS n FROM listings l JOIN sources s ON s.id=l.source_id{uw}
            {'AND' if uw else 'WHERE'} l.status IN ('planned','fail') AND l.name_id IS NOT NULL
            AND {engine.UNREVIEWED_NEW}""", ua)["n"]
        # 종류별 건수 (지금 범위 안에서, 종류 고르기와 무관하게)
        kinds = {}
        for t in engine.listing_targets(db, {**f, "kinds": None}):
            k = "fail" if t["status"] == "fail" else t["op"]
            kinds[k] = kinds.get(k, 0) + 1
        return jsonify({**engine.estimate(db, targets, config.load()), "noname": noname, "unreviewed": unreviewed, "count": len(targets), "kinds": kinds})

    @app.post("/api/run")
    def run_start():
        b = body()
        try:
            r_ = runner.start({**_filter_from(b), "limit": b.get("limit")})
        except (RuntimeError, naver.ApiError) as e:
            return fail(str(e))
        snap = runner.snapshot()
        if isinstance(r_, dict):
            snap.update(joined=r_.get("joined", 0), behind=r_.get("behind", 0), added=True)
        return jsonify(snap)

    @app.get("/api/run")
    def run_state():
        return jsonify(runner.snapshot())

    @app.get("/api/apiuse")
    def api_use():
        """스토어별 네이버 API 사용량 (이번 시간대) · 한도 멈춤."""
        from . import apiuse
        use = apiuse.recent(db)
        return jsonify({"hour": time.strftime("%H시", time.localtime()),
                        "stores": {str(s["id"]): {**(use.get(s["id"]) or {"total": 0, "quota": 0, "by": {}}),
                                                  "quota_until": apiuse.until(s["id"]), "nvq": s.get("nvq")} for s in db.stores()}})

    @app.get("/api/apiuse/<int:sid>")
    def api_use_store(sid):
        """그 스토어 시간대별 사용량 (최근 24시간)."""
        from . import apiuse
        return jsonify({"rows": apiuse.hourly(db, sid, 24), "quota_until": apiuse.until(sid), "kinds": list(apiuse.KINDS)})

    @app.post("/api/apiuse/<int:sid>/resume")
    def api_use_resume(sid):
        """한도 멈춤을 지금 풀고 남은 작업 이어서 (사장님이 한도가 풀린 걸 알 때)."""
        from . import apiuse
        apiuse.clear(sid)
        n = runner.resume_quota(sid, manual=True)
        return jsonify({"resumed": n})

    @app.post("/api/run/<action>")
    def run_control(action):
        if action not in ("pause", "resume", "stop"):
            return fail("알 수 없는 명령입니다.", 404)
        sid = body().get("store_id")
        if sid:
            getattr(runner, f"{action}_store")(int(sid))   # 이 스토어만
        else:
            getattr(runner, action)()   # 모든 스토어
        return jsonify(runner.snapshot())

    @app.get("/api/runs")
    def runs():
        return jsonify(db.q("SELECT * FROM runs ORDER BY id DESC LIMIT 200"))

    def dict_folder_check():
        """켤 때 data/사전 폴더에 새 사전 파일이 있으면 뒤에서 읽는다."""
        time.sleep(3)
        try:  # 이번 업데이트에서 카테고리 찾기·동영상 경고가 바뀜 → 한 번 전체 다시 검사
            if not db.one("SELECT 1 FROM meta WHERE k='revalidate_v5'") and db.one("SELECT 1 FROM sources LIMIT 1"):
                tasks.start("revalidate", "검사 방식 변경(카테고리 확인·동영상·반복) · 전체 다시 검사", lambda **kw: inventory.revalidate(db, **kw))
            db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('revalidate_v5', '1')")
        except Exception:  # noqa: BLE001
            pass
        time.sleep(5)
        try:
            if lexicon.dict_folder_new(db):
                tasks.start("dictfile", "사전 폴더 읽기 (새 파일)", lambda **kw: lexicon.import_dict_folder(db, **kw))
        except Exception:  # noqa: BLE001
            pass

    if not db.one("SELECT 1 FROM meta WHERE k='ctx_v2_reset'"):
        ctxkw.reset_v1(db)   # AI 키워드 방식이 keep·core·ctx로 바뀜 → 예전 맥락 키워드 초기화 (한 번만)
        db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('ctx_v2_reset', '1')")
    if not db.one("SELECT 1 FROM meta WHERE k='ab_pair_v1'"):
        # 이름 다시 바꾸기가 다른 스토어 몫 B까지 써 버린 원본 → A·B 짝을 되살림 (안 올린 이름만, AI 안 부름, 한 번만)
        ctxkw.rebuild_pairs(db)
        db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('ab_pair_v1', '1')")
    if not db.one("SELECT 1 FROM meta WHERE k='ab_split_v2'"):
        # A·B가 달라 보이게 (보라는 자기 몫 먼저·자리 남으면 상대 몫도, 맥락은 반씩, B는 앞 3단어만 두고 앞쪽이 A와 다르게 섞기)
        # → 안 올린 AI 이름을 받은 키워드로 한 번 다시 조립 (AI 안 부름)
        ctxkw.rebuild_unused(db)
        for k in ("ab_split_v2", "ab_split_v1", "rep_compound_v2", "rep_compound_v1"):
            db.x("INSERT OR REPLACE INTO meta(k, v) VALUES(?, '1')", (k,))
    if not db.one("SELECT 1 FROM meta WHERE k='rep_compound_v2'"):
        # 반복 검사가 붙여 쓴 단어 속까지 세고(보물탐지·금속탐지·탐지장비), 한 글자가 더 붙은 말은 다른 단어로 봄(탐지기 ≠ 탐지)
        # → 안 올린 AI 이름을 받은 키워드로 한 번 다시 조립 (AI 안 부름, 올린 것은 그대로)
        ctxkw.rebuild_unused(db)
        db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('rep_compound_v2', '1')")
        db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('rep_compound_v1', '1')")
    if not db.one("SELECT 1 FROM meta WHERE k='ctx_core_all_v1'"):
        ctxkw.rebuild_unused(db)   # 이름에 다른 이름(core)을 1개만 넣던 것을 전부로 → 안 올린 AI 이름 다시 조립 (AI 안 부름, 한 번만)
        db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('ctx_core_all_v1', '1')")
    if not db.one("SELECT 1 FROM meta WHERE k='copies_dead_v1'"):
        db.recount_sources()   # 내림도 원본당 최대 수에 세도록 바뀜 → 복사 수 다시 세기 (한 번만)
        db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('copies_dead_v1', '1')")
    if not db.one("SELECT 1 FROM meta WHERE k='price_store_v2'"):
        inventory.reprice_net(db)   # 아직 안 올린 복사본 가격을 지금 규칙으로 한 번 다시 계산 (한 번만)
        db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('price_store_v2', '1')")
        db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('price_net_v1', '1')")
    if not db.one("SELECT 1 FROM meta WHERE k='price_net_v1'"):
        inventory.reprice_net(db)   # 이번 버전부터 기준 가격 = 판매가 - 할인가 (예전 원본·대기 복사본 가격을 한 번 다시 계산)
        db.x("INSERT OR REPLACE INTO meta(k, v) VALUES('price_net_v1', '1')")

    if not app.config.get("TESTING"):
        threading.Thread(target=dict_folder_check, daemon=True).start()
        ctxkw.poll_loop(db)   # 진행 중인 일괄 처리를 켜자마자, 그 뒤 1분마다 확인 (껐다 켜도 이어서)

    return app


def _date_ts(v, end=False):
    """'2026-10-01' → 그날 0시(한국 시간) 타임스탬프. end면 다음날 0시."""
    if not v:
        return None
    import datetime
    kst = datetime.timezone(datetime.timedelta(hours=9))
    d = datetime.datetime.strptime(str(v)[:10], "%Y-%m-%d").replace(tzinfo=kst)
    if end:
        d += datetime.timedelta(days=1)
    return d.timestamp()
