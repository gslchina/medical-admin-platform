#!/bin/zsh
set -eu
cd -- "${0:A:h}"
if [[ ! -x .venv/bin/python ]]; then
  print '未找到项目 Python 环境，请按 docs/病历质控协作端.md 核对本地环境。'
  exit 1
fi
exec .venv/bin/python -B -m qc_portal demo --open
