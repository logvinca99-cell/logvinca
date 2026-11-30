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
