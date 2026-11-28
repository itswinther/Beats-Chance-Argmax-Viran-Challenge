#!/usr/bin/env bash
# Get everything verify.sh needs after a fresh clone:
#   1. unpack the committed TED snapshots and large evidence inputs (data/snapshots/, sha256-checked)
#   2. download Viran's dataset from Hugging Face (gated: accept its terms on
#      https://huggingface.co/datasets/viran-ai/win-before-the-tender-drops and put HF_TOKEN=... in .env)
# Then: bash verify.sh
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -x .venv/Scripts/python.exe ]; then PY=.venv/Scripts/python.exe
elif [ -x .venv/bin/python ]; then PY=.venv/bin/python
else echo "no .venv: run 'uv venv .venv && uv pip install --python .venv duckdb tzdata'"; exit 1; fi

"$PY" -I scripts/snapshots.py unpack

mkdir -p data/viran
if [ -f data/viran/notices.parquet ] && [ -f data/viran/documents.parquet ]; then
  echo "Viran dataset already present"
else
  HF_TOKEN="${HF_TOKEN:-$(grep -E '^HF_TOKEN=' .env 2>/dev/null | cut -d= -f2- || true)}"
  if [ -z "$HF_TOKEN" ]; then echo "HF_TOKEN missing: accept the dataset terms on Hugging Face and add HF_TOKEN=... to .env"; exit 1; fi
  base=https://huggingface.co/datasets/viran-ai/win-before-the-tender-drops/resolve/main
  for f in README.md data/notices.parquet data/documents.parquet; do
    curl -sSL --fail -H "Authorization: Bearer $HF_TOKEN" -o "data/viran/$(basename "$f")" "$base/$f"
  done
  echo "Viran dataset downloaded"
fi
echo "done: now run 'bash verify.sh'"
