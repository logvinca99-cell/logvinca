#!/bin/bash
# Copy small, expensive-to-redo results (detections, translations, uploaded URL maps) into the repo and push.
# Usage: checkpoint.sh <scratch_dir>
S="$1"; R="$(cd "$(dirname "$0")/../.." && pwd)"
mkdir -p "$R/img_translate/data"
for f in "$S"/full/*_det.json "$S"/tr/*.json "$S"/full/*_urls.json; do
  [ -f "$f" ] && gzip -c "$f" > "$R/img_translate/data/$(basename "$f").gz"
done
[ -d "$S/chunks" ] && tar czf "$R/img_translate/data/chunks.tgz" -C "$S" chunks
cd "$R" && git add img_translate/data && \
  git commit -qm "작업 중간 저장: 감지·번역 결과

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01PE2ziUbkGkekuAkVLbcVqR" 2>/dev/null && \
  for i in 1 2 3 4; do git push -q origin claude/compassionate-tesla-t3zvx1 && break; sleep $((i*5)); done
date
