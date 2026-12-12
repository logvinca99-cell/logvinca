/* 공통: API 호출, 화면 이동, 서랍·창·알림, 뒤에서 도는 작업 표시, 등록 진행 상황 받기.
 * 각 화면(home.js, inventory.js …)은 App.page("이름", {mount, unmount})로 등록한다. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (n) => (n ?? 0).toLocaleString("ko-KR");

/* 스토어가 지금 하는 일 (작업 종류별 수): 한 종류면 "최신화 중(내리고 다시 올리기) 12/600", 섞이면 "최신화 12/600 · 내리기 3/10" */
const OP_LONG = { refresh: "최신화 중(내리고 다시 올리기)", delete: "내리기 중", create: "새로 등록 중", reupload: "다시 올리기 중" };
const OP_SHORT = { refresh: "최신화", delete: "내리기", create: "새로 등록", reupload: "다시 올리기" };
function opText(s) {
  const ops = Object.entries(s?.ops || {}).filter(([, v]) => v.total);
  if (!ops.length) return `${num(s?.done)}/${num(s?.total)}`;
  if (ops.length === 1) { const [k, v] = ops[0]; return `${OP_LONG[k] || k} ${num(v.done)}/${num(v.total)}`; }
  return ops.map(([k, v]) => `${OP_SHORT[k] || k} ${num(v.done)}/${num(v.total)}`).join(" · ");
}
/* 짧은 칸용: 가장 많은 종류 하나 (섞이면 '외') */
function opShort(s) {
  const ops = Object.entries(s?.ops || {}).filter(([, v]) => v.total && v.done < v.total).sort((a, b) => b[1].total - a[1].total);
  if (!ops.length) return "";
  return OP_SHORT[ops[0][0]] + (ops.length > 1 ? " 외" : "");
}

/* 끝난 작업의 상태: [글, 색] — 끝 · 모두 성공(초록) / 끝 · 일부 실패 n(주황) / 끝 · 한도로 남음 n(회색) / 둘 다 / 중단됨 / 오류.
   ok·fail·held를 모르는 작업(셀 수 없는 일)은 그냥 '끝'. held = 시간당 한도·자동 작업 멈춤으로 보내지 않고 남긴 것 */
function doneStatus(status, ok, fail, held) {
  if (status === "running") return ["진행 중", "c-run"];
  if (status === "stopped") return ["중단됨", "c-warn"];
  if (status === "error") return ["오류", "c-err"];
  if (status === "lost") return ["끝 확인 못 함", "c-warn"];
  fail = +fail || 0; held = +held || 0;
  if (fail || held) {
    return ["끝 · " + [fail ? `일부 실패 ${num(fail)}` : "", held ? `한도로 남음 ${num(held)}` : ""].filter(Boolean).join(" · "), fail ? "st-fail" : "st-held"];
  }
  if (+ok > 0) return ["끝 · 모두 성공", "st-ok"];
  return ["끝", "c-ok"];
}
/* 상태 글을 작은 표(배지)로 */
function doneBadge(status, ok, fail, held) {
  const [t, c] = doneStatus(status, ok, fail, held);
  return `<span class="st-badge ${c}">${esc(t)}</span>`;
}

function dur(sec) {
  if (sec == null || !isFinite(sec)) return "-";
  sec = Math.max(0, Math.round(sec));
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  if (d) return `${d}일 ${h}시간`;
  if (h) return `${h}시간 ${m}분`;
  if (m) return `${m}분${s ? " " + s + "초" : ""}`;
  return `${s}초`;
}

/* 상품명을 못 만든 까닭별 수 (상품명 바꾸기 결과) */
const WHY_LABEL = { no_head: "금지어·상표 단어를 빼니 앞 단어 없음", same_origin: "AI 키워드에 새 단어 없음", dup: "이미 있는 상품명과 겹침",
  repeat: "같은 단어 반복", mark: "상표 단어", retry: "다시 하면 됨", no_kw: "AI 키워드 없음", mark_skip: "상표 단어로 건너뜀" };
function whyMsg(w, list) {
  const xs = Object.entries(w || {}).filter(([, n]) => n);
  if (!xs.length) return "";
  const top = (list || []).slice(0, 2).map((x) => `#${x.source_id} ${x.why}`).join(" / ");
  const again = xs.some(([k]) => k === "same_origin" || k === "dup") ? " · [상품명 바꾸기]에서 'AI 키워드 새로 받기'를 켜면 다른 단어로 다시 만듭니다" : "";
  return ` (${xs.map(([k, n]) => `${WHY_LABEL[k] || k} ${num(n)}`).join(" · ")}${top ? ` — 예: ${top}` : ""}${(list || []).length > 2 ? " · 전체는 작업 기록에서" : ""})${again}`;
}

/* 검색칸: 쳐 넣은 뒤 ms 동안 더 안 치면 fn(값). 칸 자체는 다시 그리지 않는 곳에서만 쓴다 (다시 그리면 한글 조합이 끊김).
   한글은 조합 중에도 값이 바뀌므로 조합이 끝날 때(compositionend)도 한 번 더 부름 */
function onTyped(el, fn, ms = 300) {
  if (!el) return;
  let t;
  const fire = () => { clearTimeout(t); t = setTimeout(() => fn(el.value), ms); };
  el.addEventListener("input", fire);
  el.addEventListener("compositionend", fire);
}

/* 내용이 같으면 그대로 두고 바뀐 때만 innerHTML (주기 갱신에 화면이 다시 그려져 흔들리지 않게). 바꿨으면 true */
function setHtml(el, html) {
  if (!el) return false;
  if (el._html === html) return false;
  el._html = html;
  el.innerHTML = html;
  return true;
}
/* 표 줄 고치기: [[id, '<tr data-id=…>…</tr>'], …]. 줄 순서가 같으면 바뀐 줄만 바꾸고, 다르면 통째로 */
function patchRows(tbody, rows) {
  if (!tbody) return;
  const cur = [...tbody.children];
  const same = cur.length === rows.length && cur.every((tr, i) => tr.dataset && tr.dataset.id === rows[i][0]);
  if (!same) {
    const html = rows.map((r) => r[1]).join("");
    tbody._html = html;
    tbody.innerHTML = html;
    [...tbody.children].forEach((tr, i) => { tr._html = rows[i] && rows[i][1]; });
    return;
  }
  tbody._html = null;
  cur.forEach((tr, i) => {
    const h = rows[i][1];
    if (tr._html === h) return;
    const t = document.createElement("tbody");
    t.innerHTML = h;
    const nt = t.firstElementChild;
    if (!nt) return;
    nt._html = h;
    tr.replaceWith(nt);
  });
}

function hhmm(ts) {
  const d = new Date(ts * 1000), p = (n) => String(n).padStart(2, "0");
  return `${p(d.getHours())}:${p(d.getMinutes())}`;
}

