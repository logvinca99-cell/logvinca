# 넥스트블랙 브랜딩 (초안)
무광 블랙 + 크롬 실버 + 라임 한 점. 캐릭터 없이 로고 마크(N, 라임 사선)와 타이포로만.
선택한 요소: 좌우 대칭 / 스포트라이트 / 큰 외곽선 배경 글자 / 필름 그레인 (3가지만), 크롬 실버 글자.

| 파일 | 내용 |
|---|---|
| `output/nextblack_brand_guide.png` | 로고·컬러·글꼴·효과·규칙 |
| `output/nextblack_top_A.png` | 상단 시안 A: 로고 마크 + 크롬 영문 + 외곽선 배경 글자 (1000 × 547) |
| `output/nextblack_top_B.png` | 상단 시안 B: 큰 크롬 영문 + 라임 바 + 원근 바닥 그리드 (1000 × 500) |
| `output/nextblack_profile_1300.png` | 프로필 |
| `output/nextblack_wm_corner_left.png` | 워터마크(왼쪽 위 모서리용, 투명) |

컬러: 블랙 #0B0B0C / 차콜 #1A1A1D / 라임 #C8FF2E / 그레이 #8A8A92
글꼴: Unbounded(영문), Wanted Sans(한글) — 모두 OFL
옵션표 머리줄 추천: 무광 블랙 RGB 11, 11, 12 (글씨 흰색)

## 2차 (넷플릭스 느낌 탈피): 밝은 갤러리 톤
아이보리 그레이(#ECEAE5) 바탕 + 검정 타이포, 로고는 N 대신 검은 원 + 은빛 고리(일식, 완전 대칭).
효과 3가지: 창문 햇빛 그림자(gobo) / 종이 질감 / 눌러 찍은 질감의 블랙 카드.
| 파일 | 내용 |
|---|---|
| `output/nextblack2_top_A.png` | 상단 A2: 일식 로고 + 큰 "넥스트블랙" + 검정 알약 2주 안내 (1000 × 547) |
| `output/nextblack2_top_B.png` | 상단 B2: 가운데 블랙 멤버십 카드 + 슬로건 (1000 × 547) |
| `output/nextblack2_profile_1300.png` | 프로필 |
| `output/nextblack2_wm_corner_left.png` | 워터마크(왼쪽 위 모서리) |

## 3차: 럭셔리 블랙 (선택 방향)
무광 검정 + 금박 글자(Cinzel), 요소 최소화. 효과 2가지: 금박 질감 / 무광 결 + 가장자리 어둡게.
| 파일 | 내용 |
|---|---|
| `output/nextblack3_top_A.png` | 상단 3A: 금박 NEXT BLACK + 금선 + 넥스트블랙, 아래 2주 안내 한 줄 (1000 × 488) |
| `output/nextblack3_top_B.png` | 상단 3B: 금색 이중 액자 + NB 인장 + 로고 (1000 × 488) |
| `output/nextblack3_profile_1300.png` | 프로필: 금색 원 안 NB 인장 |
| `output/nextblack3_wm_corner_left.png` | 워터마크: 검정 라벨 + 금박 NEXT BLACK |

## 3차 최종 (3A 럭셔리 블랙) — 상하단 + 스토어 꾸미기
- 상단: `src/top3_a.html` → `output/nextblack3_top_A.png` (`node render3.js`)
- 하단: `src/bottom3.html` + `src/nb3_page.css` → `output/nextblack_bottom_01~05.png` (`node render_page.js`)
  - 긴 안내 페이지는 결(노이즈) 대신 은은한 금빛 조명만 사용 → 장당 30~60KB
- 스토어 꾸미기: `src/s3_*.html` + `src/store3.css` → `output/store3/` (`node render_store3.js`)
- 업로드용 묶음: `nextblack_final.zip` (1_store 16장 + 2_upsta 상하단·워터마크 + 지침)

## 4차 (밝게 수정) — "칙칙하고 눈에 안 띈다" 피드백 반영
- 금박을 더 밝고 채도 높게, 제목은 흰색, 혜택 숫자는 크게
- 효과 3가지: 위에서 내리는 조명(.beam) / 좌우 대칭 금빛 보케(bokeh.js) / 광선(.rays)
- 바탕 번갈아 쓰기: 검정 · 금색 통바탕 · 검정 + 금색 카드
- 상단 `src/top4.html` → `output/nextblack4_top.png` (2주 안내를 금색 띠로)
- 하단 `src/bottom4.html` + `src/nb4_page.css` (요약 3칸·문자 상담을 금색 바탕으로)
- 스토어 `src/s4_*.html` + `src/store4.css` → `output/store4/` (`node render_store4.js`)

## 5차 최종 = B안 (라임 + 검은 고양이) — "검은 바탕 싫고 특이하고 재밌게"
- 컬러: 라임 #D7FF3E / 검정 #0B0B0B / 분홍 포인트 #FF8FB1 (리뷰왕 배너 바탕) / 흰 카드
- 캐릭터: `src/nbcat.js` (peek 빼꼼 · happy 웃음 · crown 왕관 · face 프로필)
- 효과: 퍼지는 원 무늬 / 종이 결 / 카드 그림자, 강조는 검정 칸 라임 글자 + 라임 형광펜
- 상단 `src/topB.html`, 워터마크 `src/wmB.html`, 스토어 `src/sB_*.html` → `node render_storeB.js`
- 하단 `src/bottomB.html` + `src/nbB_page.css` → `node render_page.js` (6장)
