#!/usr/bin/env bash
# ============================================================
#  只启动分离引擎（Linux / macOS），供客户端直连
#  用法: ./start-engine.sh [端口]     默认 8710
# ============================================================
set -euo pipefail
cd "$(dirname "$0")/server"

PORT="${1:-8710}"

PYTHON_EXE="python3"
if [ -x ".venv/bin/python" ]; then
  PYTHON_EXE=".venv/bin/python"
fi

echo "分离引擎监听端口: ${PORT}"
export PYTHONIOENCODING=utf-8 PYTHONUTF8=1
export MUSICSPLIT_PORT="$PORT"
exec "$PYTHON_EXE" -m musicsplit_server --host 0.0.0.0 --port "$PORT"
