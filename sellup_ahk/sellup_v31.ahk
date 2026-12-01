#Requires AutoHotkey v2.0
#SingleInstance Force
CoordMode "Pixel", "Screen"
CoordMode "Mouse", "Screen"
SetTitleMatchMode 2
SendMode "Event"
SetKeyDelay 40, 40
SetMouseDelay 60

; ==========================================================
;  셀업(SmartSellUp) 상품 자동 수집 v31  (v8 기반)
;  ---------------------------------------------------------
;  수집 동작은 v8 과 같은 순서(주소 이동 → CAPTURE 찾기 → 대기 → 고정 오프셋 클릭 →
;  중복팝업 No)이고, 주소 이동 뒤 "새 페이지로 바뀌었는지" 확인하는 단계가 추가됐습니다.
;
;  조작 창
;   · 스토어 목록 : 스토어별 모은 주소 / 완료 / 실패 / 남음 / 상태
;     체크한 스토어만 작업합니다
;   · 수집 시작   : 주소가 없는 스토어만 주소를 모으고, 남은 상품을 수집
;                   (이미 모은 스토어는 다시 모으지 않고 바로 이어서 수집)
;   · 주소만 모으기 : 수집 없이 주소만 모음
;   · "이미 모은 스토어도 주소 다시 모으기" 를 켜면 신상품을 추가로 모음
;   · 속도 3단계 : 기본은 v8 과 같은 대기시간. 셀업은 상품 하나를 받는 데 6초쯤 걸리므로
;     그보다 빨리 누르면 버려진다 (그래서 v8 보다 빠른 단계는 두지 않음)
;   · 네이버 로그인이 풀리면 경고음을 내고 멈춰서 기다림
;   · 셀업 엑셀로 검증 : 셀업에서 내려받은 엑셀과 맞춰 보고, 완료로 적혔지만
;     셀업에 없는 상품을 다시 수집 대상으로 돌림
;   · 새 페이지로 바뀐 것(창 제목)을 확인한 뒤에만 버튼을 누름
;   · 속도 줄 끝의 [이동 · 대기 · 클릭후] 는 상품 하나에서 각 구간에 걸린 평균 초
;
;  파일 (같은 폴더)
;   - img\capture.png , img\armed.png   (v8 에서 쓰던 그대로)
;   - stores.txt            스토어 목록과 체크 상태
;   - urls.txt              모은 상품 주소 전체
;   - done_urls.txt         수집했거나 중복으로 건너뛴 주소 (다시 안 들어감)
;   - fail_urls.txt         실패한 주소 (다시 시도하려면 이 파일을 지움)
;   - harvested_stores.txt  스토어별 주소 모은 기록
;
;  셀업 화면으로 수집 확인 (권장)
;   마우스를 셀업 오른쪽 아래 기록 창('상품정보 수집완료' 가 찍히는 곳)에 올려놓고 F7
;   이후에는 버튼을 누른 뒤, 그 상품 번호가 셀업 기록 창에 수집완료로 찍힌 것을
;   확인하고 다음 상품으로 넘어갑니다.
;
;  단축키
;   F1 수집 시작 / F2 즉시 종료 / F3 단발 테스트·셀업 인식 판별 / F4 일시정지·계속
;   F7 셀업 기록 창 지정 (마우스를 기록 창에 올리고)
;
;  미리 이동 (실험)
;   조작 창에서 켜면, A 상품의 확인을 기다리는 동안 B 상품 페이지를 미리 열어 둡니다.
; ==========================================================

; ---------- 경로 ----------
IMGDIR    := A_ScriptDir "\img\"
URLFILE   := A_ScriptDir "\urls.txt"
LOGFILE   := A_ScriptDir "\log.txt"
DONEFILE  := A_ScriptDir "\done_urls.txt"
FAILFILE  := A_ScriptDir "\fail_urls.txt"
STOREFILE := A_ScriptDir "\stores.txt"
HARVFILE  := A_ScriptDir "\harvested_stores.txt"

; ---------- 수집 설정 (v8 과 같은 값) ----------
TOL       := 25       ; 이미지 허용오차. 못 찾으면 45~60
LOAD_WAIT := 30000    ; 페이지 로딩 최대 대기 ms
POLL_MS   := 120      ; ARMED 폴링 간격 ms
USE_CLICK := true     ; true=버튼 클릭 / false=Alt+C 키전송
CLICK_OFF_X := 45     ; 클릭 지점 = 이미지 좌상단에서 이만큼 이동한 곳
CLICK_OFF_Y := 20
DUP_YES   := false    ; 중복팝업 : true=등록(Yes) / false=건너뜀(No)
DUP_TITLE := "기등록 상품 확인"
MAX_CONSEC := 3       ; 연속 실패 몇 회에 쉬어갈지

; ---------- 속도 단계 ----------
; 조작 창의 "속도" 에서 고릅니다. 숫자를 바꾸면 그 단계의 속도가 바뀝니다.
;   1,2 상품간격(최소,최대)   3 ARMED 본 뒤 대기   4 클릭 후 감시 최대
;   5 새 페이지에 CAPTURE 버튼이 보인 뒤 클릭까지 대기  ← 누락이 많으면 이 값을 올릴 것
;   6,7,8 주소 입력 대기 (^l, ^a, ^v 뒤)
;   9 키 입력 간격            10 ARMED 이미지 확인 (1=함, 0=안 함)
PRESETS := [
    [6000, 10000, 2000, 8000, 1800, 300, 150, 300, 40, 1],   ; 1 아주 안전 : v8 보다 느림 (상품당 약 13초)
    [3000,  6000, 1500, 8000, 1200, 300, 150, 300, 40, 1],   ; 2 안전 : v8 과 같은 대기시간 (상품당 약 9초)  ← 기본
    [2000,  3500, 1500, 6000, 1200, 300, 150, 300, 40, 1]    ; 3 조금 빠름 : 간격만 조금 줄임 (상품당 약 7초)
]
GAP_MIN := 0, GAP_MAX := 0, ARMED_EXTRA := 0, WATCH_MS := 0, SETTLE := 0
NAV1 := 0, NAV2 := 0, NAV3 := 0, KEYD := 40, USE_ARMED := 1

; ---------- 이미지 탐색 범위 ----------
; 버튼을 한 번 찾은 뒤에는 그 주변만 찾습니다 (창 전체를 훑는 것보다 훨씬 빠름).
; 주변에서 못 찾으면 창 전체를 다시 찾습니다.
USE_REGION := true
REGION_PAD := 160
lastX := 0
lastY := 0

; ---------- 셀업 화면으로 수집 확인 ----------
; 셀업 오른쪽 아래 기록 창에는 상품이 들어올 때마다
;     url: https://smartstore.naver.com/스토어/products/번호
;     상품명: ...
;     상품정보 수집완료
; 가 찍힌다. 버튼을 누른 뒤 "지금 연 상품의 번호" 가 이 기록 창에 찍힐 때까지 기다린다.
; 번호로 확인하므로 셀업 반영이 늦거나 엇박으로 들어와도 밀리지 않는다.
;
;   준비 : 마우스를 셀업의 기록 창(수집완료가 찍히는 곳) 위에 올려놓고 F7
;
;   url   = 기록 창에 이 상품 번호가 찍혔는지 본다  ← 가장 정확 (F7 로 설정)
;   count / text / pixel = 기록 창을 읽을 수 없을 때의 대안 (F3 으로 판별)
;   none  = 확인 안 함
INIFILE := A_ScriptDir "\sellup_settings.ini"
VERIFY_MODE := "none"
VERIFY_WAIT := 15000   ; 클릭 후 셀업에 반영되기를 기다리는 최대 ms (셀업 반영이 늦을 수 있어 넉넉히)
QUIET_MS    := 1200    ; text/pixel 방식 : 변화가 멈춘 뒤 이만큼 잠잠해야 다음 상품으로
QUIET_MAX   := 8000    ; 잠잠해지기를 기다리는 최대 ms
sellupHwnd := 0
counterCtl := ""       ; count 방식에서 개수를 읽는 컨트롤 이름
LOG_SRC := ""          ; url 방식에서 기록 창 글자를 읽는 경로 : win(일반 창 글자) / uia(접근성)
uia := 0               ; UI 자동화 객체
logEl := 0             ; 기록 창 요소 (uia)
logRX := 0.85          ; 기록 창 위치 (셀업 창 안에서의 비율) — F7 때 저장
logRY := 0.88
logLevel := 0          ; 마우스 아래 요소에서 몇 단계 위가 기록 창인지
dupSeen := false       ; 중복 팝업을 닫았는지 (미리 이동 방식에서 앞 상품의 것인지 가리는 데 씀)
lastNavMs := 0
logReadMs := 0         ; 기록 창을 한 번 읽는 데 걸린 시간
cfN := 0, cfSum := 0   ; 누른 뒤 셀업에 수집완료가 찍히기까지 걸린 시간 (개수, 합계 ms)
aheadRetried := Map()  ; 미확인이라 목록 뒤에 한 번 다시 넣은 주소

; ---------- 미리 이동 (실험) ----------
; A 상품의 버튼을 누른 뒤 셀업에 수집완료가 찍히기를 기다리는 동안 B 상품 페이지를 미리 열어 둔다.
; A 가 확인되면 곧바로 B 의 버튼을 누른다. 조작 창의 "미리 이동" 을 켜면 동작한다.
; ※ 버튼을 누른 직후 페이지를 떠나면 수집이 안 될 수 있어, 누른 뒤 최소 DWELL_MS 는 그 페이지에 머문다.
;   켠 뒤 누락(미확인)이 늘면 이 값을 올릴 것.
DWELL_MS := 700

; ---------- 기록 창을 맨 아래로 ----------
; 셀업 기록 창이 맨 아래까지 내려가 있지 않으면 새로 찍힌 줄이 읽히지 않는다.
; 수집을 시작할 때, 그리고 SCROLL_AFTER 가 지나도 확인이 안 될 때 마우스 휠로 기록 창을 맨 아래로 내린다.
; (마우스가 잠깐 셀업 기록 창으로 갔다가 제자리로 돌아온다. 셀업 기록 창이 화면에 보이는 상태여야 한다)
SCROLL_AFTER := 8000

; ---------- 상품 번호 확인 (url 방식) : 기다리지 않고 나중에 맞춰 보기 ----------
; 버튼을 누른 뒤 셀업 기록을 기다리며 멈추지 않는다. 수집은 속도 단계대로 계속 진행하고,
; 셀업 기록 창은 틈틈이 읽어서 "누른 상품의 번호가 수집완료로 찍혔는지" 를 나중에 맞춰 본다.
;   · 찍힌 것이 확인된 상품만 완료로 적는다
;   · CONFIRM_TIMEOUT 안에 안 찍힌 상품은 목록 맨 뒤에 다시 넣어 한 번 더 수집한다
;     (실제로는 들어갔는데 못 읽은 경우라면 중복 팝업이 떠서 완료 처리된다)
;   · 두 번째에도 안 찍히면 실패로 기록한다
CONFIRM_TIMEOUT := 60000   ; 누른 뒤 이 시간 안에 기록에 안 찍히면 미확인으로 본다 (ms)
LOG_TAIL := 60000          ; 기록 창 글자의 끝에서 이만큼만 살핀다 (글자 수)
LOG_MIN_GAP := 2000        ; 기록 창을 읽는 최소 간격 ms (읽는 데 오래 걸리면 자동으로 더 띄움)

; ---------- 페이지 전환 확인 ----------
; 주소를 치고 Enter 를 눌러도 새 페이지가 뜨기 전까지는 이전 상품 화면과 노란 버튼이 그대로 남아 있다.
; 그때 누르면 아무것도 수집되지 않는다 (v31 까지 누락의 원인).
; 크롬 창 제목이 새 상품 이름으로 바뀐 것을 확인한 다음에만 버튼을 찾는다.
PAGE_WAIT := 6000      ; 제목이 바뀌기를 기다리는 최대 ms
PAGE_FALLBACK := 1500  ; 끝내 안 바뀌면(이름이 같은 상품 등) 이만큼 기다리고 진행

; 셀업 엑셀(.xlsx) 안에서 수집URL 을 뽑는 파워셸 스크립트 ("셀업 엑셀로 검증" 버튼이 사용)
VERIFY_PS := "
(
param([string]$xlsx, [string]$outFile)
Add-Type -AssemblyName System.IO.Compression.FileSystem
$pat = '>(https://(?:smartstore|brand)\.naver\.com/[A-Za-z0-9_\-]+/products/\d+)<'
$set = New-Object 'System.Collections.Generic.HashSet[string]'
$zip = [System.IO.Compression.ZipFile]::OpenRead($xlsx)
foreach ($e in $zip.Entries) {
  if ($e.FullName -ne 'xl/sharedStrings.xml' -and $e.FullName -notlike 'xl/worksheets/*.xml') { continue }
  $rd = New-Object System.IO.StreamReader($e.Open(), [System.Text.Encoding]::UTF8)
  $buf = New-Object char[] 1048576
  $tail = ''
  while (($n = $rd.Read($buf, 0, $buf.Length)) -gt 0) {
    $t = $tail + (New-Object string($buf, 0, $n))
    foreach ($m in [regex]::Matches($t, $pat)) { [void]$set.Add($m.Groups[1].Value) }
    if ($t.Length -gt 400) { $tail = $t.Substring($t.Length - 400) } else { $tail = $t }
  }
  $rd.Close()
}
$zip.Dispose()
[System.IO.File]::WriteAllLines($outFile, [string[]]@($set))
)"

; ---------- 연속 실패 시 휴식 ----------
REST_MIN  := 10       ; 쉬는 시간(분)
MAX_RESTS := 3        ; 쉬고 재개해도 계속 실패하면 이 횟수에서 멈춤