/* 스토어 네이버 API 사용량 한 줄 (이번 시간대) + 한도 멈춤 */
const API_KINDS = ["등록", "지우기", "이미지", "상품 목록", "반영", "기타"];
/* 네이버 한도 머리글 (429 때 받은 gncp-gw-quota-*) → 쉬운 말: "네이버 한도: 시간당 1회 (gncp-gw-quota-period HOURS)" */
const QUOTA_PERIOD = { HOURS: "시간당", HOUR: "시간당", DAYS: "하루", DAY: "하루", MINUTES: "분당", MINUTE: "분당", SECONDS: "초당", SECOND: "초당" };
function nvLimitText(q) {
  if (!q) return "";
  const p = String(q.period || "").toUpperCase(), per = QUOTA_PERIOD[p] || "";
  const lim = /^\d+$/.test(String(q.limit || "")) ? `${per || "기간당"} ${num(+q.limit)}회` : per ? `${per} 한도` : "한도 초과";
  return `네이버 한도: ${lim}${q.period ? ` (gncp-gw-quota-period ${q.period})` : ""}${q.remaining !== "" && q.remaining != null ? ` · 남은 ${q.remaining}` : ""}`;
}
function apiUseLine(a, quotaUntil) {
  a = a || { total: 0, quota: 0, by: {} };
  const parts = API_KINDS.filter((k) => a.by && a.by[k]).map((k) => `${k} ${num(a.by[k])}`);
  const qu = quotaUntil && quotaUntil * 1000 > Date.now();
  return `<span class="api-use ${qu ? "quota" : ""}" title="네이버 커머스API 요청 수 (이 스토어 애플리케이션, 이번 시간대). 토큰 발급은 따로.">
    API 이번 시간대 <b>${num(a.total || 0)}</b>번${parts.length ? ` — ${parts.join(" · ")}` : ""}${a.quota ? ` · <span class="c-err">한도 거절 ${num(a.quota)}</span>` : ""}
    ${a.nvq?.auto_paused ? ` · <b class="c-warn">자동 작업 멈춤(스토어 설정)</b>` : ""}
    ${a.nvq?.limited ? ` · <b class="c-err">네이버가 이 앱을 ${esc(nvLimitText(a.nvq.last).replace("네이버 한도: ", "").replace(/ \(.*/, ""))}로 제한 중 — 자동으로 다시 안 함 (스토어 설정 카드 확인)</b>`
      : qu ? ` · <b class="c-err">한도 걸림 · ${hhmm(quotaUntil)} 이후 자동으로 이어서</b>` : ""}</span>`;
}

function when(ts) {
  if (!ts) return "-";
  const d = new Date(ts * 1000), p = (n) => String(n).padStart(2, "0");
  return `${d.getMonth() + 1}/${d.getDate()} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/* 초까지 시각 (작업 기록): 2026-10-28 11:44:05 */
function stamp(ts) {
  if (!ts) return "-";
  const d = new Date(ts * 1000), p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

function onImgError(img) {
  img.onerror = null;
  img.dataset.broken = "1";   // 크게 보기에서 뺌
  img.src = "data:image/svg+xml;utf8," + encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><rect width="40" height="40" fill="#e9edf0"/>' +
    '<path d="M12 27l6-7 4 5 3-3 5 5z" fill="#c3cbd2"/><circle cx="25" cy="15" r="3" fill="#c3cbd2"/></svg>');
}
const img = (url, cls = "thumb") =>
  `<img class="${cls}" loading="lazy" referrerpolicy="no-referrer" src="${esc(url)}" onerror="onImgError(this)" alt="">`;

const STATUS = {
  planned: "등록 대기", queued: "순서 대기", running: "처리 중", success: "판매 중", fail: "실패", deleted: "내림",
};
const OP = { create: "등록", refresh: "최신화", delete: "내리기", reupload: "다시 올리기", gone: "판매자센터에서 지움" };

/* 상태 + 할 일을 한 낱말로: "최신화 대기", "내리기 실패" … */
function statusLabel(status, op = "create") {
  if (status === "planned") return `${OP[op] || "등록"} 대기`;
  if (status === "fail") return `${OP[op] || "등록"} 실패`;
  if (status === "running") return `${OP[op] || "등록"} 중`;
  return STATUS[status] || status;
}
function statusBadge(status, op) {
  const cls = status === "planned" && op !== "create" ? `s-${op}` : `s-${status}`;
  return `<span class="badge ${cls}">${esc(statusLabel(status, op))}</span>`;
}
/* 잠금 표시: 판매 이력으로 자동 잠금이거나 직접 잠금 → 최신화·내리기로 지우지 않음 */
function lockFlag(x) {
  if (!x.locked) return "";
  return `<span class="flag lock" title="잠금: ${esc(x.lock_note || "")} · 최신화·내리기로 지우지 않습니다">잠금${x.lock_note ? " · " + esc(x.lock_note) : ""}</span>`;
}
function salesFlag(x) {
  return (x.sold_count ? `<span class="flag sold" title="취소·반품을 뺀 판매 수량">판매 ${num(x.sold_count)}</span>` : "")
    + (x.cancel_count ? `<span class="flag" title="취소·반품 수량">취소·반품 ${num(x.cancel_count)}</span>` : "");
}

/* 올린 지 며칠 */
function age(ts) {
  if (!ts) return "";
  const d = Math.floor((Date.now() / 1000 - ts) / 86400);
  return d <= 0 ? "오늘" : `${d}일 전`;
}
function ymdToday() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
/* 칸 안 큰 숫자 맞추기: 상품이 수십만 개라 숫자가 7~8자리여도 칸에서 잘리거나 두 줄로 끊기지 않게,
   칸보다 넓으면 그 숫자 글자만 작게 (자르지·줄이지 않고 숫자는 그대로 다 보임). 그리기·창 크기가 바뀔 때마다 다시 맞춤.
   대상은 한 줄(white-space: nowrap)·칸 너비 안(min-width: 0)인 블록 요소 — 아래 선택자 또는 class="fit" */
const FIT_SEL = ".fit, .tile .t-num, .it-all .v, .it-tile .num, .cap .hd3 .n b, .capsel .v";
function fitNums(root = document) {
  for (const el of root.querySelectorAll(FIT_SEL)) {
    if (el.style.fontSize) el.style.fontSize = "";
    const have = el.clientWidth;
    if (!have) continue;
    if (el.scrollWidth <= have + 0.5) continue;
    let fs = parseFloat(getComputedStyle(el).fontSize) || 16;
    for (let i = 0; i < 4 && fs > 10; i++) {   // 안쪽 여백·글꼴 차이로 한 번에 안 맞으면 몇 번 더
      fs = Math.max(10, Math.floor(fs * (el.clientWidth / el.scrollWidth) * 10) / 10 - 0.2);
      el.style.fontSize = fs + "px";
      if (el.scrollWidth <= el.clientWidth + 0.5) break;
    }
  }
}
(() => {
  let q = 0;
  const go = () => { if (!q) q = requestAnimationFrame(() => { q = 0; fitNums(); }); };
  new MutationObserver(go).observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["hidden", "open"] });
  addEventListener("resize", go);
  document.fonts?.ready?.then(go);
})();
/* 원본 출처 태그 칩 (날짜 모양은 회색) */
function srcTagChips(tags, rm = false) {
  return (tags || []).map((t) => `<span class="stag ${/^\d{4}-\d{2}-\d{2}$/.test(t) ? "date" : ""}" title="출처 태그">${esc(t)}${rm ? `<button type="button" class="stag-x" data-rm-tag="${esc(t)}" title="이 태그 빼기">✕</button>` : ""}</span>`).join("");
}
/* 출처 태그 여러 개 고르기 칸 (원본 상품·복사본 거르기): 버튼 + 펼침 목록 (찾기 · 스토어·루트 / 가져온 날 · 태그 없는 원본 · 하나라도/모두 있음).
   값은 쉼표로 이은 글자 ('a,b' — 태그에는 쉼표가 들어갈 수 없음). 목록을 닫을 때(바깥 누름·Esc·[적용]) 바뀌었으면 onChange(값, 'all'|'') */
class SrcTagPick {
  static parse(v) { return [...new Set(String(v || "").split(",").map((x) => x.trim()).filter(Boolean))]; }
  static label(tags, mode) {
    if (!tags.length) return "출처 태그 전체";
    if (tags.length === 1) return tags[0] === "__none__" ? "태그 없는 원본" : tags[0];
    return `출처 태그 ${tags.length}개${mode === "all" ? " · 모두" : ""}`;
  }
  constructor(host, { unit = "", onChange } = {}) {
    this.host = host; this.unit = unit; this.onChange = onChange;
    this.tags = []; this.mode = ""; this.d = { tags: [], none: 0 }; this.q = "";
    host.classList.add("tp");
    host.innerHTML = `<button type="button" class="sel tp-btn"><span class="tp-lbl"></span><span class="tp-car">▾</span></button>
      <div class="tp-pop" hidden>
        <div class="tp-mode" role="group" title="여러 태그를 고르면: 하나라도 있는 원본 / 고른 태그가 모두 있는 원본">
          <button type="button" data-mode="">하나라도 있음</button><button type="button" data-mode="all">모두 있음</button></div>
        <input class="tp-q" placeholder="태그 찾기" autocomplete="off">
        <div class="tp-list"></div>
        <div class="tp-foot"><span class="muted small tp-n"></span><button type="button" class="btn sm ghost tp-clear">모두 해제</button><button type="button" class="btn sm primary tp-ok">적용</button></div>
      </div>`;
    this.btn = $(".tp-btn", host); this.pop = $(".tp-pop", host);
    this.btn.addEventListener("click", () => (this.pop.hidden ? this.open() : this.close()));
    $(".tp-q", host).addEventListener("input", (e) => { this.q = e.target.value.trim().toLowerCase(); this.paintList(); });
    $(".tp-q", host).addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); this.close(); } });
    this.pop.addEventListener("change", (e) => {
      const t = e.target.dataset?.t;
      if (t == null) return;
      this.draft = e.target.checked ? [...this.draft.filter((x) => x !== t), t] : this.draft.filter((x) => x !== t);
      this.paintFoot();
    });
    this.pop.addEventListener("click", (e) => {
      const m = e.target.closest("[data-mode]");
      if (m) { this.draftMode = m.dataset.mode; this.paintFoot(); return; }
      if (e.target.closest(".tp-clear")) { this.draft = []; this.paintList(); return; }
      if (e.target.closest(".tp-ok")) this.close();
    });
    this._out = (e) => { if (!document.body.contains(host)) return this.unlisten(); if (!host.contains(e.target)) this.close(); };
    this._key = (e) => { if (e.key === "Escape" && !this.pop.hidden) { e.stopPropagation(); this.close(); } };
    this.paintBtn();
  }
  set(value, mode) { this.tags = SrcTagPick.parse(value); this.mode = mode === "all" ? "all" : ""; this.paintBtn(); }
  setData(d) { this.d = d || { tags: [], none: 0 }; if (!this.pop.hidden) this.paintList(); }
  value() { return this.tags.join(","); }
  paintBtn() {
    this.btn.classList.toggle("on", this.tags.length > 0);
    $(".tp-lbl", this.host).textContent = SrcTagPick.label(this.tags, this.mode);
    this.btn.title = this.tags.length > 1
      ? `출처 태그가 ${this.mode === "all" ? "모두 있는" : "하나라도 있는"} 원본: ${this.tags.map((t) => (t === "__none__" ? "태그 없는 원본" : t)).join(", ")}`
      : "출처 태그 (어디서·언제 가져온 원본) — 여러 개 고를 수 있음 · 다른 거르기와 함께 씀";
  }
  open() {
    this.draft = [...this.tags]; this.draftMode = this.mode; this.q = "";
    $(".tp-q", this.host).value = "";
    this.pop.hidden = false;
    const r = this.host.getBoundingClientRect();
    this.pop.classList.toggle("right", r.left + 340 > window.innerWidth);
    this.paintList();
    document.addEventListener("mousedown", this._out, true);
    document.addEventListener("keydown", this._key, true);
    setTimeout(() => { $(".tp-q", this.host)?.focus({ preventScroll: true }); this.pop.scrollIntoView({ block: "nearest" }); }, 0);   // 화면 아래로 잘리면 보이게
  }
  unlisten() { document.removeEventListener("mousedown", this._out, true); document.removeEventListener("keydown", this._key, true); }
  close() {
    if (this.pop.hidden) return;
    this.pop.hidden = true;
    this.unlisten();
    const nv = this.draft.join(","), nm = this.draftMode === "all" ? "all" : "";
    const same = nv === this.value() && (nm === this.mode || this.draft.length < 2);
    this.tags = [...this.draft]; this.mode = nm;
    this.paintBtn();
    if (!same && this.onChange) this.onChange(this.value(), this.mode);
  }
  paintFoot() {
    $$(".tp-mode button", this.pop).forEach((b) => b.classList.toggle("on", b.dataset.mode === (this.draftMode || "")));
    const n = this.draft.length;
    const bad = this.draftMode === "all" && n > 1 && this.draft.includes("__none__");
    $(".tp-n", this.pop).innerHTML = bad ? `<span class="c-err">'모두 있음'에서는 태그 없는 원본과 다른 태그를 함께 고를 수 없어요</span>`
      : n ? `${n}개 고름${n > 1 ? ` · ${this.draftMode === "all" ? "모두 있는" : "하나라도 있는"} 원본` : ""}` : "고르지 않으면 전체";
  }
  paintList() {
    const q = this.q, d = this.d, sel = new Set(this.draft), unit = this.unit;
    const known = new Set(d.tags.map((t) => t.tag));
    const it = (tag, label, n, cls = "") => `<label class="tp-it ${cls}"><input type="checkbox" data-t="${esc(tag)}" ${sel.has(tag) ? "checked" : ""}>
      <span class="tp-t">${esc(label)}</span>${n != null ? `<span class="tp-c">${unit}${num(n)}</span>` : ""}</label>`;
    const hit = (t) => !q || t.tag.toLowerCase().includes(q);
    const tags = d.tags.filter((t) => t.kind === "tag" && hit(t)), dates = d.tags.filter((t) => t.kind === "date" && hit(t));
    const gone = this.draft.filter((t) => t !== "__none__" && !known.has(t));
    const grp = (title, rows) => (rows.length ? `<div class="tp-g">${title} <span class="muted">${num(rows.length)}</span></div>${rows.join("")}` : "");
    const html = grp("고른 태그 (지금 원본 없음)", gone.map((t) => it(t, t, 0)))
      + grp("스토어·루트", tags.map((t) => it(t.tag, t.tag, t.count)))
      + grp("가져온 날", dates.map((t) => it(t.tag, t.tag, t.count)))
      + (!q || "태그 없는 원본".includes(q) ? `<div class="tp-g">태그 없음</div>${it("__none__", "태그 없는 원본", d.none, "none")}` : "");
    $(".tp-list", this.pop).innerHTML = html || '<p class="muted small" style="margin:8px">맞는 태그가 없습니다.</p>';
    this.paintFoot();
  }
}
/* 적는 대로 저장하는 메모 칸: ta(textarea)·st(저장 표시)·save(text) → {at} */
function autoSaveMemo(ta, st, save, minH = 90) {   // minH = null이면 칸 높이를 늘리지 않음
  let t = null;
  const go = async () => {
    t = null;
    try { const r = await save(ta.value); if (st) st.textContent = `${when(r.at)} 저장됨`; }
    catch (e) { if (st) st.textContent = "저장 못 함"; App.toast(`메모를 저장하지 못했습니다: ${e.message}`, true); }
  };
  ta.addEventListener("input", () => { clearTimeout(t); if (st) st.textContent = "적는 중…"; t = setTimeout(go, 700); });
  ta.addEventListener("blur", () => { if (t) { clearTimeout(t); go(); } });
  if (minH == null) return;   // 높이 고정 (안에서 스크롤)
  const grow = () => { ta.style.height = "auto"; ta.style.height = `${Math.min(600, Math.max(ta.scrollHeight + 2, minH))}px`; };
  ta.addEventListener("input", grow);
  setTimeout(grow, 0);
}

/* 눈검수(검수) 표시: 원본 기준 */
function eyeFlag(x) {
  return x.eye_at ? `<span class="flag eye-ok" title="${when(x.eye_at)} 검수 완료">검수 완료</span>` : '<span class="flag eye-no" title="새로 올리려면 눈검수 또는 \'검수 완료로 표시\'">미검수</span>';
}
function ymd(ts) {
  if (!ts) return "-";
  const d = new Date(ts * 1000), p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
/* 상세 옵션표 모양·강조색 (설정 공통값과 스토어 템플릿) */
const OPT_STYLES = [["strong", "강조: 제목 색 띠 + 옵션 이름 굵게 + 색 테두리"], ["basic", "원본 모양: 원본과 같은 얇은 테두리·글씨 (강조 끔)"],
  ["a", "배경판·굵은 테두리 (스토어 이름 위 띠·아래 안내)"], ["c", "다크 프레임 (스토어 이름 위·아래 안내)"],
  ["d", "미니멀·그림자 (스토어 이름 제목 아래)"], ["e", "이름 탭·안내 띠 (스토어 이름 안내 띠 안)"],
  ["f", "빛 망울 그라데이션 (스토어 이름 맨 위 가운데)"], ["g", "종이 질감·큰 배경 글자 (스토어 이름 제목 아래)"],
  ["h", "겹친 색판·그림자 (스토어 이름 위 색판 안)"], ["i", "점무늬·은은한 그라데이션 (스토어 이름 맨 위 가운데)"]];
const OPT_COLORS = [["#1F2937", "남색"], ["#111111", "검정"], ["#1D4ED8", "파랑"], ["#0B7A5F", "초록"], ["#B4232A", "빨강"],
  ["#C2410C", "주황"], ["#6D28D9", "보라"], ["#BE185D", "분홍"], ["#7C4A1E", "갈색"]];
/* 옵션표 미리보기 (서버 convert.naver_safe_layout과 같은 모양, 사진은 회색 칸) — 어느 모양이든 늘 2열 */
function optTablePreview(style, color) {
  const strong = style === "strong";
  const line = strong ? `2px solid ${color}` : "1px solid #EAECF0", bg = strong ? "#F5F6F8" : "#fff";
  const cap = strong ? "padding:8px 4px;margin:0;font-size:13px;font-weight:700;color:#111" : "padding:6px;margin:0;font-size:12px;font-weight:500;color:#111";
  const cell = (n) => `<td style="width:48%;border:${line};background:${bg};padding:0;text-align:center;vertical-align:top"><div style="height:70px;background:#c9ced6"></div><p style="${cap}">${n}</p></td>`;
  const head = strong
    ? `<div style="background:${color};color:#fff;text-align:center;padding:8px"><b style="font-size:15px">옵션 설명</b><span style="font-size:11px"> &nbsp;총 2종</span></div>`
    : '<div style="text-align:center;font-weight:700;color:#111;padding:6px">옵션 설명</div>';
  return `${head}<table style="width:100%;border-collapse:collapse;table-layout:fixed;background:#fff;margin-top:8px"><tr>${cell("옵션 이름 A")}<td style="width:4%"></td>${cell("옵션 이름 B")}</tr></table>`;
}
/* 생활화학·살생물제 인증 판정 */
const CHEM_LABEL = { tool: "물건 (인증 대상 아님)", chemical: "화학제품 (보류)", unclear: "애매 (사람이 정함)" };
function chemFlag(p) {
  if (p.drop_pending) return '<span class="flag warn" title="원본·복사본 모두 삭제: 판매 중인 복사본을 내린 뒤 휴지통으로">내리고 지우는 중</span>';
  if (p.chem_judge === "chemical") return `<span class="flag chem-hold" title="${esc(p.chem_reason || "")}">생활화학 보류</span>`;
  if (p.chem_judge === "unclear") return `<span class="flag chem-hold" title="${esc(p.chem_reason || "")}">생활화학 애매</span>`;
  if (p.chem_judge === "tool") return `<span class="flag" title="생활화학 인증 대상 아님으로 올림 · ${esc(p.chem_reason || "")}">인증 대상 아님</span>`;
  return "";
}
const CUSTOMS_OPTS = [["", "보내지 않음"], ["EXCLUDED", "관부가세 미포함 (구매자 납부)"], ["INCLUDED", "관부가세 포함 (해외직구 노출이면 이것만)"], ["NOT_APPLICABLE", "부과 대상 아님"]];
const REGION = { overseas: "해외", domestic: "국내" };   // 스토어 출고 형태 표시 (해외 파란색 · 국내 초록색)
const regionCls = (s) => (s.ship_region ? `reg-${s.ship_region}` : "");
const SELLER_CENTER = "https://sell.smartstore.naver.com/";
/* 스토어 바로 가기 · 판매자센터 바로 가기 (새 창). 스토어 주소가 없으면 '수정'에서 넣으라고 알려 줌 */
const storeHome = (u) => (/^https?:\/\//.test(u || "") ? u.replace(/\/+$/, "") : u ? `https://smartstore.naver.com/${u.replace(/^\/+|\/+$/g, "")}` : "");
/* 원본 줄·복사본 줄의 바로 가기 (늘 같은 자리): 새 상품 ↗ · 원본 ↗ */
function goLinks({ storeUrl, channelNo, sourceId }) {
  const p = storeHome(storeUrl) && channelNo ? `${storeHome(storeUrl)}/products/${channelNo}` : "";
  return `<div class="go-links">
    ${p ? `<a class="btn sm" href="${esc(p)}" target="_blank" rel="noopener noreferrer" title="네이버에 올라간 이 상품 (새 창)">새 상품 ↗</a>`
      : channelNo === undefined ? "" : `<span class="btn sm disabled" title="${channelNo ? "스토어 주소가 없어 열 수 없음 (스토어 '수정')" : "아직 안 올림"}">새 상품 ↗</span>`}
    <a class="btn sm" href="/api/sources/${sourceId}/origin" target="_blank" rel="noopener noreferrer" title="수집한 원본 상품 페이지 (새 창)">원본 ↗</a></div>`;
}
function storeLinks(s) {
  const url = storeHome(s.store_url);
  return `<span class="st-links">${url
    ? `<a class="btn sm" href="${esc(url)}" target="_blank" rel="noopener" title="${esc(url)}">스토어 ↗</a>`
    : `<span class="btn sm disabled" title="스토어 '수정'에서 스토어 주소를 넣으면 생깁니다 (연결 확인 때 자동으로 채워지기도 함)">스토어 ↗</span>`}
    ${sellerLink(s, SELLER_CENTER, "판매자센터 ↗", "btn sm")}</span>`;
}
/* 판매자센터 링크: 스토어에 크롬 프로필이 있으면 그 프로필로 크롬을 열고(그 스토어 계정), 없으면 지금 브라우저 새 창 */
function sellerLink(s, url, label, cls = "") {
  return s && s.chrome_profile
    ? `<a class="${cls}" href="${esc(url)}" data-seller-sid="${s.id}" title="크롬 프로필 '${esc(s.chrome_profile)}'로 열기 (${esc(s.name)} 계정)">${label}</a>`
    : `<a class="${cls}" href="${esc(url)}" target="_blank" rel="noopener" title="판매자센터 (지금 로그인한 계정으로 열림 · 스토어 '수정'에서 크롬 프로필을 정하면 이 스토어 계정으로 바로 열림)">${label}</a>`;
}
/* 가격 칸: 손님 가격(크게) + 원본 대비 % + 네이버 판매가·표시 할인 (작게) */
function priceCell(x, srcPrice) {
  const fin = x.final ?? x.price;
  const diff = srcPrice ? ((fin - srcPrice) / srcPrice) * 100 : 0;
  return `<td class="num"><b>${num(fin)}원</b><div class="p-sub r">${diff ? (diff > 0 ? "+" : "") + diff.toFixed(1) + "%" : "기준 가격 그대로"}</div>
    ${x.off ? `<div class="p-sub r pp" title="네이버 판매가 ${num(x.shown)}원 · 즉시할인 ${num(x.off)}원 → 손님 가격 ${num(fin)}원"><span>판매가</span><span class="nowrap">${num(x.shown)}</span><span class="nowrap">· ${x.disc_pct}%</span></div>`
      : x.old_rule ? `<div class="p-sub r" title="예전 규칙으로 올라간 상품이라 네이버 판매가·할인은 판매자센터에서 확인하세요. 최신화·다시 올리기를 하면 지금 기준으로 올라갑니다">예전 규칙</div>` : ""}</td>`;
}
const ORIGIN = { original: "타스토어 원본 상품명", ready: "완성 상품명", adopt: "완성 상품명", ctx: "ai상품명", ai: "ai상품명", shuffle: "셔플 상품명",
  old: "예전 상품명", import: "직접 입력 상품명", manual: "직접 입력 상품명" };

const App = {
  pages: {}, current: null, state: null, stores: [], run: null, listeners: {}, taskSeen: {},

  page(name, def) { this.pages[name] = def; },
  on(evt, fn) { (this.listeners[evt] ||= []).push(fn); },
  off(evt, fn) { this.listeners[evt] = (this.listeners[evt] || []).filter((f) => f !== fn); },
  emit(evt, data) { (this.listeners[evt] || []).forEach((f) => { try { f(data); } catch (e) { console.error(e); } }); },

  async api(path, opts = {}) {
    const init = { ...opts };
    if (opts.json !== undefined) {
      init.method = init.method || "POST";
      init.headers = { "Content-Type": "application/json" };
      init.body = JSON.stringify(opts.json);
    }
    const r = await fetch(path, init);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.error || `오류 ${r.status}`);
    return j;
  },

  toast(msg, isErr = false, act = null) {
    const t = $("#toast");
    t.textContent = msg;
    if (act) {   // 알림 안 버튼 (예: 못 만든 것 — 열어서 처리)
      const b = document.createElement("button");
      b.className = "btn sm toast-act";
      b.textContent = act.label;
      b.addEventListener("click", () => { t.hidden = true; act.fn(); });
      t.appendChild(b);
    }
    t.className = "toast" + (isErr ? " err" : "");
    t.hidden = false;
    clearTimeout(this._toast);
    this._toast = setTimeout(() => (t.hidden = true), act ? 20000 : isErr ? 7000 : 3500);
  },

  // ── 화면 이동

  route() {
    const [name, query] = (location.hash.slice(1) || "home").split("?");
    const page = this.pages[name] ? name : "home";
    const params = Object.fromEntries(new URLSearchParams(query || ""));
    $$(".nav-item").forEach((a) => a.classList.toggle("on", a.dataset.page === page));
    this._navSid = page === "listings" && params.store_id ? +params.store_id : null;
    this.renderNavStores();
    if (this.current?.unmount) this.current.unmount();
    this.closeDrawer();
    const z = $(".img-zoom"); if (z) z.hidden = true;
    const view = $("#view");
    view.innerHTML = "";
    view.scrollTop = 0;
    $("#term-pop")?.remove();
    this.current = this.pages[page];
    this._page = page;
    this.current.mount(view, params);
    this.pageGuide?.(view, page);
  },
  go(hash) { if (location.hash === hash) this.route(); else location.hash = hash; },
  /* 사람이 누르고 있거나(고르기·스크롤 막대 끌기) 창이 열려 있으면 주기 갱신을 미룸 */
  userBusy() { return !!this._ptrDown || !$("#modal-bg")?.hidden; },

  // ── 상태

  async refreshState() {
    this.state = await this.api("/api/state");
    const st = this.state.stats;
    const bs = $(".brand-sub");
    if (bs) { bs.textContent = `버전 ${this.state.version}`; bs.title = `프로그램 폴더: ${this.state.program_dir}`; }
    const c = $("#conn");
    if (this.state.fake_api) { c.className = "conn warn"; c.textContent = "시연 모드 (네이버 접속 안 함)"; }
    else if (!st.stores) { c.className = "conn warn"; c.innerHTML = '<a href="#stores">스토어를 추가하세요</a>'; }
    else { c.className = "conn ok"; c.textContent = `스토어 ${num(st.stores)}곳`; }
    $("#side-stats").innerHTML =
      `원본 ${num(st.sources)}개 · 남은 후보상품명 ${num(st.names_free)}개<br>` +
      `등록 완료 ${num(st.registered)}건 · 대기 ${num(st.pending)}건<br>` +
      `카테고리 ${this.state.categories ? num(this.state.categories) + "개" : "아직 안 받음"}` +
      (st.trash ? `<br><a href="#trash">휴지통 ${num(st.trash)}개</a>` : "");
    this.renderTasks(this.state.tasks);
    this.refreshNav();
    const nb = this.state.ctx?.batches?.length || 0;
    if (this._ctxBatches && !nb) this.emit("task-done", { kind: "ctxbatch", status: "done" });   // 일괄 처리가 끝나 이름이 붙음 → 화면 새로
    this._ctxBatches = nb;
    return this.state;
  },

  async loadStores() {
    this.stores = await this.api("/api/stores");
    // 상품 한도를 정하지 않은 스토어: 남은 자리 끝없음 (복사·보내기 창에서 막지 않음, '남은 자리 ∞')
    for (const x of this.stores) if (x.free == null) x.free = Infinity;
    return this.stores;
  },

  // ── 왼쪽 메뉴: 복사본 아래 사업자별 스토어 (누르면 그 스토어 복사본)

  /* 스토어별 수(판매 중·등록 대기·실패)는 가볍게 15초마다(작업이 끝나면 바로), 등록 중 표시는 진행 상황(1초)으로 */
  async refreshNav(force = false) {
    const now = Date.now();
    if (!force && this._navAt && now - this._navAt < 15000) return;
    this._navAt = now;
    try {
      this._navSum = await this.api("/api/listings/stores");
      this.renderNavStores();
    } catch (e) { /* 다음에 다시 */ }
  },
  _navLoad(key, def) {
    try { const v = localStorage.getItem(key); return v == null ? def : JSON.parse(v); } catch (e) { return def; }
  },
  _navSave(key, v) {
    try { localStorage.setItem(key, JSON.stringify(v)); } catch (e) { /* 저장 못 해도 화면은 그대로 */ }
  },
  renderNavStores() {
    const box = $("#nav-stores");
    if (!box) return;
    const list = this._navSum || (this.stores || []).map((s) => ({ ...s, live: 0, pending: 0, fail: 0 }));
    if (!list.length) { box.innerHTML = ""; box._html = ""; box.classList.remove("open"); return; }
    const closed = new Set(this._navLoad("nav-biz-closed", []));
    const open = this._navLoad("nav-stores-open", !matchMedia("(max-width: 900px)").matches);
    const q = (this._navQ || "").trim().toLowerCase();
    const runSt = Object.fromEntries(((this.run?.running && this.run.stores) || []).filter((x) => !["끝", "중단"].includes(x.status)).map((x) => [x.id, x]));
    const nRun = Object.keys(runSt).length;
    // 작은 카드(가로 3개): 이름 한 줄 — 등록 중은 옅은 초록 배경, 실패는 왼쪽 빨간 띠, 자세한 수는 마우스를 올리면
    const row = (s) => {
      const r = runSt[s.id];
      const qu = s.quota_until && s.quota_until * 1000 > Date.now();
      const tip = [s.name, `판매 ${num(s.live || 0)} · 대기 ${num(s.pending || 0)}${s.fail ? ` · 실패 ${num(s.fail)}` : ""}`,
        r ? opText(r) : "",
        qu ? `한도 걸림 · ${hhmm(s.quota_until)} 이후 이어서` : "",
        s.api && s.api.total ? `API 이번 시간대 ${num(s.api.total)}번` : ""].filter(Boolean).join("\n");
      // 진행 중 = 옅은 초록 배경, 실패 있음 = 왼쪽 빨간 띠 (점·글자를 더하지 않아 카드 크기·이름이 그대로)
      return `<a class="ns-item ${this._navSid === s.id ? "on" : ""} ${s.enabled === 0 ? "off" : ""} ${r ? "run" : ""} ${s.fail ? "fail" : ""} ${qu ? "quota" : ""}" href="#listings?store_id=${s.id}" title="${esc(tip)}">
        <span class="ns-name">${esc(s.name)}</span></a>`;
    };
    const groups = byBusiness(list).map(([biz, ss]) => {
      const shown = q ? ss.filter((s) => String(s.name).toLowerCase().includes(q)) : ss;
      if (!shown.length) return "";
      const isClosed = !q && closed.has(biz);
      const runIn = shown.some((s) => runSt[s.id]);
      return `<div class="ns-biz ${isClosed ? "closed" : ""}"><button type="button" class="ns-biz-head" data-biz="${esc(biz)}" aria-expanded="${!isClosed}">
          <span class="ns-caret">▸</span><span class="ns-biz-name" title="${esc(biz)}">${esc(biz)}</span>${runIn ? '<i class="ns-dot"></i>' : ""}<span class="ns-cnt">${shown.length}</span></button>
        ${isClosed ? "" : `<div class="ns-list">${shown.map(row).join("")}</div>`}</div>`;
    }).join("");
    // 찾기 칸은 한 번만 만들고 다시 그리지 않는다 (다시 그리면 한글 조합이 끊겨 자음·모음이 따로 쳐짐)
    let dyn = $(".ns-dyn", box), qi = $("#ns-q", box);
    if (!dyn || !qi) {
      box.innerHTML = '<div class="ns-dyn"></div><input class="ns-q" id="ns-q" placeholder="스토어 찾기" autocomplete="off">';
      box._html = "";
      dyn = $(".ns-dyn", box); qi = $("#ns-q", box);
      onTyped(qi, (v) => { this._navQ = v; this.renderNavStores(); }, 120);
      qi.addEventListener("keydown", (e) => {
        if (e.isComposing) return;
        if (e.key === "Enter") { const a = $(".ns-item", box); if (a) { this._navQ = ""; qi.value = ""; location.hash = a.getAttribute("href"); } }
        if (e.key === "Escape") { this._navQ = ""; qi.value = ""; this.renderNavStores(); }
      });
    }
    qi.hidden = !open;
    const prevScroll = $(".ns-scroll", box)?.scrollTop || 0;
    const html = `<button type="button" class="ns-top" aria-expanded="${open}"><span class="ns-caret">▸</span>스토어 ${num(list.length)}곳${nRun ? ` <span class="ns-top-run"><i class="ns-dot"></i>등록 중 ${num(nRun)}곳</span>` : ""}</button>
      ${open ? `<div class="ns-scroll">${groups || '<p class="muted small ns-none">맞는 스토어가 없습니다</p>'}</div>` : ""}`;
    box.classList.toggle("open", !!open);
    if (box._html === html) return;   // 바뀐 게 없으면 그대로 (1초마다 불려도 다시 그리지 않음)
    box._html = html;
    dyn.innerHTML = html;
    const sc = $(".ns-scroll", box);
    if (sc) sc.scrollTop = prevScroll;
    $(".ns-top", box).addEventListener("click", () => { this._navSave("nav-stores-open", !open); this.renderNavStores(); });
    $$(".ns-biz-head", box).forEach((b) => b.addEventListener("click", () => {
      const c = new Set(this._navLoad("nav-biz-closed", []));
      c.has(b.dataset.biz) ? c.delete(b.dataset.biz) : c.add(b.dataset.biz);
      this._navSave("nav-biz-closed", [...c]);
      this.renderNavStores();
    }));
    const cur = $(".ns-item.on", box);
    // 지금 스토어가 메뉴 목록 밖이면 그 목록 칸만 스크롤 (scrollIntoView는 화면 전체를 끌어올려 복사본 목록이 맨 위로 튐)
    // 스크롤하는 칸: 넓은 화면은 메뉴(nav) 전체, 좁은 화면은 스토어 목록 칸
    const scr = sc && sc.scrollHeight > sc.clientHeight + 1 ? sc : box.closest("nav");
    if (cur && scr && !this._navScrolled && scr.scrollHeight > scr.clientHeight + 1) {
      this._navScrolled = true;
      const r = cur.getBoundingClientRect(), b = scr.getBoundingClientRect();
      if (r.top < b.top || r.bottom > b.bottom) scr.scrollTop += r.top - b.top - (b.height - r.height) / 2;
    }
  },

  // ── 뒤에서 도는 작업

  /* 오른쪽 아래 현황: 도는 작업, 끝난 작업(1분 동안 결과를, 오류는 닫을 때까지), AI 키워드 일괄 처리·실패 */
  renderTasks(list) {
    const box = $("#tasks");
    const now = Date.now() / 1000;
    this.taskClosed ||= new Set();
    const show = list.filter((t) => !this.taskClosed.has(`t${t.id}`) && (t.status === "running"
      || (t.ended_at && (t.status === "error" ? now - t.ended_at < 600 : now - t.ended_at < 60))));
    const close = (key) => `<button class="link-btn" data-close-task="${key}" title="닫기">✕</button>`;
    box.innerHTML = this.ctxCards(now, close) + show.map((t) => {
      const p = t.status !== "running" ? 100 : t.total ? Math.min(100, (t.done / t.total) * 100) : null;
      const st = t.status === "running" ? "" : doneBadge(t.status, t.sum?.ok, t.sum?.fail, t.sum?.held);
      const msg = t.status === "running" ? (t.message || "준비 중…") + (t.total ? ` · ${num(t.done)}/${num(t.total)}` : "")
        : t.status === "error" ? t.error : this.taskMsg(t);
      return `<div class="task ${t.status}">
        <div class="task-top"><b>${esc(t.title)}</b>${t.status === "running"
          ? `<button class="link-btn" data-stop-task="${t.id}">중단</button>` : `<span>${st} ${close(`t${t.id}`)}</span>`}</div>
        <div class="bar thin">${p != null ? `<div class="bar-ok" style="width:${p}%"></div>` : `<div class="bar-indef"></div>`}</div>
        <div class="task-msg">${esc(msg)}${t.status !== "running" ? ` <a href="#runs" class="small">작업 기록</a>` : ""}</div>
      </div>`;
    }).join("");
    for (const t of list) {
      const prev = this.taskSeen[t.id];
      if (prev === "running" && t.status !== "running") this.taskFinished(t);
      // 창이 안 보이는 사이에 시작해서 끝난 작업도 알림을 놓치지 않게
      else if (prev === undefined && t.status !== "running" && this._resumeFrom && t.ended_at && t.ended_at >= this._resumeFrom) this.taskFinished(t);
      this.taskSeen[t.id] = t.status;
    }
    if (!document.hidden) this._resumeFrom = null;
    this._tasksRunning = list.some((t) => t.status === "running");
    this.renderNaverTasks(list);
  },

  /* 네이버로 보내는 작업(가격 바꾸기·상세·사진 덮어쓰기·네이버 반영 다시 시도·예전 상품 내리기·맞춤 상품)을
     화면 위 진행 상자에도: 사이드바(어느 화면에서나) + 복사본 화면 등록 진행 상자 아래 (오른쪽 아래 현황은 그대로) */
  naverTasks(list) {
    const now = Date.now() / 1000;
    this.taskClosed ||= new Set();
    return (list || []).filter((t) => t.naver && !this.taskClosed.has(`n${t.id}`)
      && (t.status === "running" || (t.ended_at && now - t.ended_at < 60)));
  },

  /* 한 작업의 합계: 스토어별 칸이 있으면 그 합, 없으면 작업 진행 수 */
  ntaskSum(t) {
    const ss = t.stores || [];
    if (ss.length) return ss.reduce((a, s) => { ["total", "done", "ok", "fail", "held"].forEach((k) => { a[k] += s[k] || 0; }); return a; },
      { total: 0, done: 0, ok: 0, fail: 0, held: 0 });
    return { total: t.total || 0, done: t.done || 0, ok: t.sum?.ok ?? null, fail: t.sum?.fail ?? null, held: t.sum?.held ?? null };
  },

  /* 복사본 화면 위 큰 상자 (등록 진행 상자와 같은 모양) */
  ntaskCard(t, sid = 0) {
    const m = this.ntaskSum(t), run = t.status === "running";
    const total = m.total || t.total || 0;
    const stores = [...(t.stores || [])].sort((a, b) => (b.id === sid) - (a.id === sid));
    const left = run ? Math.max(0, total - m.done) : 0;
    return `<div class="card run ntask ${run ? "" : "ended"}" data-ntask="${t.id}">
      <div class="run-top">
        <div class="run-count"><b>${num(m.done)}</b><span> / ${num(total)}</span></div>
        <div class="run-meta">
          <div><span class="muted">성공</span><b class="c-ok">${num(m.ok || 0)}</b></div>
          <div><span class="muted">실패</span><b class="${m.fail ? "c-err" : ""}">${num(m.fail || 0)}</b></div>
          <div title="시간당 한도·자동 작업 멈춤인 스토어라 보내지 않고 네이버 반영 대기로 남긴 것 ([네이버 반영 다시 시도]로 다시)"><span class="muted">한도로 남음</span><b class="${m.held ? "st-held" : ""}">${num(m.held || 0)}</b></div>
          ${run ? `<div><span class="muted">남은 것</span><b>${num(left)}</b></div>` : ""}
        </div>
        <div class="run-ctl">${run ? `<button class="btn danger" data-stop-task="${t.id}" title="보내는 중인 건까지만 마치고 멈춤 — 안 보낸 것은 네이버 반영 대기로 남음">중단</button>`
          : `${doneBadge(t.status, m.ok, m.fail, m.held)} <button class="link-btn" data-close-task="n${t.id}" title="닫기">✕</button>`}</div>
      </div>
      <div class="ntask-title"><b>${esc(t.title)}</b> <span class="muted small">${esc(run ? (t.message || "준비 중…") : t.status === "error" ? t.error : this.taskMsg(t))}</span></div>
      <div class="bar">${total ? `<div class="bar-ok" style="width:${((m.ok || 0) / total) * 100}%"></div><div class="bar-err" style="width:${((m.fail || 0) / total) * 100}%"></div>
        <div class="bar-held" style="width:${((m.held || 0) / total) * 100}%"></div>` : run ? '<div class="bar-indef"></div>' : '<div class="bar-ok" style="width:100%"></div>'}</div>
      ${stores.length > 1 || (stores.length === 1 && stores[0].id !== sid) ? `<div class="store-chips">${stores.map((s) => `<a class="chip-store ${s.done >= s.total ? "done" : "on"} ${s.id === sid ? "cur" : ""}" href="#listings?store_id=${s.id}" title="${esc(s.name)}: ${num(s.done)}/${num(s.total)} · 성공 ${num(s.ok)} · 실패 ${num(s.fail)} · 한도로 남음 ${num(s.held)}">
        <div class="cs-top"><span>${esc(s.name)}</span><span>${num(s.done)}/${num(s.total)}${s.fail ? ` <span class="c-err small">실패 ${num(s.fail)}</span>` : ""}${s.held ? ` <span class="st-held small">한도 ${num(s.held)}</span>` : ""}</span></div>
        <div class="bar thin"><div class="bar-ok" style="width:${s.total ? (s.ok / s.total) * 100 : 0}%"></div><div class="bar-err" style="width:${s.total ? (s.fail / s.total) * 100 : 0}%"></div><div class="bar-held" style="width:${s.total ? (s.held / s.total) * 100 : 0}%"></div></div></a>`).join("")}</div>` : ""}
    </div>`;
  },

  renderNaverTasks(list) {
    const nt = this.naverTasks(list);
    let side = $("#side-ntasks");
    if (!side && $("#side-run")) {
      side = document.createElement("div");
      side.id = "side-ntasks";
      side.className = "side-run side-ntasks";
      $("#side-run").after(side);
      side.addEventListener("click", (e) => this.ntaskClick(e));
    }
    if (side) {
      side.hidden = !nt.length;
      setHtml(side, nt.map((t) => {
        const m = this.ntaskSum(t), run = t.status === "running";
        if (!run) {   // 끝난 것은 한 줄로 (사이드바 메뉴를 밀어내지 않게)
          return `<div class="snt ended"><div class="sr-top"><b class="snt-t" title="${esc(t.title)}">${esc(t.title.split(" · ")[0])}</b>
            <button type="button" class="link-btn small" data-close-task="n${t.id}" title="닫기">✕</button></div>
            <div class="snt-m small">${doneBadge(t.status, m.ok, m.fail, m.held)}</div></div>`;
        }
        return `<div class="snt ${run ? "" : "ended"}"><div class="sr-top">${run ? '<span class="spin"></span>' : ""}<b class="snt-t" title="${esc(t.title)}">${esc(t.title.split(" · ")[0])}</b>
          <span class="muted small">${num(m.done)}/${num(m.total || t.total || 0)}</span></div>
          <div class="bar thin"><div class="bar-ok" style="width:${m.total ? ((m.ok || 0) / m.total) * 100 : run ? 0 : 100}%"></div><div class="bar-err" style="width:${m.total ? ((m.fail || 0) / m.total) * 100 : 0}%"></div><div class="bar-held" style="width:${m.total ? ((m.held || 0) / m.total) * 100 : 0}%"></div></div>
          <div class="snt-m small">${run ? `성공 ${num(m.ok || 0)}${m.fail ? ` · <span class="c-err">실패 ${num(m.fail)}</span>` : ""}${m.held ? ` · <span class="st-held">한도로 남음 ${num(m.held)}</span>` : ""} · <button type="button" class="link-btn small" data-stop-task="${t.id}">중단</button>`
            : `${doneBadge(t.status, m.ok, m.fail, m.held)} <button type="button" class="link-btn small" data-close-task="n${t.id}" title="닫기">✕</button>`}</div>
          ${(t.stores || []).length > 1 ? `<div class="sr-chips">${t.stores.map((s) => `<a class="sr-chip" href="#listings?store_id=${s.id}" title="${esc(s.name)}: 성공 ${num(s.ok)} · 실패 ${num(s.fail)} · 한도로 남음 ${num(s.held)}"><span class="sr-nm">${esc(s.name)}</span> <b>${num(s.done)}/${num(s.total)}</b></a>`).join("")}</div>` : ""}</div>`;
      }).join(""));
    }
    const box = $("#l-ntasks");
    if (box) {
      if (!box._bound) { box._bound = true; box.addEventListener("click", (e) => this.ntaskClick(e)); }
      const sid = +(this.pages.listings?.f?.store_id || 0);
      setHtml(box, nt.map((t) => this.ntaskCard(t, sid)).join(""));
    }
  },

  async ntaskClick(e) {
    const cl = e.target.closest("[data-close-task]");
    if (cl) { e.preventDefault(); this.taskClosed.add(cl.dataset.closeTask); this.renderNaverTasks(this.state.tasks); return; }
    const b = e.target.closest("[data-stop-task]");
    if (b) {
      e.preventDefault();
      if (!await this.yes("네이버로 보내기 중단", "보내는 중인 건까지만 마치고 멈춥니다. 아직 안 보낸 것은 네이버 반영 대기로 남아 [네이버 반영 다시 시도]로 다시 보낼 수 있습니다.", { label: "중단", danger: true })) return;
      try { await this.api(`/api/tasks/${b.dataset.stopTask}/stop`, { method: "POST" }); this.toast("중단을 요청했습니다."); } catch (err) { this.toast(err.message, true); }
      this.refreshState();
    }
  },

  /* AI 키워드: 일괄 처리 중(보낸 지 몇 분, 마지막 확인), 실패(사유·다시 받기), 방금 끝남 */
  ctxCards(now, close) {
    const c = this.state?.ctx;
    if (!c) return "";
    const min = (s) => (s < 60 ? `${Math.round(s)}초` : s < 3600 ? `${Math.round(s / 60)}분` : `${(s / 3600).toFixed(1)}시간`);
    let out = "";
    const act = c.batches || [];
    if (act.length) {
      const n = act.reduce((a, b) => a + b.sources, 0), first = Math.min(...act.map((b) => b.created_at));
      const chk = Math.max(...act.map((b) => b.checked_at || 0));
      out += `<div class="task running">
        <div class="task-top"><b>AI 키워드 받는 중 (일괄) · 원본 ${num(n)}개</b><span><button class="link-btn" data-ctx="check">지금 확인</button> · <button class="link-btn" data-ctx="cancel">중지</button></span></div>
        <div class="bar thin"><div class="bar-indef"></div></div>
        <div class="task-msg">보낸 지 ${min(c.now - first)} · 보통 1시간 안, 길면 24시간${chk ? ` · 마지막 확인 ${min(c.now - chk)} 전` : ""} · 끝나면 상품명을 만들어 복사본에 자동으로 붙입니다</div></div>`;
    }
    if (c.retry && !this.taskClosed.has(`ctxfail${c.retry}`)) {
      out += `<div class="task error">
        <div class="task-top"><b>AI 키워드 실패 · 원본 ${num(c.retry)}개</b><span><button class="link-btn" data-ctx="retry">다시 받기</button> ${close(`ctxfail${c.retry}`)}</span></div>
        <div class="task-msg">${c.retry_reasons.map((r) => `${esc(r.error || "사유 없음")} (${num(r.n)}개)`).join("<br>")}</div></div>`;
    }
    const l = c.last;
    if (l && l.ended_at && c.now - l.ended_at < 300 && !act.length && !this.taskClosed.has(`ctxrun${l.id}`)) {
      out += `<div class="task done"><div class="task-top"><b>AI 키워드 받기 끝 (${l.mode === "batch" ? "일괄" : "즉시"})</b><span>끝 ${close(`ctxrun${l.id}`)}</span></div>
        <div class="bar thin"><div class="bar-ok" style="width:100%"></div></div>
        <div class="task-msg">받음 ${num(l.ok)}개${l.failed ? ` · 실패 ${num(l.failed)}개` : ""} · 실제 약 ${num(Math.ceil(l.cost_usd * l.rate))}원 · 상품명은 복사본에 자동으로 붙었습니다</div></div>`;
    }
    return out;
  },

  /* 넣을 때 기억한 배너를 뺀 것: ' · 기억한 배너 뺌: 상단 배너 9,858개 상품 · 하단 배너 9,813개 상품' */
  ruleHitsTxt(r) {
    const h = r?.rule_hits || [];
    return h.length ? " · 기억한 배너 뺌: " + h.map((x) => `${x.label} ${num(x.items)}개 상품${x.n_urls > 1 ? `(주소 ${num(x.n_urls)}개)` : ""}`).join(" · ") : "";
  },

  /* 넣기 결과의 '어디와 겹쳤나' 짧은 글 (상품명 중복·버린 대표 이미지 겹침) */
  dupWhereTxt(r) {
    return [r?.dup_where, r?.img_where].filter(Boolean).map((x) => ` · [${x}]`).join("");
  },

  taskMsg(t) {
    const r = t.result || {};
    const msg = {
      import: () => `원본 넣기 끝: 새로 ${num(r.added)}개 · 오류 ${num(r.invalid)}개` + (r.dup ? ` · 상품명 중복이라 안 넣음 ${num(r.dup)}개 (덮어쓰지 않음)` : "") + (r.img_skipped ? ` · 대표 이미지 겹쳐서 버림 ${num(r.img_skipped)}개` : "") + this.ruleHitsTxt(r) + this.dupWhereTxt(r),
      names: () => r.not_found !== undefined
        ? `상품명 가져오기 끝: 새 상품명 ${num(r.added)}개 · 다른 상품명과 중복 ${num(r.dup)}개 · 원본 못 찾음 ${num(r.not_found)}줄`
          + (r.rejected ? ` · 반복·금지 단어로 버림 ${num(r.rejected)}개 (예: ${r.rejected_examples?.[0] || ""})` : "")
        : `AI 상품명 만들기 끝: 새 상품명 ${num(r.added)}개`
          + (r.rejected ? ` · 반복·금지 단어로 버림 ${num(r.rejected)}개` : "")
          + (r.failed ? ` · 실패 ${num(r.failed)}개 (${r.errors?.[0] || ""})` : ""),
      ctxkw: () => `AI 키워드(즉시) 끝: 원본 ${num(r.ok)}개 받음` + (r.failed ? ` · 재시도 대기 ${num(r.failed)}개 (${r.errors?.[0] || ""})` : "")
        + ` · 실제 약 ${num(r.krw)}원 (예상 ${num(r.est_krw)}원)` + (r.names ? ` · ai상품명 ${num(r.names.made)}개 · 복사본에 배정 ${num((r.names.assigned || 0) + (r.names.waiting_renamed || 0))}건`
          + (r.names.waiting_renamed ? `(상품명 바꾸기를 기다리던 ${num(r.names.waiting_renamed)}건 포함)` : "")
          + (r.names.none ? ` · 못 만든 상품명 자리 ${num(r.names.none)}개` : "") + (r.names.skipped_mark ? ` · 상표 단어로 건너뛴 원본 ${num(r.names.skipped_mark)}개` : "") : ""),
      rename: () => r.method === "shuffle" ? `상품명 바꾸기(셔플) 끝: ${num(r.renamed)}건 바꿈` + (r.short ? ` · 못 만든 ${num(r.short)}건은 '상품명 변경 필요'` : "") + (r.live ? ` · 이미 올라간 ${num(r.live)}건은 건너뜀` : "")
          + (r.skipped_mark ? ` · 상표 단어가 있어 건너뛴 ${num(r.skipped_mark)}건(고른 대로)` : "")
          + (r.dropped_extra?.length ? ` · 넣을 단어 중 쓸 수 없는 것 뺌: ${r.dropped_extra.join(", ")}` : "")
        : r.method === "ctx"
        ? `상품명 바꾸기(AI 키워드) 끝: ${num(r.renamed)}건 배정` + (r.kept ? ` · 이미 ai상품명 ${num(r.kept)}건 그대로` : "")
          + (r.kw_pending ? ` · AI 키워드 받는 중인 원본 ${num(r.kw_pending)}개${r.kw_wait_listings ? `(복사본 ${num(r.kw_wait_listings)}건)` : ""}는 키워드가 오면 자동으로 상품명을 바꿈 — 프로그램이 켜져 있을 때 1분마다 확인, 껐다 켜도 이어서 (오른쪽 아래 현황)` : "")
          + (r.kw_failed ? ` · AI 키워드 실패 원본 ${num(r.kw_failed)}개 (오른쪽 아래에서 사유 보고 다시 받기)` : "")
          + (r.kw_none ? ` · 키워드를 아직 안 받은 원본 ${num(r.kw_none)}개` : "")
          + (r.short ? ` · 상품명을 못 만든 ${num(r.short)}건은 '상품명 변경 필요'` + whyMsg(r.why, r.why_list) : "") + (r.live ? ` · 이미 올라간 ${num(r.live)}건은 건너뜀` : "")
          + (r.skipped_mark ? ` · 상표 단어가 있어 건너뛴 ${num(r.skipped_mark)}건(고른 대로)` : "")
        : `상품명 바꾸기(AI로 짓기) 끝: ${num(r.renamed)}건 바꿈` + (r.short ? ` · 후보를 못 만든 ${num(r.short)}건은 '상품명 변경 필요' (직접 입력이나 다른 방식으로)` : "")
        + (r.live ? ` · 이미 올라간 ${num(r.live)}건은 건너뜀` : ""),
      dictfile: () => `사전 파일 넣기 끝: 명사 ${num(r.nouns)}개 (파일 ${num(r.files)}개)`,
      kipris: () => `상표 확인 끝: 조어 ${num(r.checked)}개 확인 · 등록 상표 ${num(r.registered)}개 · 출원 중 ${num(r.pending)}개`
        + (r.examples?.length ? ` (예: ${r.examples.join(", ")})` : "") + (r.errors ? ` · 오류 ${r.errors}` : ""),
      plan: () => `복사 끝: 새 복사본 ${num(r.created)}건${r.revived ? ` · 다시 살림 ${num(r.revived)}건` : ""}`
        + (r.exists ? ` · 그 스토어에 이미 있어 뺀 것 ${num(r.exists)}` : "")
        + (r.full ? ` · 최대 ${App.state.settings.max_copies}회라 일부·전부 못 보낸 원본 ${num(r.full)}개` : "")
        + (r.capacity ? ` · 스토어 자리 부족 ${num(r.capacity)}` : "") + (r.invalid ? ` · 오류 원본 ${num(r.invalid)}개는 뺌` : "")
        + (r.named ? ` · 후보상품명 바로 붙음 ${num(r.named)}건` : "")
        + (r.created - (r.named || 0) > 0 ? " · 나머지는 복사본 화면 '상품명 변경 필요'에서 상품명을 바꾼 뒤 올리세요" : ""),
      clean_import: () => `엑셀 올리기 끝: ${num(r.total)}개 → 정리함 · 가격 한 칸으로 ${num(r.price)}개 · 상품코드 비움 ${num(r.code)}개` + (r.dup ? ` · 상품명 중복이라 안 넣음 ${num(r.dup)}개` : "") + (r.img_skipped ? ` · 대표 이미지 겹쳐서 버림 ${num(r.img_skipped)}개` : "") + (r.trackers ? ` · 숨은 추적 그림 뺌 ${num(r.trackers)}개` : "")
        + (r.rule_imgs ? ` · 기억한 공통 이미지 뺌 ${num(r.rule_imgs)}장` : "") + this.ruleHitsTxt(r) + " · 상세 정리 화면에서 이어서" + this.dupWhereTxt(r),
      clean_chem: () => `생활화학 판정 끝: 인증 대상 카테고리 상품 ${num(r.target)}개 · 물건 ${num(r.tool)} · 화학제품 ${num(r.chemical)} · 애매 ${num(r.unclear)}`
        + (r.chemical + r.unclear ? " (보류 목록에서 검수)" : "") + (r.error ? ` · ${r.error}` : ""),
      clean_from: () => `상세 정리로 보내기 끝: 원본 ${num(r.total)}개 → 묶음 #${r.batch_id}` + (r.moved ? ` · 다른 진행 중 묶음에서 옮겨 옴 ${num(r.moved)}개` : "") + this.ruleHitsTxt(r),
      clean_video: () => `동영상 다시 확인 끝: ${num(r.checked)}개 확인 (상세 정리 '동영상 확인'에서 결과)`,
      clean_send: () => `원본 상품으로 넣기 끝: 새 원본 ${num(r.added)}개` + (r.dup ? ` · 상품명 중복이라 안 넣음 ${num(r.dup)}개 (정리함에 남음)` : "")
        + (r.invalid ? ` · 검사 오류 ${num(r.invalid)}개 (원본 상품 화면에서 확인)` : "") + " · 이어서 상품명 변경 → 복사",
      chem: () => `생활화학 판정 끝: 물건 ${num(r.tool)}개(인증 대상 아님으로 올림) · 화학제품 ${num(r.chemical)}개(보류) · 애매 ${num(r.unclear)}개`
        + (r.requeued ? ` · 실패했던 복사본 ${num(r.requeued)}건 다시 등록 대기` : "") + (r.chemical + r.unclear ? " · 원본 상품 '생활화학 보류'에서 검수" : ""),
      adopt: () => `판매 중 상품 연결 끝 (${r.store}): 연결 ${num(r.linked)}개` + (r.already ? ` · 이미 연결 ${num(r.already)}` : "")
        + ` · 스토어에 없어서 뺌 ${num((r.dropped || 0) + (r.no_code || 0))} · 스토어에만 있음 ${num(r.store_only)}` + (r.dup_same ? ` · 연결 못 함 ${num(r.dup_same)}` : "")
        + (r.dropped_src ? ` · 지운 상품의 원본 ${num(r.dropped_src)}개 (원본까지 삭제 대상)` : "")
        + (r.need_orders ? " · 판매 이력 받기 필요(그 전엔 최신화·내리기 안 함)" : "")
        + " — 가져오기 화면에서 확인",
      nvcheck: () => `네이버 상태 확인 끝: ${r.message || ""}`,
      baseprice: () => (r.head ? r.message || "" : `기준 가격 수정 → ${r.message || ""}`),
      adopt_check: () => `맞춰 보기 끝 (${r.store}): 새로 연결될 상품 ${num(r.linked)}개 · 스토어에 없어 뺄 ${num((r.dropped || 0) + (r.no_code || 0))} · 판매자코드 맞는 줄 ${Math.round((r.match_rate || 0) * 1000) / 10}% — 판매 중 상품 연결 화면에서 결과 확인 후 가져오기`,
      srctags: () => `출처 태그 채우기 끝: 원본 ${num(r.total)}개 중 ${num(r.changed)}개에 더함 · 수집 스토어 ${num(r.store)}개 · 가져온 날 ${num(r.date)}개`,
      revalidate: () => `다시 검사 끝: ${num(r.total)}개` + (r.invalid !== undefined ? ` · 오류 ${num(r.invalid)}개` : ""),
      orders: () => r.rows !== undefined
        ? `판매 이력 파일 끝: ${num(r.rows)}줄${r.already ? ` (이미 넣은 주문 ${num(r.already)}줄)` : ""} → 복사본에 맞춘 주문 ${num(r.matched)}건 (복사본 ${num(r.copies)}개`
          + (r.multi ? ` · 같은 복사본에 2건 이상 ${num(r.multi)}개` : "") + `) · 못 맞춘 주문 ${num(r.unmatched)}건` + (r.unmatched ? " (판매 현황 → 넣은 주문 파일에서 목록)" : "")
          + (r.store_id ? " · 이 스토어 판매 이력 확인 완료" : "")
        : `판매 이력 끝`,
    }[t.kind];
    return msg ? msg() : (r.message || `${t.title} 끝`);
  },

  taskFinished(t) {
    if (this._rnQuiet?.has(t.id)) { this.emit("task-done", t); return; }   // 상품명 바꾸기 창이 직접 보여 줌
    const bg = this._rnBg?.get(t.id);
    if (bg && t.kind === "rename" && t.status === "done" && t.result?.fail?.sources?.length) {   // 창을 닫고 뒤에서 끝남 → 열어서 처리
      this._rnBg.delete(t.id);
      this.toast(this.taskMsg(t), false, { label: `못 만든 ${num(t.result.fail.short)}건 — 열어서 처리`, fn: () => this.pages.listings.renameReopen(t, bg) });
      this.emit("task-done", t);
      return;
    }
    if (t.status === "error") { this.toast(`${t.title}: ${t.error}`, true); }
    else {
      this.toast(this.taskMsg(t));
    }
    this.emit("task-done", t);
  },

  async startTask(promise) {
    try {
      const r = await promise;
      this.taskSeen[r.task] = "running";
      await this.refreshState();
      return r;
    } catch (e) { this.toast(e.message, true); return null; }
  },

  upload(url, file, extra = {}) {
    const fd = new FormData();
    fd.append("file", file);
    Object.entries(extra).forEach(([k, v]) => fd.append(k, v));
    return this.sendChecked(url, fd, extra);
  },
  /* 엑셀 올리기 (수집 상품 넣기·상세 정리): 서버가 가격 칸을 먼저 확인 — 이상한 줄이 있으면 경고 창, 확인하면 그대로 진행 */
  async sendChecked(url, fd, extra = {}) {
    let r;
    const checking = /\/api\/(sources|clean)\/import/.test(url);
    if (checking) this.openModal({ title: "엑셀 확인 중", body: '<p><span class="spin"></span> 파일을 읽어 상품명 중복·가격 칸·대표 이미지 겹침을 확인하는 중입니다… (큰 파일은 몇십 초)</p>', buttons: [] });
    try { r = await this.api(url, { method: "POST", body: fd }); } catch (e) { if (checking) this.closeModal(); this.toast(e.message, true); return null; }
    if (checking) this.closeModal();
    if (r && r.token) return this.priceWarn(url, r, extra);
    return this.startTask(Promise.resolve(r));
  },
  /* 최신화·다시 올리기 창 안내: 저장된 [네이버 상태 확인] 결과로 빠질 건수·마지막 확인 (네이버에 묻지 않음) */
  async nvNote(box, target) {
    if (!box) return;
    try {
      const p = await this.api("/api/listings/nv_preview", { json: target });
      if (!p.total) { box.hidden = true; return; }   // 걸 대상이 없으면 안내도 없음
      const st = p.stores || [];
      const will = st.filter((x) => x.will_check), errs = st.filter((x) => x.err);
      const h = num(p.reuse_hours);
      box.className = `notice ${errs.length ? "warn" : ""}`;
      box.innerHTML = (will.length
          ? `시작하면 <b>네이버 상태를 한 번 자동으로 확인</b>합니다 (${will.length === st.length ? "마지막 확인 " + esc(will[0].ago) : will.map((x) => esc(x.name)).join(", ")} — ${h}시간에 한 번) → 판매중지·판매금지 상품은 빠짐`
          : `마지막 네이버 상태 확인 <b>${esc(st.length === 1 ? st[0].ago : p.last_ago)}</b> — ${h}시간 안이라 그 결과로 진행 (네이버에 다시 묻지 않음)`
            + (p.nonsale ? ` · 판매중지·판매금지 등이라 <b>${num(p.nonsale)}건</b> 빠짐` : "")
            + (p.gone ? ` · 스토어에 없음 ${num(p.gone)}건은 '내림'으로` : "")
            + (p.unknown ? ` · 상태 모름 ${num(p.unknown)}건은 그대로 진행` : ""))
        + (errs.length ? `<br><span class="small c-err">지난 확인 실패: ${esc(errs[0].err)}</span>` : "")
        + `<br><span class="small">확인이 실패해도 막지 않고 마지막 확인 결과로 진행합니다.</span>`;
    } catch (e) { box.textContent = ""; box.hidden = true; }
  },
  /* 판매 중 상품(가져온 것·올린 것 모두)의 판매 이력 확인: 판매 현황 파일을 넣거나 팔린 것을 직접 잠근 뒤 '판매 이력 확인 완료'
     → 그 날부터 판매 이력을 아는 것으로 (마지막 확인이 유효 시간 안일 때만 최신화·내리기 — 네이버에서 주문을 받지 않음) */
  async salesConfirm(storeId, after) {
    let s;
    try { s = await this.api(`/api/stores/${storeId}/sales`); } catch (e) { return this.toast(e.message, true); }
    const d = (ts) => { if (!ts) return ""; const x = new Date(ts * 1000); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`; };
    const from = d(s.reg_min) || ymdToday();
    this.openModal({
      title: `판매 이력 확인 — ${s.store}`, wide: true,
      body: `<div class="notice ${s.need ? "warn" : "ok"}">${s.need
          ? `판매 중 상품 <b>${num(s.adopted)}</b>개 중 <b>${num(s.need)}</b>개는 판매 이력 확인 전이라 <b>최신화·내리기를 하지 않습니다</b> (팔린 상품을 지우지 않게).`
          : `판매 중 상품 <b>${num(s.adopted)}</b>개 모두 판매 이력을 확인했습니다 — 최신화·내리기는 마지막 확인이 ${num(s.valid_hours)}시간 안일 때만 합니다 (넘으면 판매 현황 파일을 다시 넣으세요).`}</div>
        <dl class="kv" style="margin-top:10px">
          <dt>가장 먼저 올라간 상품의 날</dt><dd>${s.reg_min ? d(s.reg_min) : "-"}</dd>
          <dt>판매 이력을 아는 기간</dt><dd>${s.known_from ? `${d(s.known_from)} ~ 오늘` : "아직 없음"}</dd>
          <dt>판매 이력 파일로 넣은 주문</dt><dd>${s.file_orders ? `<b>${num(s.file_orders)}건</b> (${d(s.file_from)} ~ ${d(s.file_to)})
            = 복사본에 맞춘 주문 <b>${num(s.file.matched)}건</b> (복사본 ${num(s.file.copies)}개${s.file.multi ? ` · 그중 같은 복사본에 2건 이상 ${num(s.file.multi)}개` : ""})
            + 못 맞춘 주문 <b class="${s.file.unmatched ? "c-err" : ""}">${num(s.file.unmatched)}건</b>${s.file.unmatched ? ` <button type="button" class="link-btn" id="sc-unm" data-noconfirm>목록 보기</button>` : ""}
            <div id="sc-unm-box"></div>` : "없음"}</dd>
          <dt>마지막 확인</dt><dd>${s.checked_at ? `${when(s.checked_at)} (${Math.floor((Date.now() / 1000 - s.checked_at) / 3600)}시간 전)` : "아직 없음"} · 유효 ${num(s.valid_hours)}시간
            — ${s.fresh ? '<span class="c-ok">지금 최신화·내리기 가능</span>' : `<span class="c-err">${esc(s.fresh_why)} — 판매 현황 파일을 넣거나 [판매 이력 확인 완료]</span>`}</dd>
          <dt>잠긴 판매 중 상품</dt><dd>${num(s.locked)}개${s.manual ? ` (직접 잠금 ${num(s.manual)}개)` : ""}</dd>
        </dl>
        <p class="small" style="margin:10px 0 4px"><b>판매 이력을 확인하는 방법 (하나 또는 여럿)</b></p>
        <ol class="small" style="line-height:1.8;padding-left:18px;margin:0 0 10px">
          <li><b>판매자센터 주문 파일 넣기</b>: 판매자센터 → 주문(주문통합검색 등)에서 <b>${from} ~ 오늘</b> 주문을 엑셀로 받아 아래 <b>[판매 이력 파일 넣기]</b> — 상품번호로 맞춰 팔린 상품을 자동으로 잠급니다. 잘못 넣었으면 <a href="#orders">판매 현황 → 넣은 주문 파일</a>에서 되돌리기.</li>
          <li><b>파일 없이 직접</b>: 팔린 걸 아는 상품은 복사본 화면에서 골라 <b>[잠금]</b> → 아래 날짜를 확인하고 <b>[판매 이력 확인 완료]</b>.</li>
        </ol>
        <p class="muted small" style="margin:0 0 8px">이 창에서 <b>판매 이력 파일을 넣으면 아래 날짜부터 판매 이력 확인 완료</b>까지 한 번에 됩니다(파일 없이 확인했으면 <b>[판매 이력 확인 완료]</b>).
          업스타는 네이버에서 주문을 받지 않습니다 — 마지막 확인이 유효 시간(설정 · 기본 24시간) 안일 때만 최신화·내리기를 하고, 넘었으면 판매 현황 파일을 다시 넣으세요.</p>
        <div class="cl-row"><label class="field" style="margin:0">이 날부터 판매 이력을 확인함<input type="date" id="sc-from" value="${from}"></label>
          <label class="btn"><input type="file" id="sc-file" accept=".xlsx,.xlsm,.csv" hidden>판매 이력 파일 넣기</label></div>`,
      buttons: [
        { label: "닫기" },
        { label: "판매 이력 확인 완료", primary: true, confirm: `${esc(s.store)}: 위 날짜부터 오늘까지의 판매 이력을 확인했나요? (판매자센터 주문 파일을 넣었거나 팔린 상품을 잠금) — 확인하면 그 날 뒤에 올라간 상품은 최신화·내리기를 합니다. 잠긴 것은 지우지 않습니다.`, onClick: async (b) => {
          const f = $("#sc-from", b).value;
          try {
            const r = await this.api(`/api/stores/${s.store_id}/sales_confirm`, { json: { from: f } });
            this.toast(`판매 이력 확인 완료 (${f}부터)` + (r.need ? ` · 아직 그 전에 올라간 상품 ${num(r.need)}개는 확인 전` : ""));
            if (after) after(r);
          } catch (e) { this.toast(e.message, true); return false; }
        } },
      ],
    });
    $("#sc-unm")?.addEventListener("click", async () => {
      const box = $("#sc-unm-box");
      try {
        const L = await this.api(`/api/orders/unmatched?store_id=${s.store_id}`);
        box.innerHTML = `<div class="tbl-wrap" style="max-height:200px;margin-top:6px"><table class="tbl small"><thead><tr><th>주문일</th><th>상품번호</th><th>관리코드</th><th>상품명</th><th class="r">수량</th></tr></thead><tbody>${L.map((o) =>
          `<tr><td>${d(o.ordered_at)}</td><td>${esc(o.channel_no || o.origin_no || "")}</td><td>${esc(o.seller_code || "")}</td><td>${esc((o.product_name || "").slice(0, 40))}</td><td class="r">${num(o.quantity)}</td></tr>`).join("")}</tbody></table></div>
          <p class="muted small">못 맞춘 주문: 업스타 복사본의 상품번호·관리코드·상품명과 맞는 게 없음 (다른 프로그램으로 올린 상품·이미 지운 상품 등) — 이 주문은 어느 복사본도 잠그지 않습니다.</p>`;
      } catch (e) { this.toast(e.message, true); }
    });
    $("#sc-file").addEventListener("change", (e) => {
      const f = e.target.files[0];
      if (!f) return;
      const from = $("#sc-from").value;
      this.closeModal();
      this.upload("/api/orders/import", f, { store_id: String(s.store_id), from });
      this.toast(`판매 이력 파일을 넣는 중 — 끝나면 ${s.store}는 ${from}부터 판매 이력 확인 완료로 처리됩니다.`);
    });
  },

  /* 기준 가격 수정 (역마진 등): sourceId가 있으면 그 원본 하나(원본 상세 창), 없으면 엑셀 양식으로 여러 개.
     미리보기(예전 → 새 기준 가격, 스토어별 새 손님 가격) → [바꾸기] → 안 올린 복사본은 바로 다시 계산, 판매 중은 네이버 가격만 바로 바꿈 */
  basePrice({ sourceId = null, current = null, after = null } = {}) {
    let pv = null;
    const SRC = { file: "처음 원본 파일", adopt: "판매 중 상품 연결(그 스토어 손님 가격)", manual: "직접 수정" };
    const table = (d) => `<div class="tbl-wrap"><table class="tbl small"><thead><tr><th>줄</th><th>찾은 방법</th><th>원본</th>
        <th class="r">기준 가격</th><th>복사본 (스토어: 지금 → 새 손님 가격)</th><th>상태</th></tr></thead><tbody>${d.items.map((x) => `<tr>
        <td>${x.line || ""}</td><td class="small">${esc(x.how || "")}${x.key ? `<div class="muted">${esc(x.key)}</div>` : ""}</td>
        <td>${x.source_name ? esc(x.source_name.slice(0, 40)) : ""}</td>
        <td class="r nowrap">${x.status === "ok" ? `${num(x.old)} → <b>${num(x.new)}</b>${x.store ? `<div class="muted small">${esc(x.store)} 손님 가격 ${num(x.target)}원 기준</div>` : ""}` : num(x.target || 0)}</td>
        <td class="small">${(x.copies || []).map((c) => `${esc(c.store)}${c.live ? " (판매 중)" : c.deleted ? " (내림)" : ""}${c.locked ? " 🔒" : ""}: ${num(c.old)} → <b>${num(c.new)}</b>${c.busy ? " · 처리 중 — 올릴 때 새 가격" : ""}`).join("<br>")}</td>
        <td class="small">${x.status === "ok" ? '<span class="c-ok">바꿈</span>' : `<span class="c-err">${esc(x.why || "")}</span>`}</td></tr>`).join("")}</tbody></table></div>
      <div class="notice ${d.ok ? "info" : "warn"}" style="margin-top:8px">바꿀 원본 <b>${num(d.ok)}</b>개${d.bad ? ` · 못 바꾸는 줄 ${num(d.bad)}개(위 빨간 글씨)` : ""} —
        안 올린·내린 복사본 ${num(d.pending)}건은 가격을 바로 다시 계산하고, <b>판매 중 ${num(d.live)}건(잠긴 것 포함)은 네이버 가격만 바로 바꿉니다</b>(상품은 지우지 않음 — 리뷰·판매 기록 그대로).
        못 보낸 것은 '네이버 반영 대기'로 남아 복사본 화면에서 다시 보낼 수 있습니다. 이 원본을 앞으로 복사하거나 스토어 가격 차이 %를 바꿔도 새 기준 가격에서 계산합니다.</div>`;
    const body = sourceId
      ? `<p>기준 가격은 모든 스토어 손님 가격의 출발점입니다 (손님 가격 = 기준 가격 × (1 + 그 스토어 가격 차이 %)). 역마진 등으로 고칠 때만 바꾸세요.
          가격 차이 0%인 스토어에서는 <b>기준 가격 = 손님 가격</b>입니다. 특정 스토어 손님 가격으로 고치려면 복사본 화면의 [일괄 수정]이 편합니다.</p>
        <dl class="kv"><dt>지금 기준 가격</dt><dd>${num(current?.price || 0)}원 <span class="muted small">(${esc(SRC[current?.price_src] || SRC.file)})</span></dd></dl>
        <div class="cl-row"><label class="field" style="margin:0">새 기준 가격 (원) <span class="muted small">= 가격 차이 0% 스토어의 손님 가격</span><input id="bp-new" type="number" min="1" step="100" autofocus></label>
          <label class="field" style="margin:0;flex:1">메모 <span class="muted small">(예: 역마진 — 가격 올림)</span><input id="bp-memo"></label>
          <button class="btn" id="bp-pv">미리보기</button></div><div id="bp-out"></div><div id="bp-log"></div>`
      : `<p>여러 원본의 가격을 엑셀로 한꺼번에 고칩니다. <a href="/api/baseprice/template.xlsx">⬇ 양식 받기</a> — 찾는 칸(<b>업스타 기준상품명 / 복사본 상품명(후보상품명) / 판매자 관리코드 / 상품번호</b>)은 넷 중 하나만 채우고 <b>새 손님 가격</b>을 넣으세요.
          복사본(상품명·관리코드·상품번호)으로 찾은 줄은 <b>그 스토어 손님 가격</b>으로 보고 기준 가격을 거꾸로 계산하고, 업스타 기준상품명으로 찾은 줄은 그 값이 기준 가격입니다. 상품명은 완전히 같을 때만 찾습니다. '(예)'로 시작하는 줄은 읽지 않습니다.</p>
        <label class="btn"><input type="file" id="bp-file" accept=".xlsx,.xlsm,.csv" hidden>수정 엑셀 올리기 (미리보기)</label><div id="bp-out"></div>`;
    this.openModal({
      title: sourceId ? "기준 가격 수정" : "기준 가격 수정 (엑셀)", wide: true, body,
      buttons: [{ label: "닫기" }, { label: "바꾸기", primary: true,
        get confirm() {
          if (!pv) return "";
          const ok = pv.items.filter((x) => x.status === "ok");
          return `원본 ${num(pv.ok)}개의 기준 가격을 바꿉니다: ` + ok.slice(0, 5).map((x) => `${esc((x.source_name || "").slice(0, 20))} ${num(x.old)} → <b>${num(x.new)}</b>원`).join(" · ")
            + (ok.length > 5 ? " …" : "") + `<br>안 올린·내린 복사본 ${num(pv.pending)}건은 바로 다시 계산, 판매 중 ${num(pv.live)}건은 네이버 가격만 바꿈(지우지 않음).`;
        },
        validate: () => (!pv || !pv.ok ? "먼저 [미리보기]로 바꿀 원본을 확인하세요 (값을 바꿨으면 다시 미리보기)." : ""),
        onClick: async () => {
          const items = pv.items.filter((x) => x.status === "ok").map((x) => ({ source_id: x.source_id, price: x.new, memo: x.memo || "" }));
          try {
            const r = await this.api("/api/baseprice/apply", { json: { items, how: sourceId ? "원본 상세" : pv.file } });
            this.toast(`기준 가격 ${num(r.sources)}개 바꿈 · 안 올린·내린 복사본 ${num(r.pending)}건 다시 계산` + (r.live ? ` · 판매 중 ${num(r.live)}건 네이버 가격 ${r.queued ? "바꾸기 대기 (지금 도는 가격 바꾸기에 이어서)" : "바꾸는 중"}` : ""));
            if (r.task) { this.taskSeen[r.task] = "running"; this.refreshState(); }
            if (after) after(r);
          } catch (e) { this.toast(e.message, true); return false; }
        } }],
    });
    const show = (d) => { pv = d; $("#bp-out").innerHTML = table(d); };
    if (sourceId) {
      ["#bp-new", "#bp-memo"].forEach((s) => $(s).addEventListener("input", () => {   // 값을 바꾸면 미리보기를 다시 해야 바꿈
        if (pv) { pv = null; $("#bp-out").innerHTML = '<p class="small c-warn">값이 바뀌었습니다 — 다시 [미리보기]를 누르세요.</p>'; }
      }));
      $("#bp-pv").addEventListener("click", async () => {
        try { show(await this.api("/api/baseprice/preview", { json: { source_id: sourceId, price: +$("#bp-new").value, memo: $("#bp-memo").value } })); }
        catch (e) { this.toast(e.message, true); }
      });
      this.api(`/api/sources/${sourceId}/price_log`).then((L) => {
        if (L.length && $("#bp-log")) $("#bp-log").innerHTML = `<p class="small muted" style="margin:10px 0 4px">바꾼 기록</p><ul class="small">${L.map((x) =>
          `<li>${when(x.at)} · ${num(x.old_price)} → <b>${num(x.new_price)}</b>원 ${esc(x.how)}${x.memo ? ` · ${esc(x.memo)}` : ""}</li>`).join("")}</ul>`;
      }).catch(() => {});
    } else {
      $("#bp-file").addEventListener("change", async (e) => {
        const f = e.target.files[0];
        e.target.value = "";
        if (!f) return;
        const fd = new FormData();
        fd.append("file", f);
        $("#bp-out").innerHTML = '<p class="muted"><span class="spin"></span> 읽는 중…</p>';
        try { show(await this.api("/api/baseprice/preview", { method: "POST", body: fd })); } catch (err) { $("#bp-out").innerHTML = ""; this.toast(err.message, true); }
      });
    }
  },

  /* 올리기 전 확인 창 — 겹치는 이미 있는 원본이 어디 있나 (예시 줄 한 칸): 원본 #번호 · 출처 태그 · 넣은 파일 · 스토어별 복사본 상태 */
  dupSrcCell(x, showName) {
    if (!x.src) return x.same_line ? `<span class="dupw-same">이 파일 <b>${num(x.same_line)}행</b>과 같음</span>` : esc(x.where);
    const s = x.src, word = { up: "올라감", copy: "복사만 됨", fail: "실패", del: "내림" };
    const live = s.copies.filter((c) => c.kind !== "del"), cs = live.length ? live : s.copies;
    return `<div class="dupw-src"><b>원본 #${s.id}</b>${showName ? ` <span>${esc(s.name)}</span>` : ""}${s.tags.length ? ` ${srcTagChips(s.tags)}` : ' <span class="muted small">태그 없음</span>'}
      ${s.imp ? `<span class="muted small" title="이 원본을 넣은 파일">· ${esc(s.imp)}</span>` : ""}</div>
      <div class="dupw-cp">${cs.length ? cs.map((c) => `<span class="ktag ${c.kind}"><b>${esc(c.code)}</b> ${esc(c.store)} ${word[c.kind]}</span>`).join("")
        : '<span class="muted small">복사 안 함 (업스타 원본만 있음)</span>'}</div>`;
  },
  /* 겹친 줄 모아 보기: 이미 올라간 스토어별 · 출처 태그별 · 넣은 파일별 · 이 파일 앞줄과 같음 */
  dupWhereHtml(w) {
    if (!w || (!w.rows && !w.in_file)) return "";
    const more = (n, shown, unit) => (n > shown ? ` <span class="muted">외 ${num(n - shown)}${unit}</span>` : "");
    const st = w.stores.map((d) => `<span class="dupw-chip"><b class="cd">${esc(d.code)}</b> ${esc(d.store)} <b>${num(d.n)}</b>${d.n !== d.up
      ? ` <span class="muted">(${[["up", "올라감"], ["copy", "복사만 됨"], ["fail", "실패"]].filter(([k]) => d[k]).map(([k, l]) => `${l} ${num(d[k])}`).join(" · ")})</span>` : ""}</span>`).join("");
    const tg = w.tags.map(([t, n]) => `<span class="stag ${/^\d{4}-\d{2}-\d{2}$/.test(t) ? "date" : ""}">${esc(t)} <b>${num(n)}</b></span>`).join("");
    const fl = w.files.map(([f, n]) => `<span class="dupw-chip">${esc(f)} <b>${num(n)}</b></span>`).join("");
    return `<div class="dupw">${w.rows ? `<p class="dupw-h">이미 있는 원본과 겹친 <b>${num(w.rows)}줄</b> — 그 원본이 어디 있나 <span class="muted small">(한 원본이 여러 스토어에 있으면 스토어마다 셈)</span></p>
      <div class="dupw-row"><span class="dupw-l">스토어별</span><div>${st}${w.none ? `<span class="dupw-chip none">복사 안 함 (업스타 원본만) <b>${num(w.none)}</b></span>` : ""}${more(w.n_stores, w.stores.length, "곳")}</div></div>
      <div class="dupw-row"><span class="dupw-l">출처 태그별</span><div>${tg}${w.no_tag ? `<span class="stag date">태그 없음 <b>${num(w.no_tag)}</b></span>` : ""}${more(w.n_tags, w.tags.length, "개 태그")}</div></div>
      ${fl ? `<div class="dupw-row"><span class="dupw-l">넣은 파일별</span><div>${fl}${more(w.n_files, w.files.length, "개 파일")}</div></div>` : ""}` : ""}
      ${w.in_file ? `<p class="dupw-h" style="margin-top:${w.rows ? 6 : 0}px">이 파일 안에서 앞줄과 같은 줄 <b>${num(w.in_file)}줄</b> <span class="muted small">(아래 표 '이 파일 n행과 같음')</span></p>` : ""}</div>`;
  },

  /* 원본 파일 올리기 전 확인 창: 상품명 중복(넣지 않음) · 가격 칸이 이상한 줄 · 대표 이미지 주소가 겹치는 줄(상품명은 다름) → 포함할지 버릴지 고르고 넣기 */
  priceWarn(url, r, extra) {
    const w = r.price_warn || { n: 0 }, im = r.img_dup || { n: 0 }, dp = r.name_dup || { n: 0 };
    const dupHtml = dp.n ? `<h3 style="margin:0 0 6px">상품명 중복 — ${num(dp.n)}개 <span class="flag">넣지 않음</span></h3>
        <p>상품명이 <b>완전히 같은</b>(띄어쓰기·순서까지) 원본이 이미 있거나(${num(dp.with_sources)}개) 이 파일 앞줄에 같은 상품명이 또 있는(${num(dp.in_file)}개) 줄입니다.
          원본은 <b>덮어쓰지 않으므로</b> 이 줄들은 넣지 않습니다. 이미 있는 원본의 가격을 고치려면 원본 상세 창의 <b>기준 가격 [수정]</b>을 쓰세요.</p>
        ${this.dupWhereHtml(dp.where)}
        <div class="tbl-wrap pw-tw"><table class="tbl small dupw-tbl"><thead><tr><th>줄</th><th>상품명</th><th>겹치는 곳 (원본 · 출처 태그 · 스토어)</th></tr></thead>
          <tbody>${dp.examples.map((x) => `<tr><td>${x.line}</td><td>${esc(x.name)}</td><td>${this.dupSrcCell(x, false)}</td></tr>`).join("")}</tbody></table></div>
        <p style="margin:6px 0 14px"><button type="button" class="btn small" id="pw-dupcsv">중복 목록 받기 (엑셀 CSV · ${num(dp.rows.length)}줄)</button></p>` : "";
    const why = (k) => esc((w.labels || {})[k] || k);
    const priceHtml = w.n ? `<h3 style="margin:0 0 6px">가격 칸 — 이상한 줄 ${num(w.n)}개 (전체 ${num(w.total)}개)</h3>
        <p>할인가(S열)는 <b>할인 금액</b>이 규칙입니다 — 손님 가격 = 판매가 − 할인가. 다르게 적은 것 같은 줄이 있습니다.</p>
        <ul>${Object.entries(w.by).map(([k, n]) => `<li>${why(k)} — <b>${num(n)}</b>개</li>`).join("")}</ul>
        <div class="tbl-wrap pw-tw"><table class="tbl small"><thead><tr><th>줄</th><th>상품명</th><th class="r">판매가</th><th class="r">할인가</th><th class="r">원가</th>
          <th class="r">손님 가격(이대로 넣으면)</th><th>이유</th></tr></thead><tbody>${w.examples.map((x) => `<tr><td>${x.line}</td><td>${esc(x.name)}</td>
          <td class="r">${num(x.price)}</td><td class="r">${num(x.off)}</td><td class="r">${x.cost ? num(x.cost) : ""}</td><td class="r"><b>${num(x.final)}</b></td>
          <td class="small">${why(x.why)}</td></tr>`).join("")}</tbody></table></div>
        <p class="small muted">가격 칸이 이상한 줄도 넣으면 손님 가격 = 판매가 − 할인가(할인가가 판매가 이상이면 판매가)로 들어갑니다.</p>` : "";
    const imgHtml = im.n ? `<h3 style="margin:14px 0 6px">대표 이미지 주소 겹침 — ${num(im.n)}개</h3>
        <p>상품명은 다른데 <b>대표 이미지 주소가 같은</b> 줄입니다 (이 파일 안 앞줄과 겹침 ${num(im.in_file)}개 · 이미 있는 원본과 겹침 ${num(im.with_sources)}개).
          원본 구분은 <b>상품명(완전히 같음)</b>이라 이대로 넣으면 각각 따로 원본이 됩니다.</p>
        ${this.dupWhereHtml(im.where)}
        <div class="tbl-wrap pw-tw"><table class="tbl small dupw-tbl"><thead><tr><th>줄</th><th>상품명</th><th>그쪽 상품명</th><th>겹치는 곳 (원본 · 출처 태그 · 스토어)</th></tr></thead>
          <tbody>${im.examples.map((x) => `<tr><td>${x.line}</td><td>${esc(x.name)}</td><td>${esc(x.other)}</td><td>${this.dupSrcCell(x, false)}</td></tr>`).join("")}</tbody></table></div>
        <div style="margin-top:8px"><label class="check"><input type="radio" name="img-dup" value="keep"><span><b>포함해서 저장</b> — 이미지가 겹쳐도 모두 원본으로 넣음</span></label>
          <label class="check"><input type="radio" name="img-dup" value="drop"><span><b>겹치는 상품은 버리고 저장</b> — 이미 있는 원본(또는 이 파일 앞줄)과 대표 이미지가 같은 줄 ${num(im.n)}개는 넣지 않음</span></label></div>` : "";
    let done = false;
    const drop = () => { if (done) return; done = true; this.api("/api/upload/drop", { json: { token: r.token } }).catch(() => {}); };
    const toAdd = Math.max(0, (w.total || 0) - (im.drop_default || 0));
    const sumHtml = `<div class="notice ${w.total ? "info" : "warn"}" style="margin-bottom:12px">파일의 상품 <b>${num((w.total || 0) + (dp.n || 0))}</b>줄 →
        새로 넣을 원본 <b>${num(w.total || 0)}</b>개${dp.n ? ` · 상품명 중복이라 안 넣음 ${num(dp.n)}개` : ""}${w.n ? ` · 가격 칸 확인 ${num(w.n)}개` : ""}${im.n ? ` · 대표 이미지 겹침 ${num(im.n)}개(아래에서 고르기)` : ""}
        ${w.total ? "" : "<br><b>넣을 상품이 없습니다.</b>"}</div>`;
    return new Promise((resolve) => this.openModal({
      title: `올리기 전 확인 — ${r.file}`, wide: true,
      onClose: () => { if (!done) { drop(); resolve(null); } },
      body: (b) => {
        b.innerHTML = sumHtml + dupHtml + priceHtml + imgHtml;
        $("#pw-dupcsv", b)?.addEventListener("click", () => {
          const q = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
          const csv = "\ufeff" + [["줄", "상품명", "겹치는 곳", "그 원본 기준상품명", "그 원본 출처 태그", "그 원본 스토어"], ...dp.rows].map((x) => x.map(q).join(",")).join("\r\n");
          const a = document.createElement("a");
          a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
          a.download = `상품명중복_${(r.file || "").replace(/\.[^.]+$/, "")}.csv`;
          a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
        });
      },
      buttons: [
        { label: w.total ? "넣지 않기" : "닫기", noConfirm: true, onClick: () => { drop(); resolve(null); } },
        ...(w.total ? [{ label: "이대로 넣기", primary: true,
          validate: (b) => (im.n && !$("input[name=img-dup]:checked", b) ? "대표 이미지가 겹치는 상품을 포함할지 버릴지 골라 주세요." : ""),
          onClick: async (b) => {
          const pick = $("input[name=img-dup]:checked", b)?.value;
          done = true;
          const fd = new FormData();
          fd.append("token", r.token);
          fd.append("price_ok", "1");
          if (pick) fd.append("img_dup", pick);
          Object.entries(extra).forEach(([k, v]) => fd.append(k, v));
          resolve(await this.startTask(this.api(url, { method: "POST", body: fd })));
        } }] : []),
      ],
    }));
  },

  // ── 출처 태그 (어디서·언제 가져온 원본인지)

  async srcTags(force = false) {
    if (!this._srcTags || force || Date.now() - this._srcTagsAt > 30000) {
      try { this._srcTags = await this.api("/api/srctags"); this._srcTagsAt = Date.now(); } catch (e) { this._srcTags ||= { tags: [], none: 0 }; }
    }
    return this._srcTags;
  },
  /* 태그 적는 칸 + 최근 태그 누르면 더하기. prefix: 칸 id 앞글자 */
  tagFields(prefix, { value = "", store = true, storeNote = "" } = {}) {
    return `<div class="tag-fields"><label class="field">출처 태그 <span class="muted small">(쉼표로 여러 개 · 어디서·언제 가져왔는지 — 원본 상품에서 이 태그로 거를 수 있음)</span>
        <input id="${prefix}-tags" value="${esc(value)}" placeholder="예) ${ymdToday()}, 경쟁사 A, 키워드 루트"></label>
      <div class="tag-pick" id="${prefix}-recent"></div>
      <label class="check"><input type="checkbox" id="${prefix}-store" ${store ? "checked" : ""}><span><b>수집 스토어도 태그로</b> <span class="muted small">(엑셀 '수집URL'의 스토어 주소 이름, 예: smartstore.naver.com/<b>zenith77</b> → zenith77)${storeNote}</span></span></label></div>`;
  },
  async bindTagFields(prefix, box = document) {
    const d = await this.srcTags();
    const pick = $(`#${prefix}-recent`, box);
    if (!pick) return;
    const recent = d.tags.filter((t) => t.kind === "tag").slice(0, 14);
    pick.innerHTML = recent.length ? '<span class="muted small">누르면 더하기:</span>' + recent.map((t) => `<button type="button" class="stag" data-t="${esc(t.tag)}">${esc(t.tag)}</button>`).join("") : "";
    pick.addEventListener("click", (e) => {
      const b = e.target.closest("[data-t]");
      if (!b) return;
      const inp = $(`#${prefix}-tags`, box);
      const cur = inp.value.split(",").map((x) => x.trim()).filter(Boolean);
      if (!cur.includes(b.dataset.t)) cur.push(b.dataset.t);
      inp.value = cur.join(", ");
    });
  },
  tagValues(prefix, box = document) {
    return { tags: $(`#${prefix}-tags`, box)?.value || "", store_tag: $(`#${prefix}-store`, box)?.checked ? "1" : "0" };
  },
  /* 수집 상품 넣기 / 이름 완성 상품 넣기(mode="ready") — 출처 태그·검수 완료로 넣기를 묻고 */
  importSources(file, mode = "") {
    const ready = mode === "ready";
    this.openModal({
      title: ready ? "상품명 완성 상품 넣기" : "수집 상품 넣기",
      body: `<p><b>${esc(file.name)}</b> → <b>상세 정리</b> → 원본. ${ready
          ? "파일 상품명(이미 바꿔 둔 상품명)이 업스타 기준상품명이자 <b>후보상품명①번</b>이 됩니다 — 복사하면 바로 올릴 준비(AI 비용 없음)."
          : "파일 상품명은 <b>타스토어 원본 상품명</b>으로 두고, 올릴 상품명은 AI 키워드로 만듭니다."}
          상품명이 완전히 같은 원본${ready ? "이나 이미 쓰는 상품명" : ""}은 넣지 않습니다.</p>
        <p class="small muted" style="margin:0 0 8px">파일은 먼저 <b>상세 정리</b> 새 묶음이 되고, 화면이 상세 정리로 넘어갑니다 — 공통 이미지(다른 스토어 배너)·전화번호 등을 정리한 뒤
          맨 아래 <b>[원본 상품으로 넣기]</b>를 누르면 원본이 됩니다. 기억한 배너·추적 그림 빼기는 어느 길이든 똑같이 합니다.</p>
        ${this.tagFields("is", { value: ymdToday() })}
        <label class="check"><input type="checkbox" id="is-eye"><span><b>검수 완료로 넣기</b> <span class="muted small">(이미 검수한 파일일 때만 — 끄면 업스타 눈검수 뒤에 올라감)</span></span></label>
        <details class="small" id="is-fix" style="margin-top:6px"><summary>상세 정리에서 올릴 때 자동으로 (기본: 모두 켬)</summary>
          <label class="check"><input type="checkbox" id="is-o-price" checked><span>가격을 <b>손님 가격 한 칸</b>으로 (판매가 − 할인가, 할인가 비움)</span></label>
          <label class="check"><input type="checkbox" id="is-o-code" checked><span>상품코드(판매자코드) 비우기</span></label>
          <label class="check"><input type="checkbox" id="is-o-info" checked><span>브랜드·제조사·모델명·원산지 '상세페이지 참조'</span></label></details>
        <label class="check small" style="margin-top:8px"><input type="checkbox" id="is-skip"><span>상세 정리 건너뛰고 바로 넣기 <span class="muted">(예전처럼 바로 원본으로)</span></span></label>`,
      buttons: [{ label: "취소" }, { label: "확인해 보기", primary: true, noConfirm: true, onClick: () => {
        const extra = { ...this.tagValues("is"), always: "1", mode, eye: $("#is-eye").checked ? "1" : "0" };
        this._srcTags = null;
        if ($("#is-skip").checked) { this.upload("/api/sources/import", file, extra); return; }
        for (const k of ["price", "code", "info"]) extra[k] = $(`#is-o-${k}`).checked ? "1" : "0";
        this.upload("/api/clean/import", file, extra).then((r) => {
          if (!r?.task) return;
          setTimeout(() => this.taskModal(r.task, {
            title: `${ready ? "상품명 완성 상품 넣기" : "수집 상품 넣기"} → 상세 정리`,
            doneText: (t) => `상세 정리 묶음 #${t.result.batch_id}를 만들었습니다 — 정리 중 ${num(t.result.total)}개`
              + (t.result.dup ? ` · 상품명 중복이라 안 넣음 ${num(t.result.dup)}개` : "") + (t.result.img_skipped ? ` · 대표 이미지 겹쳐서 버림 ${num(t.result.img_skipped)}개` : "") + this.ruleHitsTxt(t.result) + this.dupWhereTxt(t.result),
            go: (t) => this.goClean(t.result.batch_id), goLabel: "상세 정리 화면으로 가기", autoGo: true,
          }), 60);
        });
      } }],
    });
    this.bindTagFields("is");
    this.api("/api/clean/last_tags").then((d) => { const i = $("#is-tags"); if (i && d.tags?.length) i.value = d.tags.join(", "); }).catch(() => {});
  },

  goClean(bid) {
    this._cleanBid = bid;
    if (location.hash === "#clean") this.emit("clean-open", bid); else location.hash = "#clean";
  },

  /* 작업 진행 창: 바로 열리고 n/N 진행, 끝나면 결과·[바로 가기], 실패하면 이유 (닫으면 오른쪽 아래 알림으로) */
  taskModal(tid, { title, doneText, go, goLabel = "", autoGo = false } = {}) {
    this._rnQuiet = this._rnQuiet || new Set();
    this._rnQuiet.add(tid);
    let alive = true;
    this.openModal({
      title, buttons: [{ label: "닫기" }],
      body: `<div id="tm-box"><p><span class="spin"></span> <span id="tm-msg">시작하는 중…</span></p><div class="bar"><div class="bar-indef" id="tm-bar"></div></div>
        <p class="small muted" style="margin:8px 0 0">창을 닫아도 작업은 계속됩니다 (오른쪽 아래에서 진행 상황).</p></div>`,
      onClose: () => { if (alive) { alive = false; this._rnQuiet.delete(tid); } },
    });
    const tick = async () => {
      if (!alive) return;
      let t;
      try { t = (await this.api("/api/tasks")).find((x) => x.id === tid); } catch (e) { /* 다음에 */ }
      if (!alive) return;
      if (!t || t.status === "running") {
        if (t) {
          $("#tm-msg").textContent = (t.message || "진행 중…") + (t.total && !/\d\/\d/.test(t.message || "") ? ` · ${num(t.done)}/${num(t.total)}` : "");
          const bar = $("#tm-bar");
          if (bar && t.total) { bar.className = "bar-ok"; bar.style.width = `${Math.min(100, (t.done / t.total) * 100)}%`; }
        }
        setTimeout(tick, 400);
        return;
      }
      alive = false;
      this.taskSeen[tid] = t.status;
      this.emit("task-done", t);
      if (t.status === "done" && go && autoGo) { this.closeModal(); go(t); this.toast(doneText ? doneText(t) : this.taskMsg(t)); return; }
      const ok = t.status === "done";
      this.openModal({
        title,
        body: ok ? `<p>${esc(doneText ? doneText(t) : this.taskMsg(t))}</p>`
          : `<div class="notice warn"><b>${t.status === "stopped" ? "중단됨" : "실패"}</b>${t.error ? ` — ${esc(t.error)}` : ""}</div>`,
        buttons: [{ label: "닫기" }, ...(ok && go ? [{ label: goLabel || "바로 가기", primary: true, noConfirm: true, onClick: () => { go(t); } }] : [])],
      });
    };
    tick();
  },

  // ── 등록 진행 상황

  renderSideRun() {
    const r = this.run, el = $("#side-run");
    this.renderNavStores();
    if (!r?.running) { el.hidden = true; return; }
    el.hidden = false;
    // 지금 보고 있는 스토어를 맨 앞에 (강조), 나머지는 그 뒤에
    const live = (r.stores || []).filter((s) => !["끝", "중단"].includes(s.status))
      .sort((a, b) => (b.id === this._navSid) - (a.id === this._navSid));
    const html = `<div class="sr-top"><span class="spin"></span><b>${r.paused ? "일시정지" : `처리 중 ${num(live.length)}곳`}</b>
      <span class="muted small">남은 ${r.eta != null ? dur(r.eta) : "재는 중"}</span></div>
      <div class="sr-chips">${live.map((s) => `<a class="sr-chip ${s.id === this._navSid ? "cur" : ""}" href="#listings?store_id=${s.id}" title="${esc(s.name)}: ${esc(s.status)}\n${esc(opText(s))}"><span class="sr-nm">${esc(s.name)}</span> <span class="sr-op">${esc(opShort(s))}</span> <b>${num(s.done)}/${num(s.total)}</b>${s.paused ? " ⏸" : ""}</a>`).join("")}</div>`;
    if (el._html !== html) { el._html = html; el.innerHTML = html; }
  },

  /* 창(탭)이 안 보이면 주기 갱신을 멈춤 (서버 부담 0) — 다시 보이면 바로 한 번 갱신하고 이어서 */
  watchVisible() {
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) { this._hiddenAt ||= Date.now() / 1000; return; }
      this._resumeFrom = this._hiddenAt;
      this._hiddenAt = null;
      clearTimeout(this._runT); clearTimeout(this._stateT);
      this.pollRun();
      this.pollState();
      this.refreshNav(true);
      this.emit("visible");
    });
  },

  async pollRun() {
    clearTimeout(this._runT);
    if (document.hidden) { this._runT = setTimeout(() => this.pollRun(), 3000); return; }
    try {
      const was = this.run?.running;
      this.run = await this.api("/api/run");
      this.renderSideRun();
      this.emit("run", this.run);
      if (was && !this.run.running) {
        const r = this.run;
        this.toast(`등록 끝 (이번 실행 ${num(r.total)}건): 성공 ${num(r.ok)}건, 실패 ${num(r.fail)}건` + (r.skipped ? `, 건너뜀 ${num(r.skipped)}건` : "")
          + (r.held ? `, 시간당 한도·멈춤으로 대기 ${num(r.held)}건` : "") + (r.stopped ? `, 중단해서 원래대로 ${num(r.stopped)}건` : ""));
        this.emit("run-done", this.run);
        this.refreshState();
        this.refreshNav(true);
      }
    } catch (e) { /* 서버가 꺼졌을 수 있음 */ }
    this._runT = setTimeout(() => this.pollRun(), this.run?.running ? 1000 : 3000);
  },

  async pollState() {
    clearTimeout(this._stateT);
    if (document.hidden) { this._stateT = setTimeout(() => this.pollState(), 3000); return; }
    // 서버가 답하지 않으면 기다리다 멈추지 않고 '서버 응답 없음'을 띄움 (진행 숫자가 멈춘 것과 구분되게)
    const res = await Promise.race([
      // 앞 요청이 아직 답을 기다리는 중이면 새로 보내지 않고 그것을 기다림 (멈춘 서버에 요청이 쌓이지 않게)
      (this._stateP ||= this.refreshState().then(() => "ok", () => "err").finally(() => { this._stateP = null; })),
      new Promise((ok) => setTimeout(() => ok("slow"), 8000)),
    ]);
    if (res === "ok") this._stateOkAt = Date.now();
    this.showNoReply();
    this._stateT = setTimeout(() => this.pollState(), this._tasksRunning ? 1200 : 5000);
  },

  /* 업스타 서버가 10초 넘게 답하지 않으면 화면 위에 알림 (답이 오면 바로 사라짐) */
  showNoReply() {
    let el = document.getElementById("no-reply");
    const since = this._stateOkAt ? Math.round((Date.now() - this._stateOkAt) / 1000) : 0;
    if (since < 10) { if (el) el.hidden = true; document.body.classList.remove("srv-noreply"); return; }
    if (!el) {
      el = document.createElement("div");
      el.id = "no-reply";
      el.className = "no-reply";
      document.body.appendChild(el);
    }
    el.hidden = false;
    el.textContent = `업스타 서버 응답 없음 (${since}초째) — 진행 숫자가 멈춰 보이는 것은 화면이 새 정보를 못 받아서입니다. 업스타 검은 창이 켜져 있는지 확인하세요.`;
    document.body.classList.add("srv-noreply");
    clearTimeout(this._noReplyT);
    this._noReplyT = setTimeout(() => this.showNoReply(), 1000);
  },

  // ── 서랍 (오른쪽 상세)

  openDrawer({ title, sub = "", tabs = [], tab, foot = "" }) {
    this._drawer = { tabs, tab: tab || tabs[0]?.key };
    $("#d-title").textContent = title;
    $("#d-sub").textContent = sub;
    $("#d-tabs").innerHTML = tabs.map((t) => `<button data-tab="${t.key}">${esc(t.label)}</button>`).join("");
    $("#d-tabs").hidden = tabs.length < 2;
    $("#d-foot").innerHTML = foot;
    $("#d-foot").hidden = !foot;
    $("#drawer").hidden = false;
    $("#drawer-bg").hidden = false;
    this.drawerTab(this._drawer.tab);
  },
  drawerTab(key) {
    if (!this._drawer) return;
    this._drawer.tab = key;
    $$("#d-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === key));
    const body = $("#d-body");
    body.innerHTML = "";
    body.scrollTop = 0;
    this._drawer.tabs.find((t) => t.key === key)?.render(body);
  },
  closeDrawer() {
    this._drawer = null;
    $("#drawer").hidden = true;
    $("#drawer-bg").hidden = true;
  },

  // ── 창 (가운데)

  openModal({ title, body, buttons = [], wide = false, onClose = null }) {
    this._endConfirmStep();
    const prev = this._onClose;
    this._onClose = onClose;
    if (prev && prev !== onClose) { try { prev(); } catch (e) { /* 이전 창 마무리 */ } }
    $("#m-title").textContent = title;
    const b = $("#m-body");
    b.innerHTML = typeof body === "string" ? body : "";
    if (typeof body === "function") body(b);
    $("#modal").classList.toggle("wide", wide);
    $("#m-foot").innerHTML = buttons.map((x, i) =>
      `<button class="btn ${x.primary ? "primary" : ""} ${x.danger ? "danger" : ""}" data-i="${i}">${esc(x.label)}</button>`).join("");
    $$("#m-foot button").forEach((el) => el.addEventListener("click", async () => {
      const x = buttons[+el.dataset.i];
      if (!x.onClick) return this.closeModal();
      // 고를 것을 안 골랐으면 2차 확인 전에 바로 알림
      if (x.validate) { const why = x.validate(b); if (why) { this.toast(why, true); return; } }
      // 2차 확인: 확인·저장·실행 버튼은 누른 기능과 무엇이 어떻게 되는지 한 번 더 보여 주고 [확인 — 실행]을 눌러야 실행
      if (!x.noConfirm && !NO_CONFIRM.test(x.label)) return this._confirmStep(title, x, b);
      el.disabled = true;
      try { if ((await x.onClick(b)) !== false) this.closeModal(); }
      catch (e) { this.toast(e.message || String(e), true); }
      finally { el.disabled = false; }
    }));
    $("#modal-bg").hidden = false;
    setTimeout(() => $("[autofocus]", b)?.focus(), 50);
  },
  /* ✕·Esc·바깥 클릭: 창이 '고친 내용 있음'을 알리면(_dirty) 먼저 묻고 닫음 */
  async tryCloseModal() {
    if (this._dirty && this._dirty()) {
      const keep = this._dirty;
      if (!confirm("고친 내용이 저장되지 않았습니다. 저장하지 않고 닫을까요?")) return;
      if (this._dirty === keep) this._dirty = null;
    }
    this.closeModal();
  },
  closeModal() {
    this._dirty = null;
    this._endConfirmStep();
    $("#modal-bg").hidden = true;
    const f = this._onClose;
    this._onClose = null;
    if (f) { try { f(); } catch (e) { /* 창 마무리 */ } }
  },
  /* 가격 수정: 복사본(level listing)에서 열어도 원본(source)과 같이 늘 기준 가격에 적용 (복사본이면 그 스토어 손님 가격 전→후도 작게).
     방법: 직접 입력 · n원 올리기/내리기 · n% 올리기/내리기 → 미리보기 → 확인 → 기준 가격 변경 (다른 스토어 따라감, 판매 중은 네이버 가격 바로) */
  priceEdit({ level, target, n, what, after }) {
    const isL = level === "listing";
    const unitTxt = "기준 가격";
    const sp = (x, k) => (isL && x[k] != null ? ` <span class="muted small" title="이 스토어 손님 가격 (스토어 가격 차이 ${x.pct >= 0 ? "+" : ""}${x.pct || 0}% 반영)">손님 ${num(x[k])}</span>` : "");
    let pv = null, rows = null;
    const params = (b) => {
      const mode = $("input[name=pe-mode]:checked", b).value;
      const o = { level, target, mode };
      if (mode === "set") {
        o.prices = {};
        $$("[data-pe-id]", b).forEach((x) => { if (String(x.value).trim() !== "" && +x.value !== +x.dataset.old) o.prices[x.dataset.peId] = +x.value; });
      } else { o.value = +$("#pe-val", b).value; o.dir = $("#pe-dir", b).value; }
      return o;
    };
    const renderPv = (b) => {
      const box = $("#pe-out", b);
      if (!pv) { box.innerHTML = ""; return; }
      box.innerHTML = `<div class="notice ${pv.ok ? "info" : "warn"}" style="margin-top:8px">바뀌는 ${isL ? "복사본" : "원본"} <b>${num(pv.ok)}</b>개${pv.skipped ? ` · 빠짐 ${num(pv.skipped)}개` : ""}${pv.big ? ` · <b class="c-warn">30% 넘게 바뀜 ${num(pv.big)}개</b>` : ""}
          ${pv.others ? `<br>기준 가격이 바뀌어 <b>다른 스토어 복사본 ${num(pv.others)}건도 같이</b> 바뀝니다.` : ""}${pv.live != null && pv.live ? ` 판매 중 ${num(pv.live)}건은 지우지 않고 네이버 가격만 바로 바꿉니다.` : ""}</div>
        ${pv.items.length ? `<div class="tbl-wrap" style="max-height:260px"><table class="tbl small"><thead><tr><th>${isL ? "복사본" : "원본"}</th><th class="r">${unitTxt}</th><th></th></tr></thead><tbody>
          ${pv.items.slice(0, 50).map((x) => `<tr><td>${isL ? `${esc(x.store)} · ` : ""}${esc((x.name || "").slice(0, 34))}</td>
            <td class="r nowrap">${num(x.old)}${x.new != null ? ` → <b>${num(x.new)}</b>` : ""}${x.big ? ' <span class="c-warn">!</span>' : ""}
              ${isL ? `<div class="muted small">손님 ${num(x.store_old)}${x.store_new != null ? ` → ${num(x.store_new)}` : ""}</div>` : ""}</td>
            <td class="small">${x.why ? `<span class="c-err">${esc(x.why)}</span>` : x.others ? `<span class="muted">다른 스토어 ${num(x.others)}건도</span>` : ""}</td></tr>`).join("")}
          ${pv.items.length > 50 ? `<tr><td colspan="3" class="muted">외 ${num(pv.items.length - 50)}개</td></tr>` : ""}</tbody></table></div>` : ""}`;
    };
    const run = async (b) => {
      try { pv = await this.api("/api/price/preview", { json: params(b) }); } catch (e) { pv = null; this.toast(e.message, true); }
      renderPv(b);
    };
    this.openModal({
      title: `가격 수정 · ${what || `${num(n)}개`}`, wide: true,
      body: (b) => {
        b.innerHTML = `<p class="small muted" style="margin:0 0 8px">${isL ? "고른 복사본의 원본 <b>기준 가격</b>을 바꿉니다 (입력·n원·n% 모두 기준 가격에). 스토어마다 손님 가격은 기준 가격 × (1 + 그 스토어 가격 차이 %)로 따라갑니다 — 아래 표에 이 스토어 손님 가격도 작게 보여 줍니다."
            : "고른 원본의 <b>기준 가격</b>을 바꿉니다."} 그 원본의 <b>모든 스토어 복사본이 같이</b> 바뀌고, 판매 중인 것은 지우지 않고 네이버 가격만 바로 바꿉니다. 100원 단위(올리기는 올림, 내리기는 내림).</p>
          ${isL ? '<p class="small muted" style="margin:-4px 0 8px">※ 복사본 화면 [일괄 수정(엑셀)]의 "새 손님 가격"은 그 스토어 손님 가격을 적는 칸입니다(여기와 다름 — 여기는 기준 가격).</p>' : ""}
          <div class="radio-cards">
            <label><input type="radio" name="pe-mode" value="won" checked><div><b>n원 올리기·내리기</b></div></label>
            <label><input type="radio" name="pe-mode" value="pct"><div><b>n% 올리기·내리기</b></div></label>
            <label><input type="radio" name="pe-mode" value="set"><div><b>직접 입력</b> <span class="muted small">(${num(n)}개${n > 300 ? " — 300개 넘으면 n원·n%만" : ""})</span></div></label>
          </div>
          <div class="cl-row" id="pe-bulk" style="margin-top:8px"><select id="pe-dir" class="sel"><option value="up">올리기</option><option value="down">내리기</option></select>
            <input id="pe-val" type="number" min="0" step="any" placeholder="예) 1000" style="width:140px"> <span id="pe-unit">원</span>
            <button class="btn sm" id="pe-go" type="button">미리보기</button></div>
          <div id="pe-set" hidden></div><div id="pe-out"></div>`;
        const sync = async () => {
          const mode = $("input[name=pe-mode]:checked", b).value;
          $("#pe-bulk", b).hidden = mode === "set";
          $("#pe-unit", b).textContent = mode === "pct" ? "%" : "원";
          $("#pe-set", b).hidden = mode !== "set";
          pv = null; renderPv(b);
          if (mode === "set" && !rows) {
            $("#pe-set", b).innerHTML = '<p class="muted small"><span class="spin"></span> 지금 가격 읽는 중…</p>';
            try {
              const r = await this.api("/api/price/preview", { json: { level, target, mode: "set" } });
              if (r.too_many) { $("#pe-set", b).innerHTML = `<p class="c-err small">고른 것이 ${num(r.too_many)}개라 직접 입력은 못 합니다 — n원·n%로 바꾸거나 엑셀 일괄 수정을 쓰세요.</p>`; return; }
              rows = r.rows;
              $("#pe-set", b).innerHTML = `<div class="tbl-wrap" style="max-height:300px;margin-top:8px"><table class="tbl small"><thead><tr><th>${isL ? "복사본" : "원본"}</th><th class="r">지금 ${unitTxt}</th><th class="r">새 ${unitTxt}</th></tr></thead><tbody>
                ${rows.map((x) => `<tr><td>${isL ? `${esc(x.store)} · ` : ""}${esc((x.name || "").slice(0, 40))}</td><td class="r">${num(x.old)}${sp(x, "store_old")}</td>
                  <td class="r"><input type="number" min="0" step="100" data-pe-id="${x.id}" data-old="${x.old}" value="${x.old}" style="width:110px"></td></tr>`).join("")}</tbody></table></div>
                <button class="btn sm" id="pe-go2" type="button" style="margin-top:6px">미리보기</button>`;
              $("#pe-go2", b).addEventListener("click", () => run(b));
            } catch (e) { $("#pe-set", b).innerHTML = `<p class="c-err small">${esc(e.message)}</p>`; }
          }
        };
        $$("input[name=pe-mode]", b).forEach((x) => x.addEventListener("change", sync));
        $("#pe-go", b).addEventListener("click", () => run(b));
        $("#pe-val", b).addEventListener("keydown", (e) => { if (e.key === "Enter") run(b); });
      },
      buttons: [{ label: "취소" }, { label: "가격 바꾸기", primary: true,
        get confirm() { return pv ? `${isL ? "복사본" : "원본"} ${num(pv.ok)}개의 가격을 바꿉니다${pv.others ? ` — 다른 스토어 복사본 ${num(pv.others)}건도 같이` : ""}. 판매 중인 것은 네이버 가격만 바로 바꿉니다.${pv.big ? ` (30% 넘게 바뀌는 것 ${num(pv.big)}개)` : ""}` : ""; },
        validate: () => (!pv ? "먼저 [미리보기]로 확인하세요." : !pv.ok ? "바뀌는 것이 없습니다." : ""),
        onClick: async (b) => {
          const r = await this.api("/api/price/apply", { json: params(b) });
          this.toast(`가격 수정: 원본 ${num(r.sources)}개 기준 가격 바꿈` + (r.live ? ` · 판매 중 ${num(r.live)}건 네이버 가격 ${r.queued ? "바꾸기 — 다른 반영이 끝나는 대로 이어서" : "바꾸는 중"}` : "") + (r.skipped ? ` · 빠짐 ${num(r.skipped)}개` : ""));
          if (r.task) { this.taskSeen[r.task] = "running"; this.refreshState(); }
          if (after) after(r);
        } }],
    });
  },

  /* 브라우저 기본 확인창 대신: 무엇이 되는지 창으로 보여 주고 2차 확인 → true / false */
  yes(title, text, { label = "확인", danger = false } = {}) {
    return this.ask({ title, body: esc(String(text)).replace(/\n/g, "<br>"), label, danger, run: () => true });
  },
  /* 버튼 하나로 바로 실행하던 위험·비용 동작: 무엇이 어떻게 되는지 창으로 보여 주고 2차 확인을 거쳐 실행 */
  ask({ title, body, label = "실행", danger = false, confirm = "", run }) {
    return new Promise((resolve) => {
      let done = false;
      this.openModal({
        title, body: typeof body === "string" ? `<div class="notice ${danger ? "warn" : ""}">${body}</div>` : body,
        onClose: () => { if (!done) { done = true; resolve(false); } },
        buttons: [{ label: "취소" }, { label, primary: !danger, danger, confirm, onClick: async (b) => {
          const r = await run(b);
          if (r === false) return false;
          done = true; resolve(true);
        } }],
      });
    });
  },

  /* 2차 확인 화면 (같은 창 안에서) — 짧게: 【버튼】 실행할까요? + 무엇이 바뀌는지(x.confirm) + 고른 설정 몇 개.
     x.confirm이 없을 때만 창 설명 첫 문장 하나. [← 돌아가기] / [확인 — 실행] */
  _confirmStep(title, x, b) {
    const txt = (el) => (el?.innerText || "").replace(/\s+/g, " ").trim();
    const cf = typeof x.confirm === "function" ? esc(x.confirm() || "") : x.confirm;   // 함수면 그때 글자(창 안 안내 등)를 그대로
    let intro = "";
    if (!cf) {
      const el = [...b.querySelectorAll(".notice, p, li")].find((e) => !e.closest("table, [data-noconfirm], details") && e.offsetParent !== null
        && !e.querySelector("button, input[type=file]") && txt(e));
      const t = txt(el).split(/(?<=[.。!?])\s|(?<=다\.)\s/)[0] || "";
      intro = t.length > 100 ? t.slice(0, 100) + "…" : t;
    }
    const picks = [];
    if (!x.noPicks) b.querySelectorAll("input, select, textarea").forEach((el) => {
      if (el.offsetParent === null || el.type === "hidden" || el.type === "file" || el.closest("[data-noconfirm]")) return;
      const lab = el.closest("label");
      let own = lab ? txt(lab).replace(el.tagName === "SELECT" ? txt(el) : "", "").trim() : (el.placeholder || el.name || "");
      if (!own) return;   // 이름 없는 칸(표 안의 입력 등)은 빼기 — 창이 confirm에 요약을 넣음
      own = own.replace(/\s*\(.*$/, "").slice(0, 40);   // 괄호 설명은 떼고 짧게
      if (el.type === "checkbox") picks.push(el.checked ? `✔ ${own}` : `✘ ${own}`);
      else if (el.type === "radio") { if (el.checked) picks.push(`✔ ${own}`); }
      else if (el.tagName === "SELECT") { const o = el.selectedOptions?.[0]; if (o && o.value !== "") picks.push(`${own}: ${o.textContent.trim().slice(0, 30)}`); }
      else if (el.type === "password" || /secret|password|key/i.test(el.id || el.name || "")) { if (String(el.value || "").trim()) picks.push(`${own}: ●●●`); }
      else if (String(el.value || "").trim()) picks.push(`${own}: ${String(el.value).trim().slice(0, 40)}`);
    });
    const box = document.createElement("div");
    box.id = "m-confirm";
    box.innerHTML = `<div class="m-confirm-body">
        <div class="notice warn"><b>【${esc(x.label)}】 실행할까요?</b> <span class="muted small">${esc(title)}</span></div>
        ${cf ? `<p>${cf}</p>` : intro ? `<p class="small">${esc(intro)}</p>` : ""}
        ${picks.length ? `<div class="m-picks">${picks.slice(0, 8).map((t) => `<span class="pchip">${esc(t)}</span>`).join("")}${picks.length > 8 ? `<span class="muted small">외 ${picks.length - 8}개</span>` : ""}</div>` : ""}</div>
      <div class="m-confirm-foot"><button class="btn" data-back>← 돌아가기</button><button class="btn ${x.danger ? "danger" : "primary"}" data-go>확인 — 실행 (${esc(x.label)})</button></div>`;
    $("#m-body").hidden = true;
    $("#m-foot").hidden = true;
    $("#modal").appendChild(box);
    $("[data-back]", box).addEventListener("click", () => this._endConfirmStep());
    $("[data-go]", box).addEventListener("click", async (ev) => {
      ev.target.disabled = true;
      let res;
      try { res = await x.onClick(b); }
      catch (e) { this.toast(e.message || String(e), true); res = false; }
      finally { ev.target.disabled = false; }
      if (res !== false) this.closeModal(); else this._endConfirmStep();
    });
  },
  _endConfirmStep() {
    const c = $("#m-confirm");
    if (c) c.parentNode.removeChild(c);
    if ($("#m-body")) $("#m-body").hidden = false;
    if ($("#m-foot")) $("#m-foot").hidden = false;
  },

  /* 상품명 만들기 전: 업스타 기준상품명에 상표 단어가 있으면 어떤 단어인지 보여 주고 처리 방식을 고르게 함.
     → "" (상표 단어 없음) / "drop" · "allow" · "skip" / null (취소) */
  async markCheck(target) {
    let r;
    try { r = await this.api("/api/names/mark_check", { json: target }); } catch (e) { this.toast(e.message, true); return null; }
    if (!r.sources && !r.kw_sources) return "";
    const tbl = (ws) => `<div class="tbl-wrap" style="max-height:200px"><table class="grid small"><thead><tr><th>상표 단어</th><th>구분</th><th class="w-num">원본</th><th>예시</th></tr></thead>
            <tbody>${ws.map((w) => `<tr><td><b>${esc(w.word)}</b></td><td>${esc(w.verdict)}</td><td class="num">${num(w.n)}</td>
              <td class="muted">${w.examples.map((x) => `#${x.id} ${esc(x.name.slice(0, 40))}`).join("<br>")}</td></tr>`).join("")}</tbody></table></div>`;
    return new Promise((resolve) => {
      let done = false;
      const end = (v) => { if (!done) { done = true; resolve(v); } };
      this.openModal({
        title: `상표 단어가 들어 있는 원본 ${num(Math.max(r.sources, r.kw_sources))}개`,
        onClose: () => end(null),
        body: `<div class="form">
          ${r.sources ? `<p class="small"><b>업스타 기준상품명</b>에 상표(키프리스 확인) 단어가 있습니다 — 원본 ${num(r.sources)}개. 그대로 두면 이 원본은 상품명을 만들 수 없습니다.</p>${tbl(r.words)}` : ""}
          ${r.kw_sources ? `<p class="small" style="margin-top:8px"><b>AI 키워드</b>에 상표 단어가 있습니다 — 원본 ${num(r.kw_sources)}개. '빼고 만들기'면 그 단어 없이 만듭니다.</p>${tbl(r.kw_words)}` : ""}
          <div class="radio-cards" style="margin-top:8px">
            <label><input type="radio" name="mk" value="drop" checked><div><b>상표 단어 빼고 만들기</b><span class="muted small">그 단어를 빼고 다음 원본 단어로 채워 만듭니다 (추천)</span></div></label>
            <label><input type="radio" name="mk" value="allow"><div><b>상표 단어 무시하고 그대로 넣어 만들기</b><span class="muted small">위 표의 상표 단어는 그대로 씁니다 (표에 없는 다른 상표 단어는 계속 막음)</span></div></label>
            <label><input type="radio" name="mk" value="skip"><div><b>이 원본들은 건너뛰기</b><span class="muted small">상품명을 만들지 않고 '상품명 변경 필요'로 둡니다</span></div></label>
          </div></div>`,
        buttons: [{ label: "취소" }, { label: "이대로 진행", primary: true, noConfirm: true, onClick: (b) => { end($("input[name=mk]:checked", b).value); } }],
      });
    });
  },
  /* 원본 화면 AI 키워드 받기: 상표 단어 확인 → 비용 안내 */
  async ctxStart(target, after) {
    const mm = await this.markCheck(target);
    if (mm === null) { if (after) after(false); return; }
    return this.ctxConfirm(mm ? { ...target, mark_mode: mm } : target, after);
  },

  // ── 맥락 키워드: 실행 전 비용 안내 → 일괄(기본) / 즉시

  async ctxConfirm(target, after) {
    let est;
    try { est = await this.api("/api/ctx/estimate", { json: target }); } catch (e) { return this.toast(e.message, true); }
    if (!est.sources) {
      if (est.old && !target.refresh) {   // 예전 지시로 받은 것만 있음 → 자동으로는 안 받고 물어봄
        if (await App.yes("AI 키워드 다시 받기", `고른 원본은 모두 키워드가 있습니다. 그중 ${num(est.old)}개는 예전 지시로 받은 키워드입니다.\n새 지시로 다시 받을까요? (다음 화면에 비용 안내가 나오고, 거기서 시작을 눌러야 받습니다)`, { label: "다시 받기" }))
          return this.ctxConfirm({ ...target, refresh: true }, after);
        if (after) after(false);
        return;
      }
      if (est.have && !target.again) {   // 이미 받은 원본뿐 → 새로 받을지 물어봄 (비용 듦)
        if (await App.yes("AI 키워드 새로 받기", `고른 원본 ${num(est.have)}개는 이미 AI 키워드가 있습니다.\n새로 받을까요? 받으면 안 쓴 ai상품명은 지우고 새 키워드로 다시 만듭니다 (이미 붙은·올라간 상품명은 그대로). 다음 화면에 비용 안내가 나오고, 거기서 시작을 눌러야 받습니다.`, { label: "새로 받기" }))
          return this.ctxConfirm({ ...target, again: true }, after);
        if (after) after(false);
        return;
      }
      this.toast(`고른 원본 ${num(est.selected)}개 모두 키워드가 있거나 후보상품명 칸이 다 찼습니다 · 요청 0건 (AI를 부르지 않음)`);
      if (after) after(false);
      return;
    }
    const s = this.state.settings;
    const [b, i] = await Promise.all([this.api("/api/ctx/estimate", { json: { ...target, mode: "batch" } }),
      this.api("/api/ctx/estimate", { json: { ...target, mode: "instant" } })]);
    const inst = (s.ctx_mode || "instant") === "instant";   // 기본 방식은 설정 → AI 키워드 → 처리 방식
    const line = (e, label) => `${label} 약 <b>${num(e.krw)}원</b> <span class="muted small">(캐시를 다 놓치면 최대 약 ${num(e.krw_max)}원 · 1천 개면 약 ${num(e.per_1k_krw)}원 · 1만 개면 약 ${num(e.per_10k_krw)}원)</span>`;
    this.openModal({
      title: "AI 키워드 받기 · 비용 안내",
      body: `<div class="form">
        <dl class="kv">
          <dt>대상 원본</dt><dd><b>${num(est.sources)}개</b> <span class="muted small">(고른 ${num(est.selected)}개 중 이미 키워드가 있는 ${num(est.have)}개${est.full ? ` · 후보상품명 칸이 다 찬 ${num(est.full)}개` : ""} 제외${target.refresh ? " · 예전 지시로 받은 것 포함" : ""}${target.again ? " · 이미 받은 원본도 새로 받음" : ""})</span>
            ${est.have && !target.again ? `<br><span class="small"><a href="#" id="cm-again">이미 키워드가 있는 ${num(est.have)}개도 새로 받기</a> (비용 듦)</span>` : ""}
            ${est.old ? `<br><span class="small">예전 지시로 받은 원본 <b>${num(est.old)}개</b>는 다시 받지 않습니다. <a href="#" id="cm-refresh">이것도 새 지시로 함께 다시 받기</a></span>` : ""}</dd>
          <dt>요청 수</dt><dd>${num(est.requests)}건 <span class="muted small">(요청 1건에 원본 ${num(s.ctx_per_request)}개)</span></dd>
          <dt>예상 토큰</dt><dd>입력 ${num(est.in_tok)} · 출력 ${num(est.out_tok)}</dd>
          <dt>예상 비용</dt><dd>${line(b, "일괄")}<br>${line(i, "즉시")}<br><span class="muted small">${esc(est.model)} · 환율 ${num(est.rate)}원 · 지시문 약 ${num(est.sys_tok)}토큰(처음 한 번 기억, 이후 0.1배) + 원본당 입력 약 45 · 출력 약 130토큰 기준 어림값</span></dd>
        </dl>
        ${est.has_key ? "" : `<p class="c-err small">설정 → AI 상품명에 Anthropic API 키를 먼저 넣어야 합니다.</p>`}
        ${est.pending ? `<p class="muted small">지금 일괄 처리 중인 원본 ${num(est.pending)}개는 다시 보내지 않습니다.</p>` : ""}
        <div class="radio-cards">
          <label><input type="radio" name="cm" value="batch" ${!inst ? "checked" : ""}><div><b>일괄 처리 (50% 할인)</b>
            <span class="muted small">결과가 오기까지 몇 분~몇 시간. 프로그램을 꺼도 다시 켜면 이어서 확인합니다. 결과가 오면 빈 후보상품명 칸 수만큼 ai상품명을 만들고(수집 상품 A·B, 완성 상품명이 있는 원본은 A만) 상품명 없는 복사본에 바로 배정합니다.</span></div></label>
          <label><input type="radio" name="cm" value="instant" ${inst ? "checked" : ""}><div><b>즉시</b>
            <span class="muted small">1~2분 안에 받습니다. 첫 요청 1개로 지시문을 캐시에 기억시킨 뒤 나머지를 한꺼번에 보냅니다 (요금은 일괄의 약 2배 — 원본 ${num(est.sources)}개면 차이 약 ${num(Math.max(0, i.krw - b.krw))}원).</span></div></label>
        </div>
        <p class="muted small">처음 골라져 있는 방식은 <a href="#settings">설정 → 상품명 → AI 키워드 → 처리 방식</a>에서 바꿉니다. 끝나면 실제 비용(응답의 사용량 기준)을 실행 기록에 남깁니다.</p></div>`,
      buttons: [{ label: "취소", onClick: () => { if (after) after(false); } }, { label: "키워드 받기 시작", primary: true, onClick: async (m) => {
        const mode = $("input[name=cm]:checked", m).value;
        try {
          if (mode === "instant") {
            const t = await this.startTask(this.api("/api/ctx/start", { json: { ...target, mode } }));
            if (after) after(!!t, mode);
            return !!t;
          }
          const r = await this.api("/api/ctx/start", { json: { ...target, mode } });
          this.toast(r.started ? `일괄 처리를 보냈습니다: 원본 ${num(r.sources)}개 · 요청 ${num(r.requests)}건 (예상 약 ${num(r.est_krw)}원). 오른쪽 아래에서 진행을 볼 수 있고, 끝나면 상품명이 자동으로 붙습니다.` : r.message);
          this.refreshState();
          if (after) after(true, mode);
          return true;
        } catch (e) { this.toast(e.message, true); return false; }
      } }],
    });
    $("#cm-refresh")?.addEventListener("click", (e) => { e.preventDefault(); this.closeModal(); this.ctxConfirm({ ...target, refresh: true }, after); });
    $("#cm-again")?.addEventListener("click", (e) => { e.preventDefault(); this.closeModal(); this.ctxConfirm({ ...target, again: true }, after); });
  },

  // ── 쪽 넘기기

  /* 쪽을 넘긴 뒤: 화면 맨 위가 아니라 그 목록 머리(위 고르기 막대·표 시작)가 보이게 — 이미 화면 위쪽에 보이면 그대로 */
  toListHead(el) {
    if (!el || !el.isConnected) return;
    const lb = el.closest(".listbar");
    const page = el.closest(".page") || document.body;
    const bar = lb || page.querySelector(".listbar");
    const head = lb ? lb.nextElementSibling : (bar && bar.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING ? bar.nextElementSibling : el.closest(".table-card, .card, section"));
    if (!head) return;
    const hh = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--head-h")) || 62;
    const off = hh + (bar ? bar.offsetHeight : 0) + 8;
    const top = head.getBoundingClientRect().top;
    if (top >= off - 2 && top <= innerHeight * 0.6) return;   // 목록 머리가 이미 보임
    window.scrollTo({ top: Math.max(0, top + scrollY - off), behavior: "auto" });
  },

  pager(el, { page, size, total, onPage: go0 }) {
    const onPage = (p) => { go0(p); this.toListHead(el); };
    const pages = Math.max(1, Math.ceil(total / size));
    if (total <= size) { el.innerHTML = total ? `<span class="muted small">${num(total)}개</span>` : ""; return; }
    el.innerHTML = `<button data-p="${page - 1}" ${page <= 0 ? "disabled" : ""}>‹ 이전</button>
      <span class="muted small">${num(page * size + 1)}–${num(Math.min(total, (page + 1) * size))} / ${num(total)}</span>
      <button data-p="${page + 1}" ${page >= pages - 1 ? "disabled" : ""}>다음 ›</button>
      <input type="number" min="1" max="${pages}" value="${page + 1}" aria-label="쪽"> <span class="muted small">/ ${num(pages)}쪽</span>`;
    $$("button", el).forEach((b) => b.addEventListener("click", () => onPage(+b.dataset.p)));
    $("input", el).addEventListener("change", (e) => onPage(Math.min(pages, Math.max(1, +e.target.value)) - 1));
  },

  /* 네이버 카테고리 직접 정하기 (인증 때문에 안 올라가는 카테고리 등). target: /api/sources/category에 보낼 대상
     ({ids: [원본 번호]} 또는 {listing_filter: 복사본 조건}). 저장하면 그 원본(들)에 적용 → 그 원본의 모든 복사본이 다음 등록부터 이 카테고리 */
  /* save(카테고리)를 주면 원본 대신 그것으로 저장 (상세 정리), note는 설명 글, suggest는 처음에 보여 줄 후보 */
  pickCategory({ target, current = "", excel = "", what = "", after, save, note, suggest = [] }) {
    let chosen = "";
    const saveIt = save ? async (c) => { try { await save(c); if (after) after(); return true; } catch (e) { this.toast(e.message, true); return false; } }
      : (c) => this._saveCategory(target, c, after);
    this.openModal({
      title: "카테고리 바꾸기", wide: true,
      body: `<div class="form">
        <p class="small" style="margin:0">${what ? esc(what) + " · " : ""}${note || "고른 카테고리는 <b>원본에 저장</b>되어, 그 원본으로 만든 <b>모든 스토어 복사본</b>이 다음에 올릴 때(실패 다시 올리기 포함) 이 카테고리로 올라갑니다. 엑셀을 다시 불러와도 남습니다."}</p>
        ${current ? `<p class="small" style="margin:0">지금: <b>${esc(current)}</b>${excel && excel !== current ? ` <span class="muted">(엑셀: ${esc(excel)})</span>` : ""}</p>` : ""}
        <label class="field">네이버 카테고리 찾기 <span class="muted">(띄어 쓴 단어가 모두 들어간 것)</span>
          <input id="pc-q" placeholder="예) 미용 의자" autofocus></label>
        <div id="pc-hits" class="pc-hits">${suggest.length ? `<span class="muted small">추천</span>` + suggest.map((h) => `<button type="button" class="cm-hit" data-cat="${esc(h)}">${esc(h)}</button>`).join("") : ""}</div>
        <p class="small" id="pc-chosen">고른 카테고리: <span class="muted">없음</span></p></div>`,
      buttons: [
        { label: "취소" },
        ...(!save && excel && excel !== current ? [{ label: "엑셀 카테고리로 되돌리기", onClick: async () => this._saveCategory(target, "", after) }] : []),
        { label: "이 카테고리로 저장", primary: true, validate: () => (chosen ? "" : "목록에서 카테고리를 골라 주세요."), onClick: async () => {
          return saveIt(chosen);
        } },
      ],
    });
    let timer;
    $("#pc-q").addEventListener("input", (e) => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const q = e.target.value.trim();
        const hits = q ? await this.api(`/api/categories/search?q=${encodeURIComponent(q)}`) : [];
        $("#pc-hits").innerHTML = hits.map((h) => `<button type="button" class="cm-hit" data-cat="${esc(h)}">${esc(h)}</button>`).join("")
          || (q ? '<span class="muted small">없음 — 다른 단어로 찾아 보세요 (카테고리 목록이 오래됐으면 원본 상품 → 카테고리 맞추기에서 다시 받기)</span>' : "");
      }, 250);
    });
    $("#pc-hits").addEventListener("click", (e) => {
      const h = e.target.closest("[data-cat]");
      if (!h) return;
      chosen = h.dataset.cat;
      $$("#pc-hits .cm-hit").forEach((x) => x.classList.toggle("on", x === h));
      $("#pc-chosen").innerHTML = `고른 카테고리: <b>${esc(chosen)}</b>`;
    });
  },
  async _saveCategory(target, category, after) {
    try {
      const r = await this.api("/api/sources/category", { json: { ...target, set_category: category } });
      this.toast(category ? `원본 ${num(r.count)}개의 카테고리를 '${category}'(으)로 정했습니다. 실패한 복사본은 시작에서 '실패'를 골라 다시 올리세요.`
        : `원본 ${num(r.count)}개를 엑셀 카테고리로 되돌렸습니다.`);
      if (after) after(r);
      return true;
    } catch (e) { this.toast(e.message, true); return false; }
  },

  /* 검수 완료로 표시 / 풀기. target: 원본 조건·{ids}, 또는 {listing_filter} */
  /* 이미 들어온 원본의 상세 정리: 고른 원본(복사본이면 그 원본)을 상세 정리 새 묶음으로 → 상세만 정리해 [원본에 반영] */
  async sendToClean(target, what) {
    if (!await this.yes("상세 정리로 보내기", `${what}을(를) 상세 정리로 보냅니다.\n상세 정리에서 공통 이미지(다른 스토어 배너)·전화번호·상세를 정리한 뒤 [원본에 반영]을 누르면 원본 상세만 바뀌고, 판매 중 복사본은 네이버 상세만 바꿉니다(지우지 않음 — 상품번호·리뷰 그대로). 상품명·가격·옵션은 그대로입니다.`, { label: "보내기" })) return;
    await new Promise((r) => setTimeout(r, 0));   // 확인 창이 다 닫힌 뒤에 진행 창을 엶
    this.openModal({ title: "상세 정리로 보내기", body: '<p><span class="spin"></span> 고른 원본을 모으는 중…</p>', buttons: [{ label: "닫기" }] });
    let r;
    try { r = await this.api("/api/clean/from_sources", { json: target }); } catch (e) {
      this.openModal({ title: "상세 정리로 보내기", body: `<div class="notice warn"><b>보내지 못했습니다</b> — ${esc(e.message)}</div>`, buttons: [{ label: "닫기" }] });
      return;
    }
    this.taskModal(r.task, {
      title: `상세 정리로 보내기 · 원본 ${num(r.total)}개`,
      doneText: (t) => `원본 ${num(t.result.total)}개를 상세 정리 묶음 #${t.result.batch_id}로 보냈습니다`
        + (t.result.rule_imgs ? ` · 기억한 공통 이미지 ${num(t.result.rule_imgs)}장은 미리 뺌` : "") + this.ruleHitsTxt(t.result)
        + (t.result.moved ? ` · 다른 진행 중 묶음에 있던 ${num(t.result.moved)}개는 이 묶음으로 옮김` : ""),
      go: (t) => this.goClean(t.result.batch_id), goLabel: "상세 정리 화면으로 가기",
    });
  },

  async eyeSet(target, done, what, after) {
    if (!done && !await App.yes("검수 완료 풀기", `${what}의 검수 완료를 풀까요? 풀면 새로 올리지 않습니다 (최신화·내리기는 그대로).`, { label: "풀기", danger: true })) return;
    try {
      const r = await this.api("/api/eye/set", { json: { ...target, done } });
      this.toast(done ? `원본 ${num(r.target)}개 중 ${num(r.count)}개를 검수 완료로 표시했습니다` : `원본 ${num(r.count)}개의 검수 완료를 풀었습니다`);
      if (after) after(r);
    } catch (e) { this.toast(e.message, true); }
  },

  /* 한 번 더 묻는 창: 확인 버튼(빨강)을 눌러야 true */
  /* 생활화학 판정 바꾸기 (검수 뒤 사람이): target = {ids} 또는 원본 거르기 조건 */
  chemSet(target, what, after) {
    const pick = async (kind, label) => {
      try {
        const r = await this.api("/api/chem/set", { json: { ...target, kind } });
        this.toast(`${num(r.count)}개를 '${label}'(으)로 정했습니다` + (kind === "tool" ? " · 이 원본의 생활화학 실패 복사본은 다시 등록 대기로" : ""));
        if (after) after();
        return true;
      } catch (e) { this.toast(e.message, true); return false; }
    };
    this.openModal({
      title: "생활화학 판정 바꾸기",
      body: `<div class="form"><p class="small" style="margin:0">${esc(what || "")} — 상품을 직접 확인한 뒤 정해 주세요.</p>
        <ul class="small" style="margin:0;padding-left:18px">
          <li><b>물건</b>: 화학제품이 들어 있지 않은 도구·용기·기계 → 카테고리 그대로, <b>'생활화학 인증 대상 아님'</b>으로 올림 (판매자 책임)</li>
          <li><b>화학제품</b>: 세제·방향제·살충제·코팅제·접착제·양초 등 → 보류 (신고번호 없이 올리지 않음)</li>
          <li><b>애매</b>: 아직 못 정함 → 보류</li></ul>
        <p class="small muted" style="margin:0">화학제품을 다른 카테고리로 옮겨 올리면 네이버 카테고리 회피 제재·화학제품안전법 위반 위험이 있습니다.</p></div>`,
      buttons: [{ label: "취소" }, { label: "판정 지우기", onClick: () => pick("", "판정 없음") },
        { label: "애매", onClick: () => pick("unclear", "애매") }, { label: "화학제품 (보류)", onClick: () => pick("chemical", "화학제품") },
        { label: "물건 (인증 대상 아님)", primary: true, onClick: () => pick("tool", "물건") }],
    });
  },

  /* 원본·복사본 모두 삭제: 안 올라간 것은 바로 휴지통, 판매 중인 복사본은 네이버에서 내린 뒤 원본도 (판매 이력·잠금은 남김) */
  async chemDelete(target, after, { now = true } = {}) {
    let pv;
    try { pv = await this.api("/api/chem/delete_preview", { json: target }); } catch (e) { return this.toast(e.message, true); }
    if (!pv.sources) return this.toast("고른 원본이 없습니다.", true);
    const ok = await this.confirmDanger({
      title: "원본·복사본 모두 삭제",
      body: `<p>원본 <b>${num(pv.sources)}개</b>와 그 원본의 <b>모든 스토어 복사본</b>을 지웁니다.</p><ul>
        <li>네이버에 안 올라간 원본 <b>${num(pv.now)}개</b> → 바로 휴지통</li>
        <li>판매 중인 복사본 <b>${num(pv.drop_listings)}건</b>(원본 ${num(pv.drop_sources)}개) → <b>${now ? "네이버에서 바로 내린 뒤" : "'이 쪽 완료·다음'(또는 닫기) 때 네이버에서 내린 뒤"}</b> 원본도 휴지통</li>
        ${pv.kept_sold ? `<li>판매 이력·잠금이 있는 원본 <b>${num(pv.kept_sold)}개</b> → 원본과 잠긴 복사본은 남기고, 잠기지 않은 복사본만 내리거나 휴지통으로</li>` : ""}</ul>
        <p class="small muted">휴지통에서 되살릴 수 있지만, 네이버에서 내린 상품은 다시 올려야 합니다.</p>
        <label class="check del-keep"><input type="checkbox" id="del-keep"><span><b>네이버 상품은 그대로 두고 이 프로그램에서만 빼기</b>
          <span class="muted small" style="display:block">판매 중인 복사본도 네이버에서 내리지 않고, 이 프로그램에서만 휴지통으로 (잘못 가져온 상품을 빼고 다시 가져올 때 등)</span></span></label>`,
      ok: "모두 삭제합니다",
    });
    const keep = $("#del-keep")?.checked;
    if (!ok) return null;
    if (keep) return this._forget({ ...target }, after);
    return this._deleteEverywhere(target, after, now);
  },
  /* 이 프로그램에서만 빼기 (원본·복사본 모두 휴지통, 네이버 상품은 그대로 — 내리지 않음) */
  async _forget(body, after) {
    try {
      const r = await this.api("/api/sources/delete", { json: { ...body, keep_naver: true } });
      this.toast(`원본 ${num(r.moved)}개(복사본 함께)를 이 프로그램에서만 뺐습니다 — 네이버 상품은 그대로` + (r.skipped_live ? ` · 지금 처리 중이라 남긴 원본 ${num(r.skipped_live)}개` : ""));
      this.refreshState();
      if (after) after(r);
      return r;
    } catch (e) { this.toast(e.message, true); return null; }
  },
  async _deleteEverywhere(target, after, now = true) {
    try {
      const r = await this.api("/api/chem/delete", { json: { ...target, now } });
      this.toast(`원본 ${num(r.trashed)}개 휴지통으로` + (r.dropping ? (r.queued ? ` · 판매 중 ${num(r.dropping)}건은 내리기 대기 (지금 등록이 도는 중 — 끝난 뒤 시작에서 '내리기')`
        : !now ? ` · 판매 중 ${num(r.dropping)}건은 '이 쪽 완료·다음'(또는 닫기) 때 네이버에서 내림 — 그 전엔 되돌리기로 원래대로`
        : ` · 판매 중 ${num(r.dropping)}건 내리는 중 (다 내리면 원본도 휴지통으로)`) : "")
        + (r.kept_sold ? ` · 판매 이력·잠금이 있는 원본 ${num(r.kept_sold)}개는 잠긴 복사본과 원본만 남김` : "") + (r.busy ? ` · 지금 처리 중인 복사본 ${num(r.busy)}건은 끝난 뒤 이어서 내리기` : "")
        + (r.error ? ` · ${r.error}` : ""), !!r.error);
      if (r.started) this.renderSideRun?.();
      this.refreshState();
      if (after) after(r);
      return r;
    } catch (e) { this.toast(e.message, true); return null; }
  },

  /* 복사본 삭제 (복사본 화면·눈검수): 기본은 '원본까지 같이' — 원본과 그 원본의 모든 스토어 복사본 (판매 중인 것은 내린 뒤).
     끄면 고른 복사본만 휴지통 (올라가 있는 것은 빼고). target: 복사본 거르기 조건 또는 {ids} */
  async deleteCopies(target, after, what = "", { now = true } = {}) {
    let pe, pc;
    try {
      [pe, pc] = await Promise.all([this.api("/api/chem/delete_preview", { json: { listing_filter: target } }),
        this.api("/api/listings/delete_preview", { json: target })]);
    } catch (e) { return this.toast(e.message, true); }
    if (!pc.copies) return this.toast("고른 복사본이 없습니다.", true);
    const wait = this.run?.running;
    const p = this.confirmDanger({
      title: `${what || `복사본 ${num(pc.copies)}건`} 삭제`,
      body: `<label class="check del-src"><input type="checkbox" id="del-all" checked><span><b>원본까지 같이 삭제</b> <span class="muted small">(기본)</span>
          <span class="muted small" style="display:block">원본 ${num(pe.sources)}개와 그 원본의 <b>모든 스토어 복사본</b>을 지웁니다.</span></span></label>
        <div id="del-all-on"><ul>
          <li>네이버에 안 올라간 원본 <b>${num(pe.now)}개</b> → 바로 휴지통 (복사본·상품명 후보·AI 키워드 함께)</li>
          ${pe.drop_listings ? `<li>판매 중인 복사본 <b>${num(pe.drop_listings)}건</b>(원본 ${num(pe.drop_sources)}개, 다른 스토어 포함) → <b>${now ? "네이버에서 바로 내린 뒤" : "'이 쪽 완료·다음'(또는 닫기) 때 네이버에서 내린 뒤"}</b> 원본도 휴지통</li>` : ""}
          ${pe.kept_sold ? `<li>판매 이력·잠금이 있는 원본 <b>${num(pe.kept_sold)}개</b> → 원본과 잠긴 복사본은 남기고, 잠기지 않은 복사본만 내리거나 휴지통으로</li>` : ""}</ul>
          ${wait && pe.drop_listings && now ? '<p class="small muted">지금 등록이 도는 중이면 내리기는 그 스토어 차례에 함께 붙어 처리됩니다.</p>' : ""}
          <p class="small muted">휴지통에서 되살릴 수 있지만, 네이버에서 내린 상품은 다시 올려야 합니다.</p></div>
        <div id="del-all-off" hidden><p>고른 복사본 <b>${num(pc.copies)}건</b>만 휴지통으로 옮깁니다. 붙어 있던 상품명은 원본의 안 쓴 후보로 돌아가고 원본은 남습니다.</p>
          <p class="small muted">네이버에 올라가 있거나 처리 중인 복사본은 지우지 않습니다(먼저 '내리기') — 아래를 켜면 판매 중인 것도 이 프로그램에서만 뺍니다.</p></div>
        <label class="check del-keep"><input type="checkbox" id="del-keep"><span><b>네이버 상품은 그대로 두고 이 프로그램에서만 빼기</b>
          <span class="muted small" style="display:block">판매 중인 복사본도 네이버에서 내리지 않고, 이 프로그램에서만 휴지통으로 (잘못 가져온 상품을 빼고 다시 가져올 때 등)</span></span></label>`,
      ok: "삭제합니다",
    });
    const cb = $("#del-all"), kb = $("#del-keep");
    cb.addEventListener("change", () => { $("#del-all-on").hidden = !cb.checked; $("#del-all-off").hidden = cb.checked; });
    if (!(await p)) return null;
    if (kb.checked && cb.checked) return this._forget({ listing_filter: target }, after);
    if (cb.checked) return this._deleteEverywhere({ listing_filter: target }, after, now);
    try {
      const r = await this.api("/api/listings/delete", { json: { ...target, with_source: false, keep_naver: kb.checked } });
      this.toast(`복사본 ${num(r.moved)}건을 휴지통으로 옮겼습니다` + (r.skipped_live ? ` · 네이버에 올라가 있거나 처리 중이라 뺀 ${num(r.skipped_live)}건` : ""));
      this.refreshState();
      if (after) after(r);
      return r;
    } catch (e) { this.toast(e.message, true); return null; }
  },

  confirmDanger({ title, body, ok = "삭제합니다" }) {
    return new Promise((resolve) => {
      let done = false;
      const end = (v) => { if (!done) { done = true; resolve(v); } };
      this.openModal({
        title, body: `<div class="form">${body}</div>`,
        buttons: [{ label: "취소", noConfirm: true, onClick: () => { end(false); } }, { label: ok, danger: true, primary: true, onClick: () => { end(true); } }],
      });
      const obs = new MutationObserver(() => { if ($("#modal-bg").hidden) { obs.disconnect(); end(false); } });
      obs.observe($("#modal-bg"), { attributes: true, attributeFilter: ["hidden"] });
    });
  },

  // ── 대량 목록: 위에 붙는 막대 (선택 상태 + 할 일 버튼 + 쪽 넘기기)
  //   o: { count, selAll, total, unit, pageChecked, actions: [{ id, label, primary, danger, title, always }],
  //        page, size, onPageCheck(bool), onAll(), onClear(), onAction(id), onPage(p), onSize(n) }

  listBar(el, o) {
    const unit = o.unit || "개";
    const n = o.count || 0;
    // 버튼 묶음: "|" 또는 "|이름"으로 나눔 → 묶음마다 옅은 칸(이름이 있으면 작게), 위험 버튼은 빨강 외곽
    const groups = [{ name: "", items: [] }];
    (o.actions || []).forEach((x) => {
      if (typeof x === "string" && x.startsWith("|")) groups.push({ name: x.slice(1), items: [] });
      else groups[groups.length - 1].items.push(x);
    });
    const acts = groups.filter((g) => g.items.length).map((g) => `<div class="lb-grp${g.items.every((x) => x.danger) ? " danger" : ""}">${g.name ? `<span class="lb-grp-name">${esc(g.name)}</span>` : ""}${g.items.map((x) =>
      `<button class="btn sm ${x.primary ? "primary" : ""} ${x.danger ? "danger" : ""}" data-act="${x.id}" ${n || x.always ? "" : "disabled"}
          ${x.title ? `title="${esc(x.title)}"` : ""}>${esc(x.label)}</button>`).join("")}</div>`).join("");
    el.innerHTML = `<div class="lb-row">
        <div class="lb-left">
          <label class="lb-check"><input type="checkbox" data-lb="page" ${o.pageChecked ? "checked" : ""} ${o.selAll ? "disabled" : ""}>이 쪽 전체</label>
          ${n ? `<span class="lb-count">${o.selAll ? `조건에 맞는 ${num(n)}${unit} 전체` : `${num(n)}${unit}`} 선택됨<button data-lb="clear" title="선택 해제" aria-label="선택 해제">✕</button></span>`
            : `<span class="lb-none">선택한 ${esc(o.what || "상품")}이 없습니다</span>`}
          ${!o.selAll && o.total ? `<button class="btn sm outline" data-lb="all">조건에 맞는 ${num(o.total)}${unit} 모두 선택</button>` : ""}
        </div>
        <div class="lb-right">${acts}</div>
      </div>
      <div class="lb-row"><div></div><div class="pg" data-pgbox></div></div>`;
    this.pagerBar($("[data-pgbox]", el), o);
    $("[data-lb=page]", el).addEventListener("change", (e) => o.onPageCheck(e.target.checked));
    $("[data-lb=clear]", el)?.addEventListener("click", () => o.onClear());
    $("[data-lb=all]", el)?.addEventListener("click", () => o.onAll());
    $$("[data-act]", el).forEach((b) => b.addEventListener("click", () => o.onAction(b.dataset.act)));
  },

  /* 쪽 넘기기: 총 N개 · [100]개씩 · « ‹ [3] / 120쪽 › » */
  pagerBar(el, { page, size, total, onPage: go0, onSize: sz0, unit = "개" }) {
    const onPage = (p) => { go0(p); this.toListHead(el); };
    const onSize = (n) => { sz0(n); this.toListHead(el); };
    const pages = Math.max(1, Math.ceil(total / size));
    el.innerHTML = `<span>총 <b>${num(total)}</b>${unit}</span>
      <label><select data-pg="size">${[50, 100, 200, 500].map((x) => `<option value="${x}" ${x === size ? "selected" : ""}>${x}</option>`).join("")}</select> ${unit}씩 보기</label>
      <span class="pg-nav">
        <button data-p="0" ${page <= 0 ? "disabled" : ""} title="처음">«</button>
        <button data-p="${page - 1}" ${page <= 0 ? "disabled" : ""} title="이전 쪽">‹</button>
        <input data-pg="page" type="number" min="1" max="${pages}" value="${page + 1}" aria-label="쪽 번호 (엔터로 이동)"> / <b>${num(pages)}</b>쪽
        <button data-p="${page + 1}" ${page >= pages - 1 ? "disabled" : ""} title="다음 쪽">›</button>
        <button data-p="${pages - 1}" ${page >= pages - 1 ? "disabled" : ""} title="마지막">»</button>
      </span>`;
    $$("[data-p]", el).forEach((b) => b.addEventListener("click", () => onPage(+b.dataset.p)));
    const go = (e) => onPage(Math.min(pages, Math.max(1, +e.target.value || 1)) - 1);
    $("[data-pg=page]", el).addEventListener("change", go);
    $("[data-pg=page]", el).addEventListener("keydown", (e) => { if (e.key === "Enter") go(e); });
    $("[data-pg=size]", el).addEventListener("change", (e) => onSize(+e.target.value));
  },

  pageSize(key, def = 100) {
    try { return +localStorage.getItem("size:" + key) || def; } catch (e) { return def; }
  },
  savePageSize(key, n) { try { localStorage.setItem("size:" + key, n); } catch (e) { /* 무시 */ } },

  // ── 파일 끌어다 놓기: 원본인지 상품명인지 묻는다

  askFile(file) {
    this.openModal({
      title: "파일 불러오기",
      body: `<p><b>${esc(file.name)}</b> 파일을 무엇으로 불러올까요?</p>
        <p class="muted small">수집 상품: 셀업 양식 엑셀(타스토어 원본 상품명). 상품명이 완전히 같은 원본이 이미 있으면 넣지 않습니다(덮어쓰지 않음). 상품명을 이미 바꾼 파일은 원본 상품 화면의 [상품명 완성 상품 넣기]로.<br>
        상품명: 외부 AI 도구 등에서 만든 새 상품명 파일. 판매자코드(또는 업스타 기준상품명) 열과 상품명 열이 있어야 합니다.<br>
        판매 이력: 아바닛 등 주문 수집 웹에서 내려받은 주문 파일. 판매된 복사본은 최신화·내리기에서 빠집니다.</p>
        `,
      buttons: [
        { label: "취소" },
        { label: "판매 이력으로", onClick: () => this.upload("/api/orders/import", file) },
        { label: "상품명 후보로", onClick: () => this.upload("/api/names/import", file) },
        { label: "수집 상품으로", primary: true, noConfirm: true, onClick: () => { setTimeout(() => this.importSources(file), 0); } },
      ],
    });
  },

  bind() {
    window.addEventListener("hashchange", () => this.route());
    document.addEventListener("pointerdown", () => { this._ptrDown = true; }, true);
    document.addEventListener("pointerup", () => { this._ptrDown = false; }, true);
    document.addEventListener("pointercancel", () => { this._ptrDown = false; }, true);
    $("#d-close").addEventListener("click", () => this.closeDrawer());
    $("#drawer-bg").addEventListener("click", () => this.closeDrawer());
    $("#d-tabs").addEventListener("click", (e) => { const b = e.target.closest("[data-tab]"); if (b) this.drawerTab(b.dataset.tab); });
    $("#m-close").addEventListener("click", () => this.tryCloseModal());
    $("#modal-bg").addEventListener("mousedown", (e) => { if (e.target.id === "modal-bg") this.tryCloseModal(); });
    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      $("#term-pop")?.remove();
      if (!$("#modal-bg").hidden) this.tryCloseModal(); else this.closeDrawer();
    });
    $("#tasks").addEventListener("click", async (e) => {
      const cl = e.target.closest("[data-close-task]");
      if (cl) { (this.taskClosed ||= new Set()).add(cl.dataset.closeTask); this.renderTasks(this.state.tasks); return; }
      const cx = e.target.closest("[data-ctx]");
      if (cx) {
        try {
          if (cx.dataset.ctx === "check") {
            const r = await this.api("/api/ctx/check", { json: {} });
            this.toast(r.ended ? `일괄 처리 끝: 키워드 받은 원본 ${num(r.ok)}개` + (r.failed ? ` · 실패 ${num(r.failed)}개` : "") : "아직 처리 중입니다 (Anthropic 쪽에서 처리 중).");
          } else if (cx.dataset.ctx === "cancel") {
            if (!await App.yes("AI 키워드 일괄 처리 중지", "진행 중인 AI 키워드 일괄 처리를 중지할까요? 이미 끝난 결과는 저장하고, 나머지 원본은 실패(다시 받기)로 둡니다.", { label: "중지", danger: true })) return;
            await this.api("/api/ctx/cancel", { json: {} });
            this.toast("중지를 요청했습니다.");
          } else if (cx.dataset.ctx === "retry") {
            this.ctxConfirm({ retry: true });
          }
        } catch (err) { this.toast(err.message, true); }
        this.refreshState();
        return;
      }
      const b = e.target.closest("[data-stop-task]");
      if (b) { await this.api(`/api/tasks/${b.dataset.stopTask}/stop`, { method: "POST" }); this.toast("중단을 요청했습니다."); }
    });
    // 목록의 상품 이미지·상세 정리 이미지 카드(img.zoomable)에 마우스를 올리면 크게 보기, 누르면 큰 창으로
    const ZOOM = "table.grid img.thumb, img.zoomable";
    const zoom = document.createElement("div");
    zoom.className = "img-zoom"; zoom.hidden = true;
    document.body.appendChild(zoom);
    document.addEventListener("click", (e) => {
      const im = e.target.closest?.("img.zoomable");
      if (!im || !im.src || im.dataset.broken || e.target.closest("#modal")) return;
      e.preventDefault(); e.stopPropagation();
      zoom.hidden = true;
      const src = im.dataset.full || im.src;
      this.openModal({ title: "이미지 크게 보기", wide: true,
        body: `<div class="img-big"><img referrerpolicy="no-referrer" src="${esc(src)}" alt="" onerror="onImgError(this)"></div>
          <p class="small muted" style="margin:6px 0 0;word-break:break-all">${esc(src)}</p>`, buttons: [{ label: "닫기" }] });
    }, true);
    document.addEventListener("mouseover", (e) => {
      const im = e.target.closest?.(ZOOM);
      if (!im || !im.src || im.dataset.broken) return;
      zoom.innerHTML = `<img referrerpolicy="no-referrer" src="${esc(im.src)}" alt="">`;
      const r = im.getBoundingClientRect(), W = 360;
      const left = r.right + 12 + W < innerWidth ? r.right + 12 : Math.max(8, r.left - W - 12);
      zoom.style.left = `${left}px`;
      zoom.style.top = `${Math.max(8, Math.min(innerHeight - W - 8, r.top + r.height / 2 - W / 2))}px`;
      zoom.hidden = false;
    });
    document.addEventListener("mouseout", (e) => { if (e.target.closest?.(ZOOM)) zoom.hidden = true; });
    window.addEventListener("scroll", () => { zoom.hidden = true; }, { passive: true });
    // 화면 맨 위 제목·조작 줄은 스크롤해도 붙어 있다. 그 높이만큼 목록 막대·설정 탭을 아래에 붙인다.
    const head = () => $("#view .page-head");
    const ro = new ResizeObserver(() => { const h = head(); if (h) document.documentElement.style.setProperty("--head-h", h.offsetHeight + "px"); });
    new MutationObserver(() => { ro.disconnect(); const h = head(); if (h) ro.observe(h); }).observe($("#view"), { childList: true });
    window.addEventListener("scroll", () => head()?.classList.toggle("stuck", window.scrollY > 4), { passive: true });
    let depth = 0;
    document.addEventListener("dragenter", (e) => { if (e.dataTransfer.types.includes("Files")) { depth++; document.body.classList.add("dragging"); } });
    document.addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; document.body.classList.remove("dragging"); } });
    document.addEventListener("dragover", (e) => e.preventDefault());
    document.addEventListener("drop", (e) => {
      e.preventDefault(); depth = 0; document.body.classList.remove("dragging");
      const f = e.dataTransfer.files[0];
      if (f) this.current?.onFile ? this.current.onFile(f) : this.askFile(f);
    });
  },

  async init() {
    this.bind();
    this.initTerms?.();
    // 판매자센터 링크(크롬 프로필이 정해진 스토어): 프로그램이 그 프로필로 크롬을 연다. 못 열면 지금 브라우저로
    document.addEventListener("click", async (e) => {
      const a = e.target.closest("a[data-seller-sid]");
      if (!a) return;
      e.preventDefault();
      try {
        const r = await this.api(`/api/stores/${a.dataset.sellerSid}/open_seller`, { json: { url: a.href } });
        if (r.opened) { this.toast("크롬 프로필로 판매자센터를 열었습니다."); return; }
        this.toast((r.reason || "크롬으로 열지 못했습니다.") + " 이 브라우저로 엽니다.", true);
      } catch (err) { this.toast(err.message, true); }
      if (!window.open(a.href, "_blank")) this.toast("팝업이 막혔습니다. 브라우저 주소창 오른쪽에서 팝업을 허용해 주세요.", true);
    });
    await Promise.all([this.refreshState(), this.loadStores()]);
    this.refreshNav(true);
    this.on("task-done", () => this.refreshNav(true));
    for (const t of this.state.tasks) this.taskSeen[t.id] = t.status;
    this.route();
    this.pollRun();
    this._stateT = setTimeout(() => this.pollState(), 1500);
    this.watchVisible();
  },
};
window.onImgError = onImgError;

