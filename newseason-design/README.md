# 뉴시즌 (NEW SEASON)

- 1차 시안(사계절 꽃 / 선라이즈 / 리프레시 틸) → 불채택
- 2차 시안(팝 + 초록 계열) A 그린×핑크 스티커 / B 레트로 체커 / **C 네온 그린 × 네이비 (채택)**

## C 디자인 규칙
- 컬러: 네온 그린 #2BD66B (글자용 진한 초록 #00B85C) / 네이비 #13204A / 하늘 #7FD3FF / 흰색
- 로고: "NEW!" 말풍선 + NEW(네이비) SEASON(초록), 폰트 Poppins 800 + Pretendard (모두 OFL)
- 효과: 좌우 대칭 큰 원 도형 / 카드 아래 그림자(네이비 단색) / 종이 결
- 판매 문구: 해외 관련 내용 없음. "주문 후 준비되어 발송되는 상품, 약 2주 소요"

## 만들기
- 스토어 꾸미기·상단·워터마크: `node render_store.js` → `output/store/`, `output/newseason_top.png`, `output/newseason_watermark.png`
- 하단: `node render_page.js` → `output/newseason_bottom_01~05.png`
- 업로드 묶음: `newseason_final.zip`

## 상세페이지 2차 (레퍼런스 참고해 전면 재작업)
- 상단 `src/ns2_top.html`: 네이비 + 로고 + 신뢰 배지 3개(검수 후 발송 / 품절 시 전액 환불 / 문자 1:1 상담) + 약 2주 띠
- 하단 `src/ns2_bottom.html`: ① BENEFIT 01~04 약속 카드 → ② 큰 NOTICE 제목 → ③ 왼쪽 아이콘·오른쪽 내용 패널(배송·착불·상품·교환반품·취소·개인정보, 점선 구분) → ④ 휴대폰 문자 화면 고객센터
- `node render_page2.js` → `output/newseason2_top.png`, `output/newseason2_bottom_01~04.png`

## 3차 (A 타이포 포스터) — 새 폰트 + 새 구성
- 폰트: 가석원(Gasoek One, 한글 대형) + Syne(영문 라벨) + Pretendard(본문)
- 상단 `src/ns5_top.html`: 초록 바탕 거대한 "뉴시즌" + 검정 띠 "배송기간 약 2주"
- 하단 `src/ns5_bottom.html`: 숫자로 보는 안내, 질문 많은 순, 초록·흰·검정 블록 번갈아 (2주 / 7일 O·X / 발주 전까지 신호 / 옵션명이 정답 / 1m·150·20 / 전화 대신 문자로 / 개인정보)
- `node render_page3.js` → `output/newseason3_top.png`, `output/newseason3_bottom_01~06.png`
- 스토어 꾸미기 3차: `src/s5.html` + `src/s5.css` → `node render_store3.js` → `output/store3/`, 워터마크 `output/newseason3_watermark.png`
  - 배너마다 주인공 글자·바탕을 다르게: 뉴시즌(초록) / 3,000원(검정) / 숫자 3칸(회색) / 리뷰왕(초록) / 전화 대신 문자로(검정)
