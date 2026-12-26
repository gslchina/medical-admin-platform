#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    echo '缺少本机源码环境，请参阅 docs/Mac运行与打包.md。'
    read -r -p '按回车关闭窗口。'
    exit 1
fi
exec .venv/bin/python -B tools/quality_trial.py "$@"
