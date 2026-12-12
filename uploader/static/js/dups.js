/* 중복 골라내기: 이미 넣은 원본 중 대표 썸네일이 같거나 상품명이 같은 묶음 → 하나만 남기고 나머지 정리 */
"use strict";

const DUP_KIND = {
  img: { label: "대표 썸네일 같음", short: "썸네일 같음", dot: "var(--info)", tip: "대표 썸네일 주소가 같은 원본 (https·?type= 같은 꼬리·대소문자는 무시) — 같은 상품을 다른 판매자가 고쳐 올린 것" },
  name: { label: "상품명 같음", short: "상품명 같음", dot: "var(--warn)", tip: "업스타 기준상품명이 같은 원본 (앞뒤·여러 칸 띄어쓰기, 영문 대소문자는 무시)" },
};

App.page("dups", {
  async mount(el, params) {
    this.kind = params.kind === "name" ? "name" : "img";
    this.hidden = params.hidden === "1";
    this.page = 0;
    this.size = Math.min(100, App.pageSize("dups", 20));
    this.sel = new Set();
    this.keeps = {};
    this.groups = [];
    el.innerHTML = `<div class="page dp-page">
      <header class="page-head"><h1>중복 골라내기</h1>
        <div class="head-actions"><a class="btn" href="#inventory">원본 상품으로</a></div></header>
      <p class="muted small" style="margin:0">이미 넣은 원본 중 <b>같은 상품이 여럿</b>인 묶음입니다. 묶음마다 <b>남길 것</b> 하나를 고르고(추천: 판매 이력·잠금 → 네이버에 더 많이 올라간 것 → 먼저 넣은 것)
        <b>[나머지 정리]</b>를 누르면 나머지는 휴지통으로 갑니다. 판매 이력·잠금이 있는 원본은 남길 것이 아니어도 지우지 않습니다. 같은 상품이 아니면 <b>[중복 아님]</b>.</p>
      <div class="dp-tiles" id="dp-tiles"></div>
      <div class="dp-tabs" id="dp-tabs"></div>
      <div class="listbar" id="dp-bar"></div>
      <div id="dp-list" class="dp-list"><p class="muted">불러오는 중…</p></div>
      <div class="card"><div class="pg-foot"><div class="pg" id="dp-pager"></div></div></div>
    </div>`;
    $("#dp-tiles").addEventListener("click", (e) => {
      const t = e.target.closest("[data-kind]");
      if (t) this.setKind(t.dataset.kind, false);
    });
    $("#dp-tabs").addEventListener("click", (e) => {
      const t = e.target.closest("[data-kind]");
      if (t) this.setKind(t.dataset.kind, t.dataset.hidden === "1");
    });
    $("#dp-list").addEventListener("click", (e) => this.onClick(e));
    $("#dp-list").addEventListener("change", (e) => {
      const r = e.target.closest("input[data-keep]");
      if (r) { this.keeps[r.dataset.keep] = +r.value; this.paintGroup(r.dataset.keep); }
      const c = e.target.closest("input[data-gsel]");
      if (c) { c.checked ? this.sel.add(c.dataset.gsel) : this.sel.delete(c.dataset.gsel); c.closest(".dp-group").classList.toggle("sel", c.checked); this.renderBar(); }
    });
    await Promise.all([this.loadSummary(), this.load()]);
  },

  setKind(kind, hidden) {
    this.kind = kind === "name" ? "name" : "img";
    this.hidden = !!hidden;
    this.page = 0; this.sel.clear(); this.keeps = {};
    history.replaceState(null, "", `#dups?kind=${this.kind}${this.hidden ? "&hidden=1" : ""}`);
    this.renderTabs();
    this.load();
  },

  async loadSummary() {
    let s;
    try { s = await App.api("/api/dups/summary"); } catch (e) { return App.toast(e.message, true); }
    this.sum = s;
    const k = s.kinds;
    const tile = (key, nm, n, sub, col, click) => `<button class="it-tile dp-tile ${click && this.kind === key && !this.hidden ? "on" : ""} ${click ? "" : "static"}" ${click ? `data-kind="${key}"` : ""} style="--c:${col}">
      <span class="t1"><span class="nm">${nm}</span></span><span class="t1"><span class="num">${num(n)}</span></span><span class="sub">${sub}</span></button>`;
    $("#dp-tiles").innerHTML =
      tile("img", "썸네일 같은 묶음", k.img.groups, `원본 <b>${num(k.img.sources)}</b>개 · 정리하면 <b>${num(k.img.remove)}</b>개 줄어듦`, DUP_KIND.img.dot, true)
      + tile("name", "상품명 같은 묶음", k.name.groups, `원본 <b>${num(k.name.sources)}</b>개 · 정리하면 <b>${num(k.name.remove)}</b>개 줄어듦`, DUP_KIND.name.dot, true)
      + tile("", "정리하면 줄어드는 원본", s.remove, `두 가지 다 추천대로 · 전체 원본 ${num(s.total_sources)}개 중${s.locked ? ` · 판매 이력·잠금이라 남김 <b>${num(s.locked)}</b>` : ""}`, "var(--err)", false)
      + tile("", "상품 한도에서 비는 자리", s.freed, "정리할 원본의 판매 중 복사본 (네이버에서 내림)", "var(--ok)", false);
    fitNums($("#dp-tiles"));
    this.renderTabs();
  },

  renderTabs() {
    const k = this.sum?.kinds || { img: {}, name: {} };
    const tab = (kind, hidden, label, n) => `<button class="chip ${this.kind === kind && this.hidden === hidden ? "on" : ""}" data-kind="${kind}" data-hidden="${hidden ? 1 : 0}" title="${esc(hidden ? "'중복 아님'으로 표시해 목록에서 뺀 묶음 — 다시 중복으로 되돌릴 수 있음" : DUP_KIND[kind].tip)}">
      ${label} <b>${num(n || 0)}</b></button>`;
    $("#dp-tabs").innerHTML = tab("img", false, "대표 썸네일 같음", k.img.groups) + tab("name", false, "상품명 같음", k.name.groups)
      + `<span class="dp-tabs-sep"></span>` + tab("img", true, "중복 아님 (썸네일)", k.img.hidden) + tab("name", true, "중복 아님 (상품명)", k.name.hidden);
  },

  async load() {
    const qs = new URLSearchParams({ kind: this.kind, page: this.page, size: this.size, hidden: this.hidden ? 1 : 0 });
    let r;
    try { r = await App.api(`/api/dups/groups?${qs}`); } catch (e) { return App.toast(e.message, true); }
    this.groups = r.groups; this.total = r.total;
    if (!r.groups.length && this.page > 0) { this.page = 0; return this.load(); }
    const empty = this.hidden ? "'중복 아님'으로 표시한 묶음이 없습니다."
      : `${DUP_KIND[this.kind].label} 묶음이 없습니다. 정리할 중복이 없어요.`;
    $("#dp-list").innerHTML = r.groups.length ? r.groups.map((g, i) => this.groupHtml(g, this.page * this.size + i + 1)).join("")
      : `<div class="card pad"><p class="muted" style="margin:0">${empty}</p></div>`;
    this.renderBar();
    App.pagerBar($("#dp-pager"), { page: this.page, size: this.size, total: this.total, unit: "묶음",
      onPage: (p) => { this.page = p; this.load(); }, onSize: (s) => { this.size = Math.min(100, s); App.savePageSize("dups", this.size); this.page = 0; this.load(); } });
    const sz = $("#dp-pager select");   // 묶음은 원본 여럿이라 한 쪽에 적게
    if (sz) sz.innerHTML = [10, 20, 50, 100].map((x) => `<option value="${x}" ${x === this.size ? "selected" : ""}>${x}</option>`).join("");
  },

  keepOf(g) { return g.members.some((m) => m.id === this.keeps[g.key]) ? this.keeps[g.key] : g.suggest; },

  groupHtml(g, no) {
    const keep = this.keepOf(g);
    const on = this.sel.has(g.key);
    const first = g.members[0] || {};
    const what = g.kind === "img"
      ? `<span class="dp-what" title="${esc(first.thumb || "")}">${esc((first.thumb || "").replace(/^https?:\/\//, "").split("?")[0])}</span>`
      : `<span class="dp-what" title="${esc(first.name || "")}">${esc(first.name || "")}</span>`;
    const more = g.n - g.members.length;   // 아주 큰 묶음: 화면엔 앞쪽만, 정리는 묶음 전체
    const rm = g.members.filter((m) => m.id !== keep && !m.locked && !m.sold).length + (more > 0 ? more : 0);
    return `<section class="card dp-group ${on ? "sel" : ""}" data-key="${esc(g.key)}">
      <header class="dp-gh">
        ${this.hidden ? "" : `<label class="dp-gsel" title="여러 묶음을 한 번에 정리하려면 고르기"><input type="checkbox" data-gsel="${esc(g.key)}" ${on ? "checked" : ""} aria-label="묶음 고르기"></label>`}
        <span class="dp-no">묶음 ${num(no)}</span>
        <span class="ktag dp-k-${g.kind}">${DUP_KIND[g.kind].short}</span>
        <span class="dp-cnt">원본 <b>${num(g.n)}</b>개</span>
        ${what}
        <span class="dp-acts">${this.hidden
          ? `<span class="muted small">${g.ignored_at ? `${ymd(g.ignored_at)}에 '중복 아님'으로 표시` : ""}</span><button class="btn sm" data-unignore="${esc(g.key)}">다시 중복으로</button>`
          : `<button class="btn sm" data-ignore="${esc(g.key)}" title="같은 상품이 아님 — 이 묶음을 목록에서 뺌 (새 원본이 이 묶음에 끼면 다시 보임)">중복 아님</button>
             <button class="btn sm danger" data-clean="${esc(g.key)}" ${rm ? "" : "disabled"} title="${rm ? "남길 것 하나만 두고 나머지 원본을 휴지통으로" : "정리할 원본이 없음 (나머지가 판매 이력·잠금)"}">나머지 정리${rm && more <= 0 ? ` (${num(rm)}개)` : ""}</button>`}</span>
      </header>
      <div class="dp-members">${g.members.map((m) => this.memberHtml(g, m, keep)).join("")}</div>
      ${more > 0 ? `<p class="muted small dp-more">이 묶음은 원본이 많아 ${num(g.members.length)}개만 보입니다 (추천 + 먼저 넣은 순). 정리하면 안 보이는 ${num(more)}개도 함께 정리합니다 — 판매 이력·잠금이 있는 원본은 그대로.</p>` : ""}
    </section>`;
  },

  memberHtml(g, m, keep) {
    const isKeep = m.id === keep, prot = m.locked || m.sold > 0;
    const act = m.copies.filter((c) => c.kind !== "del"), gone = m.copies.filter((c) => c.kind === "del");
    const cells = act.map((c) => `<span class="cs ${c.kind}" title="${esc(c.store)} · ${KIND[c.kind].tip} · ${esc(statusLabel(c.status, c.op))} · ${c.round}회차${c.locked ? ` · 잠금 ${esc(c.lock_note || "")}` : ""}"><b>${esc(c.code)}</b>${KIND[c.kind].slot}</span>`);
    const state = isKeep ? `<span class="dp-state keep">남길 것${m.id === g.suggest ? " · 추천" : ""}</span>`
      : prot ? `<span class="dp-state prot" title="판매 이력·잠금이 있는 원본은 정리하지 않습니다">그대로 둠 (판매 이력·잠금)</span>`
        : `<span class="dp-state rm">정리할 것</span>`;
    return `<div class="dp-m ${isKeep ? "keep" : prot ? "prot" : "rm"}" data-sid="${m.id}">
      <label class="dp-pick">${this.hidden ? "" : `<input type="radio" name="keep-${esc(g.key)}" value="${m.id}" data-keep="${esc(g.key)}" ${isKeep ? "checked" : ""}>`}${state}</label>
      <div class="dp-body">${img(m.thumb, "thumb dp-thumb zoomable")}
        <div class="dp-info">
          <button class="link-btn dp-name" data-src="${m.id}" title="${esc(m.name)}">${esc(m.name)}</button>
          <div class="p-sub"><span>원본 #${m.id}</span><span>기준 가격 <b>${num(m.price)}원</b></span><span>옵션 ${num(m.option_count)}</span>
            ${m.adopted ? '<span class="flag adopted" title="판매 중 상품 연결로 들어옴">연결함</span>' : ""}${m.valid ? "" : '<span class="flag bad">오류</span>'}</div>
          ${m.src_tags.length ? `<div class="dp-tags">${srcTagChips(m.src_tags)}</div>` : ""}
        </div></div>
      <div class="dp-imp small" title="넣은 방법·파일·때">${impLine(m.imp)}</div>
      <div class="dp-copies">${cells.length ? `<div class="cslots">${cells.join("")}</div>` : `<span class="muted small">${gone.length ? "올라가 있는 복사본 없음" : "복사본 없음 (원본만)"}</span>`}
        ${gone.length ? `<div class="delnote">내림 ${gone.length} · <s>${gone.map((c) => esc(c.code)).join(" ")}</s></div>` : ""}</div>
      <div class="dp-flags">${m.sold ? `<span class="flag sold" title="판매 이력이 있는 복사본이 있음">판매 이력 ${num(m.sold)}개</span>` : ""}
        ${m.locked ? `<span class="flag lock" title="${esc(m.lock_note || "잠금")}">잠금${m.lock_note ? " · " + esc(m.lock_note) : ""}</span>` : ""}
        ${m.live ? `<span class="flag dp-live">네이버 ${num(m.live)}곳</span>` : ""}</div>
    </div>`;
  },

  paintGroup(key) {
    const g = this.groups.find((x) => x.key === key);
    const sec = $$("#dp-list .dp-group").find((s) => s.dataset.key === key);
    if (!g || !sec) return;
    const no = sec.querySelector(".dp-no").textContent.replace(/[^\d]/g, "");
    const box = document.createElement("div");
    box.innerHTML = this.groupHtml(g, +no);
    sec.replaceWith(box.firstElementChild);
  },

  async onClick(e) {
    const s = e.target.closest("[data-src]");
    if (s) return App.pages.inventory.openSource(+s.dataset.src);
    const ig = e.target.closest("[data-ignore]"), un = e.target.closest("[data-unignore]");
    if (ig || un) {
      const key = (ig || un).dataset.ignore || un.dataset.unignore;
      try {
        await App.api("/api/dups/ignore", { json: { kind: this.kind, key, on: !!ig } });
        App.toast(ig ? "'중복 아님'으로 표시했습니다 — 목록에서 뺌 ('중복 아님' 탭에서 되돌릴 수 있음)" : "다시 중복 목록에 넣었습니다");
        this.sel.delete(key);
        this.loadSummary(); this.load();
      } catch (err) { App.toast(err.message, true); }
      return;
    }
    const cl = e.target.closest("[data-clean]");
    if (cl) {
      const g = this.groups.find((x) => x.key === cl.dataset.clean);
      if (g) this.clean({ keys: [g.key], keeps: { [g.key]: this.keepOf(g) } }, "이 묶음");
    }
  },

  renderBar() {
    const el = $("#dp-bar");
    if (this.hidden) { el.innerHTML = `<p class="muted small" style="margin:0">'중복 아님'으로 표시한 묶음입니다. 묶음에 새 원본이 끼면 저절로 다시 중복 목록에 나옵니다.</p>`; return; }
    const n = this.sel.size;
    const pageAll = this.groups.length > 0 && this.groups.every((g) => this.sel.has(g.key));
    el.innerHTML = `<div class="lb-row">
      <div class="lb-left">
        <label class="lb-check"><input type="checkbox" id="dp-page" ${pageAll ? "checked" : ""} ${this.groups.length ? "" : "disabled"}>이 쪽 묶음 전체</label>
        ${n ? `<span class="lb-count">묶음 ${num(n)}개 선택됨<button id="dp-clear" title="선택 해제" aria-label="선택 해제">✕</button></span>` : '<span class="lb-none">고른 묶음이 없습니다</span>'}
      </div>
      <div class="lb-right">
        <button class="btn sm danger" id="dp-sel-clean" ${n ? "" : "disabled"}>고른 묶음 정리${n ? ` (${num(n)})` : ""}</button>
        <button class="btn sm outline danger" id="dp-all-clean" ${this.total ? "" : "disabled"} title="이 목록의 모든 묶음을 추천(또는 고른) 남길 것대로 정리">${DUP_KIND[this.kind].short} 묶음 모두 정리 (${num(this.total || 0)})</button>
      </div></div>`;
    $("#dp-page").addEventListener("change", (e) => {
      this.groups.forEach((g) => (e.target.checked ? this.sel.add(g.key) : this.sel.delete(g.key)));
      $$("#dp-list input[data-gsel]").forEach((c) => { c.checked = this.sel.has(c.dataset.gsel); c.closest(".dp-group").classList.toggle("sel", c.checked); });
      this.renderBar();
    });
    $("#dp-clear")?.addEventListener("click", () => { this.sel.clear(); $$("#dp-list input[data-gsel]").forEach((c) => { c.checked = false; c.closest(".dp-group").classList.remove("sel"); }); this.renderBar(); });
    $("#dp-sel-clean").addEventListener("click", () => this.clean({ keys: [...this.sel], keeps: { ...this.keeps } }, `고른 묶음 ${num(n)}개`));
    $("#dp-all-clean").addEventListener("click", () => this.clean({ all: true, keeps: { ...this.keeps } }, `${DUP_KIND[this.kind].label} 묶음 모두 (${num(this.total)}개)`));
  },

  /* 정리: 미리 셈 → 확인(판매 중 복사본이 있으면 세 가지 중 고름) → 정리 */
  async clean(target, what) {
    const body = { kind: this.kind, ...target };
    let p;
    try { p = await App.api("/api/dups/preview", { json: body }); } catch (e) { return App.toast(e.message, true); }
    if (!p.sources) return App.toast(p.locked ? `정리할 원본이 없습니다 — 남길 것 말고는 판매 이력·잠금이 있는 원본 ${num(p.locked)}개뿐 (그대로 둠)` : "정리할 원본이 없습니다.", true);
    let mode = "drop";
    const ok = App.confirmDanger({
      title: `중복 정리 · ${what}`,
      body: `<p style="word-break:keep-all">묶음 <b>${num(p.groups)}개</b>에서 <b>남길 것 하나씩</b>만 두고 나머지를 <b>휴지통</b>으로 옮깁니다.</p>
        <div class="dp-sum">
          <div><span>휴지통으로 갈 원본</span><b>${num(p.sources)}개</b></div>
          <div><span>함께 휴지통으로 갈 복사본 (안 올린·내린 것)</span><b>${num(p.copies)}건</b></div>
          <div><span>네이버에서 판매 중인 복사본</span><b>${num(p.drop)}건</b>${p.drop ? `<em>원본 ${num(p.drop_sources)}개</em>` : ""}</div>
          <div><span>판매 이력·잠금이라 그대로 두는 원본</span><b>${num(p.locked)}개</b></div>
        </div>
        ${p.drop ? `<div class="notice warn" style="margin:8px 0 6px">판매 중인 복사본 <b>${num(p.drop)}건</b>을 어떻게 할까요?</div>
        <div class="del-mode">
          <label class="check"><input type="radio" name="dp-mode" value="drop" checked><span><b>네이버에서 내리고 같이 정리</b> <span class="muted small">(추천)</span>
            <span class="muted small" style="display:block">판매 중 ${num(p.drop)}건을 네이버에서 내린 뒤 원본도 휴지통으로 — 상품 한도에서 <b>${num(p.drop)}자리</b>가 빕니다 (시간당 한도 멈춤·판매 이력 확인 그대로)</span></span></label>
          <label class="check"><input type="radio" name="dp-mode" value="skip"><span><b>판매 중인 것은 그대로 두고, 그 원본도 남기기</b>
            <span class="muted small" style="display:block">네이버에 올라가 있지 않은 원본만 휴지통으로 (판매 중 복사본이 있는 원본 ${num(p.drop_sources)}개는 그대로)</span></span></label>
          <label class="check del-keep"><input type="radio" name="dp-mode" value="keep"><span><b>네이버 상품은 그대로 두고 업스타에서만 빼기</b>
            <span class="muted small" style="display:block">판매 중인 복사본도 내리지 않고 이 프로그램에서만 휴지통으로 (네이버에는 계속 남아 한도를 차지)</span></span></label>
        </div>` : '<p class="muted small">네이버에서 판매 중인 복사본은 없습니다.</p>'}
        <p class="muted small">휴지통에서 되살릴 수 있습니다 (네이버에서 내린 상품은 다시 올려야 함). 남길 것으로 고른 원본은 어느 묶음에서도 지우지 않습니다.</p>`,
      ok: `원본 ${num(p.sources)}개 정리`,
    });
    $$("input[name=dp-mode]").forEach((x) => x.addEventListener("change", () => { mode = x.value; }));
    if (!(await ok)) return;
    try {
      const r = await App.api("/api/dups/clean", { json: { ...body, mode } });
      App.toast(`중복 정리: 원본 ${num(r.trashed)}개 휴지통으로`
        + (r.dropping ? ` · 판매 중 ${num(r.dropping)}건 ${r.started ? "내리는 중 (다 내리면 원본도 휴지통으로)" : "내리기 대기"}` : "")
        + (r.skipped_live ? ` · 판매 중이라 남긴 원본 ${num(r.skipped_live)}개` : "")
        + (r.kept_sold ? ` · 판매 이력·잠금이라 남긴 원본 ${num(r.kept_sold)}개` : "")
        + (r.error ? ` · ${r.error}` : ""), !!r.error);
      if (r.started) App.renderSideRun?.();
      this.sel.clear(); this.keeps = {};
      App.refreshState();
      this.loadSummary(); this.load();
    } catch (e) { App.toast(e.message, true); }
  },
});
