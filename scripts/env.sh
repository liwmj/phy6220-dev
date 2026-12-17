#!/usr/bin/env bash
# 统一配置源：所有脚本 `source` 本文件。
# 优先级：已导出的环境变量 > 仓库根 .env > 默认值。
# 个性化请复制 .env.example 为 .env（.env 不入库）。

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# 读取 .env（仅填充尚未设置的变量；支持 $HOME 等展开）
if [ -f "$PROJECT_DIR/.env" ]; then
  while IFS= read -r _line || [ -n "$_line" ]; do
    case "$_line" in ''|\#*) continue;; esac
    _k="${_line%%=*}"; _v="${_line#*=}"
    case "$_k" in ''|*[!A-Za-z0-9_]*) continue;; esac
    eval "_cur=\${$_k+x}"
    [ -z "$_cur" ] && eval "export $_k=\"$_v\""
  done < "$PROJECT_DIR/.env"
  unset _line _k _v _cur
fi

# 官方资产集中在 $YOC_SDK_HOME 下（工具链 + 可选把 workspace 也放进来）
export YOC_SDK_HOME="${YOC_SDK_HOME:-$HOME/yoc_sdk}"
export CSKY_TOOLCHAIN_DIR="${CSKY_TOOLCHAIN_DIR:-$YOC_SDK_HOME/csky_toolchain}"
export YOC_WORKSPACE="${YOC_WORKSPACE:-$HOME/yoc_workspace}"
export YOC_VENV="${YOC_VENV:-$HOME/yoc_venv}"

# 串口 / 构建（SERIAL_PORT 不设默认值：未指定时 flasher 自动检测唯一串口）
export SERIAL_PORT="${SERIAL_PORT:-}"
export SERIAL_BAUD="${SERIAL_BAUD:-115200}"
export JOBS="${JOBS:-1}"

export PROJECT_DIR
# 便捷：把工具链加入 PATH（macOS 走 Colima wrapper，Linux 用原生 bin）
if [ "$(uname -s)" = "Darwin" ] && [ -d "$HOME/csky_wrapper" ]; then
  case ":$PATH:" in *":$HOME/csky_wrapper:"*) ;; *) export PATH="$HOME/csky_wrapper:$PATH";; esac
elif [ -d "$CSKY_TOOLCHAIN_DIR/bin" ]; then
  case ":$PATH:" in *":$CSKY_TOOLCHAIN_DIR/bin:"*) ;; *) export PATH="$CSKY_TOOLCHAIN_DIR/bin:$PATH";; esac
fi