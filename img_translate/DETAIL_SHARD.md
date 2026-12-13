# 상세이미지 번역: 분할 작업자 지시서

상세이미지 191,656장(상품 7,298개)을 10개 클라우드 세션이 나눠 처리한다. 너는 그중 한 조각(K번)을 맡는다.
배경과 번역 규칙은 `HANDOFF.md`와 `TRANSLATION_GUIDE.md`를 먼저 읽어라.
대표이미지는 이미 같은 방식으로 끝냈다(18,547장).

이 세션의 사용자는 한국어를 쓴다. 보고는 짧은 한국어로 한다.

## 규칙
- 네이버 업로드는 하지 않는다. 클라우드 IP는 네이버에서 막힌다. 사용자의 PC가 `tools/pc_detail_loop.py`로 업로드한다.
- 원본 엑셀은 필요 없다. 이미지 목록은 `data/detail_manifest.json.gz`에 있다.
- 오래 걸리는 작업은 항상 Bash `run_in_background: true`, `timeout: 7200000`으로 띄운다.
  `nohup`은 컨테이너가 쉬다 재시작될 때 죽는다.
  2시간 제한으로 멈췄다는 알림이 오면 같은 명령을 다시 띄운다. 모든 스크립트는 이어하기를 지원한다.
- 같은 스크립트를 중복으로 띄우지 않는다. 띄우기 전에 `pgrep -f`로 확인한다.
- 시작하면 이 세션에 매시간 점검 예약 작업을 하나 만든다(create_trigger, 이 세션으로).
  내용: "지금 단계의 백그라운드 작업이 살아 있는지 확인하고, 죽었으면 다시 띄워라."
  모든 단계가 끝나면 그 예약 작업을 끈다.
- 커밋에는 원본 엑셀이나 이미지를 넣지 않는다. 이미지는 아래 묶음 브랜치로만 보낸다.

## 순서
`S`는 네 스크래치패드 경로, `K`는 네 번호다. 작업 위치는 `img_translate/`.

1. 환경 준비 (약 10분)
   ```
   bash tools/setup_env.sh $S
   ```
   - `zcat data/ko.json.gz > $S/ko.json`
   - `mkdir -p $S/logs`
2. 다운로드 (약 1시간)
   ```
   $S/venv/bin/python tools/shard_fetch.py data/detail_manifest.json.gz K/10 $S/detail
   ```
3. 글자 인식 (몇 시간)
   ```
   bash tools/shard_detect.sh $S
   ```
   끝나면 `$S/det.json`이 생긴다.
4. 번역할 문장 추리기
   ```
   $S/venv/bin/python tools/needed.py $S/detail $S/det.json $S/needed.json
   $S/venv/bin/python tools/chunks.py split $S/needed.json $S/ko.json $S/chunks 500
   ```
5. 번역
   - 보조 작업자(Agent 도구, model "sonnet")를 한 번에 4개씩 띄운다.
   - 각자 `cNNNN.in.tsv` 몇 개를 맡아, `TRANSLATION_GUIDE.md`와 `tr/sample_ko.json`(말투 기준)에 따라 같은 폴더에 `cNNNN.out.tsv`를 쓴다.
   - 다 끝나면 `chunks.py merge $S/chunks $S/ko.json`을 실행한다. 빠진 줄이 있는 묶음은 다시 맡긴다.
   - 번역 품질이 이 작업의 핵심이다. 직역, 중국어 잔존, 빠진 줄이 없는지 묶음마다 몇 줄씩 직접 확인한다.
   - 진행 중 3~4시간마다 `$S/chunks`를 `tar czf`로 묶는다. 그 묶음과 `ko.json.gz`는 네 브랜치 `claude/compassionate-tesla-t3zvx1-dK`에 `data/dK/` 아래로 커밋·푸시해 둔다. 컨테이너가 바뀌어도 이어갈 수 있게 하려는 것이다.
6. 렌더링과 전송은 둘을 동시에 띄운다.
   ```
   bash tools/shard_render.sh $S
   bash tools/shard_push.sh $S K
   ```
   - `shard_push.sh`는 렌더된 이미지를 800장씩 `claude/compassionate-tesla-t3zvx1-dK-bNNNN` 브랜치로 보낸다. PC가 그 브랜치를 받아 업로드하고 지운다.
   - 첫 묶음이 푸시되는지 꼭 확인한다. 푸시가 403 등으로 거부되면 바로 부모 세션에 알린다.
7. 끝나면 `RENDER_FINISHED`와 `PUSH_LOOP_DONE`이 둘 다 나온 상태다.
   - 부모 세션(@parent)에 한 줄로 보고한다: 처리 장수, 렌더 장수, 다운로드 실패 수, 번역 문장 수.
   - 매시간 점검 예약 작업을 끈다.

## 참고
- 감지 결과에 글자가 없는 이미지는 렌더하지 않는다. 그런 이미지는 원본 URL이 그대로 남는다.
- 애니메이션 GIF는 첫 프레임만 쓴 정지 이미지가 된다.
- 문제가 생기면 혼자 오래 붙잡지 말고 부모 세션에 send_message로 알린다.
