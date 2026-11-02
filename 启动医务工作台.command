#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
    echo '尚未配置源码环境，请按 docs/Mac运行与打包.md 安装 Python 和依赖。'
    read -r -p '按回车关闭窗口。'
    exit 1
fi
exec .venv/bin/python launcher.py
