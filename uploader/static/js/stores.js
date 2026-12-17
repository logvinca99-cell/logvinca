/* 스토어 설정: 사업자별로 스토어 카드 3개씩 (상품 한도·남은 자리·자리 계산·메모·작업), 추가·수정, 연결 확인, 템플릿 */
"use strict";

const ADDR_TYPE = { RELEASE: "출고지", REFUND_OR_EXCHANGE: "반품·교환지", GENERAL: "일반" };
/* 위 거르기 칩: 전체 · 새로 올리기 불가 · 자리 거의 참 · 한도 안 정함 · 연결 확인 전 · 실패 있음 */
const ST_FILTERS = [
  ["all", "전체", "", () => true],
  ["over", "새로 올리기 불가", "#334155", (s) => capState(s).k === "over"],
  ["near", "자리 거의 참", "#2b3442", (s) => capState(s).k === "near"],
  ["none", "한도 안 정함", "#7a8591", (s) => !s.cap_set],
  ["nocheck", "연결 확인 전", "#b26a00", (s) => !s.naver_count_at],
  ["fail", "실패 있음", "#d23a3a", (s) => s.n_fail > 0],
];
/* 네이버 판매 상태 이름 (판매자센터에 보이는 이름) — 한도에 안 들어가는 것은 카드 아래 줄에 0보다 클 때만 */
const NV_STATE_KO = { SALE: "판매중", WAIT: "판매대기", OUTOFSTOCK: "품절", SUSPENSION: "판매중지", PROHIBITION: "판매금지", UNADMISSION: "승인대기",
  REJECTION: "승인거부", CLOSE: "판매종료", DELETE: "삭제", UNKNOWN: "상태 모름" };
const nvKo = (k) => NV_STATE_KO[k] || NAVER_STATUS[k] || k;
/* 뒤에서 도는 작업을 시작하고 끝날 때까지 기다림 (오른쪽 아래 진행 현황에 보임, 끝 알림은 창이 대신) → 결과 (실패면 오류) */
async function bgTask(start) {
  const r = await start;
  App.taskSeen[r.task] = "running";
  (App._rnQuiet ||= new Set()).add(r.task);
  const done = new Promise((res, rej) => {
    const h = (t) => {
      if (t.id !== r.task) return;
      App.off("task-done", h); App._rnQuiet.delete(r.task);
      if (t.status === "done") res(t.result); else rej(new Error(t.error || (t.status === "stopped" ? "중단됨" : "실패")));
    };
    App.on("task-done", h);
  });
  App.refreshState();
  return done;
}
const CAP_KEY = () => `<span class="capkey">상품 한도 색: ${[...CAP_LEVELS, CAP_NONE].map(([v, c, t]) =>
  `<i style="background:${c};color:${t}">${v ? num(v) : "안 정함"}</i>`).join("")}</span>`;

