/* 한눈에 보기: 전체 숫자, 시작 순서, 스토어별 사용량 */
"use strict";

App.page("home", {
  async mount(el) {
    el.innerHTML = `<div class="page">
      <header class="page-head"><h1>한눈에 보기</h1>
        <div class="head-actions"><a class="btn" href="#inventory">원본 상품</a><a class="btn primary" href="#listings">등록하러 가기</a></div></header>
      <section class="card pad h-jobs" id="h-jobs" hidden></section>
      <section class="card pad h-memo"><div class="sec-head"><h2>업무 메모</h2><span class="muted small" id="h-memo-st">오늘 할 일·하고 있는 일 · 적는 대로 저장</span></div>
        <textarea id="h-memo" placeholder="예)
□ 오늘: 뉴시즌8 눈검수 30쪽까지
□ 온누리 → 레드꼬꼬 남은 자리 채우기
■ 진행 중: 마하mall 최신화 (11/6 시작)"></textarea></section>
      <div class="tiles" id="h-tiles"></div>
      <div id="h-steps"></div>
      <section class="card pad">
        <div class="sec-head"><h2>스토어별 사용량</h2><span class="muted small">사업자별 · 네이버 상품·고구마(전시중지)·등록 대기 포함 · 누르면 그 스토어 복사본</span></div>
        <div id="h-stores" class="h-stores"></div>
      </section>
    </div>`;
    this.el = el;
    App.api("/api/home/memo").then((m) => {
      const ta = $("#h-memo");
      if (!ta) return;
      ta.value = m.memo || "";
      if (m.at) $("#h-memo-st").textContent = `${when(m.at)} 저장`;
      autoSaveMemo(ta, $("#h-memo-st"), (text) => App.api("/api/home/memo", { json: { memo: text } }));
    }).catch(() => {});
    this.onDone = () => this.load();
    App.on("task-done", this.onDone);
    App.on("run-done", this.onDone);
    await this.load();
  },
  unmount() { App.off("task-done", this.onDone); App.off("run-done", this.onDone); },

  /* 밤사이 끝난 작업: 지난번 [확인했어요] 뒤에 끝난 작업 (서버에 남겨 껐다 켜도 그대로) + 진행 중 */
  async loadJobs() {
    let d;
    try { d = await App.api("/api/home/jobs"); } catch (e) { return; }
    const box = $("#h-jobs");
    if (!box) return;
    this._jobsAt = d.now;
    if (!d.total && !d.running) { box.hidden = true; setHtml(box, ""); return; }
    box.hidden = false;
    box.classList.toggle("has-fail", !!(d.fail || d.bad));
    const go = (r) => {   // 실패·한도로 남은 것 → 그 스토어 복사본 (한 곳이면), 아니면 작업 기록
      if (!(r.n_fail || r.n_held || ["error", "stopped", "lost"].includes(r.status))) return `<a class="go" href="#runs">작업 기록</a>`;
      const s = r.stores || [];
      if (s.length === 1) {
        const q = r.kind === "upload" ? (s[0].fail ? "status=fail" : "wait=held") : "wait=push";
        return `<a class="go" href="#listings?store_id=${s[0].id}&${q}" title="${esc(s[0].name)} 복사본에서 ${r.kind === "upload" ? (s[0].fail ? "실패" : "한도로 남은 것") : "네이버 반영 대기"}만 보기">${r.n_fail ? "실패" : "남은 것"} 보기</a>`;
      }
      return `<a class="go" href="#runs?st=problem" title="작업 기록에서 스토어별로 보기">${s.length ? `스토어 ${s.length}곳 · ` : ""}작업 기록</a>`;
    };
    const parts = [`성공 <b class="c-ok">${num(d.ok)}</b>`, d.fail ? `실패 <b class="st-fail">${num(d.fail)}</b>` : "", d.held ? `한도로 남음 <b class="st-held">${num(d.held)}</b>` : "",
      d.bad ? `중단·오류 <b class="c-err">${num(d.bad)}</b>개` : ""].filter(Boolean);
    setHtml(box, `<div class="sec-head"><h2>밤사이 끝난 작업</h2>
        <span class="h-jobs-sum">${d.total ? `끝난 작업 <b>${num(d.total)}개</b> — ${parts.join(" · ")}` : "새로 끝난 작업 없음"}${d.running ? ` · <a href="#runs?st=running">진행 중 <b>${num(d.running)}개</b></a>` : ""}</span>
        <span class="muted small">${when(d.since)} 뒤</span>
        <span class="head-actions" style="margin-left:auto"><a class="btn sm" href="#runs?st=${d.fail || d.held || d.bad ? "problem" : ""}">자세히</a>${d.total ? '<button class="btn sm primary" id="h-jobs-ok">확인했어요</button>' : ""}</span></div>
      ${d.rows.length ? `<ul>${d.rows.map((r) => `<li><span class="t" title="${stamp(r.ended_at)}">${when(r.ended_at)}</span>
        <span class="w" title="${esc(r.title)}${r.result ? `\n${esc(r.result)}` : ""}${r.error ? `\n${esc(r.error)}` : ""}">${esc(r.title)}${r.store ? ` <span class="muted small">· ${esc(r.store)}</span>` : ""}</span>
        ${doneBadge(r.status, r.n_ok, r.n_fail, r.n_held)}${go(r)}</li>`).join("")}</ul>${d.total > d.rows.length ? `<p class="muted small">외 ${num(d.total - d.rows.length)}개는 작업 기록에서</p>` : ""}` : ""}`);
    $("#h-jobs-ok")?.addEventListener("click", async () => {
      try { await App.api("/api/home/jobs/seen", { json: { at: this._jobsAt } }); } catch (e) { return App.toast(e.message, true); }
      this.loadJobs();
    });
  },

  async load() {
    this.loadJobs();
    const [st, stores] = await Promise.all([App.refreshState(), App.loadStores()]);
    const s = st.stats;
    $("#h-tiles").innerHTML = [
      ["원본 상품", s.sources, "var(--text-2)"], ["등록 가능 원본", s.sources_valid, "var(--idle)"],
      ["안 쓴 상품명 후보", s.names_free, "var(--info)"], ["판매 중", s.registered, "var(--ok)"],
      ["할 일 대기", s.pending, "var(--warn)"], ["판매 이력 있는 복사본", s.sold, "var(--warn)"], ["잠금", s.locked, "var(--info)"], ["실패", s.failed, "var(--err)"],
    ].map(([l, n, c]) => `<div class="tile static" style="--dot:${c}"><div class="t-label">${l}</div><div class="t-num">${num(n)}</div></div>`).join("");

    const steps = [
      [s.stores > 0, "스토어 추가", "스토어마다 커머스API 키를 넣습니다. 여러 개는 한 번에 붙여 넣을 수 있습니다.", "#stores"],
      [st.categories > 0, "카테고리 받기", "스토어 화면의 '연결 확인'이나 설정 화면에서 받습니다.", "#stores"],
      [s.sources > 0, "수집 상품 넣기", "화면 어디에나 엑셀을 끌어다 놓아도 됩니다.", "#inventory"],
      [s.pending + s.registered > 0, "다른 스토어로 복사", "원본 상품에서 원본을 걸러 고르고 보낼 스토어(1~2곳)를 고릅니다.", "#inventory"],
      [s.names > s.sources, "상품명 바꾸기", "복사본에서 스토어를 고르고 '상품명 변경 필요'를 AI 키워드·AI로 짓기·셔플로 바꿉니다.", "#listings"],
      [s.registered > 0, "등록 시작", "복사본 화면에서 스토어를 고르고 시작합니다.", "#listings"],
    ];
    $("#h-steps").innerHTML = steps.every((x) => x[0]) ? "" : `<section class="card pad steps">
      <h2>시작 순서</h2><ol>${steps.map(([done, t, d, href]) =>
        `<li class="${done ? "done" : ""}"><a href="${href}"><b>${t}</b><span class="muted small">${d}</span></a></li>`).join("")}</ol></section>`;

    $("#h-stores").onclick = (e) => { const c = e.target.closest("[data-go]"); if (c && !e.target.closest("a")) App.go(c.dataset.go); };
    $("#h-stores").innerHTML = stores.length ? byBusiness(stores).map(([biz, ss]) => `<div class="h-biz">
        <div class="h-biz-title">${esc(biz)} <span class="muted small">스토어 ${ss.length}</span></div>
        <div class="h-biz-cards">${ss.map((x) => `<div class="h-store ${x.enabled ? "" : "off"} ${regionCls(x)}" data-go="#listings?store_id=${x.id}" title="누르면 이 스토어 복사본">
          <div class="st-card-head"><span class="code">${esc(x.code)}</span><b>${esc(x.name)}</b>${x.has_keys ? "" : '<span class="flag warn">키 없음</span>'}${x.ship_region ? `<span class="region-tag">${REGION[x.ship_region]}</span>` : ""}</div>
          ${storeUsage(x)}
          <div class="st-meta"><a href="#listings?store_id=${x.id}&status=pending" title="대기·처리 중 (새로 등록·최신화·내리기 대기, 한도·멈춤으로 남은 것, 지금 처리 중) — 눌러서 종류별로 보기">대기 ${num(x.n_pending + x.n_ops)}</a>${x.n_fail ? ` · <span class="c-err">실패 ${num(x.n_fail)}</span>` : ""}${x.n_sold ? ` · 판매됨 ${num(x.n_sold)}` : ""}${x.oldest_at ? ` · 가장 오래된 것 ${age(x.oldest_at)}` : ""}</div>
          ${storeLinks(x)}
        </div>`).join("")}</div></div>`).join("") : `<p class="muted">아직 스토어가 없습니다. <a href="#stores">스토어 추가</a></p>`;
  },
});