/* 상태 칸(누르면 거르기) 그리기 */
function tilesHtml(defs, counts, active) {
  return defs.map((t) => `<button class="tile ${active === t.key ? "on" : ""}" data-filter="${t.key}" style="--dot:${t.dot}"${t.title ? ` title="${esc(t.title)}"` : ""}>
    <div class="t-label">${t.label}</div><div class="t-num">${num(counts?.[t.key] ?? 0)}</div></button>`).join("");
}

/* 사용량 막대 */
function usageBar(used, cap) {
  const p = cap ? Math.min(100, (used / cap) * 100) : 0;
  const cls = p >= 95 ? "full" : p >= 80 ? "high" : "";
  return `<div class="usage ${cls}"><div style="width:${p}%"></div></div>`;
}

/* 등록 상품명을 원본과 비교해 색으로: 같은 자리 / 자리만 바뀜 / AI 단어 / 직접 넣은 단어, 아래에 빠진 원본 단어 */
/* 상품명 비교 색칠: 서버가 정한 단어별 역할(nd = {parts:[[단어, 역할]], gone:[빠진 원본 단어]})을 그대로 그린다.
   목록·상세·원본 창 모두 같은 결과를 쓰므로 색이 화면마다 달라지지 않는다. */
const ND_ROLE = {
  fixed: ["nd-fixed", "앞 고정 단어 (원본 앞 단어 그대로 · A는 4개, B는 3개)"], keep: ["nd-keep", "지킨 원본 핵심 단어 (AI가 고른 keep)"],
  orig: ["nd-orig", "그 밖의 원본 단어"], core: ["nd-core", "AI 다른 이름·용도 (보라)"], ctx: ["nd-ai", "AI 맥락 (장소·사람·용도)"],
  ai: ["nd-ai", "AI가 넣은 말 (AI로 짓기 · 키워드를 다시 받기 전 예전 키워드)"],
  add: ["nd-add", "직접 넣은 단어 (원본에도 AI 키워드에도 없음: 직접 고친 상품명 · 셔플의 '넣을 단어')"],
  same: ["nd-orig", "원본 단어"], move: ["nd-orig", "원본 단어"],
};
function nameDiff(nd) {
  if (!nd || !nd.parts) return "";
  const html = nd.parts.map(([w, r]) => { const [c, t] = ND_ROLE[r] || ND_ROLE.add; return `<span class="${c}" title="${t}">${esc(w)}</span>`; }).join(" ");
  return `<div class="nd">${html}</div>${nd.gone?.length ? `<div class="nd-gone">빠진 원본 단어: ${nd.gone.map((w) => `<s>${esc(w)}</s>`).join("")}</div>` : ""}`;
}

