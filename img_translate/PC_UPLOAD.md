# PC에서 네이버 이미지 업로드 (Claude Code 로컬 세션용 작업 지시서)

네이버 커머스 API는 커머스API센터에 등록된 IP에서만 호출됩니다. 클라우드 세션은 거부되므로(GW.IP_NOT_ALLOWED)
번역 이미지 업로드만 사용자 PC에서 합니다. 이 문서를 받은 Claude는 아래를 순서대로 직접 수행하세요.
사용자와는 한국어로 대화하고, 네이버 키 값은 절대 출력·로그·커밋하지 마세요.

## 0. 준비 확인
- `python --version` (3.9+), `git --version`. 없으면 사용자에게 설치 방법 안내(winget install Python.Python.3.12 / Git.Git).
- `pip install bcrypt requests`
- 환경변수 `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` 이 있는지 **존재 여부만** 확인.
  없으면 사용자에게 직접 PowerShell에서 아래를 실행하도록 안내(값을 채팅에 붙여넣게 하지 말 것), 그 뒤 앱 재시작:
  `setx NAVER_CLIENT_ID "발급받은ID"` / `setx NAVER_CLIENT_SECRET "발급받은시크릿"`

## 1. 저장소 받기
작업 폴더(현재 폴더)에서:
```
git clone --branch claude/compassionate-tesla-t3zvx1 --single-branch https://github.com/logvinca99-cell/logvinca.git
```
(비공개 저장소: 인증 창이 뜨면 사용자가 로그인)

## 2. IP 허용 시험 (토큰만 받아봄)
```
cd logvinca/img_translate
python tools/upload_naver.py --check
```
- `token ok` → 다음 단계.
- `GW.IP_NOT_ALLOWED` → 사용자에게: 커머스API센터(apicenter.commerce.naver.com) → 애플리케이션 → API 호출 IP에
  이 PC의 공인 IP를 추가하라고 안내. 공인 IP는 `curl https://api.ipify.org` 등으로 확인해서 알려주기.

## 3. 번역 이미지 받기
이미지는 별도 브랜치 `claude/compassionate-tesla-t3zvx1-images` 의 `thumbs_ko/` 폴더에 있습니다(약 3GB, 계속 추가됨).
```
git clone --branch claude/compassionate-tesla-t3zvx1-images --single-branch --depth 1 https://github.com/logvinca99-cell/logvinca.git images
```
이미 받았다면 `cd images && git pull --depth 1` 로 새로 추가된 것만 받기.

## 4. 업로드
```
cd logvinca/img_translate
python tools/upload_naver.py ../../images/thumbs_ko data/thumbs_urls.json
```
- 10장씩 올리고 결과를 `data/thumbs_urls.json`({이미지키: pstatic URL})에 저장. 중단돼도 다시 실행하면 이어서 함.
- 실패 배치는 건너뛰고 로그에 남김 → 끝나고 한 번 더 실행하면 재시도됨.

## 5. 결과 올리기
업로드 중간중간(예: 2,000장마다)과 끝났을 때:
```
cd logvinca
git add img_translate/data/thumbs_urls.json
git commit -m "네이버 업로드 URL 매핑"
git push origin claude/compassionate-tesla-t3zvx1
```
push가 거부되면 `git pull --no-rebase origin claude/compassionate-tesla-t3zvx1` 후 다시 push.

이미지 브랜치에 새 이미지가 더 올라와 있으면(클라우드에서 렌더링 진행 중) 3→4→5 를 반복.
끝나면 사용자에게 "업로드 완료, 클라우드 세션에 엑셀 만들어 달라고 하세요"라고 알려주세요.
