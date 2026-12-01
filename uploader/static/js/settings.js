/* 설정: 모든 스토어에 공통인 값. 탭(SETTING_TABS)으로 나누고 항목은 SECTIONS 표 하나로 정한다. */
"use strict";

const SETTING_TABS = [
  ["product", "상품 등록 기본값"], ["price", "가격·할인"], ["name", "상품명 (AI)"], ["keys", "API 키"],
  ["image", "이미지·워터마크"], ["orders", "판매 이력·잠금"], ["speed", "속도·한도"],
];

const SETTING_SECTIONS = [
  { tab: "product", title: "상품 기본값", note: "모든 스토어에 공통입니다. 스토어마다 다르게 할 것(상세 상단·하단, 관부가세, 스토어 가격 차이 %, 표시 할인율, 수입사)은 스토어 → 템플릿에서 정합니다.", fields: [
    ["as_phone", "A/S 전화번호", "text", { req: true, hint: "스토어에 A/S 전화가 없으면 이 값" }],
    ["as_guide", "A/S 안내"],
    ["origin_force", "원산지를 엑셀과 상관없이 일괄 지정 (아래 나라로)", "check"],
    ["info_force", "브랜드·제조사·모델명은 늘 '상세페이지 참조'로 올리기", "check", { hint: "끄면 원본 엑셀 값 그대로. 판매 중 상품은 다음 최신화 때, 또는 복사본 화면 [스스에 업스타 상세·사진 덮어쓰기]에서 '브랜드·제조사·모델명도 맞추기'를 체크했을 때 바뀜" }],
    ["origin_country", "일괄 원산지", "text", { hint: "아래 원산지 코드에 있는 이름 (기본 중국 = 수입산 > 아시아 > 중국)" }],
    ["importer_template", "수입사 (스토어별)", "text", { hint: "{store} 자리에 스토어 이름이 들어감. 예: {store}협력사 → 가나스토어협력사" }],
    ["origin_codes", "원산지 코드", "json", { hint: "이름: 네이버 원산지 코드" }],
    ["origin_default", "엑셀 원산지가 비었을 때 (일괄 지정을 끈 경우)"],
    ["customs_tax_type", "관부가세 (공통)", "select", { options: CUSTOMS_OPTS, hint: "출고지가 해외 주소면 필수. 스토어 템플릿에서 스토어마다 따로 정할 수 있음" }],
  ] },
  { tab: "product", title: "배송", fields: [
    ["delivery_company", "택배사", "select", { options: [["CJGLS", "CJ대한통운"], ["HANJIN", "한진택배"], ["LOTTE", "롯데택배"],
      ["EPOST", "우체국택배"], ["LOGEN", "로젠택배"], ["KDEXP", "경동택배"]] }],
    ["return_fee", "반품 배송비", "number"], ["exchange_fee", "교환 배송비", "number"],
  ] },
  { tab: "product", title: "판매자 관리코드", note: "판매자 관리코드로 어느 원본의 몇 번째 등록인지 스마트스토어센터에서 바로 찾을 수 있습니다. 원본 하나는 최대 2곳에 올립니다(ai상품명A·B에 맞춰 고정).", fields: [
    ["seller_code_format", "판매자 관리코드 형식", "text", { hint: "{store}=스토어 코드, {source:07d}=원본 번호, {round}=회차" }],
  ] },
  { tab: "price", title: "가격 (기본값)", note: "손님 가격 = 원본의 기준 가격 × (1 + 스토어 가격 차이 %), 100원 단위 올림. 기준 가격은 처음 원본 파일의 손님 가격(판매가 − 할인가)이고, 원본 상품의 '기준 가격 수정'으로만 바뀝니다. 표시 할인율은 손님 가격을 1원도 바꾸지 않고, 네이버 판매가를 100원 단위로 정해 할인율이 그 %에 아주 가깝게 되도록 금액으로 겁니다. 아래는 기본값이고, 스토어 → 템플릿에서 스토어마다 바꿉니다.", fields: [
    ["display_discount_pct", "표시 할인율 % (0이면 할인 없음)", "number", { step: 1 }],
    ["price_round", "단위 (원, 올림)", "number", { step: 10 }],
    ["stock_fixed", "등록 재고 (상품·옵션 모두 늘 이 수, 0이면 엑셀 재고수)", "number", { step: 100 }],
  ] },
  { tab: "name", title: "상품명 공통", note: "모든 상품명은 모든 스토어를 통틀어 겹치지 않습니다 (띄어쓰기·기호·대소문자 무시). 금지어는 왼쪽 메뉴 '금지어'.", fields: [
    ["name_max_len", "상품명 최대 글자 수 (공백 포함)", "number"],
  ] },
  { tab: "name", title: "AI 키워드 (기본 방식)", note: "AI는 원본마다 한 번 keep(지킬 원본 단어)·다른 이름(core)·맥락(ctx)만 줍니다. 상품명 = [원본 앞 단어] + keep + 다른 이름(core) + 용도·조합(core2) + 맥락 + 남은 원본 단어 (A·B는 보라·맥락을 나눠 쓰고, B는 앞 3단어만 두고 섞음) + 숫자·수량·연식(뒤로), 50자 안. 조립은 프로그램이 하고 원본마다 이름 A·B를 한 번에 만들어 1번째·2번째 복사본에 붙입니다. 틀린 다른 이름은 금지어 화면 → AI 다른 이름 확인에서 차단.", fields: [
    ["ctx_head_n", "앞 고정 단어 수 (숫자·수량·연식만 있는 단어는 세지 않고 뒤로)", "number"],
    ["ctx_per_request", "요청당 원본 수", "number"],
    ["ctx_structured", "구조화 출력으로 받기 (JSON이 깨지지 않게 · 실패 사유에 output_config 오류가 보이면 끄기)", "check"],
    ["ctx_model", "모델", "select", { options: [["claude-sonnet-5-5", "Claude Sonnet 5.5 (기본)"], ["claude-haiku-5-5", "Claude Haiku 5.5 (가장 저렴)"]] }],
    ["ctx_mode", "키워드 받기 기본 방식 (받기 창에서 처음 골라져 있는 것)", "select", { options: [["instant", "즉시 (1~2분, 요금 2배)"], ["batch", "일괄 (50% 할인, 몇 분~몇 시간)"]] }],
    ["krw_rate", "비용 안내 환율 (원/달러)", "number"],
  ] },
  { tab: "name", title: "AI로 짓기", note: "AI가 원본을 보고 상품명 전체를 새로 짓습니다. 사용한 만큼 요금이 나옵니다.", fields: [
    ["ai_model", "모델", "select", { options: [["claude-opus-5-5", "Claude Opus 5.5 (가장 정확)"],
      ["claude-sonnet-5-5", "Claude Sonnet 5.5 (절반 가격)"], ["claude-haiku-5-5", "Claude Haiku 5.5 (가장 저렴·빠름)"]] }],
    ["ai_effort", "생각하는 정도", "select", { options: [["low", "낮음 (기본, 빠르고 저렴)"], ["medium", "보통"], ["high", "높음"]] }],
    ["ai_products_per_call", "한 번에 보낼 상품 수", "number"],
    ["ai_workers", "동시에 보낼 요청 수", "number"],
    ["ai_guide", "추가 지침 (예: 용도 단어를 앞에)", "textarea"],
  ] },
  { tab: "name", title: "셔플 (AI 안 씀)", note: "앞 단어를 고정하고 나머지 단어(+ 넣은 단어)의 순서를 섞습니다. 상품명 바꾸기 창에서 그때그때 바꿀 수 있습니다.", fields: [
    ["shuffle_fixed", "앞에서 고정할 단어 수 (기본값)", "number"],
  ] },
  { tab: "keys", title: "Anthropic (AI)", note: "console.anthropic.com에서 만든 API 키. AI 키워드와 AI로 짓기에 씁니다.", fields: [
    ["anthropic_api_key", "Anthropic API 키", "secret"],
  ] },
  { tab: "keys", title: "상표 확인 (키프리스)", note: "KIPRIS Plus(plus.kipris.or.kr) 회원가입 → 상표 정보 검색 API 활용 신청 → 받은 키. '효도의자'처럼 붙여 만든 말이 상표인지 확인합니다.", fields: [
    ["kipris_key", "키프리스 API 키 (ServiceKey)", "secret"],
    ["kipris_block_pending", "출원·공고 중(등록 전) 상표 단어도 쓰지 않음", "check"],
    ["kipris_limit", "한 번에 확인할 단어 수", "number"],
  ] },
  { tab: "keys", title: "네이버 커머스 API", note: "스토어마다 애플리케이션 ID·시크릿은 스토어 화면에서 넣습니다.", fields: [] },
  { tab: "keys", title: "판매자센터 열기 (크롬 프로필)", note: "스토어마다 크롬 프로필을 정해 두면(스토어 '수정') 판매자센터 버튼이 그 프로필로 열려 그 스토어 계정으로 바로 들어갑니다. 프로필마다 그 스토어 계정으로 한 번 로그인해 두세요.", fields: [
    ["chrome_path", "크롬 위치 (chrome.exe)", "text", { hint: "비우면 자동으로 찾음 · 못 찾을 때만 예) C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" }],
  ] },
  { tab: "image", title: "이미지", note: "대표·추가 이미지는 API 규칙상 스토어마다 네이버 서버에 올립니다. 한 번 내려받은 이미지는 디스크에 보관해 다시 받지 않습니다.", fields: [
    ["reupload_detail_images", "상세페이지 이미지도 네이버 서버에 올림", "check"],
    ["keep_pstatic_detail_images", "상세 이미지가 이미 네이버 이미지 서버(pstatic.net) 주소면 그대로 둠 (시간 크게 절약)", "check"],
    ["detail_video", "상세페이지 동영상", "select", { options: [["keep", "원래 주소 그대로 둠"], ["remove", "지우고 등록"]] }],
    ["video_check", "상세 동영상 열림 확인 — 수집처에서 지워졌거나 막힌(403·404) 동영상만 빼고 올림 (열리는 것·모르는 것은 그대로, 막힌 기록은 7일 뒤 다시 확인)", "check"],
    ["detail_bad_image", "상세 속 이미지를 못 받거나 그림이 아닐 때 (WEBP·AVIF 등 형식은 자동으로 JPG로 바꿈)", "select", { options: [["skip", "그 한 장만 빼고 올림"], ["fail", "그 상품 실패로 둠"]] }],
    ["option_table_style", "상세 옵션표 모양 (2열 그림으로 만들어 올림 · 스토어 템플릿에서 스토어마다 따로)", "select", { options: OPT_STYLES }],
    ["option_table_color", "옵션표 강조색 (공통)", "color", { hint: "스토어 템플릿에서 스토어마다 따로 고를 수 있음" }],
    ["image_cache_gb", "이미지 보관 용량 (GB, 0이면 보관 안 함)", "number", { step: 1 }],
  ] },
  { tab: "image", title: "워터마크 (대표 이미지)", note: "스토어마다 로고 PNG나 글자는 스토어 → 템플릿에서 정합니다. 아래 미리보기는 저장한 설정 기준입니다.", fields: [
    ["wm_enabled", "워터마크 넣기 (이후 올리는 상품부터)", "check"],
    ["wm_scope", "넣을 이미지", "select", { options: [["main", "대표 이미지만"], ["all", "대표 + 추가 이미지"]] }],
    ["wm_position", "위치 (기본값 — 스토어 템플릿에서 스토어마다 바꿈)", "select", { options: [["bottom-right", "아래 오른쪽"], ["bottom-left", "아래 왼쪽"], ["bottom-center", "아래 가운데"], ["top-right", "위 오른쪽"], ["top-left", "위 왼쪽"], ["top-center", "위 가운데"], ["middle-left", "가운데 왼쪽"], ["middle-center", "한가운데"], ["middle-right", "가운데 오른쪽"]] }],
    ["wm_square", "직사각형 이미지", "select", { options: [["safe", "가운데 정사각형 안쪽에 넣기 (잘려도 보임)"], ["pad", "흰 여백을 붙여 정사각형으로 만든 뒤 넣기"], ["full", "이미지 전체 기준 (잘리면 안 보일 수 있음)"]] }],
    ["wm_size_pct", "크기 기본값 (정사각형 한 변의 %)", "number", { step: 1 }],
    ["wm_opacity", "투명도 기본값 (0~1, 지금 0.85)", "number", { step: 0.05 }],
    ["wm_margin_pct", "여백 기본값 (%)", "number", { step: 1 }],
    ["wm_font", "글자 워터마크 글꼴 파일 (비우면 맑은 고딕)", "text"],
  ] },
  { tab: "orders", title: "판매 이력·잠금", note: "판매 이력은 판매 현황 파일·직접 확인으로만 봅니다. 판매 이력이 있는 복사본은 최신화·내리기에서 빠집니다.", fields: [
    ["sales_valid_hours", "판매 이력 확인 유효 시간 (시간 · 마지막 확인이 이보다 오래면 최신화·내리기 전에 판매 현황 파일을 다시 넣으라고 막음)", "number"],
    ["lock_sold", "판매 이력이 있는 복사본은 자동으로 잠금 (최신화·내리기로 지우지 않음)", "check"],
    ["lock_canceled_too", "취소·반품만 있는 복사본도 잠금", "check"],
  ] },
  { tab: "speed", title: "속도", note: "네이버 호출 한도는 스토어마다 따로라서, 스토어를 나란히 돌리면 그만큼 빨라집니다. 429(호출 초과)가 잦으면 스토어당 동시 등록 수를 줄이세요.", fields: [
    ["max_parallel_stores", "동시에 돌릴 스토어 수", "number"],
    ["workers_per_store", "스토어당 동시 등록 수 (1~8)", "number"],
    ["delay_sec", "건마다 쉬는 시간 (초)", "number", { step: 0.1 }],
    ["delete_workers", "내리기만 할 때 스토어당 동시 수 (1~8)", "number"],
    ["delete_rps", "내리기 초당 최대 (네이버가 잠시 거절하면 자동으로 느리게)", "number", { step: 0.5 }],
  ] },
  { tab: "speed", title: "최신화 전 확인·한도", fields: [
    ["nv_reuse_hours", "네이버 상태 자동 확인 간격 (시간 · 기본 24 · [최신화]·[다시 올리기] 때 스토어마다 이 시간에 한 번만 자동 확인해 판매중지·판매금지 상품을 뺌 — 실패해도 시도한 때부터 셈)", "number"],
    ["quota_auto_resume", "시간당 한도(429)에 걸려 멈춘 스토어: 한도가 풀리면(약 1시간 뒤) 남은 작업을 한 번 자동으로 이어서 (프로그램이 켜져 있을 때 · 네이버가 앱을 시간당 n회로 묶은 스토어·자동 작업 멈춤 스토어는 빼고)", "check"],
  ] },
  { tab: "speed", title: "상품 한도", note: "스토어 설정 화면의 '지금 쓰는 자리 (네이버)'에 어떤 판매 상태를 셀지 정합니다. 고구마(판매 중이면서 전시중지)는 판매 중에 이미 들어 있습니다.", fields: [
    ["cap_states", "상품 한도에 들어가는 판매 상태", "checks", { options: [["SALE", "판매 중"], ["WAIT", "판매대기"], ["OUTOFSTOCK", "품절"], ["SUSPENSION", "판매중지"]],
      hint: "기본: 판매 중·판매대기·품절 (판매중지는 안 들어감)" }],
  ] },
  { tab: "speed", title: "고급", fields: [["extra", "모든 상품에 덧붙일 API 필드 (JSON)", "json"]] },
];

