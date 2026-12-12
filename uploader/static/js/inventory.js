/* 원본 상품 (인벤토리): 가지고 있는 원본 DB 전체. 원본은 바꾸지 않고, 걸러서 골라 → 다른 스토어로 복사 */
"use strict";

/* 원본을 넣은 방법(3가지)·올린 파일 이름 */
const IMP_METHOD = { collect: "수집 상품 넣기", ready: "상품명 완성 상품 넣기", adopt: "판매 중 상품 연결" };
function impLine(m) {
  if (!m) return '<span class="muted">기록 없음 (예전 버전에서 넣음)</span>';
  const how = (IMP_METHOD[m.method] || "수집 상품 넣기") + (m.via ? ` (${esc(m.via)})` : "") + (m.store_name ? ` · ${esc(m.store_name)}` : "");
  return `<b>${how}</b> · <span title="올린 파일 이름">${esc(m.file || m.file_name || "")}</span> <span class="muted small">${ymd(m.created_at)} ${when(m.created_at).split(" ")[1] || ""}</span>`;
}

/* 복사본 한 줄의 칸 모양 (원본 줄 칸·①② 줄·복사본 줄·상세 복사본 탭에서 같은 글자)
   up 올라감 = 네이버에 상품번호 있음(최신화·내리기 대기도) / copy 복사만 됨 = 업스타에만 / fail 실패 = 올리다 실패, 네이버에 없음 / del 내림 = 칸 비움 */
const KIND = {
  up: { tag: "● 올라감", slot: "올라감", name: "올라감", tip: "네이버에 올라가 있음 (상품번호 있음)" },
  copy: { tag: "◌ 복사만 됨", slot: "복사만 됨", name: "복사만 됨", tip: "업스타에만 있음 · 아직 네이버에 안 올림" },
  fail: { tag: "✕ 실패", slot: "실패", name: "실패 · 안 올라감", tip: "올리다 실패 · 네이버에 없음" },
  del: { tag: "— 내림", slot: "내림", name: "내림", tip: "네이버에서 내림 (칸 비움)" },
};
const kindTag = (k) => `<span class="ktag ${k}" title="${KIND[k].tip}">${KIND[k].tag}</span>`;
const COPY_TILE_OLD = { 0: "none", 1: "one", 2: "two" };   // 예전 주소(copies=0/1/2)

/* 위 숫자 칸: 전체 / 복사·업로드(원본마다 딱 한 칸 — 네 칸을 더하면 전체) / 검수·문제(따로 셈, 겹칠 수 있음) */
function invTiles(c, active) {
  const mp = (k, t) => `<span class="it-mp ${k}">${t}</span>`;
  const tl = (key, col, nm, mps, ds, sub) => `<button class="it-tile ${active === key ? "on" : ""}" data-filter="${key}" style="--c:${col}">
    <span class="t1"><span class="nm">${nm}</span></span><span class="t1"><span class="num">${num(c[key] || 0)}</span><span class="it-mps">${mps}</span></span>
    <span class="ds">${ds}</span><span class="sub">${sub || "&nbsp;"}</span></button>`;
  const qc = (key, col, nm) => `<button class="it-chip ${active === key ? "on" : ""}" data-filter="${key}"><i style="background:${col}"></i>${nm} <b>${num(c[key] || 0)}</b></button>`;
  const parts = ["cp_none", "cp_copied", "cp_one", "cp_two"].map((k) => c[k] || 0);
  const same = parts.reduce((a, b) => a + b, 0) === (c.all_ || 0);
  return `<button class="it-all ${active === "all" ? "on" : ""}" data-filter="all"><span class="l">전체</span><span class="v">${num(c.all_ || 0)}</span><span class="s">원본 상품 수</span></button>
    <div class="it-grp"><div class="it-grp-h"><span><b>복사·업로드</b> — 원본마다 딱 한 칸에 들어감</span>
      <span class="it-sum ${same ? "" : "bad"}" title="네 칸을 더하면 전체와 같아야 합니다">${parts.map(num).join(" + ")} = 전체 ${num(c.all_ || 0)} ${same ? "✓" : "✕"}</span></div>
      <div class="it-row">
        ${tl("cp_none", "var(--muted)", "복사 안 함", mp("empty", "빈 칸") + mp("empty", "빈 칸"), "복사본이 하나도 없음")}
        ${tl("cp_copied", "var(--info)", "복사만 됨", mp("copy", "◌ 복사만") + mp("fail", "✕ 실패"), "복사본은 있지만 네이버엔 0곳",
          `그중 실패만 있는 것 <b>${num(c.cp_failonly || 0)}</b>`)}
        ${tl("cp_one", "color-mix(in srgb, var(--ok) 55%, var(--panel))", "1곳 올라감", mp("up", "● 올라감") + mp("copy", "◌") + '<span class="or">/</span>' + mp("empty", "·"), "네이버에 1곳 올라가 있음",
          `남은 칸: 복사만 됨 <b>${num(c.cp_one_copy || 0)}</b> · 빈 칸 <b>${num(c.cp_one_empty || 0)}</b>`)}
        ${tl("cp_two", "var(--ok)", "2곳 올라감", mp("up", "● 올라감") + mp("up", "● 올라감"), "네이버에 2곳 모두 올라감")}
      </div></div>
    <div class="it-chips"><b>검수·문제</b>
      ${qc("eye_done", "var(--ok)", "검수 완료")}${qc("eye_todo", "var(--muted)", "미검수 (새로 못 올림)")}
      ${qc("warn", "var(--warn)", "경고 있음")}${qc("invalid", "var(--err)", "오류 (고쳐야 함)")}
      <span class="it-note">위 분류와 따로 셈 (겹칠 수 있음)</span></div>`;
}

/* 원본 줄 아래: 후보상품명 ①·②번 칸 — 칸마다 이름(출처)과 올라간 스토어·상태, 또는 비어 있음 */
const SLOT_NO = ["①", "②", "③", "④", "⑤"];
function aiNamesLine(p) {
  const KW = { pending: "AI 키워드 받는 중", retry: "AI 키워드 실패", invalid: "업스타 기준상품명이 바뀌어 다시 받아야 함" };
  const slots = p.slots || [];
  if (!slots.length) return "";
  const kw = p.kw_status && KW[p.kw_status] ? `<div class="muted small">${KW[p.kw_status]}</div>` : "";
  return `<div class="ai-names">${slots.map((n) => `<div class="ai-name ${n.code ? "used" : n.name ? "free" : "none"}" title="${esc(n.name || "비어 있음")}">
    <b>${SLOT_NO[n.no - 1] || n.no}</b>${n.name ? `<span class="an-org">${esc(n.origin)}</span><span class="an-text">${esc(n.name)}</span>`
      : `<span class="an-text muted">${n.code ? "상품명 변경 필요" : "비어 있음 — 다음 스토어에 올릴 때 AI 키워드로 만듦"}</span>`}
    <span class="an-st ${n.kind || ""}" title="${n.code ? esc(`${n.store} · ${n.status}`) : ""}">${n.code ? `${esc(n.code)} ${KIND[n.kind].name}` : n.name ? "아직 안 씀" : ""}</span></div>`).join("")}
    ${kw}${p.ai_retired ? `<div class="muted small" title="상품명을 다시 바꿔 버린 상품명 — 다시 쓰지 않음">바꿔서 안 쓰는 상품명 ${num(p.ai_retired)}개</div>` : ""}</div>`;
}

/* 상품명 분류 안내 (원본 상품 화면 한켠, 기본 접힘) */
const NAME_GUIDE = `<details class="name-guide card"><summary><b>상품명 분류 안내</b> <span class="muted small">— 펼쳐 보기</span></summary>
  <ul class="small">
    <li><b>타스토어 원본 상품명</b>: 셀업 등으로 가져온 남의 상품명. 절대 올리지 않음</li>
    <li><b>업스타 기준상품명</b>: 원본을 구분하는 상품명. 완전히 같으면 같은 원본</li>
    <li><b>후보상품명①번·②번</b>: 스토어에 실제로 올라가는 상품명 칸. 스토어 1곳당 1칸</li>
    <li><b>ai상품명A·B</b>: AI 키워드로 조립한 상품명. ①·②를 채우는 재료</li>
    <li><b>완성 상품명</b>: 이미 바꿔 둔 상품명(상품명 완성 상품·판매 중 상품 연결). 그대로 ①번</li>
    <li><b>직접 입력 상품명</b>: 직접 적거나 고친 상품명</li></ul>
  <div class="tbl-wrap"><table class="tbl small"><thead><tr><th>넣은 방법</th><th>업스타 기준상품명</th><th>후보상품명①번</th><th>후보상품명②번</th></tr></thead><tbody>
    <tr><td>수집 상품 넣기</td><td>타스토어 원본 상품명</td><td>ai상품명A</td><td>ai상품명B</td></tr>
    <tr><td>판매 중 상품 연결</td><td>완성 상품명 (올라가 있던 상품명)</td><td>완성 상품명</td><td>ai상품명A</td></tr>
    <tr><td>상품명 완성 상품 넣기</td><td>완성 상품명 (바꿔 둔 상품명)</td><td>완성 상품명</td><td>ai상품명A</td></tr></tbody></table></div></details>`;