; ---------- 스토어 주소 모으기 ----------
LIST_WAIT := 4500         ; 전체상품 목록 페이지를 연 뒤 스크립트를 넣기 전 대기 ms
HARVEST_MAX_MIN := 180    ; 한 스토어 주소 모으기 최대 대기(분)

; 스토어의 전체상품 목록 페이지 안에서 실행되는 스크립트.
; 화면을 끝까지 내려 상품 링크를 읽고, 아래쪽 페이지 번호(없으면 "다음")를 눌러 다음 쪽으로 넘긴다.
; 목록이 실제로 바뀐 것을 확인한 뒤 다시 읽는다. 끝나면 화면을 주소 목록으로 바꾼다.
; (주소의 page= 값만 바꿔 받으면 네이버가 항상 1쪽을 돌려줘서 80개에서 멈춘다)
; ※ 주소창으로 실행하므로 큰따옴표, 백틱, #, %, // 주석을 쓰면 안 됩니다
HARVEST_JS := "
(
(async () => {
  const store = location.pathname.split('/')[1];
  if (!store) { document.title = 'HARVEST_FAIL no-store'; return; }
  const MAX_PAGE = 3000;
  const ids = new Set();
  const sleep = ms => new Promise(s => setTimeout(s, ms));
  window.__stop = false;
  window.stopHarvest = () => { window.__stop = true; };
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;top:10px;right:10px;z-index:999999;background:black;'
    + 'color:lime;padding:14px 18px;font:13px monospace;border-radius:8px;'
    + 'white-space:pre;line-height:1.6;max-width:380px';
  document.body.appendChild(box);
  const scan = () => {
    const out = [];
    document.querySelectorAll('a[href*=products]').forEach(a => {
      const m = (a.getAttribute('href') || '').match(/\/products\/(\d{6,})/);
      if (m && out.indexOf(m[1]) < 0) out.push(m[1]);
    });
    return out;
  };
  const scrollAll = async () => {
    let prev = -1;
    for (let i = 0; i < 60; i++) {
      window.scrollBy(0, 2500);
      await sleep(300);
      const h = document.body.scrollHeight;
      const atEnd = window.innerHeight + window.scrollY >= h - 80;
      if (h === prev && atEnd) break;
      prev = h;
    }
  };
  const visible = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const lowest = list => list.sort((a, b) => b.getBoundingClientRect().top - a.getBoundingClientRect().top)[0];
  const inCard = e => { const li = e.closest('li'); return li && li.querySelector('a[href*=products]'); };
  const clickPage = n => {
    const cands = [...document.querySelectorAll('a, button')].filter(e => !inCard(e) && visible(e));
    let el = lowest(cands.filter(e => (e.innerText || '').trim() === String(n)));
    if (el) { el.click(); return true; }
    el = lowest(cands.filter(e => (e.innerText || '').trim() === '다음' || e.getAttribute('aria-label') === '다음'));
    if (el && el.getAttribute('aria-disabled') !== 'true' && !el.disabled) { el.click(); return true; }
    return false;
  };
  let total = 0;
  const tm = (document.body.innerText || '').match(/총\s*([\d,]+)\s*개/);
  if (tm) total = parseInt(tm[1].replace(/,/g, ''), 10);
  let page = 1, empty = 0, stopReason = '';
  const t0 = Date.now();
  document.title = 'HARVEST start';
  while (page <= MAX_PAGE) {
    if (window.__stop) { stopReason = 'user-stop'; break; }
    await scrollAll();
    const cur = scan();
    if (cur.length === 0) { stopReason = page + 'p empty INCOMPLETE'; break; }
    const before = ids.size;
    cur.forEach(id => ids.add(id));
    const gain = ids.size - before;
    const mins = ((Date.now() - t0) / 60000).toFixed(1);
    box.textContent = page + 'p\n+' + gain + ' (links ' + cur.length + ')\n'
      + 'total ' + ids.size + ' / ' + total + '\n' + mins + 'min';
    document.title = 'HARVEST ' + page + 'p / ' + ids.size;
    if (gain === 0) {
      if (++empty >= 3) { stopReason = page + 'p no-new (done)'; break; }
    } else {
      empty = 0;
    }
    if (window.__stop) { stopReason = 'user-stop'; break; }
    const sig = cur.join(',');
    window.scrollTo(0, document.body.scrollHeight);
    await sleep(700);
    if (!clickPage(page + 1)) { stopReason = 'last page ' + page; break; }
    let changed = false;
    for (let i = 0; i < 40; i++) {
      await sleep(500);
      const now = scan();
      if (now.length && now.join(',') !== sig) { changed = true; break; }
    }
    if (!changed) { stopReason = (page + 1) + 'p not loaded INCOMPLETE'; break; }
    await sleep(700 + Math.random() * 500);
    page++;
  }
  if (!stopReason) stopReason = 'max page INCOMPLETE';
  const list = [...ids].map(id => location.origin + '/' + store + '/products/' + id);
  const pre = document.createElement('pre');
  pre.textContent = 'HARVEST_RESULT ' + list.length + ' / store-total ' + total + ' / ' + stopReason + '\n' + list.join('\n');
  document.body.innerHTML = '';
  document.body.appendChild(pre);
  document.title = 'HARVEST_DONE ' + list.length;
})(); void 0
)"

; ---------- 상태 ----------
browserHwnd := 0
urls := []
running := false
paused := false
stopReq := false
logLines := []
jobStores := []     ; 이번에 작업할 스토어
jobMode := "run"    ; "run" = 주소 모으기 + 수집 / "harvest" = 주소만
stats := Map()      ; 스토어 → {total, done, fail}  (urls.txt / done_urls.txt / fail_urls.txt 에서 계산)
harv := Map()       ; 스토어 → {n, date, state}     (harvested_stores.txt)
note := Map()       ; 스토어 → 지금 진행 중인 작업 표시

statStart := 0
statDone := 0
statDup := 0
statFail := 0
statArmed := 0
phN := 0, phNav := 0, phLoad := 0, phWatch := 0   ; 구간별 소요시간 합계 (속도 진단용)
statNoTitle := 0    ; 창 제목이 안 바뀌어 고정 대기로 넘어간 횟수

; ==========================================================
;  조작 창
; ==========================================================
ui := Gui("+AlwaysOnTop", "셀업 자동 수집 v31")
ui.SetFont("s9", "Malgun Gothic")
ui.MarginX := 10
ui.MarginY := 8

ui.Add("Text", "Section", "스토어 목록  (체크한 스토어만 작업합니다)")
lv := ui.Add("ListView", "xs w570 r9 Checked Grid", ["스토어", "모은 주소", "완료", "실패", "남음", "상태"])
lv.ModifyCol(1, 185)
lv.ModifyCol(2, "62 Integer")
lv.ModifyCol(3, "55 Integer")
lv.ModifyCol(4, "45 Integer")
lv.ModifyCol(5, "55 Integer")
lv.ModifyCol(6, 145)

ui.Add("Text", "xs y+8", "스토어 추가 (주소를 붙여넣기, 여러 줄 가능)")
edAdd  := ui.Add("Edit", "xs w330 r2 -Wrap")
btnAdd := ui.Add("Button", "x+6 w74 h38", "추가")
btnDel := ui.Add("Button", "x+6 w74 h38", "선택 삭제")
btnAll := ui.Add("Button", "x+6 w74 h38", "전체 체크")

ui.Add("Text", "xs y+10", "속도")
ddSpeed := ui.Add("DropDownList", "x+8 yp-3 w150 Choose2", ["아주 안전", "안전 (v8 과 동일)", "조금 빠름"])
chkRe   := ui.Add("Checkbox", "x+14 yp+3", "이미 모은 스토어도 주소 다시 모으기 (신상품 추가)")
txtVerify := ui.Add("Text", "xs y+8 w570 cBlue", "")
chkVerify := ui.Add("Checkbox", "xs y+6", "셀업 기록 창으로 확인하며 진행 (실험, F7 설정 필요)  — 끄면 v8 방식 그대로. 누락은 '셀업 엑셀로 검증' 으로 확인")

btnStart := ui.Add("Button", "xs y+10 w128 h32", "▶ 수집 시작 (F1)")
btnHarv  := ui.Add("Button", "x+6 w100 h32", "주소만 모으기")
btnVerify := ui.Add("Button", "x+6 w128 h32", "셀업 엑셀로 검증")
btnPause := ui.Add("Button", "x+6 w100 h32", "⏸ 일시정지")
btnStop  := ui.Add("Button", "x+6 w90 h32", "■ 중단")

ui.SetFont("s10 bold")
txtStage := ui.Add("Text", "xs y+12 w570", "대기 중")
ui.SetFont("s9 norm")
barProg  := ui.Add("Progress", "xs w570 h14")
txtCount := ui.Add("Text", "xs w570", "")
txtSpeed := ui.Add("Text", "xs w570", "")
txtItem  := ui.Add("Text", "xs w570 cGray", "")
edLog    := ui.Add("Edit", "xs w570 r7 ReadOnly -Wrap")

btnStart.OnEvent("Click", (*) => StartRun(false, "run"))
btnHarv.OnEvent("Click", (*) => StartRun(false, "harvest"))
btnPause.OnEvent("Click", (*) => TogglePause())
btnStop.OnEvent("Click", (*) => RequestStop())
btnVerify.OnEvent("Click", (*) => VerifyExcel())
btnAdd.OnEvent("Click", (*) => AddStores())
btnDel.OnEvent("Click", (*) => DelStores())
btnAll.OnEvent("Click", (*) => ToggleAll())
ui.OnEvent("Close", (*) => ExitApp())
OnExit((*) => SaveStores())

InitStores()
InitSellup()
ui.Show("x10 y10 NoActivate")
Say("준비 완료. 셀업 크롬 창에서 네이버 로그인 후 스토어를 체크하고 시작하세요.")

; ==========================================================
;  단축키
; ==========================================================
F1:: StartRun(true, "run")
F2:: ExitApp
F4:: TogglePause()

; F7 : 마우스가 올라가 있는 곳을 셀업의 기록 창으로 지정하고, 글자를 읽을 수 있는지 바로 판별
F7:: {
    global sellupHwnd, VERIFY_MODE, LOG_SRC, logEl, logRX, logRY, logLevel

    MouseGetPos &mx, &my, &h
    if (!h || h = ui.Hwnd || WinGetProcessName("ahk_id " h) = "chrome.exe") {
        MsgBox("마우스를 셀업의 기록 창(오른쪽 아래, '상품정보 수집완료' 가 찍히는 곳) 위에 올려놓고 F7 을 눌러 주세요.", , 262144)
        return
    }
    sellupHwnd := h
    WinGetPos(&wx, &wy, &ww, &wh, "ahk_id " h)
    logRX := Round((mx - wx) / ww, 4)
    logRY := Round((my - wy) / wh, 4)
    IniWrite WinGetProcessName("ahk_id " h), INIFILE, "sellup", "exe"
    IniWrite WinGetClass("ahk_id " h), INIFILE, "sellup", "class"
    IniWrite logRX, INIFILE, "sellup", "logx"
    IniWrite logRY, INIFILE, "sellup", "logy"

    src := ""
    diag := "`n[F7 진단] 마우스 " mx "," my "  창 안 비율 " logRX "," logRY "`n"

    ; 1) 일반 창 글자로 읽히는가
    wtxt := ""
    try wtxt := WinGetText("ahk_id " h)
    diag .= "win text 길이 " StrLen(wtxt) " / 수집완료 " (InStr(wtxt, "수집완료") ? "있음" : "없음") "`n"
    if (InStr(wtxt, "수집완료") || InStr(wtxt, "/products/"))
        src := "win"

    ; 2) 접근성(UI 자동화)으로 읽히는가 : 마우스 아래 요소부터 위로 올라가며 확인
    if (src = "" && UiaInit()) {
        el := UiaFromPoint(mx, my)
        diag .= "uia 요소 " (el ? "찾음" : "못 찾음") "`n"
        lv := 0
        while (el && lv <= 4) {
            t := UiaText(el)
            diag .= "  단계 " lv " : 종류 " UiaInt(el, 30003) " 클래스 [" UiaProp(el, 30012) "] 글자길이 " StrLen(t)
                  . " / 수집완료 " (InStr(t, "수집완료") ? "있음" : "없음") " / 앞부분 [" SubStr(StrReplace(t, "`n", " "), 1, 60) "]`n"
            if (InStr(t, "수집완료") || InStr(t, "/products/")) {
                logEl := el
                logLevel := lv
                src := "uia"
                break
            }
            el := UiaParent(el)
            lv++
        }
    } else if (src = "") {
        diag .= "uia 초기화 실패`n"
    }

    ; 3) 글자를 못 읽으면 : 기록 창 영역만 잘라 화면이 바뀌는지로 확인 (창 전체는 다른 곳이 계속 변해서 못 씀)
    pixOk := false
    if (src = "") {
        a := SigRegion()
        Sleep 1200
        b := SigRegion()
        pixOk := (a != 0 && a = b)
        diag .= "기록 창 영역 화면 : " (pixOk ? "안정 (사용 가능)" : "가만히 있어도 변함 또는 읽기 실패") " " a " / " b "`n"
    }

    DumpSellup()
    FileAppend diag, A_ScriptDir "\sellup_inspect.txt", "UTF-8"

    if (src = "" && pixOk) {
        VERIFY_MODE := "logpix"
        IniWrite "logpix", INIFILE, "sellup", "mode"
        ShowVerify()
        Say("셀업 기록 창 : 글자는 못 읽음 → 기록 창 화면 변화로 확인")
        MsgBox("셀업 기록 창의 글자는 읽지 못했지만, 기록 창 부분의 화면이 바뀌는 것으로 확인할 수 있습니다.`n`n"
             . "버튼을 누른 뒤 기록 창에 새 줄이 찍힐 때까지 기다렸다가 다음 상품으로 넘어갑니다.`n`n"
             . "(상품 번호까지 정확히 확인하려면 폴더의 sellup_inspect.txt 를 보내 주세요)", , 262144)
        return
    }

    if (src != "") {
        VERIFY_MODE := "url"
        LOG_SRC := src
        IniWrite "url", INIFILE, "sellup", "mode"
        IniWrite src, INIFILE, "sellup", "src"
        IniWrite logLevel, INIFILE, "sellup", "level"
        ShowVerify()
        Say("셀업 기록 창 인식 성공 (" src ")")
        MsgBox("셀업 기록 창을 읽을 수 있습니다.`n`n"
             . "앞으로 버튼을 누른 뒤, 지금 연 상품의 번호가 셀업 기록 창에`n"
             . "'수집완료' 로 찍힌 것을 확인하고 다음 상품으로 넘어갑니다.`n"
             . "셀업 반영이 늦어도 밀리지 않습니다.", , 262144)
    } else {
        ShowVerify()
        Say("셀업 기록 창을 읽지 못함 → sellup_inspect.txt 를 보내 주세요")
        MsgBox("셀업 기록 창의 글자를 읽지 못했습니다.`n`n"
             . "확인할 것`n"
             . "· 마우스가 기록 창(수집완료 글자가 있는 곳) 위에 있었는지`n"
             . "· 기록 창에 '수집완료' 가 한 줄이라도 찍혀 있는지 (없으면 상품 하나를 직접 수집한 뒤 다시)`n`n"
             . "그래도 안 되면 폴더의 sellup_inspect.txt 를 보내 주세요.", , 262144)
    }
}

