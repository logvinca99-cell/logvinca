# 작업 인수인계: 업스타 엑셀 이미지 중국어 → 한국어

## 목표
업스타 업로드용 엑셀(상품 7,298개, 시트 `전체선택`)의 대표이미지(`썸네일` 열, 파이썬 리스트 문자열)와
상세이미지(`상세설명` 열 HTML 안의 `<img src>`) 속 중국어를 자연스러운 한국어로 바꾼 이미지로 교체하고,
같은 양식의 새 엑셀을 만든다. 업스타는 그 엑셀(HTML 포함)을 그대로 가져간다.

- 원본 엑셀: 사용자가 업로드한 `breezemood_7298_업스타_업로드할_거셀업_수집본.xlsx`
  (새 세션에서는 사용자에게 다시 첨부를 요청해야 함. 저장소에는 넣지 않음)
- 비용 없이 Claude 요금제 + 무료 오픈소스로만 처리하기로 결정.

## 결정된 방식
1. 다운로드: `tools/fetch.py <xlsx> <out> thumbs|detail|all` (이어받기 지원)
2. 감지: `tools/detect.py` — RapidOCR(rapidocr-onnxruntime, 모델 내장. PaddleOCR 모델 서버는 막혀 있음)
3. 번역: Claude가 직접 번역한다 (빈도순으로 묶어서).
   - 무료 NLLB-600M을 시험했으나 품질 불합격("关于色差"→"인종차별에 대해", 斤 단위 오역 등).
     모델 다운로드는 `HF_HUB_DISABLE_XET=1` 필요. 참고용 스크립트 `tools/translate_nllb.py`만 남겨둠.
   - 斤은 0.5kg로 환산.
   - `"<DEL>"` = 지우기만: 중국 공장/매장명, 타오바오 쿠폰·할인·면이자, 发票/开票, 小红书,
     중국 택배·반품 규정, 江浙沪 배송 등 한국 판매에 맞지 않는 문구
   - `""` = 손대지 않기: OCR 오인식(예: 한국어 "님"을 "台"로 읽은 리뷰어 아이디)
   - 상담·대량구매 유도 문구는 지우면 빈 뱃지가 남으므로 "상담 문의 환영" 등으로 번역
   - 샘플 번역 663개: `tr/sample_ko.json` (말투 기준으로 사용)
4. 렌더링: `tools/render.py` — LaMa(simple-lama-inpainting 가중치, CPU로 직접 로드) + Pretendard
   (npm `pretendard@1.3.9` 패키지의 static otf). 획 두께로 굵기 자동 선택,
   제품 몸체에 인쇄된 작은 저대비 라벨은 원본 유지.
5. 업로드: 네이버 커머스 API `POST /external/v1/product-images/upload` (한 번에 최대 10장)
   - 인증: 환경변수 `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` (Default 환경에 저장됨)
   - 토큰: `POST /external/v1/oauth2/token`, client_secret_sign = base64(bcrypt(client_id + "_" + timestamp_ms, client_secret)), grant_type=client_credentials, type=SELF
   - 키 값은 절대 출력·로그·커밋하지 말 것
6. 엑셀 생성: 중국어가 있던 이미지 URL만 새 pstatic URL로 바꾸고 나머지는 그대로. HTML 본문에 중국어가 있는 1개 상품은 텍스트 번역.

## 순서
대표이미지(약 3.5만 장) 먼저 → 결과 보여주고 확인 → 상세이미지(약 19만 장).

## 성능 (CPU 4코어, GPU 없음)
감지 약 0.4초/장, 렌더링 약 1.5초/장. 샘플에서 이미지의 약 60%에 중국어.

## 네트워크
허용된 이미지 호스트: img.alicdn.com, shop-phinf.pstatic.net, file.percenty.co.kr, p.tcdn.co.kr, file.pick2sell.kr,
huggingface.co(+cdn-lfs.hf.co, cdn-lfs-us-1.hf.co, cas-bridge.xethub.hf.co), api.commerce.naver.com.
다운로드 시 Referer `https://smartstore.naver.com/` 헤더 사용.

## 진행 방법 (대량 번역)
- 사용자가 대표이미지(추가 사진 포함) **전부 번역**을 선택함.
- `tools/needed.py`로 실제로 그려질 문장만 추림 → `tools/chunks.py split`으로 500개씩 묶음 →
  보조 작업자(Sonnet 서브에이전트)가 `TRANSLATION_GUIDE.md`에 따라 `cNNNN.out.tsv` 작성 →
  `tools/chunks.py merge`로 `tr/ko.json`에 합침.
- 중간 결과는 `tools/checkpoint.sh <scratch>`가 `data/`에 압축해 커밋·푸시
  (`*_det.json.gz`, `ko.json.gz`, `chunks.tgz`). 새 컨테이너에서는 이걸 풀어서 이어 하면 됨.

## 업로드·엑셀
- `tools/upload_naver.py <렌더링폴더> <urls.json>` — 10장씩 업로드, 이어하기 지원, 토큰 자동 갱신. pip: bcrypt requests
- `tools/build_xlsx.py <원본.xlsx> <새.xlsx> <urls.json> [html_text_tr.json]` — 지정 이미지 주소만 교체(검증: 빈 맵이면 원본과 셀 단위 동일)

## 상태 (2026-12-12 18:45 UTC)
- 대표이미지 감지 완료: 34,921장 → 렌더 대상 18,886장, 박스 95,171, 고유 문장 71,419.
- 번역 사전 `data/ko.json.gz` 71,872개 — 대표이미지 필요 문장 누락 0. 한자 잔존 제거, 프로모션 문구 DEL 정리 완료.
- 다음: 새 세션(네이버 키 보임)에서 썸네일 재다운로드 → render → upload_naver → build_xlsx.
