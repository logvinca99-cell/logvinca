# DAWZONE (다우존)

시안 이력: 1차(말랑 도우/표지판/UFO) → B 디벨롭 → 깔끔 버전 → 6가지 무드보드 → **2번(흰 바탕+오렌지 색면) + 표지판 = 최종**

## 최종 디자인 규칙
- 컬러: 오렌지 #FF6A13 / 검정 #141414 / 흰색, 표지 보조색(신호등 초록·노랑·빨강, 안내판 초록 #1F7A4B, 유턴 파랑 #2F6FED)
- 폰트: Bungee(영문·숫자, 표지판 전용 폰트) + Black Han Sans(한글 제목) + Pretendard(본문) — 모두 OFL
- 로고: 오렌지 링 원형 표지판 "다우존" + DAW(검정)ZONE(오렌지)
- 효과: 하프톤 점(오렌지 면) / 종이 결 / 표지판 그림자 + 반사광
- 하단 컨셉 "다우존 이용 안내 = 교통 안내": 도로명판 제목, 도로 위 배송 단계, 제한 표지(착불), 경고 표지(상품), 유턴(교환·반품), 신호등(주문 취소), 고속도로 안내판(문자 상담)

## 만들기
- 스토어 꾸미기·상단·워터마크: `node render_store.js`
- 하단: `node render_page.js` → `output/dawzone_bottom_01~07.png`
- 업로드 묶음: `dawzone_final.zip`

## 2차 상세페이지 (레퍼런스 A안 · 안내 카드형)
- 상단 `src/dwA_top.html`: 얇은 오렌지 띠에 "배송기간 약 2주" 반복 (1000×140)
- 하단 `src/dwA_bottom.html`: 검정 헤더 → 다우존 안내사항 → 검정 원 아이콘 카드 7장 → 오렌지 문자 카드
- `node render_page2.js` (하단) / 상단은 860×120 clip 렌더 → `output/dawzone2_top.png`, `output/dawzone2_bottom_01~03.png`
