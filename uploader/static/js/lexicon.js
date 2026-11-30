/* 금지어: 상품명에 넣지 않을 말(브랜드·캐릭터·명품·효능·인증 표현 등)과 키프리스 상표 확인 */
"use strict";

App.page("lexicon", {
  async mount(el) {
    const [d, tm] = await Promise.all([App.api("/api/lexicon"), App.api("/api/trademark")]);
    const count = d.blocked ? d.blocked.split(",").filter((w) => w.trim()).length : 0;
    el.innerHTML = `<div class="page">
      <header class="page-head"><h1>금지어</h1>
        <div class="head-actions"><span class="muted" id="lx-msg"></span>
          <label class="btn"><input type="file" id="lx-block-file" accept=".txt,.csv" hidden>파일에서 가져오기</label>
          <button class="btn primary" id="lx-save">저장</button></div></header>

      <section class="card pad">
        <div class="sec-head"><h2>금지어 <span class="muted small" id="lx-count">${num(count)}개</span></h2>
          <span class="muted small">쉼표나 줄바꿈으로 구분 · 파일 가져오기는 이미 있는 단어를 빼고 더합니다</span></div>
        <textarea id="lx-block" rows="16" spellcheck="false">${esc(d.blocked)}</textarea>
        <p class="muted small">업스타 기준상품명과 AI 키워드에서 이 단어(단어 단위로 같은 것)를 빼고 상품명을 만듭니다. 브랜드·캐릭터·명품 이름은 반드시 넣어 두세요.
          기본으로 상표에서 온 말(포크레인·호치키스 등), 브랜드(이케아·다이슨 등), 캐릭터·명품 이름, 근거 없이 쓰면 안 되는 효능·인증·원산지 표현이 들어 있습니다.
          업스타 기준상품명에 이 단어가 들어 있으면 원본 상품 화면에 경고로 보입니다.</p>
        <div id="bf-new"></div>
      </section>

      <section class="card pad" id="bf-sec">
        <div class="sec-head"><h2>나중에 찾은 금지어 한 번에 고치기</h2></div>
        <p class="muted small">금지어를 나중에 넣었으면 이미 만든 상품명(업스타 기준상품명·복사본·상품명 후보)에 그 단어가 남아 있을 수 있습니다.
          단어를 골라 <b>[이 단어가 든 상품 찾기]</b> → 바뀔 모양을 보고 <b>[이 단어 빼고 고치기]</b>. 단어 전체가 같은 것만 빼고, 판매 중인 복사본은 지우지 않고 네이버 상품명만 바꿉니다.</p>
        <div class="bf-row"><input id="bf-word" list="bf-words" placeholder="금지어 (예: 글라스톤)" autocomplete="off">
          <datalist id="bf-words">${(d.blocked || "").split(",").map((w) => w.trim()).filter(Boolean).map((w) => `<option value="${esc(w)}">`).join("")}</datalist>
          <button class="btn" id="bf-find">이 단어가 든 상품 찾기</button></div>
        <div id="bf-box"></div>
      </section>

      <section class="card pad" id="rv-sec">
        <div class="sec-head"><h2>AI 다른 이름 확인</h2>
          <div class="seg" role="group"><button type="button" class="on" data-kind="core">다른 이름 (core)</button><button type="button" data-kind="core2">용도·조합 (core2)</button><button type="button" data-kind="ctx">맥락 (ctx)</button></div></div>
        <p class="muted small">AI가 원본마다 준 단어를 모아 많이 나온 순으로 보여 줍니다. <b>같은 물건이 아닌 이름</b>(예: 유압잭 → 차량리프트)이나 이상한 단어는 <b>차단</b>을 누르세요. <b>용도·조합</b>은 차박텐트·거치·수납처럼 용도형 이름과 짧은 목적 표현입니다.
          모든 원본에서 빠지고, 아직 안 올린 복사본에 그 단어가 든 상품명이 붙어 있으면 새 상품명으로 바꿉니다 (올라간 상품은 그대로).</p>
        <div id="rv-box" class="muted">불러오는 중</div>
      </section>

      <section class="card pad" id="tm-sec">
        <div class="sec-head"><h2>상표 확인 (키프리스)</h2>
          <span class="muted small">확인한 단어 ${num(tm.stats.checked)}개 · 걸린 단어 ${num(tm.rows.filter((r) => !r.allowed && r.verdict !== "error").length)}${tm.stats.allowed ? ` · 허용 ${num(tm.stats.allowed)}` : ""}</span>
          <div class="head-actions">
            <button class="btn" id="tm-all" ${tm.has_key ? "" : "disabled"} title="업스타 기준상품명·ai상품명에 나오는 단어 중 아직 확인 안 한 것">상표 확인 (${num(tm.todo)}개 남음)</button>
          </div></div>
        ${tm.has_key ? "" : `<p class="flag warn">키프리스 키가 없습니다. <a href="#settings">설정 → API 키</a>에 KIPRIS Plus 키를 넣으세요.</p>`}
        <p class="muted small">'효도의자'·'왕자행거'처럼 <b>일반명사를 붙여 만든 말</b>이 상표로 등록·출원돼 있는지 확인합니다.
          걸린 단어가 들어간 상품명은 쓰지 않고, 업스타 기준상품명에 있으면 경고합니다. 상관없는 단어는 <b>허용</b>을 누르세요.</p>
        ${tm.rows.length ? `<div class="tm-wrap"><table class="opt-table tm-tbl"><thead><tr><th>단어</th><th>결과</th><th>분류</th><th>상표 예</th><th></th></tr></thead><tbody>
          ${tm.rows.map((r) => `<tr class="${r.allowed ? "muted" : ""}"><td><b>${esc(r.word)}</b></td>
            <td>${r.verdict === "registered" ? `<span class="flag bad">등록</span>` : r.verdict === "pending" ? `<span class="flag warn">출원 중</span>` : `<span class="flag">오류</span>`}</td>
            <td>${esc(r.classes || "")}</td><td class="small">${esc(r.titles || r.message || "")}</td>
            <td>${r.verdict === "error" ? "" : `<button class="btn" data-allow="${esc(r.word)}" data-v="${r.allowed ? 0 : 1}">${r.allowed ? "다시 막기" : "허용"}</button>`}</td></tr>`).join("")}
        </tbody></table></div>` : `<p class="muted">상표로 걸린 단어가 아직 없습니다.</p>`}
      </section>
    </div>`;
    this.saved = d.blocked || "";
    const words = (t) => new Set(String(t || "").split(/[,\n]/).map((w) => w.trim()).filter(Boolean));
    $("#bf-find").addEventListener("click", () => this.blockedFind($("#bf-word").value));
    $("#bf-word").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) this.blockedFind(e.target.value); });
    el.addEventListener("click", (e) => { const x = e.target.closest("[data-bf-find]"); if (x) { $("#bf-word").value = x.dataset.bfFind; this.blockedFind(x.dataset.bfFind); } });
    const recount = () => { $("#lx-count").textContent = `${num($("#lx-block").value.split(/[,\n]/).filter((w) => w.trim()).length)}개`; };
    $("#lx-block").addEventListener("input", recount);
    $("#lx-save").addEventListener("click", async () => {
      if (!await App.yes("금지어 저장", "금지어 목록을 이 내용으로 저장합니다. 앞으로 만드는 상품명부터 이 단어가 들어간 상품명은 쓰지 않습니다. 이미 만든 상품명은 아래 [이 단어가 든 상품 찾기]로 고칩니다.", { label: "저장" })) return;
      try {
        const before = words(this.saved);
        const r = await App.api("/api/lexicon/blocked", { json: { text: $("#lx-block").value } });
        $("#lx-block").value = r.blocked; recount(); this.newWords(before, r.blocked);
        $("#lx-msg").textContent = `저장했습니다 ✓ 금지어 ${num(r.count)}개`;
      } catch (e) { App.toast(e.message, true); }
    });
    $("#lx-block-file").addEventListener("change", async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      if (!await App.yes("금지어 파일 가져오기", `'${f.name}'의 단어를 금지어에 더합니다 (이미 있는 것은 그대로).`, { label: "가져오기" })) { e.target.value = ""; return; }
      const fd = new FormData();
      fd.append("file", f);
      try {
        const before = words(this.saved);
        const r = await App.api("/api/lexicon/blocked/import", { method: "POST", body: fd });
        $("#lx-block").value = r.blocked; recount(); this.newWords(before, r.blocked);
        App.toast(`금지어 가져오기: 새로 ${num(r.added)}개 · 이미 있던 ${num(r.existed)}개 (저장됨)`);
      } catch (err) { App.toast(err.message, true); }
      e.target.value = "";
    });
    $("#tm-all").addEventListener("click", async () => {
      if (!await App.yes("상표 확인", "아직 확인하지 않은 단어를 특허정보(KIPRIS)에서 상표인지 확인합니다. 단어가 많으면 오래 걸리고 외부 조회를 많이 합니다.", { label: "확인 시작" })) return;
      App.startTask(App.api("/api/trademark/check", { json: { scope: "all" } }));
    });
    $("#tm-sec").addEventListener("click", async (e) => {
      const b = e.target.closest("[data-allow]");
      if (!b) return;
      try { await App.api("/api/trademark/allow", { json: { word: b.dataset.allow, allowed: b.dataset.v === "1" } }); App.route(); }
      catch (err) { App.toast(err.message, true); }
    });
    const rv = async (kind) => {
      this.rvKind = kind;
      $$("#rv-sec [data-kind]").forEach((x) => x.classList.toggle("on", x.dataset.kind === kind));
      const r = await App.api(`/api/ctx/review?kind=${kind}`);
      $("#rv-box").className = "";
      $("#rv-box").innerHTML = r.rows.length ? `<p class="muted small">단어 ${num(r.total)}개${r.total > r.rows.length ? ` 중 많이 나온 ${num(r.rows.length)}개` : ""} · 차단 ${num(r.blocked.length)}개</p>
        <div class="tm-wrap"><table class="opt-table"><thead><tr><th>단어</th><th class="r">원본 수</th><th>원본 예</th><th></th></tr></thead><tbody>
        ${r.rows.map((x) => `<tr class="${x.blocked ? "muted" : ""}"><td><b>${esc(x.word)}</b>${x.blocked ? ' <span class="flag bad">차단</span>' : ""}</td>
          <td class="r">${num(x.count)}</td><td class="small">${x.examples.map((e) => esc(e.name)).join("<br>")}</td>
          <td><button class="btn sm" data-block="${esc(x.word)}" data-v="${x.blocked ? 0 : 1}">${x.blocked ? "차단 풀기" : "차단"}</button></td></tr>`).join("")}
        </tbody></table></div>` : '<p class="muted">아직 AI 키워드를 받은 원본이 없습니다.</p>';
    };
    $("#rv-sec").addEventListener("click", async (e) => {
      const k = e.target.closest("[data-kind]");
      if (k) return rv(k.dataset.kind);
      const bl = e.target.closest("[data-block]");
      if (!bl) return;
      if (!await App.yes(bl.dataset.v === "1" ? "AI 키워드 차단" : "AI 키워드 차단 풀기", `'${bl.dataset.block}'을(를) ${bl.dataset.v === "1" ? "차단합니다" : "다시 씁니다"} — 이 단어가 든 원본의 상품명 후보를 다시 만들고, 아직 안 올린 복사본 상품명도 바뀝니다.`, { label: bl.dataset.v === "1" ? "차단" : "풀기" })) return;
      bl.disabled = true;
      try {
        const r = await App.api("/api/ctx/block", { json: { word: bl.dataset.block, block: bl.dataset.v === "1" } });
        App.toast(`'${bl.dataset.block}' ${bl.dataset.v === "1" ? "차단" : "차단 풀기"} · 원본 ${num(r.sources)}개 상품명 다시 만듦` + (r.renamed ? ` · 복사본 ${num(r.renamed)}건 새 상품명` : ""));
        rv(this.rvKind);
      } catch (err) { App.toast(err.message, true); bl.disabled = false; }
    });
    rv("core").catch(() => { $("#rv-box").textContent = "불러오지 못했습니다."; });
    this.onDone = async (t) => { if (t.kind === "kipris") App.route(); };
    App.on("task-done", this.onDone);
  },
  unmount() { App.off("task-done", this.onDone); },

  /* 저장·가져오기로 새로 더한 금지어 → 바로 [찾기] 버튼 */
  newWords(before, after) {
    this.saved = after;
    const add = String(after || "").split(",").map((w) => w.trim()).filter((w) => w && !before.has(w));
    const dl = $("#bf-words");
    if (dl) dl.innerHTML = String(after || "").split(",").map((w) => w.trim()).filter(Boolean).map((w) => `<option value="${esc(w)}">`).join("");
    $("#bf-new").innerHTML = add.length ? `<div class="notice info bf-new">방금 더한 금지어 ${num(add.length)}개 — 이미 만든 상품명에 남아 있는지 찾아보세요:
      ${add.slice(0, 30).map((w) => `<button class="btn sm" data-bf-find="${esc(w)}">'${esc(w)}' 든 상품 찾기</button>`).join("")}${add.length > 30 ? ` <span class="muted small">외 ${num(add.length - 30)}개 (아래 칸에 써서 찾기)</span>` : ""}</div>` : "";
  },

  /* 나중에 찾은 금지어: 그 단어가 든 원본·복사본·후보 찾기 → 바뀔 모양 미리보기 → [이 단어 빼고 고치기] */
  async blockedFind(word) {
    word = String(word || "").trim();
    const box = $("#bf-box");
    if (!word) return App.toast("금지어를 넣어 주세요.", true);
    box.innerHTML = '<p class="muted"><span class="spin"></span> 찾는 중…</p>';
    let pv;
    try { pv = await App.api("/api/lexicon/blocked/find", { json: { word } }); }
    catch (e) { box.innerHTML = `<p class="c-err">${esc(e.message)}</p>`; return; }
    this._bf = pv;
    const hi = (t) => esc(t).replace(new RegExp(esc(pv.word).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), (m) => `<mark>${m}</mark>`);
    const KIND = { source: "원본 (업스타 기준상품명)", cand: "상품명 후보 (아직 안 쓴 것)" };
    const groups = [];
    for (const it of pv.items) {
      const g = it.kind === "live" || it.kind === "copy" ? `${it.store} 스토어 복사본` : KIND[it.kind];
      let x = groups.find((y) => y.g === g);
      if (!x) groups.push(x = { g, rows: [] });
      x.rows.push(it);
    }
    const row = (it) => `<tr><td>${hi(it.before)}${it.waiting ? ' <span class="muted small">(네이버 반영 대기 중인 바꿀 상품명)</span>' : ""}</td><td class="bf-arrow">→</td>
      <td>${it.ok ? esc(it.after) : `<span class="muted">${esc(it.after || "")}</span>`}</td>
      <td>${it.kind === "live" ? '<span class="flag ok">판매 중</span>' : it.kind === "copy" ? '<span class="flag">안 올림</span>' : ""}
        ${it.ok ? '<span class="c-ok small">고침</span>' : it.kind === "cand" ? `<span class="muted small">고치면 안 돼 지움 — ${esc(it.why)}</span>`
          : `<span class="c-err small">직접 고쳐 주세요 — ${esc(it.why)}</span> ${this._bfFix(it)}`}</td></tr>`;
    const n = pv.ok;
    box.innerHTML = `<div class="notice ${pv.items.length ? "warn" : "ok"}" style="margin-top:10px">
        <b>'${esc(pv.word)}'</b> — 원본 <b>${num(pv.sources)}</b>개 · 복사본 <b>${num(pv.copies)}</b>개 (판매 중 ${num(pv.live)}개 · 안 올림 ${num(pv.unpub)}개)${pv.cands ? ` · 상품명 후보 ${num(pv.cands)}개` : ""}
        ${pv.items.length ? `<br>빼고 고칠 것 <b>${num(n)}</b>건${pv.manual ? ` · <span class="c-err">직접 고쳐 주세요 ${num(pv.manual)}건</span> (빼면 비거나 짧아짐·다른 상품명과 겹침·아직 검사에 걸림 — 바꾸지 않음)` : ""}${pv.cand_drop ? ` · 고치면 안 되는 후보 ${num(pv.cand_drop)}개는 지움(다시 만들어짐)` : ""}` : "<br>이 단어가 든 상품명이 없습니다 ✓"}</div>
      ${pv.items.length ? `<div class="tm-wrap"><table class="opt-table bf-tbl"><thead><tr><th>지금</th><th></th><th>고친 뒤</th><th></th></tr></thead><tbody>
        ${groups.map((x) => `<tr><th colspan="4" class="sec-title" style="text-align:left">${esc(x.g)} <span class="muted small">${num(x.rows.length)}개</span></th></tr>${x.rows.slice(0, 300).map(row).join("")}
          ${x.rows.length > 300 ? `<tr><td colspan="4" class="muted small">외 ${num(x.rows.length - 300)}개</td></tr>` : ""}`).join("")}
      </tbody></table></div>
      ${n || pv.cand_drop ? `<div class="cl-row" style="margin-top:8px"><button class="btn primary" id="bf-apply">이 단어 빼고 고치기 (${num(n)}건)</button>
        <span class="muted small">판매 중 ${num(pv.items.filter((x) => x.ok && x.kind === "live").length)}건은 지우지 않고 네이버 상품명만 바꿈 — 실패·한도면 네이버 반영 대기</span></div>` : ""}` : ""}`;
    $("#bf-apply", box)?.addEventListener("click", () => this.blockedApply(pv));
    box.addEventListener("click", this._bfClick || (this._bfClick = (e) => this.bfShortcut(e)));
  },

  _bfFix(it) {
    return `<button class="btn sm" data-bf-fix="${it.kind}:${it.id}">상품명 바꾸기</button>`;
  },

  /* [상품명 바꾸기] 바로 가기: 판매 중 → 판매 중 상품명 바꾸기 창, 안 올린 복사본 → 상품명 바꾸기 창, 원본 → 원본 상세(상품명 고치기) */
  bfShortcut(e) {
    const b = e.target.closest("[data-bf-fix]");
    if (!b) return;
    const [kind, id] = b.dataset.bfFix.split(":");
    const all = [...(this._bf?.items || []), ...(this._bfDone?.manual || [])];
    const it = all.find((x) => x.kind === kind && String(x.id) === id);
    const again = () => { if (this._bf) this.blockedFind(this._bf.word); };
    if (kind === "source") return App.pages.inventory.openSource(+id);
    if (kind === "live") return App.liveRename({ id: +id, name: it?.before || "", store: it?.store || "", sourceId: it?.source_id, sourceName: "", after: again });
    App.pages.listings.renameModal([+id]);
  },

  async blockedApply(pv) {
    const live = pv.items.filter((x) => x.ok && x.kind === "live").length;
    const c = (k) => pv.items.filter((x) => x.ok && x.kind === k).length;
    if (!await App.yes(`금지어 '${pv.word}' 빼고 고치기`, `'${pv.word}'을(를) 상품명에서 빼고 고칩니다.\n\n원본 ${c("source")}개 · 안 올린 복사본 ${c("copy")}개 · 판매 중 복사본 ${live}개 · 상품명 후보 ${c("cand")}개`
      + (pv.cand_drop ? `\n고치면 안 되는 상품명 후보 ${pv.cand_drop}개는 지웁니다 (다시 만들어짐).` : "")
      + (live ? `\n\n판매 중 ${live}개는 지우지 않고 네이버 상품명만 바로 바꿉니다 (각자 그 스토어로만). 실패하거나 시간당 한도로 멈춘 스토어면 '네이버 반영 대기'로 남습니다.` : "")
      + (pv.manual ? `\n\n직접 고쳐 주세요 ${pv.manual}건은 바꾸지 않습니다.` : "") + "\n원본 상품명을 고친 원본은 AI 키워드·안 쓴 ai상품명 후보가 다시 만들어집니다.", { label: "고치기" })) return;
    let r;
    try { r = await App.api("/api/lexicon/blocked/fix", { json: { word: pv.word } }); } catch (e) { return App.toast(e.message, true); }
    this._bfDone = r;
    if (r.task) App.taskSeen[r.task] = "running";
    const box = $("#bf-box");
    box.innerHTML = `<div class="notice ok" style="margin-top:10px"><b>'${esc(r.word)}' 빼고 고쳤습니다</b> — 원본 ${num(r.sources)}개 · 안 올린 복사본 ${num(r.copies)}개 · 상품명 후보 ${num(r.cands)}개
        ${r.live ? ` · 판매 중 ${num(r.live)}개는 ${r.task ? "지금 네이버 상품명을 바꾸는 중 (끝나면 오른쪽 아래 알림 · 못 바꾼 것은 복사본 화면 '네이버 반영 대기')" : "다른 네이버 반영이 끝난 뒤 이어서 보냄"}` : ""}
        ${r.cand_drop ? ` · 고치면 안 돼 지운 후보 ${num(r.cand_drop)}개` : ""}<br><span class="muted small">모두 작업 기록에 남았습니다.</span></div>
      ${r.manual.length ? `<h3 class="sec-title">직접 고쳐 주세요 ${num(r.manual.length)}건 <span class="muted small" style="font-weight:400">바꾸지 않았습니다</span></h3>
        <div class="tm-wrap"><table class="opt-table bf-tbl"><thead><tr><th>어디</th><th>지금 상품명</th><th>까닭</th><th></th></tr></thead><tbody>
        ${r.manual.map((m) => `<tr><td>${m.kind === "source" ? `원본 #${m.source_id}` : `${esc(m.store)}${m.kind === "live" ? " · 판매 중" : " · 안 올림"}`}</td>
          <td>${esc(m.before)}</td><td class="c-err small">${esc(m.why)}</td><td>${this._bfFix(m)}</td></tr>`).join("")}</tbody></table></div>` : ""}`;
  },
});