const ND_LEGEND = `<div class="nd-legend"><span class="nd-fixed">앞 고정</span><span class="nd-keep">원본 핵심(keep)</span>
  <span class="nd-orig">원본 단어</span><span class="nd-core">AI 다른 이름</span><span class="nd-ai">AI 맥락</span>
  <span class="nd-add" title="원본에도 AI 키워드에도 없는 단어: 직접 고친 상품명이나 셔플의 '넣을 단어'에 적은 것">직접 넣은 단어</span><span><s>빠진 원본 단어</s></span></div>`;

/* 스토어 목록을 사업자별로 묶기 (순서는 서버가 사업자·스토어 순서대로 줌) → [[사업자 이름, [스토어…]], …] */
function byBusiness(stores) {
  const out = [];
  for (const s of stores) {
    const k = s.business_name || "사업자 없음";
    const last = out[out.length - 1];
    if (last && last[0] === k) last[1].push(s); else out.push([k, [s]]);
  }
  return out;
}

const CHEM_JUDGE_TXT = "생활화학·살생물제 인증 대상 카테고리인지 네이버에서 확인하고, 상품명·옵션으로 물건/화학제품/애매를 나눕니다. 규칙으로 못 정하는 것은 AI가 정합니다(AI 비용이 듭니다). 화학제품·애매는 생활화학 보류로 빠져 올리지 않습니다.";
const NO_CONFIRM = /^(취소|닫기|넣지 않기|아니요|돌아가기)/;   // 2차 확인 없이 바로 (아무것도 실행하지 않는 버튼)
const NAVER_STATUS = { SALE: "판매 중", SUSPENSION: "판매중지", OUTOFSTOCK: "품절", WAIT: "판매 대기", CLOSE: "판매 종료",
  PROHIBITION: "판매 금지", UNADMISSION: "승인 대기", REJECTION: "승인 거부", DELETE: "삭제", UNKNOWN: "상태 모름" };

