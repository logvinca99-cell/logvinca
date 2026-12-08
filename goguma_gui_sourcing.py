"""조작 창의 '① 소싱(1688 검색)'과 '② 이미지 정리' 탭.

App(goguma_gui.py)이 이 클래스를 함께 물려받아 쓴다. 오래 걸리는 일은 스레드에서 하고,
화면 바꾸기는 self.q에 ("call", 함수)를 넣어 화면 스레드에서 한다.
"""

import os
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from PIL import ImageDraw, ImageTk

import goguma as g
import goguma_images as gi
import goguma_source as gs

FONT = "맑은 고딕"


def _section(parent, text):
    ttk.Label(parent, text=text, font=(FONT, 11, "bold")).pack(anchor="w", pady=(12, 4))


def _row(parent):
    f = ttk.Frame(parent)
    f.pack(fill="x", pady=2)
    return f


def _num(v, default=0, cast=int):
    try:
        return cast(str(v).replace(",", "").strip() or default)
    except ValueError:
        return default


def open_path(path):
    if hasattr(os, "startfile"):
        os.startfile(path)


class SourcingTabs:
    # ═════════════════════ ① 소싱 ═════════════════════

    def build_source(self, tab):
        last = self.settings.get("last", {}).get("source", {})
        try:
            self.kdict = gs.load_dict()
        except (OSError, ValueError) as e:
            self.kdict = {"품목": {}, "규격": [], "접미어": [], "색상": []}
            messagebox.showerror("키워드 사전", f"goguma_keywords.json을 읽지 못했습니다: {e}")
        pan = ttk.PanedWindow(tab, orient="horizontal")
        pan.pack(fill="both", expand=True)
        f = ttk.Frame(pan, padding=14)
        right = ttk.Frame(pan, padding=8)
        pan.add(f, weight=3)
        pan.add(right, weight=2)

        _section(f, "품목 고르기 (여러 개 가능)")
        r = _row(f)
        self.sv_group = tk.StringVar(value=last.get("group") or next(iter(self.kdict["품목"]), ""))
        cb = ttk.Combobox(r, textvariable=self.sv_group, values=list(self.kdict["품목"]), state="readonly", width=18)
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.src_fill_items())
        ttk.Button(r, text="사전 파일 열기", command=lambda: open_path(os.path.abspath(gs.KEYWORDS_FILE))).pack(side="left", padx=6)
        ttk.Button(r, text="사전 다시 읽기", command=self.src_reload).pack(side="left")
        self.item_lb = tk.Listbox(f, height=8, selectmode="multiple", exportselection=False, font=(FONT, 10))
        self.item_lb.pack(fill="x", pady=4)

        _section(f, "규격 (쉼표로 여러 개, 비워도 됨)")
        self.sv_spec = tk.StringVar(value=last.get("spec", ""))
        ttk.Entry(f, textvariable=self.sv_spec, width=50).pack(anchor="w")
        ttk.Label(f, foreground="#666", text="예: " + ", ".join(self.kdict["규격"][:8])).pack(anchor="w")

        _section(f, "접미어 (검색 효율을 올리는 말)")
        self.suf_vars = {}
        chosen = set(last.get("suffix", ["色卡", "一件代发"]))
        grid = ttk.Frame(f)
        grid.pack(fill="x")
        for i, (zh, ko, *desc) in enumerate(self.kdict["접미어"]):
            v = tk.BooleanVar(value=zh in chosen)
            self.suf_vars[zh] = v
            ttk.Checkbutton(grid, text=f"{zh}  {ko}", variable=v).grid(row=i // 3, column=i % 3, sticky="w", padx=(0, 18))
        r = _row(f)
        self.sv_maxsuf = tk.StringVar(value=str(last.get("maxsuf", 2)))
        ttk.Label(r, text="검색어 하나에 접미어 최대").pack(side="left")
        ttk.Spinbox(r, from_=1, to=3, width=3, textvariable=self.sv_maxsuf).pack(side="left", padx=4)
        ttk.Label(r, text="개").pack(side="left")

        _section(f, "또는 한국어로 바로 적기")
        r = _row(f)
        self.sv_ko = tk.StringVar()
        e = ttk.Entry(r, textvariable=self.sv_ko, width=40)
        e.pack(side="left")
        e.bind("<Return>", lambda ev: self.src_add_ko())
        ttk.Button(r, text="중국어로 바꿔 추가", command=self.src_add_ko).pack(side="left", padx=4)
        ttk.Label(f, foreground="#666", text="예: 시드비즈 11호 컬러차트 낱개 벌크 → 米珠 11号 色卡 散装").pack(anchor="w")
        ttk.Button(f, text="▼ 검색어 만들기", style="Big.TButton", command=self.src_make).pack(anchor="w", pady=10)

        # 오른쪽: 검색어 목록과 탭 열기
        ttk.Label(right, text="검색어 (한 줄에 하나, 직접 고쳐도 됨)", font=(FONT, 11, "bold")).pack(anchor="w")
        self.q_box = tk.Text(right, height=14, font=(FONT, 11), relief="solid", bd=1)
        self.q_box.pack(fill="both", expand=True, pady=4)
        self.q_box.insert("1.0", "\n".join(last.get("queries", [])))
        r = _row(right)
        self.sv_site = tk.StringVar(value=last.get("site", "1688"))
        ttk.Radiobutton(r, text="1688", value="1688", variable=self.sv_site).pack(side="left")
        ttk.Radiobutton(r, text="타오바오", value="taobao", variable=self.sv_site).pack(side="left")
        r = _row(right)
        self.sv_per, self.sv_gap, self.sv_rgap = (tk.StringVar(value=str(last.get(k, d)))
                                                  for k, d in (("per", 5), ("gap", 2), ("rgap", 20)))
        for lbl, v in (("한 번에", self.sv_per), ("개씩, 탭 간격", self.sv_gap), ("초, 묶음 사이", self.sv_rgap)):
            ttk.Label(r, text=lbl).pack(side="left")
            ttk.Entry(r, textvariable=v, width=4).pack(side="left", padx=2)
        ttk.Label(r, text="초").pack(side="left")
        r = _row(right)
        ttk.Button(r, text="검색 탭 열기", style="Big.TButton", command=self.src_open).pack(side="left", fill="x", expand=True)
        ttk.Button(r, text="멈춤", command=lambda: self.tab_stop.set()).pack(side="left", padx=4)
        self.sv_status = tk.StringVar(value="탭이 열리면 Fatkun의 '모든 탭 다운로드'로 한 번에 저장하세요. "
                                            "상품마다 폴더를 따로 받아 두면 SKU 장부에 원본 폴더가 남습니다.")
        ttk.Label(right, textvariable=self.sv_status, foreground="#0969da", wraplength=460, justify="left").pack(anchor="w", pady=4)
        ttk.Separator(right).pack(fill="x", pady=8)
        ttk.Label(right, foreground="#666", wraplength=460, justify="left", text=(
            "같은 검색어에서 스마트스토어용 한국어 상품명도 만들 수 있습니다. 접미어(컬러차트·드롭쉬핑 등)는 "
            "검색용이라 상품명에 넣지 않습니다.")).pack(anchor="w")
        ttk.Button(right, text="③ 엑셀 탭에 한국어 상품명·키워드 보내기", command=self.src_to_excel).pack(fill="x", pady=4)
        self.tab_stop = threading.Event()
        self.src_fill_items(last.get("items", []))

    def src_reload(self):
        try:
            self.kdict = gs.load_dict()
        except (OSError, ValueError) as e:
            messagebox.showerror("키워드 사전", str(e))
            return
        self.src_fill_items()
        messagebox.showinfo("키워드 사전", "사전을 다시 읽었습니다. 접미어 목록은 프로그램을 다시 켜면 바뀝니다.")

    def src_fill_items(self, select=()):
        self.item_lb.delete(0, "end")
        self._items = self.kdict["품목"].get(self.sv_group.get(), [])
        for i, (zh, ko, *_) in enumerate(self._items):
            self.item_lb.insert("end", f"{zh}    {ko}")
            if zh in select:
                self.item_lb.selection_set(i)

    def src_queries(self):
        return [q.strip() for q in self.q_box.get("1.0", "end").splitlines() if q.strip()]

    def src_add_ko(self):
        t = self.sv_ko.get().strip()
        if t:
            q = gs.ko_to_zh(t, self.kdict)
            qs = self.src_queries()
            if q not in qs:
                self.q_box.insert("end", ("\n" if qs else "") + q)
            self.sv_ko.set("")

    def src_make(self):
        items = [self._items[i][0] for i in self.item_lb.curselection()]
        specs = [x.strip() for x in self.sv_spec.get().replace("，", ",").split(",") if x.strip()]
        sufs = [zh for zh, v in self.suf_vars.items() if v.get()]
        if not items:
            messagebox.showinfo("검색어", "품목을 하나 이상 고르세요.")
            return
        new = gs.combine(items, specs, sufs, max(1, _num(self.sv_maxsuf.get(), 2)))
        old = self.src_queries()
        add = [q for q in new if q not in old]
        if len(old) + len(add) > 60 and not messagebox.askyesno("검색어", f"검색어가 {len(old) + len(add)}개입니다. 계속할까요?"):
            return
        self.q_box.delete("1.0", "end")
        self.q_box.insert("1.0", "\n".join(old + add))
        self.sv_status.set(f"검색어 {len(add)}개를 더했습니다(모두 {len(old) + len(add)}개).")

    def src_open(self):
        qs = self.src_queries()
        if not qs:
            messagebox.showinfo("검색 탭", "검색어를 먼저 만드세요.")
            return
        self.src_remember()
        make = gs.url_1688 if self.sv_site.get() == "1688" else gs.url_taobao
        urls = [make(q) for q in qs]
        self.tab_stop.clear()
        per, gap, rgap = max(1, _num(self.sv_per.get(), 5)), _num(self.sv_gap.get(), 2, float), _num(self.sv_rgap.get(), 20, float)

        def work():
            n = gs.open_tabs(urls, per, gap, rgap, self.tab_stop, on_open=lambda i, u: self.q.put(
                ("call", lambda: self.sv_status.set(f"탭 {i}/{len(urls)}개 열었습니다: {qs[i - 1]}"))))
            self.q.put(("call", lambda: self.sv_status.set(
                f"탭 {n}개를 열었습니다. Fatkun '모든 탭 다운로드'로 저장한 뒤 ② 이미지 정리로 가세요.")))
        threading.Thread(target=work, daemon=True).start()

    def src_to_excel(self):
        base, extra = gs.suggest_names(self.src_queries(), self.kdict)
        if not base:
            messagebox.showinfo("상품명", "사전에 있는 품목이 들어간 검색어가 없습니다.")
            return
        self.xv_base.set(base)
        cur = g.split_words(self.xkw.get("1.0", "end"))
        add = [w for w in extra if w not in cur]
        if add:
            self.xkw.insert("end", (", " if cur else "") + ", ".join(add))
        self.src_remember()
        messagebox.showinfo("③ 엑셀 탭에 보냈습니다", f"기본 상품명: {base}\n추가 키워드: {', '.join(add) or '-'}\n\n"
                                                    "사진으로 줄을 만들 때 이 기본 상품명이 쓰입니다. 꼭 확인하세요.")

    def src_remember(self):
        self.settings.setdefault("last", {})["source"] = {
            "group": self.sv_group.get(), "items": [self._items[i][0] for i in self.item_lb.curselection()],
            "spec": self.sv_spec.get(), "suffix": [zh for zh, v in self.suf_vars.items() if v.get()],
            "maxsuf": self.sv_maxsuf.get(), "queries": self.src_queries(), "site": self.sv_site.get(),
            "per": self.sv_per.get(), "gap": self.sv_gap.get(), "rgap": self.sv_rgap.get()}
        g.save_settings(self.settings)

    # ═════════════════════ ② 이미지 정리 ═════════════════════

    def build_images(self, tab):
        last = self.settings.get("last", {}).get("images", {})
        V = lambda k, d="": tk.StringVar(value=str(last.get(k, d)))
        pan = ttk.PanedWindow(tab, orient="horizontal")
        pan.pack(fill="both", expand=True)
        f = ttk.Frame(pan, padding=14)
        right = ttk.Frame(pan, padding=8)
        pan.add(f, weight=3)
        pan.add(right, weight=3)

        _section(f, "1. 받은 사진 폴더 (Fatkun 저장 폴더, 하위 폴더까지 읽음)")
        r = _row(f)
        self.iv_src = V("src")
        ttk.Entry(r, textvariable=self.iv_src, width=50).pack(side="left")
        ttk.Button(r, text="찾기", command=self.img_pick_src).pack(side="left", padx=4)
        ttk.Button(r, text="다시 읽기", command=self.img_scan).pack(side="left")
        cols = (("name", "사진", 300), ("dir", "폴더", 140), ("cell", "칸", 70))
        tv = ttk.Treeview(f, columns=[c[0] for c in cols], show="headings", height=10, selectmode="extended")
        for c, t, w in cols:
            tv.heading(c, text=t)
            tv.column(c, width=w, stretch=c == "name")
        tv.pack(fill="both", expand=True, pady=4)
        tv.bind("<<TreeviewSelect>>", lambda e: self.img_show())
        self.img_tv = tv
        self.iv_info = tk.StringVar()
        ttk.Label(f, textvariable=self.iv_info, foreground="#0969da").pack(anchor="w")

        _section(f, "2. 컬러차트 자르기 (色卡 사진을 골라서)")
        r = _row(f)
        self.iv_rows, self.iv_cols = V("rows", "5"), V("cols", "8")
        self.iv_inset, self.iv_bottom = V("inset", "8"), V("bottom", "0")
        for lbl, v in (("세로", self.iv_rows), ("× 가로", self.iv_cols), ("칸  테두리 자르기", self.iv_inset),
                       ("%  칸 아래 글자 자르기", self.iv_bottom)):
            ttk.Label(r, text=lbl).pack(side="left")
            sp = ttk.Spinbox(r, from_=0, to=50, width=4, textvariable=v, command=self.img_show)
            sp.pack(side="left", padx=2)
            sp.bind("<KeyRelease>", lambda e: self.img_show())
        ttk.Label(r, text="%").pack(side="left")
        r = _row(f)
        ttk.Button(r, text="고른 사진을 칸으로 자르기", command=self.img_crop).pack(side="left")
        ttk.Button(r, text="자른 것 되돌리기", command=self.img_uncrop).pack(side="left", padx=4)
        ttk.Label(f, foreground="#666", text="오른쪽 미리보기의 빨간 선이 칸과 맞을 때까지 세로·가로 칸 수를 맞추세요. "
                                             "잘라낸 칸이 원래 컬러차트 대신 SKU가 됩니다.").pack(anchor="w")

        _section(f, "3. SKU 이름으로 정리")
        r = _row(f)
        self.iv_prefix, self.iv_start, self.iv_min = V("prefix", "SKU"), V("start", "1"), V("min", "300")
        self.iv_batch = V("batch", "500")
        for lbl, v, w in (("이름 앞글자", self.iv_prefix, 8), ("시작 번호", self.iv_start, 5),
                          ("작은 사진 빼기 (짧은 변 px)", self.iv_min, 5), ("묶음당 사진", self.iv_batch, 5)):
            ttk.Label(r, text=lbl).pack(side="left")
            ttk.Entry(r, textvariable=v, width=w).pack(side="left", padx=(2, 10))
        self.iv_dedupe = tk.BooleanVar(value=last.get("dedupe", True))
        self.iv_square = tk.BooleanVar(value=last.get("square", True))
        self.iv_up = tk.BooleanVar(value=last.get("up", True))
        ttk.Checkbutton(f, text="똑같은 사진은 한 장만 남기기 (크기만 다른 것도)", variable=self.iv_dedupe).pack(anchor="w")
        ttk.Checkbutton(f, text="정사각형으로 맞추기 (남는 곳은 흰색)", variable=self.iv_square).pack(anchor="w")
        ttk.Checkbutton(f, text="500px보다 작은 사진은 500px까지 키우기 (네이버 대표이미지 권장 크기)",
                        variable=self.iv_up).pack(anchor="w")
        r = _row(f)
        self.iv_out = V("out")
        ttk.Label(r, text="저장할 폴더 (비우면 받은 폴더 옆에 새로)").pack(side="left")
        ttk.Entry(r, textvariable=self.iv_out, width=34).pack(side="left", padx=4)
        ttk.Button(r, text="찾기", command=lambda: self.iv_out.set(filedialog.askdirectory() or self.iv_out.get())).pack(side="left")
        r = _row(f)
        ttk.Button(r, text="정리 시작", style="Big.TButton", command=self.img_prepare).pack(side="left")
        self.img_pbar = ttk.Progressbar(r, maximum=100, length=300)
        self.img_pbar.pack(side="left", padx=8)

        ttk.Label(right, text="미리보기", font=(FONT, 11, "bold")).pack(anchor="w")
        self.img_canvas = tk.Label(right, bg="#eee")
        self.img_canvas.pack(fill="both", expand=True, pady=4)
        self.iv_result = tk.StringVar()
        ttk.Label(right, textvariable=self.iv_result, wraplength=460, justify="left").pack(anchor="w")
        self.img_files, self.img_cells, self.img_crops_of = [], {}, {}
        if self.iv_src.get() and os.path.isdir(self.iv_src.get()):
            self.root.after(200, self.img_scan)

    def img_pick_src(self):
        p = filedialog.askdirectory()
        if p:
            self.iv_src.set(p)
            self.img_cells, self.img_crops_of = {}, {}
            self.img_scan()

    def img_scan(self):
        src = self.iv_src.get()
        if not os.path.isdir(src):
            return
        files = [p for p in gi.list_images(src) if os.sep + "_잘라낸칸" + os.sep not in p]
        # 잘라 둔 컬러차트는 원본 대신 칸들을 넣음
        out = []
        for p in files:
            out += [c for c, _ in self.img_crops_of[p]] if p in self.img_crops_of else [p]
        self.img_files = out
        self.img_tv.delete(*self.img_tv.get_children())
        for i, p in enumerate(out):
            self.img_tv.insert("", "end", iid=str(i), values=(
                os.path.basename(p), os.path.basename(os.path.dirname(p)), self.img_cells.get(p, "")))
        folders = len({os.path.dirname(p) for p in out})
        self.iv_info.set(f"사진 {len(out)}장 · 폴더 {folders}개" +
                         (f" · 컬러차트 {len(self.img_crops_of)}장을 칸으로 자름" if self.img_crops_of else ""))

    def img_selected(self):
        return [self.img_files[int(i)] for i in self.img_tv.selection()]

    def img_show(self):
        sel = self.img_selected()
        if not sel:
            return
        try:
            im = gi.open_rgb(sel[0])
        except Exception:
            return
        rows, cols = max(1, _num(self.iv_rows.get(), 1)), max(1, _num(self.iv_cols.get(), 1))
        side = self.img_canvas.winfo_width() - 10
        im.thumbnail((side, side) if side > 100 else (460, 460))
        if sel[0] not in self.img_cells:  # 원본 사진이면 자를 칸을 빨간 선으로
            d = ImageDraw.Draw(im)
            w, h = im.size
            inset, bottom = _num(self.iv_inset.get(), 0) / 100, _num(self.iv_bottom.get(), 0) / 100
            for r in range(rows):
                for c in range(cols):
                    x0, y0, cw, ch = c * w / cols, r * h / rows, w / cols, h / rows
                    d.rectangle((x0 + cw * inset, y0 + ch * inset, x0 + cw * (1 - inset),
                                 y0 + ch * (1 - inset - bottom)), outline="red")
        self._img_photo = ImageTk.PhotoImage(im)
        self.img_canvas.configure(image=self._img_photo)

    def img_crop(self):
        sel = [p for p in self.img_selected() if p not in self.img_cells]
        if not sel:
            messagebox.showinfo("컬러차트", "왼쪽 목록에서 컬러차트 사진을 고르세요.")
            return
        rows, cols = max(1, _num(self.iv_rows.get(), 5)), max(1, _num(self.iv_cols.get(), 8))
        inset, bottom = _num(self.iv_inset.get(), 8) / 100, _num(self.iv_bottom.get(), 0) / 100
        tmp = os.path.join(self.iv_src.get(), "_잘라낸칸")
        n = 0
        for p in sel:
            cells = gi.crop_grid(p, rows, cols, inset, bottom, os.path.join(tmp, os.path.basename(os.path.dirname(p))))
            self.img_crops_of[p] = cells
            for c, k in cells:
                self.img_cells[c] = k
            n += len(cells)
        self.img_scan()
        messagebox.showinfo("컬러차트", f"사진 {len(sel)}장을 칸 {n}개로 잘랐습니다. 목록에서 칸 사진을 눌러 확인하세요.")

    def img_uncrop(self):
        self.img_crops_of, self.img_cells = {}, {}
        self.img_scan()

    def img_prepare(self):
        if not self.img_files:
            messagebox.showinfo("이미지 정리", "1. 받은 사진 폴더를 먼저 고르세요.")
            return
        src = self.iv_src.get().rstrip("/\\")
        out = self.iv_out.get().strip() or f"{src}_업로드용_{datetime.now():%m%d-%H%M}"
        if os.path.isdir(out) and os.listdir(out) and not messagebox.askyesno(
                "이미지 정리", f"{out}\n폴더에 이미 파일이 있습니다. 같은 이름은 덮어씁니다. 계속할까요?"):
            return
        self.img_remember()
        files, cells = list(self.img_files), dict(self.img_cells)
        opts = dict(prefix=self.iv_prefix.get().strip() or "SKU", start=max(1, _num(self.iv_start.get(), 1)),
                    min_side=_num(self.iv_min.get(), 300), upscale_to=500 if self.iv_up.get() else 0,
                    square=self.iv_square.get(), dedupe=self.iv_dedupe.get(),
                    batch=max(1, _num(self.iv_batch.get(), 500)), cells=cells)

        def prog(i, n):
            if i % 10 == 0 or i == n:
                self.q.put(("call", lambda: self.img_pbar.configure(value=i * 100 / n)))

        def work():
            try:
                rows, skipped = gi.prepare(files, out, on_progress=prog, **opts)
            except Exception as e:
                msg = str(e)  # e는 except 블록이 끝나면 사라지므로 미리 글자로
                self.q.put(("call", lambda: messagebox.showerror("이미지 정리", msg)))
                return
            self.q.put(("call", lambda: self.img_done(out, rows, skipped)))
        threading.Thread(target=work, daemon=True).start()

    def img_done(self, out, rows, skipped):
        batches = max((r["묶음"] for r in rows), default=0)
        reasons = {}
        for _, why in skipped:
            k = why.split(":")[0].split(" ")[0] + " 사진" if not why.startswith("열 수") else "열 수 없음"
            reasons[k] = reasons.get(k, 0) + 1
        msg = (f"SKU {len(rows)}개 ({rows[0]['SKU']} ~ {rows[-1]['SKU']}), 묶음 폴더 {batches}개\n" if rows else "남은 사진이 없습니다.\n")
        if skipped:
            msg += "뺀 사진: " + ", ".join(f"{k} {v}장" for k, v in reasons.items()) + "\n"
        msg += f"저장: {out}\nSKU 장부: {gi.LEDGER}"
        self.iv_result.set(msg)
        if rows:
            ledger = os.path.join(out, gi.LEDGER)
            self.xv_ledger.set(ledger)
            self.xv_src.set("images")
            if self.xl_rows:
                self.xl_preview()
            if messagebox.askyesno("이미지 정리 끝", msg + "\n\n③ 엑셀 만들기 탭으로 갈까요?"):
                self.nb.select(self.tab_xl)
            open_path(out)

    def img_remember(self):
        self.settings.setdefault("last", {})["images"] = {
            "src": self.iv_src.get(), "rows": self.iv_rows.get(), "cols": self.iv_cols.get(),
            "inset": self.iv_inset.get(), "bottom": self.iv_bottom.get(), "prefix": self.iv_prefix.get(),
            "start": self.iv_start.get(), "min": self.iv_min.get(), "batch": self.iv_batch.get(),
            "dedupe": self.iv_dedupe.get(), "square": self.iv_square.get(), "up": self.iv_up.get(),
            "out": self.iv_out.get()}
        g.save_settings(self.settings)
