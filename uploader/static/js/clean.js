/* 상세 정리: 셀업 엑셀 → 정리함 → 단계별 정리 → 원본 상품으로 넣기 (진시크릿 상세정리 도구를 이 프로그램 안으로).
   위에서 아래로 단계 카드: ① 올리기 ② 공통 이미지 ③ 전화번호 ④ 상세 편집 ⑤ 잘린·빈 상세 ⑥ 빈 칸 ⑦ 카테고리·생활화학 ⑧ 마무리 */
"use strict";

const CAT_STATUS = {
  ok: ["정상", "s-success"], mapped: ["맞춰 둔 것", "s-success"], mid: ["중간 분류 (최하단 아님)", "s-fail"], missing: ["목록에 없음 (폐지·오타)", "s-fail"],
  format: ["형식 이상", "s-fail"], empty: ["빈 칸", "s-fail"], unknown: ["카테고리 목록 없음", "s-planned"],
};

function cleanSafe(html) {   // 미리보기에 넣기 전: 스크립트·이벤트 속성 빼기
  return String(html || "").replace(/<script\b[\s\S]*?<\/script>/gi, "").replace(/\son[a-z]+\s*=\s*(["']).*?\1/gi, "");
}

App.page("clean", {
  bid: null,
  isSrc: false,   // 업스타 원본에서 가져온 묶음 (상세만 정리 → 원본에 반영)
  ol(o) { return this.isSrc ? `${o}번` : `${o}행`; },

  async mount(el) {
    el.innerHTML = `<div class="page">
      <header class="page-head"><h1>상세 정리</h1>
        <div class="head-actions"><select id="cl-batch" class="sel" title="진행 중인 묶음 (올린 엑셀·원본에서 가져온 것마다 하나)"></select>
          <button class="btn sm" id="cl-past" title="다 넣었거나·다 반영했거나·[묶음 끝내기]를 누른 묶음 (보기만, 다시 열 수 있음)">지난 묶음</button>
          <button class="btn sm" id="cl-audit" title="빼고 기억한 다른 스토어 상하단 배너가 원본에 남았는지 · 네이버에 이미 올라갔을 가능성 · 빼고 네이버 반영">뺀 상하단 전수 조사</button></div></header>
      <div id="cl-cur" class="cl-cur"></div>
      <p class="muted small" style="margin:0">셀업 엑셀을 올려 정리한 뒤 <b>원본 상품으로 넣기</b>를 누르면 원본이 됩니다 → 이어서 상품명 변경 → 복사·등록.
        정리하는 동안은 원본에 들어가지 않습니다. 방문 알림·http 동영상 빼기, PC 폭 맞추기, 옵션표 2열 그림은 올릴 때 자동으로 합니다.</p>
      <section class="card pad cl-step"><div class="sec-head"><h2><span class="cl-n">1</span> 엑셀 올리기</h2></div>
        <label class="dropzone cl-drop"><input type="file" id="cl-file" accept=".xlsx,.xls,.csv" hidden><b>셀업 엑셀(.xlsx)을 이 화면에 끌어다 놓기</b><span class="muted small">또는 여기를 눌러 파일 고르기</span></label>
        <div class="cl-row small" style="margin-top:8px">올릴 때 자동으로:
          <label class="check"><input type="checkbox" id="cl-o-price" checked><span>가격을 <b>손님 가격 한 칸</b>으로 (판매가 − 할인가, 할인가 비움)</span></label>
          <label class="check"><input type="checkbox" id="cl-o-code" checked><span>상품코드(판매자코드) 비우기</span></label>
          <label class="check"><input type="checkbox" id="cl-o-info" checked><span>브랜드·제조사·모델명·원산지 '상세페이지 참조'</span></label></div>
        <div class="small" style="margin-top:8px">${App.tagFields("cl", { value: ymdToday() })}</div>
        <div class="tiles" id="cl-sum" style="margin-top:12px"></div>
        <div id="cl-btags" class="cl-btags small"></div></section>
      <div id="cl-steps"></div>
    </div>`;
    $("#cl-file").addEventListener("change", (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) this.upload(f); });
    App.bindTagFields("cl");
    App.api("/api/clean/last_tags").then((d) => { const i = $("#cl-tags"); if (i && d.tags?.length) i.value = d.tags.join(", "); }).catch(() => {});   // 지난번 태그 (날짜는 오늘)
    $("#cl-batch").addEventListener("change", (e) => this.openBatch(+e.target.value || null));
    $("#cl-past").addEventListener("click", () => this.showPast());
    $("#cl-audit").addEventListener("click", () => App.go("#bannerscan" + (this.bid ? `?batch_id=${this.bid}` : "")));
    $("#cl-sum").addEventListener("click", (e) => { if (e.target.closest("[data-filter=deleted]")) this.showDeleted(); });
    this.onDone = (t) => {
      if (t.status !== "done") return;
      if (["clean_import", "clean_from"].includes(t.kind) && t.result?.batch_id) this.openBatch(t.result.batch_id);
      if (t.kind === "clean_chem") { this.refresh(); this.loadHold(); this.checkCats(); }
      if (t.kind === "clean_video" && t.result?.batch_id === this.bid) this.loadVideos();
      if (t.kind === "clean_send") {
        if (t.result?.finished && t.result.batch_id === this.bid) App.toast(`묶음 #${t.result.batch_id}: 남은 상품이 없어 끝난 묶음으로 옮겼습니다 ('지난 묶음'에서 다시 볼 수 있음)`);
        this.loadBatches().then(() => this.renderCur());
        this.refresh();
      }
    };
    this.onOpen = (bid) => { App._cleanBid = null; this.openBatch(bid); };
    App.on("task-done", this.onDone);
    App.on("clean-open", this.onOpen);
    if (App._cleanBid) { this.bid = App._cleanBid; App._cleanBid = null; }   // 원본·복사본 화면에서 [상세 정리로 보내기]
    await this.loadBatches();
    this.renderSteps();
    await this.refresh();
  },
  unmount() { if (this.onDone) App.off("task-done", this.onDone); if (this.onOpen) App.off("clean-open", this.onOpen); },

  /* 묶음 바꾸기: 앞 묶음에서 보던 결과·편집·고른 것은 모두 비움 (다른 묶음과 섞이지 않게) */
  async openBatch(bid) {
    this.bid = bid;
    this.ed = null; this._groups = null; this._edgePick = new Set(); this.catAll = false;
    await this.loadBatches();
    this.renderSteps();
    await this.refresh();
  },

  /* 지금 보는 묶음 한 줄: 묶음 #12 · 원본에서 가져옴/파일명 · N개 · 진행 중 [묶음 끝내기] */
  renderCur() {
    const box = $("#cl-cur");
    const b = this.cur;
    if (!box) return;
    if (!b) { box.innerHTML = ""; return; }
    const left = (b.new || 0) + (b.hold || 0);
    box.innerHTML = `<div class="cl-cur-in ${b.done ? "done" : ""}"><b>묶음 #${b.id}</b> · ${b.kind === "sources" ? "원본에서 가져옴" : esc(b.file_name)} · ${num(b.total)}개
      · <span class="badge ${b.done ? "s-deleted" : "s-planned"}">${b.done ? "끝남 — 보기만" : "진행 중"}</span>
      <span class="muted small">${when(b.created_at)} · 남은 ${num(left)} · ${b.kind === "sources" ? "반영함" : "넣음"} ${num(b.sent || 0)}</span>
      ${b.done ? '<button class="btn sm" id="cl-reopen">다시 열기</button>' : '<button class="btn sm" id="cl-finish" title="남은 상품이 있어도 이 묶음을 끝내고 지난 묶음으로 (다시 열 수 있음)">묶음 끝내기</button>'}</div>`;
    $("#cl-finish")?.addEventListener("click", async () => {
      if (!await App.yes("묶음 끝내기", `묶음 #${b.id}를 끝낼까요? 남은 ${num(left)}개는 ${b.kind === "sources" ? "반영하지" : "원본으로 넣지"} 않고 그대로 둡니다.\n목록에서 숨기고 '지난 묶음'으로 옮깁니다 (보기만 — 다시 열 수 있음).`, { label: "끝내기" })) return;
      await App.api(`/api/clean/${b.id}/finish`, { json: {} });
      App.toast(`묶음 #${b.id}를 끝냈습니다`);
      const next = (this.batchList || []).find((x) => x.id !== b.id);
      this.openBatch(next ? next.id : null);
    });
    $("#cl-reopen")?.addEventListener("click", async () => {
      await App.api(`/api/clean/${b.id}/reopen`, { json: {} });
      App.toast(`묶음 #${b.id}를 다시 열었습니다`);
      this.openBatch(b.id);
    });
  },

  async showPast() {
    const bs = await App.api("/api/clean/batches?done=1");
    App.openModal({
      title: `지난 묶음 ${num(bs.length)}개`, wide: true,
      body: bs.length ? `<p class="small muted" style="margin:0 0 6px">끝난 묶음은 보기만 합니다. 고치려면 연 뒤 [다시 열기].</p>
        <table class="grid"><thead><tr><th>묶음</th><th>가져온 곳</th><th class="num">상품</th><th class="num">넣음·반영</th><th class="num">남음</th><th>끝난 때</th><th></th></tr></thead><tbody>
        ${bs.map((b) => `<tr><td>#${b.id}</td><td class="small">${b.kind === "sources" ? "원본에서 가져옴" : esc(b.file_name)}</td><td class="num">${num(b.total)}</td>
          <td class="num">${num(b.sent)}</td><td class="num">${num(b.new + b.hold)}</td><td class="small">${when(b.done_at)}</td>
          <td><button class="btn sm" data-past="${b.id}">보기</button></td></tr>`).join("")}</tbody></table>` : '<p class="muted">지난 묶음이 없습니다.</p>',
      buttons: [{ label: "닫기" }],
    });
    $$("[data-past]").forEach((x) => x.addEventListener("click", () => { App.closeModal(); this.openBatch(+x.dataset.past); }));
  },
  onFile(f) { this.upload(f); },   // 이 화면에서 끌어다 놓은 파일은 정리함으로 (다른 화면은 '무엇으로 불러올까요?')

  async loadBatches() {
    const bs = await App.api("/api/clean/batches");   // 진행 중인 묶음만 (끝난 것은 '지난 묶음')
    if (!this.bid && bs.length) this.bid = bs[0].id;
    let cur = bs.find((b) => b.id === this.bid) || null;
    if (this.bid && !cur) { try { const b = await App.api(`/api/clean/${this.bid}`); cur = { ...b, ...b.counts }; } catch (e) { this.bid = bs[0]?.id || null; cur = bs[0] || null; } }
    this.cur = cur;
    this.isSrc = cur?.kind === "sources";
    this.done = !!cur?.done;
    this.batchList = bs;
    $("#cl-batch").innerHTML = (cur && cur.done ? `<option value="${cur.id}" selected>#${cur.id} (지난 묶음) ${esc(cur.file_name)}</option>` : "")
      + (bs.length ? bs.map((b) => `<option value="${b.id}" ${b.id === this.bid ? "selected" : ""}>#${b.id} ${esc(b.file_name)} · ${when(b.created_at)} · 정리 중 ${num(b.new)}</option>`).join("")
        : (cur ? "" : '<option value="">진행 중인 묶음이 없습니다 — 엑셀을 올리세요</option>'));
    this.renderCur();
  },

  async upload(file) {
    const extra = {};
    for (const k of ["price", "code", "info"]) extra[k] = $(`#cl-o-${k}`).checked ? "1" : "0";
    Object.assign(extra, App.tagValues("cl"));
    const fd = new FormData();
    fd.append("file", file);
    Object.entries(extra).forEach(([k, v]) => fd.append(k, v));
    await App.sendChecked("/api/clean/import", fd, extra);   // 가격 칸이 이상하면 경고 → 확인하면 진행
  },

  async refresh() {
    if (!this.bid) { $("#cl-sum").innerHTML = ""; return; }
    const bid = this.bid;
    const b = await App.api(`/api/clean/${bid}`);
    if (bid !== this.bid) return;
    this.counts = b.counts;
    $("#cl-sum").innerHTML = tilesHtml(this.isSrc ? [
      { key: "new", label: "정리 중 (원본에 반영할 것)", dot: "var(--info)" }, { key: "edited", label: "고친 상품", dot: "var(--accent)" },
      { key: "deleted", label: "뺌 (눌러서 되살리기)", dot: "var(--muted)" }, { key: "sent", label: "원본에 반영함", dot: "var(--ok)" },
    ] : [
      { key: "new", label: "정리 중 (원본으로 넣을 것)", dot: "var(--info)" }, { key: "hold", label: "생활화학 보류", dot: "var(--err)" },
      { key: "edited", label: "고친 상품", dot: "var(--accent)" }, { key: "deleted", label: "지움 (눌러서 되살리기)", dot: "var(--muted)" },
      { key: "sent", label: "원본으로 넣음", dot: "var(--ok)" },
    ], b.counts, "") + `<div class="small muted" style="grid-column:1/-1">${esc(b.file_name)} · ${esc(b.note || "")}</div>`;
    const s = $("#cl-send-n");
    if (s) s.textContent = num(b.counts.new);
    if (this.cur && this.cur.id === b.id) { Object.assign(this.cur, b.counts, { done: b.done, total: b.total }); this.done = !!b.done; this.renderCur(); }
  },

  /* 이 묶음의 출처 태그 (원본으로 넣을 때 붙음) */
  async loadTags() {
    const box = $("#cl-btags");
    if (!this.bid) { box.innerHTML = ""; return; }
    const bid = this.bid;
    const t = await App.api(`/api/clean/${bid}/tags`);
    if (bid !== this.bid) return;
    if (t.kind === "sources") { box.innerHTML = ""; return this.srcTagsBox(t); }
    const st = t.stores.filter((s) => s.store);
    const noUrl = t.stores.find((s) => !s.store)?.count || 0;
    box.innerHTML = `<b>이 묶음의 출처 태그</b> <span class="muted">(원본으로 넣을 때 붙음)</span>: ${srcTagChips(t.tags) || '<span class="muted">없음</span>'}
      ${t.store_tag ? ` + 수집 스토어 ${st.length ? st.slice(0, 6).map((s) => `${srcTagChips([s.store])}<span class="muted">${num(s.count)}개</span>`).join(" ") + (st.length > 6 ? ` 외 ${num(st.length - 6)}곳` : "") : '<span class="muted">(수집URL 없음)</span>'}${noUrl && st.length ? ` <span class="muted">· 수집URL 없는 상품 ${num(noUrl)}개</span>` : ""}` : ' <span class="muted">· 수집 스토어 태그 안 붙임</span>'}
      <button class="btn sm" id="cl-btags-edit">바꾸기</button>`;
    $("#cl-btags-edit").addEventListener("click", () => {
      App.openModal({
        title: "이 묶음의 출처 태그",
        body: `<p class="small muted" style="margin:0 0 6px">아직 원본으로 넣지 않은 상품에 적용됩니다. 이미 넣은 원본은 원본 상품 화면의 '출처 태그 달기·빼기'로 바꾸세요.</p>
          ${App.tagFields("ct", { value: t.tags.join(", "), store: t.store_tag })}`,
        buttons: [{ label: "취소" }, { label: "저장", primary: true, onClick: async (b) => {
          const v = App.tagValues("ct", b);
          await App.api(`/api/clean/${this.bid}/tags`, { json: { tags: v.tags, store_tag: v.store_tag === "1" } });
          App.toast("출처 태그를 저장했습니다");
          this.loadTags();
        } }],
      });
      App.bindTagFields("ct");
    });
  },

  /* 원본에서 가져온 묶음의 출처 태그: 원본마다 있던 태그는 그대로 — 모두에 더할 태그·모두에서 뺄 태그만 정해 [원본에 반영] 때 같이 바꿈 */
  srcTagsBox(t) {
    const box = $("#cl-sbtags");
    if (!box) return;
    const rm = new Set(t.remove);
    box.innerHTML = `<b>출처 태그</b> <span class="muted">(원본마다 있던 태그는 그대로 이어받음 — 아래에서 고친 것만 [원본에 반영] 때 같이 바뀜)</span>
      <div class="tag-pick" style="margin-top:6px">${t.have.length ? '<span class="muted small">이 묶음 원본들의 태그 (눌러서 모두에서 빼기):</span>' + t.have.map((x) => `<button type="button" class="stag ${rm.has(x.tag) ? "off" : ""}" data-srt="${esc(x.tag)}" title="${rm.has(x.tag) ? "뺄 태그 — 다시 누르면 그대로 둠" : "누르면 모두에서 뺌"}">${rm.has(x.tag) ? "− " : ""}${esc(x.tag)} <span class="muted">${num(x.count)}</span></button>`).join("") : '<span class="muted small">이 묶음 원본에는 출처 태그가 없습니다.</span>'}</div>
      <label class="field" style="margin-top:6px">모두에 더할 태그 <span class="muted small">(쉼표로 여러 개)</span><input id="cl-sadd" value="${esc(t.tags.join(", "))}" placeholder="예) ${ymdToday()}, 배너 정리"></label>
      <div class="cl-row"><button class="btn sm" id="cl-stag-save">태그 저장</button>
        <span class="small">${t.tags.length || t.remove.length ? `반영할 때: ${t.tags.length ? `<b>+ ${t.tags.map(esc).join(", ")}</b>` : ""} ${t.remove.length ? `<b class="c-err">− ${t.remove.map(esc).join(", ")}</b>` : ""}` : '<span class="muted">태그는 바꾸지 않음</span>'}</span></div>`;
    $$("[data-srt]", box).forEach((b) => b.addEventListener("click", () => {
      const v = b.dataset.srt;
      if (rm.has(v)) rm.delete(v); else rm.add(v);
      b.classList.toggle("off", rm.has(v));
      b.firstChild.textContent = (rm.has(v) ? "− " : "") + v + " ";
    }));
    $("#cl-stag-save").addEventListener("click", async () => {
      if (this.done) return App.toast("끝난 묶음입니다 — [다시 열기] 뒤에 고치세요.", true);
      try {
        const r = await App.api(`/api/clean/${this.bid}/tags`, { json: { tags: $("#cl-sadd").value, remove: [...rm], store_tag: false } });
        App.toast("출처 태그를 저장했습니다 ([원본에 반영] 때 같이 바뀜)");
        this.srcTagsBox(r);
      } catch (e) { App.toast(e.message, true); }
    });
  },

  /* 동영상 확인: 이 묶음 상세 동영상이 열리는지 (막힌 것만 올릴 때 뺌) */
  async loadVideos() {
    const box = $("#cl-video");
    if (!box || !this.bid) return;
    const bid = this.bid;
    let d;
    try { d = await App.api(`/api/clean/${bid}/videos`); } catch (e) { box.innerHTML = `<p class="small c-err">${esc(e.message)}</p>`; return; }
    if (bid !== this.bid) return;
    if (!d.total) { box.innerHTML = '<p class="small muted">이 묶음 상세에는 확인할 동영상이 없습니다 (네이버에 올라간 동영상은 확인하지 않음).</p>'; return; }
    box.innerHTML = `<div class="cl-row small">동영상 <b>${num(d.total)}</b>개 ·
        <span class="badge s-success">열림 ${num(d.ok)}</span> <span class="badge s-fail">막힘 ${num(d.dead)}</span>
        <span class="badge s-planned">모름 ${num(d.unknown)}</span>${d.unchecked ? ` <span class="badge">확인 전 ${num(d.unchecked)}</span>` : ""}
        ${d.busy ? '<span class="muted"><span class="spin"></span> 뒤에서 확인 중…</span>' : ""}${d.last ? `<span class="muted">마지막 확인 ${when(d.last)}</span>` : ""}
        <button class="btn sm" id="cl-video-re" title="7일 기다리지 않고 이 묶음 동영상을 모두 지금 다시 확인">지금 다시 확인</button>
        <button class="btn sm" id="cl-video-ref">새로 보기</button></div>
      ${d.removing ? '<p class="small c-err" style="margin:6px 0 0">설정 \'상세페이지 동영상\'이 \'지우고 등록\'이라 동영상은 모두 빠집니다.</p>' : !d.enabled ? '<p class="small muted" style="margin:6px 0 0">설정 \'상세 동영상 열림 확인\'이 꺼져 있어 막힌 동영상도 그대로 올라갑니다.</p>' : ""}
      ${d.dead_days.length ? `<p class="small" style="margin:6px 0 2px">막힌 동영상 — 수집 날짜별 (주소 앞 8자리):</p><div class="cl-row small">${d.dead_days.map(([day, n]) => `<span class="stag">${esc(day)} <b>${num(n)}</b></span>`).join("")}</div>` : ""}`;
    $("#cl-video-ref", box).addEventListener("click", () => this.loadVideos());
    $("#cl-video-re", box).addEventListener("click", async () => {
      if (!await App.yes("동영상 지금 다시 확인", `이 묶음 동영상 ${num(d.total)}개를 지금 다시 확인합니다 (7일 기다리지 않음). 열리면 '열림'으로 바뀌어 올릴 때 그대로 남습니다.`, { label: "다시 확인" })) return;
      const r = await App.startTask(App.api(`/api/clean/${bid}/videos/recheck`, { json: {} }));
      if (r?.task) box.querySelector(".cl-row").insertAdjacentHTML("beforeend", '<span class="muted"><span class="spin"></span> 확인 중…</span>');
    });
    if (d.busy || d.unchecked) { clearTimeout(this._vT); this._vT = setTimeout(() => { if (bid === this.bid && $("#cl-video")) this.loadVideos(); }, 4000); }
  },

  renderSteps() {
    this.ed = null;
    this.loadTags();
    const box = $("#cl-steps");
    if (!this.bid) { box.innerHTML = '<p class="muted pad">엑셀을 먼저 올리세요.</p>'; return; }
    const step = (n, title, inner, note = "") => `<section class="card pad cl-step"><div class="sec-head"><h2><span class="cl-n">${n}</span> ${title}</h2>
      ${note ? `<span class="muted small">${note}</span>` : ""}</div>${inner}</section>`;
    box.innerHTML = [
      ...(this.done ? [`<div class="notice warn" style="margin-bottom:12px"><b>끝난 묶음 #${this.bid}</b> — 보기만 합니다. 고치거나 넣으려면 위 <b>[다시 열기]</b>를 누르세요.</div>`] : []),
      ...(this.isSrc ? [`<div class="notice" style="margin-bottom:12px"><b>업스타 원본에서 가져온 묶음</b>입니다 — 상세만 정리합니다.
        다 고쳤으면 맨 아래 <b>[원본에 반영]</b>: 원본 상세만 바뀌고(상품명·가격·옵션·카테고리 그대로, 원본 상세 창에서 되돌리기 가능),
        아직 안 올린 복사본은 올릴 때 새 상세로, <b>판매 중 복사본은 네이버 상세만 바꿉니다</b>(지우지 않음 — 상품번호·리뷰 그대로).</div>`] : []),
      `<section class="card pad cl-step"><div class="sec-head"><h2>동영상 확인</h2><span class="muted small">수집처에서 지워졌거나 막힌(403·404) 동영상만 올릴 때 뺍니다 — 열리는 것·모르는 것(시간 초과 등)은 그대로</span></div><div id="cl-video"><p class="small muted"><span class="spin"></span> 읽는 중…</p></div></section>`,
      ...(this.isSrc ? [`<section class="card pad cl-step"><div id="cl-sbtags" class="cl-btags small"></div></section>`] : []),
      step(2, "공통 이미지 찾기·제거", `<div class="cl-row">몇 개 이상 상품에 공통이면 보여 줄까요? <input id="cl-min" type="number" min="2" value="2" style="width:70px">
        <select id="cl-scope" class="sel" title="셀 자리"><option value="all" selected>전체 이미지 (주소로 세기, 빠름)</option><option value="edge">상하단 자리만 (위 3장·아래 3장)</option></select>
        <label class="check" title="주소가 달라도 같은 그림이면 한 묶음으로 — 상세 이미지를 내려받아 비교하므로 오래 걸림 (한 번 받은 것은 다시 받지 않음)"><input type="checkbox" id="cl-hash"><span>그림으로도 비교 (느림)</span></label>
        <button class="btn" id="cl-common-go">공통 이미지 찾기</button>
        <button class="btn" id="cl-edge-go" title="상품마다 맨 위 3장·맨 아래 3장을 모아 보고 눈으로 골라 지우기">상하단 자리 모아 보기</button></div>
        <div id="cl-common"></div>
        <details class="small" id="cl-rules-box"><summary>다음에도 자동으로 빼는 이미지 (기억한 것)</summary><p class="small" style="margin:6px 0"><a href="#bannerscan">뺀 상하단 전수 조사 ›</a> 원본에 남았나 · 네이버에 이미 올라갔을 가능성</p><div id="cl-rules"></div></details>`,
        "여러 상품에 똑같이 들어간 이미지(다른 스토어 상단·하단 배너 등) — 상품 많은 순. 원본 상세에서는 어떤 이미지든 뺄 수 있음 (내 스토어 템플릿은 올릴 때 따로 붙음)"),
      step("2-1", "중복 썸네일 찾기", `<div class="cl-row"><button class="btn" id="cl-dupth-go">중복 썸네일 찾기</button>
        <label class="check" title="대표 썸네일이 같아도 카테고리가 다르면 다른 상품으로 봄"><input type="checkbox" id="cl-dupth-cat" checked><span>같은 카테고리끼리만</span></label>
        <span class="small muted">대표 썸네일 주소가 똑같은 상품 — 이 묶음 안에서, 그리고 이미 있는 원본과</span></div>
        <div id="cl-dupth"></div>`),
      step(3, "전화번호 찾기·제거", `<div class="cl-row"><button class="btn" id="cl-phone-go">전화번호 찾기</button>
        <span class="small muted">상세 글자·옵션명·상품명에서 찾음 (이미지 주소 속 숫자는 빼고, <b>사진 속 번호는 못 찾음</b>) · <span class="ph red">빨강</span> = 010형(기본 선택) · <span class="ph yellow">노랑</span> = 의심(치수·날짜일 수 있어 직접 확인)</span></div>
        <div id="cl-phone"></div>`),
      step(4, "상세 미리보기 · 이미지/글자 편집", `<div class="cl-row">${this.isSrc ? "번호" : "행 번호"} <input id="cl-ord" type="number" min="${this.isSrc ? 1 : 2}" value="${this.isSrc ? 1 : 2}" style="width:90px" title="${this.isSrc ? "이 묶음 안 순서 (1번부터)" : "제목=1행, 첫 상품=2행"}">
        <button class="btn" id="cl-ed-go">미리보기</button><button class="btn sm" id="cl-ed-prev">‹ 이전</button><button class="btn sm" id="cl-ed-next">다음 ›</button>
        <span id="cl-ed-info" class="small"></span></div>
        <p class="small muted" style="margin:4px 0">이미지: <b>클릭 → 선택(빨간 테두리) → Delete·Backspace로 삭제</b> · 글자: <b>클릭해서 바로 고치기</b> · 되돌리기 <b>Ctrl+Z</b> · 다 고쳤으면 [이 상품에 반영]</p>
        <div class="cl-editor"><iframe id="cl-frame" sandbox="allow-same-origin" title="상세 편집"></iframe></div>
        <div class="cl-row" style="margin-top:8px"><button class="btn primary" id="cl-ed-save">이 상품에 반영</button>
          <button class="btn" id="cl-ed-revert">처음 상세로 되돌리기</button><button class="btn danger" id="cl-ed-del">이 상품 지우기</button></div>`),
      step(5, "잘린·빈 상세 확인·삭제", `<div class="cl-row"><button class="btn" id="cl-broken-go">찾기</button>
        <span class="small muted">① 엑셀 칸 글자수 한도(32,767자)에 걸려 중간에 잘린 상세 ② 완전히 빈 상세</span></div><div id="cl-broken"></div>`),
      this.isSrc ? "" : step(6, "빈 칸 상품 확인·삭제", `<div class="cl-row">검사할 칸:
        ${["상품명", "판매가", "상세설명", "썸네일", "카테고리"].map((c, i) => `<label class="check"><input type="checkbox" data-mcol="${c}" ${i < 3 ? "checked" : ""}><span>${c}</span></label>`).join("")}
        <button class="btn" id="cl-miss-go">찾기</button></div><div id="cl-miss"></div>`),
      this.isSrc ? "" : step(7, "카테고리 검사·수정 · 생활화학 판정", `<div class="cl-row"><button class="btn" id="cl-cat-go">카테고리 검사</button>
        <button class="btn primary" id="cl-chem-go">생활화학 판정</button>
        <span class="small muted">최신 네이버 카테고리 목록과 대조 (형식 이상·폐지/오타·중간 분류) · 생활화학/살생물제 인증 대상 카테고리면 물건→'인증 대상 아님', 화학제품·애매→보류 (애매하면 AI)</span></div>
        <div id="cl-cat"></div><div id="cl-hold"></div>`),
      this.isSrc ? step(6, "원본에 반영 (상세만)", `<div class="cl-row"><button class="btn primary big" id="cl-apply">원본에 반영 (정리 중 <span id="cl-send-n">-</span>개)</button></div>
        <p class="small muted" style="margin:6px 0 0">상세(상세설명)만 원본에 덮어씁니다 — 상품명·가격·옵션·카테고리는 그대로. 바뀐 것 없는 상품·지금 등록 중인 원본은 건너뜁니다(등록 중은 끝난 뒤 다시 누르면 반영).
          판매 중 복사본(잠긴 것 포함)은 이어서 네이버 상세만 바꾸고, 실패하면 복사본 화면 '네이버 반영 대기'로 남습니다.</p>`)
      : step(8, "원본 상품으로 넣기 · 새 엑셀로 저장", `<div class="cl-row"><button class="btn primary big" id="cl-send">원본 상품으로 넣기 (정리 중 <span id="cl-send-n">-</span>개)</button>
        <a class="btn" id="cl-export" href="/api/clean/${this.bid}/export" title="이 묶음의 정리 중·보류 상품을 올린 엑셀과 같은 열로 받습니다 (지운 상품 제외)">⬇ 엑셀 받기 — 이 묶음의 정리 중·보류 상품 (원래이름_수정.xlsx)</a></div>
        <p class="small muted" style="margin:6px 0 0">생활화학 보류·지운 상품은 넣지 않습니다. 상품명이 완전히 같은 원본이 이미 있으면 넣지 않습니다(덮어쓰지 않음 — 정리함에 남음). </p>`),
    ].join("");
    this.bind();
    this.loadRules();
    this.loadVideos();
    if (!this.isSrc) this.loadHold();
    if (this.done) ["#cl-send", "#cl-apply", "#cl-ed-save", "#cl-ed-revert", "#cl-ed-del", "#cl-chem-go"].forEach((q) => { const x = $(q); if (x) { x.disabled = true; x.title = "끝난 묶음 — [다시 열기] 뒤에"; } });
  },

  bind() {
    $("#cl-common-go").addEventListener("click", () => this.findCommon(true));
    $("#cl-edge-go").addEventListener("click", () => this.edgeView(1));
    $("#cl-dupth-go").addEventListener("click", () => this.findDupThumbs());
    $("#cl-dupth-cat").addEventListener("change", () => { if ($("#cl-dupth").innerHTML) this.findDupThumbs(); });
    $("#cl-phone-go").addEventListener("click", () => this.findPhones());
    const first = this.isSrc ? 1 : 2;
    $("#cl-ed-go").addEventListener("click", () => this.openEditor(+$("#cl-ord").value || first));
    $("#cl-ed-prev").addEventListener("click", () => this.ed?.prev && this.openEditor(this.ed.prev));
    $("#cl-ed-next").addEventListener("click", () => this.ed?.next && this.openEditor(this.ed.next));
    $("#cl-ord").addEventListener("keydown", (e) => { if (e.key === "Enter") this.openEditor(+e.target.value || first); });
    $("#cl-ed-save").addEventListener("click", () => this.saveEditor());
    $("#cl-ed-revert").addEventListener("click", () => this.revertEditor());
    $("#cl-ed-del").addEventListener("click", async () => { if (this.ed && await App.yes("정리함에서 지우기", "이 상품을 정리함에서 지울까요? (위 '지움'에서 되살릴 수 있음)", { label: "지우기", danger: true })) { await this.del([this.ed.id]); this.ed.next ? this.openEditor(this.ed.next) : null; } });
    $("#cl-broken-go").addEventListener("click", () => this.findBroken());
    $("#cl-miss-go")?.addEventListener("click", () => this.findMissing());
    $("#cl-cat-go")?.addEventListener("click", () => this.checkCats());
    $("#cl-apply")?.addEventListener("click", () => this.applySources());
    $("#cl-chem-go")?.addEventListener("click", async () => { if (await App.yes("생활화학 판정", CHEM_JUDGE_TXT, { label: "판정 시작" })) App.startTask(App.api(`/api/clean/${this.bid}/chem`, { json: {} })); });
    $("#cl-send")?.addEventListener("click", async () => {
      if (!this.counts?.new) return App.toast("정리 중인 상품이 없습니다.", true);
      if (!await App.yes("원본 상품으로 넣기", `정리 중인 ${num(this.counts.new)}개를 원본 상품으로 넣을까요?${this.counts.hold ? `\n생활화학 보류 ${num(this.counts.hold)}개는 넣지 않습니다.` : ""}`, { label: "넣기" })) return;
      await App.startTask(App.api(`/api/clean/${this.bid}/send`, { json: {} }));
    });
    // 결과 목록 안의 '행' 누르면 편집으로
    $("#cl-steps").addEventListener("click", (e) => {
      const o = e.target.closest("[data-ord]");
      if (o && !e.target.closest("input")) { e.preventDefault(); this.openEditor(+o.dataset.ord); $("#cl-frame").scrollIntoView({ behavior: "smooth", block: "center" }); }
    });
  },

  /* 원본에서 가져온 묶음: 원본에 반영 (상세만) → 판매 중 복사본은 네이버 상세만 바꿈 */
  async applySources() {
    if (!this.counts?.new) return App.toast("반영할 상품이 없습니다 (정리 중인 상품만).", true);
    let p;
    try { p = await App.api(`/api/clean/${this.bid}/apply_preview`, { json: {} }); } catch (e) { return App.toast(e.message, true); }
    const tagTxt = (p.tags_add.length ? `+ ${p.tags_add.join(", ")}` : "") + (p.tags_rm.length ? ` − ${p.tags_rm.join(", ")}` : "");
    if (!p.changed && !tagTxt) return App.toast(`원본과 상세가 다른 상품이 없습니다 (바뀐 것 없음 ${num(p.same)}${p.busy ? ` · 등록 중 ${num(p.busy)}` : ""}).`, true);
    const ok = await App.ask({
      title: "원본에 반영 (상세만)",
      body: `<b>원본 ${num(p.changed)}개</b>의 상세를 정리한 상세로 바꿉니다 (상품명·가격·옵션·카테고리 그대로, 원본 상세 창에서 되돌리기 가능).
        <ul class="small" style="margin:6px 0 0;padding-left:18px">
          <li>판매 중 복사본 <b>${num(p.live)}건</b>: 네이버 <b>상세만</b> 바로 바꿈 (지우지 않음 — 상품번호·리뷰·판매 기록 그대로)</li>
          <li>아직 안 올린 복사본 ${num(p.unsent)}건: 올릴 때 새 상세로</li>
          ${tagTxt ? `<li>출처 태그: <b>${esc(tagTxt)}</b> (원본마다 있던 다른 태그는 그대로)</li>` : ""}
          ${p.same ? `<li class="muted">상세가 바뀐 것 없는 ${num(p.same)}개는 상세는 그대로${tagTxt ? " (태그만 바꿈)" : ""}</li>` : ""}${p.busy ? `<li class="c-err">지금 등록 중인 원본 ${num(p.busy)}개는 건너뜀 (끝난 뒤 다시 누르면 반영)</li>` : ""}${p.gone ? `<li class="muted">원본이 없어진 ${num(p.gone)}개는 건너뜀</li>` : ""}</ul>`,
      label: "원본에 반영", confirm: `원본 ${num(p.changed)}개 상세 반영 · 판매 중 ${num(p.live)}건 네이버 상세만 바꿈`, run: () => true,
    });
    if (ok) await App.startTask(App.api(`/api/clean/${this.bid}/apply`, { json: {} }));
  },

  async del(ids) {
    try {
      const r = await App.api("/api/clean/items/delete", { json: { ids } });
      App.toast(`${num(r.count)}개를 지웠습니다 (위 '지움'에서 되살릴 수 있음)`);
      this.refresh();
      return r.count;
    } catch (e) { App.toast(e.message, true); return 0; }
  },

  async showDeleted() {
    const d = await App.api(`/api/clean/${this.bid}/items?status=deleted&size=500`);
    App.openModal({
      title: `지운 상품 ${num(d.total)}개`, wide: true,
      body: d.rows.length ? `<div class="cl-list">${d.rows.map((r) => `<label class="check"><input type="checkbox" data-rs="${r.id}"><span>${this.ol(r.ord)} · ${esc(r.name)}</span></label>`).join("")}</div>` : '<p class="muted">없음</p>',
      buttons: [{ label: "닫기" }, { label: "고른 것 되살리기", primary: true, onClick: async () => {
        const ids = $$("[data-rs]:checked").map((x) => +x.dataset.rs);
        if (!ids.length) return true;
        const r = await App.api("/api/clean/items/restore", { json: { ids } });
        App.toast(`${num(r.count)}개를 되살렸습니다`);
        this.refresh();
        return true;
      } }],
    });
  },

  // ② 공통 이미지: 주소 열쇠(쿼리만 다른 것 같이) + 그림 비교(주소가 달라도 같은 그림)로 묶음
  async _hashFirst(scope) {
    const r = await App.api(`/api/clean/${this.bid}/hash`, { json: { scope } });
    if (!r.task) return;
    App.taskSeen[r.task] = "running";
    App.refreshState();
    $("#cl-common").innerHTML = '<p class="small muted">그림 비교용으로 이미지를 받는 중입니다… (한 번 받은 이미지는 다시 받지 않음 · 오른쪽 아래에서 진행 상황)</p>';
    await new Promise((res) => {
      const h = (t) => { if (t.id === r.task || t.kind === "clean_hash") { App.off("task-done", h); res(); } };
      App.on("task-done", h);
    });
  },
  commonCard(x) {
    return `<div class="cl-img" data-card="${esc(String(x.id))}">
        <label class="cl-pick" title="지울 것으로 고르기"><input type="checkbox" data-grp="${esc(String(x.id))}"></label>
        <img class="zoomable" src="${esc(x.src)}" loading="lazy" referrerpolicy="no-referrer" onerror="onImgError(this)" alt="" title="마우스를 올리면 크게 · 누르면 큰 창"><span><b>${num(x.count)}개</b> 상품 · ${esc(x.pos)}
        ${x.n_urls > 1 ? `<span class="flag" title="주소가 다른 같은 그림 ${x.n_urls}개를 한 묶음으로">주소 ${num(x.n_urls)}개</span>` : ""}
        ${x.remembered ? ' <span class="flag">기억함</span>' : ""}
        ${x.tpl_maybe ? '<span class="flag tpl-maybe" title="내 스토어 템플릿에 같은 주소의 이미지가 있습니다. 원본 상세에서 빼도 올릴 때 스토어 템플릿 상단·하단은 따로 붙으니 괜찮습니다.">내 스토어 템플릿과 같은 그림일 수 있음</span>' : ""}<br>
        ${x.rows.map((o) => `<a href="#" data-ord="${o}">${this.ol(o)}</a>`).join(" ")}</span></div>`;
  },
  async findCommon(fresh = false, offset = 0) {
    const scope = $("#cl-scope")?.value || "all";
    const useHash = !!$("#cl-hash")?.checked;
    const min = +$("#cl-min").value || 2;
    try {
      if (fresh && useHash) await this._hashFirst(scope);
    } catch (e) { App.toast(e.message, true); }
    const bid = this.bid;
    const box = $("#cl-common");
    if (!offset) box.innerHTML = '<p class="small muted"><span class="spin"></span> 상세 이미지를 세는 중…</p>';
    let d;
    try { d = await App.api(`/api/clean/${bid}/common`, { json: { min, scope, hash: useHash, offset } }); } catch (e) { box.innerHTML = ""; return App.toast(e.message, true); }
    if (bid !== this.bid) return;
    if (offset) {   // 더 보기: 다음 묶음을 이어 붙임
      d.images.forEach((x) => this._groups.set(String(x.id), x));
      $(".cl-imgs", box).insertAdjacentHTML("beforeend", d.images.map((x) => this.commonCard(x)).join(""));
      $("#cl-common-shown").textContent = num(d.shown);
      const mb = $("#cl-common-more");
      if (d.more) { mb.textContent = `더 보기 (남은 ${num(d.more)}묶음 중 ${num(Math.min(150, d.more))}묶음)`; mb.dataset.offset = d.shown; } else mb.remove();
      return;
    }
    const hinfo = d.hashed ? `<span class="muted small">그림 비교: 이미지 ${num(d.hashed.keys)}종 중 ${num(d.hashed.hashed)}종 받음</span>`
      : `<span class="muted small">주소로 셈 (이미지 ${num(d.keys)}종 · 내려받지 않음)</span>`;
    const autoHtml = this.autoImages(d.auto || []);
    const bindAuto = () => $("#cl-auto-rules", box)?.addEventListener("click", (e) => {
      e.preventDefault();
      const r = $("#cl-rules-box");
      if (r) { r.open = true; r.scrollIntoView({ behavior: "smooth", block: "center" }); }
    });
    if (!d.images.length) { box.innerHTML = `<p class="muted small">상품 ${num(d.total)}개 중 ${num(min)}개 이상에 공통인 이미지가 없습니다. ${hinfo}<br>눈으로 보이는데 안 잡히면 <b>[상하단 자리 모아 보기]</b>에서 직접 고르세요.</p>${autoHtml}`; bindAuto(); return; }
    this._groups = new Map(d.images.map((x) => [String(x.id), x]));
    box.innerHTML = `<p class="small">상품 ${num(d.total)}개 중 공통 이미지 <b>${num(d.all)}묶음</b> (상품 많은 순, <span id="cl-common-shown">${num(d.shown)}</span>묶음 보임) — 지울 것의 <b>네모 칸</b>을 고르세요. 그림에 마우스를 올리면 크게 보입니다. ${hinfo}</p>
      <div class="cl-imgs">${d.images.map((x) => this.commonCard(x)).join("")}</div>
      ${d.more ? `<div class="cl-row" style="margin-top:8px"><button class="btn sm" id="cl-common-more" data-offset="${d.shown}">더 보기 (남은 ${num(d.more)}묶음 중 ${num(Math.min(150, d.more))}묶음)</button></div>` : ""}
      <div class="cl-row" style="margin-top:8px"><button class="btn sm" data-all-img="1">보이는 것 전부 선택</button><button class="btn sm" data-all-img="0">전부 해제</button>
        <span class="small">고른 것 <b id="cl-pick-n">0</b>묶음</span>
        <label class="check"><input type="checkbox" id="cl-remember" checked><span>다음에도 자동으로 빼기 (수집 상품 넣기·등록할 때도)</span></label>
        <button class="btn primary" id="cl-common-del">고른 이미지 지우기</button></div>${autoHtml}`;
    bindAuto();
    const pickN = () => { $("#cl-pick-n").textContent = num($$("[data-grp]:checked", box).length); };
    box.onchange = (e) => { if (e.target.matches("[data-grp]")) pickN(); };
    $("#cl-common-more", box)?.addEventListener("click", (e) => this.findCommon(false, +e.currentTarget.dataset.offset));
    $$("[data-all-img]", box).forEach((b) => b.addEventListener("click", () => { $$("[data-grp]", box).forEach((c) => { c.checked = b.dataset.allImg === "1"; }); pickN(); }));
    $("#cl-common-del").addEventListener("click", async () => {
      const groups = $$("[data-grp]:checked", box).map((c) => this._groups.get(c.dataset.grp)?.keys || []).filter((g) => g.length);
      const keys = groups.flat();
      const n = $$("[data-grp]:checked", box).length;
      if (!keys.length) return App.toast("지울 이미지를 골라 주세요.", true);
      if (!await App.yes("공통 이미지 지우기", `고른 이미지 ${num(n)}묶음(주소 ${num(keys.length)}개)을 정리함 상품 상세에서 지웁니다.` + ($("#cl-remember").checked ? "\n다음에도 자동으로 뺍니다(수집 상품 넣기·등록할 때도)." : ""), { label: "지우기", danger: true })) return;
      try {
        const r = await App.api(`/api/clean/${this.bid}/common/remove`, { json: { keys, groups, remember: $("#cl-remember").checked } });
        App.toast(`상품 ${num(r.items)}개에서 이미지 ${num(r.images)}장을 지웠습니다` + (r.remembered ? ` · ${num(r.remembered)}종은 다음에도 자동으로 뺌` : ""));
        this.refresh(); this.findCommon(); this.loadRules();
      } catch (e) { App.toast(e.message, true); }
    });
  },

  /* 중복 썸네일: 대표 썸네일 주소가 같은 상품 묶음 — 하나만 남기고 나머지는 정리함에서 빼기(지움, 되살리기 가능) */
  async findDupThumbs() {
    const bid = this.bid, box = $("#cl-dupth");
    const cat = $("#cl-dupth-cat").checked;
    box.innerHTML = '<p class="small muted"><span class="spin"></span> 찾는 중…</p>';
    let d;
    try { d = await App.api(`/api/clean/${bid}/dupthumbs?same_cat=${cat ? 1 : 0}`); } catch (e) { box.innerHTML = ""; return App.toast(e.message, true); }
    if (bid !== this.bid) return;
    this._dupth = d;
    if (!d.groups.length) { box.innerHTML = `<p class="muted small">상품 ${num(d.total)}개 중 대표 썸네일이 같은 상품이 없습니다${cat ? " (같은 카테고리끼리)" : ""}.</p>`; return; }
    const item = (g, it) => `<label class="cl-dt-it"><input type="radio" name="dt-${g.id}" value="${it.id}" data-dtkeep="${g.id}" ${it.id === g.items[0].id ? "checked" : ""}>
        <span class="cl-dt-st"></span><a href="#" data-ord="${it.ord}">${this.ol(it.ord)}</a> <span class="cl-dt-name" title="${esc(it.name)}">${esc(it.name)}</span>
        <span class="muted">${num(it.price)}원</span>${it.status === "hold" ? ' <span class="flag">보류</span>' : ""}${cat ? "" : `<span class="muted cl-dt-cat" title="${esc(it.category)}">${esc(String(it.category || "").split(">").slice(-1)[0])}</span>`}</label>`;
    const ex = (g) => g.existing.length ? `<div class="cl-dt-ex"><b>이미 있는 원본과 같음</b> ${g.existing.map((x) => `<div class="small">원본 #${x.id} · ${esc(x.name)} · ${num(x.price)}원
        ${x.tags.length ? `<span class="muted">· 출처 ${esc(x.tags.join(", "))}</span>` : ""} <span class="muted">· ${esc(x.where)}</span></div>`).join("")}
        ${g.n_existing > g.existing.length ? `<div class="small muted">외 ${num(g.n_existing - g.existing.length)}개</div>` : ""}
        <label class="cl-dt-it"><input type="radio" name="dt-${g.id}" value="0" data-dtkeep="${g.id}"><span>원본만 남기기 (여기 것 모두 빼기)</span></label></div>` : "";
    box.innerHTML = `<p class="small">대표 썸네일이 같은 묶음 <b>${num(d.n_groups)}개</b> (상품 ${num(d.n_items)}개) · 이미 있는 원본과 같은 것 <b>${num(d.n_existing)}개</b>${d.more ? ` <span class="muted">(${num(d.groups.length)}묶음만 보임)</span>` : ""}
      — 묶음마다 남길 것 하나를 고르세요 (기본: 맨 앞). 뺀 상품은 원본으로 넣지 않고, 위 <b>'지움'</b>에서 되살릴 수 있습니다.</p>
      <div class="cl-row"><button class="btn primary" id="cl-dt-all">추천대로 모두 빼기</button></div>
      <div class="cl-dts">${d.groups.map((g) => `<div class="cl-dt" data-dt="${g.id}">
        <img class="zoomable cl-dt-thumb" src="${esc(g.thumb)}" loading="lazy" referrerpolicy="no-referrer" onerror="onImgError(this)" alt="" title="마우스를 올리면 크게 · 누르면 큰 창">
        <div class="cl-dt-body"><div class="small"><b>${num(g.n_items)}개</b>${g.n_existing ? ` + 원본 ${num(g.n_existing)}개` : ""}${g.category ? ` · <span class="muted">${esc(g.category)}</span>` : ""}</div>
          ${g.items.map((it) => item(g, it)).join("")}${ex(g)}
          <div class="cl-row" style="margin-top:4px"><button class="btn sm danger" data-dtdrop="${g.id}">나머지 빼기</button></div></div></div>`).join("")}</div>`;
    const dropOf = (g) => { const k = +($(`[data-dtkeep="${g.id}"]:checked`, box)?.value ?? g.items[0].id); return g.items.filter((it) => it.id !== k).map((it) => it.id); };
    const paint = () => d.groups.forEach((g) => { const drop = new Set(dropOf(g)); $$(`[data-dt="${g.id}"] [data-dtkeep]`, box).forEach((r) => { const st = r.parentElement.querySelector(".cl-dt-st"); if (st) { st.textContent = drop.has(+r.value) ? "뺌" : "남김"; st.className = "cl-dt-st " + (drop.has(+r.value) ? "rm" : "keep"); } }); });
    paint();
    box.onchange = (e) => { if (e.target.matches("[data-dtkeep]")) paint(); };
    $$("[data-dtdrop]", box).forEach((b) => b.addEventListener("click", async () => {
      const g = d.groups.find((x) => x.id === b.dataset.dtdrop);
      const ids = dropOf(g);
      if (!ids.length) return;
      if (await this.del(ids)) this.findDupThumbs();
    }));
    $("#cl-dt-all").addEventListener("click", async () => {
      const ids = d.groups.flatMap(dropOf);
      if (!ids.length) return App.toast("뺄 상품이 없습니다.", true);
      if (!await App.yes("추천대로 모두 빼기", `대표 썸네일이 같은 ${num(d.groups.length)}묶음에서 남길 것 하나씩만 두고 상품 ${num(ids.length)}개를 정리함에서 뺍니다 (원본으로 넣지 않음).\n위 '지움'에서 되살릴 수 있습니다.`, { label: `${num(ids.length)}개 빼기`, danger: true })) return;
      if (await this.del(ids)) this.findDupThumbs();
    });
  },

  /* 이미 지우기로 한 이미지: 이 묶음을 넣을 때 기억한 배너를 자동으로 뺀 기록 — 연하게, 보기만 (고르기 없음) */
  autoImages(list) {
    if (!list.length) return "";
    const tip = (x) => `넣을 때 상품 ${num(x.count)}개에서 이미지 ${num(x.imgs)}장을 뺐습니다` + ((x.urls || []).length > 1 ? "\n" + x.urls.map((u) => `${u[0]} (${num(u[1])}장)`).join("\n") : "");
    return `<details class="cl-auto" id="cl-auto" open><summary>이미 지우기로 한 이미지 ${num(list.length)}묶음</summary>
      <p class="small muted" style="margin:4px 0 0">이 묶음을 넣을 때 기억한 배너를 자동으로 뺀 것입니다 — 확인만 하세요 (고를 필요 없음).
        <a href="#" id="cl-auto-rules">기억한 이미지 보기·그만 빼기 ›</a></p>
      <div class="cl-imgs">${list.map((x) => `<div class="cl-img auto" title="${esc(tip(x))}">
        <img class="zoomable" src="${esc(x.src)}" loading="lazy" referrerpolicy="no-referrer" onerror="onImgError(this)" alt=""><span><b>${num(x.count)}개</b> 상품 · ${esc(x.pos)}
        ${x.n_urls > 1 ? `<span class="flag" title="주소가 다른 같은 그림 ${x.n_urls}개">주소 ${num(x.n_urls)}개</span>` : ""}
        <span class="cl-auto-why">${x.still ? "이미 지우기로 한 이미지 — 넣을 때 자동으로 뺐어요 (올릴 때도 빠짐)" : "넣을 때 자동으로 뺐어요 — 지금은 기억에서 지워 다음부터는 안 뺌"}</span></span></div>`).join("")}</div></details>`;
  },

  /* 상하단 자리 모아 보기: 상품마다 맨 위 3장·맨 아래 3장 — 눌러서 고르고 지우기 */
  async edgeView(page = 1) {
    const box = $("#cl-common");
    let d;
    const bid = this.bid;
    try { d = await App.api(`/api/clean/${bid}/edges?page=${page}&size=40`); } catch (e) { return App.toast(e.message, true); }
    if (bid !== this.bid) return;
    this._edgePick = this._edgePick || new Set();
    const pages = Math.max(1, Math.ceil(d.total / d.size));
    const cell = (x) => `<span class="cl-edge-img ${this._edgePick.has(x.src) ? "on" : ""}" title="${x.tpl_maybe ? "내 스토어 템플릿과 같은 그림일 수 있음 (빼도 올릴 때 템플릿은 따로 붙음) · " : ""}${x.remembered ? "기억한 배너 · " : ""}네모 칸을 눌러 고르기 · 그림에 마우스를 올리면 크게">
        <input type="checkbox" data-esrc="${esc(x.src)}" ${this._edgePick.has(x.src) ? "checked" : ""}><img class="zoomable" src="${esc(x.src)}" loading="lazy" referrerpolicy="no-referrer" onerror="onImgError(this)" alt="">${x.remembered ? "<i>기억함</i>" : x.tpl_maybe ? "<i>내 템플릿?</i>" : ""}</span>`;
    box.innerHTML = `<p class="small">상품 ${num(d.total)}개 · 맨 위 3장 | 맨 아래 3장 — 다른 스토어 배너·전화번호 그림의 <b>네모 칸</b>을 눌러 고르세요 (빨간 테두리) · 그림에 마우스를 올리면 크게.</p>
      <div class="cl-edges">${d.items.map((it) => `<div class="cl-edge-row"><a href="#" data-ord="${it.ord}" class="cl-edge-no">${this.ol(it.ord)}</a>
        <div class="cl-edge-set">${it.top.map(cell).join("") || '<span class="muted small">이미지 없음</span>'}</div><span class="cl-edge-sep">|</span>
        <div class="cl-edge-set">${it.bottom.map(cell).join("")}</div></div>`).join("")}</div>
      <div class="cl-row" style="margin-top:8px">
        <button class="btn sm" data-epg="${page - 1}" ${page <= 1 ? "disabled" : ""}>‹ 이전</button><span class="small">${num(page)} / ${num(pages)} 쪽</span>
        <button class="btn sm" data-epg="${page + 1}" ${page >= pages ? "disabled" : ""}>다음 ›</button>
        <span class="small">고른 이미지 <b id="cl-epick-n">${num(this._edgePick.size)}</b>장</span>
        <label class="check" title="고른 것과 같은 그림(주소가 달라도)을 이 묶음 전체에서 같이 지움 — 그림 비교로 받아 둔 이미지만"><input type="checkbox" id="cl-eexp" checked><span>같은 그림 묶음까지</span></label>
        <label class="check"><input type="checkbox" id="cl-erem" checked><span>다음에도 자동으로 빼기</span></label>
        <button class="btn sm" id="cl-eclear">고른 것 풀기</button>
        <button class="btn primary" id="cl-edel">고른 이미지 지우기</button>
        <button class="btn sm" id="cl-eback">공통 이미지 목록으로</button></div>`;
    $$("[data-esrc]", box).forEach((b) => b.addEventListener("change", () => {
      const v = b.dataset.esrc;
      if (b.checked) this._edgePick.add(v); else this._edgePick.delete(v);
      $$(`[data-esrc="${CSS.escape(v)}"]`, box).forEach((x) => { x.checked = b.checked; x.parentElement.classList.toggle("on", b.checked); });
      $("#cl-epick-n").textContent = num(this._edgePick.size);
    }));
    $$("[data-epg]", box).forEach((b) => b.addEventListener("click", () => this.edgeView(+b.dataset.epg)));
    $("#cl-eclear").addEventListener("click", () => { this._edgePick.clear(); this.edgeView(page); });
    $("#cl-eback").addEventListener("click", () => this.findCommon());
    $("#cl-edel").addEventListener("click", async () => {
      const srcs = [...this._edgePick];
      if (!srcs.length) return App.toast("지울 이미지를 눌러 고르세요.", true);
      const exp = $("#cl-eexp").checked, rem = $("#cl-erem").checked;
      if (!await App.yes("고른 이미지 지우기", `고른 이미지 ${num(srcs.length)}장` + (exp ? "과 같은 그림" : "") + "을 정리함 상품 상세에서 지웁니다." + (rem ? "\n다음에도 자동으로 뺍니다(수집 상품 넣기·등록할 때도)." : ""), { label: "지우기", danger: true })) return;
      try {
        const r = await App.api(`/api/clean/${this.bid}/common/remove`, { json: { srcs, expand: exp, remember: rem } });
        App.toast(`상품 ${num(r.items)}개에서 이미지 ${num(r.images)}장을 지웠습니다` + (r.remembered ? ` · ${num(r.remembered)}종은 다음에도 자동으로 뺌` : ""));
        this._edgePick.clear();
        this.refresh(); this.loadRules(); this.edgeView(page);
      } catch (e) { App.toast(e.message, true); }
    });
  },

  async loadRules() {
    const rs = await App.api("/api/clean/rules");
    const box = $("#cl-rules");
    if (!box) return;
    box.innerHTML = rs.length ? `<div class="cl-imgs">${rs.map((r) => `<div class="cl-img"><img src="${esc(r.value)}" loading="lazy" onerror="onImgError(this)">
      <span>${when(r.created_at)} · <button class="link-btn" data-rule="${r.id}">그만 빼기</button></span></div>`).join("")}</div>` : '<p class="muted small">기억한 이미지가 없습니다.</p>';
    $$("[data-rule]", box).forEach((b) => b.addEventListener("click", async () => { if (!await App.yes("기억한 이미지 그만 빼기", "이 이미지를 다음에 올리는 엑셀에서 더는 자동으로 빼지 않습니다 (이미 뺀 상품은 그대로).", { label: "그만 빼기" })) return; await App.api("/api/clean/rules/delete", { json: { ids: [+b.dataset.rule] } }); this.loadRules(); }));
  },

  // ③ 전화번호
  async findPhones() {
    const bid = this.bid;
    const rows = await App.api(`/api/clean/${bid}/phones`, { json: {} });
    if (bid !== this.bid) return;
    const box = $("#cl-phone");
    if (!rows.length) { box.innerHTML = '<p class="muted small">찾은 전화번호가 없습니다.</p>'; return; }
    const n = rows.reduce((a, r) => a + r.hits.length, 0);
    box.innerHTML = `<p class="small">상품 ${num(rows.length)}개에서 ${num(n)}개 찾음</p>
      <table class="grid"><thead><tr><th class="w-num">${this.isSrc ? "번호" : "행"}</th><th>상품명</th><th>찾은 번호</th></tr></thead><tbody>
      ${rows.map((r) => `<tr><td class="num"><a href="#" data-ord="${r.ord}">${r.ord}</a></td><td class="small">${esc(r.name)}</td>
        <td>${r.hits.map((h) => `<label class="ph ${h.kind}"><input type="checkbox" data-ph="${r.id}" data-t="${esc(h.text)}" ${h.kind === "red" ? "checked" : ""}> ${esc(h.text)} <span class="muted">${esc(h.where)}</span></label>`).join(" ")}</td></tr>`).join("")}
      </tbody></table>
      <div class="cl-row" style="margin-top:8px"><button class="btn sm" data-phsel="red">빨강만 선택</button><button class="btn sm" data-phsel="all">전부 선택</button><button class="btn sm" data-phsel="none">전부 해제</button>
        <button class="btn primary" id="cl-phone-del">고른 번호 지우기</button></div>`;
    $$("[data-phsel]", box).forEach((b) => b.addEventListener("click", () => $$("[data-ph]", box).forEach((c) => {
      c.checked = b.dataset.phsel === "all" || (b.dataset.phsel === "red" && c.closest(".ph").classList.contains("red"));
    })));
    $("#cl-phone-del").addEventListener("click", async () => {
      const picks = $$("[data-ph]:checked", box).map((c) => ({ id: +c.dataset.ph, text: c.dataset.t }));
      if (!picks.length) return App.toast("지울 번호를 골라 주세요.", true);
      if (!await App.yes("전화번호 지우기", `고른 번호 ${num(picks.length)}개를 정리함 상품 상세에서 지웁니다.`, { label: "지우기", danger: true })) return;
      let r;
      try { r = await App.api("/api/clean/phones/remove", { json: { picks } }); } catch (err) { return App.toast(err.message, true); }
      App.toast(`상품 ${num(r.items)}개에서 번호 ${num(r.removed)}개를 지웠습니다`);
      this.refresh(); this.findPhones();
    });
  },

  // ④ 상세 편집
  async openEditor(ord) {
    let it;
    const bid = this.bid;
    try { it = await App.api(`/api/clean/item?batch_id=${bid}&ord=${ord}`); } catch (e) { return App.toast(e.message, true); }
    if (bid !== this.bid || it.batch_id !== bid) return;   // 그새 다른 묶음으로 바꿈 → 섞지 않음
    this.ed = it;
    $("#cl-ord").value = it.ord;
    const r = it.row;
    $("#cl-ed-info").innerHTML = `<b>${this.ol(it.ord)}</b>${this.isSrc && it.source_id ? ` · 원본 #${it.source_id}` : ""} · ${esc(it.name)} · ${num(it.price)}원 · <span class="badge ${{ new: "s-planned", hold: "s-fail", deleted: "s-deleted", sent: "s-success" }[it.status]}">${{ new: "정리 중", hold: "생활화학 보류", deleted: this.isSrc ? "뺌" : "지움", sent: this.isSrc ? "원본에 반영함" : "원본으로 넣음" }[it.status]}</span>${it.edited ? ' <span class="flag">고침</span>' : ""}`;
    $("#cl-ed-revert").disabled = !it.has_orig;
    const fr = $("#cl-frame");
    fr.onload = () => this.armEditor(fr);
    fr.srcdoc = `<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer"><style>
      body{margin:0;padding:8px 12px;font:15px/1.5 sans-serif;color:#111;max-width:860px} img{max-width:100%;height:auto;cursor:pointer;min-width:48px;min-height:32px;background:#f3f4f6}
      img:hover{outline:3px dashed #f59e0b} img.cl-sel{outline:4px solid #ef4444} video,iframe{display:block;margin:0 auto;max-width:100%}</style><body>${cleanSafe(r["상세설명"])}</body>`;
  },

  armEditor(fr) {
    const doc = fr.contentDocument;
    if (!doc) return;
    if (this.done) return;   // 끝난 묶음은 보기만
    doc.designMode = "on";
    const unsel = () => doc.querySelectorAll("img.cl-sel").forEach((x) => x.classList.remove("cl-sel"));
    doc.addEventListener("click", (e) => {
      unsel();
      if (e.target.tagName === "IMG") {
        e.preventDefault();
        e.target.classList.add("cl-sel");
        const rg = doc.createRange();
        rg.selectNode(e.target);
        const s = doc.getSelection();
        s.removeAllRanges();
        s.addRange(rg);
      }
    });
    doc.addEventListener("keydown", (e) => {
      const sel = doc.querySelector("img.cl-sel");
      if (sel && (e.key === "Delete" || e.key === "Backspace")) {
        e.preventDefault();
        const rg = doc.createRange();
        rg.selectNode(sel);
        const s = doc.getSelection();
        s.removeAllRanges();
        s.addRange(rg);
        doc.execCommand("delete");   // 브라우저 되돌리기(Ctrl+Z)에 남도록
      }
    });
  },

  async saveEditor() {
    if (!this.ed) return;
    const doc = $("#cl-frame").contentDocument;
    doc.querySelectorAll("img.cl-sel").forEach((x) => x.classList.remove("cl-sel"));
    doc.querySelectorAll("[class='']").forEach((x) => x.removeAttribute("class"));
    try {
      const r = await App.api(`/api/clean/item/${this.ed.id}/detail`, { json: { html: doc.body.innerHTML } });
      App.toast(`${this.ol(this.ed.ord)} 상세를 반영했습니다 (이미지 ${num(r.images)}장)`);
      this.refresh();
      this.openEditor(this.ed.ord);
    } catch (e) { App.toast(e.message, true); }
  },

  async revertEditor() {
    if (!this.ed || !await App.yes("처음 상세로 되돌리기", "이 상품의 상세를 처음(엑셀에서 올린 그대로)으로 되돌릴까요?", { label: "되돌리기", danger: true })) return;
    await App.api(`/api/clean/item/${this.ed.id}/revert`, { json: {} });
    App.toast("처음 상세로 되돌렸습니다");
    this.refresh();
    this.openEditor(this.ed.ord);
  },

  // ⑤ 잘린·빈 상세 · ⑥ 빈 칸
  listHtml(rows, what, extra) {
    return rows.length ? `<div class="cl-list">${rows.map((r) => `<label class="check"><input type="checkbox" data-pick="${r.id}" checked>
      <span><a href="#" data-ord="${r.ord}">${this.ol(r.ord)}</a> · ${esc(r.name)} ${extra ? `<span class="muted small">${extra(r)}</span>` : ""}</span></label>`).join("")}</div>`
      : `<p class="muted small">${what} 없음</p>`;
  },

  async findBroken() {
    const bid = this.bid;
    const d = await App.api(`/api/clean/${bid}/broken`, { json: {} });
    if (bid !== this.bid) return;
    const box = $("#cl-broken");
    box.innerHTML = `<h3 class="sec-title">① 글자수 한도로 잘린 상세 ${num(d.cut.length)}개</h3>${this.listHtml(d.cut, "잘린 상세", (r) => `${num(r.length)}자`)}
      <h3 class="sec-title">② 빈 상세 ${num(d.empty.length)}개</h3>${this.listHtml(d.empty, "빈 상세")}
      ${d.cut.length + d.empty.length ? '<div class="cl-row" style="margin-top:8px"><button class="btn danger" data-del-picked>고른 상품 지우기</button></div>' : ""}`;
    this.bindPickedDelete(box, () => this.findBroken());
  },

  async findMissing() {
    const cols = $$("[data-mcol]:checked").map((c) => c.dataset.mcol);
    const bid = this.bid;
    const rows = await App.api(`/api/clean/${bid}/missing`, { json: { cols } });
    if (bid !== this.bid) return;
    const box = $("#cl-miss");
    box.innerHTML = `<p class="small">${num(rows.length)}개</p>${this.listHtml(rows, "빈 칸 상품", (r) => `비어 있음: ${r.missing.join(", ")}`)}
      ${rows.length ? '<div class="cl-row" style="margin-top:8px"><button class="btn danger" data-del-picked>고른 상품 지우기</button></div>' : ""}`;
    this.bindPickedDelete(box, () => this.findMissing());
  },

  bindPickedDelete(box, again) {
    $("[data-del-picked]", box)?.addEventListener("click", async () => {
      const ids = $$("[data-pick]:checked", box).map((c) => +c.dataset.pick);
      if (!ids.length) return App.toast("고른 상품이 없습니다.", true);
      if (!await App.yes("정리함에서 지우기", `${num(ids.length)}개를 정리함에서 지울까요?`, { label: "지우기", danger: true })) return;
      await this.del(ids);
      again();
    });
  },

  // ⑦ 카테고리·생활화학
  async checkCats() {
    const box = $("#cl-cat");
    if (!box) return;
    const bid = this.bid;
    const d = await App.api(`/api/clean/${bid}/categories`, { json: {} });
    if (bid !== this.bid) return;
    if (!d.have_categories) { box.innerHTML = '<div class="notice warn">네이버 카테고리 목록이 아직 없습니다. 원본 상품 → 카테고리 맞추기에서 목록을 받아 주세요.</div>'; return; }
    const bad = d.groups.filter((g) => !["ok", "mapped"].includes(g.status));
    this.catAll = this.catAll || false;
    const show = this.catAll ? d.groups : bad;
    box.innerHTML = `<p class="small">카테고리 ${num(d.groups.length)}종 · 문제 ${num(bad.length)}종 (${num(bad.reduce((a, g) => a + g.count, 0))}개 상품) ·
        <a href="#" id="cl-cat-all">${this.catAll ? "문제 있는 것만 보기" : "전부 보기"}</a></p>
      ${show.length ? `<table class="grid"><thead><tr><th>엑셀 카테고리</th><th class="w-num">상품</th><th>상태</th><th>생활화학 인증 대상</th><th></th></tr></thead><tbody>
      ${show.map((g, i) => { const [l, c] = CAT_STATUS[g.status] || [g.status, ""]; return `<tr><td class="small">${esc(g.category || "(빈 칸)")}${g.naver && g.naver !== g.category ? `<div class="muted">→ ${esc(g.naver)}</div>` : ""}</td>
        <td class="num">${num(g.count)}${g.hold ? ` <span class="muted small">(보류 ${num(g.hold)})</span>` : ""}</td><td><span class="badge ${c}">${esc(l)}</span></td>
        <td class="small">${g.chem === true ? '<b class="c-err">대상</b>' : g.chem === false ? "아님" : '<span class="muted">모름 (생활화학 판정 때 확인)</span>'}</td>
        <td><button class="btn sm" data-cat-i="${i}">바꾸기</button></td></tr>`; }).join("")}</tbody></table>` : '<p class="muted small">문제 있는 카테고리가 없습니다.</p>'}`;
    $("#cl-cat-all").addEventListener("click", (e) => { e.preventDefault(); this.catAll = !this.catAll; this.checkCats(); });
    $$("[data-cat-i]", box).forEach((b) => b.addEventListener("click", () => {
      const g = show[+b.dataset.catI];
      App.pickCategory({ current: g.naver || g.category, what: `정리함의 '${g.category || "빈 칸"}' 상품 ${num(g.count)}개`, suggest: g.suggest,
        note: "정리함에서 이 카테고리인 상품을 모두 고른 카테고리로 바꿉니다 (생활화학 판정은 다시 해야 함).",
        save: async (to) => { const r = await App.api(`/api/clean/${this.bid}/category`, { json: { from: g.category, to } }); App.toast(`${num(r.count)}개를 '${to}'(으)로 바꿨습니다`); },
        after: () => { this.checkCats(); this.loadHold(); this.refresh(); } });
    }));
  },

  async loadHold() {
    const box = $("#cl-hold");
    if (!box || !this.bid) return;
    const bid = this.bid;
    const rows = await App.api(`/api/clean/${bid}/hold`);
    if (bid !== this.bid) return;
    if (!rows.length) { box.innerHTML = ""; return; }
    box.innerHTML = `<h3 class="sec-title c-err" style="margin-top:14px">생활화학 보류 ${num(rows.length)}개 — 검수해 주세요</h3>
      <p class="small muted" style="margin:0 0 6px">화학제품(세제·방향제·살충제·코팅제·접착제·양초 등)은 신고번호 없이 올리면 안 됩니다. 다른 카테고리로 옮겨 올리면 네이버 카테고리 회피 제재·화학제품안전법 위반 위험이 있습니다.
        화학제품이 아닌 물건이면 '물건으로' → 카테고리 그대로 '인증 대상 아님'으로 올라갑니다.</p>
      <table class="grid"><thead><tr><th class="w-check"><input type="checkbox" id="cl-hold-all"></th><th class="w-thumb"></th><th>상품</th><th>카테고리</th><th>판정</th><th></th></tr></thead><tbody>
      ${rows.map((r) => `<tr><td class="w-check"><input type="checkbox" data-hold="${r.id}"></td><td>${img(r.thumb)}</td>
        <td><a href="#" data-ord="${r.ord}">${r.ord}행</a> · ${esc(r.name)}</td><td class="small">${esc(r.category)}</td>
        <td><span class="badge s-fail">${esc(CHEM_LABEL[r.chem] || r.chem)}</span><div class="small muted">${esc(r.chem_reason)}</div></td>
        <td class="nowrap"><button class="btn sm" data-hk="tool" data-id="${r.id}">물건으로</button> <button class="btn sm" data-hcat="${r.id}">카테고리 바꾸기</button></td></tr>`).join("")}
      </tbody></table>
      <div class="cl-row" style="margin-top:8px"><span class="small">고른 것:</span><button class="btn sm" data-hbulk="tool">물건으로</button>
        <button class="btn sm" data-hbulk="chemical">화학제품으로</button><button class="btn sm danger" data-hbulk="delete">지우기</button></div>`;
    const picked = () => $$("[data-hold]:checked", box).map((c) => +c.dataset.hold);
    $("#cl-hold-all").addEventListener("change", (e) => $$("[data-hold]", box).forEach((c) => { c.checked = e.target.checked; }));
    const setKind = async (ids, kind) => {
      if (!ids.length) return App.toast("고른 상품이 없습니다.", true);
      if (!await App.yes(kind === "tool" ? "물건으로 판정" : "화학제품으로 판정", `보류 상품 ${num(ids.length)}개를 ${kind === "tool" ? "'물건'으로 바꿉니다 — 카테고리 그대로 '인증 대상 아님'으로 올라갑니다" : "'화학제품'으로 둡니다 — 올리지 않습니다"}.`, { label: "바꾸기" })) return;
      if (!ids.length) return App.toast("고른 상품이 없습니다.", true);
      const r = await App.api("/api/clean/items/chem", { json: { ids, kind } });
      App.toast(`${num(r.count)}개를 '${CHEM_LABEL[kind]}'(으)로 정했습니다`);
      this.loadHold(); this.refresh();
    };
    $$("[data-hk]", box).forEach((b) => b.addEventListener("click", () => setKind([+b.dataset.id], b.dataset.hk)));
    $$("[data-hbulk]", box).forEach((b) => b.addEventListener("click", async () => {
      const ids = picked();
      if (b.dataset.hbulk === "delete") {
        if (!ids.length) return App.toast("고른 상품이 없습니다.", true);
        if (!await App.yes("보류 상품 지우기", `보류 상품 ${num(ids.length)}개를 정리함에서 지울까요? (아직 원본이 아니라 정리함에서만 지움)`, { label: "지우기", danger: true })) return;
        await this.del(ids); this.loadHold();
      } else setKind(ids, b.dataset.hbulk);
    }));
    $$("[data-hcat]", box).forEach((b) => b.addEventListener("click", () => {
      const r = rows.find((x) => x.id === +b.dataset.hcat);
      App.pickCategory({ current: r.category, what: `${r.ord}행 · ${r.name}`,
        note: "이 상품의 카테고리를 바꿉니다. 바꾼 뒤 '생활화학 판정'을 다시 누르면 새 카테고리 기준으로 판정합니다. <b>화학제품을 인증이 필요 없는 카테고리로 옮겨 올리는 것은 위험합니다.</b>",
        save: async (to) => { await App.api(`/api/clean/${this.bid}/category`, { json: { to, ids: [r.id] } }); App.toast(`'${to}'(으)로 바꿨습니다 — 생활화학 판정을 다시 눌러 주세요`); },
        after: () => { this.loadHold(); this.refresh(); this.checkCats(); } });
    }));
  },
});