/* 상품 한도: 1,000·5,000·10,000·20,000·50,000 중 하나 (0 = 정하지 않음 → 한도 확인 없이 합계만). 한도마다 색 */
const CAP_LEVELS = [[1000, "#d64545", "#fff"], [5000, "#e8820c", "#fff"], [10000, "#f2c21b", "#3a2e00"], [20000, "#23a05a", "#fff"], [50000, "#2b6fd6", "#fff"]];
const CAP_NONE = [0, "#7a8591", "#fff"];
const capLv = (cap) => CAP_LEVELS.find(([v]) => v === cap) || CAP_NONE;
const capName = (cap) => (capLv(cap)[0] ? num(cap) : "안 정함");
/* 옅은 바탕색 = 한도 색 14% + 흰색 (color-mix를 못 쓰는 브라우저도 같게) */
const capTint = (hex, k = 0.14) => `#${[1, 3, 5].map((i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * k + 255 * (1 - k)).toString(16).padStart(2, "0")).join("")}`;
const capVars = (cap) => { const [, c, t] = capLv(cap); return `--lc:${c};--lt:${t};--lb:${capTint(c)}`; };
/* 남은 자리 상태: over 자리 넘음 · near 거의 참(10% 미만) · ok 여유 · none 한도 안 정함 */
function capState(s) {
  if (!s.cap_set) return { k: "none", pct: null };
  const left = s.capacity - s.used, pct = Math.floor((Math.max(0, left) / s.capacity) * 100);
  return { k: left < 0 ? "over" : left < s.capacity * 0.1 ? "near" : "ok", pct, left };
}
function capBadge(s) {
  const c = capState(s);
  if (c.k === "none") return "";
  if (c.k === "over") return `<span class="stbadge over">한도보다 ${num(-c.left)}개 많음 · 새로 올리기 불가</span>`;
  if (c.k === "near") return `<span class="stbadge near">⚠ 거의 참 · 남은 ${c.pct}%</span>`;
  return `<span class="stbadge ok">남은 ${c.pct}%</span>`;
}
/* 자리 막대: 진한 = 지금 쓰는 자리(네이버) · 옅은 = 올릴 예정(업스타 대기) */
function capBar(s) {
  if (!s.cap_set) return '<div class="capbar dash"></div>';
  const w = (n) => `${Math.min(100, (n / s.capacity) * 100).toFixed(2)}%`;
  return `<div class="capbar"><i class="cb-now" style="width:${w(s.on_naver)}"></i><i class="cb-pend" style="width:${w(Math.min(s.n_pending, Math.max(0, s.capacity - s.on_naver)))}"></i></div>`;
}

/* 한눈에 보기 스토어 카드: 상품 한도(색) · 남은 자리 · 막대 · 사용 자리 */
function storeUsage(s) {
  return `<div class="us" style="${capVars(s.capacity)}">
    <div class="us-top"><span class="cap-tag">${s.cap_set ? `한도 ${num(s.capacity)}` : "한도 안 정함"}</span>
      ${s.cap_set ? `<span class="us-free">남은 자리 <b>${num(Math.max(0, s.capacity - s.used))}</b></span>${capBadge(s)}` : ""}</div>
    ${capBar(s)}
    <div class="us-legend"><span><i class="cb-now"></i>지금 쓰는 자리 ${num(s.on_naver)}</span><a href="#listings?store_id=${s.id}&wait=new" title="업스타에서 아직 네이버에 안 올린 것 (새로 등록·다시 올리기 대기 + 지금 처리 중) — 눌러서 목록 보기"><i class="cb-pend"></i>올릴 예정 ${num(s.n_pending)}</a>
      <span>업스타 포함 <b>${num(s.used)}</b></span></div>
  </div>`;
}