; F3 : 단발 테스트. 셀업 창이 지정돼 있으면 수집이 셀업에서 어떻게 감지되는지도 판별한다
F3:: {
    global browserHwnd, VERIFY_MODE, counterCtl
    browserHwnd := WinGetID("A")
    if (browserHwnd = ui.Hwnd || browserHwnd = sellupHwnd) {
        MsgBox("캡처 브라우저(크롬)의 상품 페이지를 클릭한 다음 F3 을 눌러 주세요.", , 262144)
        return
    }
    ApplyPreset(ddSpeed.Value)
    SetKeyDelay KEYD, KEYD

    pos := FindImage("capture.png")
    if !pos {
        MsgBox("CAPTURE 버튼을 못 찾았습니다.`n크롬 줌 100%, CAPTURE 상태인지 확인하세요.", , 262144)
        return
    }

    if (chkVerify.Value && (VERIFY_MODE = "url" || VERIFY_MODE = "logpix") && SellupOk()) {
        PrepareSellupLog()
        cur := ReadAddressBar()
        FocusBrowser()
        t := A_TickCount
        r := CaptureByTok(pos, 0, cur)
        sec := Round((A_TickCount - t) / 1000, 1)
        msg := (r = 2) ? "셀업에서 확인됨 (" sec "초 걸림). 정상입니다."
             : (r = 3) ? "이미 수집된 상품이라 중복 팝업이 떴습니다 (정상 처리)."
             : "셀업에서 확인되지 않았습니다 (" sec "초).`n셀업에 실제로 들어갔는데도 이렇게 나오면 sellup_inspect.txt 를 보내 주세요."
        MsgBox("단발 테스트 (" (VERIFY_MODE = "url" ? "상품 번호 확인" : "기록 창 화면 확인") ")`n`n" msg, , 262144)
        return
    }

    if !SellupOk() {
        DoCapture(CenterOf(pos, "capture.png"))
        WatchArmed(3000)
        MsgBox("수집을 실행했습니다. 셀업에 들어왔는지 확인하세요.`n`n"
             . "셀업 화면으로 자동 확인하려면 셀업 본체 창을 클릭하고 F7 을 먼저 눌러 주세요.`n"
             . "(셀업 창이 최소화돼 있으면 안 됩니다)", , 262144)
        return
    }

    ; 가만히 있을 때도 셀업 화면이 변하는지 (변하면 그 방식은 못 씀)
    t0 := SigText()
    p0 := SigPix()
    Sleep 1500
    t1 := SigText()
    p1 := SigPix()
    snap0 := SnapControls()

    DoCapture(CenterOf(pos, "capture.png"))

    ; 셀업 반영이 늦을 수 있으므로 최대 20초 지켜본다
    chgT := false
    chgP := false
    dup := false
    counter := ""
    first := 0
    endT := A_TickCount + 20000
    while (A_TickCount < endT) {
        if HandleDupPopup(0) {
            dup := true
            break
        }
        if (!chgT && SigText() != t1)
            chgT := true
        if (!chgP && SigPix() != p1)
            chgP := true
        if ((chgT || chgP) && !first)
            first := A_TickCount
        ; 숫자가 정확히 1 늘어난 컨트롤 = 상품 개수
        counter := FindCounter(snap0, SnapControls())
        if (counter != "")
            break
        ; 변화는 있었는데 6초가 지나도 개수 컨트롤이 안 보이면 그만 본다
        if (first && A_TickCount - first > 6000)
            break
        Sleep 250
    }
    DumpSellup("sellup_inspect_after.txt")
    if dup {
        MsgBox("이미 수집된 상품이라 중복 팝업이 떴습니다.`n아직 수집하지 않은 상품 페이지에서 다시 F3 을 눌러 주세요.", , 262144)
        return
    }

    noisyT := (t0 != t1)
    noisyP := (p0 != p1)
    mode := "none"
    if (counter != "")
        mode := "count"
    else if (chgT && !noisyT)
        mode := "text"
    else if (chgP && !noisyP)
        mode := "pixel"
    VERIFY_MODE := mode
    counterCtl := counter
    IniWrite mode, INIFILE, "sellup", "mode"
    IniWrite counter, INIFILE, "sellup", "counter"
    ShowVerify()

    msg := "셀업 화면 인식 결과`n`n"
         . "· 상품 개수 (1 증가) : " . (counter != "" ? "찾음 [" counter "]" : "못 찾음") . "`n"
         . "· 글자 변화 : " . (chgT ? "감지됨" : "없음") . (noisyT ? "  (가만히 있어도 변해서 못 씀)" : "") . "`n"
         . "· 화면 변화 : " . (chgP ? "감지됨" : "없음") . (noisyP ? "  (가만히 있어도 변해서 못 씀)" : "") . "`n`n"
    if (mode = "count")
        msg .= "→ 셀업의 상품 개수가 1 늘어난 것을 확인하고 다음 상품으로 넘어갑니다.`n"
             . "셀업 반영이 늦어도 밀리지 않는 가장 정확한 방식입니다."
    else if (mode = "none")
        msg .= "셀업 화면으로는 수집 여부를 알 수 없습니다. 확인 없이 진행합니다.`n"
             . "폴더의 sellup_inspect.txt, sellup_inspect_after.txt 와 셀업 화면 캡처를 보내 주세요."
    else
        msg .= "→ " . (mode = "text" ? "글자 변화" : "화면 변화") . " 로 확인합니다.`n"
             . "이 방식은 '무언가 바뀜' 만 알 수 있어, 셀업 반영이 늦으면 앞 상품의 변화를`n"
             . "지금 상품 것으로 착각할 수 있습니다. 정확히 하려면 폴더의 sellup_inspect.txt,`n"
             . "sellup_inspect_after.txt 와 셀업 화면 캡처를 보내 주세요."
    Say("셀업 확인 방식 : " mode " [" counter "] (글자 " chgT "/" noisyT ", 화면 " chgP "/" noisyP ")")
    MsgBox(msg, , 262144)
}

; ==========================================================
;  스토어 목록 관리
; ==========================================================

; 시작할 때 : stores.txt, harvested_stores.txt, urls.txt 를 읽어 목록을 채운다
InitStores() {
    global harv

    ; 주소 모은 기록  (스토어 TAB 개수 TAB 날짜 TAB done|partial)
    harv := Map()
    if FileExist(HARVFILE) {
        for line in StrSplit(FileRead(HARVFILE, "UTF-8"), "`n", "`r") {
            p := StrSplit(line, "`t")
            if (p.Length < 1 || Trim(p[1]) = "")
                continue
            h := {n: "", date: "", state: "done"}
            if (p.Length >= 2)
                h.n := p[2]
            if (p.Length >= 3)
                h.date := p[3]
            if (p.Length >= 4 && Trim(p[4]) != "")
                h.state := Trim(p[4])
            ; 5번째 칸이 2 가 아니면 v31 이전 방식(1쪽 80개만 읽힘)으로 모은 것 → 다시 모은다
            if !(p.Length >= 5 && Trim(p[5]) = "2")
                h.state := "partial"
            harv[Trim(p[1])] := h
        }
    }

    RefreshStats()

    lv.Opt("-Redraw")
    if FileExist(STOREFILE) {
        for line in StrSplit(FileRead(STOREFILE, "UTF-8"), "`n", "`r") {
            st := NormalizeStore(line)
            if (st = "" || RowOf(st))
                continue
            p := StrSplit(line, "`t")
            checked := !(p.Length >= 2 && Trim(p[2]) = "0")
            lv.Add(checked ? "Check" : "", StrReplace(st, "https://"))
        }
    } else {
        ; 처음 실행 : urls.txt 에 이미 들어 있는 스토어를 목록에 올린다
        for st, v in stats
            lv.Add("Check", StrReplace(st, "https://"))
    }
    lv.Opt("+Redraw")
    UpdateAllRows()
}

; urls.txt 를 스토어별로 세고, 그중 완료(done)·실패(fail) 개수를 구한다
RefreshStats() {
    global stats

    stats := Map()
    done := LoadLines(DONEFILE, false)
    fail := LoadLines(FAILFILE, false)
    seen := Map()

    if !FileExist(URLFILE)
        return

    for line in StrSplit(FileRead(URLFILE, "UTF-8"), "`n", "`r") {
        line := Trim(line)
        p := InStr(line, "/products/")
        if (!p || seen.Has(line))
            continue
        seen[line] := true
        st := SubStr(line, 1, p - 1)
        if !stats.Has(st)
            stats[st] := {total: 0, done: 0, fail: 0}
        v := stats[st]
        v.total++
        if done.Has(line)
            v.done++
        else if fail.Has(line)
            v.fail++
    }
}

StatOf(store) {
    if !stats.Has(store)
        stats[store] := {total: 0, done: 0, fail: 0}
    return stats[store]
}

RowOf(store) {
    name := StrReplace(store, "https://")
    loop lv.GetCount() {
        if (lv.GetText(A_Index, 1) = name)
            return A_Index
    }
    return 0
}

StatusText(store) {
    if (note.Has(store) && note[store] != "")
        return note[store]

    v := StatOf(store)
    left := v.total - v.done - v.fail

    if (harv.Has(store) && harv[store].state = "partial")
        return "주소 일부만 모음 (중단됨)"
    if (v.total = 0)
        return "주소 없음"
    if (left = 0)
        return "수집 완료"
    if (v.done + v.fail > 0)
        return "이어하기 가능"
    if harv.Has(store)
        return "주소 모음 " SubStr(harv[store].date, 6)
    return "주소 모음"
}

UpdateRow(store) {
    r := RowOf(store)
    if !r
        return
    v := StatOf(store)
    lv.Modify(r, "Col2", v.total, v.done, v.fail, v.total - v.done - v.fail, StatusText(store))
}

UpdateAllRows() {
    loop lv.GetCount()
        UpdateRow("https://" lv.GetText(A_Index, 1))
}

AddStores() {
    added := 0
    for st in ParseStores(edAdd.Value) {
        if RowOf(st)
            continue
        lv.Add("Check", StrReplace(st, "https://"))
        UpdateRow(st)
        added++
    }
    edAdd.Value := ""
    SaveStores()
    if !added
        Say("추가할 새 스토어 주소가 없습니다 (smartstore.naver.com/... 형태인지 확인)")
}

; 목록에서만 뺀다. 모아 둔 주소와 수집 기록 파일은 그대로 둔다
DelStores() {
    rows := []
    r := 0
    while (r := lv.GetNext(r))
        rows.Push(r)
    if (rows.Length = 0) {
        Say("삭제할 스토어 줄을 먼저 클릭해서 선택하세요")
        return
    }
    loop rows.Length
        lv.Delete(rows[rows.Length - A_Index + 1])
    SaveStores()
}

ToggleAll() {
    static on := false
    on := !on
    lv.Modify(0, on ? "Check" : "-Check")
    btnAll.Text := on ? "전체 해제" : "전체 체크"
}

CheckedStores() {
    out := []
    r := 0
    while (r := lv.GetNext(r, "Checked"))
        out.Push("https://" lv.GetText(r, 1))
    return out
}

SaveStores() {
    buf := ""
    loop lv.GetCount() {
        isChecked := (lv.GetNext(A_Index - 1, "Checked") = A_Index)
        buf .= "https://" lv.GetText(A_Index, 1) "`t" (isChecked ? 1 : 0) "`n"
    }
    try FileDelete STOREFILE
    if (buf != "")
        FileAppend buf, STOREFILE, "UTF-8"
}

SaveHarv() {
    buf := ""
    for st, h in harv
        buf .= st "`t" h.n "`t" h.date "`t" h.state "`t2`n"
    try FileDelete HARVFILE
    if (buf != "")
        FileAppend buf, HARVFILE, "UTF-8"
}

