#!/bin/bash
# Usage: shard_render.sh <scratch_dir>  — renders $S/detail with $S/det.json + $S/ko.json into $S/render_out (resumable)
S=$1; cd "$(dirname "$0")/.."; mkdir -p $S/render_out $S/logs
for i in 0 1; do RENDER_THREADS=2 RENDER_SHARD=$i/2 $S/venv/bin/python tools/render.py $S/detail $S/det.json $S/ko.json $S/render_out $S/fonts >> $S/logs/render$i.log 2>&1 & done
wait
echo RENDER_FINISHED $(ls $S/render_out | grep -c '\.jpg$')
