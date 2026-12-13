#!/bin/bash
# Usage: setup_env.sh <scratch_dir>  — python venv (torch CPU, RapidOCR, LaMa), Pretendard fonts, LaMa weights
set -e
S=$1; mkdir -p $S; cd $S
python3 -m venv venv
venv/bin/pip -q install --upgrade pip
venv/bin/pip -q install torch
venv/bin/pip -q install rapidocr-onnxruntime opencv-python-headless pillow numpy openpyxl bcrypt requests
venv/bin/pip -q install --no-deps simple-lama-inpainting
mkdir -p fonts npmtmp && cd npmtmp && npm pack -q pretendard@1.3.9 >/dev/null && tar xzf pretendard-1.3.9.tgz
for w in Regular Medium Bold ExtraBold; do find package -name "Pretendard-$w.otf" -path '*static*' | head -1 | xargs -I{} cp {} ../fonts/; done
cd $S
mkdir -p ~/.cache/torch/hub/checkpoints
[ -s ~/.cache/torch/hub/checkpoints/big-lama.pt ] || curl -sSL -o ~/.cache/torch/hub/checkpoints/big-lama.pt https://github.com/enesmsahin/simple-lama-inpainting/releases/download/v0.1.0/big-lama.pt
ls fonts; ls -la ~/.cache/torch/hub/checkpoints
echo SETUP_DONE
