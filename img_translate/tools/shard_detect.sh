#!/bin/bash
# Usage: shard_detect.sh <scratch_dir>  — 4 parallel OCR processes over $S/detail, then merge into $S/det.json (resumable)
S=$1; cd "$(dirname "$0")/.."
for i in 0 1 2 3; do OMP_NUM_THREADS=1 DETECT_SHARD=$i/4 $S/venv/bin/python tools/detect.py $S/detail $S/det_$i.json >> $S/logs/detect$i.log 2>&1 & done
wait
$S/venv/bin/python -c "
import json,glob; d={}
[d.update(json.load(open(f))) for f in sorted(glob.glob('$S/det_[0-9].json'))]
json.dump(d,open('$S/det.json','w'),ensure_ascii=False); print('DETECT_DONE', len(d), 'with text', sum(1 for v in d.values() if v.get('boxes')))"