; ==========================================================
;  셀업 엑셀로 검증
;   셀업에서 내려받은 엑셀의 "수집URL" 과 done_urls.txt 를 맞춰 본다.
;   · 완료로 적혀 있는데 셀업에 없는 주소 → done_urls.txt 에서 빼서 다시 수집 대상으로
;   · 셀업에 있는데 완료에 없는 주소     → 완료로 추가 (다시 들어가지 않게)
;   엑셀에 한 건도 없는 스토어는 건드리지 않는다 (일부만 내보낸 엑셀 대비)
; ==========================================================
VerifyExcel() {
    if running {
        Say("작업 중에는 검증할 수 없습니다. 중단한 뒤 눌러 주세요.")
        return
    }

    ui.Opt("+OwnDialogs")
    path := FileSelect(1, , "셀업에서 내려받은 엑셀 파일을 고르세요", "엑셀 (*.xlsx)")
    if (path = "")
        return

    ps  := A_Temp "\sellup_verify.ps1"
    out := A_Temp "\sellup_captured.txt"
    try FileDelete ps
    try FileDelete out
    FileAppend VERIFY_PS, ps, "UTF-8"

    SetStage("엑셀 읽는 중...")
    try RunWait('powershell.exe -NoProfile -ExecutionPolicy Bypass -File "' ps '" "' path '" "' out '"', , "Hide")
    cap := LoadLines(out, false)
    if (cap.Count = 0) {
        SetStage("대기 중")
        Say("엑셀에서 수집URL 을 찾지 못했습니다. 셀업에서 내려받은 .xlsx 파일인지 확인하세요.")
        return
    }

    ; 엑셀에 들어 있는 스토어
    capStores := Map()
    for u, _ in cap
        capStores[SubStr(u, 1, InStr(u, "/products/") - 1)] := true

    ; 완료 목록을 다시 쓴다
    kept := Map()
    buf := ""
    missing := 0
    if FileExist(DONEFILE) {
        for line in StrSplit(FileRead(DONEFILE, "UTF-8"), "`n", "`r") {
            line := Trim(line)
            if (line = "" || kept.Has(line))
                continue
            st := SubStr(line, 1, InStr(line, "/products/") - 1)
            if (capStores.Has(st) && !cap.Has(line)) {
                missing++
                continue
            }
            kept[line] := true
            buf .= line "`n"
        }
    }
    added := 0
    for u, _ in cap {
        if !kept.Has(u) {
            kept[u] := true
            buf .= u "`n"
            added++
        }
    }

    if FileExist(DONEFILE)
        FileCopy DONEFILE, A_ScriptDir "\done_urls_backup.txt", true
    try FileDelete DONEFILE
    FileAppend buf, DONEFILE, "UTF-8"

    RefreshStats()
    UpdateAllRows()
    SetStage("검증 완료")
    Say("=== 검증 : 셀업 엑셀 " cap.Count "개 / 누락 " missing "개를 다시 수집 대상으로 / 완료에 추가 " added "개 ===")
    Say("이전 완료 목록은 done_urls_backup.txt 에 보관했습니다. 수집 시작을 누르면 누락분을 다시 수집합니다.")
}

; ==========================================================
;  시작 / 일시정지 / 중단
; ==========================================================
StartRun(fromHotkey, mode) {
    global browserHwnd, running, paused, stopReq, jobStores, jobMode
    global statStart, statDone, statDup, statFail, statArmed

    if running
        return

    jobStores := CheckedStores()
    if (jobStores.Length = 0) {
        MsgBox("작업할 스토어를 체크해 주세요.", , 262144)
        return
    }
    jobMode := mode

    ; 어느 크롬 창에서 작업할지 정한다
    hwnd := 0
    if fromHotkey {
        a := WinExist("A")
        if (a && a != ui.Hwnd)
            hwnd := a
    }
    if !hwnd {
        ; 조작 창 버튼으로 시작한 경우 : 가장 최근에 쓴 크롬 창
        for h in WinGetList("ahk_exe chrome.exe") {
            if (WinGetTitle("ahk_id " h) != "") {
                hwnd := h
                break
            }
        }
    }
    if !hwnd {
        MsgBox("크롬 창을 찾지 못했습니다.`n셀업 크롬 창을 클릭한 다음 F1 을 눌러 주세요.", , 262144)
        return
    }
    browserHwnd := hwnd

    SaveStores()
    ApplyPreset(ddSpeed.Value)

    running := true
    paused := false
    stopReq := false
    statStart := 0
    statDone := 0, statDup := 0, statFail := 0, statArmed := 0
    btnPause.Text := "⏸ 일시정지"

    WinGetPos &bx, &by, &bw, &bh, "ahk_id " browserHwnd
    Say("=== " (mode = "run" ? "수집 시작" : "주소만 모으기") " / 스토어 " jobStores.Length "곳 / 속도 " ddSpeed.Text
      . " / 창 '" SubStr(WinGetTitle("ahk_id " browserHwnd), 1, 30) "' " bx "," by " " bw "x" bh " ===")

    PrepareSellupLog()
    SetTimer RunAll, -50
}

TogglePause() {
    global paused
    if !running
        return
    paused := !paused
    btnPause.Text := paused ? "▶ 계속" : "⏸ 일시정지"
    Say(paused ? "일시정지 (지금 하던 상품까지 처리하고 멈춥니다)" : "계속")
}

RequestStop() {
    global stopReq, paused
    if !running
        return
    stopReq := true
    paused := false
    Say("중단 요청 (지금 하던 것까지 처리하고 멈춥니다. 진행 상황은 저장됩니다)")
}

ApplyPreset(n) {
    global GAP_MIN, GAP_MAX, ARMED_EXTRA, WATCH_MS, SETTLE, NAV1, NAV2, NAV3, KEYD, USE_ARMED
    p := PRESETS[n]
    GAP_MIN := p[1], GAP_MAX := p[2], ARMED_EXTRA := p[3], WATCH_MS := p[4]
    SETTLE := p[5], NAV1 := p[6], NAV2 := p[7], NAV3 := p[8]
    KEYD := p[9], USE_ARMED := p[10]
}

; 일시정지 중이면 풀릴 때까지 기다린다. 중단 요청이면 false
Gate() {
    while (paused && !stopReq)
        Sleep 150
    return !stopReq
}

; 일시정지/중단을 살피며 기다린다. 중단 요청이면 false
Wait(ms) {
    endT := A_TickCount + ms
    while (A_TickCount < endT) {
        if !Gate()
            return false
        Sleep Max(10, Min(100, endT - A_TickCount))
    }
    return !stopReq
}

; ==========================================================
;  전체 흐름 : 체크한 스토어마다  (필요하면) 주소 모으기 → 상품 수집
; ==========================================================
RunAll() {
    global running, phN, phNav, phLoad, phWatch, statNoTitle

    SetKeyDelay KEYD, KEYD
    phN := 0, phNav := 0, phLoad := 0, phWatch := 0, statNoTitle := 0

    try {
        known := LoadLines(URLFILE, false)

        ; urls.txt 가 줄바꿈 없이 끝났으면 새 주소가 이어 붙지 않게 줄바꿈 추가
        if FileExist(URLFILE) {
            t := FileRead(URLFILE, "UTF-8")
            if (t != "" && SubStr(t, -1) != "`n")
                FileAppend "`n", URLFILE, "UTF-8"
        }

        for store in jobStores {
            if !Gate()
                break

            ; 주소를 모아야 하는 경우 : 아직 주소가 없음 / 지난번에 모으다 중단됨 / "다시 모으기" 체크
            v := StatOf(store)
            need := false
            if chkRe.Value
                need := true
            else if (v.total = 0)
                need := true
            else if (harv.Has(store) && harv[store].state = "partial")
                need := true

            if need {
                HarvestStore(store, known)
                note[store] := ""
                UpdateRow(store)
                if stopReq
                    break
            } else if (jobMode = "harvest") {
                Say("[목록] " StoreName(store) " : 이미 모은 주소 " v.total "개 사용 (다시 모으려면 체크박스를 켜세요)")
            }

            if (jobMode = "run")
                CollectStore(store)
        }
    } catch as e {
        Say("오류 : " e.Message " (줄 " e.Line ")")
    }

    running := false
    for st in jobStores
        note[st] := ""
    RefreshStats()
    UpdateAllRows()
    SetStage(stopReq ? "중단됨 (다시 시작하면 이어서 합니다)" : "완료")
    txtItem.Text := ""
    Say("=== " (stopReq ? "중단" : "완료") " : 수집 " statDone " / 중복 " statDup " / 실패 " statFail
      . " / 제목 미확인 " statNoTitle " ===")
    if !stopReq
        SoundBeep 880, 300
}

; 한 스토어에서 아직 안 한 상품을 모두 수집
CollectStore(store) {
    global statStart

    LoadUrls(store)
    if (urls.Length = 0) {
        Say(StoreName(store) " : 남은 상품 없음")
        return
    }
    if !statStart
        statStart := A_TickCount
    Say("수집 시작 (" StoreName(store) ") : 남은 " urls.Length "개")
    note[store] := "수집 중"
    UpdateRow(store)
    if (chkVerify.Value && (VERIFY_MODE = "url" || VERIFY_MODE = "logpix") && SellupOk()) {
        Say("누른 상품이 셀업에 수집완료로 찍힌 것을 확인한 뒤에만 다음 상품을 누릅니다 (기다리는 동안 다음 페이지를 미리 엶)")
        RunLoopAhead(store)
    } else {
        if chkVerify.Value
            Say("셀업 기록 창이 설정되지 않아(F7) v8 방식으로 수집합니다")
        RunLoop(store)
    }
    note[store] := ""
    UpdateRow(store)
}

; urls.txt 에서 이 스토어 주소 중 done_urls.txt, fail_urls.txt 에 없는 것만 urls 에 담는다
LoadUrls(store) {
    global urls

    urls := []
    done := LoadLines(DONEFILE, false)
    fail := LoadLines(FAILFILE, false)
    seen := Map()
    prefix := store "/products/"

    if !FileExist(URLFILE)
        return

    for line in StrSplit(FileRead(URLFILE, "UTF-8"), "`n", "`r") {
        line := Trim(line)
        if (SubStr(line, 1, StrLen(prefix)) != prefix)
            continue
        if (seen.Has(line) || done.Has(line) || fail.Has(line))
            continue
        seen[line] := true
        urls.Push(line)
    }
}

; 파일의 각 줄을 Map 의 키로. firstCol=true 면 탭 앞부분만 키로 쓴다
LoadLines(path, firstCol) {
    m := Map()
    if !FileExist(path)
        return m
    for line in StrSplit(FileRead(path, "UTF-8"), "`n", "`r") {
        if (Trim(line) = "")
            continue
        if firstCol
            line := StrSplit(line, "`t")[1]
        m[Trim(line)] := true
    }
    return m
}

ParseStores(text) {
    out := []
    seen := Map()
    for line in StrSplit(text, "`n", "`r") {
        s := NormalizeStore(line)
        if (s != "" && !seen.Has(s)) {
            seen[s] := true
            out.Push(s)
        }
    }
    return out
}

; 어떤 형태의 주소든 https://smartstore.naver.com/<스토어명> 으로 정리. 인식 못 하면 ""
NormalizeStore(line) {
    if RegExMatch(line, "i)(smartstore|brand)\.naver\.com/([A-Za-z0-9_\-]+)", &m)
        return "https://" StrLower(m[1]) ".naver.com/" m[2]
    return ""
}

StoreName(store) {
    return RegExReplace(store, ".*/")
}

; ==========================================================
;  상품 수집 (v8 RunLoop)
; ==========================================================
RunLoop(store) {
    global statDone, statDup, statFail, statArmed, stopReq

    label := StoreName(store)
    v := StatOf(store)
    consec := 0
    rests := 0
    waitingFails := []      ; 연속 실패 중인 주소 (차단인지 그 상품 문제인지 아직 모름)
    total := urls.Length
    i := 1

    while (i <= total) {
        if !Gate()
            break

        UpdateUI(label, i, total)
        r := Collect(urls[i], i)

        if (r = 0) {
            statFail++
            consec++
            waitingFails.Push(urls[i])
            Say(i " [실패] " urls[i])

            if (consec >= MAX_CONSEC) {
                rests++
                if (rests > MAX_RESTS) {
                    Say("=== 쉬고 재개해도 연속 실패. 멈춥니다 ===")
                    Say("캡챠·차단 화면, 셀업 수집 세션, 인터넷을 확인하세요")
                    SoundBeep 440, 600
                    stopReq := true
                    return
                }
                Say("=== 연속 " consec "회 실패. " REST_MIN "분 쉬고 같은 상품부터 재개 (" rests "/" MAX_RESTS ") ===")
                SetStage("연속 실패 → " REST_MIN "분 휴식 (" rests "/" MAX_RESTS ")")
                note[store] := "연속 실패 → 휴식 중"
                UpdateRow(store)
                SoundBeep 440, 300
                if !Wait(REST_MIN * 60000)
                    return
                note[store] := "수집 중"
                ; 차단이었을 수 있으니 실패한 상품부터 다시
                i -= consec - 1
                statFail -= consec
                consec := 0
                waitingFails := []
                continue
            }
        } else {
            ; 성공이 나왔으니 앞선 실패는 그 상품 자체의 문제 → 실패 목록에 기록
            for u in waitingFails {
                FileAppend u "`n", FAILFILE, "UTF-8"
                v.fail++
            }
            waitingFails := []
            consec := 0
            rests := 0

            if (r = 3)
                statDup++
            else {
                statDone++
                if (r = 2)
                    statArmed++
            }
            RecordDone(urls[i])
            v.done++
        }

        UpdateRow(store)
        i++
        UpdateUI(label, Min(i, total), total)
        if !Wait(Random(GAP_MIN, GAP_MAX))
            break
    }

    ; 끝까지 돌았을 때만 남은 실패를 확정 (중단이면 다음에 다시 시도)
    if (i > total) {
        for u in waitingFails {
            FileAppend u "`n", FAILFILE, "UTF-8"
            v.fail++
        }
    }
}