App.page("inventory", {
  async mount(el, params) {
    this.f = { status: "", copies: "", q: "", price_min: "", price_max: "", store_missing: "", ...params };
    this.f.copies = COPY_TILE_OLD[this.f.copies] || this.f.copies;
    this.tile = this.f.eye ? `eye_${this.f.eye}` : this.f.copies ? "cp_" + this.f.copies : this.f.status || "all";
    this.page = 0;
    this.size = App.pageSize("inventory");
    this.sel = new Set();
    this.selAll = false;
    el.innerHTML = `<div class="page">
      <header class="page-head"><h1>원본 상품</h1>
        <div class="head-actions">
          <button class="btn" id="i-bp" title="역마진 등으로 기준 가격(모든 스토어 손님 가격의 기준)를 엑셀로 고치기 — 판매 중 상품은 네이버 가격만 바로 바꿈">기준 가격 수정</button>
          <button class="btn primary" id="i-eye" title="원본 대표 사진만 그리드로 보며 이상한 상품을 골라 지우기 · 본 쪽은 검수 완료">눈검수</button>
          <button class="btn" id="i-tagman" title="출처 태그(어디서·언제 가져왔는지) 모아 보기·이름 바꾸기·예전 원본에 채우기">출처 태그</button>
          <button class="btn" id="i-catmap" title="엑셀 카테고리를 스마트스토어 카테고리에 맞추기">카테고리 맞추기</button>
          <button class="btn ghost" id="i-revalidate" title="설정이나 카테고리가 바뀐 뒤 전체를 다시 검사">다시 검사</button>
          <a class="btn ghost" href="#bannerscan" id="i-bscan" title="상세 정리에서 빼고 기억한 다른 스토어 상하단 배너가 원본에 남았는지 · 네이버에 이미 올라갔을 가능성">뺀 상하단 전수 조사</a>
        </div></header>
      <div class="put-row">
        <label class="btn primary" title="셀업 등으로 수집한 다른 스토어 상품 — 상품명(타스토어 원본 상품명)은 그대로 두고 업스타에서 ai상품명을 만들어 올림">
          <input type="file" id="i-file" accept=".xlsx,.xlsm,.csv" hidden>
          <svg viewBox="0 0 24 24"><path d="M12 16V4M7 9l5-5 5 5M5 20h14"/></svg>수집 상품 넣기</label>
        <label class="btn primary" title="상품명을 이미 바꿔 둔(아직 안 올린) 상품 — 그 상품명을 그대로 후보상품명①번으로 씀 (AI 비용 없음)">
          <input type="file" id="i-file-ready" accept=".xlsx,.xlsm,.csv" hidden>
          <svg viewBox="0 0 24 24"><path d="M12 16V4M7 9l5-5 5 5M5 20h14"/></svg>상품명 완성 상품 넣기</label>
        <a class="btn" href="#adopt" title="이미 내 스토어에 올라가 있는 상품 — 업로드했던 엑셀과 스토어 상품을 판매자코드로 맞춰 원본 + 판매 중 복사본으로 연결">판매 중 상품 연결</a>
      </div>
      ${NAME_GUIDE}
      <div class="inv-tiles" id="i-tiles"></div>
      <div class="filters-row">
        <div class="search"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/></svg>
          <input id="i-q" placeholder="상품명·판매자코드·카테고리·태그 검색"></div>
        <span class="price-range" title="기준 가격 구간">기준 가격 <input id="i-pmin" type="number" min="0" step="1000" placeholder="최소">원 ~
          <input id="i-pmax" type="number" min="0" step="1000" placeholder="최대">원</span>
        <span class="price-range" title="업스타 기준상품명 글자 수 (띄어쓰기 포함)">상품명 길이 <input id="i-lmin" type="number" min="0" step="1" placeholder="최소">자 ~
          <input id="i-lmax" type="number" min="0" step="1" placeholder="최대">자</span>
        <select id="i-sort" class="sel" title="목록 순서"><option value="">정렬: 넣은 순</option><option value="price_desc">기준 가격 높은 순</option><option value="price_asc">기준 가격 낮은 순</option><option value="len_desc">상품명 긴 순</option><option value="len_asc">상품명 짧은 순</option></select>
        <select id="i-missing" class="sel"><option value="">스토어 조건 없음</option></select>
        <select id="i-next" class="sel" title="칸이 남은 원본 중 다음 스토어에 쓸 후보상품명이 있는지 (없으면 AI 키워드를 받거나 직접 바꿔야 함)">
          <option value="">다음 스토어용 상품명 전체</option><option value="yes">다음 스토어용 상품명 있음</option><option value="no">다음 스토어용 상품명 없음</option></select>
        <select id="i-ai" class="sel" title="AI 키워드·ai상품명(A·B)">
          <option value="">ai상품명 전체</option><option value="free">안 쓴 ai상품명 남음</option><option value="used">ai상품명 다 씀</option>
          <option value="none">AI 키워드 안 받음</option><option value="pending">AI 키워드 받는 중</option><option value="failed">AI 키워드 실패</option><option value="old">예전 지시로 받은 키워드</option></select>
        <select id="i-chem" class="sel" title="생활화학·살생물제 인증 판정">
          <option value="">생활화학 전체</option><option value="hold">생활화학 보류 (화학제품·애매)</option><option value="chemical">화학제품</option>
          <option value="unclear">애매</option><option value="tool">물건 (인증 대상 아님)</option><option value="drop">판매 중 내리고 지우는 중</option></select>
        <span id="i-tag"></span>
        <button class="btn ghost" id="i-reset">조건 지우기</button>
      </div>
      <div class="listbar" id="i-bar"></div>
      <div class="card table-card">
        <div class="cs-legend"><b>복사 칸 보는 법</b>
          <span><span class="cs up"><b>S01</b>올라감</span> 네이버에 올라가 있음</span>
          <span><span class="cs copy"><b>S02</b>복사만 됨</span> 업스타에만 있음 (아직 안 올림)</span>
          <span><span class="cs fail"><b>S03</b>실패</span> 올리다 실패 · 네이버에 없음</span>
          <span class="delnote">내림 = 네이버에서 내려 칸이 빔</span></div>
        <table class="grid inv-grid"><thead><tr>
          <th class="w-check"></th>
          <th class="w-thumb"></th><th>원본 상품</th><th class="w-links">바로 가기</th><th class="w-cat">카테고리</th>
          <th class="w-num">기준 가격</th>
          <th class="w-slots" title="이 원본을 복사한 스토어 칸 (원본당 최대 ${App.state.settings.max_copies}곳). 내린 복사본은 칸 아래에 작게 보입니다. 복사본은 원본 바로 아래 줄에 보입니다">복사 (최대 ${App.state.settings.max_copies}곳)</th>
        </tr></thead><tbody id="i-rows"></tbody></table>
        <div class="pg-foot"><div class="pg" id="i-pager"></div></div>
      </div>
    </div>`;
    $("#i-missing").innerHTML += App.stores.map((s) => `<option value="${s.id}">${esc(s.name)}에 없는 것만</option>`).join("");
    $("#i-missing").value = this.f.store_missing || "";
    $("#i-ai").value = this.f.ai || "";
    $("#i-next").value = this.f.next_name || "";
    $("#i-chem").value = this.f.chem || "";
    $("#i-q").value = this.f.q || "";
    this.tp = new SrcTagPick($("#i-tag"), { onChange: (v, m) => this.setFilter({ src_tag: v, src_tag_mode: m }) });   // 출처 태그 여러 개
    this.tp.set(this.f.src_tag, this.f.src_tag_mode);
    this.bind();
    this.loadTags(true);
    this.onDone = (t) => {
      if (["import", "plan", "revalidate", "ctxkw", "chem", "clean_send", "srctags"].includes(t.kind)) this.load();
      if (["import", "clean_send", "srctags"].includes(t.kind)) this.loadTags(true);
    };
    App.on("task-done", this.onDone);
    await this.load();
  },
  unmount() { App.off("task-done", this.onDone); },

  async loadTags(force) {
    const d = await App.srcTags(force);
    if (!this.tp || !$("#i-tag")) return;
    this.tp.setData(d);
    this.tp.set(this.f.src_tag, this.f.src_tag_mode);
  },

  query() {
    const f = { ...this.f };
    Object.keys(f).forEach((k) => (f[k] === "" || f[k] == null) && delete f[k]);
    if (!f.src_tag || f.src_tag_mode !== "all") delete f.src_tag_mode;   // 출처 태그: 기본은 '하나라도 있음'
    return f;
  },

  async load() {
    const qs = new URLSearchParams({ ...this.query(), page: this.page, size: this.size });
    const res = await App.api(`/api/sources?${qs}`);
    this.rows = res.rows;
    this.total = res.total;
    const c = res.counts || {};
    $("#i-tiles").innerHTML = invTiles(c, this.tile);
    $("#i-rows").innerHTML = res.rows.length ? res.rows.map((p) => this.rowHtml(p)).join("")
      : `<tr class="empty-row"><td colspan="7">${c.all_ ? "조건에 맞는 상품이 없습니다." :
        "아직 원본 상품이 없습니다. 위의 <b>수집 상품 넣기</b>·<b>상품명 완성 상품 넣기</b>를 누르거나 엑셀을 끌어다 놓으세요(수집 상품으로 넣음)."}</td></tr>`;
    this.renderBar();
  },

  pagerOpts() {
    return { page: this.page, size: this.size, total: this.total,
      onPage: (p) => { this.page = p; this.load(); },
      onSize: (n) => { this.size = n; App.savePageSize("inventory", n); this.page = 0; this.load(); } };
  },

  renderBar() {
    const n = this.selAll ? this.total : this.sel.size;
    App.listBar($("#i-bar"), {
      ...this.pagerOpts(), count: n, selAll: this.selAll, what: "원본",
      pageChecked: this.rows.length > 0 && this.rows.every((p) => this.sel.has(p.id)),
      actions: [
        { id: "ctx", label: "AI 키워드 받기", title: "고른 원본마다 AI에게 키워드를 한 번 받아 빈 후보상품명 칸 수만큼 ai상품명(A·B)을 만듦 — 칸이 다 찬 원본은 뺌 (실행 전에 비용 안내)" },
        { id: "copy", label: "다른 스토어로 복사", primary: true },
        "|수정",
        { id: "price", label: "가격 수정", title: "고른 원본의 기준 가격을 직접 입력 / n원 / n% 올리기·내리기 → 모든 스토어 복사본 같이, 판매 중은 네이버 가격만 바로" },
        { id: "edit", label: "일괄 수정", title: "판매자코드 비우기, 재고수(상품·옵션 모두) 바꾸기" },
        { id: "tags", label: "출처 태그 달기·빼기", title: "고른 원본에 어디서·언제 가져왔는지 태그를 달거나 뺌" },
        { id: "custom", label: "맞춤 상품으로 복사", title: "고른 원본 내용 그대로 고객 맞춤 상품 만들기 — 1개면 편집 창, 여러 개(200개까지)면 스토어·가격·출고지·검색 노출을 한꺼번에 (상품명은 그대로, 복사 수에 안 들어감)" },
        { id: "clean", label: "상세 정리로 보내기", title: "고른 원본의 상세를 상세 정리에서 정리(공통 이미지·전화번호·상세 편집) → [원본에 반영]하면 원본 상세만 바뀌고 판매 중 복사본은 네이버 상세만 바꿈" },
        "|검수·판정",
        { id: "eyeon", label: "검수 완료로 표시", title: "고른 원본을 눈검수 없이 검수 완료로 (새로 올릴 수 있게)" },
        { id: "eyeoff", label: "검수 완료 풀기" },
        { id: "category", label: "카테고리 바꾸기", title: "고른 원본의 네이버 카테고리를 직접 정함 (인증 때문에 안 올라가는 카테고리 등) — 그 원본의 모든 복사본에 적용" },
        { id: "chem", label: "생활화학 판정", title: "생활화학·살생물제 인증 대상 카테고리면 물건(→ '인증 대상 아님'으로 올림)·화학제품(→ 보류)·애매를 판정 (애매한 것은 AI)" },
        { id: "chemset", label: "판정 바꾸기", title: "검수한 뒤 물건·화학제품·애매를 직접 정함" },
        "|",
        { id: "delete", label: "삭제", danger: true, title: "휴지통으로 옮김 (휴지통에서 되살리거나 완전히 지울 수 있음)" },
        { id: "chemdel", label: "원본·복사본 모두 삭제", danger: true, title: "원본과 모든 스토어 복사본을 지움 — 네이버에서 판매 중인 복사본은 내린 뒤 지움 (판매 이력·잠금은 남김)" },
      ],
      onPageCheck: (on) => { this.selAll = false; this.rows.forEach((p) => (on ? this.sel.add(p.id) : this.sel.delete(p.id))); this.load(); },
      onAll: () => { this.selAll = true; this.sel.clear(); this.load(); },
      onClear: () => { this.clearSel(); this.load(); },
      onAction: (id) => {
        if (id === "ctx") App.ctxStart(this.target()); if (id === "copy") this.copyModal(); if (id === "delete") this.remove(); if (id === "edit") this.editModal();
        if (id === "category") App.pickCategory({ target: this.target(), what: `고른 원본 ${num(this.selAll ? this.total : this.sel.size)}개`, after: () => this.load() });
        if (id === "tags") this.tagModal();
        if (id === "custom") App.customBulk({ kind: "source", target: this.target(), n: this.targetCount(), ids: this.selAll ? null : [...this.sel], after: () => this.load() });
        if (id === "price") App.priceEdit({ level: "source", target: this.target(), n: this.targetCount(), what: `고른 원본 ${num(this.targetCount())}개`, after: () => this.load() });
        if (id === "clean") App.sendToClean(this.target(), `고른 원본 ${num(this.targetCount())}개`);
        if (id === "eyeon" || id === "eyeoff") App.eyeSet(this.target(), id === "eyeon", `고른 원본 ${num(this.targetCount())}개`, () => this.load());
        if (id === "chem") App.yes("생활화학 판정", CHEM_JUDGE_TXT, { label: "판정 시작" }).then((ok) => ok && App.startTask(App.api("/api/chem/judge", { json: this.target() })));
        if (id === "chemset") App.chemSet(this.target(), `고른 원본 ${num(this.targetCount())}개`, () => this.load());
        if (id === "chemdel") App.chemDelete(this.target(), () => { this.clearSel(); this.load(); });
      },
    });
    App.pagerBar($("#i-pager"), this.pagerOpts());
  },

  rowHtml(p) {
    const cat = (p.category || "").split(">");
    const mx = App.state.settings.max_copies || 2;
    let slots;
    if (!p.valid) slots = `<span class="badge s-fail">오류</span><div class="s-msg err" title="${esc(p.errors[0] || "")}">${esc(p.errors[0] || "")}</div>`;
    else {   // 칸 = 내림 아닌 복사본 (올라감·복사만 됨·실패) + 빈 칸, 내림은 칸 밖에 작게
      const act = p.copies.filter((c) => c.kind !== "del"), gone = p.copies.filter((c) => c.kind === "del");
      const cells = act.map((c) => `<span class="cs ${c.kind}" title="${esc(c.store)} · ${KIND[c.kind].tip} · ${esc(statusLabel(c.status, c.op))} · ${c.round}회차"><b>${esc(c.code)}</b>${KIND[c.kind].slot}</span>`);
      const tip = gone.length ? `빈 칸 — 내린 스토어(${gone.map((c) => c.code).join("·")})로 다시 복사하면 그 줄을 되살림 (새 스토어로 복사할 때는 내림도 원본당 ${mx}곳에 셈)` : "빈 칸 — 다른 스토어로 복사할 수 있음";
      for (let i = act.length; i < mx; i++) cells.push(`<span class="cs empty" title="${esc(tip)}">빈 칸</span>`);
      slots = `<div class="cslots">${cells.join("")}</div>` + (gone.length ? `<div class="delnote" title="네이버에서 내린 복사본 — 칸을 차지하지 않음">내림 ${gone.length} · <s>${gone.map((c) => esc(c.code)).join(" ")}</s> (칸 비움)</div>` : "");
    }
    const rep = p.warnings.filter((w) => w.startsWith("반복:"));   // 같은 단어 3번 이상
    const warn = p.warnings.filter((w) => !w.startsWith("반복:"));   // 금지 키워드·상표 등
    const flags = [
      warn.length ? `<span class="flag warn" title="${esc(warn.join("\n"))}">경고 ${warn.length}</span>` : "",
      rep.length ? `<span class="flag rep" title="${esc(rep.join("\n"))}">반복</span>` : "",
      p.has_video ? `<span class="flag video" title="상세설명에 동영상 있음 (경고 아님)">동영상</span>` : "",
      chemFlag(p), eyeFlag(p),
      p.adopted ? '<span class="flag adopted" title="판매 중 상품 연결로 들어옴 — 업스타 기준상품명 = 올라가 있던 완성 상품명, 기준 가격은 그 스토어 손님 가격">연결함</span>' : "",
    ].join("");
    const on = this.selAll || this.sel.has(p.id);
    return `<tr data-id="${p.id}" class="${on ? "sel" : ""}">
      <td class="w-check" data-stop><input type="checkbox" ${on ? "checked" : ""} ${this.selAll ? "disabled" : ""} aria-label="고르기"></td>
      <td>${img(p.thumb)}</td>
      <td><div class="p-name">${esc(p.name)}</div><div class="p-sub"><span>원본 #${p.id}</span>${p.seller_code ? `<span>${esc(p.seller_code)}</span>` : ""}${flags}${srcTagChips(p.src_tags)}</div>
        ${aiNamesLine(p)}</td>
      <td class="w-links">${goLinks({ sourceId: p.id })}</td>
      <td class="cat-td"><div class="cat">${cat.length > 2 ? `<div class="cat-top">${esc(cat.slice(0, -2).join(" › "))}</div>` : ""}${esc(cat.slice(-2).join(" › "))}</div></td>
      <td class="num">${num(p.price)}원</td>
      <td class="w-slots">${slots}</td></tr>`
      + p.copies.map((c) => this.copyRowHtml(c, p)).join("");
  },

  /* 원본 바로 아래에 붙는 복사본 한 줄 (누르면 그 스토어 복사본으로) */
  copyRowHtml(c, p) {
    const msg = c.status === "fail" || (c.status === "success" && c.message) ? c.message : "";
    const when = c.kind === "del" ? (c.deleted_at ? ` · ${ymd(c.deleted_at)} 내림 (네이버에서 지움)` : "")
      : c.kind !== "up" ? " · 아직 네이버에 없음" : c.registered_at && c.channel_no ? ` · ${ymd(c.registered_at)} 올림 (${age(c.registered_at)})` : "";
    return `<tr class="copy-row k-${c.kind}" data-copy="${c.id}" title="이 스토어의 복사본으로 가기">
      <td></td><td class="copy-arrow">↳</td>
      <td colspan="3"><div class="copy-name"><span class="code">${esc(c.code)}</span> <span class="muted">${esc(c.store)}</span> ${esc(c.name)}</div>
        <div class="p-sub">${esc(c.seller_code || "관리코드는 등록할 때 붙음")} · ${c.round}회차${when}</div></td>
      ${priceCell(c, p.price)}
      <td><div class="stcell">${kindTag(c.kind)}${c.kind === "del" ? "" : statusBadge(c.status, c.op)}${lockFlag(c)}</div>${msg ? `<div class="s-msg ${c.status === "fail" ? "err" : ""}" title="${esc(msg)}">${esc(msg)}</div>` : ""}</td></tr>`;
  },

  target() { return this.selAll ? this.query() : { ids: [...this.sel] }; },
  targetCount() { return this.selAll ? this.total : this.sel.size; },
  clearSel() { this.sel.clear(); this.selAll = false; },

  setFilter(patch) { Object.assign(this.f, patch); this.page = 0; this.clearSel(); this.load(); },

  bind() {
    $("#i-file").addEventListener("change", (e) => { if (e.target.files[0]) App.importSources(e.target.files[0]); e.target.value = ""; });
    $("#i-file-ready").addEventListener("change", (e) => { if (e.target.files[0]) App.importSources(e.target.files[0], "ready"); e.target.value = ""; });
    $("#i-next").addEventListener("change", (e) => this.setFilter({ next_name: e.target.value }));
    $("#i-catmap").addEventListener("click", () => this.catMap());
    $("#i-revalidate").addEventListener("click", () => App.startTask(App.api("/api/sources/revalidate", { json: {} })));
    $("#i-bscan").addEventListener("click", (e) => {   // 출처 태그로 거르고 있으면 그 태그로 조사
      const t = [].concat(this.f.src_tag || []).join(",").split(",").filter((x) => x && x !== "__none__")[0];
      if (t) { e.preventDefault(); App.go(`#bannerscan?tag=${encodeURIComponent(t)}`); }
    });
    $("#i-tiles").addEventListener("click", (e) => {
      const t = e.target.closest("[data-filter]");
      if (!t) return;
      this.tile = t.dataset.filter;
      const k = this.tile;
      this.setFilter({ copies: k.startsWith("cp_") ? k.slice(3) : "", status: ["warn", "invalid"].includes(k) ? k : "", eye: k.startsWith("eye_") ? k.slice(4) : "" });
    });
    let timer;
    const later = (patch) => { clearTimeout(timer); timer = setTimeout(() => this.setFilter(patch), 350); };
    onTyped($("#i-q"), (v) => this.setFilter({ q: v.trim() }), 350);
    $("#i-pmin").addEventListener("input", (e) => later({ price_min: e.target.value }));
    $("#i-pmax").addEventListener("input", (e) => later({ price_max: e.target.value }));
    $("#i-lmin").addEventListener("input", (e) => later({ len_min: e.target.value }));
    $("#i-lmax").addEventListener("input", (e) => later({ len_max: e.target.value }));
    $("#i-sort").addEventListener("change", (e) => this.setFilter({ sort: e.target.value }));
    $("#i-missing").addEventListener("change", (e) => this.setFilter({ store_missing: e.target.value }));
    $("#i-ai").addEventListener("change", (e) => this.setFilter({ ai: e.target.value }));
    $("#i-chem").addEventListener("change", (e) => this.setFilter({ chem: e.target.value }));
    $("#i-bp").addEventListener("click", () => App.basePrice({ after: () => this.load() }));
    $("#i-tagman").addEventListener("click", () => this.tagManager());
    $("#i-eye").addEventListener("click", () => Eye.open({ kind: "source", storeName: "원본 상품", filter: this.query(), after: () => this.load() }));
    $("#i-reset").addEventListener("click", () => {
      $("#i-q").value = $("#i-pmin").value = $("#i-pmax").value = $("#i-lmin").value = $("#i-lmax").value = $("#i-sort").value = ""; $("#i-missing").value = ""; $("#i-ai").value = ""; $("#i-next").value = ""; $("#i-chem").value = ""; this.tp.set("", "");
      this.tile = "all";
      this.setFilter({ status: "", copies: "", q: "", price_min: "", price_max: "", len_min: "", len_max: "", sort: "", store_missing: "", ai: "", next_name: "", chem: "", src_tag: "", src_tag_mode: "", eye: "", adopted: "" });
    });
    $("#i-rows").addEventListener("click", (e) => {
      const cr = e.target.closest("tr[data-copy]");
      if (cr) { App.pages.listings.goto(+cr.dataset.copy); return; }
      const tr = e.target.closest("tr[data-id]");
      if (!tr || e.target.closest("a")) return;   // '원본 ↗' 링크는 그대로 새 창
      const id = +tr.dataset.id;
      if (e.target.closest("[data-stop]")) {
        if (this.selAll) return;
        this.sel.has(id) ? this.sel.delete(id) : this.sel.add(id);
        tr.classList.toggle("sel", this.sel.has(id));
        $("input", tr).checked = this.sel.has(id);
        this.renderBar();
        return;
      }
      this.openSource(id);
    });
  },

  /* 고른 원본에 출처 태그 달기·빼기 */
  async tagModal() {
    const n = this.targetCount();
    const d = await App.srcTags(true);
    App.openModal({
      title: `출처 태그 달기·빼기 · 원본 ${num(n)}개`,
      body: `<div class="form">
        <label class="field">달 태그 <span class="muted small">(쉼표로 여러 개)</span><input id="tg-add" placeholder="예) 경쟁사 A, ${ymdToday()}" autofocus></label>
        <label class="field">뺄 태그 <span class="muted small">(쉼표로 여러 개)</span><input id="tg-rm" placeholder="예) 잘못 단 태그"></label>
        ${d.tags.length ? `<div class="tag-pick" id="tg-pick"><span class="muted small">있는 태그 (누르면 '달 태그'에, Shift+누르면 '뺄 태그'에):</span>
          ${d.tags.slice(0, 60).map((t) => `<button type="button" class="stag ${t.kind === "date" ? "date" : ""}" data-t="${esc(t.tag)}">${esc(t.tag)} <span class="muted">${num(t.count)}</span></button>`).join("")}</div>` : ""}
      </div>`,
      buttons: [{ label: "취소" }, { label: "적용", primary: true, onClick: async (b) => {
        const add = $("#tg-add", b).value.split(","), remove = $("#tg-rm", b).value.split(",");
        try {
          const r = await App.api("/api/srctags/apply", { json: { ...this.target(), add, remove } });
          App.toast(`원본 ${num(r.target)}개 중 ${num(r.count)}개의 출처 태그를 바꿨습니다`);
          this.load(); this.loadTags(true);
        } catch (e) { App.toast(e.message, true); return false; }
      } }],
    });
    $("#tg-pick")?.addEventListener("click", (e) => {
      const t = e.target.closest("[data-t]");
      if (!t) return;
      const inp = $(e.shiftKey ? "#tg-rm" : "#tg-add");
      const cur = inp.value.split(",").map((x) => x.trim()).filter(Boolean);
      if (!cur.includes(t.dataset.t)) cur.push(t.dataset.t);
      inp.value = cur.join(", ");
    });
  },

  /* 출처 태그 모아 보기: 누르면 거르기, 이름 바꾸기·지우기, 예전 원본에 채우기 */
  async tagManager() {
    const d = await App.srcTags(true);
    const row = (t) => `<tr><td><a href="#" data-go-tag="${esc(t.tag)}">${srcTagChips([t.tag])}</a></td><td class="num">${num(t.count)}</td>
      <td class="nowrap"><button class="btn sm" data-ren="${esc(t.tag)}">이름 바꾸기</button> <button class="btn sm danger" data-del="${esc(t.tag)}">지우기</button></td></tr>`;
    App.openModal({
      title: "출처 태그", wide: true,
      body: `<div id="tm-box"><p class="small muted" style="margin:0 0 8px">원본을 어디서·언제 가져왔는지 붙이는 태그입니다 (엑셀 '상품태그'와 다름 — 네이버에 보내지 않음).
          엑셀을 불러올 때(수집 상품 넣기·상세 정리) 적은 태그와 수집 스토어가 붙습니다. 태그를 누르면 그 원본만 보입니다.</p>
        ${d.tags.length ? `<table class="grid"><thead><tr><th>태그</th><th class="w-num">원본</th><th></th></tr></thead><tbody>${d.tags.map(row).join("")}</tbody></table>`
          : '<p class="muted">아직 태그가 없습니다.</p>'}
        <p class="small" style="margin-top:8px">태그 없는 원본 <b>${num(d.none)}개</b></p>
        <div class="card pad" style="margin-top:8px"><b>예전에 불러온 원본에도 채우기</b>
          <div class="cl-row small" style="margin-top:6px"><label class="check"><input type="checkbox" id="tm-store" checked><span>수집 스토어 (엑셀 '수집URL')</span></label>
            <label class="check"><input type="checkbox" id="tm-date" checked><span>처음 불러온 날 (예: ${ymdToday()})</span></label>
            <button class="btn sm" id="tm-fill">채우기</button></div>
          <p class="muted small" style="margin:4px 0 0">있는 태그는 그대로 두고 더하기만 합니다.</p></div></div>`,
      buttons: [{ label: "닫기" }],
    });
    $("#tm-box").addEventListener("click", async (e) => {
      const g = e.target.closest("[data-go-tag]");
      if (g) { e.preventDefault(); App.closeModal(); this.f.src_tag = g.dataset.goTag; this.f.src_tag_mode = ""; await this.loadTags(); this.setFilter({ src_tag: g.dataset.goTag }); return; }
      const rn = e.target.closest("[data-ren]"), dl = e.target.closest("[data-del]");
      if (rn || dl) {
        const old = (rn || dl).dataset.ren || (dl && dl.dataset.del);
        const nw = rn ? prompt(`'${old}' 태그의 새 이름 (모든 원본에서 바뀜)`, old) : "";
        if (rn && (nw === null || nw.trim() === old)) return;
        if (dl && !await App.yes("출처 태그 빼기", `모든 원본에서 '${old}' 태그를 뺄까요? (원본은 그대로)`, { label: "빼기", danger: true })) return;
        try {
          const r = await App.api("/api/srctags/rename", { json: { old, new: (nw || "").trim() } });
          App.toast(`원본 ${num(r.count)}개에서 '${old}' → ${nw ? `'${nw.trim()}'` : "뺌"}`);
          this.f.src_tag = SrcTagPick.parse(this.f.src_tag).filter((t) => t !== old).join(",");   // 고른 태그에서 그 태그만 뺌
          await this.loadTags(true); this.load(); this.tagManager();
        } catch (err) { App.toast(err.message, true); }
      }
      if (e.target.id === "tm-fill") {
        const json = { store: $("#tm-store").checked, date: $("#tm-date").checked };
        if (!json.store && !json.date) return App.toast("채울 것을 골라 주세요.", true);
        App.closeModal();
        App.startTask(App.api("/api/srctags/backfill", { json }));
      }
    });
  },

  editModal() {
    const n = this.targetCount();
    App.openModal({
      title: `원본 일괄 수정 · ${num(n)}개`,
      body: `<div class="form">
        <label class="check"><input type="checkbox" id="e-code" checked><span><b>판매자코드 비우기</b> <span class="muted small">(나중에 일괄로 채울 때. 등록할 때는 프로그램이 스토어별 관리코드를 따로 붙입니다)</span></span></label>
        <label class="check"><input type="checkbox" id="e-stock-on" checked><span><b>재고수 바꾸기</b> · 상품 재고와 <b>옵션 재고 모두</b>
          <input type="number" id="e-stock" min="0" value="1000" class="inline-num" style="width:90px">개로</span></label>
        <p class="muted small">원본 파일을 다시 불러오면 그 파일의 값으로 돌아갑니다. 이미 네이버에 올라간 복사본은 바뀌지 않고, 앞으로 올리는 것부터 적용됩니다.</p></div>`,
      buttons: [{ label: "취소" }, { label: "바꾸기", primary: true, onClick: async (b) => {
        const body = { ...this.target(), clear_seller_code: $("#e-code", b).checked, stock: $("#e-stock-on", b).checked ? $("#e-stock", b).value : "" };
        try {
          const r = await App.api("/api/sources/bulk_edit", { json: body });
          App.toast(`원본 ${num(r.edited)}개를 바꿨습니다`);
          this.load();
        } catch (e) { App.toast(e.message, true); return false; }
      } }],
    });
  },

  /* 원본 삭제: 판매 중 복사본이 있으면 기본은 '네이버에서 내리고 같이 삭제'(= 원본·복사본 모두 삭제) — 고를 수 있게 세 가지로 */
  async remove() {
    const n = this.targetCount();
    const target = this.target();
    let pv = null;
    try { pv = await App.api("/api/chem/delete_preview", { json: target }); } catch (e) { /* 미리 보기 실패 → 판매 중 없는 것처럼 안내 */ }
    const live = pv ? pv.drop_listings || 0 : 0;
    const ok = await App.confirmDanger({
      title: `원본 ${num(n)}개 삭제`,
      body: `<p>고른 원본 <b>${num(n)}개</b>를 <b>휴지통</b>으로 옮깁니다. 그 원본의 <b>모든 스토어 복사본</b>(안 올린 것·내린 것)과 상품명 후보도 함께 옮겨집니다.</p>
        ${live ? `<div class="notice warn" style="margin:6px 0">이 중 원본 <b>${num(pv.drop_sources)}개</b>는 네이버에서 <b>판매 중인 복사본 ${num(live)}건</b>이 있습니다. 어떻게 할까요?</div>
        <div class="del-mode">
          <label class="check"><input type="radio" name="del-mode" value="drop" checked><span><b>판매 중 복사본은 네이버에서 내리고 같이 삭제</b> <span class="muted small">(추천 · = 원본·복사본 모두 삭제)</span>
            <span class="muted small" style="display:block">판매 중 ${num(live)}건을 네이버에서 내린 뒤 원본도 휴지통으로 — 판매 이력 확인·잠금 보호·시간당 한도 멈춤 그대로${pv.kept_sold ? `, 잠긴 줄이 있는 원본 ${num(pv.kept_sold)}개는 원본과 잠긴 줄을 남김` : ""}</span></span></label>
          <label class="check"><input type="radio" name="del-mode" value="skip"><span><b>판매 중 복사본이 있는 원본은 남기기</b>
            <span class="muted small" style="display:block">네이버에 올라가 있지 않은 원본만 휴지통으로 (판매 중인 원본은 그대로 — 먼저 복사본에서 '내리기')</span></span></label>
          <label class="check del-keep"><input type="radio" name="del-mode" value="keep"><span><b>네이버 상품은 그대로 두고 이 프로그램에서만 빼기</b>
            <span class="muted small" style="display:block">판매 중인 복사본도 네이버에서 내리지 않고, 이 프로그램에서만 휴지통으로 (잘못 가져온 상품을 빼고 다시 가져올 때 등)</span></span></label>
        </div>` : `<p class="muted small">네이버에서 판매 중인 복사본은 없습니다.${pv && pv.kept_sold ? ` 판매 이력·잠금이 있는 원본 ${num(pv.kept_sold)}개는 지우지 않습니다.` : ""}</p>`}
        <p class="muted small">휴지통에서 되살리거나 완전히 지울 수 있습니다. 네이버에서 내린 상품은 다시 올려야 합니다.</p>`,
      ok: "삭제합니다",
    });
    const mode = live ? ($("input[name=del-mode]:checked")?.value || "drop") : "skip";
    if (!ok) return;
    const after = () => { this.clearSel(); this.load(); };
    if (mode === "drop") return App._deleteEverywhere(target, after);
    if (mode === "keep") return App._forget({ ...target }, after);
    try {
      const r = await App.api("/api/sources/delete", { json: { ...target, keep_naver: false } });
      App.toast(`원본 ${num(r.moved)}개를 휴지통으로 옮겼습니다`
        + (r.skipped_live ? ` · 네이버에 올라가 있는(또는 처리 중인) 복사본이 있어 남긴 원본 ${num(r.skipped_live)}개` : "")
        + (r.skipped_locked ? ` · 판매 이력·잠금이 있어 남긴 원본 ${num(r.skipped_locked)}개` : ""));
      after(); App.refreshState();
    } catch (e) { App.toast(e.message, true); }
  },

  // ── 다른 스토어로 복사: 고른 원본을 고른 스토어(1~2곳)에 그대로 복사

  async copyModal() {
    const stores = (await App.loadStores()).filter((s) => s.enabled);
    const n = this.targetCount();
    const mx = App.state.settings.max_copies || 2;
    App.openModal({
      title: `다른 스토어로 복사 · 원본 ${num(n)}개`,
      wide: true,
      body: `<div class="form">
        <p class="muted small" style="margin:0">고른 원본을 <b>고른 스토어에 그대로</b> 복사합니다. 스토어는 ${mx}곳까지 고를 수 있습니다.
          원본 하나는 최대 ${mx}곳(내린 스토어는 세지 않음)이라, 이미 그 스토어에 있거나 ${mx}회를 넘는 원본은 빼고 몇 개 뺐는지 알려 드립니다.</p>
        <div class="store-pick">${byBusiness(stores).map(([biz, ss]) => `<div class="sp-group">${esc(biz)}</div>` + ss.map((s) => `
          <label class="sp-row"><input type="checkbox" value="${s.id}">
            <span class="sp-name"><span class="code">${esc(s.code)}</span> ${esc(s.name)}${s.has_keys ? "" : ' <span class="flag warn">키 없음</span>'}</span>
            ${usageBar(s.used, s.capacity)}<span class="sp-free ${s.free < 100 ? "c-err" : "muted"}">남은 자리 ${num(s.free)}</span></label>`).join("")).join("")
          || '<p class="muted">스토어가 없습니다. 스토어 화면에서 먼저 추가하세요.</p>'}</div>
        <label class="check"><input type="checkbox" id="p-eye" checked><span><b>검수 완료한 원본만 복사</b> <span class="muted small" id="p-eye-n"></span></span></label>
        <div class="plan-sum" id="p-sum"></div>
        <p class="muted small">상품명: AI 키워드로 만들어 둔 상품명 후보가 있으면 바로 붙고, 없으면 복사본 화면에서 '상품명 변경 필요'로 보입니다.
          손님 가격 = 기준 가격 × (1 + 받는 스토어 가격 차이 %), 100원 단위 올림.</p></div>`,
      buttons: [{ label: "취소" }, {
        label: "복사하기", primary: true, validate: (b) => ($$(".store-pick input:checked", b).length ? "" : "스토어를 하나 이상 고르세요."), onClick: async (b) => {
          const store_ids = $$(".store-pick input:checked", b).map((x) => +x.value);
          if (!store_ids.length) { App.toast("스토어를 하나 이상 고르세요.", true); return false; }
          const r = await App.startTask(App.api("/api/plans", {
            json: { ...this.target(), store_ids, mode: "all", reviewed_only: $("#p-eye", b).checked },
          }));
          if (r) this.clearSel();
          return !!r;
        },
      }],
    });
    const sum = () => {
      const picked = $$(".store-pick input:checked");
      $$(".store-pick input").forEach((x) => { x.disabled = !x.checked && picked.length >= mx; });
      const names = picked.map((x) => stores.find((s) => s.id === +x.value)?.name).filter(Boolean);
      $("#p-sum").innerHTML = picked.length
        ? `원본 <b>${num(n)}개</b> → <b>${names.map(esc).join(", ")}</b> · 최대 <b>${num(n * picked.length)}건</b> 복사`
        : `복사할 스토어를 고르세요 (최대 ${mx}곳).`;
    };
    $$(".store-pick input").forEach((x) => x.addEventListener("change", sum));
    sum();
    App.api("/api/sources/count", { json: { ...this.target(), eye: "done" } }).then((r) => {
      const el = $("#p-eye-n");
      if (el) el.innerHTML = `· 고른 ${num(n)}개 중 검수 완료 <b>${num(r.count)}</b>개${r.count < n ? ` (미검수 ${num(n - r.count)}개는 빼고 복사 — 끄면 같이 복사되지만 새로 올리지는 않음)` : ""}`;
    }).catch(() => {});
  },

  // ── 원본 상세

  async openSource(id, tab) {
    let d;
    try { d = await App.api(`/api/sources/${id}`); } catch (e) { return App.toast(e.message, true); }
    const self = this;
    App.openDrawer({
      title: d.name, sub: `원본 #${d.id}${d.seller_code ? " · " + d.seller_code : ""} · 기준 가격 ${num(d.price)}원`, tab,
      foot: d.source_url ? `<a class="btn" href="${esc(d.source_url)}" target="_blank" rel="noopener noreferrer">원본 상품 페이지 ↗</a>` : "",
      tabs: [
        { key: "info", label: "정보", render: (b) => self.renderInfo(b, d) },
        { key: "stores", label: `복사본 ${d.listings.filter((l) => l.status !== "deleted").length}/${d.max_copies}`, render: (b) => self.renderListings(b, d) },
        { key: "ctx", label: `AI 키워드 ${d.ctx.usable.length}`, render: (b) => self.renderCtx(b, d) },
        { key: "names", label: `상품명 후보 ${d.names.filter((n) => n.listing_id !== -1).length}`, render: (b) => self.renderNames(b, d) },
        { key: "detail", label: "상세페이지", render: (b) => {
          b.innerHTML = `<iframe class="preview" sandbox referrerpolicy="no-referrer"></iframe>`;
          b.innerHTML = `<p class="muted small" style="margin:0 0 6px">올릴 때 모양 — 사진 사이 틈·추적 그림·표 옵션(→ 옵션표 그림)·기억한 배너를 정리해 보여 줍니다. 스토어 상단·하단은 복사본에서 붙습니다.</p>` + b.innerHTML;
          $("iframe", b).srcdoc = `<meta name="referrer" content="no-referrer"><style>body{margin:0}img{max-width:100%}video,iframe{display:block;margin:0 auto;max-width:100%}</style>` + (d.detail_preview ?? d.detail_html);
        } },
      ],
    });
  },

  renderInfo(b, d) {
    const notes = [];
    if (d.errors.length) notes.push(`<div class="notice err"><b>고쳐야 등록할 수 있어요</b><ul>${d.errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></div>`);
    if (d.warnings.length) notes.push(`<div class="notice warn"><b>확인해 보세요</b><ul>${d.warnings.map((e) => `<li>${esc(e)}</li>`).join("")}</ul></div>`);
    const kv = [["업스타 기준상품명", `<div id="s-name-box"><b id="s-name">${esc(d.name)}</b> <button class="btn sm" id="s-name-edit" title="원본 상품명 고치기 (복사본 상품명은 그대로)">✎ 고치기</button>
        ${d.adopted === 1 ? '<br><span class="flag adopted">연결함</span> <span class="muted small">판매 중 상품 연결로 들어와 올라가 있던 완성 상품명이 기준상품명입니다</span>' : ""}</div>`], ["기준 가격", `<b>${num(d.price)}원</b> <span class="muted small">${d.price_src === "manual" ? "직접 수정" : d.price_src === "adopt" ? "판매 중 상품 연결 (그 스토어 손님 가격)" : "처음 원본 파일"} · 모든 스토어 손님 가격 = 기준 가격 × (1 + 스토어 가격 차이 %)</span>
        <button class="btn sm" id="s-bp">수정</button>`], ["출처 태그", `<span id="s-tags">${srcTagChips(d.src_tags, true) || '<span class="muted">없음</span>'}</span>
        <span class="s-tag-add"><input id="s-tag-in" placeholder="태그 더하기 (쉼표로 여러 개)" size="18"> <button class="btn sm" id="s-tag-go">달기</button></span>`],
      ["넣은 방법", impLine(d.imp)],
      ["카테고리", (d.category_fix ? `${esc(d.category_fix)} <span class="flag">직접 정함</span> <span class="muted small">(엑셀: ${esc(d.category)})</span>` : esc(d.category))
        + ` <button class="btn sm" id="s-cat">바꾸기</button>`],
      ...(d.adopted && d.adopted !== 1 ? [["연결함", '<span class="flag adopted">연결함</span> <span class="muted small">판매 중 상품 연결로 스토어 상품과 연결됨</span>']] : []),
      ["눈검수", `${eyeFlag(d)} <button class="btn sm" id="s-eye">${d.eye_at ? "검수 완료 풀기" : "검수 완료로 표시"}</button>`],
      ["생활화학", `${d.chem_judge ? `<b>${esc(CHEM_LABEL[d.chem_judge] || d.chem_judge)}</b> <span class="muted small">${esc(d.chem_reason || "")}</span>` : '<span class="muted">판정 안 함</span>'}
        ${d.drop_pending ? ' <span class="flag warn">판매 중 내리고 지우는 중</span>' : ""} <button class="btn sm" id="s-chem">판정 바꾸기</button>`], ...Object.entries(d.fields).map(([k, v]) => [esc(k), esc(v)]),
      ["이미지", `대표·추가 ${Math.min(10, d.thumbnails.length)}장 · 상세 ${d.detail_images.length}장`],
      ["상세·옵션", `<button class="btn sm" id="s-edit">상세·옵션 고치기</button> <span class="muted small">원본 파일을 다시 올려도 덮어쓰지 않으므로 여기서 고칩니다</span>`],
      ["고객 맞춤 상품", `<button class="btn sm" id="s-custom">고객 맞춤 상품 만들기</button> <span class="muted small">이 원본 내용으로 고객 문의용 상품을 따로 올림 (복사 수에 안 들어감, 원본은 안 바뀜)</span>`]];
    b.innerHTML = notes.join("") +
      (d.thumbnails.length ? `<div class="gallery">${d.thumbnails.map((u, i) => img(u, i === 0 ? "g-main" : "")).join("")}</div>` : "") +
      `<dl class="kv">${kv.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>` +
      (d.options.length ? `<div><h3 class="sec-title">옵션 · ${esc(d.option_group)} (${d.options.length}개)</h3>
        <table class="opt-table"><tr><th>옵션</th><th class="r">추가금</th><th class="r">재고</th></tr>
        ${d.options.map((o) => `<tr><td>${esc(o.optionName1)}${o.optionName2 ? " / " + esc(o.optionName2) : ""}</td>
          <td class="r">${o.price ? (o.price > 0 ? "+" : "") + num(o.price) + "원" : "-"}</td><td class="r">${num(o.stockQuantity)}</td></tr>`).join("")}
        </table></div>` : "") +
      (d.tags_list.length ? `<div><h3 class="sec-title">엑셀 태그</h3><div class="tags">${d.tags_list.map((t) => `<span>${esc(t)}</span>`).join("")}</div></div>` : "");
    $("#s-name-edit", b)?.addEventListener("click", () => this.editSourceName(b, d));
    $("#s-chem", b)?.addEventListener("click", () => App.chemSet({ ids: [d.id] }, `원본 #${d.id}`, () => { this.openSource(d.id); if ($("#i-rows")) this.load(); }));
    $("#s-custom", b)?.addEventListener("click", () => { App.closeDrawer(); App.customEdit({ sourceId: d.id }); });
    $("#s-edit", b)?.addEventListener("click", () => App.editContent(d.id, () => { this.openSource(d.id); if ($("#i-rows")) this.load(); }));
    $("#s-bp", b)?.addEventListener("click", () => App.basePrice({ sourceId: d.id, current: d, after: () => { this.openSource(d.id); if ($("#i-rows")) this.load(); } }));
    $("#s-eye", b)?.addEventListener("click", () => App.eyeSet({ ids: [d.id] }, !d.eye_at, `원본 #${d.id}`, () => { this.openSource(d.id); if ($("#i-rows")) this.load(); }));
    const tagDo = async (add, remove) => {
      try {
        await App.api("/api/srctags/apply", { json: { ids: [d.id], add, remove } });
        const nd = await App.api(`/api/sources/${d.id}`);
        d.src_tags = nd.src_tags;
        $("#s-tags", b).innerHTML = srcTagChips(d.src_tags, true) || '<span class="muted">없음</span>';
        if ($("#i-rows")) { this.load(); this.loadTags(true); }
      } catch (e) { App.toast(e.message, true); }
    };
    $("#s-tags", b).addEventListener("click", (e) => { const x = e.target.closest("[data-rm-tag]"); if (x) tagDo([], [x.dataset.rmTag]); });
    const addIt = () => { const v = $("#s-tag-in", b).value.trim(); if (v) { $("#s-tag-in", b).value = ""; tagDo(v.split(","), []); } };
    $("#s-tag-go", b).addEventListener("click", addIt);
    $("#s-tag-in", b).addEventListener("keydown", (e) => { if (e.key === "Enter") addIt(); });
    $("#s-cat", b)?.addEventListener("click", () => App.pickCategory({
      target: { ids: [d.id] }, current: d.category_fix || d.category, excel: d.category, what: `원본 #${d.id}`,
      after: () => { this.openSource(d.id); if ($("#i-rows")) this.load(); } }));
  },

  /* 원본 상품명(업스타 기준상품명) 직접 고치기: 금지어·상표 단어·반복·다른 스토어와 겹침을 바로 검사. 원본 상품명만 바뀜 */
  editSourceName(b, d) {
    const box = $("#s-name-box", b);
    box.innerHTML = `<div class="src-name-edit"><input id="s-name-in" value="${esc(d.name)}" maxlength="100">
        <button class="btn sm primary" id="s-name-save">저장</button><button class="btn sm" id="s-name-cancel">취소</button></div>
      <div id="s-name-why" class="nm-check"></div>
      <span class="muted small">원본 상품명만 바뀝니다 — 이미 있는 복사본 상품명은 그대로, 이 원본의 AI 키워드와 아직 안 쓴 ai상품명 후보는 다시 만들어집니다.</span>`;
    const inp = $("#s-name-in", box);
    inp.focus();
    const ck = nameChecker(inp, $("#s-name-why", box), () => ({ kind: "source", source_id: d.id }));
    $("#s-name-cancel", box).addEventListener("click", () => this.renderInfo(b, d));
    const save = async () => {
      const r0 = await ck.check();
      if (!r0.ok) return App.toast(r0.why, true);
      const nv = inp.value.trim();
      if (!await App.yes("원본 상품명 고치기", `업스타 기준상품명을 바꿉니다.\n${d.name}\n→ ${nv}\n\n이미 있는 복사본 상품명은 그대로입니다. 이 원본의 AI 키워드와 아직 안 쓴 ai상품명 후보는 다시 만들어집니다.`, { label: "저장" })) return;
      try {
        const r = await App.api(`/api/sources/${d.id}/name`, { json: { name: nv } });
        App.toast(`원본 상품명을 고쳤습니다: ${r.before} → ${r.after}`);
        this.openSource(d.id);
        if ($("#i-rows")) this.load();
        if ($("#l-rows")) App.pages.listings.load();
      } catch (e) { App.toast(e.message, true); }
    };
    $("#s-name-save", box).addEventListener("click", save);
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) save(); });
  },

  renderCtx(b, d) {
    const k = d.ctx;
    const st = { ok: "받음", pending: "일괄 처리 중", retry: "재시도 대기", invalid: "업스타 기준상품명이 바뀌어 다시 받아야 함" }[k.status] || "아직 안 받음";
    const group = (key, label, help) => {
      const all = k.kw?.[key] || [], use = k.use?.[key] || [];
      return `<div class="kw-grp"><h3 class="sec-title">${label} <span class="muted small" style="font-weight:400">${help}</span></h3>
        ${all.length ? `<div class="kw-chips">${all.map((w) => `<span class="kw-chip ${use.includes(w) ? "used" : "off"}"
          title="${use.includes(w) ? "상품명에 쓰는 단어" : "안 씀 (앞 단어에 이미 있음·원본에 없음·금지어·상표·직접 차단 등)"}">${esc(w)}</span>`).join("")}</div>` : '<span class="muted small">없음</span>'}</div>`;
    };
    b.innerHTML = `<div class="kw-src">
      <p class="muted small">상품명 = [원본 앞 ${esc((k.head || []).length)}단어${k.nums?.length ? ` · ${esc(k.nums.join(" "))}는 뒤로` : ""}] + keep + 다른 이름(core) + 용도·조합(core2) + 맥락 + 남은 원본 단어 (A·B는 보라·맥락을 나눠 쓰고, B는 앞 3단어만 두고 섞음).
        상태: <b>${st}</b>${k.at ? ` · ${ymd(k.at)}` : ""}${k.error ? ` · <span class="c-err">${esc(k.error)}</span>` : ""}</p>
      ${k.status === "ok" ? group("keep", "keep", "원본에서 지킬 핵심 단어") + group("core", "다른 이름 (core)", "같은 물건을 부르는 통용 명칭·동의어·상위 명칭 · A·B가 나눠 쓰고 자리가 남으면 상대 몫도")
        + group("core2", "용도·조합 (core2)", "용도형 명칭·조합용 목적 표현 · A·B가 나눠 쓰고 자리가 남으면 상대 몫도") + group("ctx", "맥락 (ctx)", "쓰는 장소·사람·용도·상황 · A·B가 반씩 나눠 씀")
        : `<button class="btn" id="ctx-one">이 원본 AI 키워드 받기</button>`}
    </div>`;
    $("#ctx-one", b)?.addEventListener("click", () => App.ctxStart({ ids: [d.id] }));
  },

  renderNames(b, d) {
    const names = d.names.filter((n) => n.listing_id !== -1);   // 바꿔 버린 이름(-1)은 숨김
    b.innerHTML = `<p class="muted small" style="margin:0">이 원본의 상품명입니다. 후보상품명은 <b>완성 상품명 → ai상품명A → B</b> 차례로 복사본에 붙습니다(타스토어 원본 상품명은 올리지 않음).
        <b>남음</b>인 상품명은 이 원본을 다른 스토어로 복사하면 바로 붙습니다. 모든 상품명은 모든 스토어 통틀어 겹치지 않습니다.</p>
      <ul class="name-list">${names.map((n) => `<li>
        ${n.origin === "ctx" ? `<span class="org org-ctx">ai상품명${esc(n.label || "")}</span>` : `<span class="org org-${n.origin}">${ORIGIN[n.origin] || n.origin}</span>`}
        <span class="nm">${esc(n.name)}</span>
        ${n.listing_id ? `<span class="muted small">${esc(n.store_name)} · ${STATUS[n.status] || ""}</span>`
          : n.origin === "original" ? `<span class="muted small">올리지 않음</span>`
          : `<span class="c-ok small"><b>남음</b></span> <button class="link-btn danger-text" data-del="${n.id}">지우기</button>`}</li>`).join("")}</ul>`;
    const reload = async () => { const nd = await App.api(`/api/sources/${d.id}`); Object.assign(d, nd); this.renderNames(b, d); if ($("#i-rows")) this.load(); };
    $(".name-list", b).addEventListener("click", async (e) => {
      const id = e.target.dataset.del;
      if (!id) return;
      if (!await App.yes("상품명 후보 지우기", "이 안 쓴 상품명 후보를 지웁니다 (복사본에 쓰는 상품명은 그대로).", { label: "지우기", danger: true })) return;
      try { await App.api(`/api/names/${id}`, { method: "DELETE" }); await reload(); } catch (err) { App.toast(err.message, true); }
    });
  },

  renderListings(b, d) {
    const up = d.listings.filter((l) => l.kind === "up").length, only = d.listings.filter((l) => l.kind === "copy" || l.kind === "fail").length;
    b.innerHTML = `<p class="small cs-head">이 원본은 네이버에 <span class="ktag up">● ${up}곳 올라감</span> · 업스타에 <span class="ktag copy">◌ ${only}곳 복사만 됨</span> (최대 ${d.max_copies}곳)</p>
      <p class="muted small" style="margin:0">줄을 누르면 그 스토어 복사본으로 갑니다. “복사만 됨”은 아직 네이버에 없어서 손님에게 안 보입니다.</p>` +
      (d.listings.length ? `<table class="opt-table"><tr><th>스토어</th><th>등록 상품명</th><th>관리코드·회차</th><th>올린 날</th><th>상태</th></tr>
      ${d.listings.map((l) => `<tr class="${l.status === "deleted" ? "off" : "clickable"}" data-go="${l.id}"><td>${esc(l.store_name)}</td>
        <td>${nameDiff(l.nd)}<div class="p-sub">${num(l.price)}원</div>${l.origin_no && l.status !== "deleted" ? `${l.push_name ? pushWait(l.push_name) : ""}
          <button class="btn sm" data-live-rename="${l.id}" title="지우지 않고 네이버 상품명만 바꿈 (상품번호·리뷰 그대로)">상품명 바꾸기</button>` : ""}</td>
        <td>${esc(l.seller_code || "-")}<div class="p-sub">${l.round}회차</div></td>
        <td>${l.status === "deleted" ? `내림 ${ymd(l.deleted_at)}` : l.registered_at ? `${ymd(l.registered_at)}<div class="p-sub">${age(l.registered_at)}</div>` : `-<div class="p-sub">아직 안 올림</div>`}</td>
        <td><div class="stcell">${kindTag(l.kind)}${l.kind === "del" ? "" : statusBadge(l.status, l.op)}</div></td></tr>`).join("")}</table>${ND_LEGEND}`
        : `<p class="muted">아직 어느 스토어에도 복사하지 않았습니다.</p>`) +
      (d.history.length ? `<h3 class="sec-title">지난 회차 (지운 기록)</h3><table class="opt-table"><tr><th>스토어</th><th>관리코드</th><th>상품명</th><th>올린 날</th><th>지운 날</th><th>이유</th></tr>
        ${d.history.map((h) => `<tr><td>${esc(h.store_name)}</td><td>${esc(h.seller_code)}</td><td>${esc(h.name)}</td>
        <td>${ymd(h.registered_at)}</td><td>${h.deleted_at ? ymd(h.deleted_at) : "스토어에서 이미 지움"}</td><td>${OP[h.reason] || "내리기"}</td></tr>`).join("")}</table>` : "");
    $$("tr[data-go]", b).forEach((tr) => tr.addEventListener("click", (e) => {
      const lr = e.target.closest("[data-live-rename]");
      if (lr) {
        const l = d.listings.find((x) => x.id === +lr.dataset.liveRename);
        App.liveRename({ id: l.id, name: l.name, store: l.store_name, sourceId: d.id, sourceName: d.name, pushName: l.push_name,
          after: () => { if (!$("#drawer").hidden) this.openSource(d.id, "stores"); if ($("#i-rows")) this.load(); } });
        return;
      }
      App.closeDrawer(); App.pages.listings.goto(+tr.dataset.go);
    }));
  },

  /* 카테고리 맞추기: 스마트스토어에서 못 찾은 엑셀 카테고리를 네이버 카테고리에 하나씩 맞춘다 */
  async catMap() {
    let d;
    try { d = await App.api("/api/categories/unmatched"); } catch (e) { return App.toast(e.message, true); }
    const miss = d.items.filter((x) => !x.how);
    const row = (x, i) => `<div class="cm-row" data-i="${i}">
        <div class="cm-src"><b>${esc(x.category)}</b> <span class="muted small">원본 ${num(x.count)}개</span></div>
        <div class="cm-pick"><select class="sel cm-sel"><option value="">— 고르기 —</option>${x.suggest.map((s) => `<option ${s === x.guess ? "selected" : ""}>${esc(s)}</option>`).join("")}</select>
          ${x.guess ? `<span class="muted small">이름이 거의 같은 카테고리를 미리 골라 두었습니다. 맞으면 그대로 저장하세요.</span>` : ""}
          <input class="cm-q" placeholder="검색해서 고르기 (예: 모자 사파리)"><div class="cm-hits"></div></div></div>`;
    App.openModal({
      title: "카테고리 맞추기", wide: true,
      body: `<div id="cm-box">
        <p class="muted small">스마트스토어 카테고리 ${num(d.cached)}개${d.cached_at ? ` · ${when(d.cached_at)}에 받음` : ""}
          <button type="button" class="btn sm" id="cm-refresh">카테고리 목록 다시 받기</button></p>
        ${!d.cached ? '<p class="c-err">카테고리 목록이 아직 없습니다. 위 버튼으로 먼저 받아 주세요 (API 키가 있는 스토어 필요).</p>'
          : miss.length ? `<p>못 찾은 카테고리 <b>${num(miss.length)}</b>가지 · 원본 <b>${num(miss.reduce((a, x) => a + x.count, 0))}</b>개. 비슷한 것을 고르거나 검색해서 고른 뒤 저장하세요. 같은 엑셀 카테고리는 다음 파일에도 그대로 맞춰집니다.</p>
            <div class="cm-list">${miss.map(row).join("")}</div>` : '<p>못 찾은 카테고리가 없습니다.</p>'}
      </div>`,
      buttons: [{ label: "닫기" }, { label: "저장하고 다시 검사", primary: true, validate: (b) => ($$(".cm-row", b).some((r) => $(".cm-sel", r).value) ? "" : "고른 카테고리가 없습니다."), onClick: async (b) => {
        const items = $$(".cm-row", b).map((r) => ({ from: miss[+r.dataset.i].category, to: $(".cm-sel", r).value })).filter((x) => x.to);
        if (!items.length) { App.toast("고른 카테고리가 없습니다.", true); return false; }
        try {
          await App.api("/api/categories/map", { json: { items } });
          App.toast(`카테고리 ${num(items.length)}가지를 맞췄습니다. 전체 원본을 다시 검사합니다.`);
        } catch (e) { App.toast(e.message, true); return false; }
      } }],
    });
    const box = $("#cm-box");
    $("#cm-refresh", box).addEventListener("click", async () => {
      try {
        const r = await App.startTask(App.api("/api/categories/refresh", { json: {} }));
        if (r) { App.toast(`카테고리 ${num(r.categories)}개를 받았습니다. 다시 검사 뒤 이 창을 다시 열어 보세요.`); App.closeModal(); }
      } catch (e) { App.toast(e.message, true); }
    });
    let timer;
    box.addEventListener("input", (e) => {
      const q = e.target.closest(".cm-q");
      if (!q) return;
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const hits = q.value.trim() ? await App.api(`/api/categories/search?q=${encodeURIComponent(q.value.trim())}`) : [];
        q.nextElementSibling.innerHTML = hits.map((h) => `<button type="button" class="cm-hit">${esc(h)}</button>`).join("")
          || (q.value.trim() ? '<span class="muted small">없음</span>' : "");
      }, 250);
    });
    box.addEventListener("click", (e) => {
      const h = e.target.closest(".cm-hit");
      if (!h) return;
      const sel = $(".cm-sel", h.closest(".cm-row"));
      if (![...sel.options].some((o) => o.value === h.textContent)) sel.add(new Option(h.textContent, h.textContent));
      sel.value = h.textContent;
      h.parentElement.innerHTML = "";
    });
  },
});


