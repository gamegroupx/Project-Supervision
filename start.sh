#!/usr/bin/env bash
# Project Supervision 启动脚本
#   1) 找一个 Python 3.10+（.venv → python3.13/12/11/10 → python3 → python）
#   2) 直接 `python -m supervision start` 启动（不用先 pip install）
#   3) 启动时自动做运行环境预检：缺 node/ruby/python3… 且本机能自动装的会自动装好，再开看板
# 用法：./start.sh [--demo] [--no-open] [--port 9211] [--no-auto-env]
set -u
cd "$(dirname "$0")" || exit 1

PY="${SUPERVISION_PYTHON:-}"
if [ -z "$PY" ]; then
  for c in .venv/bin/python venv/bin/python python3.13 python3.12 python3.11 python3.10 python3 python; do
    if command -v "$c" >/dev/null 2>&1; then
      if "$c" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
        PY="$c"
        break
      fi
    fi
  done
fi

if [ -z "$PY" ]; then
  echo "✗ 找不到 Python 3.10+。请先安装 Python，再重新运行 ./start.sh："
  echo "  macOS：brew install python   或   https://www.python.org/downloads/"
  echo "  Ubuntu/Debian：sudo apt-get install -y python3"
  exit 1
fi

exec "$PY" -m supervision start "$@"