; 반환값 : 0=실패 / 1=수집실행(ARMED 미확인) / 2=ARMED 확인 / 3=중복이라 건너뜀
Collect(url, idx) {
    global phN, phNav, phLoad, phWatch

    t0 := A_TickCount
    pos := OpenPage(url, idx)
    if !pos
        return 0

    FocusBrowser()
    t2 := A_TickCount
    if (chkVerify.Value && VERIFY_MODE != "none" && SellupOk()) {
        r := CaptureVerified(pos, idx, url)
    } else {
        DoCapture(CenterOf(pos, "capture.png"))
        r := WatchAfterCapture(idx)
    }

    phN++
    phNav += lastNavMs
    phLoad += t2 - t0 - lastNavMs
    phWatch += A_TickCount - t2
    return r
}

; 상품 페이지를 열고 버튼을 누를 준비가 될 때까지 기다린다. 버튼 위치를 돌려준다 (실패하면 0)
OpenPage(url, idx) {
    global statNoTitle, lastNavMs, paused

    loop 3 {
        ; 늦게 뜬 중복 팝업이 남아 있으면 먼저 닫는다 (안 닫으면 이후 수집이 전부 무시됨)
        HandleDupPopup(idx)

        if !FocusBrowser()
            return 0

        oldTitle := WinGetTitle("ahk_id " browserHwnd)
        t0 := A_TickCount
        if !GotoUrl(url)
            return 0
        lastNavMs := A_TickCount - t0

        ; ★ 새 페이지로 실제로 바뀔 때까지 기다린다 (이전 페이지의 버튼을 누르지 않도록)
        if !WaitNewPage(oldTitle, PAGE_WAIT) {
            statNoTitle++
            WriteLog(idx " [정보] 창 제목이 바뀌지 않음 → " PAGE_FALLBACK "ms 대기 후 진행")
            Sleep PAGE_FALLBACK
        }

        ; 네이버 로그인이 풀려 로그인 화면으로 넘어갔으면 멈추고 기다린다
        if LoginLost() {
            Say("=== 네이버 로그인이 풀렸습니다. 크롬에서 다시 로그인한 뒤 '계속' (F4) 을 누르세요 ===")
            SetStage("로그인 필요 → 로그인 후 계속(F4)")
            loop 3 {
                SoundBeep 700, 250
                Sleep 150
            }
            paused := true
            btnPause.Text := "▶ 계속"
            if !Gate()
                return 0
            continue
        }

        if !WaitImage("capture.png", LOAD_WAIT) {
            Say(idx " [경고] 로딩 확인 실패 → 재시도")
            Sleep 2000
            continue
        }
        Sleep SETTLE

        if HandleDupPopup(idx)
            FocusBrowser()

        pos := FindImage("capture.png")
        if !pos {
            WriteLog(idx " [경고] 클릭 직전 버튼 소실 → 다시 기다림")
            if !WaitImage("capture.png", 5000)
                continue
            Sleep SETTLE
            pos := FindImage("capture.png")
            if !pos
                continue
        }
        return pos
    }
    return 0
}

; 지금 크롬에 떠 있는 것이 네이버 로그인 화면인가
LoginLost() {
    t := WinGetTitle("ahk_id " browserHwnd)
    return (InStr(t, "네이버 : 로그인") || InStr(t, "NAVER : Sign in") || InStr(t, "nid.naver.com")) ? true : false
}

; 주소창의 현재 주소 (F3 테스트용)
ReadAddressBar() {
    A_Clipboard := ""
    Send "^l"
    Sleep 300
    Send "^c"
    if !ClipWait(2)
        return ""
    return A_Clipboard
}

; 크롬 창 제목이 이전 상품과 다른 "진짜 제목" 으로 바뀔 때까지 기다린다.
; 로딩 중에는 제목 자리에 주소(smartstore.naver.com/...)가 보이므로 그것은 건너뛴다.
WaitNewPage(oldTitle, ms) {
    endT := A_TickCount + ms
    while (A_TickCount < endT) {
        t := WinGetTitle("ahk_id " browserHwnd)
        if (t != "" && t != oldTitle && !InStr(t, "naver.com/") && !InStr(t, "제목 없음") && !InStr(t, "Untitled"))
            return true
        Sleep 40
    }
    return false
}

DoCapture(c) {
    if USE_CLICK
        Click c[1], c[2]
    else
        SendInput "!c"
}

WatchAfterCapture(idx) {
    seen := false
    endT := A_TickCount + WATCH_MS

    while (A_TickCount < endT) {
        if HandleDupPopup(idx) {
            FocusBrowser()
            Sleep 300
            ; No(건너뜀) 모드면 ARMED 가 안 뜨므로 더 기다릴 필요 없음
            if !DUP_YES
                return 3
            endT := A_TickCount + 3000
            continue
        }
        if !USE_ARMED {
            ; ARMED 확인 안 함 : 중복 팝업만 짧게 살핀다
            Sleep 50
            continue
        }
        if !seen && FindImage("armed.png", false) {
            seen := true
            endT := A_TickCount + ARMED_EXTRA
        }
        Sleep POLL_MS
    }

    if (USE_ARMED && !seen)
        Say(idx " [정보] ARMED 미포착")

    return seen ? 2 : 1
}

WatchArmed(ms) {
    endT := A_TickCount + ms
    while (A_TickCount < endT) {
        if FindImage("armed.png")
            return true
        Sleep POLL_MS
    }
    return false
}

GotoUrl(url) {
    A_Clipboard := url
    if !ClipWait(2)
        return false
    Send "^l"
    Sleep NAV1
    Send "^a"
    Sleep NAV2
    Send "^v"
    Sleep NAV3
    Send "{Enter}"
    return true
}

HandleDupPopup(idx) {
    global dupSeen
    if !WinExist(DUP_TITLE)
        return false

    hwnd := WinExist(DUP_TITLE)
    WinActivate "ahk_id " hwnd
    Sleep 300

    btn := DUP_YES ? "Yes" : "No"
    ok := false
    try {
        ControlClick btn, "ahk_id " hwnd
        ok := true
    }
    if !ok {
        try ControlClick (DUP_YES ? "Button1" : "Button2"), "ahk_id " hwnd
    }
    Sleep 900

    if WinExist(DUP_TITLE) {
        WinGetPos &px, &py, &pw, &ph, "ahk_id " hwnd
        Click px + pw * (DUP_YES ? 0.63 : 0.85), py + ph * 0.83
        Sleep 800
    }

    WriteLog(idx " [중복팝업] " btn)
    dupSeen := true
    return true
}

; 이미지 좌상단 좌표 + 오프셋 = 클릭 지점
CenterOf(pos, file) {
    return [pos[1] + CLICK_OFF_X, pos[2] + CLICK_OFF_Y]
}

FocusBrowser() {
    global stopReq
    if !WinExist("ahk_id " browserHwnd) {
        Say("=== 크롬 창이 사라짐. 멈춥니다 (셀업 수집 세션이 끊겼을 수 있음) ===")
        SoundBeep 440, 600
        stopReq := true
        return false
    }
    if WinGetMinMax("ahk_id " browserHwnd) = -1
        WinRestore "ahk_id " browserHwnd
    if WinActive("ahk_id " browserHwnd)
        return true
    WinActivate "ahk_id " browserHwnd
    if !WinWaitActive("ahk_id " browserHwnd, , 5)
        return false
    Sleep 300
    return true
}

; allowFull=false 면 주변에서 못 찾았을 때 창 전체를 다시 찾지 않는다 (ARMED 처럼 없는 게 보통인 경우)
FindImage(file, allowFull := true) {
    global lastX, lastY

    if browserHwnd && WinExist("ahk_id " browserHwnd) {
        WinGetPos &x, &y, &w, &h, "ahk_id " browserHwnd
        x1 := x, y1 := y, x2 := x + w, y2 := y + h
    } else {
        x1 := SysGet(76), y1 := SysGet(77)
        x2 := x1 + SysGet(78), y2 := y1 + SysGet(79)
    }

    try {
        ; 1) 지난번에 찾은 위치 주변
        if (USE_REGION && (lastX || lastY)) {
            rx1 := Max(x1, lastX - REGION_PAD), ry1 := Max(y1, lastY - REGION_PAD)
            rx2 := Min(x2, lastX + REGION_PAD * 2), ry2 := Min(y2, lastY + REGION_PAD)
            if ImageSearch(&fx, &fy, rx1, ry1, rx2, ry2, "*" TOL " " IMGDIR file)
                return [fx, fy]
            if !allowFull
                return 0
        }
        ; 2) 창 전체
        if ImageSearch(&fx, &fy, x1, y1, x2, y2, "*" TOL " " IMGDIR file) {
            if InStr(file, "capture") {
                lastX := fx
                lastY := fy
            }
            return [fx, fy]
        }
    } catch as e {
        MsgBox("이미지 파일 오류: " file "`n" e.Message "`n`nimg 폴더에 capture.png, armed.png 가 있는지 확인하세요.", , 262144)
        ExitApp
    }
    return 0
}

WaitImage(file, timeout) {
    endT := A_TickCount + timeout
    while (A_TickCount < endT) {
        if FindImage(file)
            return true
        Sleep 80
    }
    return false
}

; ==========================================================
;  스토어 전체 상품 주소 모으기
;   1) 스토어의 전체상품 목록 페이지를 연다
;   2) 주소창에 javascript:<HARVEST_JS> 를 넣어 페이지 안에서 실행한다
;      스크립트가 화면 아래 페이지 번호를 눌러 가며 끝 쪽까지 상품 링크를 읽는다
;      진행 상황은 탭 제목(HARVEST 12p / 960)에 표시되고 스토어 목록의 "상태" 칸에 보인다
;   3) 제목이 HARVEST_DONE 이 되면 화면이 주소 목록으로 바뀌어 있으므로
;      전체 복사해서 urls.txt 에 추가한다
;   · 도중에 중단을 누르면 그때까지 모은 주소를 저장하고 "일부만 모음" 으로 기록한다
;  성공하면 true
; ==========================================================
HarvestStore(store, known) {
    SetStage("주소 모으는 중 : " StoreName(store))
    barProg.Value := 0
    note[store] := "주소 모으는 중"
    UpdateRow(store)
    Say("[목록] " store " 주소 모으기 시작")

    if !FocusBrowser()
        return false
    if !GotoUrl(store "/category/ALL?st=RECENT&dt=IMAGE&page=1&size=80")
        return false
    if !Wait(LIST_WAIT)
        return false

    ; ---- 스크립트 실행 ----
    ; 크롬은 붙여넣은 글자 맨 앞의 javascript: 를 지우므로 그 부분만 직접 입력한다
    js := RegExReplace(HARVEST_JS, "\R", " ")
    FocusBrowser()
    A_Clipboard := js
    if !ClipWait(2)
        return false
    Send "^l"
    Sleep 300
    SendText "javascript:"
    Sleep 200
    Send "^v"
    Sleep 400
    Send "{Enter}"

    ; ---- 시작 확인 ----
    if !WaitTitle("HARVEST", 15000) {
        if stopReq
            return false
        ; 자동 실행이 안 되면 사람이 콘솔에 붙여넣을 수 있게 한다
        A_Clipboard := js
        Say("[목록] 스크립트 자동 실행 실패")
        Say("→ 크롬에서 F12 > Console 에 Ctrl+V, Enter 를 해 주세요 (5분 대기)")
        SetStage("직접 실행 필요 : F12 > Console > Ctrl+V > Enter")
        note[store] := "직접 실행 필요 (F12)"
        UpdateRow(store)
        SoundBeep 660, 400
        if !WaitTitle("HARVEST", 300000) {
            Say("[목록] " StoreName(store) " : 스크립트가 실행되지 않아 건너뜁니다")
            return false
        }
        SetStage("주소 모으는 중 : " StoreName(store))
    }

    ; ---- 끝날 때까지 대기 ----
    endT := A_TickCount + HARVEST_MAX_MIN * 60000
    stopSent := false
    loop {
        title := WinGetTitle("ahk_id " browserHwnd)
        if InStr(title, "HARVEST_DONE")
            break
        if InStr(title, "HARVEST_FAIL") {
            Say("[목록] " store " : " title)
            return false
        }
        if (A_TickCount > endT) {
            Say("[목록] " store " : 제한 시간 안에 끝나지 않음")
            return false
        }

        ; 중단 요청 : 페이지의 스크립트를 멈춰 그때까지 모은 주소를 받아 온다
        if (stopReq && !stopSent) {
            stopSent := true
            endT := A_TickCount + 90000
            Say("[목록] 중단 요청 → 지금까지 모은 주소를 저장합니다")
            if FocusBrowser() {
                Send "^l"
                Sleep 300
                SendText "javascript:window.stopHarvest()"
                Sleep 200
                Send "{Delete}"
                Send "{Enter}"
            }
        }

        if RegExMatch(title, "HARVEST\s+(\d+)p\s*/\s*(\d+)", &m) {
            note[store] := "모으는 중 " m[1] "쪽 · " m[2] "개"
            txtItem.Text := note[store]
            UpdateRow(store)
        }
        Sleep 500
    }
    Sleep 500

    ; ---- 결과 복사 (화면은 주소 목록 글자뿐이라 아무 데나 눌러도 안전) ----
    txt := ""
    loop 3 {
        if WinExist("ahk_id " browserHwnd)
            WinActivate "ahk_id " browserHwnd
        Sleep 300
        pt := SafePoint()
        Click pt[1], pt[2]
        Sleep 300
        A_Clipboard := ""
        Send "^a"
        Sleep 200
        Send "^c"
        if (ClipWait(20) && InStr(A_Clipboard, "HARVEST_RESULT")) {
            txt := A_Clipboard
            break
        }
        Sleep 1000
    }
    if (txt = "") {
        Say("[목록] " store " : 결과 복사 실패")
        return false
    }

    added := 0
    found := 0
    buf := ""
    for line in StrSplit(txt, "`n", "`r") {
        line := Trim(line)
        if !InStr(line, "/products/")
            continue
        found++
        if !known.Has(line) {
            known[line] := true
            buf .= line "`n"
            added++
        }
    }
    if (buf != "")
        FileAppend buf, URLFILE, "UTF-8"

    partial := (InStr(txt, "user-stop") || InStr(txt, "INCOMPLETE")) ? true : false
    summary := ""
    if RegExMatch(txt, "HARVEST_RESULT[^\r\n]*", &sm)
        summary := sm[0]
    v := StatOf(store)
    v.total += added
    if (found > 0 || partial) {
        harv[store] := {n: found, date: FormatTime(A_Now, "yyyy-MM-dd HH:mm"), state: partial ? "partial" : "done"}
        SaveHarv()
    }

    Say("[목록] " StoreName(store) (partial ? " 중단 (일부 저장)" : " 완료") " : 상품 " found "개, 신규 " added "개")
    WriteLog("[목록] " summary)
    if RegExMatch(summary, "store-total (\d+)", &sm) {
        if (sm[1] > 0)
            Say("[목록] 스토어 표시 전체상품 " sm[1] "개 중 " found "개 모음")
    }
    txtItem.Text := ""
    return found > 0
}

