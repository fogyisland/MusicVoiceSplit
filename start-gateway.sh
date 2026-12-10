#!/usr/bin/env bash
# ============================================================
#  只启动网关与 Web 控制台（Linux / macOS）
#  引擎已运行则直接代理，否则由网关自动拉起
#  用法: ./start-gateway.sh [网关端口] [引擎端口]   默认 8711 / 8710
# ============================================================
set -euo pipefail
cd "$(dirname "$0")/nodejs"

GATEWAY_PORT="${1:-8711}"
ENGINE_PORT="${2:-8710}"

if ! command -v node >/dev/null 2>&1; then
  echo "[错误] 未找到 Node.js，请先安装 Node.js 20 或更高版本。" >&2
  exit 1
fi

echo "网关端口: ${GATEWAY_PORT}   引擎端口: ${ENGINE_PORT}"
export MUSICSPLIT_GATEWAY_PORT="$GATEWAY_PORT"
export MUSICSPLIT_ENGINE_PORT="$ENGINE_PORT"
exec node server/index.mjs
