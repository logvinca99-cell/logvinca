# 푸른결상회

이름 풀이: 푸른(청록·바다·청자) + 결(물결·잔금·결이 고운 품질) + 상회(오래 믿고 다니는 동네 가게)

브랜딩 시안 3가지 (`src/concept.html` + `src/pg.css` + `src/pgx.js`, `node render_concept.js`)
- A 동네 상회 간판: 구기체 간판 로고 + 물결무늬 + 물결 캐릭터 "결이" / 청록 #0F8C86
- B 청자 비색: 도장 낙관 로고 + 고딕A1 + Cormorant + 잔금 무늬 / 청자 #A9D3C6, 깊은 청자 #2E6B63
- C 고래 상회: 고래 사장님 캐릭터 "푸른이" + 해바라기체 + 파도 / 바다 #36AFC4

## 최종 = C 고래 상회
- 캐릭터 "푸른이"(고래 사장님) `src/whale.js`: base · happy · crown, 파도 `.sea`
- 상단 `src/top.html`, 하단 `src/bottom.html` (고래 사장님 Q&A, 구매 흐름 순) → `node render_page.js`
- 스토어 꾸미기·워터마크 `src/s.html` → `node render_store.js` → `output/store/`
- 업로드 묶음 `pureungyeol_final.zip`

## 상세페이지 아이메시지 형식 (`src/im_top.html`, `src/im_bottom.html`, `src/im.css`, `node render_im.js`)
- 요즘 iOS 메시지 화면: 손님 회색 왼쪽 / 가게 파랑 오른쪽, 중요한 답엔 하트·!! 반응, 읽음 표시, 입력창
- 대화 상대 사진은 사용자 제공 고래 이미지(`src/img/avatar.jpg`)

## 최종 정리 (아이메시지 브랜딩)
- 로고: 파란 말풍선 "푸른결 상회" `src/logoA.html` (프로필·로고·워터마크)
- 상세 상단: 문자 대화 `src/im_top.html` / 하단: iOS 설정 카드형 `src/ios_bottom.html` → `node render_im.js`
- 스토어 꾸미기: `src/sk.html` → `node render_sk.js` (대화 말풍선 · 입력창 · 알림 카드)