; 크롬 창 안에서 조작 창에 가려지지 않은 지점
SafePoint() {
    WinGetPos &wx, &wy, &ww, &wh, "ahk_id " browserHwnd
    ui.GetPos(&gx, &gy, &gw, &gh)
    for c in [[0.5, 0.5], [0.75, 0.5], [0.5, 0.8], [0.25, 0.7], [0.8, 0.3]] {
        x := wx + Round(ww * c[1])
        y := wy + Round(wh * c[2])
        if !(x >= gx && x <= gx + gw && y >= gy && y <= gy + gh)
            return [x, y]
    }
    return [wx + ww // 2, wy + wh // 2]
}

; 크롬 창 제목에 글자가 나타날 때까지 기다린다
WaitTitle(needle, ms) {
    endT := A_TickCount + ms
    while (A_TickCount < endT) {
        if stopReq
            return false
        if InStr(WinGetTitle("ahk_id " browserHwnd), needle)
            return true
        Sleep 300
    }
    return false
}

; ==========================================================
;  셀업 화면으로 수집 확인
; ==========================================================

; 시작할 때 : 지난번에 지정한 셀업 창을 다시 찾는다
InitSellup() {
    global sellupHwnd, VERIFY_MODE, counterCtl, LOG_SRC, logRX, logRY, logLevel
    LOG_SRC := IniRead(INIFILE, "sellup", "src", "")
    logRX := IniRead(INIFILE, "sellup", "logx", 0.85)
    logRY := IniRead(INIFILE, "sellup", "logy", 0.88)
    logLevel := IniRead(INIFILE, "sellup", "level", 0)
    VERIFY_MODE := IniRead(INIFILE, "sellup", "mode", "none")
    if (VERIFY_MODE = "url" && LOG_SRC = "")
        VERIFY_MODE := "none"
    counterCtl := IniRead(INIFILE, "sellup", "counter", "")
    if (VERIFY_MODE = "count" && counterCtl = "")
        VERIFY_MODE := "none"
    exe := IniRead(INIFILE, "sellup", "exe", "")
    cls := IniRead(INIFILE, "sellup", "class", "")
    if (exe != "") {
        ; 같은 프로그램의 창이 여러 개면 가장 큰 창을 본체로 본다
        best := 0
        bestArea := 0
        try {
            for h in WinGetList("ahk_exe " exe) {
                if (cls != "" && WinGetClass("ahk_id " h) != cls)
                    continue
                WinGetPos(&wx, &wy, &w, &hh, "ahk_id " h)
                if (w * hh > bestArea) {
                    bestArea := w * hh
                    best := h
                }
            }
        }
        sellupHwnd := best
    }
    ShowVerify()
}

ShowVerify() {
    if (!sellupHwnd || !WinExist("ahk_id " sellupHwnd))
        txtVerify.Text := "셀업 확인 : 꺼짐  —  켜려면 마우스를 셀업 기록 창(수집완료 찍히는 곳)에 올리고 F7"
    else if (VERIFY_MODE = "url")
        txtVerify.Text := "셀업 확인 : 켜짐 (상품 번호)  —  이 상품이 셀업에 수집완료로 찍힌 뒤에만 다음 상품을 누름"
    else if (VERIFY_MODE = "logpix")
        txtVerify.Text := "셀업 확인 : 켜짐 (기록 창 화면)  —  기록 창에 새 줄이 찍힌 것을 확인하고 다음으로"
    else if (VERIFY_MODE = "none")
        txtVerify.Text := "셀업 확인 : 꺼짐  —  마우스를 셀업 기록 창(수집완료 찍히는 곳)에 올리고 F7"
    else if (VERIFY_MODE = "count")
        txtVerify.Text := "셀업 확인 : 켜짐 (상품 개수)  —  셀업 개수가 1 늘어난 것을 확인하고 다음 상품으로"
    else
        txtVerify.Text := "셀업 확인 : 켜짐 (" (VERIFY_MODE = "text" ? "글자 변화" : "화면 변화")
            . ")  —  반영이 늦으면 밀릴 수 있음. 엑셀 검증을 함께 쓰세요"
}

; 셀업 창을 볼 수 있는 상태인지 (최소화돼 있으면 화면을 읽을 수 없음)
SellupOk() {
    static warned := false
    if (!sellupHwnd || !WinExist("ahk_id " sellupHwnd))
        return false
    if (WinGetMinMax("ahk_id " sellupHwnd) = -1) {
        if !warned {
            warned := true
            Say("셀업 창이 최소화돼 있어 확인을 건너뜁니다. 최소화를 풀어 주세요 (다른 창 뒤에 있는 것은 괜찮음)")
        }
        return false
    }
    warned := false
    return true
}

; 셀업 창에 보이는 글자 + 목록 줄 수
SigText() {
    s := ""
    try s := WinGetText("ahk_id " sellupHwnd)
    try {
        for c in WinGetControls("ahk_id " sellupHwnd) {
            if InStr(c, "ListView") {
                try s .= "|" c "=" ListViewGetContent("Count", c, "ahk_id " sellupHwnd)
            }
        }
    }
    return s
}

; 셀업 창 화면 전체의 체크섬 (PrintWindow 라 다른 창에 가려져 있어도 읽힌다)
SigPix() {
    hwnd := sellupHwnd
    w := 0
    h := 0
    try {
        WinGetPos(&wx, &wy, &w, &h, "ahk_id " hwnd)
    }
    if (w <= 0 || h <= 0)
        return 0

    hdc := DllCall("GetWindowDC", "Ptr", hwnd, "Ptr")
    mdc := DllCall("CreateCompatibleDC", "Ptr", hdc, "Ptr")
    bmp := DllCall("CreateCompatibleBitmap", "Ptr", hdc, "Int", w, "Int", h, "Ptr")
    old := DllCall("SelectObject", "Ptr", mdc, "Ptr", bmp, "Ptr")
    DllCall("PrintWindow", "Ptr", hwnd, "Ptr", mdc, "UInt", 2)
    DllCall("SelectObject", "Ptr", mdc, "Ptr", old, "Ptr")

    bi := Buffer(40, 0)
    NumPut("UInt", 40, bi, 0)
    NumPut("Int", w, bi, 4)
    NumPut("Int", -h, bi, 8)
    NumPut("UShort", 1, bi, 12)
    NumPut("UShort", 32, bi, 14)
    bits := Buffer(w * h * 4, 0)
    DllCall("GetDIBits", "Ptr", mdc, "Ptr", bmp, "UInt", 0, "UInt", h, "Ptr", bits, "Ptr", bi, "UInt", 0)
    crc := DllCall("ntdll\RtlComputeCrc32", "UInt", 0, "Ptr", bits, "UInt", bits.Size, "UInt")

    DllCall("DeleteObject", "Ptr", bmp)
    DllCall("DeleteDC", "Ptr", mdc)
    DllCall("ReleaseDC", "Ptr", hwnd, "Ptr", hdc)
    return crc
}

Sig() {
    return (VERIFY_MODE = "text") ? SigText() : SigPix()
}

; 셀업 창의 컨트롤별 값 (목록이면 줄 수, 아니면 글자)
SnapControls() {
    m := Map()
    try {
        for c in WinGetControls("ahk_id " sellupHwnd) {
            v := ""
            if InStr(c, "ListView") {
                try v := "LV:" ListViewGetContent("Count", c, "ahk_id " sellupHwnd)
            } else {
                try v := ControlGetText(c, "ahk_id " sellupHwnd)
            }
            m[c] := v
        }
    }
    return m
}

; 값에 숫자가 딱 하나 들어 있으면 그 숫자, 아니면 ""
NumOf(v) {
    v := StrReplace(v, ",")
    RegExReplace(v, "\d+", , &cnt)
    if (cnt != 1)
        return ""
    RegExMatch(v, "\d+", &m)
    return Integer(m[0])
}

; 수집 전/후를 비교해 숫자가 정확히 1 늘어난 컨트롤을 찾는다 (목록 줄 수를 우선)
FindCounter(a, b) {
    found := ""
    for name, v in b {
        if !a.Has(name)
            continue
        n0 := NumOf(a[name])
        n1 := NumOf(v)
        if (n0 = "" || n1 = "")
            continue
        if (n1 = n0 + 1) {
            if InStr(name, "ListView")
                return name
            if (found = "")
                found := name
        }
    }
    return found
}

; 지금 셀업의 상품 개수. 못 읽으면 ""
ReadCounter() {
    v := ""
    if InStr(counterCtl, "ListView") {
        try v := "LV:" ListViewGetContent("Count", counterCtl, "ahk_id " sellupHwnd)
    } else {
        try v := ControlGetText(counterCtl, "ahk_id " sellupHwnd)
    }
    return NumOf(v)
}

; 버튼을 누르고 셀업에 반영될 때까지 기다린다. 반영이 없으면 한 번 더 누른다.
; 반환값 : 0=셀업에서 확인 안 됨 / 2=확인됨 / 3=중복이라 건너뜀
CaptureVerified(pos, idx, url := "") {
    if (VERIFY_MODE = "url" || VERIFY_MODE = "logpix")
        return CaptureByTok(pos, idx, url)

    byCount := (VERIFY_MODE = "count")

    loop 2 {
        if byCount {
            c0 := ReadCounter()
            if (c0 = "") {
                byCount := false
                WriteLog(idx " [확인] 상품 개수를 읽지 못함 → 변화 감지로 대신 확인")
            }
        }
        if !byCount
            base := (VERIFY_MODE = "text" || VERIFY_MODE = "count") ? SigText() : SigPix()

        DoCapture(CenterOf(pos, "capture.png"))

        endT := A_TickCount + VERIFY_WAIT
        while (A_TickCount < endT) {
            if HandleDupPopup(idx) {
                FocusBrowser()
                return 3
            }
            if byCount {
                c1 := ReadCounter()
                if (c1 != "" && c1 > c0) {
                    if (c1 > c0 + 1)
                        WriteLog(idx " [확인] 개수가 " (c1 - c0) " 늘어남 (" c0 " → " c1 ")")
                    return 2
                }
            } else {
                now := (VERIFY_MODE = "text" || VERIFY_MODE = "count") ? SigText() : SigPix()
                if (now != base) {
                    ; 무언가 바뀜. 한 상품이 여러 번에 걸쳐 반영될 수 있으므로 잠잠해질 때까지 기다린다
                    WaitQuiet()
                    return 2
                }
            }
            Sleep 60
        }

        if (A_Index = 1) {
            WriteLog(idx " [확인] " (VERIFY_WAIT // 1000) "초 동안 셀업에 반영 없음 → 한 번 더 클릭")
            FocusBrowser()
            p := FindImage("capture.png")
            if p
                pos := p
        }
    }
    Say(idx " [미확인] 두 번 눌러도 셀업에 반영되지 않음")
    return 0
}

; ---------- url 방식 : 기록 창에 이 상품 번호가 찍혔는지 ----------

; 버튼을 누르고, 셀업 기록 창에 이 상품이 "수집완료" 로 찍힐 때까지 기다린다.
; 반환값 : 0=확인 안 됨 / 2=확인됨 / 3=중복이라 건너뜀
CaptureByUrl(pos, idx, url) {
    id := ""
    if RegExMatch(url, "/products/(\d+)", &m)
        id := m[1]

    ; 기록 창에 이미 찍혀 있는 상품이면(이번 세션에서 이미 수집) 누르면 중복 팝업이 뜬다
    if (id = "" || LogHas(id)) {
        DoCapture(CenterOf(pos, "capture.png"))
        return WatchAfterCapture(idx)
    }

    loop 2 {
        DoCapture(CenterOf(pos, "capture.png"))

        endT := A_TickCount + VERIFY_WAIT
        while (A_TickCount < endT) {
            if HandleDupPopup(idx) {
                FocusBrowser()
                return 3
            }
            if LogHas(id)
                return 2
            Sleep 120
        }

        if (A_Index = 1) {
            WriteLog(idx " [확인] " (VERIFY_WAIT // 1000) "초 동안 셀업 기록에 " id " 없음 → 한 번 더 클릭")
            FocusBrowser()
            p := FindImage("capture.png")
            if p
                pos := p
        }
    }
    Say(idx " [미확인] 두 번 눌러도 셀업 기록에 " id " 가 찍히지 않음")
    return 0
}

; 셀업 기록 창에 이 상품 번호가 있고, 그 뒤에 "수집완료" 가 찍혔는가
LogHas(id) {
    txt := SellupLog()
    if (txt = "")
        return false
    needle := "/products/" id
    p := InStr(txt, needle, , -1)
    if !p
        return false
    ; 번호가 더 긴 다른 상품의 앞부분과 겹친 것이면 제외
    nx := SubStr(txt, p + StrLen(needle), 1)
    if (nx != "" && IsDigit(nx))
        return false
    return InStr(txt, "수집완료", , p) ? true : false
}

; 셀업 기록 창의 글자
SellupLog() {
    global logReadMs
    t0 := A_TickCount
    t := ""
    if (LOG_SRC = "win") {
        try t := WinGetText("ahk_id " sellupHwnd)
    } else if (LOG_SRC = "uia" && logEl) {
        t := UiaText(logEl)
    }
    logReadMs := A_TickCount - t0
    return t
}

; 수집을 시작하기 직전 : uia 방식이면 기록 창 요소를 (다시) 잡아 둔다.
; 요소는 화면 좌표로 찾으므로 셀업 창을 잠깐 앞으로 꺼냈다가 진행한다.
PrepareSellupLog() {
    global logEl, VERIFY_MODE

    if (VERIFY_MODE != "url" || LOG_SRC != "uia")
        return
    if (logEl && UiaText(logEl) != "")
        return
    if (!SellupOk() || !UiaInit()) {
        Say("셀업 기록 창을 잡지 못해 이번 실행은 확인 없이 진행합니다 (마우스를 기록 창에 올리고 F7 을 다시)")
        VERIFY_MODE := "none"
        ShowVerify()
        return
    }

    WinActivate "ahk_id " sellupHwnd
    WinWaitActive "ahk_id " sellupHwnd, , 2
    Sleep 500
    WinGetPos(&wx, &wy, &ww, &wh, "ahk_id " sellupHwnd)
    el := UiaFromPoint(wx + Round(ww * logRX), wy + Round(wh * logRY))
    loop logLevel {
        if !el
            break
        el := UiaParent(el)
    }
    logEl := el
    if !logEl {
        Say("셀업 기록 창을 잡지 못해 이번 실행은 확인 없이 진행합니다 (마우스를 기록 창에 올리고 F7 을 다시)")
        VERIFY_MODE := "none"
        ShowVerify()
    }
}

; ---------- UI 자동화(접근성) : 일반 창 글자로 안 읽히는 프로그램용 ----------
UiaInit() {
    global uia
    if uia
        return true
    try {
        uia := ComObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", "{30cbe57d-d9d0-452a-ab13-7ac5ac4825ee}")
        return true
    } catch {
        uia := 0
        return false
    }
}

; 화면 좌표의 요소 (IUIAutomation::ElementFromPoint)
UiaFromPoint(x, y) {
    el := 0
    try {
        if (A_PtrSize = 8)
            ComCall(7, uia, "Int64", (y << 32) | (x & 0xFFFFFFFF), "Ptr*", &el)
        else
            ComCall(7, uia, "Int", x, "Int", y, "Ptr*", &el)
    }
    return el
}

; 부모 요소 (ControlViewWalker.GetParentElement)
UiaParent(el) {
    static walker := 0
    p := 0
    try {
        if !walker
            ComCall(14, uia, "Ptr*", &walker)
        ComCall(3, walker, "Ptr", el, "Ptr*", &p)
    }
    return p
}

; 글자 속성 (IUIAutomationElement::GetCurrentPropertyValue)
UiaProp(el, propId) {
    v := Buffer(24, 0)
    s := ""
    try {
        ComCall(10, el, "Int", propId, "Ptr", v)
        if (NumGet(v, 0, "UShort") = 8) {
            p := NumGet(v, 8, "Ptr")
            if p
                s := StrGet(p, "UTF-16")
        }
    }
    try DllCall("oleaut32\VariantClear", "Ptr", v)
    return s
}

; 숫자 속성
UiaInt(el, propId) {
    v := Buffer(24, 0)
    n := ""
    try {
        ComCall(10, el, "Int", propId, "Ptr", v)
        if (NumGet(v, 0, "UShort") = 3)
            n := NumGet(v, 8, "Int")
    }
    try DllCall("oleaut32\VariantClear", "Ptr", v)
    return n
}

; 문서 전체 글자 (TextPattern.DocumentRange.GetText)
UiaDocText(el) {
    s := ""
    unk := 0
    rng := 0
    bstr := 0
    try {
        ComCall(16, el, "Int", 10014, "Ptr*", &unk)
        if unk {
            tp := ComObjQuery(unk, "{32eba289-3583-42c9-9c59-3b6d9a1e9b6a}")
            ComCall(7, tp, "Ptr*", &rng)
            if rng {
                ComCall(12, rng, "Int", -1, "Ptr*", &bstr)
                if bstr
                    s := StrGet(bstr, "UTF-16")
            }
        }
    }
    if bstr
        try DllCall("oleaut32\SysFreeString", "Ptr", bstr)
    if rng
        try ObjRelease(rng)
    if unk
        try ObjRelease(unk)
    return s
}

; 요소의 글자 : 값 → 문서 글자 → 접근성 값 → 이름 순으로 시도하고, 통한 방법을 기억해 다음부터 그것만 쓴다
UiaText(el) {
    static best := 0
    if (best) {
        s := UiaTextBy(el, best)
        if (s != "")
            return s
    }
    loop 4 {
        s := UiaTextBy(el, A_Index)
        if (s != "") {
            if (el = logEl)
                best := A_Index
            return s
        }
    }
    return ""
}

UiaTextBy(el, n) {
    if (n = 1)
        return UiaProp(el, 30045)
    if (n = 2)
        return UiaDocText(el)
    if (n = 3)
        return UiaProp(el, 30093)
    return UiaProp(el, 30005)
}


; ---------- 확인 공통 : url(상품 번호) / logpix(기록 창 화면) ----------

; 버튼을 누르기 직전에 부른다. 나중에 ConfirmCheck 로 "이 상품이 들어갔는지" 를 묻는 표
ConfirmStart(url) {
    if (VERIFY_MODE = "url") {
        id := ""
        if RegExMatch(url, "/products/(\d+)", &m)
            id := m[1]
        return {kind: "url", id: id, sig: 0, already: (id = "" || LogHas(id))}
    }
    WaitQuietRegion()
    return {kind: "pix", id: "", sig: SigRegion(), already: false}
}

ConfirmCheck(tok) {
    if (tok.kind = "url")
        return LogHas(tok.id)
    if (SigRegion() != tok.sig) {
        WaitQuietRegion()
        return true
    }
    return false
}

; 버튼을 누르고 셀업에서 확인될 때까지 기다린다 (한 상품씩 차례로 하는 방식)
; 반환값 : 0=확인 안 됨 / 2=확인됨 / 3=중복이라 건너뜀
CaptureByTok(pos, idx, url) {
    global cfN, cfSum
    loop 2 {
        tok := ConfirmStart(url)
        if tok.already {
            ; 기록 창에 이미 찍혀 있는 상품(이번 세션에서 이미 수집) → 누르면 중복 팝업이 뜬다
            DoCapture(CenterOf(pos, "capture.png"))
            return WatchAfterCapture(idx)
        }

        DoCapture(CenterOf(pos, "capture.png"))
        tClick := A_TickCount
        scrolled := false

        endT := A_TickCount + VERIFY_WAIT
        while (A_TickCount < endT) {
            if HandleDupPopup(idx) {
                FocusBrowser()
                return 3
            }
            if ConfirmCheck(tok) {
                cfN++
                cfSum += A_TickCount - tClick
                return 2
            }
            if (!scrolled && A_TickCount - tClick > SCROLL_AFTER) {
                scrolled := true
                ScrollLogBottom()
            }
            Sleep 100
        }

        if (A_Index = 1) {
            WriteLog(idx " [확인] " (VERIFY_WAIT // 1000) "초 동안 셀업에 반영 없음 → 한 번 더 클릭")
            FocusBrowser()
            p := FindImage("capture.png")
            if p
                pos := p
        }
    }
    Say(idx " [미확인] 두 번 눌러도 셀업에 반영되지 않음")
    return 0
}

; ---------- 상품 번호 확인 : 기다리지 않는 방식 ----------
RunLoopAsync(store) {
    global statDone, statDup, statFail, stopReq, dupSeen, logReadMs

    label := StoreName(store)
    v := StatOf(store)
    pend := Map()       ; 상품 번호 → {url, t, reads} : 누르고 아직 기록에서 확인 못 한 상품
    seen := Map()       ; 기록 창에서 수집완료로 확인된 상품 번호
    retried := Map()    ; 한 번 다시 넣은 주소
    lastRead := 0
    reads := 0
    unconfStreak := 0
    loadFail := 0
    firstTotal := urls.Length
    i := 1

    ; 시작 전에 한 번 읽어 둔다 (읽는 데 걸리는 시간도 잰다)
    ReadLogInto(seen)
    lastRead := A_TickCount
    WriteLog("[기록창] 첫 읽기 " logReadMs "ms, 확인된 번호 " seen.Count "개")

    while (i <= urls.Length) {
        if !Gate()
            break

        UpdateUI(label, i, urls.Length)
        url := urls[i]
        id := ""
        if RegExMatch(url, "/products/(\d+)", &m)
            id := m[1]

        pos := OpenPage(url, i)
        if !pos {
            statFail++
            loadFail++
            Say(i " [실패] 페이지를 열지 못함 → 다음 실행 때 다시 시도  " url)
            if (loadFail >= MAX_CONSEC) {
                Say("=== 연속 " loadFail "회 페이지 열기 실패. " REST_MIN "분 쉬고 재개 ===")
                SetStage("연속 실패 → " REST_MIN "분 휴식")
                SoundBeep 440, 300
                if !Wait(REST_MIN * 60000)
                    break
                loadFail := 0
            }
            i++
            continue
        }
        loadFail := 0

        FocusBrowser()
        DoCapture(CenterOf(pos, "capture.png"))
        r := WatchAfterCapture(i)

        if (r = 3) {
            ; 중복 팝업 = 이미 셀업에 있는 상품
            statDup++
            RecordDone(url)
            v.done++
        } else if (id != "") {
            pend[id] := {url: url, t: A_TickCount, reads: 0}
        }

        ; 기록 창 읽기 : 속도를 해치지 않게 간격을 둔다
        if (A_TickCount - lastRead >= Max(LOG_MIN_GAP, logReadMs * 5)) {
            ReadLogInto(seen)
            lastRead := A_TickCount
            reads++
            unconfStreak := ResolvePending(pend, seen, retried, v, unconfStreak)
            if (Mod(reads, 20) = 0)
                WriteLog("[기록창] 읽기 " logReadMs "ms, 확인 대기 " pend.Count "개")
            if (unconfStreak >= 8) {
                Say("=== 연속 8개가 셀업 기록에서 확인되지 않음. 멈춥니다 ===")
                Say("셀업 수집 세션이 살아 있는지, 기록 창에 수집완료가 계속 찍히는지 확인하세요")
                SoundBeep 440, 600
                stopReq := true
                break
            }
        }

        UpdateRow(store)
        txtCount.Text := "수집 " statDone " · 중복 " statDup " · 실패 " statFail
            . " · 확인 대기 " pend.Count " · 남음 " (urls.Length - i)
        i++
        if !Wait(Random(GAP_MIN, GAP_MAX))
            break
    }

    ; 마지막에 누른 상품들이 기록에 찍힐 때까지 잠시 기다린다
    if (pend.Count) {
        SetStage("마지막 상품들의 셀업 반영을 확인하는 중...")
        endT := A_TickCount + CONFIRM_TIMEOUT
        while (pend.Count && A_TickCount < endT) {
            Sleep 1500
            ReadLogInto(seen)
            ; 여기서는 다시 넣지 않고 확인된 것만 완료 처리
            for id in KeysOf(pend) {
                if seen.Has(id) {
                    statDone++
                    RecordDone(pend[id].url)
                    v.done++
                    pend.Delete(id)
                }
            }
        }
        if (pend.Count)
            Say("확인되지 않은 " pend.Count "개는 완료로 적지 않았습니다 (다음 실행 때 다시 수집)")
    }
    if (urls.Length > firstTotal)
        WriteLog("[확인] 다시 수집한 상품 " (urls.Length - firstTotal) "개")
}

; 확인 대기 중인 상품을 기록과 맞춰 본다. 연속 미확인 수를 돌려준다
ResolvePending(pend, seen, retried, v, streak) {
    global statDone, statFail

    for id in KeysOf(pend) {
        p := pend[id]
        if seen.Has(id) {
            statDone++
            RecordDone(p.url)
            v.done++
            pend.Delete(id)
            streak := 0
            continue
        }
        p.reads++
        if (A_TickCount - p.t < CONFIRM_TIMEOUT || p.reads < 3)
            continue

        ; 시간 안에 기록에 안 찍힘
        pend.Delete(id)
        streak++
        if !retried.Has(p.url) {
            retried[p.url] := true
            urls.Push(p.url)
            WriteLog("[확인] 셀업 기록에 " id " 없음 → 목록 뒤에 다시 넣음")
        } else {
            statFail++
            v.fail++
            FileAppend p.url "`n", FAILFILE, "UTF-8"
            Say("[미확인] 두 번 수집해도 셀업 기록에 없음  " p.url)
        }
    }
    return streak
}

KeysOf(m) {
    out := []
    for k, _ in m
        out.Push(k)
    return out
}

; 셀업 기록 창을 읽어, 수집완료로 찍힌 상품 번호를 seen 에 모은다
ReadLogInto(seen) {
    global logReadMs

    txt := SellupLog()
    if (txt = "")
        return

    if (StrLen(txt) > LOG_TAIL)
        txt := SubStr(txt, -LOG_TAIL)

    ; "…/products/번호 … 수집완료" 한 덩어리씩 본다 (다음 /products/ 가 나오기 전까지가 한 상품)
    pos := 1
    while (pos := RegExMatch(txt, "/products/(\d+)", &m, pos)) {
        nextPos := InStr(txt, "/products/", , pos + m.Len)
        seg := nextPos ? SubStr(txt, pos, nextPos - pos) : SubStr(txt, pos)
        if InStr(seg, "수집완료")
            seen[m[1]] := true
        pos += m.Len
    }
}

; ---------- 미리 이동 방식 ----------
; A 를 누른다 → DWELL_MS 머문다 → B 페이지를 연다 → A 가 셀업에서 확인되기를 기다린다 → B 를 누른다 ...
; 확인되지 않은 상품은 완료로 적지 않으므로 다음 실행 때 다시 시도한다.
RunLoopAhead(store) {
    global statDone, statDup, statFail, stopReq, dupSeen, phN, phNav, phLoad, phWatch, aheadRetried, cfN, cfSum

    aheadRetried := Map()
    cfN := 0, cfSum := 0
    if !ScrollLogBottom()
        Say("셀업 기록 창이 화면에 보이지 않아 맨 아래로 내리지 못했습니다 (다른 창에 가려져 있으면 새 줄을 못 읽을 수 있음)")

    label := StoreName(store)
    v := StatOf(store)
    pend := 0          ; 누르고 확인을 기다리는 상품
    unconf := 0        ; 연속 미확인 수
    loadFail := 0
    i := 1

    while (i <= urls.Length) {
        if !Gate()
            break

        UpdateUI(label, i, urls.Length)
        t0 := A_TickCount
        pos := OpenPage(urls[i], i)
        t1 := A_TickCount

        ; 앞 상품이 셀업에 들어갔는지 확인
        if pend {
            unconf := SettlePending(pend, v, unconf)
            pend := 0
            UpdateRow(store)
            if (unconf >= 5) {
                Say("=== 연속 5개가 셀업에서 확인되지 않음. 멈춥니다 ===")
                Say("셀업 수집 세션, 기록 창 인식(F7), 미리 이동 체류시간(DWELL_MS)을 확인하세요")
                SoundBeep 440, 600
                stopReq := true
                break
            }
        }
        if stopReq
            break

        if !pos {
            statFail++
            loadFail++
            Say(i " [실패] 페이지를 열지 못함 → 다음 실행 때 다시 시도  " urls[i])
            if (loadFail >= MAX_CONSEC) {
                Say("=== 연속 " loadFail "회 페이지 열기 실패. " REST_MIN "분 쉬고 재개 ===")
                SetStage("연속 실패 → " REST_MIN "분 휴식")
                SoundBeep 440, 300
                if !Wait(REST_MIN * 60000)
                    break
                loadFail := 0
            }
            i++
            continue
        }
        loadFail := 0

        FocusBrowser()
        tok := ConfirmStart(urls[i])
        dupSeen := false
        DoCapture(CenterOf(pos, "capture.png"))
        pend := {i: i, url: urls[i], tok: tok, t: A_TickCount}

        ; 누른 직후에는 이 페이지에 잠깐 머문다 (페이지 쪽 수집 동작이 끝날 시간)
        endT := A_TickCount + DWELL_MS
        while (A_TickCount < endT) {
            if HandleDupPopup(i)
                FocusBrowser()
            Sleep 50
        }

        phN++
        phNav += lastNavMs
        phLoad += t1 - t0 - lastNavMs
        phWatch += A_TickCount - t1
        if (Mod(i, 20) = 0 && cfN > 0)
            WriteLog("[속도] 셀업 반영 평균 " Round(cfSum / cfN) "ms / 기록 창 읽기 " logReadMs "ms / 페이지 열기 평균 " Round(phLoad / phN) "ms")
        i++
    }

    if pend {
        SettlePending(pend, v, unconf)
        UpdateRow(store)
    }
}

; 확인을 기다리던 상품의 결과를 기록한다. 연속 미확인 수를 돌려준다
SettlePending(p, v, unconf) {
    global statDone, statDup, statFail, cfN, cfSum

    res := FinishPending(p)
    if (res = 4) {
        if !aheadRetried.Has(p.url) {
            ; 한 번은 목록 맨 뒤에 다시 넣는다. 실제로는 들어가 있었다면 그때 중복 팝업이 떠서 완료 처리된다
            aheadRetried[p.url] := true
            urls.Push(p.url)
            Say(p.i " [미확인] " (VERIFY_WAIT // 1000) "초 안에 셀업에 안 찍힘 → 목록 뒤에 다시 넣음")
            lt := SellupLog()
            WriteLog("[기록창] 읽힌 글자 " StrLen(lt) "자 / 끝부분 [" StrReplace(SubStr(lt, -160), "`n", " | ") "]")
        } else {
            statFail++
            v.fail++
            FileAppend p.url "`n", FAILFILE, "UTF-8"
            Say(p.i " [실패] 두 번 수집해도 셀업에 안 찍힘  " p.url)
        }
        return unconf + 1
    }
    if (res = 3) {
        statDup++
    } else {
        statDone++
        cfN++
        cfSum += A_TickCount - p.t
    }
    RecordDone(p.url)
    v.done++
    return 0
}

; 반환값 : 2=확인됨 / 3=중복 / 4=확인 안 됨
FinishPending(p) {
    global dupSeen

    if p.tok.already {
        ; 이미 기록 창에 있던 상품 : 중복 팝업만 잠깐 기다린다
        endT := p.t + 2500
        while (A_TickCount < endT) {
            if (dupSeen || HandleDupPopup(p.i)) {
                dupSeen := false
                FocusBrowser()
                return 3
            }
            Sleep 80
        }
        return 2
    }

    endT := p.t + VERIFY_WAIT
    scrolled := false
    loop {
        if (dupSeen || HandleDupPopup(p.i)) {
            dupSeen := false
            FocusBrowser()
            return 3
        }
        if ConfirmCheck(p.tok)
            return 2
        if (!scrolled && A_TickCount - p.t > SCROLL_AFTER) {
            ; 기록 창이 맨 아래가 아니라서 못 읽는 것일 수 있다 → 맨 아래로 내리고 계속 본다
            scrolled := true
            ScrollLogBottom()
        }
        if (A_TickCount > endT)
            return 4
        Sleep 100
    }
}

; 셀업 기록 창을 마우스 휠로 맨 아래까지 내린다 (포커스는 바꾸지 않는다)
ScrollLogBottom() {
    if !SellupOk()
        return false
    WinGetPos(&wx, &wy, &ww, &wh, "ahk_id " sellupHwnd)
    x := wx + Round(ww * logRX)
    y := wy + Round(wh * logRY)

    MouseGetPos &ox, &oy
    MouseMove x, y, 0
    Sleep 40
    MouseGetPos , , &under
    ok := (under = sellupHwnd)
    if ok {
        ; 휠을 아래로 크게 한 번 (120 = 한 칸)
        DllCall("mouse_event", "UInt", 0x800, "UInt", 0, "UInt", 0, "Int", -120 * 80, "UPtr", 0)
        Sleep 80
    }
    MouseMove ox, oy, 0
    return ok
}

; ---------- 기록 창 영역의 화면 체크섬 ----------
; 셀업 창 전체가 아니라 F7 때 마우스가 있던 곳 주변(가로 360, 세로 140)만 본다
SigRegion() {
    hwnd := sellupHwnd
    w := 0
    h := 0
    try {
        WinGetPos(&wx, &wy, &w, &h, "ahk_id " hwnd)
    }
    if (w <= 0 || h <= 0)
        return 0

    cx := Round(w * logRX)
    cy := Round(h * logRY)
    x1 := Max(0, cx - 180)
    x2 := Min(w, cx + 180)
    y1 := Max(0, cy - 70)
    y2 := Min(h, cy + 70)
    if (x2 <= x1 || y2 <= y1)
        return 0

    hdc := DllCall("GetWindowDC", "Ptr", hwnd, "Ptr")
    mdc := DllCall("CreateCompatibleDC", "Ptr", hdc, "Ptr")
    bmp := DllCall("CreateCompatibleBitmap", "Ptr", hdc, "Int", w, "Int", h, "Ptr")
    old := DllCall("SelectObject", "Ptr", mdc, "Ptr", bmp, "Ptr")
    DllCall("PrintWindow", "Ptr", hwnd, "Ptr", mdc, "UInt", 2)
    DllCall("SelectObject", "Ptr", mdc, "Ptr", old, "Ptr")

    bi := Buffer(40, 0)
    NumPut("UInt", 40, bi, 0)
    NumPut("Int", w, bi, 4)
    NumPut("Int", -h, bi, 8)
    NumPut("UShort", 1, bi, 12)
    NumPut("UShort", 32, bi, 14)
    bits := Buffer(w * h * 4, 0)
    DllCall("GetDIBits", "Ptr", mdc, "Ptr", bmp, "UInt", 0, "UInt", h, "Ptr", bits, "Ptr", bi, "UInt", 0)

    crc := 0
    rowBytes := (x2 - x1) * 4
    loop y2 - y1 {
        off := ((y1 + A_Index - 1) * w + x1) * 4
        crc := DllCall("ntdll\RtlComputeCrc32", "UInt", crc, "Ptr", bits.Ptr + off, "UInt", rowBytes, "UInt")
    }

    DllCall("DeleteObject", "Ptr", bmp)
    DllCall("DeleteDC", "Ptr", mdc)
    DllCall("ReleaseDC", "Ptr", hwnd, "Ptr", hdc)
    return crc ? crc : 1
}

; 기록 창 영역이 0.5초 동안 그대로일 때까지 기다린다 (새 줄이 여러 번에 걸쳐 찍히는 것 대비, 최대 3초)
WaitQuietRegion() {
    last := SigRegion()
    quietFrom := A_TickCount
    endT := A_TickCount + 3000
    while (A_TickCount < endT) {
        Sleep 80
        now := SigRegion()
        if (now != last) {
            last := now
            quietFrom := A_TickCount
        } else if (A_TickCount - quietFrom >= 500) {
            return
        }
    }
}

; 셀업 화면 변화가 QUIET_MS 동안 멈출 때까지 기다린다
WaitQuiet() {
    usePix := (VERIFY_MODE = "pixel")
    last := usePix ? SigPix() : SigText()
    quietFrom := A_TickCount
    endT := A_TickCount + QUIET_MAX
    while (A_TickCount < endT) {
        Sleep 100
        if HandleDupPopup(0)
            FocusBrowser()
        now := usePix ? SigPix() : SigText()
        if (now != last) {
            last := now
            quietFrom := A_TickCount
        } else if (A_TickCount - quietFrom >= QUIET_MS) {
            return
        }
    }
}

; 셀업 창의 구조를 파일로 남긴다 (인식이 안 될 때 원인 파악용)
DumpSellup(name := "sellup_inspect.txt") {
    f := A_ScriptDir "\" name
    try FileDelete f
    t := "title: " WinGetTitle("ahk_id " sellupHwnd) "`n"
       . "class: " WinGetClass("ahk_id " sellupHwnd) "`n"
       . "exe: " WinGetProcessName("ahk_id " sellupHwnd) "`n`n[controls]`n"
    try {
        for c in WinGetControls("ahk_id " sellupHwnd) {
            txt := ""
            try txt := ControlGetText(c, "ahk_id " sellupHwnd)
            if InStr(c, "ListView") {
                try txt := "(목록 줄 수 " ListViewGetContent("Count", c, "ahk_id " sellupHwnd) ") " txt
            }
            t .= c "`t" SubStr(StrReplace(txt, "`n", " "), 1, 80) "`n"
        }
    }
    t .= "`n[text]`n"
    try t .= WinGetText("ahk_id " sellupHwnd)
    FileAppend t, f, "UTF-8"
}

; ==========================================================
;  화면 표시 / 기록
; ==========================================================
SetStage(t) {
    txtStage.Text := t
}

UpdateUI(label, i, total) {
    SetStage("수집 중 : " label "  " i " / " total)
    barProg.Value := total ? Round(i / total * 100) : 0
    txtCount.Text := "수집 " statDone " · 중복 " statDup " · 실패 " statFail " · 남음 " (total - i)
    txtItem.Text := (i <= urls.Length) ? urls[i] : ""

    processed := statDone + statDup + statFail
    if (statStart && processed > 0) {
        perItem := (A_TickCount - statStart) / 1000 / processed
        etaMin := Round((total - i) * perItem / 60)
        t := "개당 " Round(perItem, 1) "초 · 시간당 " Round(3600 / perItem) "개 · 남은 시간 "
            . (etaMin >= 60 ? Round(etaMin / 60, 1) "시간" : etaMin "분")
        if (phN > 0)
            t .= "   [이동 " Round(phNav / phN / 1000, 1) " · 대기 " Round(phLoad / phN / 1000, 1)
               . " · 클릭후 " Round(phWatch / phN / 1000, 1) "]"
        if (cfN > 0)
            t .= "  셀업 반영 " Round(cfSum / cfN / 1000, 1) "초"
        txtSpeed.Text := t
    }
}

RecordDone(url) {
    FileAppend url "`n", DONEFILE, "UTF-8"
}

WriteLog(t) {
    FileAppend FormatTime(A_Now, "MM-dd HH:mm:ss") "  " t "`n", LOGFILE, "UTF-8"
}

; 파일과 조작 창에 함께 기록
Say(t) {
    WriteLog(t)
    logLines.Push(FormatTime(A_Now, "HH:mm:ss") " " t)
    while (logLines.Length > 60)
        logLines.RemoveAt(1)
    s := ""
    for line in logLines
        s .= line "`r`n"
    edLog.Value := s
    SendMessage 0x115, 7, 0, edLog      ; 맨 아래로 스크롤
}