App.page("stores", {
  async mount(el, params = {}) {
    this._focus = +params.store_id || null;
    try { this.closed = new Set(JSON.parse(localStorage.getItem("biz-closed") || "[]")); } catch (e) { this.closed = new Set(); }
    try { this.filter = localStorage.getItem("st-filter") || "all"; } catch (e) { this.filter = "all"; }
    try { this.overClosed = !!localStorage.getItem("st-over-closed"); } catch (e) { this.overClosed = false; }
    if (this._focus) this.filter = "all";
    el.innerHTML = `<div class="page st-page">
      <header class="page-head"><h1>스토어 설정</h1>
        <div class="head-actions">
          <button class="btn st-totop" id="s-totop" hidden title="맨 위로 (스토어 한눈에 보기)">▲ 맨 위로</button>
          <button class="btn" id="s-test-all">모두 연결 확인</button>
          <button class="btn" id="s-bulk">여러 개 한 번에 추가</button>
          <button class="btn" id="s-biz-add">사업자 추가</button>
          <button class="btn primary" id="s-add">＋ 스토어 추가</button>
        </div></header>
      <div class="st-top"><div class="st-chips" id="s-chips" role="toolbar" aria-label="스토어 거르기"></div>
        <span class="st-legend"><span><i class="lg-o"></i>해외</span><span><i class="lg-d"></i>국내</span></span></div>
      <section class="st-over" id="s-over" aria-label="스토어 한눈에 보기 (이름을 누르면 그 스토어로)"></section>
      <div class="st-statekey">남은 자리 표시: <span class="stbadge ok">남은 77%</span> 여유 · <span class="stbadge near">⚠ 거의 참 · 남은 6%</span> 10% 미만 ·
        <span class="stbadge over">한도보다 n개 많음 · 새로 올리기 불가</span> 올라간 상품은 그대로 유지</div>
      <div id="s-groups" class="st-groups"></div>
    </div>`;
    $("#s-add").addEventListener("click", () => this.edit({ capacity: 10000, enabled: 1 }));
    // 맨 위로: 내려가면 위 막대에 보임 (카드 버튼을 가리지 않게 떠 있는 버튼 대신 위 막대 안)
    $("#s-totop").addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
    this._onScroll = () => { const b = $("#s-totop"); if (b) b.hidden = window.scrollY < 300; };
    window.addEventListener("scroll", this._onScroll, { passive: true });
    $("#s-over").addEventListener("click", (e) => {
      const it = e.target.closest("[data-goto]");
      if (it) return this.goto(+it.dataset.goto);
      if (e.target.closest("[data-over-toggle]")) {
        this.overClosed = !this.overClosed;
        try { localStorage.setItem("st-over-closed", this.overClosed ? "1" : ""); } catch (e2) { /* 무시 */ }
        this.renderOverview();
      }
    });
    $("#s-biz-add").addEventListener("click", () => this.editBiz({}));
    $("#s-bulk").addEventListener("click", () => this.bulk());
    $("#s-test-all").addEventListener("click", (e) => this.testAll(e.currentTarget));
    /* 연결 확인 등 뒤에서 도는 작업이 끝나면 카드를 새로 (진행은 오른쪽 아래) */
    this._onDone = (t) => { if (/^storetest_/.test(t.kind || "")) this.afterTest(t); };
    App.on("task-done", this._onDone);
    $("#s-chips").addEventListener("click", (e) => {
      const b = e.target.closest("[data-f]");
      if (!b) return;
      this.filter = b.dataset.f;
      try { localStorage.setItem("st-filter", this.filter); } catch (e2) { /* 무시 */ }
      this.render();
    });
    const box = $("#s-groups");
    box.addEventListener("click", (e) => this.onClick(e));
    this.bindDrag(box);
    this._docClick = (e) => { if (!e.target.closest(".capop, [data-act=cap]")) this.closeCap(); };
    this._docKey = (e) => { if (e.key === "Escape") this.closeCap(); };
    document.addEventListener("click", this._docClick);
    document.addEventListener("keydown", this._docKey);
    await this.load();
    if (this._focus) {   // 복사본 화면 [스토어 설정 ↗]에서 왔으면 그 스토어 카드로
      const c = $(`.sc[data-store="${this._focus}"]`);
      if (c) { c.classList.add("focus"); c.scrollIntoView({ block: "center" }); }
    }
  },
  unmount() {
    App.off("task-done", this._onDone);
    document.removeEventListener("click", this._docClick);
    document.removeEventListener("keydown", this._docKey);
    window.removeEventListener("scroll", this._onScroll);
  },

  saveClosed() { try { localStorage.setItem("biz-closed", JSON.stringify([...this.closed])); } catch (e) { /* 무시 */ } },

  async load() {
    const [stores, biz] = await Promise.all([App.loadStores(), App.api("/api/businesses")]);
    this.rows = stores;
    this.biz = biz;
    this.groups = [...biz.map((b) => ({ ...b, stores: stores.filter((s) => s.business_id === b.id) })),
      { id: "none", name: "사업자 없음", none: true, stores: stores.filter((s) => !s.business_id || !biz.some((b) => b.id === s.business_id)) }]
      .filter((g) => !g.none || g.stores.length);
    this.render();
  },

  render() {
    const all = this.rows;
    if (!ST_FILTERS.some(([k]) => k === this.filter)) this.filter = "all";
    const test = ST_FILTERS.find(([k]) => k === this.filter)[3];
    $("#s-chips").innerHTML = ST_FILTERS.map(([k, l, c, f]) => `<button type="button" class="st-chip ${this.filter === k ? "on" : ""}" data-f="${k}" aria-pressed="${this.filter === k}">
      ${c ? `<i style="background:${c}"></i>` : ""}${l} <b>${num(all.filter(f).length)}</b></button>`).join("");
    const filtered = this.filter !== "all";
    const groups = filtered ? this.groups.map((g) => ({ ...g, shown: g.stores.filter(test) })).filter((g) => g.shown.length) : this.groups.map((g) => ({ ...g, shown: g.stores }));
    $("#s-groups").innerHTML = groups.length ? groups.map((g) => {
      const open = filtered || !this.closed.has(String(g.id));
      return `<section class="st-biz ${open ? "open" : ""}" data-biz="${g.id}" ${g.none ? "" : `data-drag="biz"`}>
        <div class="st-grp">
          ${g.none ? `<span class="grip off"></span>` : `<span class="grip" title="꾹 눌러 끌면 사업자 순서를 바꿉니다">⠿</span>`}
          <button type="button" class="st-grp-name" data-toggle="${g.id}" aria-expanded="${open}" title="누르면 접고 펼칩니다"><span class="caret">${open ? "▾" : "▸"}</span><h2>${esc(g.name)}</h2></button>
          ${g.reg_no ? `<span class="muted small">${esc(g.reg_no)}</span>` : ""}
          <span class="st-cnt ${g.stores.length >= 3 ? "full" : ""}">스토어 ${g.stores.length}${g.none ? "" : " / 3"}</span>
          ${CAP_KEY()}
          ${g.none ? "" : `<span class="st-grp-acts">${g.stores.length < 3 ? `<button class="btn sm" data-badd="${g.id}">+ 스토어</button>` : ""}<button class="btn sm" data-bedit="${g.id}">사업자 수정</button></span>`}
        </div>
        ${open ? `<div class="st-grid" data-drop="${g.id}">${g.shown.map((s) => this.cardHtml(s)).join("")
          || `<div class="st-empty">스토어를 여기로 끌어 오거나 '+ 스토어'를 누르세요.</div>`}</div>` : ""}
      </section>`;
    }).join("") : filtered ? `<div class="st-empty">이 조건에 맞는 스토어가 없습니다.</div>`
      : `<div class="st-empty">아직 사업자·스토어가 없습니다. <b>사업자 추가</b>로 사업자를 만들고 그 안에 스토어를 추가하세요.</div>`;
    $$("#s-groups textarea[data-memo]").forEach((ta) => this.bindMemo(ta, $(`[data-memo-st="${ta.dataset.memo}"]`)));
    this.renderOverview();
  },

  /* 맨 위 한눈에 보기: 사업자별 모든 스토어 (거르기와 상관없이 전부) — 코드·이름·네이버 판매 중 수. 누르면 그 카드로 */
  renderOverview() {
    const box = $("#s-over");
    if (!box) return;
    const checked = this.rows.filter((s) => s.naver_count_at);
    const total = checked.reduce((a, s) => a + (s.cnt?.sale || 0), 0);
    const head = `<div class="ov-head"><b>스토어 한눈에 보기</b><span class="muted">숫자 = 네이버 <b>판매 중</b> (마지막 연결 확인 ± 그 뒤 올리고 지운 수) · 이름을 누르면 그 스토어로</span>
      <span class="ov-total">전체 판매 중 <b>${num(total)}</b>${checked.length < this.rows.length ? ` <span class="muted">(연결 확인한 ${num(checked.length)}곳 / ${num(this.rows.length)}곳)</span>` : ""}</span>
      <button type="button" class="lk" data-over-toggle aria-expanded="${!this.overClosed}">${this.overClosed ? "펼치기 ▾" : "접기 ▴"}</button></div>`;
    if (this.overClosed || !this.rows.length) { box.innerHTML = head; return; }
    box.innerHTML = head + `<div class="ov-grid">${this.groups.filter((g) => g.stores.length).map((g) => `<div class="ov-b"><div class="ov-bn" title="${esc(g.name)}">${esc(g.name)}</div>
      ${g.stores.map((s) => {
        const reg = s.ship_region === "overseas" ? "r-o" : s.ship_region === "domestic" ? "r-d" : "r-n";
        const st = capState(s).k;
        return `<button type="button" class="ov-it ${reg} ${s.enabled ? "" : "off"}" data-goto="${s.id}" title="${esc(s.name)} — 누르면 이 스토어 카드로${st === "over" ? " · 한도보다 많음 (새로 올리기 불가)" : ""}">
          <span class="code">${esc(s.code)}</span><span class="nm">${esc(s.name)}</span>${st === "over" ? '<i class="ov-full" title="한도보다 많음 · 새로 올리기 불가">●</i>' : ""}
          ${s.naver_count_at ? `<b class="n">${num(s.cnt?.sale || 0)}</b>` : '<span class="n pre">확인 전</span>'}</button>`;
      }).join("")}</div>`).join("")}</div>`;
  },

  /* 그 스토어 카드로 부드럽게 이동 (거르기·접힌 사업자는 풀고, 위 막대에 가리지 않게) + 잠깐 반짝 */
  goto(id) {
    let c = $(`.sc[data-store="${id}"]`);
    if (!c) {
      const s = this.rows.find((x) => x.id === id);
      const g = this.groups.find((x) => x.stores.includes(s));
      if (g) { this.closed.delete(String(g.id)); this.saveClosed(); }
      if (s && !ST_FILTERS.find(([k]) => k === this.filter)[3](s)) {
        this.filter = "all";
        try { localStorage.setItem("st-filter", "all"); } catch (e) { /* 무시 */ }
      }
      this.render();
      c = $(`.sc[data-store="${id}"]`);
    }
    if (!c) return;
    const head = $(".page-head");
    const want = () => {   // 카드 위가 붙은 위 막대 바로 아래에 오는 스크롤 위치 (휴대폰은 막대가 붙으면 얇아져 높이가 바뀜)
      let hh = 0;
      if (head) {
        const was = head.classList.contains("stuck");
        head.classList.add("stuck");
        hh = head.getBoundingClientRect().height;
        if (!was) head.classList.remove("stuck");
      }
      return Math.max(0, c.getBoundingClientRect().top + window.scrollY - hh - 12);
    };
    window.scrollTo({ top: want(), behavior: "smooth" });
    // 다 내려간 뒤 막대 높이가 바뀌었으면 한 번 더 맞춤
    clearTimeout(this._gotoFix);
    this._gotoFix = setTimeout(() => { const t = want(); if (Math.abs(t - window.scrollY) > 4) window.scrollTo({ top: t, behavior: "smooth" }); }, 900);
    $$(".sc.flash").forEach((x) => x.classList.remove("flash"));
    void c.offsetWidth;   // 다시 누르면 다시 반짝
    c.classList.add("flash");
    clearTimeout(this._flashT);
    this._flashT = setTimeout(() => c.classList.remove("flash"), 2600);
  },

  /* 메모: 적는 대로 저장 (칸 높이 고정 · 안에서 스크롤) */
  bindMemo(ta, st) {
    const id = +ta.dataset.memo;
    autoSaveMemo(ta, st, async (text) => {
      const r = await App.api(`/api/stores/${id}/memo`, { json: { memo: text } });
      const s = this.rows.find((x) => x.id === id);
      if (s) { s.memo = text; s.memo_at = r.memo_at; }
      const row = $(`#s-groups textarea[data-memo="${id}"]`);
      if (row && row !== ta) { row.value = text; const rs = $(`#s-groups [data-memo-st="${id}"]`); if (rs) rs.textContent = `${when(r.memo_at)} 저장됨`; }
      return { at: r.memo_at };
    }, null);
  },

  cardHtml(s) {
    const reg = s.ship_region === "overseas" ? "r-o" : s.ship_region === "domestic" ? "r-d" : "r-n";
    const qu = s.quota_until && s.quota_until * 1000 > Date.now();
    const home = storeHome(s.store_url);
    const busy = this.testing(s.id);
    return `<article class="sc ${reg} ${s.enabled ? "" : "off"}" data-store="${s.id}" data-drag="store">
      <header class="sc-head"><span class="grip" title="꾹 눌러 끌면 순서를 바꾸거나 다른 사업자로 옮깁니다">⠿</span><span class="code">${esc(s.code)}</span>
        <b class="nm" title="${esc(s.name)}">${esc(s.name)}</b>${s.enabled ? "" : '<span class="flag">사용 안 함</span>'}${s.auto_paused ? '<span class="flag pause" title="이 스토어 자동 작업 멈춤 — 업스타가 이 스토어로는 아무것도 보내지 않음 (남은 건은 대기)">⏸ 멈춤</span>' : ""}${s.has_keys ? "" : '<span class="flag warn">키 없음</span>'}
        <span class="rp" title="지금 이 스토어 출고 형태 (표시만, 누른 것을 다시 누르면 지움)">${Object.entries(REGION).map(([k, l]) =>
          `<button type="button" class="${s.ship_region === k ? `on-${k[0]}` : ""}" data-act="region" data-v="${k}" data-id="${s.id}" aria-pressed="${s.ship_region === k}">${l}</button>`).join("")}</span></header>
      ${this.capHtml(s)}
      <div class="sc-line">${busy ? '<span class="chk busy" title="진행은 오른쪽 아래">⟳ 연결 확인 중…</span>'
        : s.conn_err ? `<span class="chk err" title="${esc(s.conn_err)}${s.conn_err_at ? ` · ${esc(stamp(s.conn_err_at))}` : ""}">⚠ 연결 확인 실패: ${esc(s.conn_err)}</span>`
        : s.cnt?.old_check ? '<span class="chk warn" title="예전 방식으로 센 수라 판매중지 등이 판매 중에 섞였을 수 있음">⚠ 예전 연결 확인 — 다시 눌러 주세요</span>'
        : s.naver_count_at ? `<span class="chk ok" title="마지막 연결 확인 (네이버 상품 수를 센 때)">${when(s.naver_count_at)} 연결 확인</span>` : '<span class="chk warn" title="연결 확인을 누르면 네이버 상품 수를 세서 자리를 맞춥니다">⚠ 연결 확인 전</span>'}
        ${s.n_fail ? `<a class="failchip" href="#listings?store_id=${s.id}&status=fail" title="이 스토어 실패한 복사본 보기">실패 ${num(s.n_fail)} ›</a>` : ""}</div>
      <div class="sc-line"><span class="meta"><span class="nw">판매 이력 <b>${num(s.n_sold)}</b></span> · <span class="nw">잠금 <b>${num(s.n_locked)}</b></span> · <span class="nw">내림 <b>${num(s.n_deleted)}</b></span></span>
        <button type="button" class="lk sc-api ${qu ? "quota" : ""}" data-act="apiuse" data-id="${s.id}" title="네이버 API 이번 시간대 요청 수 — 누르면 시간대별${qu ? ` · 한도 걸림, ${hhmm(s.quota_until)} 이후${s.nvq?.limited ? " (자동으로 다시 안 함)" : " 자동으로 이어서"}` : ""}">${qu ? "API 한도 걸림" : `API ${num(s.api?.total || 0)}번`} ›</button></div>
      ${this.nvHtml(s)}
      <section class="sc-memo"><div class="t"><span class="lbl">메모</span><span class="st" data-memo-st="${s.id}">${s.memo_at ? `${when(s.memo_at)} 저장됨` : ""}</span>
          <button type="button" class="lk" data-act="memo" data-id="${s.id}">크게 보기 ⤢</button></div>
        <textarea data-memo="${s.id}" aria-label="${esc(s.name)} 메모" placeholder="메모 (나만 봄 · 적는 대로 저장)">${esc(s.memo || "")}</textarea></section>
      <div class="sc-acts"><div class="r4"><button class="btn sm" data-act="edit" data-id="${s.id}">수정</button>
          <button class="btn sm" data-act="tpl" data-id="${s.id}">템플릿</button>
          <button class="btn sm" data-act="test" data-id="${s.id}" title="네이버에 연결해 상품 수를 다시 셈 (몇십 초~몇 분 · 진행은 오른쪽 아래)" ${busy ? "disabled" : ""}>${busy ? "확인 중…" : "연결 확인"}</button>
          <button class="btn sm" data-act="refresh" data-id="${s.id}" ${s.n_live ? "" : "disabled"}>최신화</button></div>
        <div class="r3"><a class="btn sm sub" href="#listings?store_id=${s.id}" title="이 스토어 복사본 화면 (상품 작업)">복사본</a>
          ${home ? `<a class="btn sm sub" href="${esc(home)}" target="_blank" rel="noopener" title="${esc(home)}">스토어 ↗</a>`
            : `<span class="btn sm sub disabled" title="스토어 '수정'에서 스토어 주소를 넣으면 생깁니다 (연결 확인 때 자동으로 채워지기도 함)">스토어 ↗</span>`}${sellerLink(s, SELLER_CENTER, "판매자센터 ↗", "btn sm sub")}</div></div>
    </article>`;
  },

  /* 네이버 한도·자동 작업 멈춤 줄: [자동 작업 멈춤] 토글 · 토큰 규격 점검, 그 아래 네이버 한도 머리글·앱 제한 경고 (있을 때만) */
  nvHtml(s) {
    const q = s.nvq || {}, last = q.last;
    const recent = last && Date.now() / 1000 - last.at < 2 * 86400;
    const warn = q.limited
      ? `<div class="sc-nvw err" role="alert"><b>⚠ 네이버가 이 앱을 ${esc(this.perText(last))}로 제한 중</b> — 토큰 발급 규격 제한일 가능성
          <span class="muted">(업스타 요청은 표준 규격으로 보냄 · 같은 앱 키를 쓰는 다른 프로그램·서버 확인)</span><br>
          <span class="nvw-h" title="${esc(JSON.stringify(last?.headers || {}))}${last?.at ? ` · ${stamp(last.at)}` : ""}">${esc(nvLimitText({ ...last, remaining: "" }))}</span>
          <button type="button" class="lk" data-act="tokinfo" data-id="${s.id}">자세히 ›</button>
          <button type="button" class="lk" data-act="memo" data-id="${s.id}" title="메모 (경고가 있는 동안 카드에서는 접어 둠)">메모${s.memo ? "●" : ""} ⤢</button></div>`
      : recent ? `<div class="sc-nvw"><span class="nvw-h" title="${esc(JSON.stringify(last.headers || {}))}">${esc(nvLimitText(last))}${last.code ? ` · ${esc(last.code)}` : ""} · ${when(last.at)}</span></div>` : "";
    return `<div class="sc-line sc-ctl"><button type="button" class="tg ${s.auto_paused ? "on" : ""}" data-act="autopause" data-id="${s.id}" role="switch" aria-checked="${!!s.auto_paused}"
        title="켜면 업스타가 이 스토어로는 아무것도 보내지 않습니다 (등록·최신화·내리기·상태 확인·반영·한도 풀린 뒤 이어서 모두). 남은 건은 대기로 남음"><i></i>이 스토어 자동 작업 멈춤</button>
      <button type="button" class="lk" data-act="tokchk" data-id="${s.id}" title="최근 토큰 발급 요청이 네이버 표준 규격인지 봄 (쓸 토큰이 있으면 새로 발급하지 않음)">토큰 규격 점검 ›</button></div>${warn}`;
  },
  perText(last) {
    return nvLimitText(last).replace("네이버 한도: ", "").replace(/ \(.*/, "").replace(/ · .*/, "") || "시간당 몇 회";
  },

  /* 토큰 규격 점검: 최근 토큰 발급 요청 기록 (쓸 토큰이 있으면 새로 발급하지 않음 · 없을 때만 표준 규격으로 1번) */
  async tokenCheck(s) {
    App.openModal({ title: `토큰 규격 점검 · ${s.name}`, wide: true, body: '<p><span class="spin"></span> 확인 중…</p>', buttons: [{ label: "닫기" }] });
    let d;
    try { d = await bgTask(App.api(`/api/stores/${s.id}/token_check`, { json: { bg: 1 } })); }
    catch (e) { App.closeModal(); App.toast(e.message, true); return; }
    const ok = (v, tip = "") => v ? `<span class="c-ok" title="${esc(tip)}">✓</span>` : `<b class="c-err" title="${esc(tip)}">✗</b>`;
    const head = d.error ? `<div class="notice warn">토큰을 받지 못했습니다: ${esc(d.error)}</div>`
      : d.reused ? `<div class="notice ok">쓰던 토큰이 아직 유효해서 <b>새로 발급하지 않았습니다</b> (${hhmm(d.until)}까지 유효 — 업스타는 앱마다 토큰 하나를 모든 작업이 같이 씀).</div>`
      : `<div class="notice">쓸 토큰이 없어 표준 규격으로 <b>1번 발급</b>했습니다 (아래 맨 위 줄).</div>`;
    const lim = d.quota?.limited;
    const rows = d.rows || [];
    App.openModal({
      title: `토큰 규격 점검 · ${s.name}`, wide: true,
      body: `${head}
        ${lim ? `<div class="notice warn" style="margin-top:8px"><b>네이버가 이 앱을 ${esc(this.perText(d.quota.last))}로 제한 중</b> · ${esc(nvLimitText(d.quota.last))}</div>` : ""}
        <p class="small" style="margin:10px 0 6px"><b>이 PC(업스타)의 토큰 요청은 네이버 표준 규격입니다</b>: <code>POST ${esc(d.token_url)}</code> · 쿼리 없음 ·
          Content-Type <code>application/x-www-form-urlencoded</code> · 본문에 client_id · timestamp(밀리초) · client_secret_sign(bcrypt 서명) · grant_type=client_credentials · type=SELF (account_id 없음).
          업스타는 앱마다 토큰 하나를 유효 시간(3시간 − 5분) 동안 모든 작업이 같이 쓰고, 껐다 켜도 다시 씁니다.</p>
        <p class="small muted" style="margin:0 0 8px">네이버는 이 앱(애플리케이션 ID)에 <b>등록된 모든 IP</b>의 토큰 요청을 같이 봅니다. 같은 키를 쓰는 다른 프로그램·다른 PC·서버(호스팅·다른 업체 솔루션 등) 중
          한 곳이라도 규격에 안 맞게 요청하면 앱 전체가 시간당 몇 회로 묶입니다. 커머스API센터 → 애플리케이션 → API 호출 IP 목록을 확인하세요.</p>
        <div class="tbl-wrap" style="max-height:330px"><table class="grid small tok-log"><thead><tr><th>시각</th><th>까닭</th><th>POST 주소</th><th>쿼리<br>없음</th><th>Content-<br>Type</th><th>body<br>항목 5개</th>
          <th>type=SELF ·<br>account_id 없음</th><th>서명·시각</th><th class="r">결과</th><th>한도 머리글</th></tr></thead>
        <tbody>${rows.length ? rows.map((r) => {
          const keys = (r.body_keys || "").split(",").filter(Boolean);
          const five = keys.length === 5 && ["client_id", "timestamp", "client_secret_sign", "grant_type", "type"].every((k) => keys.includes(k));
          return `<tr><td class="nw">${esc(stamp(r.at).slice(5))}</td><td>${esc(r.why || "")}</td><td class="mono" title="${esc(r.url)}">${esc(String(r.url).replace("https://api.commerce.naver.com/external", "…"))}</td>
            <td class="c">${ok(!r.has_query)}</td><td class="c">${ok(/^application\/x-www-form-urlencoded/i.test(r.content_type), r.content_type)}</td>
            <td class="c">${ok(five, keys.join(", "))}</td><td class="c">${ok(r.type === "SELF" && !r.has_account_id && r.grant_type === "client_credentials", `type=${r.type} · grant_type=${r.grant_type}`)}</td>
            <td class="c">${ok(r.sign_ok && r.ts_ok)}</td><td class="r ${r.status === 200 ? "c-ok" : "c-err"}"><b>${esc(r.status ?? "-")}</b>${r.error_code ? ` <span class="muted">${esc(r.error_code)}</span>` : ""}</td>
            <td>${r.quota_period || r.quota_limit ? esc(`${r.quota_period || "-"} · ${r.quota_limit || "-"}회 · 남은 ${r.quota_remaining || "-"}`) : '<span class="muted">-</span>'}</td></tr>`;
        }).join("") : `<tr class="empty-row"><td colspan="10">아직 토큰 발급 기록이 없습니다.</td></tr>`}</tbody></table></div>
        <p class="small muted" style="margin:8px 0 0">토큰 값·시크릿은 기록하지 않습니다. 최근 20건 · 30일 보관.</p>`,
      buttons: [...(lim ? [{ label: "제한 표시 지우기", onClick: async () => { await this.clearLimited(s); } }] : []), { label: "닫기", primary: true }],
    });
  },

  /* 앱 제한 안내 (자세히) */
  tokInfo(s) {
    const q = s.nvq || {};
    App.openModal({
      title: `네이버 앱 제한 · ${s.name}`,
      body: `<div class="notice warn"><b>네이버가 이 앱을 ${esc(this.perText(q.last))}로 제한 중</b><br>${esc(nvLimitText(q.last))}${q.last?.at ? ` · ${esc(stamp(q.last.at))}` : ""}${q.last?.code ? ` · ${esc(q.last.code)}` : ""}</div>
        <ul class="small" style="margin:10px 0 0;padding-left:18px;line-height:1.7">
          <li>네이버 답변: 앱의 <b>인증 토큰 발급 요청</b>이 표준 규격이 아니면(이 앱에 <b>등록된 모든 IP</b> 중 어디서든) 그 앱을 시간당 몇 회로 묶습니다.</li>
          <li><b>업스타의 요청은 표준 규격</b>입니다 ([토큰 규격 점검]에서 기록 확인). 같은 앱 키를 쓰는 <b>다른 프로그램·다른 PC·서버</b>가 있는지 확인하세요.</li>
          <li><b>풀리는 조건</b>: 규격 외 토큰 요청이 <b>하루 동안 한 번도 없으면</b>, 그 뒤 1일~2주 안에 네이버가 자동으로 풉니다.</li>
          <li>묶인 동안 다시 시도하면 1건 뒤 또 429라 <b>업스타는 자동으로 다시 하지 않습니다</b>(남은 건은 '시간당 한도' 대기). 풀린 걸 확인하면 [시작]으로 직접 하세요.</li>
          <li>필요하면 카드의 <b>이 스토어 자동 작업 멈춤</b>을 켜 두세요 (업스타가 이 스토어로는 아무것도 보내지 않음).</li></ul>`,
      buttons: [{ label: "제한 표시 지우기", onClick: async () => { await this.clearLimited(s); } },
        { label: "토큰 규격 점검", onClick: () => { setTimeout(() => this.tokenCheck(s), 0); } }, { label: "닫기", primary: true }],
    });
  },

  async clearLimited(s) {
    try { await App.api(`/api/stores/${s.id}/token_limited/clear`, { json: {} }); App.toast(`${s.name}: 제한 표시를 지웠습니다`); await this.load(); }
    catch (e) { App.toast(e.message, true); return false; }
  },

  async autoPause(s) {
    const on = !s.auto_paused;
    try {
      Object.assign(s, await App.api(`/api/stores/${s.id}/auto_pause`, { json: { on } }));
      App.toast(on ? `${s.name}: 자동 작업 멈춤 — 업스타가 이 스토어로는 아무것도 보내지 않습니다 (남은 건은 대기)` : `${s.name}: 자동 작업 멈춤을 껐습니다`);
      await this.load(); App.refreshState();
    } catch (e) { App.toast(e.message, true); }
  },

  /* 상품 한도 칸: 상품 한도(색) · 남은 자리 · 막대 · 자리 계산 (판매 중 + 품절 … = 지금 쓰는 자리 + 올릴 예정 = 업스타 포함 사용 자리) */
  capHtml(s) {
    const c = s.cnt || {}, on = new Set(c.states || []);
    const sw = (cls) => `<i class="sw ${cls}"></i>`;
    const row = (op, label, n, cls = "", tip = "") => `<div class="${cls}" ${tip ? `title="${esc(tip)}"` : ""}><span><span class="op">${op}</span>${label}</span><b>${num(n)}</b></div>`;
    const lines = [], off = [];
    let first = true;
    const add = (k, label, n, tip) => {
      if (on.has(k)) { lines.push(row(first ? "" : "+", label, n, "", tip)); first = false; } else off.push(`<span class="nw">${label} <b>${num(n)}</b></span>`);
    };
    const saleTip = s.naver_count_at ? `연결 확인 때 네이버 판매 중 ${num(c.base_sale)}${c.delta ? ` ${c.delta > 0 ? "+" : "−"} 그 뒤 업스타가 ${c.delta > 0 ? "올린" : "지운"} ${num(Math.abs(c.delta))}` : ""} (판매중지·품절·판매금지 등은 안 들어감)`
      : "아직 연결 확인 전 — 업스타가 올린 수(맞춤 상품 포함)";
    add("SALE", "판매 중", c.sale, saleTip);
    if (on.has("SALE")) {
      const unknown = s.naver_count_at && !c.goguma_known && s.goguma_manual == null;
      lines.push(unknown
        ? `<div class="in warn" title="고구마 자동 인식 안 됨 — 네이버 응답에 전시 상태가 없음, 직접 넣어 주세요 (✎)"><span class="t">└ 고구마 자동 인식 안 됨 — 네이버 응답에 전시 상태가 없음, 직접 넣어 주세요</span>
          <span class="r"><button type="button" class="ed" data-goguma="${s.id}" title="고구마 수 직접 넣기" aria-label="고구마 수 직접 넣기">✎</button><b>?</b></span></div>`
        : `<div class="in" title="판매 중 상품 가운데 전시중지(고구마) — 판매 중 수에 이미 들어 있어 더하지 않음${c.goguma !== c.goguma_auto ? ` · 직접 넣은 수 (연결 확인: ${num(c.goguma_auto)}) — 고구마 숫자만 바뀌고 판매 중·합계는 그대로` : ""}"><span class="t">└ 위 상품 중 고구마(전시중지) 이미 포함${s.goguma_manual != null ? " · 직접 넣음" : ""}</span>
        <span class="r"><button type="button" class="ed" data-goguma="${s.id}" title="고구마 수 고치기 (비우면 연결 확인 때 받은 수)" aria-label="고구마 수 고치기">✎</button><b>${num(c.goguma)}</b></span></div>`);
    }
    if (c.wait) add("WAIT", "판매대기", c.wait, "판매 중과 같이 셈");
    add("OUTOFSTOCK", "품절", c.oos);
    lines.push(row("=", `${sw("cb-now")}지금 쓰는 자리 (네이버)`, s.on_naver, "tot", "연결 확인 때 센 상태별 수 + 그 뒤 올린 수 − 지운 수"));
    lines.push(row("+", `${sw("cb-pend")}<a href="#listings?store_id=${s.id}&wait=new" title="이 스토어의 새로 등록 대기 복사본 보기">올릴 예정 (업스타 대기)</a>`, s.n_pending, "", "업스타에서 새로 올릴 대기 (아직 네이버에 없음) — 눌러서 어떤 상품인지 보기"));
    lines.push(row("=", "업스타 포함 사용 자리", s.used, "tot big"));
    if (!on.has("SUSPENSION")) off.unshift(`<span class="nw">판매중지 <b>${num(c.susp)}</b></span>`); else lines.splice(lines.length - 3, 0, row("+", "판매중지", c.susp));
    const ORDER = ["PROHIBITION", "UNADMISSION", "REJECTION", "CLOSE", "DELETE"];
    const others = Object.entries(c.others || {}).sort(([a], [b]) => ((ORDER.indexOf(a) + 1) || 99) - ((ORDER.indexOf(b) + 1) || 99));
    for (const [k, v] of others) if (v > 0) off.push(`<span class="nw">${esc(nvKo(k))} <b>${num(v)}</b></span>`);   // 판매금지·승인대기·판매종료 … 진짜 이름
    const offTxt = off.join(" · ").replace(/<[^>]+>/g, "");
    const st = capState(s), left = s.capacity - s.used;
    const sign = (n) => (n < 0 ? `−${num(-n)}` : num(n));
    const over = st.k === "over", near = st.k === "near";
    const sub = !s.cap_set
      ? `<div class="l1">남은 자리 <b class="none">—</b></div><div class="l2">한도를 정하면 남은 자리를 계산해 드려요</div>`
      : over
      ? `<div class="l1"><span class="full fit" title="한도보다 ${num(-left)}개 많음 · 새로 올리기 불가">한도보다 ${num(-left)}개 많음 · 새로 올리기 불가</span></div><div class="l2">지금 상품은 그대로 유지 (내리지 않아도 됨)</div>`
      : `<div class="l1">${near ? '<span class="warnb">⚠ 거의 참</span>' : ""}남은 자리 <b>${sign(left)}</b>${near ? "" : capBadge(s)}</div>
         <div class="l2 fit">= 한도 ${num(s.capacity)} − 사용 ${num(s.used)} (올릴 예정 포함)</div>`;
    return `<section class="cap lv-${st.k}" style="${capVars(s.capacity)}">
      <div class="top2"><button type="button" class="capsel ${s.cap_set ? "" : "set"}" data-act="cap" data-id="${s.id}" aria-haspopup="listbox" title="상품 한도 고르기">
          <span class="k">상품 한도</span><span class="v">${s.cap_set ? num(s.capacity) : "＋ 정하기"}<svg viewBox="0 0 24 24"><path d="M6 9l6 6 6-6"/></svg></span></button>
        <div class="hd3" title="올라간 상품 = 지금 쓰는 자리 (네이버): 판매 중 + 판매대기 + 품절 (고구마 포함)"><span class="lbl">올라간 상품</span>
          <div class="n"><b>${num(s.on_naver)}</b><span>/ ${s.cap_set ? num(s.capacity) : "안 정함"}</span></div></div></div>
      ${capBar(s)}
      <div class="fm2">${sub}</div>
      <div class="eq">${lines.join("")}<div class="stop" title="${esc(offTxt)} (한도에 안 들어감)">${off.join(" · ")} (한도에 안 들어감)</div></div>
    </section>`;
  },

  /* 상품 한도 고르기 (줄의 색 칩 → 색 목록) */
  openCap(s, btn) {
    this.closeCap();
    const box = btn.closest(".cap");
    box.insertAdjacentHTML("beforeend", `<div class="capop" role="listbox" aria-label="상품 한도 고르기"><div class="h">상품 한도 (네이버에 둘 수 있는 상품 수)</div>
      ${[...CAP_LEVELS, CAP_NONE].map(([v, c, t]) => `<button type="button" role="option" class="o ${v === s.capacity ? "cur" : ""}" data-cap="${v}" aria-selected="${v === s.capacity}"
        style="--lc:${c};--lt:${t}">${v ? num(v) : "정하지 않음"}${v === s.capacity ? "<span>✓ 지금 한도</span>" : ""}</button>`).join("")}</div>`);
    const pop = $(".capop", box);
    pop.addEventListener("click", async (e) => {
      const o = e.target.closest("[data-cap]");
      if (!o) return;
      const cap = +o.dataset.cap;
      this.closeCap();
      if (cap === s.capacity) return;
      try {
        Object.assign(s, await App.api("/api/stores", { json: { id: s.id, capacity: cap } }));
        App.toast(`${s.name}: 상품 한도 ${cap ? num(cap) : "정하지 않음"}`);
        await this.load(); App.refreshState();
      } catch (err) { App.toast(err.message, true); }
    });
    $(".o.cur, .o", pop)?.focus();
  },
  closeCap() { $$(".capop").forEach((x) => x.remove()); },

  /* 메모 크게 보기: 큰 칸에서 고치고 (적는 대로 저장) 닫으면 줄에도 그대로 */
  memoBig(s) {
    App.openModal({
      title: `${s.name} · 메모`, wide: true,
      body: `<div class="form"><textarea id="m-memo" data-memo="${s.id}" class="memo-big" aria-label="${esc(s.name)} 메모" placeholder="메모 (나만 봄 · 적는 대로 저장)">${esc(s.memo || "")}</textarea>
        <span class="muted small" id="m-memo-st">${s.memo_at ? `${when(s.memo_at)} 저장됨` : "나만 봄 · 적는 대로 저장"}</span></div>`,
      buttons: [{ label: "닫기" }],
    });
    const ta = $("#m-memo");
    this.bindMemo(ta, $("#m-memo-st"));
    ta.focus();
  },

  /* 스토어 네이버 API 사용량: 시간대별 (최근 24시간) */
  async apiUse(s) {
    const d = await App.api(`/api/apiuse/${s.id}`);
    const kinds = d.kinds.filter((k) => k !== "토큰");
    const qu = d.quota_until && d.quota_until * 1000 > Date.now();
    App.openModal({
      title: `네이버 API 사용량 · ${s.name}`, wide: true,
      body: `<p class="small muted" style="margin:0 0 8px">이 스토어 커머스API 애플리케이션으로 보낸 요청 수입니다(시간대별). 업스타는 시간당 한도에 걸리면 그 스토어로 1시간 동안 요청을 보내지 않고, 풀리면 남은 작업을 한 번 자동으로 이어서 합니다
        (네이버가 이 앱을 시간당 몇 회로 묶은 때는 자동으로 다시 하지 않음). 토큰은 앱마다 하나를 3시간 가까이 같이 씁니다.
        업스타가 거의 안 썼는데 한도에 걸리면 다른 프로그램이 같은 API 키를 쓰고 있는지 확인하세요.</p>
        ${s.nvq?.last ? `<div class="notice ${s.nvq.limited ? "warn" : ""}" style="margin-bottom:8px">${esc(nvLimitText(s.nvq.last))} · ${esc(stamp(s.nvq.last.at))}${s.nvq.last.code ? ` · ${esc(s.nvq.last.code)}` : ""}${s.nvq.limited ? " — <b>네이버 앱 제한: 다시 시도해도 안 풀림</b>" : ""}</div>` : ""}
        ${qu ? `<div class="notice warn" style="margin-bottom:8px">한도 걸림 · ${hhmm(d.quota_until)} 이후 ${s.nvq?.limited ? "(자동으로 다시 안 함)" : "자동으로 이어서"} <button class="btn tiny" id="au-resume">${s.nvq?.limited ? "그래도 지금 직접 이어서" : "한도가 풀렸으면 지금 이어서"}</button></div>` : ""}
        <div class="tbl-wrap" style="max-height:420px"><table class="grid small"><thead><tr><th>시간대</th><th class="r">합계</th>${kinds.map((k) => `<th class="r">${esc(k)}</th>`).join("")}<th class="r">토큰</th><th class="r">한도 거절</th></tr></thead>
        <tbody>${d.rows.length ? d.rows.map((r) => `<tr><td>${esc(r.label)}</td><td class="r"><b>${num(r.total)}</b></td>${kinds.map((k) => `<td class="r">${num(r.by[k] || 0)}</td>`).join("")}<td class="r muted">${num(r.by["토큰"] || 0)}</td><td class="r ${r.quota ? "c-err" : ""}">${num(r.quota)}</td></tr>`).join("")
          : `<tr class="empty-row"><td colspan="${kinds.length + 4}">최근 24시간 요청이 없습니다.</td></tr>`}</tbody></table></div>`,
      buttons: [{ label: "닫기" }],
    });
    $("#au-resume")?.addEventListener("click", async () => {
      const r = await App.api(`/api/apiuse/${s.id}/resume`, { json: {} });
      App.toast(r.resumed ? `${num(r.resumed)}건을 이어서 시작했습니다` : "이어서 할 남은 작업이 없습니다 (한도 멈춤은 풀었습니다)");
      App.closeModal(); this.load?.();
    });
  },

  async onClick(e) {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.act) {
      const s = this.rows.find((x) => x.id === +b.dataset.id);
      if (!s) return;
      if (b.dataset.act === "apiuse") this.apiUse(s);
      if (b.dataset.act === "tokchk") this.tokenCheck(s);
      if (b.dataset.act === "tokinfo") this.tokInfo(s);
      if (b.dataset.act === "autopause") this.autoPause(s);
      if (b.dataset.act === "cap") { if ($(".capop", b.closest(".cap"))) this.closeCap(); else this.openCap(s, b); }
      if (b.dataset.act === "memo") this.memoBig(s);
      if (b.dataset.act === "edit") this.edit(s);
      if (b.dataset.act === "tpl") this.template(s);
      if (b.dataset.act === "test") this.test(s, b);
      if (b.dataset.act === "refresh") this.refresh(s);
      if (b.dataset.act === "region") {
        try {
          const v = s.ship_region === b.dataset.v ? "" : b.dataset.v;
          Object.assign(s, await App.api(`/api/stores/${s.id}/region`, { json: { region: v } }));
          const card = b.closest(".sc");
          card.outerHTML = this.cardHtml(s);
          this.bindMemo($(`#s-groups textarea[data-memo="${s.id}"]`), $(`#s-groups [data-memo-st="${s.id}"]`));
          App.loadStores();
        } catch (err) { App.toast(err.message, true); }
      }
      return;
    }
    if (b.dataset.goguma) return this.goguma(this.rows.find((x) => x.id === +b.dataset.goguma));
    if (b.dataset.bedit) return this.editBiz(this.biz.find((x) => x.id === +b.dataset.bedit));
    if (b.dataset.badd) return this.edit({ capacity: 10000, enabled: 1, business_id: +b.dataset.badd });
    if (b.dataset.toggle) {
      const k = b.dataset.toggle;
      this.closed.has(k) ? this.closed.delete(k) : this.closed.add(k);
      this.saveClosed(); this.render();
    }
  },

  /* 고구마(전시중지) 상품 수: 직접 넣거나, 비우면 연결 확인 때 받은 수 */
  goguma(s) {
    App.openModal({
      title: `${s.name} · 고구마 상품 수`,
      body: `<div class="form"><p class="muted small" style="margin:0">고구마 = 판매 중이면서 <b>전시중지</b>한 상품입니다. 판매 중 수에 이미 들어 있어 따로 더하지 않습니다(판매중지는 고구마가 아님).
          연결 확인 때 네이버에서 받아 자동으로 넣습니다${s.naver_count_at ? ` (지난 확인: <b>${num(s.cnt?.goguma_auto)}개</b>)` : " (아직 확인 전)"}.
          다르면 직접 넣으세요 — <b>직접 넣은 수는 고구마 숫자만 바꾸고, 판매 중·합계는 그대로</b>입니다. 비우면 자동 값으로 돌아갑니다.</p>${(() => { let st = {}; try { st = JSON.parse(s.naver_status || "{}"); } catch (e) { /* 없음 */ }
          return s.naver_count_at && !s.cnt?.goguma_known ? `<p class="c-warn small" style="margin:0"><b>고구마 자동 인식 안 됨</b> — 지난 연결 확인에서 네이버 응답에 전시 상태가 없었습니다. 직접 넣어 주세요.${st._keys ? `<br>네이버가 보낸 항목 (고칠 때 필요): <code class="keys">${esc(st._keys.join(", "))}</code>` : ""}</p>`
            : st._disp_field ? `<p class="muted small" style="margin:0">전시 상태 항목: <code>${esc(st._disp_field)}</code> · 전시중지 전체 ${num(st._disp_SUSPENSION || 0)}개 중 판매 중인 것 ${num(st._sale_disp_SUSPENSION || 0)}개가 고구마</p>` : ""; })()}
        <label class="field">고구마 상품 수<input type="number" id="g-n" min="0" value="${s.goguma_manual ?? ""}" placeholder="자동 (${num(s.cnt?.goguma_auto || 0)})" autofocus></label></div>`,
      buttons: [{ label: "취소" }, { label: "저장", primary: true, onClick: async (m) => {
        try { await App.api(`/api/stores/${s.id}/goguma`, { json: { count: $("#g-n", m).value } }); await this.load(); App.refreshState(); }
        catch (err) { App.toast(err.message, true); return false; }
      } }],
    });
  },

  /* 끌어서 옮기기: ⠿를 눌렀을 때만 끌 수 있음. 사업자끼리 / 스토어끼리(다른 사업자 칸으로도) */
  bindDrag(box) {
    let drag = null;
    box.addEventListener("mousedown", (e) => {
      const g = e.target.closest(".grip");
      if (!g || g.classList.contains("off")) return;
      const item = g.closest("[data-drag]");
      if (item) item.draggable = true;
    });
    box.addEventListener("dragstart", (e) => {
      const item = e.target.closest?.("[data-drag]");
      if (!item || !item.draggable) return;
      drag = { type: item.dataset.drag, el: item, id: item.dataset.drag === "biz" ? +item.dataset.biz : +item.dataset.store };
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", String(drag.id));
      setTimeout(() => item.classList.add("dragging"), 0);
    });
    const clearMarks = () => $$(".drop-before,.drop-after,.drop-into", box).forEach((x) => x.classList.remove("drop-before", "drop-after", "drop-into"));
    box.addEventListener("dragend", () => {
      $$("[data-drag]", box).forEach((x) => { x.draggable = false; x.classList.remove("dragging"); });
      clearMarks(); drag = null;
    });
    const target = (e) => {
      if (!drag) return null;
      if (drag.type === "biz") {
        const t = e.target.closest("[data-drag=biz]");
        if (!t || t === drag.el) return null;
        const r = t.getBoundingClientRect();
        return { el: t, pos: e.clientY < r.top + r.height / 2 ? "before" : "after" };
      }
      const row = e.target.closest("[data-drag=store]");
      if (row && row !== drag.el) {
        const r = row.getBoundingClientRect();
        return { el: row, pos: e.clientX < r.left + r.width / 2 ? "before" : "after" };   // 카드가 가로로 놓임 (줄이 바뀌어도 같은 순서)
      }
      const sec = e.target.closest("[data-biz]");
      return sec && !row ? { el: sec, pos: "into" } : null;
    };
    box.addEventListener("dragover", (e) => {
      const t = target(e);
      if (!t) return;
      e.preventDefault();
      clearMarks();
      t.el.classList.add(`drop-${t.pos}`);
    });
    box.addEventListener("drop", async (e) => {
      const t = target(e);
      if (!t) return;
      e.preventDefault();
      clearMarks();
      try {
        if (drag.type === "biz") {
          const ids = this.biz.map((x) => x.id).filter((x) => x !== drag.id);
          const at = ids.indexOf(+t.el.dataset.biz) + (t.pos === "after" ? 1 : 0);
          ids.splice(at, 0, drag.id);
          await App.api("/api/businesses/order", { json: { ids } });
        } else {
          const sec = t.el.closest("[data-biz]");
          const g = this.groups.find((x) => String(x.id) === sec.dataset.biz);
          const ids = g.stores.map((x) => x.id).filter((x) => x !== drag.id);
          const at = t.pos === "into" ? ids.length : ids.indexOf(+t.el.dataset.store) + (t.pos === "after" ? 1 : 0);
          ids.splice(at, 0, drag.id);
          await App.api("/api/stores/order", { json: { ids, business_id: g.none ? "" : g.id } });
        }
      } catch (err) { App.toast(err.message, true); }
      drag = null;
      await this.load();
    });
  },

  editBiz(b) {
    const isNew = !b.id;
    App.openModal({
      title: isNew ? "사업자 추가" : `${b.name} 수정`,
      body: `<div class="form">
        <label class="field">사업자 이름 (상호)<input id="b-name" value="${esc(b.name || "")}" autofocus></label>
        <label class="field">사업자등록번호 <span class="muted">(메모용, 비워도 됨)</span><input id="b-reg" value="${esc(b.reg_no || "")}"></label>
        <label class="field">메모<input id="b-memo" value="${esc(b.memo || "")}"></label>
        <p class="muted small">스토어는 스토어 '수정'에서 사업자를 고르거나, 이 사업자 줄의 '스토어 추가'로 넣습니다. 사업자 하나에 최대 3개.</p></div>`,
      buttons: [
        ...(isNew ? [] : [{ label: "삭제", danger: true, confirm: `사업자 <b>${esc(b.name)}</b>를 지웁니다. 안의 스토어는 지우지 않고 '사업자 없음'으로 옮깁니다.`, onClick: async () => {
          try { await App.api(`/api/businesses/${b.id}`, { method: "DELETE" }); await this.load(); }
          catch (e) { App.toast(e.message, true); return false; }
        } }]),
        { label: "취소" },
        { label: "저장", primary: true, onClick: async (m) => {
          try {
            const r = await App.api("/api/businesses", { json: { id: b.id, name: $("#b-name", m).value, reg_no: $("#b-reg", m).value, memo: $("#b-memo", m).value } });
            this.closed.delete(String(r.id)); this.saveClosed();
            await this.load();
          } catch (e) { App.toast(e.message, true); return false; }
        } },
      ],
    });
  },

  /* 스토어 템플릿: 상세 상단·하단(이미지 + HTML), 관부가세 코드, 스토어 가격 차이 %, 표시 할인율 % */
  async template(s) {
    let t;
    try { t = await App.api(`/api/stores/${s.id}/template`); } catch (e) { return App.toast(e.message, true); }
    const cfg = App.state.settings;
    const imgs = (part) => `<div class="tpl-imgs">${t[part].map((f, i) => `<figure><img src="/api/stores/${s.id}/template/image/${encodeURIComponent(f)}" alt="" data-zoom="${part}" data-i="${i}" title="눌러서 크게 보기"><span class="tpl-no">${i + 1}</span>
        <button type="button" data-del="${esc(f)}" title="지우기">✕</button></figure>`).join("") || '<span class="muted small">이미지 없음</span>'}</div>
      <label class="btn sm"><input type="file" data-up="${part}" accept=".jpg,.jpeg,.png,.gif,.webp" multiple hidden>이미지 추가</label>
      <p class="muted small" style="margin:4px 0 0">권장: <b>가로 1000px</b>, 장당 <b>세로 2000px 이하</b>·<b>300~500KB</b> (사진은 JPG 80~85%, 글자 위주는 PNG). 긴 배너는 여러 장으로 나누면 휴대폰에서 위부터 빨리 뜹니다. 상단+하단 합쳐 1~2MB 안쪽 — 모든 상품 상세에 붙습니다.</p>`;
    // 스토어 꾸미기 (decor.py): 저장 전 값 — 이미지를 넣거나 지워 창을 다시 그려도 그대로
    const deco = this._tplDecoKeep || JSON.parse(JSON.stringify(t.deco || {}));
    this._tplDecoKeep = null;
    // 스토어 대표색 (저장 전 값): 비우면 설정 공통 옵션표 색(t.brand_base). 꾸미기·옵션표의 '대표색' 칸은 모두 이 색을 따름
    let brandC = this._tplBrandKeep ?? (t.brand || "");
    this._tplBrandKeep = null;
    const curBrand = () => brandC || t.brand_base || "#03A94D";
    const isBrand = (k, v) => v === "brand" || (k === "border.color" && !v);   // 테두리는 빈칸도 대표색
    const tab = this._tplTab || "price";
    const TABS = [["price", "가격·할인"], ["tb", "상단·하단"], ["opt", "옵션표"], ["border", "썸네일 테두리"], ["wm", "워터마크"], ["mid", "상세 중간 워터마크"], ["addr", "주소·관부가세"]];
    const seg = (k, opts) => `<div class="seg sm" data-k="${k}" role="group">${opts.map(([v, l]) => `<button type="button" data-v="${v}">${esc(l)}</button>`).join("")}</div>`;
    const sw = (k, colors, first) => `<div class="opt-sw" data-kc="${k}"><button type="button" class="opt-sw-brand" data-c="brand" title="스토어 대표색을 따름 (대표색을 바꾸면 같이 바뀜)">대표색</button>${first ? `<button type="button" class="opt-sw-common" data-c="">${esc(first)}</button>` : ""}${colors.map((c) =>
      `<button type="button" data-c="${c}" title="${c}" style="background:${c}"></button>`).join("")}<label class="opt-sw-pick" title="직접 고르기" data-noconfirm><input type="color" data-k="${k}">직접 고르기</label></div>`;
    const row = (label, ctl) => `<div class="dc-row"><span class="dc-l">${label}</span><div class="dc-c">${ctl}</div></div>`;
    const rng = (k, lo, hi, step, unit) => `<div class="dc-rng"><input type="range" data-k="${k}" min="${lo}" max="${hi}" step="${step}"><b data-out="${k}" data-unit="${unit}"></b></div>`;
    const sw_on = (k, label) => `<label class="dc-on"><input type="checkbox" data-k="${k}"><span>${label}</span></label>`;
    const TARGET = [["rep", "대표만"], ["all", "대표+추가"], ["extra", "추가만"]];
    const GUIDE = `<p class="dc-guide">네이버쇼핑 대표이미지 가이드(테두리·워터마크)를 확인하고 쓰세요 — 걱정되면 '추가만'으로</p>`;
    const thumbView = (k) => `<div class="dthumb" data-thumb="${k}">
        <div class="dthumb-row"><figure class="dthumb-big"><img class="dp-img" alt="1000px 미리보기"><figcaption>1000×1000 (줄여서 보임)</figcaption></figure>
          <figure class="dthumb-card"><img class="dp-img" alt="검색 결과 크기 미리보기"><figcaption><span class="dthumb-name">검색 결과에서 이렇게 보여요</span><b>29,900원</b> <span class="muted">· 무료배송</span><small>↑ 검색 결과 크기 (약 180px)</small></figcaption></figure></div>
        <div class="cl-row"><div class="seg sm" data-role><button type="button" data-v="rep" class="on">대표 이미지</button><button type="button" data-v="extra">추가 이미지</button></div>
          <button type="button" class="link-btn" data-full>100% 크기로 보기</button></div>
        <p class="c-err small" data-err></p><p class="muted small" data-note></p></div>`;
    const partBox = (part) => `<div class="dc-part" data-part="${part}">
        <div class="dc-part-head"><h3 class="sec-title">${part === "top" ? "상단 <span class=\"muted\">(상세 맨 위)</span>" : "하단 <span class=\"muted\">(상세 맨 아래)</span>"}</h3>
          ${seg(`${part}.mode`, [["none", "없음"], ["image", "그림 올리기"], ["text", "글 쓰기"]])}</div>
        <div data-show="${part}:image">${imgs(part)}</div>
        <div data-show="${part}:text" class="dc-split">
          <div class="dc-form">
            <label class="field">제목<input data-k="${part}.title" maxlength="60" placeholder="${part === "top" ? `예) ${esc(s.name)}을 찾아주셔서 감사합니다` : "예) 교환 · 반품 안내"}"></label>
            <label class="field">본문 <span class="muted">(줄마다 한 줄씩)</span><textarea class="dc-text" data-k="${part}.body" rows="3" maxlength="600" placeholder="${part === "top" ? "예) 오늘 주문하면 내일 출발 (평일 오후 2시 전)" : "예) 받은 날부터 7일 안에 신청해 주세요"}"></textarea></label>
            ${row("글꼴 크기", seg(`${part}.size`, [["s", "작게"], ["m", "보통"], ["l", "크게"], ["xl", "아주 크게"]]))}
            ${row("굵기", seg(`${part}.bold`, [["0", "보통"], ["1", "굵게"]]))}
            ${row("정렬", seg(`${part}.align`, [["left", "왼쪽"], ["center", "가운데"], ["right", "오른쪽"]]))}
            ${row("배경", seg(`${part}.bg`, [["band", "색 띠"], ["none", "배경 없음"], ["lines", "위아래 선"]]))}
            ${row(`<span data-bgl="${part}">배경색</span>`, sw(`${part}.bgc`, ["#1E9E50", "#2B6FD6", "#283241", "#F8F4EC", "#B8661C", "#FFFFFF"]))}
            ${row("글자색", sw(`${part}.fg`, ["#FFFFFF", "#1F2937", "#5B4F45", "#B8661C"]))}
            ${row("위아래 여백", rng(`${part}.pad`, 16, 120, 2, "px"))}
          </div>
          <div class="dc-view"><div class="dc-view-h"><b>미리보기 — 실제로 올라가는 그림</b><span class="muted small" data-size="${part}"></span></div>
            <img class="dc-band" data-band="${part}" alt="${part === "top" ? "상단" : "하단"} 글 그림 미리보기"><p class="c-err small" data-err="${part}"></p></div>
        </div>
        <label class="field">${part === "top" ? "상단 HTML <span class=\"muted\">(그림 아래에 붙음 · 고급, 비워도 됨)</span>" : "하단 HTML <span class=\"muted\">(그림 위에 붙음 · 고급, 비워도 됨)</span>"}<textarea id="t-${part}" rows="2" spellcheck="false">${esc(part === "top" ? t.top_html : t.bottom_html)}</textarea></label>
      </div>`;
    App.openModal({
      title: `${s.name} · 스토어 템플릿`,
      wide: true,
      body: `<div class="form" id="tpl-box">
        <div class="tpl-head">
        <div class="tpl-brand"><b>스토어 대표색</b><span class="tpl-brand-now" id="t-brand-now"></span>
          <div class="opt-sw" id="t-brandsw">${OPT_COLORS.concat([["#03A94D", "업스타 초록"]]).map(([c, n]) => `<button type="button" data-c="${c}" title="${n}" style="background:${c}"></button>`).join("")}
            <label class="opt-sw-pick" title="직접 고르기"><input type="color" id="t-brandpick">직접 고르기</label>
            <button type="button" class="opt-sw-common" data-c="" title="대표색을 정하지 않음 — 설정의 공통 옵션표 색">공통 색</button></div>
          <span class="muted small">테두리·글자 워터마크·상단·하단 글·중간 워터마크·옵션표의 <b>'대표색'</b> 칸이 모두 이 색을 따릅니다 (다른 색을 고른 칸은 그대로)</span></div>
        <div class="tabs tpl-tabs" id="tpl-tabs" role="tablist">${TABS.map(([k, l]) => `<button type="button" role="tab" data-tab="${k}">${l}<i class="tpl-dot" hidden></i></button>`).join("")}</div>
        </div>
        <section class="tpl-sec" data-sec="price">
        <h3 class="sec-title">가격</h3>
        <p class="muted small" style="margin:0">손님 가격 = 기준 가격 × (1 + 스토어 가격 차이 %), 100원 올림. 스토어 가격 차이 %는 마진이 아니라 이 스토어만 기준 가격에서 더하거나 빼는 값입니다(0이면 기준 가격 = 손님 가격).
          표시 할인율은 <b>손님 가격을 그대로 두고</b> 네이버 판매가를 100원 단위로 정해 그 %에 가깝게 금액으로 겁니다. 칸을 비우면 설정의 기본값입니다.</p>
        <div class="four">
          <label class="field">스토어 가격 차이 % <span class="muted">(같은 상품이 스토어마다 같은 가격이 되지 않게 조금씩, 예: 3)</span>
            <input id="t-price" type="number" step="0.5" value="${t.price_pct ?? ""}" placeholder="0"></label>
          <label class="field">표시 할인율 % <span class="muted">(0 = 할인 없음)</span>
            <input id="t-disc" type="number" min="0" max="89" step="1" value="${t.discount_pct ?? ""}" placeholder="기본 ${cfg.display_discount_pct ?? 30}"></label>
        </div>
        <div class="muted small" id="t-price-ex"></div>
        </section>
        <section class="tpl-sec" data-sec="tb">
        <p class="muted small" style="margin:0">원본 상품에는 스토어 상단·하단이 없습니다. 이 스토어에 올릴 때 상세페이지 <b>맨 위에 상단</b>, <b>맨 아래에 하단</b>을 붙입니다.
          <b>그림 올리기</b>: 올린 순서대로 들어가고, 처음 등록할 때 이 스토어 이름으로 네이버에 한 번 올려 두고 다시 씁니다.
          <b>글 쓰기</b>: 네이버는 상세의 글자 꾸밈(글꼴·색·배경)을 대부분 지우므로 <b>보이는 그대로 그림(860px JPG)으로 만들어</b> 넣습니다. 글을 고치면 다음 등록부터 새 그림으로 올라갑니다.</p>
        ${partBox("top")}${partBox("bottom")}
        </section>
        <section class="tpl-sec" data-sec="opt">
        <h3 class="sec-title">상세 옵션표</h3>
        <p class="muted small" style="margin:0">원본 상세의 옵션표(사진 + 옵션 이름)를 <b>2열 그림</b>으로 만들어 네이버에 올립니다 — 표·CSS를 쓰지 않아 휴대폰에서도 선명하고 늘 2열입니다. 모양을 고르지 않으면 설정의 공통값, 강조색은 기본이 <b>스토어 대표색</b>입니다.</p>
        <div class="two">
          <div class="form" style="gap:8px">
            <label class="field">모양 <select id="t-optstyle"><option value="">설정 공통값 따름 (지금: ${esc(((OPT_STYLES.find(([v]) => v === cfg.option_table_style) || OPT_STYLES[0])[1]).split(":")[0].split(" (")[0])})</option>
              ${OPT_STYLES.map(([v, l]) => `<option value="${v}" ${v === t.opt_style ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
            <div class="opt-thumbs" id="t-optthumbs" role="list" aria-label="옵션표 모양 고르기">${OPT_STYLES.map(([v, l]) =>
              `<button type="button" class="opt-thumb" data-v="${v}" role="listitem" title="${esc(l)}"><img alt="${esc(l.split(":")[0].split(" (")[0])}" loading="lazy"><span>${esc(l.split(":")[0].split(" (")[0])}</span></button>`).join("")}</div>
            <div class="field">강조색 <span class="muted" id="t-optcolor-l"></span>
              <div class="opt-sw" id="t-optsw"><button type="button" class="opt-sw-brand" data-c="" title="스토어 대표색을 따름 (대표색을 바꾸면 같이 바뀜)">대표색</button>
                ${OPT_COLORS.map(([c, n]) => `<button type="button" data-c="${c}" title="${n}" style="background:${c}"></button>`).join("")}
                <label class="opt-sw-pick" title="직접 고르기"><input type="color" id="t-optpick" value="${esc(t.opt_color || cfg.option_table_color || "#1F2937")}">직접</label></div></div>
          </div>
          <div class="field">미리보기 <span class="muted" id="t-optprev-note">(이 스토어 상품 옵션 — 없으면 예시, 실제로 그려 본 그림)</span><div class="opt-prev opt-prev-img"><img id="t-optprev" alt="옵션표 미리보기"></div></div>
        </div>
        </section>
        <section class="tpl-sec" data-sec="border">
        <p class="muted small" style="margin:0">대표·추가 이미지 <b>안에 직접</b> 테두리를 그려 올립니다 (두께는 1000px 기준). 검색 결과에서 눈에 띄게 하는 용도 — 원본 사진은 그대로입니다.</p>
        ${GUIDE}
        <div class="dc-split">
          <div class="dc-form">
            ${sw_on("border.on", "썸네일 테두리 강조선 넣기")}
            ${row("두께", rng("border.t", 2, 24, 1, "px"))}
            ${row("색", sw("border.color", ["#03A94D", "#1E3A8A", "#D64545", "#222222", "#E8820C", "#2B6FD6", "#C3CAD2", "#C8A24A"]))}
            ${row("모양", seg("border.shape", [["solid", "실선"], ["double", "이중선"], ["frame", "액자형"], ["corner", "모서리만 L자"], ["round", "둥근 모서리"]]))}
            ${row("적용 대상", seg("border.target", TARGET))}
          </div>
          <div class="dc-view">${thumbView("border")}</div>
        </div>
        </section>
        <section class="tpl-sec" data-sec="wm">
        <p class="muted small" style="margin:0">워터마크는 두 가지입니다. <b>로고 워터마크</b> = 모서리에 작은 로고(없으면 이름표), 설정에서 켜고 끔.
          <b>글자 워터마크</b> = 사진 전체에 아주 연한 글자, 이 스토어만 켜고 끔. 둘 다 켜면 둘 다 들어갑니다.</p>
        <h3 class="sec-title">로고 워터마크 <span class="muted">— 모서리 작은 표시</span></h3>
        <p class="muted small" style="margin:0">${cfg.wm_enabled ? "" : '<b class="c-err">설정에서 로고 워터마크가 꺼져 있습니다</b> — 켜야 올릴 때 들어갑니다. '}비운 값은 설정의 공통(기본)값을 씁니다. 초록 테두리 = 네이버 목록에서 잘려 보이는 정사각형.</p>
        <div class="wm-edit">
          <div class="wm-ctrl">
            <label class="field">이름표 글자 <span class="muted">(로고가 없을 때 모서리 이름표 · 비우면 스토어 이름)</span><input id="t-wm" value="${esc(t.wm_text || "")}" placeholder="${esc(s.name)}"></label>
            <div class="field">로고 <span class="muted">(가로 500px 안팎 · 배경 투명 PNG · 100KB 이하)</span>
              <div class="cl-row"><label class="btn sm"><input type="file" id="wm-file" accept=".png,.jpg,.jpeg,.webp" hidden>로고 올리기</label>
                <button type="button" class="btn sm ghost" id="wm-del">로고 지우기</button></div></div>
            <div class="field">위치 <span class="muted" id="wm-pos-l"></span>
              <div class="wm-grid" id="wm-grid">${["top", "middle", "bottom"].map((v) => ["left", "center", "right"].map((h) =>
                `<button type="button" data-pos="${v}-${h}" aria-label="${{ top: "위", middle: "가운데", bottom: "아래" }[v]} ${{ left: "왼쪽", center: "가운데", right: "오른쪽" }[h]}" title="${{ top: "위", middle: "가운데", bottom: "아래" }[v]} ${{ left: "왼쪽", center: "가운데", right: "오른쪽" }[h]}"><i></i></button>`).join("")).join("")}</div>
              <div class="cl-row"><button type="button" class="btn sm" data-pos="custom" id="wm-custom">직접 위치 (미리보기에서 끌기)</button>
                <button type="button" class="btn sm ghost" data-pos="" id="wm-common">공통값 따름</button></div></div>
            <label class="field">크기 <span class="muted" id="wm-size-l"></span><input type="range" id="wm-size" min="5" max="60" step="1"></label>
            <label class="field">투명도 <span class="muted" id="wm-op-l"></span><input type="range" id="wm-op" min="10" max="100" step="1"></label>
            <label class="field">여백 <span class="muted" id="wm-mg-l"></span><input type="range" id="wm-mg" min="0" max="20" step="0.5"></label>
            <button type="button" class="link-btn" id="wm-reset" style="align-self:flex-start">크기·투명도·여백 모두 공통값으로</button>
          </div>
          <div class="wm-view"><img id="wm-prev" alt="워터마크 미리보기" draggable="false"><span class="muted small" id="wm-note">미리보기 (이 스토어 상품 대표 이미지, 없으면 예시)</span></div>
        </div>
        <h3 class="sec-title">글자 워터마크 <span class="muted">— 사진 전체에 아주 연하게 (이 스토어만)</span></h3>
        ${GUIDE}
        <div class="dc-split">
          <div class="dc-form">
            ${sw_on("twm.on", "글자 워터마크 넣기")}
            ${row("형식", seg("twm.style", [["tile", "① 사선 반복"], ["center", "② 가운데 한 줄"], ["band", "③ 가장자리 띠"], ["huge", "④ 큰 글씨 연하게"]]))}
            <label class="field">글자 <span class="muted">(비우면 스토어 이름 · 'OFFICIAL STORE'는 되지만 '정품'은 넣을 수 없음)</span><input data-k="twm.text" maxlength="40" placeholder="${esc(s.name)}"></label>
            ${row("진하기", rng("twm.op", 2, 20, 0.5, "%"))}
            ${row("각도", `${rng("twm.angle", -60, 60, 1, "°")}<span class="cl-row"><button type="button" class="btn sm ghost" data-angle="0">가로</button><button type="button" class="btn sm ghost" data-angle="-30">사선</button></span>`)}
            ${row("크기", rng("twm.size", 50, 200, 5, "%"))}
            ${row("글꼴", seg("twm.font", [["bold", "굵은 고딕"], ["regular", "보통 고딕"]]))}
            ${row("색", sw("twm.color", ["#464646", "#8C8C8C", "#E8E8E8", "#FFFFFF"], "자동"))}
            ${row("적용 대상", seg("twm.target", TARGET))}
          </div>
          <div class="dc-view">${thumbView("twm")}</div>
        </div>
        </section>
        <section class="tpl-sec" data-sec="mid">
        <p class="muted small" style="margin:0">상세 <b>가운데쯤, 사진과 사진 사이</b>에 아주 연한 스토어 이름 띠(860px 그림 1장)를 끼웁니다 — 상품 사진 위에는 그리지 않습니다.
          순서: 상단 → (동영상) → 옵션표 → 나머지 상세(이 가운데에 띠) → 하단. 상세를 통째로 가져가도 이 스토어 것임을 알 수 있게.</p>
        <div class="dc-split">
          <div class="dc-form">
            ${sw_on("mid.on", "상세 중간 워터마크 넣기")}
            <label class="field">글자 <span class="muted">(비우면 스토어 이름 · '정품'은 넣을 수 없음)</span><input data-k="mid.text" maxlength="30" placeholder="${esc(s.name)}"></label>
            <label class="field">둘째 줄 <span class="muted">(비워도 됨)</span><input data-k="mid.sub" maxlength="40" placeholder="예) OFFICIAL STORE"></label>
            ${row("진하기", rng("mid.op", 4, 40, 1, "%"))}
            ${row("모양", seg("mid.shape", [["line", "가로 한 줄"], ["diag", "사선"], ["stamp", "도장형 원"]]))}
            ${row("높이", rng("mid.h", 100, 400, 10, "px"))}
            ${row("색", sw("mid.color", ["#5A5A5A", "#8C8C8C", "#1F2937", "#B8661C"]))}
          </div>
          <div class="dc-view"><div class="dc-view-h"><b>미리보기 — 실제로 끼워지는 그림</b><span class="muted small">860 × <span data-out="mid.h" data-unit=""></span> · JPG</span></div>
            <img class="dc-band dc-mid" id="dc-mid-img" alt="상세 중간 워터마크 미리보기"><p class="c-err small" data-err="mid"></p>
            <div class="dc-map" aria-hidden="true"><span class="dc-map-top">상단</span><span>상품 사진</span><span>상품 사진</span><span class="dc-map-mid">중간 워터마크</span><span>상품 사진</span><span>상품 사진</span><span class="dc-map-bot">하단</span></div></div>
        </div>
        </section>
        <section class="tpl-sec" data-sec="addr">
        <div class="two">
          <label class="field">관부가세 코드 <span class="muted">(출고지가 해외면 필수 · 공통값: ${esc((CUSTOMS_OPTS.find(([v]) => v === cfg.customs_tax_type) || [, "없음"])[1])})</span>
            <select id="t-customs">${CUSTOMS_OPTS.map(([v, l]) => `<option value="${v}" ${v === (t.customs || "") ? "selected" : ""}>${esc(v ? l : `설정 공통값 따름`)}</option>`).join("")}</select></label>
          <label class="field">수입사·A/S 전화 <span class="muted">스토어 '수정'에서 정합니다</span></label>
        </div>
        <h3 class="sec-title">출고지 · 반품지</h3>
        <p class="muted small">판매자센터 주소록에 등록한 주소의 번호입니다. 비우면 판매자센터의 기본 출고지·반품지로 올라갑니다. 해외 출고지는 판매자센터 주소록에 먼저 등록해 두세요.</p>
        <div class="two">
          <label class="field">출고지 번호 <input id="t-ship" type="number" value="${t.ship_addr ?? ""}" placeholder="기본 출고지"></label>
          <label class="field">반품·교환지 번호 <input id="t-ret" type="number" value="${t.return_addr ?? ""}" placeholder="기본 반품지"></label>
        </div>
        <button type="button" class="btn sm" id="t-addr-load" style="align-self:flex-start">네이버 주소록 불러오기</button>
        <div id="t-addr" class="addr-list"></div>
        </section>
        <p class="muted small">스토어 가격 차이 %를 바꾸면 아직 안 올린 복사본 가격은 저장할 때 바로 다시 계산되고, 판매 중 상품은 다음 최신화 때 새 값으로 올라갑니다. 상단·하단·관부가세·표시 할인율·옵션표·썸네일 꾸미기·중간 워터마크는 다음 등록(최신화·다시 올리기·[스스에 업스타 상세·사진 덮어쓰기] 포함)부터 — 그림은 설정을 바꿀 때만 새로 그려 올립니다.</p>
      </div>`,
      buttons: [{ label: "닫기" }, { label: "저장", primary: true, confirm: () => {
        const on = [deco.border.on && "썸네일 테두리", deco.twm.on && "글자 워터마크", (deco.top.mode === "text") && "상단 글",
          (deco.bottom.mode === "text") && "하단 글", deco.mid.on && "상세 중간 워터마크"].filter(Boolean);
        return `${s.name} 템플릿을 저장합니다. 꾸미기: ${on.length ? on.join(" · ") + " 켬" : "모두 꺼짐"} — 다음 등록(최신화·다시 올리기·덮어쓰기 포함)부터 들어갑니다.`;
      }, onClick: async (b) => {
        try {
          const r = await App.api(`/api/stores/${s.id}/template`, { json: { top_html: $("#t-top", b).value, bottom_html: $("#t-bottom", b).value,
            customs: $("#t-customs", b).value, wm_text: $("#t-wm", b).value, ship_addr: $("#t-ship", b).value, return_addr: $("#t-ret", b).value, price_pct: $("#t-price", b).value, discount_pct: $("#t-disc", b).value,
            opt_style: $("#t-optstyle", b).value, opt_color: optColor, wm: { ...wm }, deco, brand: brandC } });
          App.toast(`${s.name} 템플릿을 저장했습니다` + (r.repriced ? ` · 아직 안 올린 복사본 ${num(r.repriced)}건 가격을 다시 정했습니다` : ""));
        } catch (e) { App.toast(e.message, true); return false; }
      } }],
    });
    const body = $("#tpl-box");   // 창을 다시 그릴 때마다 새 요소라 이벤트가 겹치지 않음
    // 워터마크: 스토어 값(비우면 공통값) — 고치는 대로 서버에서 실제로 넣어 본 미리보기
    const wm = { wm_pos: "", wm_x: null, wm_y: null, wm_size: null, wm_opacity: null, wm_margin: null, ...(t.wm || {}) };
    if (wm.wm_pos == null) wm.wm_pos = "";
    const dflt = { pos: cfg.wm_position || "bottom-right", size: +(cfg.wm_size_pct ?? 22), op: Math.round(+(cfg.wm_opacity ?? 0.85) * 100), mg: +(cfg.wm_margin_pct ?? 3) };
    const POSN = { top: "위", middle: "가운데", bottom: "아래", left: "왼쪽", center: "가운데", right: "오른쪽" };
    const posName = (p) => (p === "custom" ? "직접 위치" : p.split("-").map((x) => POSN[x] || x).join(" "));
    const empty = (v) => v == null || v === "";
    let area = null, timer = null, seq = 0;
    const paint = () => {
      const p = wm.wm_pos || dflt.pos;
      $$("#wm-grid [data-pos]").forEach((x) => x.classList.toggle("on", x.dataset.pos === p));
      $("#wm-custom").classList.toggle("primary", p === "custom");
      $("#wm-pos-l").textContent = wm.wm_pos ? `(${posName(wm.wm_pos)}${p === "custom" ? ` ${wm.wm_x}% · ${wm.wm_y}%` : ""})` : `(공통값: ${posName(dflt.pos)})`;
      $("#wm-size").value = empty(wm.wm_size) ? dflt.size : +wm.wm_size;
      $("#wm-op").value = empty(wm.wm_opacity) ? dflt.op : Math.round(+wm.wm_opacity * 100);
      $("#wm-mg").value = empty(wm.wm_margin) ? dflt.mg : +wm.wm_margin;
      $("#wm-size-l").textContent = `${$("#wm-size").value}%${empty(wm.wm_size) ? " (공통값)" : ""}`;
      $("#wm-op-l").textContent = `${$("#wm-op").value}%${empty(wm.wm_opacity) ? " (공통값)" : ""}`;
      $("#wm-mg-l").textContent = `${$("#wm-mg").value}%${empty(wm.wm_margin) ? " (공통값)" : ""}${p === "custom" ? " · 직접 위치에서는 안 씀" : ""}`;
      $("#wm-prev").classList.toggle("drag", p === "custom");
    };
    const prev = () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const im = $("#wm-prev");
        if (!im) return;
        // 글자 워터마크·테두리·대표색도 함께 (올릴 때처럼 한 장에 다)
        const q = new URLSearchParams({ store_id: s.id, tpl: "1", guide: "1", w: 1000, h: 1000, wm_text: $("#t-wm")?.value || "", d: JSON.stringify(deco), brand: brandC, _: Date.now() });
        Object.entries(wm).forEach(([k, v]) => { if (!empty(v)) q.set(k, v); });
        const my = ++seq;
        try {
          const r = await fetch(`/api/watermark/preview?${q}`);
          if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.error || "미리보기를 그리지 못했습니다"); }
          const a = (r.headers.get("X-WM-Area") || "").split(",").map(Number), z = (r.headers.get("X-WM-Size") || "").split(",").map(Number);
          const blob = await r.blob();
          if (my !== seq) return;
          const old = im.dataset.url;
          im.dataset.url = URL.createObjectURL(blob);
          im.src = im.dataset.url;
          if (old) URL.revokeObjectURL(old);
          area = a.length === 4 && z.length === 2 ? { x0: a[0], y0: a[1], w: a[2], h: a[3], W: z[0], H: z[1] } : null;
          $("#wm-note").textContent = "미리보기 (이 스토어 상품 대표 이미지, 없으면 예시)";
        } catch (err) { $("#wm-note").textContent = err.message; }
      }, 220);
    };
    const prevAll = () => { prev(); decoPrev(); };   // 로고를 바꾸면 썸네일 미리보기(테두리·글자 워터마크 칸)도 다시
    paint(); prev();
    $$("#wm-grid [data-pos], #wm-custom, #wm-common").forEach((x) => x.addEventListener("click", () => {
      wm.wm_pos = x.dataset.pos;
      if (wm.wm_pos === "custom" && empty(wm.wm_x)) { wm.wm_x = 50; wm.wm_y = 50; }
      if (wm.wm_pos !== "custom") { wm.wm_x = null; wm.wm_y = null; }
      paint(); prevAll();
    }));
    $("#wm-size").addEventListener("input", (e) => { wm.wm_size = +e.target.value; paint(); prevAll(); });
    $("#wm-op").addEventListener("input", (e) => { wm.wm_opacity = +e.target.value / 100; paint(); prevAll(); });
    $("#wm-mg").addEventListener("input", (e) => { wm.wm_margin = +e.target.value; paint(); prevAll(); });
    $("#wm-reset").addEventListener("click", () => { wm.wm_size = null; wm.wm_opacity = null; wm.wm_margin = null; paint(); prevAll(); });
    $("#t-wm")?.addEventListener("input", prevAll);
    // 직접 위치: 미리보기 위에서 누르거나 끌면 그 점이 워터마크 가운데 (기준 영역 안 %)
    const wimg = $("#wm-prev");
    let dragging = false;
    const at = (ev) => {
      if ((wm.wm_pos || dflt.pos) !== "custom" || !area) return;
      const r = wimg.getBoundingClientRect();
      const px = (ev.clientX - r.left) / r.width * area.W, py = (ev.clientY - r.top) / r.height * area.H;
      wm.wm_x = Math.round(Math.min(100, Math.max(0, (px - area.x0) / area.w * 100)) * 10) / 10;
      wm.wm_y = Math.round(Math.min(100, Math.max(0, (py - area.y0) / area.h * 100)) * 10) / 10;
      paint(); prevAll();
    };
    wimg.addEventListener("pointerdown", (ev) => { if ((wm.wm_pos || dflt.pos) !== "custom") return; dragging = true; wimg.setPointerCapture?.(ev.pointerId); at(ev); });
    wimg.addEventListener("pointermove", (ev) => { if (dragging) at(ev); });
    wimg.addEventListener("pointerup", () => { dragging = false; });
    $("#wm-file")?.addEventListener("change", async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      const fd = new FormData(); fd.append("file", f);
      try {
        const r = await App.api(`/api/stores/${s.id}/watermark`, { method: "POST", body: fd }); prevAll();
        App.toast("로고를 올렸습니다" + (r.advice?.length ? ` · 확인해 보세요: ${r.advice.join(" · ")}` : ""), !!r.advice?.length);
      }
      catch (err) { App.toast(err.message, true); }
      e.target.value = "";
    });
    $("#wm-del")?.addEventListener("click", async () => {
      if (!confirm("워터마크 로고를 지울까요? (앞으로 올리는 상품부터 글자 워터마크로 — 이미 올라간 상품은 그대로)")) return;
      try { await App.api(`/api/stores/${s.id}/watermark`, { method: "DELETE" }); prevAll(); } catch (err) { App.toast(err.message, true); }
    });
    // 가격 예시 (기준 가격 50,000원 기준)
    const ex = () => {
      const pct = (id, d) => { const v = $(id).value; return v === "" ? +d : +v; };
      const m = pct("#t-price", 0), dp = pct("#t-disc", cfg.display_discount_pct ?? 30);
      const r100 = (x) => Math.ceil(x / 100) * 100;
      const a = r100(50000 * (1 + m / 100));
      let shown = "";
      if (dp > 0 && dp < 90) { const sh = Math.ceil(a / (1 - dp / 100) / 100) * 100; shown = ` · 네이버 판매가 ${num(sh)}원 − 할인 ${num(sh - a)}원 = 손님 ${num(a)}원`; }
      $("#t-price-ex").textContent = `예) 기준 가격 50,000원 → 손님 가격 ${num(a)}원${shown}`;
    };
    ["#t-price", "#t-disc"].forEach((id) => $(id).addEventListener("input", ex));
    ex();
    // 옵션표 모양·색 (optColor ''면 설정 공통 색)
    let optColor = t.opt_color || "";
    const optDraw = () => {
      const base = curBrand();   // 비우면 스토어 대표색
      const style = $("#t-optstyle").value || cfg.option_table_style || "strong";
      const color = optColor || base;
      $$("#t-optsw button").forEach((x) => x.classList.toggle("on", (x.dataset.c || "") === optColor));
      const named = (c) => (OPT_COLORS.find(([v]) => v.toUpperCase() === c.toUpperCase()) || [, c])[1];
      $("#t-optcolor-l").textContent = optColor ? `이 스토어: ${named(optColor)}` : `대표색 (${named(base)})`;
      $("#t-optsw").style.opacity = style === "basic" ? ".45" : "";
      const qs = (extra) => new URLSearchParams({ style, color, ...extra }).toString();
      $$("#t-optthumbs .opt-thumb").forEach((x) => {
        const on = x.dataset.v === style;
        x.classList.toggle("on", on);
        const img = $("img", x), src = `/api/stores/${s.id}/optprev.jpg?${new URLSearchParams({ style: x.dataset.v, color, small: "1" })}`;
        if (img.getAttribute("src") !== src) img.src = src;
      });
      clearTimeout(this._optT);
      this._optT = setTimeout(() => { $("#t-optprev").src = `/api/stores/${s.id}/optprev.jpg?${qs({})}`; }, 200);
    };
    $("#t-optthumbs").addEventListener("click", (e) => {
      const x = e.target.closest(".opt-thumb");
      if (!x) return;
      $("#t-optstyle").value = x.dataset.v;
      optDraw();
    });
    $("#t-optsw").addEventListener("click", (e) => {
      const x = e.target.closest("button[data-c]");
      if (!x) return;
      optColor = x.dataset.c;
      if (optColor) $("#t-optpick").value = optColor;
      optDraw();
    });
    $("#t-optpick").addEventListener("input", (e) => { optColor = e.target.value.toUpperCase(); optDraw(); });
    $("#t-optstyle").addEventListener("change", optDraw);
    optDraw();
    // ── 스토어 대표색: 바꾸면 '대표색' 칸(꾸미기·옵션표)이 모두 따라 바뀌고 미리보기도 다시
    const paintBrand = () => {
      const c = curBrand();
      $("#tpl-box").style.setProperty("--brand", c);
      $$("#t-brandsw button[data-c]").forEach((x) => x.classList.toggle("on", (x.dataset.c || "").toUpperCase() === brandC.toUpperCase()));
      $("#t-brandpick").value = c;
      const named = (v) => (OPT_COLORS.find(([x]) => x.toUpperCase() === v.toUpperCase()) || [, v])[1];
      $("#t-brand-now").innerHTML = `<i style="background:${c}"></i>${esc(named(c))}${brandC ? "" : ' <span class="muted">(정하지 않음 · 설정 공통 색)</span>'}`;
    };
    const setBrand = (c) => { brandC = (c || "").toUpperCase(); fill(); optDraw(); prev(); decoPrev(true); };
    $("#t-brandsw").addEventListener("click", (e) => { const x = e.target.closest("button[data-c]"); if (x) setBrand(x.dataset.c); });
    $("#t-brandpick").addEventListener("input", (e) => setBrand(e.target.value));
    // ── 탭 (고른 탭은 창을 다시 그려도 그대로)
    const showTab = (k) => {
      this._tplTab = k;
      $$("#tpl-tabs [data-tab]").forEach((x) => { x.classList.toggle("on", x.dataset.tab === k); x.setAttribute("aria-selected", x.dataset.tab === k); });
      $$("#tpl-box .tpl-sec").forEach((x) => { x.hidden = x.dataset.sec !== k; });
      decoPrev(true);
    };
    $("#tpl-tabs").addEventListener("click", (e) => { const x = e.target.closest("[data-tab]"); if (x) showTab(x.dataset.tab); });
    // ── 스토어 꾸미기: data-k="묶음.칸" 컨트롤 ↔ deco 값, 고치는 대로 서버에서 실제로 그린 미리보기
    const getK = (k) => { const [a, b] = k.split("."); return deco[a]?.[b]; };
    const setK = (k, v) => { const [a, b] = k.split("."); deco[a] = { ...(deco[a] || {}), [b]: v }; };
    const partMode = (part) => deco[part]?.mode || (t[part].length ? "image" : "none");
    const fill = () => {
      $$("#tpl-box [data-k]").forEach((el) => {
        const k = el.dataset.k, v = getK(k);
        if (el.classList.contains("seg")) {
          const cur = k.endsWith(".mode") ? partMode(k.split(".")[0]) : k.endsWith(".bold") ? (v ? "1" : "0") : String(v);
          $$("button", el).forEach((b) => b.classList.toggle("on", b.dataset.v === cur));
        } else if (el.type === "checkbox") el.checked = !!v;
        else if (el.type === "color") el.value = isBrand(k, v) ? curBrand() : /^#[0-9a-f]{6}$/i.test(v || "") ? v : "#888888";
        else if (document.activeElement !== el) el.value = v ?? "";
      });
      $$("#tpl-box [data-kc]").forEach((el) => {
        const raw = getK(el.dataset.kc) || "", br = isBrand(el.dataset.kc, raw), v = raw.toUpperCase();
        $$("button[data-c]", el).forEach((b) => b.classList.toggle("on", b.dataset.c === "brand" ? br : !br && b.dataset.c.toUpperCase() === v));
      });
      paintBrand();
      $$("#tpl-box [data-out]").forEach((el) => { el.textContent = `${getK(el.dataset.out)}${el.dataset.unit}`; });
      ["top", "bottom"].forEach((part) => {
        const m = partMode(part);
        $$(`#tpl-box [data-show^="${part}:"]`).forEach((x) => { x.hidden = x.dataset.show !== `${part}:${m}`; });
        const bl = $(`[data-bgl="${part}"]`);
        if (bl) bl.textContent = deco[part].bg === "lines" ? "선 색" : "배경색";
        $(`[data-kc="${part}.bgc"]`).closest(".dc-row").style.opacity = deco[part].bg === "none" ? ".45" : "";
      });
      ["border", "twm", "mid"].forEach((g) => {
        const on = !!deco[g].on;
        $$(`#tpl-box [data-k^="${g}."]`).forEach((el) => { if (el.type !== "checkbox") el.closest(".dc-row, .field, .seg")?.classList.toggle("dc-off", !on); });
      });
      const dots = { tb: partMode("top") === "text" || partMode("bottom") === "text", border: deco.border.on, wm: deco.twm.on || !!cfg.wm_enabled, mid: deco.mid.on };
      $$("#tpl-tabs [data-tab]").forEach((x) => { const d = $(".tpl-dot", x); if (d) d.hidden = !dots[x.dataset.tab]; });
    };
    // 미리보기에 저장 전 값을 모두 함께: 꾸미기(d) + 대표색 + 로고 위치·크기(wm) + 이름표 글자
    const q = () => `${encodeURIComponent(JSON.stringify(deco))}&${new URLSearchParams({ brand: brandC, wm: JSON.stringify(wm), wm_text: $("#t-wm")?.value || "" })}`;
    let dTimer = null, dSeq = 0;
    const load = async (url, img, errEl, after) => {
      const my = ++dSeq;
      try {
        const r = await fetch(url);
        if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.error || "미리보기를 그리지 못했습니다"); }
        const blob = await r.blob();
        if (my < dSeq - 20) return;
        const old = img.dataset.url;
        img.dataset.url = URL.createObjectURL(blob);
        img.src = img.dataset.url;
        if (old) URL.revokeObjectURL(old);
        if (errEl) errEl.textContent = "";
        after?.(r);
      } catch (err) { if (errEl) errEl.textContent = err.message; }
    };
    const decoPrev = (now) => {
      clearTimeout(dTimer);
      dTimer = setTimeout(() => {
        const cur = this._tplTab || "price";
        if (cur === "border" || cur === "twm" || cur === "wm") {
          const box = $(`#tpl-box [data-thumb="${cur === "border" ? "border" : "twm"}"]`);
          if (!box) return;
          const role = $("[data-role] .on", box)?.dataset.v || "rep";
          const url = `/api/stores/${s.id}/deco/thumb.jpg?role=${role}&d=${q()}&_=${Date.now()}`;
          const [big, small] = $$(".dp-img", box);
          load(url, big, $("[data-err]", box), (r) => {
            small.src = big.src;
            $("[data-note]", box).textContent = r.headers.get("X-Deco-Real") === "1" ? "이 스토어 상품 사진으로 그려 본 그림입니다." : "이 스토어 상품 사진이 없어 예시 그림으로 그렸습니다.";
          });
        } else if (cur === "tb") {
          ["top", "bottom"].forEach((part) => {
            if (partMode(part) !== "text") return;
            const img = $(`[data-band="${part}"]`), err = $(`[data-err="${part}"]`);
            if (!deco[part].title && !deco[part].body) { img.removeAttribute("src"); img.hidden = true; err.textContent = "제목이나 본문을 적으면 그림이 만들어집니다 (비어 있으면 아무것도 안 붙음)."; $(`[data-size="${part}"]`).textContent = ""; return; }
            img.hidden = false;
            load(`/api/stores/${s.id}/deco/band.jpg?part=${part}&d=${q()}`, img, err, (r) => {
              const kb = Math.round(+(r.headers.get("X-Deco-Bytes") || 0) / 1024);
              $(`[data-size="${part}"]`).textContent = `${(r.headers.get("X-Deco-Size") || "").replace("x", " × ")} · JPG ${kb}KB`;
            });
          });
        } else if (cur === "mid") {
          load(`/api/stores/${s.id}/deco/mid.jpg?d=${q()}`, $("#dc-mid-img"), $('[data-err="mid"]'));
        }
        if (cur === "wm" && !now) prev();   // 로고 미리보기에도 글자 워터마크·테두리가 함께 보이므로
      }, now ? 0 : 250);
    };
    const onChange = (el) => {
      const k = el.dataset.k;
      if (!k) return;
      if (el.type === "checkbox") setK(k, el.checked);
      else if (el.type === "range") setK(k, +el.value);
      else setK(k, el.type === "color" ? el.value.toUpperCase() : el.value);
      fill(); decoPrev();
    };
    body.addEventListener("input", (e) => { if (e.target.dataset?.k) onChange(e.target); });
    body.addEventListener("change", (e) => { if (e.target.dataset?.k && e.target.type === "checkbox") onChange(e.target); });
    body.addEventListener("click", (e) => {
      const sb = e.target.closest(".seg[data-k] button");
      if (sb) {
        const k = sb.closest(".seg").dataset.k;
        setK(k, k.endsWith(".bold") ? sb.dataset.v === "1" : sb.dataset.v);
        fill(); decoPrev(); return;
      }
      const c = e.target.closest("[data-kc] button[data-c]");
      if (c) { setK(c.closest("[data-kc]").dataset.kc, c.dataset.c); fill(); decoPrev(); return; }
      const an = e.target.closest("[data-angle]");
      if (an) { setK("twm.angle", +an.dataset.angle); fill(); decoPrev(); return; }
      const rb = e.target.closest("[data-role] button");
      if (rb) { $$("button", rb.parentNode).forEach((x) => x.classList.toggle("on", x === rb)); decoPrev(true); return; }
      const full = e.target.closest("[data-full]");
      if (full) {   // 100% 크기 (실제 1000px 그림 그대로, 스크롤)
        const src = $(".dp-img", full.closest(".dthumb")).src;
        if (!src) return;
        const ov = document.createElement("div");
        ov.className = "tpl-zoom";
        ov.innerHTML = `<div class="iz-bar"><b>100% 크기 (실제 올라가는 그림)</b><span class="iz-btns"><button type="button" class="btn sm" data-iz="x">닫기 ✕</button></span></div>
          <div class="iz-img dc-full"><img src="${src}" alt=""></div>`;
        const close = () => { ov.remove(); document.removeEventListener("keydown", key, true); };
        const key = (ev) => { if (ev.key === "Escape") { ev.stopPropagation(); close(); } };
        ov.addEventListener("click", (ev) => { if (ev.target.closest("[data-iz]") || !ev.target.closest(".iz-img img")) close(); });
        document.addEventListener("keydown", key, true);
        document.body.appendChild(ov);
      }
    });
    fill();
    showTab(tab);
    body.addEventListener("click", async (e) => {
      if (e.target.id === "t-addr-load") {
        e.target.disabled = true; e.target.textContent = "불러오는 중";
        try {
          const list = (await bgTask(App.api(`/api/stores/${s.id}/addresses?bg=1`))).rows;
          $("#t-addr", body).innerHTML = list.length ? list.map((a) => `<div class="addr-row">
              <span class="code">${a.id}</span><b>${esc(a.name || "이름 없음")}</b>${a.overseas ? '<span class="flag warn">해외</span>' : ""}
              <span class="muted small">${esc(ADDR_TYPE[a.type] || a.type)} · ${esc(a.address)}</span>
              <span class="addr-use"><button type="button" class="btn sm" data-addr="t-ship" data-id="${a.id}">출고지로</button>
              <button type="button" class="btn sm" data-addr="t-ret" data-id="${a.id}">반품지로</button></span></div>`).join("")
            : '<p class="muted">주소록이 비어 있습니다. 판매자센터 → 판매자 정보 → 주소록에서 먼저 등록하세요.</p>';
        } catch (err) {
          $("#t-addr", body).innerHTML = `<p class="c-err small">${esc(err.message)}<br>불러오지 못하면 판매자센터 주소록의 번호를 직접 넣어도 됩니다.</p>`;
        }
        e.target.disabled = false; e.target.textContent = "네이버 주소록 불러오기";
      }
      const pick = e.target.closest("[data-addr]");
      if (pick) { $(`#${pick.dataset.addr}`, body).value = pick.dataset.id; App.toast(`${pick.textContent.replace("로", "")}: ${pick.dataset.id}번 (저장을 눌러야 적용)`); }
    });
    body.addEventListener("change", async (e) => {
      const inp = e.target.closest("[data-up]");
      if (!inp) return;
      const keep = this._tplSnap(body);
      this._tplDecoKeep = deco; this._tplBrandKeep = brandC;
      const advice = [];
      // 여러 장을 한 번에 골라도 파일 이름의 숫자 순서대로 (예: 상단_1, 상단_2, … 상단_10) — 올린 순서 = 상세에 붙는 순서
      const files = [...inp.files].sort((a, b) => a.name.localeCompare(b.name, "ko", { numeric: true, sensitivity: "base" }));
      for (const f of files) {
        const fd = new FormData(); fd.append("file", f); fd.append("part", inp.dataset.up);
        try {
          const r = await App.api(`/api/stores/${s.id}/template/image`, { method: "POST", body: fd });
          (r.advice || []).forEach((a) => advice.push(`${f.name}: ${a}`));
        } catch (err) { App.toast(err.message, true); }
      }
      if (advice.length) App.toast("올렸습니다 — 확인해 보세요: " + advice.slice(0, 3).join(" · ") + (advice.length > 3 ? " …" : ""), true);
      await this.template(s);
      this._tplRestore(keep);
    });
    body.addEventListener("click", async (e) => {
      const z = e.target.closest("[data-zoom]");
      if (z) {   // 상단·하단 이미지 크게 보기 (같은 칸 이미지를 순서대로 넘겨 볼 수 있음)
        const part = z.dataset.zoom, list = t[part] || [];
        let i = +z.dataset.i;
        const ov = document.createElement("div");
        ov.className = "tpl-zoom";
        const paint = () => {
          ov.innerHTML = `<div class="iz-bar"><b>${part === "top" ? "상세 상단" : "상세 하단"} ${i + 1} / ${list.length}</b><span class="muted">${esc(list[i].replace(/^(top|bottom)_\d+_/, ""))}</span>
            <span class="iz-btns">${list.length > 1 ? '<button type="button" class="btn sm" data-iz="-1">◀ 이전</button><button type="button" class="btn sm" data-iz="1">다음 ▶</button>' : ""}
            <button type="button" class="btn sm" data-iz="x">닫기 ✕</button></span></div>
            <div class="iz-img"><img src="/api/stores/${s.id}/template/image/${encodeURIComponent(list[i])}" alt=""></div>`;
        };
        const close = () => { ov.remove(); document.removeEventListener("keydown", key, true); };
        const go = (d) => { i = (i + d + list.length) % list.length; paint(); };
        const key = (ev) => {
          if (ev.key === "Escape") { ev.stopPropagation(); close(); }
          else if (ev.key === "ArrowRight") go(1); else if (ev.key === "ArrowLeft") go(-1);
        };
        ov.addEventListener("click", (ev) => {
          const b = ev.target.closest("[data-iz]");
          if (b) { if (b.dataset.iz === "x") close(); else go(+b.dataset.iz); return; }
          if (!ev.target.closest(".iz-img img") && !ev.target.closest(".iz-bar")) close();   // 바깥을 누르면 닫힘
        });
        document.addEventListener("keydown", key, true);
        paint();
        document.body.appendChild(ov);
        return;
      }
      const d = e.target.closest("[data-del]");
      if (!d) return;
      const keep = this._tplSnap(body);
      if (!confirm(`이 이미지를 템플릿에서 지울까요?\n(${d.dataset.del})\n\n지운 이미지는 앞으로 올리는 상품부터 빠집니다.`)) return;
      this._tplDecoKeep = deco; this._tplBrandKeep = brandC;
      try { await App.api(`/api/stores/${s.id}/template/image/${encodeURIComponent(d.dataset.del)}`, { method: "DELETE" }); }
      catch (err) { return App.toast(err.message, true); }
      await this.template(s);
      this._tplRestore(keep);
    });
  },
  /* 템플릿 창에 적던 값 (저장 전) — 이미지를 넣거나 지워 창을 다시 그려도 그대로 */
  _tplSnap(box) {
    const v = {};
    $$("[name], [id]", box).forEach((el) => {
      if (!/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) || el.type === "file") return;
      v[el.name || "#" + el.id] = el.type === "checkbox" || el.type === "radio" ? el.checked : el.value;
    });
    return v;
  },
  _tplRestore(v) {
    const box = $("#m-body");
    if (!box) return;
    $$("[name], [id]", box).forEach((el) => {
      const k = el.name || "#" + el.id;
      if (!(k in v) || el.type === "file" || !/^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName)) return;
      if (el.type === "checkbox" || el.type === "radio") el.checked = v[k]; else el.value = v[k];
    });
  },

  edit(s) {
    const isNew = !s.id;
    App.openModal({
      title: isNew ? "스토어 추가" : `${s.name} 수정`,
      body: `<div class="form">
        <div class="two">
          <label class="field">스토어 이름<input name="name" value="${esc(s.name || "")}" autofocus></label>
          <label class="field">코드 <span class="muted">(판매자 관리코드 앞자리, 예: S07)</span><input name="code" value="${esc(s.id ? s.code : "")}" placeholder="비우면 S+번호"></label>
        </div>
        <label class="field">사업자 <span class="muted">(사업자 하나에 스토어 최대 3개)</span><select name="business_id"><option value="">사업자 없음</option>
          ${(this.biz || []).map((b) => `<option value="${b.id}" ${b.id === s.business_id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select></label>
        <label class="field">스토어 주소<input name="store_url" value="${esc(s.store_url || "")}" placeholder="https://smartstore.naver.com/mystore"></label>
        <div class="two">
          <label class="field">애플리케이션 ID<input name="client_id" value="${esc(s.client_id || "")}"></label>
          <label class="field">애플리케이션 시크릿<input name="client_secret" type="password" placeholder="${s.has_keys ? "저장됨 · 바꿀 때만 입력" : ""}"></label>
        </div>
        <div class="two">
          <label class="field">A/S 전화번호 <span class="muted">(비우면 설정의 기본값)</span><input name="as_phone" value="${esc(s.as_phone || "")}"></label>
          <label class="field">수입사 <span class="muted">(원산지 수입사 칸 · 비우면 설정의 틀, 기본 '${esc(App.state.settings.importer_template || "")}')</span><input name="importer" value="${esc(s.importer || "")}" placeholder="${esc((App.state.settings.importer_template || "").replace("{store}", s.name || "스토어"))}"></label>
        </div>
        <div class="field">상품 한도 <span class="muted">(네이버에 둘 수 있는 상품 수 · 정하지 않으면 남은 자리를 세지 않고 막지 않음)</span>
          <div class="cap-pick" role="radiogroup" aria-label="상품 한도">${[...CAP_LEVELS, CAP_NONE].map(([v, c, t]) =>
            `<label style="--lc:${c};--lt:${t}"><input type="radio" name="capacity" value="${v}" ${v === (s.capacity || 0) ? "checked" : ""}><span>${v ? num(v) : "정하지 않음"}</span></label>`).join("")}</div></div>
        <label class="field">판매자센터 크롬 프로필 <span class="muted">(그 프로필에 이 스토어 계정으로 로그인해 두면 '판매자센터' 버튼이 이 계정으로 바로 열림)</span>
          <span class="cp-row"><select name="chrome_profile" id="s-cp"><option value="">정하지 않음 (지금 브라우저로 열기)</option>
            ${s.chrome_profile ? `<option value="${esc(s.chrome_profile)}" selected>${esc(s.chrome_profile)}</option>` : ""}</select>
            <span class="muted small" id="s-cp-note">크롬 프로필 불러오는 중…</span></span></label>
        <label class="check"><input type="checkbox" name="enabled" ${s.enabled ? "checked" : ""}> 사용 (끄면 새 계획에서 빠짐)</label>
        ${isNew ? "" : `<label class="check"><input type="checkbox" name="auto_paused" ${s.auto_paused ? "checked" : ""}> 이 스토어 자동 작업 멈춤
          <span class="muted small">(켜면 업스타가 이 스토어로는 아무것도 보내지 않음 — 남은 건은 '자동 작업 멈춤(스토어 설정)' 대기)</span></label>
        <div class="row" style="gap:8px;align-items:center"><button type="button" class="btn sm" id="s-tokchk">토큰 규격 점검</button>
          <span class="muted small">최근 토큰 발급 요청이 네이버 표준 규격인지 봄 (쓸 토큰이 있으면 새로 발급하지 않음)</span></div>`}
      </div>`,
      buttons: [
        ...(isNew ? [] : [{ label: "삭제", danger: true, confirm: `'${esc(s.name)}' 스토어를 지웁니다.`, onClick: async () => {
          try { await App.api(`/api/stores/${s.id}`, { method: "DELETE" }); await this.load(); }
          catch (e) { App.toast(e.message, true); return false; }
        } }]),
        { label: "취소" },
        { label: "저장", primary: true, onClick: async (b) => {
          const v = { id: s.id };
          $$("input, select, textarea", b).forEach((x) => { if (x.name && (x.type !== "radio" || x.checked)) v[x.name] = x.type === "checkbox" ? x.checked : x.value; });
          try { await App.api("/api/stores", { json: v }); await this.load(); App.refreshState(); }
          catch (e) { App.toast(e.message, true); return false; }
        } },
      ],
    });
    $("#s-tokchk")?.addEventListener("click", () => this.tokenCheck(s));
    App.api("/api/chrome/profiles").then((r) => {
      const sel = $("#s-cp"), note = $("#s-cp-note");
      if (!sel) return;
      const have = new Set([...sel.options].map((o) => o.value));
      for (const p of r.profiles) {
        if (have.has(p.dir)) { sel.querySelector(`option[value="${CSS.escape(p.dir)}"]`).textContent = `${p.name}${p.email ? " · " + p.email : ""} (${p.dir})`; continue; }
        sel.insertAdjacentHTML("beforeend", `<option value="${esc(p.dir)}">${esc(p.name)}${p.email ? " · " + esc(p.email) : ""} (${esc(p.dir)})</option>`);
      }
      note.textContent = !r.chrome ? "크롬을 찾지 못함 (설정 → API 키 → 크롬 위치)" : r.profiles.length ? `프로필 ${r.profiles.length}개` : "크롬 프로필이 없습니다 — 크롬에서 프로필을 먼저 추가하세요";
    }).catch(() => { const n = $("#s-cp-note"); if (n) n.textContent = ""; });
  },

  /* 스토어 하나 최신화: 올린 지 N일 넘은 판매 중 복사본(잠금 제외)을 지우고 다시 올린다 */
  refresh(s) {
    const count = async (days) => {
      const base = { store_id: s.id, status: "live", size: 1, ...(days ? { age_days: days } : {}) };
      const [all, open] = await Promise.all([
        App.api(`/api/listings?${new URLSearchParams(base)}`),
        App.api(`/api/listings?${new URLSearchParams({ ...base, locked: 0 })}`),
      ]);
      return { all: all.total, open: open.total };
    };
    const go = async (b) => {
      const days = $("#rf-days", b).value;
      try {
        const r = await App.api("/api/listings/schedule", { json: { store_id: s.id, op: "refresh", ...(days ? { age_days: days } : {}) } });
        if (!r.scheduled) { App.toast("최신화할 건이 없습니다."); return; }
        if (r.started) { App.run = await App.api("/api/run"); App.toast(`${s.name}: ${num(r.scheduled)}건 최신화를 시작했습니다` + (r.behind ? " — 이 스토어가 처리 중이라 그 차례 뒤에 붙였습니다." : r.joined ? " — 다른 스토어와 함께 처리합니다." : ".")); }
        else if (r.error) App.toast(`시작하지 못했습니다 (다시 누르면 다시 시도): ${r.error}`, true);
        App.go(`#listings?store_id=${s.id}`);
      } catch (e) { App.toast(e.message, true); return false; }
    };
    App.openModal({
      title: `${s.name} 최신화`,
      body: `<p class="muted small">이 스토어의 판매 중 복사본을 네이버에서 지우고 같은 내용으로 다시 올립니다. 회차가 1 오르고 관리코드 끝 숫자가 바뀝니다.
        <b>잠긴 복사본(판매 이력·직접 잠금)은 빠집니다.</b> 판매 이력 확인(판매 현황 파일·확인 완료)이 유효 시간 안이어야 지웁니다.</p>
        <label class="field">대상<select id="rf-days">
          <option value="30">올린 지 30일 넘은 것</option><option value="60">60일 넘은 것</option>
          <option value="90">90일 넘은 것</option><option value="7">7일 넘은 것</option><option value="">판매 중 전체</option></select></label>
        <div class="plan-sum" id="rf-sum">세는 중…</div>
        <div class="notice" id="rf-nv" style="margin-top:8px">네이버 상태 확인 기록을 보는 중…</div>`,
      buttons: [{ label: "취소" }, { label: "최신화 시작", primary: true, onClick: (b) => go(b) }],
    });
    const upd = async () => {
      const days = $("#rf-days").value;
      const c = await count(days);
      $("#rf-sum").innerHTML = `최신화 <b>${num(c.open)}건</b>` + (c.all - c.open ? ` · 잠금으로 빠지는 것 ${num(c.all - c.open)}건` : "");
      App.nvNote($("#rf-nv"), { store_id: s.id, status: "live", ...(days ? { age_days: days } : {}) });
    };
    $("#rf-days").addEventListener("change", upd);
    upd();
  },

  bulk() {
    App.openModal({
      title: "여러 스토어 한 번에 추가",
      wide: true,
      body: `<p class="muted small">한 줄에 스토어 하나. <b>이름, 애플리케이션 ID, 시크릿, 스토어 주소, A/S 전화, 코드</b> 순서로 쉼표나 탭으로 구분합니다.
        엑셀에서 여섯 칸을 복사해 붙여 넣어도 됩니다. 같은 이름의 스토어가 있으면 채운 값만 바꿉니다.</p>
        <textarea id="bulk" rows="12" autofocus spellcheck="false" placeholder="제1스토어, abcd1234, $2a$04$xxxx, https://smartstore.naver.com/store1, 010-1234-5678"></textarea>`,
      buttons: [{ label: "취소" }, { label: "추가", primary: true, onClick: async (b) => {
        try {
          const r = await App.api("/api/stores/bulk", { json: { text: $("#bulk", b).value } });
          App.toast(`새로 ${r.added}곳, 바꾼 곳 ${r.updated}곳`);
          await this.load(); App.refreshState();
        } catch (e) { App.toast(e.message, true); return false; }
      } }],
    });
  },

  /* 이 스토어 연결 확인이 뒤에서 도는 중인가 (모두 연결 확인 포함) */
  testing(id) {
    return (App.state?.tasks || []).some((t) => t.status === "running" && (t.kind === `storetest_${id}` || t.kind === "storetest_all"));
  },

  /* 연결 확인: 뒤에서 돌림 — 버튼은 바로 돌아오고 진행(읽은 상품 수 / 전체)은 오른쪽 아래, 끝나면 카드를 새로 */
  async test(s, btn) {
    btn.disabled = true;
    btn.textContent = "확인 중…";
    try {
      const r = await App.api(`/api/stores/${s.id}/test`, { json: {} });
      App.taskSeen[r.task] = "running";
      await App.refreshState();
      const card = btn.closest(".sc");
      const chk = card && $(".sc-line .chk", card);
      if (chk) { chk.className = "chk busy"; chk.textContent = "⟳ 연결 확인 중…"; chk.title = "진행은 오른쪽 아래"; }
    } catch (e) { App.toast(`${s.name}: ${e.message}`, true); btn.disabled = false; btn.textContent = "연결 확인"; }
  },

  async testAll(btn) {
    btn.disabled = true;
    try {
      const r = await App.api("/api/stores/test_all", { json: {} });
      App.taskSeen[r.task] = "running";
      await App.refreshState();
      App.toast("모두 연결 확인을 시작했습니다 — 진행은 오른쪽 아래");
      this.render();
    } catch (e) { App.toast(e.message, true); }
    btn.disabled = false;
  },

  /* 연결 확인이 끝남 (taskFinished가 결과·오류를 알림으로 보여 줌) → 카드 새로, 모두 연결 확인에서 실패가 있으면 창으로 */
  async afterTest(t) {
    await this.load();
    if (t.kind === "storetest_all" && t.status === "done" && t.result?.bad?.length) {
      App.openModal({ title: "모두 연결 확인 결과", body: `<p>연결됨 ${num(t.result.ok)}곳 · 실패 ${t.result.bad.length}곳</p><ul>${t.result.bad.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`, buttons: [{ label: "닫기" }] });
    }
  },
});