/* 설정이 언제부터 적용되는지 (이미 만든 것에는 적용되지 않음) */
/* 워터마크 미리보기 (정사각형·세로·가로 예시) */
const WM_PREVIEW = () => `<div class="wm-previews" style="margin-top:12px">
  ${[[1000, 1000, "정사각형"], [1000, 1400, "세로로 긴 이미지"], [1400, 1000, "가로로 긴 이미지"]].map(([w, h, t]) =>
    `<figure><img src="/api/watermark/preview?w=${w}&h=${h}&_=${Date.now()}" alt="${t} 워터마크 미리보기"><figcaption>${t} ${w}×${h}</figcaption></figure>`).join("")}</div>
  <p class="muted small">초록 테두리 = 네이버 목록에서 잘려 보이는 가운데 정사각형. 직사각형도 이 안쪽 모서리에 넣으므로 잘려도 워터마크가 보입니다
    ('흰 여백으로 정사각형 만들기'를 고르면 상품이 잘리지 않게 여백을 붙인 뒤 넣음). 워터마크를 넣은 이미지는 스토어마다 따로 올라갑니다.</p>`;

const APPLY_WHEN = {
  "상품 기본값": "다음 등록부터 · 원산지를 바꾸면 저장할 때 전체 원본을 다시 검사",
  "배송": "다음 등록부터",
  "판매자 관리코드": "다음 등록부터",
  "판매 이력·잠금": "저장 즉시 (잠금 기준도 바로 다시 계산)",
  "가격 (기본값)": "단위(원)는 저장할 때 아직 안 올린 복사본 가격도 바로 다시 계산 · 표시 할인율·재고는 다음 등록부터",
  "상품명 공통": "새로 만드는 상품명부터",
  "AI 키워드 (기본 방식)": "다음 키워드 받기·상품명 만들기부터 (이미 만든 후보는 그대로)",
  "AI로 짓기": "다음 AI 상품명 짓기부터",
  "셔플 (AI 안 씀)": "다음 셔플부터",
  "상표 확인 (키프리스)": "확인할 때 · 출원 중 막기는 저장 즉시",
  "워터마크 (대표 이미지)": "다음 등록부터 (이미 올라간 상품은 그대로)",
  "이미지": "다음 등록부터",
  "속도": "다음 [시작]부터 (실행 중에는 그 실행에 적용 안 됨)",
  "최신화 전 확인·한도": "저장 즉시",
  "상품 한도": "저장 즉시 (스토어 설정 화면의 남은 자리 · 복사·보내기 자리 계산)",
  "고급": "다음 등록부터",
};

