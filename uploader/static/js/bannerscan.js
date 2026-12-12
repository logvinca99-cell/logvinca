/* 뺀 상하단 전수 조사: 기억한 배너(다른 스토어 상하단)가 원본에 아직 남았나 · 네이버에 이미 올라갔을 가능성 · 표본 확인 · 빼고 네이버 반영.
   상세 정리 화면 위 [뺀 상하단 전수 조사]·원본 상품 화면 [다시 검사] 옆에서 들어옴. */
"use strict";

App.page("bannerscan", {
  async mount(el, params) {
    this.res = null;
    this.pick = new Set();
    this.sample = null;
    el.innerHTML = `<div class="page">
      <header class="page-head"><h1>뺀 상하단 전수 조사</h1>
        <div class="head-actions"><a class="btn" href="#clean">상세 정리</a><a class="btn ghost" href="#inventory">원본 상품</a></div></header>
      <div class="notice info">상세 정리에서 <b>빼고 기억한 다른 스토어 상단·하단 배너</b>가 ① 원본 상세에 아직 남아 있는지, ② 기억하기 <b>전에</b> 올린 상품으로 이미
        <b>네이버에 올라갔을 가능성</b>이 있는지 모두 셉니다 (이미지를 내려받지 않고 주소로 — 원본 16만 개도 몇 초).
        기억한 배너는 그 뒤 등록·최신화·다시 올리기·네이버 상세 바꾸기 때 <b>보낼 상세에서 늘 자동으로 빠집니다</b>.</div>
      <section class="card pad" style="margin-top:12px"><div class="sec-head"><h2>범위</h2></div>
        <div class="bs-scope">
          <label class="check"><input type="radio" name="bs-kind" value="all" checked><span>원본 전체</span></label>
          <label class="check"><input type="radio" name="bs-kind" value="tag"><span>출처 태그</span></label>
          <select id="bs-tag" class="sel" title="이 출처 태그가 붙은 원본만"></select>
          <label class="check"><input type="radio" name="bs-kind" value="batch"><span>상세 정리 묶음</span></label>
          <select id="bs-batch" class="sel" title="이 묶음에서 원본으로 넣었거나 원본에서 가져온 상품만"></select>
          <button class="btn primary" id="bs-go">조사 시작</button>
          <span id="bs-busy" class="small muted"></span></div></section>
      <div id="bs-out"></div>
    </div>`;
    $("#bs-go").addEventListener("click", () => this.run());
    ["#bs-tag", "#bs-batch"].forEach((s, i) => $(s).addEventListener("change", () => { $$("input[name=bs-kind]")[i + 1].checked = true; }));
    this.onDone = (t) => {
      if (t.kind === "banner_sample" && t.status === "done" && t.result) { this.sample = t.result; this.renderSample(); }
      if (t.kind === "banner_strip" && this.res) this.run(true);
      if (t.kind === "baseprice" && /^뺀 상하단/.test(t.title || "") && this.res) this.run(true);
    };
    App.on("task-done", this.onDone);
    let o;
    try { o = await App.api("/api/bannerscan/options"); } catch (e) { App.toast(e.message, true); return; }
    this.opt = o;
    $("#bs-tag").innerHTML = (o.tags.tags || []).length ? o.tags.tags.map((t) => `<option value="${esc(t.tag)}">${esc(t.tag)} (${num(t.count)})</option>`).join("") : '<option value="">출처 태그 없음</option>';
    $("#bs-batch").innerHTML = o.batches.length ? o.batches.map((b) => `<option value="${b.id}">#${b.id} ${esc(String(b.file_name || "").slice(0, 34))} · 원본 ${num(b.n)}개${b.done_at ? " (지난 묶음)" : ""}</option>`).join("") : '<option value="">원본이 있는 묶음 없음</option>';
    if (params.batch_id) { $("#bs-batch").value = params.batch_id; if ($("#bs-batch").value) $$("input[name=bs-kind]")[2].checked = true; }
    if (params.tag) { $("#bs-tag").value = params.tag; if ($("#bs-tag").value) $$("input[name=bs-kind]")[1].checked = true; }
    if (!o.rules) { $("#bs-out").innerHTML = '<p class="muted pad">기억한 배너가 없습니다 — 상세 정리 ② 공통 이미지에서 배너를 빼며 <b>다음에도 빼기</b>를 고르면 여기서 조사할 수 있습니다.</p>'; return; }
    this.run();
  },
  unmount() { if (this.onDone) App.off("task-done", this.onDone); },

  scope() {
    const k = $("input[name=bs-kind]:checked").value;
    if (k === "tag") return { kind: "tag", tags: [$("#bs-tag").value].filter(Boolean) };
    if (k === "batch") return { kind: "batch", batch_id: +$("#bs-batch").value || 0 };
    return { kind: "all" };
  },

  async run(quiet = false) {
    const go = $("#bs-go");
    if (!go) return;
    go.disabled = true;
    $("#bs-busy").innerHTML = '<span class="spin"></span> 원본 상세를 세는 중… (처음 한 번은 원본 목록을 만드느라 조금 더 걸림)';
    try {
      this.res = await App.api("/api/bannerscan/run", { json: { scope: this.scope() } });
      const ids = new Set(this.res.banners.map((b) => b.id));
      this.pick = new Set([...this.pick].filter((g) => ids.has(g)));
      this.render();
      if (!quiet) App.toast(`조사 끝 (${this.res.seconds}초) — 작업 기록에 남김`);
    } catch (e) { App.toast(e.message, true); }
    finally { go.disabled = false; $("#bs-busy").textContent = ""; }
  },

  render() {
    const r = this.res, out = $("#bs-out");
    if (!out) return;
    const rem = r.banners.filter((b) => b.remain).length, lk = r.banners.reduce((a, b) => a + b.likely, 0);
    const stores = this.opt?.stores || [];
    const row = (b) => `<tr data-g="${esc(b.id)}" class="${this.pick.has(b.id) ? "sel" : ""}">
      <td><input type="checkbox" data-pick="${esc(b.id)}" ${this.pick.has(b.id) ? "checked" : ""}></td>
      <td><img class="zoomable bs-thumb" src="${esc(b.src)}" loading="lazy" referrerpolicy="no-referrer" onerror="onImgError(this)" alt="" title="마우스를 올리면 크게 · 누르면 큰 창">
        ${b.n_keys > 1 ? `<div class="small muted">주소 ${num(b.n_keys)}개 한 배너</div>` : ""}</td>
      <td>${esc(b.pos || "—")}<div class="small muted" title="이 배너 주소를 기억한 때">${when(b.created)}</div></td>
      <td class="num">${b.remain ? `<b class="bs-warn">⚠ ${num(b.remain)}개</b>` : '<span class="bs-ok">✓ 0</span>'}
        ${b.remain && b.live_with ? `<div class="small muted">그중 판매 중 복사본 ${num(b.live_with)}개</div>` : ""}</td>
      <td><span class="bs-ok" title="기억해 둔 동안은 등록·최신화·다시 올리기·네이버 상세 바꾸기 때 보낼 상세에서 늘 뺍니다 (원본에 남아 있어도)">✓ 자동으로 빠짐</span></td>
      <td class="num">${b.likely ? `<b class="bs-warn">${num(b.likely)}개</b><div class="small muted">${b.by_store.map((s) => `<span title="${esc(s.name)}">${esc(s.code)} ${num(s.n)}</span>`).join(" · ")}</div>` : '<span class="bs-ok">✓ 0</span>'}</td>
      <td class="bs-acts"><button class="btn sm" data-view="${esc(b.id)}" ${b.remain ? "" : "disabled"}>보기</button>
        <button class="btn sm" data-strip="${esc(b.id)}" ${b.remain ? "" : "disabled"} title="그 원본 상세에서 지금 빼기 (원본 상세 창에서 되돌리기 가능 · 네이버는 그대로)">지금 빼기</button></td></tr>`;
    out.innerHTML = `<section class="card pad" style="margin-top:12px">
      <div class="sec-head"><h2>결과 — ${esc(r.scope_label)}</h2><span class="small muted">원본 ${num(r.total)}개 · 판매 중 복사본 ${num(r.live)}개 · ${r.seconds}초</span></div>
      <div class="tiles bs-tiles">
        <div class="tile static"><span class="t-label">기억한 배너</span><div class="t-num">${num(r.banners.length)}</div></div>
        <div class="tile static" style="--dot:${rem ? "var(--warn)" : "var(--ok)"}"><span class="t-label">원본에 남은 배너</span><div class="t-num">${num(rem)}</div></div>
        <div class="tile static" style="--dot:${lk ? "var(--warn)" : "var(--ok)"}"><span class="t-label">네이버에 올라갔을 가능성</span><div class="t-num">${num(lk)}건</div></div></div>
      <p class="small muted" style="margin:6px 0 10px">네이버에 올라갔을 가능성 = 판매 중 복사본 중 <b>이 배너를 기억하기 전에</b> 마지막으로 상세를 보냈고(등록·최신화·다시 올리기·네이버 상세 바꾸기),
        그때 원본 상세에 이 배너가 있던 것 (원본을 그 뒤 정리했어도 고치기 전 상세로 봄). 판매자센터에서 직접 고친 것은 모름 → <b>[표본 확인]</b>으로 네이버 상세를 직접 읽어 볼 수 있습니다.</p>
      <div class="bs-bar" title="표에서 배너를 고른 뒤 (왼쪽 네모 칸)">
        <span class="small"><b id="bs-npick">${num(this.pick.size)}</b>개 배너 고름 · 스토어:</span>
        ${stores.map((s) => `<label class="check"><input type="checkbox" class="bs-st" value="${s.id}" checked><span>${esc(s.code)} ${esc(s.name)}</span></label>`).join("")}
        <span class="small">스토어마다 <input id="bs-n" type="number" min="1" max="30" value="5" style="width:60px">개</span>
        <button class="btn" id="bs-sample" title="고른 스토어에서 몇 개만 네이버 상세를 직접 읽어 배너가 있나 봄 (상품은 바꾸지 않음)">표본 확인</button>
        <button class="btn primary" id="bs-push" title="올라갔을 가능성이 있는 판매 중 복사본의 네이버 상세만 다시 만들어 바꿈 (지우지 않음 — 상품번호·리뷰 그대로)">빼고 네이버 반영</button></div>
      ${r.banners.length ? `<div class="tbl-wrap"><table class="grid bs-grid"><thead><tr><th><input type="checkbox" id="bs-all" title="모두 고르기"></th><th>배너</th><th>자리</th><th>원본에 남음</th><th>올릴 때</th><th>네이버에 올라갔을 가능성</th><th></th></tr></thead>
        <tbody>${r.banners.map(row).join("")}</tbody></table></div>` : '<p class="muted">기억한 배너가 없습니다.</p>'}
      <div id="bs-sample-out"></div></section>`;
    const sync = () => { $("#bs-npick").textContent = num(this.pick.size); $$("tr[data-g]", out).forEach((tr) => tr.classList.toggle("sel", this.pick.has(tr.dataset.g))); };
    $$("[data-pick]", out).forEach((c) => c.addEventListener("change", () => { c.checked ? this.pick.add(c.dataset.pick) : this.pick.delete(c.dataset.pick); sync(); }));
    $("#bs-all")?.addEventListener("change", (e) => { $$("[data-pick]", out).forEach((c) => { c.checked = e.target.checked; c.checked ? this.pick.add(c.dataset.pick) : this.pick.delete(c.dataset.pick); }); sync(); });
    $$("tr[data-g]", out).forEach((tr) => tr.addEventListener("click", (e) => {
      if (e.target.closest("button, input, img")) return;
      const c = $("[data-pick]", tr); c.checked = !c.checked; c.dispatchEvent(new Event("change"));
    }));
    $$("[data-view]", out).forEach((b) => b.addEventListener("click", () => this.view(b.dataset.view)));
    $$("[data-strip]", out).forEach((b) => b.addEventListener("click", () => this.strip([b.dataset.strip])));
    $("#bs-sample").addEventListener("click", () => this.runSample());
    $("#bs-push").addEventListener("click", () => this.push());
    if (this.sample) this.renderSample();
  },

  ban(g) { return this.res.banners.find((b) => b.id === g); },
  stores() { return $$(".bs-st:checked").map((c) => +c.value); },
  picked() {
    if (!this.pick.size) { App.toast("배너를 먼저 고르세요 (왼쪽 네모 칸).", true); return null; }
    return [...this.pick];
  },

  async view(g, page = 1) {
    const b = this.ban(g);
    let d;
    try { d = await App.api("/api/bannerscan/sources", { json: { token: this.res.token, scope: this.res.scope, gid: g, page } }); } catch (e) { App.toast(e.message, true); return; }
    const pages = Math.max(1, Math.ceil(d.total / d.size));
    App.openModal({
      title: `배너가 남은 원본 ${num(d.total)}개`, wide: true,
      body: `<div class="bs-vhead"><img class="zoomable bs-thumb" src="${esc(b.src)}" referrerpolicy="no-referrer" onerror="onImgError(this)" alt="">
          <span class="small muted">${esc(b.pos || "")} 배너 · 줄을 누르면 원본 상세 창 · 올릴 때는 늘 자동으로 빠짐</span></div>
        <div class="tbl-wrap" style="max-height:52vh;overflow:auto"><table class="grid"><thead><tr><th>번호</th><th></th><th>원본 상품명</th><th class="num">기준 가격</th><th>출처 태그</th><th class="num">판매 중</th></tr></thead>
        <tbody>${d.items.map((x) => `<tr data-src="${x.id}"><td>#${x.id}</td><td>${img(x.thumb)}</td><td>${esc(x.name)}</td><td class="num">${num(x.price)}</td>
          <td class="small">${x.tags.map(esc).join(", ")}</td><td class="num">${x.live ? num(x.live) : "—"}</td></tr>`).join("")}</tbody></table></div>
        ${pages > 1 ? `<div class="small" style="margin-top:8px">${page > 1 ? '<button class="btn sm" id="bs-vprev">‹ 이전</button>' : ""} ${page} / ${pages} ${page < pages ? '<button class="btn sm" id="bs-vnext">다음 ›</button>' : ""}</div>` : ""}`,
      buttons: [{ label: "닫기" }, { label: `이 ${num(d.total)}개에서 지금 빼기`, primary: true, noConfirm: true, onClick: () => { this.strip([g]); } }],
    });
    $$("#m-body tr[data-src]").forEach((tr) => tr.addEventListener("click", () => { App.closeModal(); App.pages.inventory.openSource(+tr.dataset.src); }));
    $("#bs-vprev")?.addEventListener("click", () => this.view(g, page - 1));
    $("#bs-vnext")?.addEventListener("click", () => this.view(g, page + 1));
  },

  async strip(gids) {
    const n = gids.reduce((a, g) => a + (this.ban(g)?.remain || 0), 0);
    if (!n) return App.toast("원본에 남은 것이 없습니다.");
    const ok = await App.ask({
      title: "지금 원본에서 빼기", label: `원본 ${num(n)}개에서 빼기`,
      body: `고른 배너 ${num(gids.length)}개를 원본 <b>${num(n)}개</b> 상세에서 지금 뺍니다.<br>
        · 원본 상세 창 <b>[마지막 수정 되돌리기]</b>로 하나씩 되돌릴 수 있습니다 · 지금 등록 중인 원본은 건너뜀<br>
        · <b>네이버 상세는 바꾸지 않습니다</b> (이미 올라간 것은 <b>[빼고 네이버 반영]</b>으로)`,
      run: () => true,
    });
    if (!ok) return;
    App.startTask(App.api("/api/bannerscan/strip", { json: { token: this.res.token, scope: this.res.scope, gids } }));
  },

  async runSample() {
    const gids = this.picked(); if (!gids) return;
    const sids = this.stores();
    if (!sids.length) return App.toast("스토어를 하나 이상 고르세요.", true);
    const n = Math.max(1, Math.min(30, +$("#bs-n").value || 5));
    this.sample = null;
    $("#bs-sample-out").innerHTML = `<p class="small"><span class="spin"></span> 네이버 상세 읽는 중 — 스토어 ${num(sids.length)}곳 × ${num(n)}개 (위 진행 상자에서 스토어별로)</p>`;
    const r = await App.startTask(App.api("/api/bannerscan/sample", { json: { token: this.res.token, scope: this.res.scope, gids, store_ids: sids, n } }));
    if (!r && !this.sample) $("#bs-sample-out").innerHTML = "";
  },

  renderSample() {
    const s = this.sample, box = $("#bs-sample-out");
    if (!s || !box) return;
    box.innerHTML = `<div class="bs-sample"><h3>표본 확인 결과 <span class="small muted">— 네이버에서 지금 상세를 읽어 봄 (상품은 바꾸지 않음)</span></h3>
      <table class="grid"><thead><tr><th>스토어</th><th>고른 곳</th><th class="num">읽음</th><th class="num">배너 있음</th><th class="num">없음</th><th>못 읽음</th></tr></thead><tbody>
      ${s.stores.map((x) => `<tr><td>${esc(x.code)} ${esc(x.name)}</td><td class="small">${x.kind === "likely" ? "올라갔을 가능성이 있는 것" : "원본에 남은 것의 판매 중 복사본"}</td>
        <td class="num">${num(x.checked)}</td><td class="num">${x.found ? `<b class="bs-warn">⚠ ${num(x.found)}</b>` : "0"}</td><td class="num">${x.clean ? `<span class="bs-ok">✓ ${num(x.clean)}</span>` : "0"}</td>
        <td class="small">${x.held ? `한도·멈춤 ${num(x.held)} ` : ""}${x.fail ? `실패 ${num(x.fail)} ` : ""}${esc(x.why || "")}</td></tr>
        ${x.items.length ? `<tr class="bs-sub"><td colspan="6" class="small">${x.items.map((i) => `<span class="${i.error ? "bs-warn" : i.found ? "bs-warn" : "bs-ok"}" title="${esc(i.error || "")}">${i.error ? "✕" : i.found ? "⚠" : "✓"} ${esc(i.origin_no)} ${esc(i.name.slice(0, 18))}</span>`).join(" · ")}</td></tr>` : ""}`).join("")}
      </tbody></table><p class="small muted" style="margin:6px 0 0">실패·한도로 못 읽은 것은 자동으로 다시 읽지 않습니다 (다시 누르면 새로 고름).</p></div>`;
  },

  async push() {
    const gids = this.picked(); if (!gids) return;
    const sids = this.stores();
    if (!sids.length) return App.toast("스토어를 하나 이상 고르세요.", true);
    let p;
    try { p = await App.api("/api/bannerscan/push_preview", { json: { token: this.res.token, scope: this.res.scope, gids, store_ids: sids } }); } catch (e) { App.toast(e.message, true); return; }
    if (!p.total) return App.toast("고른 배너·스토어에 네이버에 올라갔을 가능성이 있는 판매 중 복사본이 없습니다" + (p.busy ? ` (지금 등록 중 ${num(p.busy)}건은 끝난 뒤)` : ""), true);
    const ok = await App.ask({
      title: "빼고 네이버 반영 (상세만)", label: `${num(p.total)}건 네이버 상세 바꾸기`, danger: true,
      body: `고른 배너가 올라갔을 가능성이 있는 판매 중 복사본 <b>${num(p.total)}건</b>의 네이버 상세를 지금 업스타 내용으로 다시 만들어 바꿉니다.
        <ul style="margin:6px 0">${p.by_store.map((s) => `<li>${esc(s.code)} ${esc(s.name)}: <b>${num(s.n)}건</b>${s.blocked ? ` — <span class="bs-warn">${esc(s.blocked)} (안 보내고 대기로 남음)</span>` : ""}</li>`).join("")}</ul>
        · <b>상세만</b> 바꿉니다 — 사진·상품명·가격·옵션 그대로, <b>지우지 않음 → 상품번호·리뷰 그대로</b>${p.locked ? ` (판매 이력·잠긴 것 ${num(p.locked)}건 포함)` : ""}<br>
        · 기억한 배너는 빠지고, 스토어 템플릿 상단·하단은 그대로 다시 붙습니다<br>
        · <b>주의: 판매자센터에서 직접 고친 네이버 상세가 있으면 덮어씁니다</b><br>
        · 실패·한도로 남은 것은 자동으로 다시 보내지 않음 (복사본 화면 [네이버 반영 다시 시도])${p.busy ? `<br>· 지금 등록 중 ${num(p.busy)}건은 빠짐` : ""}`,
      run: () => true,
    });
    if (!ok) return;
    try {
      const r = await App.api("/api/bannerscan/push", { json: { token: this.res.token, scope: this.res.scope, gids, store_ids: sids } });
      App.toast(r.queued ? `${num(r.count)}건 — 돌고 있는 네이버 반영이 끝나면 이어서 보냅니다` : `${num(r.count)}건 네이버 상세 바꾸기 시작 (위 진행 상자·작업 기록)`);
      App.refreshState();
    } catch (e) { App.toast(e.message, true); }
  },
});
