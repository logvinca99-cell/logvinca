#!/bin/bash
# Usage: shard_push.sh <scratch_dir> <k>
# Sends rendered images to the PC in batches: each batch is a one-commit orphan branch
#   claude/compassionate-tesla-t3zvx1-d<k>-b<NNNN>   containing  batch/<key>.jpg
# The PC uploader (tools/pc_detail_loop.py) uploads it to Naver and deletes the branch.
# Sent keys are remembered in $S/sent.txt. Loops until render.py is gone and nothing is left.
S=$1; K=$2; REPO=$(cd "$(dirname "$0")/../.." && pwd); URL=$(git -C $REPO remote get-url origin)
touch $S/sent.txt; mkdir -p $S/logs
while true; do
  running=$(pgrep -f tools/render.py | wc -l)
  find $S/render_out -name '*.jpg' -mmin +0.5 -printf '%f\n' | sort > $S/ready.txt
  sort $S/sent.txt | comm -23 $S/ready.txt - > $S/todo.txt
  n=$(wc -l < $S/todo.txt)
  if [ $n -ge 800 ] || { [ $running -eq 0 ] && [ $n -gt 0 ]; }; then
    b=$(( $(ls $S/batches 2>/dev/null | wc -l) + 1 )); name=$(printf "claude/compassionate-tesla-t3zvx1-d%s-b%04d" $K $b)
    W=$S/batches/$(printf b%04d $b); rm -rf $W; mkdir -p $W/batch
    head -800 $S/todo.txt | while read f; do cp $S/render_out/$f $W/batch/; done
    cd $W && git init -q && git checkout -q -b tmp && git add batch && \
      git -c user.name=Claude -c user.email=noreply@anthropic.com commit -qm "상세 번역 이미지 묶음 d$K-b$b ($(ls batch | wc -l)장)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" || exit 1
    ok=0; for t in 1 2 3 4 5; do git push -q "$URL" HEAD:refs/heads/$name && ok=1 && break; sleep $((t*15)); done
    cd $S
    if [ $ok -eq 1 ]; then ls $W/batch >> $S/sent.txt; rm -rf $W/.git $W/batch; echo "pushed $name $(wc -l < $S/sent.txt)"; else echo "PUSH_FAILED $name"; rm -rf $W; sleep 300; fi
    continue
  fi
  if [ $running -eq 0 ] && [ $n -eq 0 ]; then echo PUSH_LOOP_DONE $(wc -l < $S/sent.txt); break; fi
  sleep 120
done
