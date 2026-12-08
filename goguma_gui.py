"""상품 반복 등록기 조작 창.

탭 3개: 새 등록 / 등록 작업(진행·결과·상품 관리) / 설정(스토어 연결·무료 추천 키).
네이버 요청은 별도 스레드에서 돌고, 화면과는 큐로만 주고받는다.
"""

import os
import queue
import re
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, simpledialog, ttk

import goguma as g
import goguma_excel as ge
import goguma_images as gi
from goguma_gui_sourcing import SourcingTabs

FONT = "맑은 고딕"
COURIERS = {"CJ대한통운": "CJGLS", "우체국택배": "EPOST", "한진택배": "HANJIN", "롯데택배": "HYUNDAI",
            "로젠택배": "KGB", "경동택배": "KDEXP", "대신택배": "DAESIN"}
CAT_CACHE = "goguma_categories.json"
STATUS_COLOR = {g.ST_OK: "#1a7f37", g.ST_FAIL: "#cf222e", g.ST_UNKNOWN: "#b35900", g.ST_WAIT: "#666666"}


class Scrollable(ttk.Frame):
    """세로 스크롤되는 틀."""

    def __init__(self, parent):
        super().__init__(parent)
        cv = tk.Canvas(self, highlightthickness=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=cv.yview)
        self.inner = ttk.Frame(cv)
        self.inner.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        win = cv.create_window((0, 0), window=self.inner, anchor="nw")
        cv.bind("<Configure>", lambda e: cv.itemconfigure(win, width=e.width))
        cv.configure(yscrollcommand=sb.set)
        cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        cv.bind_all("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units")
                    if str(e.widget).startswith(str(self)) else None)


def section(parent, text):
    ttk.Label(parent, text=text, font=(FONT, 11, "bold")).pack(anchor="w", pady=(14, 4))


def row(parent):
    f = ttk.Frame(parent)
    f.pack(fill="x", pady=2)
    return f


def field(parent, label, var, width=12):
    f = ttk.Frame(parent)
    f.pack(side="left", padx=(0, 10))
    ttk.Label(f, text=label).pack(anchor="w")
    e = ttk.Entry(f, textvariable=var, width=width)
    e.pack(anchor="w")
    return e


def to_int(v, default=0):
    try:
        return int(str(v).replace(",", "").strip() or default)
    except ValueError:
        return default


