#!/usr/bin/env bash
# ============================================================
#  MusicSplit 一键启动（Linux / macOS）
#  用法: ./start-all.sh [引擎端口] [网关端口]     默认 8710 / 8711
#  其余 MUSICSPLIT_* 环境变量原样透传，例如:
#    MUSICSPLIT_DEVICE=cpu MUSICSPLIT_WARM_UP=0 ./start-all.sh 8720 8721
# ============================================================
set -euo pipefail
cd "$(dirname "$0")"

ENGINE_PORT="${1:-8710}"
GATEWAY_PORT="${2:-8711}"

echo "============================================"
echo " MusicSplit - 人声/伴奏 分离"
echo " 引擎端口: ${ENGINE_PORT}   网关端口: ${GATEWAY_PORT}"
echo "============================================"

PYTHON_EXE="python3"
if [ -x "server/.venv/bin/python" ]; then
  PYTHON_EXE="server/.venv/bin/python"
fi

if ! command -v node >/dev/null 2>&1; then
  echo "[错误] 未找到 Node.js，请先安装 Node.js 20 或更高版本。" >&2
  exit 1
fi

if ! "$PYTHON_EXE" -c "import demucs, fastapi, uvicorn" >/dev/null 2>&1; then
  echo "[警告] Python 环境缺少依赖，请先执行: pip install -r server/requirements.txt" >&2
fi

cleanup() {
  echo "正在停止服务..."
  [ -n "${ENGINE_PID:-}" ] && kill "$ENGINE_PID" 2>/dev/null || true
  [ -n "${GATEWAY_PID:-}" ] && kill "$GATEWAY_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[1/2] 启动分离引擎 (:$ENGINE_PORT)..."
(
  cd server
  export PYTHONIOENCODING=utf-8 PYTHONUTF8=1
  export MUSICSPLIT_PORT="$ENGINE_PORT"
  exec "$PYTHON_EXE" -m musicsplit_server --host 0.0.0.0 --port "$ENGINE_PORT"
) &
ENGINE_PID=$!

echo "等待引擎就绪..."
for _ in $(seq 1 60); do
  if curl -sf "http://127.0.0.1:${ENGINE_PORT}/api/health" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "[2/2] 启动网关与 Web 控制台 (:$GATEWAY_PORT)..."
(
  cd nodejs
  export MUSICSPLIT_ENGINE_PORT="$ENGINE_PORT"
  export MUSICSPLIT_GATEWAY_PORT="$GATEWAY_PORT"
  exec node server/index.mjs
) &
GATEWAY_PID=$!

echo ""
echo "  本机访问:   http://127.0.0.1:${GATEWAY_PORT}/"
echo "  引擎直连:   http://127.0.0.1:${ENGINE_PORT}"
echo "  WPF / 安卓端填网关地址即可。Ctrl+C 停止。"
echo ""

wait
