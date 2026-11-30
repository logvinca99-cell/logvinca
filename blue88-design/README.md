# BLUE88 (블루88) — 해외구매대행 스토어

사용자 초안(∞ 로고, 네이비 띠, 알약 제목, 체크 목록)을 그대로 살려 더 고급스럽게 다듬은 버전.

- 컬러: 네이비 #0B2A5B / 블루 #2F7DE1 (그라데이션 #6AAEFF→#1E5FC0) / 연하늘 바탕 #EEF3FA / 형광펜 #CFE1F8
- 폰트: Poppins 800 (영문·숫자 로고, OFL) + Pretendard (한글, OFL)
- 효과: 좌우 대칭 동심원 선 / 네이비 면 은은한 빛 / 부드러운 그림자
- ∞ 마크와 동심원: `src/b88.js`, 배송 아이콘: `src/icons.js`

## 만들기
- 상단·하단: `node render_page.js` → `output/blue88_top.png`, `output/blue88_bottom_01~04.png`
- 스토어 꾸미기·워터마크: `node render_store.js` → `output/store/`, `output/blue88_watermark.png`
- 업로드 묶음: `blue88_final.zip` (1_store 16장 + 2_upsta 상하단·워터마크 + 지침)

## 2차 (해외 내용 제거 + 업그레이드) — B 블루 매거진 채택
- 해외 배송·통관·관부가세·개인통관고유부호 전부 제거, "주문 후 준비되어 발송 · 약 2주"
- 상단 `src/top2.html`, 하단 `src/bottom2.html` + `src/b2.css` → `node render_page.js` → `output/blue88v2_top.png`, `output/blue88v2_bottom_01~05.png`
- 섹션 제목: 00~06 큰 외곽선 숫자 + 굵은 밑줄 / 배송 기간은 큰 숫자 "2"
- 스토어 브랜드 배너 문구도 해외 표현 제거 ("믿고 사는 블루88 · 꼼꼼히 검수해서 보내드립니다")
- 시안 비교: `output/v2/blue88_v2_concepts.png`