class App(SourcingTabs):
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.settings = g.load_settings()
        self.used = g.UsedNames()
        self.runner = None
        self.categories = g.load_json(CAT_CACHE, [])
        self.preview = []  # [{name, price}]

        root.title("상품 반복 등록기")
        root.geometry("1280x860")
        style = ttk.Style()
        style.configure(".", font=(FONT, 10))
        style.configure("Big.TButton", font=(FONT, 11, "bold"), padding=6)
        style.configure("Treeview", rowheight=24)

        nb = ttk.Notebook(root)
        nb.pack(fill="both", expand=True)
        self.nb = nb
        self.tab_new, self.tab_jobs, self.tab_set = ttk.Frame(nb), ttk.Frame(nb), ttk.Frame(nb)
        self.tab_xl, self.tab_src, self.tab_img = ttk.Frame(nb), ttk.Frame(nb), ttk.Frame(nb)
        nb.add(self.tab_src, text="  ① 소싱(1688 검색)  ")
        nb.add(self.tab_img, text="  ② 이미지 정리  ")
        nb.add(self.tab_xl, text="  ③ 엑셀 만들기  ")
        nb.add(self.tab_new, text="  새 등록(API)  ")
        nb.add(self.tab_jobs, text="  등록 작업 · 등록한 상품  ")
        nb.add(self.tab_set, text="  설정  ")
        self.build_new()
        self.build_excel()
        self.build_source(self.tab_src)
        self.build_images(self.tab_img)
        self.build_jobs()
        self.build_settings()
        self.load_last()
        root.bind("<Control-Return>", lambda e: self.start_new())
        root.after(150, self.poll)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ═════════════════════ 새 등록 ═════════════════════

    def build_new(self):
        pan = ttk.PanedWindow(self.tab_new, orient="horizontal")
        pan.pack(fill="both", expand=True)
        sc = Scrollable(pan)
        right = ttk.Frame(pan, padding=8)
        pan.add(sc, weight=3)
        pan.add(right, weight=2)
        f = ttk.Frame(sc.inner, padding=(14, 0, 14, 14))
        f.pack(fill="both", expand=True)
        V = lambda v="": tk.StringVar(value=v)

        # ── 이미지
        section(f, "① 이미지")
        imf = row(f)
        self.img_list = self._file_list(imf, "상품 이미지 (맨 위가 대표, 최대 10장)", 10)
        self.det_list = self._file_list(imf, "상세 이미지 (위에서부터 이어 붙음, 비우면 대표 사진)", 30)
        self.shuffle_img = tk.BooleanVar()
        ttk.Checkbutton(f, text="상품마다 추가 이미지 순서 섞기(대표는 그대로)",
                        variable=self.shuffle_img).pack(anchor="w")

        # ── 상품명·카테고리
        section(f, "② 상품명 · 카테고리")
        r = row(f)
        self.v_query = V()
        field(r, "검색어로 무료 추천 (예: 자수 패치)", self.v_query, 30)
        ttk.Button(r, text="카테고리·키워드 추천", command=self.suggest).pack(side="left", anchor="s")
        r = row(f)
        self.v_catq = V()
        e = field(r, "카테고리 찾기 (단어로 검색)", self.v_catq, 30)
        e.bind("<Return>", lambda ev: self.find_category())
        ttk.Button(r, text="찾기", command=self.find_category).pack(side="left", anchor="s")
        self.cat_box = tk.Listbox(f, height=4, font=(FONT, 10))
        self.cat_box.pack(fill="x")
        self.cat_box.bind("<<ListboxSelect>>", self.pick_category)
        self.cat_id, self.cat_name = "", ""
        self.v_cat = V("카테고리: (선택 안 함)")
        ttk.Label(f, textvariable=self.v_cat, foreground="#0969da").pack(anchor="w")

        r = row(f)
        self.v_base = V()
        field(r, "기본 상품명 (필수, 모든 이름에 들어감·순서만 섞임)", self.v_base, 50)
        r = row(f)
        self.v_pre, self.v_suf, self.v_count = V(), V(), V("15")
        field(r, "앞 고정 단어", self.v_pre, 16)
        field(r, "뒤 고정 단어", self.v_suf, 16)
        field(r, "만들 개수", self.v_count, 8)
        ttk.Label(f, text="추가 키워드 (쉼표·줄바꿈으로 여러 개, 상품마다 골고루 섞어 넣음)").pack(anchor="w", pady=(6, 0))
        self.kw_box = tk.Text(f, height=3, font=(FONT, 10), relief="solid", bd=1)
        self.kw_box.pack(fill="x")
        r = row(f)
        self.v_kmin, self.v_kmax = V("1"), V("3")
        field(r, "키워드 최소", self.v_kmin, 6)
        field(r, "키워드 최대", self.v_kmax, 6)
        self.v_mode = V("exact")
        mf = ttk.Frame(r)
        mf.pack(side="left")
        ttk.Label(mf, text="같은 이름 기준").pack(anchor="w")
        ttk.Radiobutton(mf, text="글자 그대로", value="exact", variable=self.v_mode).pack(side="left")
        ttk.Radiobutton(mf, text="단어 구성(순서 무시)", value="wordset", variable=self.v_mode).pack(side="left")

        # ── 가격
        section(f, "③ 가격")
        r = row(f)
        self.v_pmode = V("range")
        ttk.Radiobutton(r, text="범위 안에서 무작위", value="range", variable=self.v_pmode).pack(side="left")
        ttk.Radiobutton(r, text="모두 같은 가격", value="same", variable=self.v_pmode).pack(side="left")
        r = row(f)
        self.v_pmin, self.v_pmax, self.v_pavg, self.v_unit = V("8900"), V("12900"), V("9900"), V("100")
        field(r, "최소", self.v_pmin, 10)
        field(r, "최대", self.v_pmax, 10)
        field(r, "목표 평균(같은 가격이면 이 값)", self.v_pavg, 10)
        uf = ttk.Frame(r)
        uf.pack(side="left")
        ttk.Label(uf, text="단위").pack(anchor="w")
        ttk.Combobox(uf, textvariable=self.v_unit, values=["10", "50", "100"], width=6,
                     state="readonly").pack()

        # ── 판매·배송
        section(f, "④ 판매 · 배송")
        r = row(f)
        ttk.Label(r, text="설정 불러오기").pack(side="left")
        self.v_preset = V()
        self.preset_cb = ttk.Combobox(r, textvariable=self.v_preset, width=20, state="readonly")
        self.preset_cb.pack(side="left", padx=4)
        self.preset_cb.bind("<<ComboboxSelected>>", lambda e: self.load_preset())
        ttk.Button(r, text="설정 저장", command=self.save_preset).pack(side="left")
        ttk.Button(r, text="삭제", command=self.del_preset).pack(side="left", padx=4)
        r = row(f)
        self.v_tel, self.v_stock = V(), V("5")
        self.v_display = V("전시중 (바로 판매)")
        field(r, "A/S·고객상담 전화 (필수)", self.v_tel, 16)
        df = ttk.Frame(r)
        df.pack(side="left", padx=(0, 10))
        ttk.Label(df, text="등록 직후 상태").pack(anchor="w")
        ttk.Combobox(df, textvariable=self.v_display, width=18, state="readonly",
                     values=["전시중 (바로 판매)", "전시중지 (확인 후 공개)"]).pack()
        field(r, "재고 수량", self.v_stock, 8)
        r = row(f)
        self.v_fee, self.v_free, self.v_cour = V("4000"), V(""), V("CJ대한통운")
        self.v_ret, self.v_exc = V("4000"), V("8000")
        field(r, "기본 배송비 (0=무료)", self.v_fee, 10)
        field(r, "무료배송 기준(선택)", self.v_free, 10)
        cf = ttk.Frame(r)
        cf.pack(side="left", padx=(0, 10))
        ttk.Label(cf, text="택배사").pack(anchor="w")
        ttk.Combobox(cf, textvariable=self.v_cour, values=list(COURIERS), width=12,
                     state="readonly").pack()
        field(r, "반품 배송비(편도)", self.v_ret, 10)
        field(r, "교환 배송비(왕복)", self.v_exc, 10)
        self.v_bundle = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="묶음배송 (배송비 한 번만)", variable=self.v_bundle).pack(anchor="w")
        r = row(f)
        self.v_optname, self.v_as = V(""), V("")
        field(r, "옵션명 (선택)", self.v_optname, 14)
        field(r, "A/S 안내", self.v_as, 36)
        ttk.Label(f, text="옵션값 (엑셀에서 '옵션값 · 추가금 · 재고' 여러 줄 복사해 붙여넣기)").pack(anchor="w")
        self.opt_box = tk.Text(f, height=3, font=(FONT, 10), relief="solid", bd=1)
        self.opt_box.pack(fill="x")

        # ── 공통
        section(f, "⑤ 공통 설정")
        ttk.Label(f, text="등록할 스토어 (여러 곳이면 고르게 나눠 등록)").pack(anchor="w")
        self.store_frame = ttk.Frame(f)
        self.store_frame.pack(fill="x")
        self.store_vars = {}
        r = row(f)
        self.v_speed = V("보통")
        for s in g.SPEEDS:
            lo, hi = g.SPEEDS[s]
            ttk.Radiobutton(r, text=f"{s} ({lo}초)" if lo == hi else f"{s} ({lo}~{hi}초)",
                            value=s, variable=self.v_speed).pack(side="left")
        ttk.Radiobutton(r, text="직접", value="직접", variable=self.v_speed).pack(side="left")
        self.v_smin, self.v_smax = V("5"), V("15")
        ttk.Entry(r, textvariable=self.v_smin, width=4).pack(side="left")
        ttk.Label(r, text="~").pack(side="left")
        ttk.Entry(r, textvariable=self.v_smax, width=4).pack(side="left")
        ttk.Label(r, text="초").pack(side="left")
        r = row(f)
        self.v_cap, self.v_title = V(""), V("")
        field(r, "스토어당 하루 최대 (비우면 제한 없음)", self.v_cap, 10)
        field(r, "작업 이름 (비우면 첫 상품 이름)", self.v_title, 30)

        # ── 오른쪽: 미리보기
        top = ttk.Frame(right)
        top.pack(fill="x")
        self.v_prev = tk.StringVar(value="미리보기")
        ttk.Label(top, textvariable=self.v_prev, font=(FONT, 11, "bold")).pack(side="left")
        ttk.Button(top, text="다시 섞기", command=self.make_preview).pack(side="right")
        tv = ttk.Treeview(right, columns=("n", "name", "len", "price"), show="headings")
        for c, t, w in (("n", "#", 40), ("name", "상품명", 420), ("len", "글자", 50), ("price", "판매가", 80)):
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor="w" if c == "name" else "e")
        tv.pack(fill="both", expand=True, pady=6)
        self.prev_tv = tv
        self.v_need = tk.StringVar()
        ttk.Label(right, textvariable=self.v_need, foreground="#b35900", wraplength=480).pack(anchor="w")
        ttk.Button(right, text="등록 시작  (Ctrl+Enter)", style="Big.TButton",
                   command=self.start_new).pack(fill="x", pady=4)
        for v in (self.v_base, self.v_pre, self.v_suf, self.v_count, self.v_kmin, self.v_kmax,
                  self.v_pmin, self.v_pmax, self.v_pavg, self.v_unit, self.v_pmode, self.v_mode):
            v.trace_add("write", lambda *a: self.schedule_preview())
        self.kw_box.bind("<KeyRelease>", lambda e: self.schedule_preview())
        self._prev_job = None

    def _file_list(self, parent, label, limit):
        f = ttk.Frame(parent)
        f.pack(side="left", fill="both", expand=True, padx=(0, 8))
        ttk.Label(f, text=label).pack(anchor="w")
        lb = tk.Listbox(f, height=5, font=(FONT, 9), selectmode="extended")
        lb.pack(fill="both", expand=True)
        lb.limit = limit
        bf = ttk.Frame(f)
        bf.pack(fill="x")

        def add():
            for p in filedialog.askopenfilenames(filetypes=[("이미지", "*.jpg *.jpeg *.png *.gif *.bmp")]):
                if lb.size() >= limit:
                    messagebox.showwarning("이미지", f"최대 {limit}장입니다.")
                    break
                if os.path.getsize(p) > 10 * 1024 * 1024:
                    messagebox.showwarning("이미지", f"10MB가 넘는 사진은 넣을 수 없습니다:\n{p}")
                    continue
                lb.insert("end", p)

        def move(d):
            for i in (lb.curselection() if d < 0 else reversed(lb.curselection())):
                j = i + d
                if 0 <= j < lb.size():
                    t = lb.get(i)
                    lb.delete(i)
                    lb.insert(j, t)
                    lb.selection_set(j)

        ttk.Button(bf, text="추가", command=add).pack(side="left")
        ttk.Button(bf, text="▲", width=3, command=lambda: move(-1)).pack(side="left")
        ttk.Button(bf, text="▼", width=3, command=lambda: move(1)).pack(side="left")
        ttk.Button(bf, text="빼기", command=lambda: [lb.delete(i) for i in reversed(lb.curselection())]).pack(side="left")
        ttk.Button(bf, text="모두 빼기", command=lambda: lb.delete(0, "end")).pack(side="left")
        return lb

    def refresh_store_checks(self):
        for w in self.store_frame.winfo_children():
            w.destroy()
        last = set(self.settings.get("last", {}).get("stores", []))
        self.store_vars = {}
        for s in self.settings.get("stores", []):
            v = tk.BooleanVar(value=s["name"] in last)
            self.store_vars[s["name"]] = v
            ttk.Checkbutton(self.store_frame, text=s["name"], variable=v).pack(side="left", padx=(0, 10))
        if not self.store_vars:
            ttk.Label(self.store_frame, text="연결한 스토어가 없습니다. '설정' 탭에서 먼저 연결하세요.",
                      foreground="#b35900").pack(anchor="w")

    # ── 카테고리·추천
    def find_category(self):
        q = self.v_catq.get().strip()
        if not self.categories:
            if not self.load_categories():
                return
        self.cat_box.delete(0, "end")
        recent = self.settings.get("last", {}).get("recent_cats", [])
        hits = [c for c in self.categories if q and q.replace(" ", "") in c["wholeCategoryName"].replace(" ", "")]
        if not q:
            hits = [c for c in self.categories if c["id"] in recent]
        hits.sort(key=lambda c: (c["id"] not in recent, len(c["wholeCategoryName"])))
        self._cat_hits = hits[:200]
        for c in self._cat_hits:
            self.cat_box.insert("end", c["wholeCategoryName"])
        if not hits:
            self.cat_box.insert("end", "(찾은 카테고리가 없습니다)")

    def pick_category(self, _e=None):
        sel = self.cat_box.curselection()
        if not sel or not getattr(self, "_cat_hits", None) or sel[0] >= len(self._cat_hits):
            return
        c = self._cat_hits[sel[0]]
        self.set_category(c["id"], c["wholeCategoryName"])

    def set_category(self, cid, name):
        self.cat_id, self.cat_name = str(cid), name
        self.v_cat.set(f"카테고리: {name}  ({cid})")
        last = self.settings.setdefault("last", {})
        rc = [x for x in last.get("recent_cats", []) if x != str(cid)]
        last["recent_cats"] = [str(cid)] + rc[:19]
        self.schedule_preview()

    def load_categories(self):
        clients = g.connect_stores(self.settings)
        if not clients:
            messagebox.showinfo("카테고리", "카테고리 목록은 스토어를 연결하면 받아 옵니다. '설정' 탭에서 먼저 연결하세요.")
            return False
        cli = next(iter(clients.values()))
        try:
            cats = cli.categories()
        except g.ApiError as e:
            messagebox.showerror("카테고리", str(e))
            return False
        self.categories = [{"id": str(c["id"]), "wholeCategoryName": c["wholeCategoryName"]}
                           for c in cats if c.get("last", True)]
        g.save_json(CAT_CACHE, self.categories)
        return True

    def suggest(self):
        q = self.v_query.get().strip() or self.v_base.get().strip()
        key = self.settings.get("search_api", {})
        if not q:
            messagebox.showinfo("추천", "검색어나 기본 상품명을 먼저 적으세요.")
            return
        if not key.get("id") or not key.get("secret"):
            messagebox.showinfo("추천", "'설정' 탭에 네이버 검색 API 키(무료)를 넣으면 쓸 수 있습니다.")
            return

        def work():
            try:
                items = g.shop_search(q, key["id"], key["secret"])
                path, kws = g.suggest_from_search(items, g.split_words(self.v_base.get() or q))
                self.q.put(("suggest", (q, path, kws)))
            except Exception as e:
                self.q.put(("error", f"추천 실패: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def on_suggest(self, q, path, kws):
        if not self.v_base.get().strip():
            self.v_base.set(q)
        cur = g.split_words(self.kw_box.get("1.0", "end"))
        add = [k for k in kws if k not in cur]
        if add:
            self.kw_box.insert("end", (", " if cur else "") + ", ".join(add))
        msg = f"추가 키워드 {len(add)}개를 넣었습니다: {', '.join(add) or '-'}"
        if path:
            if not self.categories:
                self.load_categories()
            c = g.match_category(path, self.categories)
            if c:
                self.set_category(c["id"], c["wholeCategoryName"])
                msg += f"\n카테고리: {c['wholeCategoryName']}"
            else:
                msg += f"\n상위 상품 카테고리: {path} (목록에서 직접 찾아 고르세요)"
        self.schedule_preview()
        messagebox.showinfo("추천 결과 (꼭 확인하세요)", msg)

    # ── 미리보기
    def schedule_preview(self):
        if self._prev_job:
            self.root.after_cancel(self._prev_job)
        self._prev_job = self.root.after(400, self.make_preview)

    def make_preview(self):
        self._prev_job = None
        n = min(to_int(self.v_count.get()), g.MAX_PER_STORE * max(1, len(self.sel_stores())))
        mode = self.v_mode.get()
        names = g.generate_names(self.v_base.get(), self.kw_box.get("1.0", "end"), n,
                                 self.v_pre.get(), self.v_suf.get(), self.used.keys(mode),
                                 (to_int(self.v_kmin.get(), 1), to_int(self.v_kmax.get(), 3)), mode)
        try:
            prices = g.generate_prices(len(names), to_int(self.v_pmin.get()), to_int(self.v_pmax.get()),
                                       to_int(self.v_pavg.get()) or None, to_int(self.v_unit.get(), 100),
                                       self.v_pmode.get() == "same")
        except ValueError as e:
            prices, self._price_err = [0] * len(names), str(e)
        else:
            self._price_err = ""
        self.preview = [{"name": a, "price": b} for a, b in zip(names, prices)]
        self.prev_tv.delete(*self.prev_tv.get_children())
        for i, p in enumerate(self.preview, 1):
            self.prev_tv.insert("", "end", values=(i, p["name"], len(p["name"]), f"{p['price']:,}"))
        avg = sum(prices) / len(prices) if prices else 0
        head = f"미리보기 {len(names)}개"
        if prices:
            head += f" · 평균 {avg:,.0f}원 · {min(prices):,}~{max(prices):,}원"
        self.v_prev.set(head)
        self.update_need(n)

    def sel_stores(self):
        return [k for k, v in self.store_vars.items() if v.get()]

    def update_need(self, wanted=None):
        need = []
        if not self.sel_stores():
            need.append("스토어")
        if not self.img_list.size():
            need.append("상품 이미지 1장 이상")
        if not self.cat_id:
            need.append("카테고리")
        if not self.v_base.get().strip():
            need.append("기본 상품명")
        if not self.v_tel.get().strip():
            need.append("A/S 전화")
        if self._price_err:
            need.append(self._price_err)
        if wanted and len(self.preview) < wanted and self.v_base.get().strip():
            need.append(f"만들 수 있는 이름이 {len(self.preview)}개뿐입니다 → 추가 키워드를 늘리세요")
        self.v_need.set(("채울 항목: " + " · ".join(need)) if need else "등록 준비가 끝났습니다.")
        return need

    # ── 설정 묶음(판매·배송)
    def sale_settings(self):
        return {"category_id": self.cat_id, "category_name": self.cat_name,
                "tel": self.v_tel.get().strip(), "stock": to_int(self.v_stock.get(), 5),
                "display": self.v_display.get().startswith("전시중 "),
                "delivery_fee": to_int(self.v_fee.get()), "free_over": to_int(self.v_free.get()),
                "courier": COURIERS.get(self.v_cour.get(), "CJGLS"), "courier_label": self.v_cour.get(),
                "bundle": self.v_bundle.get(), "return_fee": to_int(self.v_ret.get(), 4000),
                "exchange_fee": to_int(self.v_exc.get(), 8000), "as_guide": self.v_as.get().strip(),
                "option_name": self.v_optname.get().strip(),
                "options": g.parse_options(self.opt_box.get("1.0", "end")),
                "options_text": self.opt_box.get("1.0", "end").strip()}

    def apply_sale_settings(self, s):
        if s.get("category_id"):
            self.set_category(s["category_id"], s.get("category_name", ""))
        self.v_tel.set(s.get("tel", ""))
        self.v_stock.set(str(s.get("stock", 5)))
        self.v_display.set("전시중 (바로 판매)" if s.get("display", True) else "전시중지 (확인 후 공개)")
        self.v_fee.set(str(s.get("delivery_fee", 4000)))
        self.v_free.set(str(s.get("free_over") or ""))
        self.v_cour.set(s.get("courier_label", "CJ대한통운"))
        self.v_bundle.set(s.get("bundle", True))
        self.v_ret.set(str(s.get("return_fee", 4000)))
        self.v_exc.set(str(s.get("exchange_fee", 8000)))
        self.v_as.set(s.get("as_guide", ""))
        self.v_optname.set(s.get("option_name", ""))
        self.opt_box.delete("1.0", "end")
        self.opt_box.insert("1.0", s.get("options_text", ""))

    def refresh_presets(self):
        self.preset_cb["values"] = list(self.settings.get("presets", {}))

    def save_preset(self):
        name = simpledialog.askstring("설정 저장", "설정 이름", initialvalue=self.v_preset.get(), parent=self.root)
        if name:
            self.settings.setdefault("presets", {})[name] = self.sale_settings()
            g.save_settings(self.settings)
            self.refresh_presets()
            self.v_preset.set(name)

    def load_preset(self):
        s = self.settings.get("presets", {}).get(self.v_preset.get())
        if s:
            self.apply_sale_settings(s)

    def del_preset(self):
        n = self.v_preset.get()
        if n and messagebox.askyesno("설정 삭제", f"'{n}' 설정을 지울까요?"):
            self.settings.get("presets", {}).pop(n, None)
            g.save_settings(self.settings)
            self.refresh_presets()
            self.v_preset.set("")

    def remember_last(self):
        last = self.settings.setdefault("last", {})
        last.update({"stores": self.sel_stores(), "sale": self.sale_settings(),
                     "speed": self.v_speed.get(), "cap": self.v_cap.get(),
                     "images": list(self.img_list.get(0, "end")),
                     "details": list(self.det_list.get(0, "end")),
                     "base": self.v_base.get(), "pre": self.v_pre.get(), "suf": self.v_suf.get(),
                     "keywords": self.kw_box.get("1.0", "end").strip(),
                     "price": [self.v_pmin.get(), self.v_pmax.get(), self.v_pavg.get(), self.v_unit.get()]})
        g.save_settings(self.settings)

    def load_last(self):
        self.refresh_store_checks()
        self.refresh_presets()
        last = self.settings.get("last", {})
        if last.get("sale"):
            self.apply_sale_settings(last["sale"])
        for p in last.get("images", []):
            if os.path.exists(p):
                self.img_list.insert("end", p)  # 등록 뒤에도 넣어 둔 사진은 남아 다음에 그대로 씀
        for p in last.get("details", []):
            if os.path.exists(p):
                self.det_list.insert("end", p)
        self.v_speed.set(last.get("speed", "보통"))
        self.v_cap.set(last.get("cap", ""))
        self.make_preview()

    # ── 등록 시작
    def start_new(self):
        self.make_preview()
        if self.update_need():
            messagebox.showwarning("등록 시작", self.v_need.get())
            return
        if self.runner:
            messagebox.showinfo("등록 시작", "다른 작업이 등록 중입니다. 끝나거나 멈춘 뒤 시작하세요.")
            return
        stores = self.sel_stores()
        if len(self.preview) > g.MAX_PER_STORE * len(stores):
            messagebox.showwarning("등록 시작", f"한 작업에서 스토어 한 곳에 {g.MAX_PER_STORE}개까지 등록할 수 있습니다.")
            return
        if self.v_speed.get() == "직접":
            speed = (max(1, to_int(self.v_smin.get(), 5)), max(1, to_int(self.v_smax.get(), 15)))
        else:
            speed = g.SPEEDS[self.v_speed.get()]
        n = len(self.preview)
        est = n * (speed[0] + speed[1]) / 2 / 60
        per = {s: 0 for s in stores}
        for s in g.distribute(n, stores):
            per[s] += 1
        prices = [p["price"] for p in self.preview]
        lines = ["스토어: " + ", ".join(f"{k} {v}개" for k, v in per.items()),
                 f"상품명: 기본 단어 {len(g.split_words(self.v_base.get()))}개 + 추가 키워드 "
                 f"{len(g.split_words(self.kw_box.get('1.0', 'end')))}개 순서 섞기",
                 f"판매가: 평균 {sum(prices) / n:,.0f}원 ({min(prices):,}~{max(prices):,}원)",
                 f"카테고리: {self.cat_name}",
                 f"사진: 상품 {self.img_list.size()}장 · 상세 {self.det_list.size()}장",
                 f"등록 속도: {speed[0]}~{speed[1]}초 간격 · 예상 약 {est:.0f}분", "",
                 *[f"{i}. {p['name']}  {p['price']:,}원" for i, p in enumerate(self.preview[:5], 1)],
                 f"... 외 {n - 5}개" if n > 5 else ""]
        if not messagebox.askokcancel(f"{n}개 등록 시작", "\n".join(lines)):
            return
        self.remember_last()
        job = g.Job.create(self.v_title.get().strip(), self.preview, self.sale_settings(), stores,
                           list(self.img_list.get(0, "end")), list(self.det_list.get(0, "end")),
                           speed, to_int(self.v_cap.get()), self.shuffle_img.get())
        job.d["store_urls"] = {s["name"]: s.get("url", "") for s in self.settings.get("stores", [])}
        job.save()
        self.nb.select(self.tab_jobs)
        self.refresh_jobs(select=job.d["id"])
        self.run_job(job)

    # ═════════════════════ 엑셀 일괄등록 ═════════════════════

    def build_excel(self):
        pan = ttk.PanedWindow(self.tab_xl, orient="horizontal")
        pan.pack(fill="both", expand=True)
        f = ttk.Frame(pan, padding=14)
        right = ttk.Frame(pan, padding=8)
        pan.add(f, weight=2)
        pan.add(right, weight=3)
        last = self.settings.get("last", {}).get("excel", {})
        V = lambda k, d="": tk.StringVar(value=str(last.get(k, d)))

        section(f, "① 네이버 일괄등록 양식 고르기")
        ttk.Label(f, foreground="#666", wraplength=520, justify="left", text=(
            "스마트스토어센터 → 상품 일괄등록에서 받은 양식에 상품을 한 줄씩 채운 파일입니다. "
            "채운 한 줄이 상품 하나의 기준이 되고(카테고리·배송·A/S·이미지 파일명 그대로), "
            "상품명과 판매가만 바꿔 여러 줄로 늘립니다.")).pack(anchor="w")
        r = row(f)
        self.xv_tpl = V("template")
        ttk.Entry(r, textvariable=self.xv_tpl, width=48).pack(side="left")
        ttk.Button(r, text="찾기", command=self.xl_pick).pack(side="left", padx=4)
        self.xv_info = tk.StringVar()
        ttk.Label(f, textvariable=self.xv_info, foreground="#0969da").pack(anchor="w")
        self.xv_src = V("src", "rows")
        ttk.Radiobutton(f, text="양식에 채운 줄들을 그대로 늘리기", value="rows",
                        variable=self.xv_src, command=self.xl_preview).pack(anchor="w", pady=(6, 0))
        ttk.Radiobutton(f, text="② 이미지 정리에서 만든 사진으로 줄 만들기 (양식 첫 줄 × 사진 N장)",
                        value="images", variable=self.xv_src, command=self.xl_preview).pack(anchor="w")
        r = row(f)
        self.xv_ledger = V("ledger")
        ttk.Label(r, text="   SKU 장부").pack(side="left")
        ttk.Entry(r, textvariable=self.xv_ledger, width=40).pack(side="left", padx=4)
        ttk.Button(r, text="찾기", command=self.xl_pick_ledger).pack(side="left")
        r = row(f)
        self.xv_tag, self.xv_base = V("tag", "옵션###"), V("base")
        ttk.Label(r, text="   ").pack(side="left")
        field(r, "상품명 끝 단어 (###=SKU 번호)", self.xv_tag, 12)
        field(r, "기본 상품명 바꾸기 (비우면 양식 첫 줄 그대로)", self.xv_base, 30)

        section(f, "② 상품명")
        r = row(f)
        self.xv_count, self.xv_pre, self.xv_suf = V("count", "10"), V("pre"), V("suf")
        field(r, "줄(사진) 하나당 만들 개수", self.xv_count, 8)
        field(r, "앞 고정 단어", self.xv_pre, 14)
        field(r, "뒤 고정 단어", self.xv_suf, 14)
        self.xv_keep = tk.BooleanVar(value=last.get("keep_last", True))
        ttk.Checkbutton(f, text="각 줄 상품명의 마지막 단어(예: 옵션001)는 섞지 않고 맨 뒤에 두기",
                        variable=self.xv_keep).pack(anchor="w")
        ttk.Label(f, text="추가 키워드 (쉼표·줄바꿈으로 여러 개, 모든 상품에 골고루 섞어 넣음)").pack(anchor="w", pady=(6, 0))
        self.xkw = tk.Text(f, height=3, font=(FONT, 10), relief="solid", bd=1)
        self.xkw.pack(fill="x")
        self.xkw.insert("1.0", last.get("keywords", ""))
        r = row(f)
        self.xv_kmin, self.xv_kmax, self.xv_mode = V("kmin", "1"), V("kmax", "3"), V("mode", "exact")
        field(r, "키워드 최소", self.xv_kmin, 6)
        field(r, "키워드 최대", self.xv_kmax, 6)
        mf = ttk.Frame(r)
        mf.pack(side="left")
        ttk.Label(mf, text="같은 이름 기준").pack(anchor="w")
        ttk.Radiobutton(mf, text="글자 그대로", value="exact", variable=self.xv_mode).pack(side="left")
        ttk.Radiobutton(mf, text="단어 구성(순서 무시)", value="wordset", variable=self.xv_mode).pack(side="left")

        section(f, "③ 판매가")
        self.xv_pmode = V("pmode", "row")
        r = row(f)
        ttk.Radiobutton(r, text="각 줄 판매가 기준", value="row", variable=self.xv_pmode).pack(side="left")
        self.xv_down, self.xv_up = V("down", "5"), V("up", "10")
        ttk.Label(r, text="  -").pack(side="left")
        ttk.Entry(r, textvariable=self.xv_down, width=4).pack(side="left")
        ttk.Label(r, text="% ~ +").pack(side="left")
        ttk.Entry(r, textvariable=self.xv_up, width=4).pack(side="left")
        ttk.Label(r, text="% (평균은 그 줄 판매가)").pack(side="left")
        r = row(f)
        ttk.Radiobutton(r, text="모든 상품 같은 범위", value="range", variable=self.xv_pmode).pack(side="left")
        self.xv_min, self.xv_max, self.xv_avg = V("min"), V("max"), V("avg")
        for lbl, v in (("최소", self.xv_min), ("최대", self.xv_max), ("평균", self.xv_avg)):
            ttk.Label(r, text="  " + lbl).pack(side="left")
            ttk.Entry(r, textvariable=v, width=8).pack(side="left")
        r = row(f)
        self.xv_unit = V("unit", "100")
        ttk.Label(r, text="가격 단위").pack(side="left")
        ttk.Combobox(r, textvariable=self.xv_unit, values=["10", "50", "100"], width=6,
                     state="readonly").pack(side="left", padx=4)

        section(f, "④ 파일")
        self.xv_code = tk.BooleanVar(value=last.get("code", True))
        self.xv_shuf = tk.BooleanVar(value=last.get("shuffle", False))
        self.xv_used = tk.BooleanVar(value=last.get("used", True))
        ttk.Checkbutton(f, text="판매자 상품코드 자동으로 넣기 (예: SKU-01-001, 나중에 찾기 쉬움)",
                        variable=self.xv_code).pack(anchor="w")
        ttk.Checkbutton(f, text="줄마다 추가이미지 순서 섞기", variable=self.xv_shuf).pack(anchor="w")
        ttk.Checkbutton(f, text="만든 상품명은 기록해서 다음 파일에서 다시 만들지 않기",
                        variable=self.xv_used).pack(anchor="w")
        r = row(f)
        self.xv_per = V("per", "500")
        field(r, "파일 하나당 최대 상품 수 (넘으면 파일을 나눔)", self.xv_per, 8)

        top = ttk.Frame(right)
        top.pack(fill="x")
        self.xv_head = tk.StringVar(value="미리보기")
        ttk.Label(top, textvariable=self.xv_head, font=(FONT, 11, "bold")).pack(side="left")
        ttk.Button(top, text="미리보기 / 다시 섞기", command=self.xl_preview).pack(side="right")
        tv = ttk.Treeview(right, columns=("code", "name", "price"), show="headings")
        for c, t, w in (("code", "판매자 상품코드", 110), ("name", "상품명", 300), ("price", "판매가", 80)):
            tv.heading(c, text=t)
            tv.column(c, width=w, minwidth=w, stretch=c == "name", anchor="e" if c == "price" else "w")
        tv.pack(fill="both", expand=True, pady=6)
        self.xl_tv = tv
        ttk.Button(right, text="엑셀 파일 만들기", style="Big.TButton", command=self.xl_make).pack(fill="x")
        self.xl_cols, self.xl_rows, self.xl_plan = None, [], []
        if self.xv_tpl.get() and os.path.exists(self.xv_tpl.get()):
            self.root.after(100, lambda: self.xl_load(self.xv_tpl.get()))

    def xl_pick(self):
        p = filedialog.askopenfilename(filetypes=[("엑셀", "*.xlsx")])
        if p:
            self.xv_tpl.set(p)
            self.xl_load(p)

    def xl_load(self, path):
        try:
            self.xl_cols, self.xl_rows = ge.read_template(path)
        except Exception as e:
            self.xl_cols, self.xl_rows = None, []
            self.xv_info.set("")
            messagebox.showerror("양식", str(e))
            return
        infos = [ge.row_info(self.xl_cols, r) for r in self.xl_rows]
        self.xv_info.set(f"상품 {len(infos)}줄을 읽었습니다: " +
                         ", ".join(f"{i['code']}({i['price']:,}원)" for i in infos[:5]) +
                         (" …" if len(infos) > 5 else ""))
        self.xl_preview()

    def xl_pick_ledger(self):
        p = filedialog.askopenfilename(filetypes=[("SKU 장부", "*.csv")])
        if p:
            self.xv_ledger.set(p)
            self.xv_src.set("images")
            self.xl_preview()

    def xl_source_rows(self):
        """미리보기에 쓸 상품 줄: 양식 줄 그대로, 또는 양식 첫 줄 × SKU 사진."""
        if self.xv_src.get() != "images":
            return self.xl_rows
        path = self.xv_ledger.get()
        if not path or not os.path.exists(path):
            raise ValueError("SKU 장부(SKU_장부.csv)를 고르세요. '② 이미지 정리'를 하면 자동으로 채워집니다.")
        base = self.xl_rows[0]
        if self.xv_base.get().strip():
            base = {**base, "values": dict(base["values"])}
            base["values"][self.xl_cols[ge._norm(ge.COL_NAME)]] = self.xv_base.get().strip()
        return ge.rows_from_ledger(self.xl_cols, base, gi.read_ledger(path), self.xv_tag.get().strip())

    def xl_preview(self):
        if not self.xl_rows:
            return False
        try:
            src_rows = self.xl_source_rows()
        except (ValueError, OSError, KeyError) as e:
            self.xv_head.set(f"미리보기: {e}")
            self.xl_tv.delete(*self.xl_tv.get_children())
            self.xl_plan = []
            return False
        mode = self.xv_mode.get()
        pr = None
        if self.xv_pmode.get() == "range":
            pr = (to_int(self.xv_min.get()), to_int(self.xv_max.get()), to_int(self.xv_avg.get()))
            if not pr[0] or not pr[1]:
                messagebox.showwarning("판매가", "최소·최대 금액을 넣으세요.")
                return False
        try:
            self.xl_plan = ge.plan(
                self.xl_cols, src_rows, to_int(self.xv_count.get(), 10), self.xkw.get("1.0", "end"),
                self.xv_pre.get(), self.xv_suf.get(),
                (to_int(self.xv_kmin.get(), 1), to_int(self.xv_kmax.get(), 3)), mode,
                self.used.keys(mode) if self.xv_used.get() else (),
                to_int(self.xv_down.get(), 5), to_int(self.xv_up.get(), 10), to_int(self.xv_unit.get(), 100),
                pr, self.xv_keep.get() or self.xv_src.get() == "images")
        except ValueError as e:
            messagebox.showwarning("판매가", str(e))
            return False
        self.xl_tv.delete(*self.xl_tv.get_children())
        total = 0
        for p in self.xl_plan:
            for it in p["items"]:
                self.xl_tv.insert("", "end", values=(it["code"], it["name"], f"{it['price']:,}"))
                total += 1
        short = [f"{p['src'].get('sku') or p['info']['code']} {p['short']}개" for p in self.xl_plan if p["short"]]
        head = f"미리보기: 상품 {len(self.xl_plan)}줄 → 총 {total}개"
        if short:
            head += f"  (이름이 모자람: {', '.join(short)} → 추가 키워드를 늘리세요)"
        self.xv_head.set(head)
        return True

    def xl_make(self):
        if not self.xl_rows:
            messagebox.showinfo("엑셀", "먼저 ① 양식 파일을 고르세요.")
            return
        if not self.xl_preview():
            return
        total = sum(len(p["items"]) for p in self.xl_plan)
        if not total:
            messagebox.showwarning("엑셀", "만들 상품이 없습니다.")
            return
        tpl = self.xv_tpl.get()
        images = self.xv_src.get() == "images"
        img_root = os.path.dirname(self.xv_ledger.get()) if images else None
        probs = ge.check(self.xl_cols, self.xl_plan, img_root, count=to_int(self.xv_count.get(), 10))
        if probs and not messagebox.askyesno(
                f"점검에서 {len(probs)}건이 나왔습니다", "\n".join(probs[:15]) +
                ("\n…" if len(probs) > 15 else "") + "\n\n그래도 만들까요?", icon="warning"):
            return
        if images:
            return self.xl_make_batches(tpl, img_root, total)
        out = filedialog.asksaveasfilename(
            defaultextension=".xlsx", filetypes=[("엑셀", "*.xlsx")],
            initialdir=os.path.dirname(tpl),
            initialfile=os.path.splitext(os.path.basename(tpl))[0] + f"_{total}개.xlsx")
        if not out:
            return
        if os.path.abspath(out) == os.path.abspath(tpl):
            messagebox.showwarning("엑셀", "양식 파일과 다른 이름으로 저장하세요.")
            return
        try:
            files = ge.write(tpl, self.xl_cols, self.xl_plan, out, max(1, to_int(self.xv_per.get(), 500)),
                             self.xv_code.get(), self.xv_shuf.get())
        except PermissionError:
            messagebox.showerror("엑셀", "파일이 엑셀에서 열려 있습니다. 닫고 다시 누르세요.")
            return
        except Exception as e:
            messagebox.showerror("엑셀", str(e))
            return
        if self.xv_used.get():
            for p in self.xl_plan:
                for it in p["items"]:
                    self.used.add(it["name"])
        self.xl_remember()
        imgs = sorted({p["info"]["image"] for p in self.xl_plan if p["info"]["image"]})
        messagebox.showinfo("엑셀 파일을 만들었습니다", "\n".join(
            [f"상품 {total}개, 파일 {len(files)}개:"] + [os.path.basename(x) for x in files] + [
                "", "다음 순서:",
                "1. 스마트스토어센터 → 상품관리 → 상품 일괄등록",
                "2. 이미지 파일을 먼저 올리기: " + (", ".join(imgs[:5]) + (" …" if len(imgs) > 5 else "")),
                "3. 이 엑셀 파일 올리기 → 결과에서 실패한 줄 확인"]))
        if hasattr(os, "startfile"):
            os.startfile(os.path.dirname(files[0]))

    def xl_make_batches(self, tpl, img_root, total):
        """사진 묶음마다 엑셀을 하나씩, 사진 폴더 옆에 만든다."""
        try:
            files = ge.write_batches(tpl, self.xl_cols, self.xl_plan, img_root, "일괄등록",
                                     max(1, to_int(self.xv_per.get(), 500)), fill_code=self.xv_code.get(),
                                     shuffle_add_images=self.xv_shuf.get())
        except PermissionError:
            messagebox.showerror("엑셀", "파일이 엑셀에서 열려 있습니다. 닫고 다시 누르세요.")
            return
        except Exception as e:
            messagebox.showerror("엑셀", str(e))
            return
        if self.xv_used.get():
            for p in self.xl_plan:
                for it in p["items"]:
                    self.used.add(it["name"])
        self.xl_remember()
        steps = []
        for f in files:
            m = re.search(r"묶음(\d+)", os.path.basename(f))
            folder = f"묶음{m.group(1)}" if m else "묶음1"
            steps.append(f"· 사진 폴더 [{folder}] 올리기 → {os.path.basename(f)} 올리기")
        messagebox.showinfo("엑셀 파일을 만들었습니다", "\n".join(
            [f"상품 {total}개, 엑셀 {len(files)}개를 사진 폴더 옆에 만들었습니다.", "",
             "스마트스토어센터 → 상품관리 → 상품 일괄등록에서 묶음마다:", *steps]))
        if hasattr(os, "startfile"):
            os.startfile(img_root)

    def xl_remember(self):
        self.settings.setdefault("last", {})["excel"] = {
            "template": self.xv_tpl.get(), "count": self.xv_count.get(), "pre": self.xv_pre.get(),
            "suf": self.xv_suf.get(), "keep_last": self.xv_keep.get(), "keywords": self.xkw.get("1.0", "end").strip(),
            "kmin": self.xv_kmin.get(), "kmax": self.xv_kmax.get(), "mode": self.xv_mode.get(),
            "pmode": self.xv_pmode.get(), "down": self.xv_down.get(), "up": self.xv_up.get(),
            "min": self.xv_min.get(), "max": self.xv_max.get(), "avg": self.xv_avg.get(), "unit": self.xv_unit.get(),
            "code": self.xv_code.get(), "shuffle": self.xv_shuf.get(), "used": self.xv_used.get(),
            "per": self.xv_per.get(), "src": self.xv_src.get(), "ledger": self.xv_ledger.get(),
            "tag": self.xv_tag.get(), "base": self.xv_base.get()}
        g.save_settings(self.settings)

    # ═════════════════════ 등록 작업 ═════════════════════

    def build_jobs(self):
        pan = ttk.PanedWindow(self.tab_jobs, orient="horizontal")
        pan.pack(fill="both", expand=True)
        left = ttk.Frame(pan, padding=6)
        right = ttk.Frame(pan, padding=6)
        pan.add(left, weight=1)
        pan.add(right, weight=4)
        ttk.Label(left, text="작업 목록", font=(FONT, 11, "bold")).pack(anchor="w")
        self.job_lb = tk.Listbox(left, font=(FONT, 10), exportselection=False)
        self.job_lb.pack(fill="both", expand=True)
        self.job_lb.bind("<<ListboxSelect>>", lambda e: self.show_job())
        self.jobs = []

        self.v_jhead = tk.StringVar()
        ttk.Label(right, textvariable=self.v_jhead, font=(FONT, 12, "bold")).pack(anchor="w")
        self.v_jsum = tk.StringVar()
        ttk.Label(right, textvariable=self.v_jsum).pack(anchor="w")
        self.pbar = ttk.Progressbar(right, maximum=100)
        self.pbar.pack(fill="x", pady=4)
        bf = ttk.Frame(right)
        bf.pack(fill="x")
        self.btn_run = ttk.Button(bf, text="이어서 등록", command=lambda: self.cur_job() and self.run_job(self.cur_job()))
        self.btn_stop = ttk.Button(bf, text="멈춤", command=self.stop_job)
        for b in (self.btn_run, self.btn_stop,
                  ttk.Button(bf, text="실패 다시 보내기", command=self.retry_failed),
                  ttk.Button(bf, text="이 설정으로 다시 등록", command=self.reuse_job),
                  ttk.Button(bf, text="엑셀로 저장", command=lambda: self.export("xlsx")),
                  ttk.Button(bf, text="텍스트(CSV)로 저장", command=lambda: self.export("csv")),
                  ttk.Button(bf, text="기록 삭제", command=self.delete_job)):
            b.pack(side="left", padx=2)

        af = ttk.Frame(right)
        af.pack(fill="x", pady=(8, 2))
        ttk.Label(af, text="고른 상품을 한꺼번에:").pack(side="left")
        for t, fn in (("전시중으로", lambda c, n: c.set_display(n, True)),
                      ("전시중지", lambda c, n: c.set_display(n, False)),
                      ("판매중으로", lambda c, n: c.set_sale(n, True)),
                      ("판매중지", lambda c, n: c.set_sale(n, False))):
            ttk.Button(af, text=t, command=lambda t=t, fn=fn: self.bulk(t, fn)).pack(side="left", padx=2)
        ttk.Button(af, text="가격 변경", command=self.bulk_price).pack(side="left", padx=2)
        ttk.Button(af, text="삭제", command=self.bulk_delete).pack(side="left", padx=2)
        ttk.Button(af, text="상태 새로 고침", command=self.bulk_refresh).pack(side="left", padx=2)
        ttk.Button(af, text="전체 선택", command=lambda: self.item_tv.selection_set(self.item_tv.get_children())).pack(side="right")

        cols = (("no", "#", 45), ("name", "상품명", 380), ("store", "스토어", 110), ("price", "판매가", 80),
                ("status", "상태", 80), ("result", "결과", 330), ("time", "시각", 90))
        tv = ttk.Treeview(right, columns=[c[0] for c in cols], show="headings", selectmode="extended")
        for c, t, w in cols:
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor="e" if c in ("no", "price") else "w")
        for st, col in STATUS_COLOR.items():
            tv.tag_configure(st, foreground=col)
        tv.pack(fill="both", expand=True)
        tv.bind("<Double-1>", self.open_item)
        self.item_tv = tv
        ttk.Label(right, text="두 번 누르면 상품 페이지가 열립니다. '확인 필요'는 네이버 응답을 못 받은 상품이라 "
                              "스마트스토어센터에서 등록됐는지 확인하세요(같은 이름은 다시 만들지 않습니다).",
                  foreground="#666").pack(anchor="w")
        self.log_box = tk.Text(right, height=7, font=(FONT, 9), state="disabled", bg="#f6f8fa")
        self.log_box.pack(fill="x", pady=(4, 0))
        self.refresh_jobs()

    def refresh_jobs(self, select=None):
        cur = select or (self.cur_job().d["id"] if self.cur_job() else None)
        self.jobs = g.Job.load_all()
        self.job_lb.delete(0, "end")
        for j in self.jobs:
            c = j.counts()
            self.job_lb.insert("end", f"[{j.d['state']}] {j.d['title'][:22]}  {c[g.ST_OK]}/{len(j.d['items'])}")
        for i, j in enumerate(self.jobs):
            if j.d["id"] == cur:
                self.job_lb.selection_set(i)
        if not self.job_lb.curselection() and self.jobs:
            self.job_lb.selection_set(0)
        self.show_job()

    def cur_job(self):
        sel = self.job_lb.curselection() if hasattr(self, "job_lb") else ()
        return self.jobs[sel[0]] if sel and sel[0] < len(self.jobs) else None

    def show_job(self):
        j = self.cur_job()
        self.item_tv.delete(*self.item_tv.get_children())
        if not j:
            self.v_jhead.set("작업이 없습니다")
            self.v_jsum.set("")
            return
        d = j.d
        running = self.runner and self.runner.job.d["id"] == d["id"]
        self.v_jhead.set(f"{d['title']}  ·  {'등록 중' if running else d['state']}")
        self.update_counts(j)
        for it in d["items"]:
            self.item_tv.insert("", "end", iid=str(it["no"]), tags=(it["status"],),
                                values=(it["no"], it["name"], it["store"], f"{it['price']:,}",
                                        it["status"], it["result"], it["time"]))

    def update_counts(self, j):
        c, n = j.counts(), len(j.d["items"])
        done = n - c[g.ST_WAIT]
        self.v_jsum.set(f"{', '.join(j.d['stores'])} · {j.d['speed'][0]}~{j.d['speed'][1]}초 간격 · {j.d['created']}"
                        f"     {done}/{n}개 처리   등록됨 {c[g.ST_OK]} · 실패 {c[g.ST_FAIL]} · "
                        f"확인 필요 {c[g.ST_UNKNOWN]} · 대기 {c[g.ST_WAIT]}")
        self.pbar["value"] = done * 100 / n if n else 0

    def log(self, text):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def run_job(self, job):
        if self.runner:
            messagebox.showinfo("등록", "이미 등록 중인 작업이 있습니다.")
            return
        clients = g.connect_stores(self.settings)
        missing = [s for s in job.d["stores"] if s not in clients]
        if missing:
            messagebox.showwarning("등록", f"연결되지 않은 스토어: {', '.join(missing)}")
            return
        self.runner = g.Runner(job, clients, on_event=lambda k, d: self.q.put((k, d)), used=self.used)
        threading.Thread(target=self.runner.run, daemon=True).start()
        self.show_job()

    def stop_job(self):
        if self.runner:
            self.runner.stop()
            self.log("멈추는 중... (지금 보내는 상품까지 처리)")

    def retry_failed(self):
        j = self.cur_job()
        if j and not self.runner:
            n = j.retry_failed()
            if n:
                self.run_job(j)
            else:
                messagebox.showinfo("실패 다시 보내기", "실패한 상품이 없습니다.")

    def reuse_job(self):
        j = self.cur_job()
        if not j:
            return
        d = j.d
        self.apply_sale_settings(d["settings"])
        self.img_list.delete(0, "end")
        self.det_list.delete(0, "end")
        for p in d["images"]:
            self.img_list.insert("end", p)
        for p in d["details"]:
            self.det_list.insert("end", p)
        for k, v in self.store_vars.items():
            v.set(k in d["stores"])
        self.shuffle_img.set(d.get("shuffle_images", False))
        self.nb.select(self.tab_new)
        self.make_preview()

    def export(self, kind):
        j = self.cur_job()
        if not j:
            return
        path = filedialog.asksaveasfilename(defaultextension="." + kind, initialfile=f"{j.d['title'][:30]}.{kind}",
                                            filetypes=[("엑셀", "*.xlsx")] if kind == "xlsx" else [("CSV", "*.csv")])
        if path:
            try:
                (j.export_xlsx if kind == "xlsx" else j.export_csv)(path)
                self.log(f"저장했습니다: {path}")
            except Exception as e:
                messagebox.showerror("저장", str(e))

    def delete_job(self):
        j = self.cur_job()
        if j and not (self.runner and self.runner.job.d["id"] == j.d["id"]) and messagebox.askyesno(
                "기록 삭제", "프로그램 안의 작업 기록만 지웁니다. 네이버에 올라간 상품은 지워지지 않습니다."):
            j.delete_record()
            self.refresh_jobs()

    def open_item(self, _e):
        j, sel = self.cur_job(), self.item_tv.selection()
        if j and sel:
            it = j.d["items"][int(sel[0]) - 1]
            url = g.product_url(j.d, it)
            if url:
                webbrowser.open(url)

    # ── 고른 상품 한꺼번에 바꾸기
    def selected_items(self):
        j = self.cur_job()
        if not j:
            return None, []
        its = [j.d["items"][int(i) - 1] for i in self.item_tv.selection()]
        return j, [it for it in its if it.get("origin_no")]

    def bulk(self, label, fn, after=None):
        j, its = self.selected_items()
        if not its:
            messagebox.showinfo(label, "등록된 상품을 먼저 고르세요.")
            return
        clients = g.connect_stores(self.settings)

        def work():
            ok = 0
            for it in its:
                cli = clients.get(it["store"])
                try:
                    if not cli:
                        raise g.ApiError(0, "연결되지 않은 스토어")
                    r = fn(cli, it["origin_no"])
                    it["result"] = after(it, r) if after else f"{label} 완료"
                    ok += 1
                except Exception as e:
                    it["result"] = f"{label} 실패: {e}"
                j.save()
                time.sleep(0.5)  # 네이버 요청 제한 배려
            self.q.put(("bulk_done", f"{label}: {ok}/{len(its)}개 완료"))
        threading.Thread(target=work, daemon=True).start()
        self.log(f"{label} {len(its)}개 처리 중...")

    def bulk_price(self):
        s = simpledialog.askstring("가격 변경", "금액(예: 9900) 또는 % (예: +10%, -5%)", parent=self.root)
        if not s:
            return
        s = s.replace(" ", "").replace(",", "")
        unit = 10

        def newp(it):
            if s.endswith("%"):
                return max(unit, round(it["price"] * (1 + float(s[:-1]) / 100) / unit) * unit)
            return int(s)

        def fn(cli, no):
            it = next(x for x in self.cur_job().d["items"] if x["origin_no"] == no)
            p = newp(it)
            cli.set_price(no, p)
            it["price"] = p
            return p
        self.bulk("가격 변경", fn, after=lambda it, p: f"가격 바꿈 → {p:,}원")

    def bulk_delete(self):
        _, its = self.selected_items()
        if its and messagebox.askyesno("삭제", f"{len(its)}개 상품을 네이버 스마트스토어에서 영구히 지웁니다.\n"
                                               "되돌릴 수 없습니다. 계속할까요?", icon="warning"):
            def fn(cli, no):
                cli.delete_product(no)
                it = next(x for x in self.cur_job().d["items"] if x["origin_no"] == no)
                it["status"] = "삭제함"
            self.bulk("삭제", fn, after=lambda it, r: "삭제함")

    def bulk_refresh(self):
        names = {"SALE": "판매중", "SUSPENSION": "판매중지", "OUTOFSTOCK": "품절", "WAIT": "판매대기",
                 "CLOSE": "판매종료", "PROHIBITION": "판매금지"}
        self.bulk("상태 확인", lambda c, n: c.get_status(n),
                  after=lambda it, r: f"{names.get(r[0], r[0])} · {r[1]:,}원" if r[1] else str(r[0]))

    # ═════════════════════ 설정 ═════════════════════

    def build_settings(self):
        f = ttk.Frame(self.tab_set, padding=14)
        f.pack(fill="both", expand=True)
        section(f, "스토어 연결 (네이버 커머스API센터 애플리케이션)")
        cols = (("name", "스토어 이름", 160), ("cid", "애플리케이션 ID", 240), ("url", "스토어 주소", 300),
                ("state", "연결 상태", 300))
        tv = ttk.Treeview(f, columns=[c[0] for c in cols], show="headings", height=6)
        for c, t, w in cols:
            tv.heading(c, text=t)
            tv.column(c, width=w)
        tv.pack(fill="x")
        self.store_tv = tv
        r = row(f)
        self.v_sname, self.v_sid, self.v_ssec, self.v_surl = (tk.StringVar() for _ in range(4))
        field(r, "스토어 이름", self.v_sname, 16)
        field(r, "애플리케이션 ID (필수)", self.v_sid, 26)
        e = field(r, "애플리케이션 시크릿 ($2a$로 시작, 필수)", self.v_ssec, 32)
        e.configure(show="•")
        field(r, "스토어 주소 (선택, 상품 링크용)", self.v_surl, 34)
        r = row(f)
        ttk.Button(r, text="저장", command=self.add_store).pack(side="left")
        ttk.Button(r, text="고른 스토어 삭제", command=self.del_store).pack(side="left", padx=4)
        ttk.Button(r, text="연결 확인", command=self.check_stores).pack(side="left")
        ttk.Button(r, text="커머스API센터 열기",
                   command=lambda: webbrowser.open("https://apicenter.commerce.naver.com")).pack(side="left", padx=4)
        self.v_ip = tk.StringVar(value="이 PC의 공인 IP: 확인 중...")
        ttk.Label(f, textvariable=self.v_ip, foreground="#0969da", font=(FONT, 10, "bold")).pack(anchor="w", pady=4)
        ttk.Label(f, foreground="#666", wraplength=1100, justify="left", text=(
            "커머스API센터에서 애플리케이션을 만들고 'API 호출 IP'에 위 IP를 등록하세요. 이 프로그램은 중간 서버 없이 "
            "내 PC에서 바로 네이버로 요청합니다. 집·사무실 인터넷 IP가 바뀌면 다시 등록해야 합니다"
            "(바뀌면 연결 확인에서 오류가 납니다). 시크릿은 이 PC의 goguma_settings.json에만 저장되니 다른 사람에게 주지 마세요.")).pack(anchor="w")

        section(f, "무료 추천 (네이버 검색 API)")
        ttk.Label(f, foreground="#666", wraplength=1100, justify="left", text=(
            "developers.naver.com → 애플리케이션 등록 → '검색' API 선택으로 무료 키를 받습니다(하루 25,000회). "
            "검색어 상위 상품들의 카테고리와 자주 쓰는 단어로 카테고리·추가 키워드를 추천합니다.")).pack(anchor="w")
        r = row(f)
        k = self.settings.get("search_api", {})
        self.v_kid, self.v_ksec = tk.StringVar(value=k.get("id", "")), tk.StringVar(value=k.get("secret", ""))
        field(r, "Client ID", self.v_kid, 30)
        field(r, "Client Secret", self.v_ksec, 30).configure(show="•")
        ttk.Button(r, text="저장", command=self.save_keys).pack(side="left", anchor="s")
        ttk.Button(r, text="네이버 개발자센터 열기",
                   command=lambda: webbrowser.open("https://developers.naver.com/apps/#/register")).pack(side="left", anchor="s", padx=4)

        section(f, "고급")
        r = row(f)
        ttk.Button(r, text="상품 정보 템플릿 열기 (goguma_template.json)",
                   command=lambda: os.startfile(g.TEMPLATE_FILE) if hasattr(os, "startfile") else None).pack(side="left")
        ttk.Button(r, text="카테고리 목록 다시 받기", command=lambda: self.load_categories() and
                   messagebox.showinfo("카테고리", f"{len(self.categories)}개 받았습니다.")).pack(side="left", padx=4)
        ttk.Label(f, foreground="#666", text=f"지금까지 등록한 상품명 {len(self.used.names)}개 "
                                             f"(goguma_used_names.txt, 다시 쓰지 않음)").pack(anchor="w", pady=4)
        self.refresh_store_tv()
        threading.Thread(target=lambda: self.q.put(("ip", g.public_ip())), daemon=True).start()

    def refresh_store_tv(self, states=None):
        states = states or {}
        self.store_tv.delete(*self.store_tv.get_children())
        for s in self.settings.get("stores", []):
            self.store_tv.insert("", "end", iid=s["name"], values=(
                s["name"], s["client_id"], s.get("url", ""), states.get(s["name"], "확인 안 함")))
        self.refresh_store_checks()

    def add_store(self):
        name, cid, sec = self.v_sname.get().strip(), self.v_sid.get().strip(), self.v_ssec.get().strip()
        if not cid or not sec:
            messagebox.showwarning("스토어", "애플리케이션 ID와 시크릿을 넣으세요.")
            return
        name = name or f"스토어{len(self.settings.get('stores', [])) + 1}"
        stores = [s for s in self.settings.setdefault("stores", []) if s["name"] != name and s["client_id"] != cid]
        stores.append({"name": name, "client_id": cid, "client_secret": sec, "url": self.v_surl.get().strip()})
        self.settings["stores"] = stores
        g.save_settings(self.settings)
        for v in (self.v_sname, self.v_sid, self.v_ssec, self.v_surl):
            v.set("")
        self.refresh_store_tv()
        self.check_stores()

    def del_store(self):
        sel = self.store_tv.selection()
        if sel and messagebox.askyesno("스토어 삭제", f"{', '.join(sel)} 연결을 지울까요?"):
            self.settings["stores"] = [s for s in self.settings.get("stores", []) if s["name"] not in sel]
            g.save_settings(self.settings)
            self.refresh_store_tv()

    def check_stores(self):
        clients = g.connect_stores(self.settings)

        def work():
            states = {}
            for n, c in clients.items():
                try:
                    c.check()
                    states[n] = "● 연결됨"
                except Exception as e:
                    states[n] = f"✕ {e}"
            self.q.put(("stores", states))
        threading.Thread(target=work, daemon=True).start()

    def save_keys(self):
        self.settings["search_api"] = {"id": self.v_kid.get().strip(), "secret": self.v_ksec.get().strip()}
        g.save_settings(self.settings)
        messagebox.showinfo("설정", "저장했습니다.")

    # ═════════════════════ 공통 ═════════════════════

    def poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "call":
                    data()
                elif kind == "log":
                    self.log(data)
                elif kind == "progress":
                    self.show_job_if_running()
                elif kind == "done":
                    self.runner = None
                    self.log(f"작업 끝: 등록됨 {data[g.ST_OK]} · 실패 {data[g.ST_FAIL]} · "
                             f"확인 필요 {data[g.ST_UNKNOWN]} · 대기 {data[g.ST_WAIT]}")
                    self.used = g.UsedNames()
                    self.refresh_jobs()
                    self.make_preview()
                elif kind == "bulk_done":
                    self.log(data)
                    self.show_job()
                elif kind == "suggest":
                    self.on_suggest(*data)
                elif kind == "stores":
                    self.refresh_store_tv(data)
                elif kind == "ip":
                    self.v_ip.set(f"이 PC의 공인 IP: {data or '확인 실패'}  ← 커머스API센터 'API 호출 IP'에 등록")
                elif kind == "error":
                    messagebox.showerror("오류", data)
        except queue.Empty:
            pass
        self.root.after(200, self.poll)

    def show_job_if_running(self):
        j = self.cur_job()
        if self.runner and j and j.d["id"] == self.runner.job.d["id"]:
            j.d = self.runner.job.d
            for it in j.d["items"]:
                iid = str(it["no"])
                if self.item_tv.exists(iid):
                    self.item_tv.item(iid, tags=(it["status"],), values=(
                        it["no"], it["name"], it["store"], f"{it['price']:,}", it["status"], it["result"], it["time"]))
            self.update_counts(j)

    def on_close(self):
        if self.runner and not messagebox.askyesno("종료", "등록 중입니다. 멈추고 닫을까요? 다음에 '이어서 등록'할 수 있습니다."):
            return
        if self.runner:
            self.runner.stop()
        try:
            self.remember_last()
            self.xl_remember()
            self.src_remember()
            self.img_remember()
        except Exception:
            pass
        self.root.destroy()



def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