/* 원본 상세·옵션 고치기 (원본 상세 창). 상품명·기준 가격은 여기서 안 바꿈. 아직 안 올린 복사본은 올릴 때,
   판매 중 복사본: 상세는 네이버 상세만 바로 바꿈(지우지 않음), 옵션은 다음 최신화·다시 올리기 때. 마지막 수정은 되돌릴 수 있음. */
App.editContent = async function (sid, after) {
  let d;
  try { d = await this.api(`/api/sources/${sid}/content`); } catch (e) { return this.toast(e.message, true); }
  const o = d.options;
  const optRow = (r = {}) => `<tr class="se-opt">
      <td><input class="se-n1" value="${esc(r.n1 || "")}" placeholder="값 1"></td><td><input class="se-n2" value="${esc(r.n2 || "")}" placeholder="(없으면 비움)"></td>
      <td><input class="se-n3" value="${esc(r.n3 || "")}" placeholder="(없으면 비움)"></td>
      <td><input class="se-price" type="number" step="100" value="${r.price || 0}" style="width:96px"></td>
      <td class="c"><input type="checkbox" class="se-use" ${r.usable === false ? "" : "checked"} title="판매(사용)"></td>
      <td><button type="button" class="btn tiny ghost se-del" title="이 옵션 빼기">✕</button></td></tr>`;
  const when = (t) => new Date(t * 1000).toLocaleString();
  const canUndo = d.log.some((x) => !/되돌림/.test(x.what));
  this.openModal({
    title: `상세·옵션 고치기 — 원본 #${d.id}`, wide: true,
    body: (b) => {
      b.innerHTML = `<div class="notice info">원본 <b>${esc(d.name)}</b>의 상세페이지와 옵션을 고칩니다. 상품명·기준 가격은 여기서 바꾸지 않습니다
          (기준 가격은 [기준 가격 수정]). 아직 안 올린 복사본은 올릴 때 새 내용으로 올라가고,
          ${d.n_live ? `판매 중 복사본 ${num(d.n_live)}건: <b>상세를 고치면 네이버 상세만 바로 바꿉니다</b>(지우지 않음 — 상품번호·리뷰 그대로), 옵션은 다음 최신화·다시 올리기 때 반영됩니다.` : "판매 중 복사본은 없습니다."}
          고치기 전 내용은 남겨 두어 <b>[마지막 수정 되돌리기]</b>로 돌릴 수 있습니다.</div>
        <div class="se-tabs"><button type="button" class="on" data-se="detail">상세페이지</button><button type="button" data-se="opt">옵션 (${num(o.rows.length)}개)</button></div>
        <div data-sec="detail">
          <label class="field">상세페이지 HTML <span class="muted small">(이미지 주소·글자를 고치거나 필요 없는 부분을 지우세요)</span>
            <textarea id="se-html" rows="16" spellcheck="false" style="font-family:ui-monospace,Consolas,monospace;font-size:12px">${esc(d.detail)}</textarea></label>
          <div class="cl-row"><button type="button" class="btn sm" id="se-prev">미리보기 새로 그리기</button><span class="muted small">아래는 올릴 때 모양 (사진 사이 틈·추적 그림·표 옵션 정리됨, 스토어 상단·하단은 올릴 때 붙음) — 위 편집 칸은 원본 HTML 그대로</span></div>
          <iframe id="se-frame" sandbox="allow-same-origin" title="상세 미리보기" style="width:100%;height:360px;border:1px solid var(--line);border-radius:8px;margin-top:6px;background:#fff"></iframe></div>
        <div data-sec="opt" hidden>
          ${o.editable ? `<p class="small muted" style="margin:0 0 6px">조합형 옵션입니다. 옵션 이름(예: 색상·사이즈)과 값, 추가금(기준 가격에 더하는 금액 — 스토어마다 그 스토어 가격 차이 %가 같이 붙음, 0이면 같은 가격)을 고치세요.
              값 1만 쓰면 1단 옵션, 값 2·3까지 쓰면 2·3단. 모든 옵션을 빼면 옵션 없는 상품이 됩니다. 재고는 올릴 때 설정의 '등록 재고'로 들어갑니다.</p>
            <div class="cl-row"><label class="field" style="margin:0">옵션 이름 1<input id="se-g1" value="${esc(o.groups[0])}" placeholder="예) 색상"></label>
              <label class="field" style="margin:0">옵션 이름 2<input id="se-g2" value="${esc(o.groups[1])}" placeholder="(없으면 비움)"></label>
              <label class="field" style="margin:0">옵션 이름 3<input id="se-g3" value="${esc(o.groups[2])}" placeholder="(없으면 비움)"></label></div>
            <div class="tbl-wrap" style="max-height:340px;margin-top:8px"><table class="grid small se-table"><thead><tr><th>값 1</th><th>값 2</th><th>값 3</th><th>추가금(원)</th><th>판매</th><th></th></tr></thead>
              <tbody id="se-rows">${o.rows.map(optRow).join("")}</tbody></table></div>
            <button type="button" class="btn sm" id="se-add" style="margin-top:6px">+ 옵션 더하기</button>`
          : `<div class="notice warn">${esc(o.note || "고칠 수 없는 옵션입니다.")}</div>`}</div>
        <label class="field" style="margin-top:10px">메모 <span class="muted small">(왜 고쳤는지 — 기록에 남음)</span><input id="se-memo" placeholder="예) 품절 색상 빼기"></label>
        ${d.log.length ? `<details class="small" style="margin-top:6px"><summary>고친 기록 ${num(d.log.length)}건</summary><ul>${d.log.map((x) =>
          `<li>${when(x.at)} · ${esc(x.what)}${x.memo ? ` · ${esc(x.memo)}` : ""}</li>`).join("")}</ul></details>` : ""}`;
      const draw = async () => {   // 미리보기는 올릴 때 모양 (편집 칸은 원본 HTML 그대로)
        let html = $("#se-html", b).value;
        try { html = (await App.api("/api/sources/preview_detail", { json: { source_id: sid, html } })).html; } catch (e) { /* 원래 HTML로 */ }
        $("#se-frame", b).srcdoc = `<meta name="referrer" content="no-referrer"><style>body{margin:0}img{max-width:100%}video,iframe{display:block;margin:0 auto;max-width:100%}</style>` + html;
      };
      const snap = () => JSON.stringify([$("#se-html", b).value, $$(".se-opt input, [id^=se-g]", b).map((x) => (x.type === "checkbox" ? x.checked : x.value))]);
      const first = snap();
      App._dirty = () => !!$("#se-html") && snap() !== first;
      draw();
      $("#se-prev", b).addEventListener("click", draw);
      $$(".se-tabs button", b).forEach((t) => t.addEventListener("click", () => {
        $$(".se-tabs button", b).forEach((x) => x.classList.toggle("on", x === t));
        $$("[data-sec]", b).forEach((x) => { x.hidden = x.dataset.sec !== t.dataset.se; });
      }));
      $("#se-add", b)?.addEventListener("click", () => { $("#se-rows", b).insertAdjacentHTML("beforeend", optRow({ usable: true })); $("#se-rows tr:last-child .se-n1", b).focus(); });
      $("#se-rows", b)?.addEventListener("click", (e) => { const x = e.target.closest(".se-del"); if (x) x.closest("tr").remove(); });
    },
    buttons: [
      { label: "닫기" },
      ...(canUndo ? [{ label: "마지막 수정 되돌리기", danger: true, confirm: "마지막으로 고친 상세·옵션을 그 전 내용으로 되돌립니다.", onClick: async () => {
        await this.api(`/api/sources/${sid}/content_undo`, { json: {} });
        this.toast("마지막 수정을 되돌렸습니다");
        if (after) after();
      } }] : []),
      { label: "저장", primary: true, noPicks: true,
        get confirm() {
          const b = $("#m-body");
          const html = $("#se-html", b)?.value || "";
          const rows = $$(".se-opt", b);
          const parts = [html !== d.detail ? `상세페이지 바뀜 (글자 ${num(d.detail.length)} → ${num(html.length)})` : "상세페이지 그대로"];
          if (o.editable) parts.push(`옵션 ${num(o.rows.length)}개 → ${num(rows.filter((tr) => $(".se-n1", tr).value.trim()).length)}개`);
          return parts.join(" · ") + "<br>" + (d.n_live ? `판매 중 복사본 ${num(d.n_live)}건: 상세는 네이버 상세만 바로 바꾸고(지우지 않음, 잠긴 상품 포함), 옵션은 다음 최신화·다시 올리기 때 반영.` : "아직 안 올린 복사본은 올릴 때 새 상세·옵션으로 올라갑니다.");
        },
        validate: (b) => (!$("#se-html", b).value.trim() ? "상세페이지가 비었습니다." : ""),
        onClick: async (b) => {
          const body = { detail: $("#se-html", b).value, memo: $("#se-memo", b).value };
          if (o.editable) {
            body.options = { groups: [1, 2, 3].map((i) => $(`#se-g${i}`, b).value),
              rows: $$(".se-opt", b).map((tr) => ({ n1: $(".se-n1", tr).value, n2: $(".se-n2", tr).value, n3: $(".se-n3", tr).value,
                price: +$(".se-price", tr).value || 0, usable: $(".se-use", tr).checked })) };
          }
          const r = await this.api(`/api/sources/${sid}/content`, { json: body });
          this.toast(r.changed ? `${r.what} 고쳤습니다` + (r.detail_push ? ` · 판매 중 ${num(r.detail_push)}건 네이버 상세 바꾸는 중${r.detail_queued ? " (다른 반영 작업이 끝난 뒤 복사본 화면 [네이버 반영 다시 시도])" : ""}` : "")
            + (r.warnings?.length ? ` · ${r.warnings.join(" · ")}` : "") : "바뀐 것이 없습니다", !!r.warnings?.length);
          if (r.changed && after) after();
        } },
    ],
  });
};