App.page("settings", {
  async mount(el, params = {}) {
    const st = await App.refreshState();
    const s = st.settings;
    const field = ([key, label, type = "text", o = {}]) => {
      const v = s[key];
      if (type === "check") return `<label class="check"><input type="checkbox" name="${key}" ${v ? "checked" : ""}><span>${esc(label)}</span></label>`;
      if (type === "checks") return `<div class="field">${esc(label)}${o.hint ? ` <span class="muted">${esc(o.hint)}</span>` : ""}
        <div class="checks-row">${o.options.map(([val, l]) => `<label class="check"><input type="checkbox" name="${key}" value="${val}" data-multi ${(v || []).includes(val) ? "checked" : ""}><span>${esc(l)}</span></label>`).join("")}</div>
        <span class="muted small">네이버 공지(상품 등록 한도)와 다르면 바꾸세요</span></div>`;
      const head = `${esc(label)}${o.req ? ' <span class="req">필수</span>' : ""}${o.hint ? ` <span class="muted">${esc(o.hint)}</span>` : ""}`;
      let input;
      if (type === "select") input = `<select name="${key}">${o.options.map(([val, l]) => `<option value="${val}" ${val === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
      else if (type === "json") input = `<textarea name="${key}" data-json rows="3" spellcheck="false">${esc(JSON.stringify(v, null, 1))}</textarea>`;
      else if (type === "textarea") input = `<textarea name="${key}" rows="3">${esc(v || "")}</textarea>`;
      else if (type === "secret") input = `<input name="${key}" type="password" placeholder="${s["has_" + key] ? "저장됨 · 바꿀 때만 입력" : ""}">`;
      else input = `<input name="${key}" type="${type}" ${o.step ? `step="${o.step}"` : ""} value="${esc(v ?? "")}">`;
      return `<label class="field">${head}${input}</label>`;
    };
    el.innerHTML = `<div class="page">
      <header class="page-head"><h1>설정</h1><div class="head-actions"><span class="muted" id="save-msg"></span>
        <button class="btn" id="cat-refresh">카테고리 새로 받기</button><button class="btn primary" id="save">저장</button></div></header>
      <div class="set-tabs" id="set-tabs">${SETTING_TABS.map(([k, l]) => `<button type="button" data-tab="${k}">${esc(l)}</button>`).join("")}</div>
      <form class="settings" id="set-form" autocomplete="off">${SETTING_SECTIONS.map((sec) => `<div class="card set" data-tab="${sec.tab}">
        <h2>${esc(sec.title)}</h2>${sec.note ? `<p class="muted">${esc(sec.note)}</p>` : ""}
        ${APPLY_WHEN[sec.title] ? `<p class="apply-when">적용: ${esc(APPLY_WHEN[sec.title])}</p>` : ""}${sec.fields.map(field).join("")}
        ${sec.title === "네이버 커머스 API" ? `<a class="btn" href="#stores">스토어 화면으로</a>` : ""}
        ${sec.title === "워터마크 (대표 이미지)" ? WM_PREVIEW() : ""}</div>`).join("")}
      </form></div>`;
    const show = (k) => {
      this.tab = k;
      try { localStorage.setItem("settings-tab", k); } catch (e) { /* 무시 */ }
      $$("#set-tabs button", el).forEach((b) => b.classList.toggle("on", b.dataset.tab === k));
      $$("#set-form [data-tab]", el).forEach((c) => { c.hidden = c.dataset.tab !== k; });
    };
    let first = "product";
    try { first = localStorage.getItem("settings-tab") || first; } catch (e) { /* 무시 */ }
    if (params.tab && SETTING_TABS.some(([k]) => k === params.tab)) first = params.tab;   // #settings?tab=keys 로 바로
    $("#set-tabs", el).addEventListener("click", (e) => { const b = e.target.closest("[data-tab]"); if (b) show(b.dataset.tab); });
    show(SETTING_TABS.some(([k]) => k === first) ? first : "product");
    $(".settings", el).insertAdjacentHTML("beforebegin", `<div class="card pad reapply">
      <div class="muted small" style="width:100%">기록·설정 폴더: <code>${esc(st.data_dir)}</code> — 프로그램 폴더와 따로 있어 새 버전을 받아도 그대로 이어집니다. 백업은 이 폴더를 복사하세요.</div>
      <div><b>설정은 저장한 뒤 새로 만드는 것부터 적용됩니다.</b> <span class="muted small">이미 만든 상품명 후보에 다시 적용하려면:</span></div>
      <div class="reapply-btns"><button class="btn" data-reapply="names" title="아직 아무 복사본에도 안 쓴 AI·셔플 상품명 후보를 지움 → 새 설정으로 다시 만들 수 있음">안 쓴 상품명 후보 지우기</button></div></div>`);
    $$("[data-reapply]", el).forEach((b) => b.addEventListener("click", async () => {
      const what = b.dataset.reapply;
      if (what === "names" && !await App.yes("안 쓴 상품명 후보 지우기", "아직 안 쓴 AI·셔플 상품명 후보를 모두 지울까요? (복사본에 쓴 상품명·직접 넣은 상품명은 그대로)", { label: "지우기", danger: true })) return;
      try {
        const r = await App.api("/api/settings/reapply", { json: { what } });
        App.toast(`상품명 후보 ${num(r.count)}개를 지웠습니다. 원본 상품·복사본 화면에서 다시 만드세요`);
      } catch (e) { App.toast(e.message, true); }
    }));
    $("#save").addEventListener("click", () => this.save());
    $("#cat-refresh").addEventListener("click", async () => {
      try {
        const r = await App.startTask(App.api("/api/categories/refresh", { json: {} }));
        if (r) App.toast(`카테고리 ${num(r.categories)}개를 받았습니다. 전체 원본을 다시 검사합니다.`);
      } catch (e) { App.toast(e.message, true); }
    });
  },

  async save() {
    const out = {};
    for (const el of $("#set-form").elements) {
      if (!el.name) continue;
      if (el.dataset.multi !== undefined) { out[el.name] = out[el.name] || []; if (el.checked) out[el.name].push(el.value); }
      else if (el.type === "checkbox") out[el.name] = el.checked;
      else if (el.dataset.json !== undefined) {
        try { out[el.name] = el.value.trim() ? JSON.parse(el.value) : {}; }
        catch { App.toast(`'${el.closest("label").firstChild.textContent.trim()}'의 JSON 형식이 올바르지 않습니다.`, true); return; }
      } else out[el.name] = el.value.trim();
    }
    if (!await App.yes("설정 저장", "바꾼 설정을 저장합니다. 새로 만드는 복사본·상품명·다음 등록부터 적용됩니다 (각 칸의 '적용' 참고).", { label: "저장" })) return;
    try {
      await App.api("/api/settings", { json: out });
      $("#save-msg").textContent = "저장했습니다 ✓";
      App.toast("저장했습니다. 새로 만드는 복사본·상품명·다음 등록부터 적용됩니다 (각 칸의 '적용' 참고)");
      await App.refreshState();
    } catch (e) { App.toast(e.message, true); }
  },
});
