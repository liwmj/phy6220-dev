#!/usr/bin/env bash
# 启动交互式构建容器
# 用法: ./run.sh [串口设备]  例如 ./run.sh /dev/ttyUSB0
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
TC="${CSKY_TOOLCHAIN_DIR:-$HOME/yoc_sdk/csky_toolchain}"
DEV="${1:-/dev/ttyUSB0}"

args=(--rm -it
  -v "$PROJECT_DIR":/work
  -v "$HOME/yoc_workspace":/yoc_workspace
  -v "$TC":/opt/csky_toolchain
  -e "SERIAL_PORT=${SERIAL_PORT:-$DEV}"
  -e "SERIAL_BAUD=${SERIAL_BAUD:-115200}")
[ -e "$DEV" ] && args+=(--device="$DEV")

exec docker run "${args[@]}" phy6220-yoc