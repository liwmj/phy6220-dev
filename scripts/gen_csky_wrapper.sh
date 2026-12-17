#!/usr/bin/env bash
# 生成 macOS 工具链 wrapper 到 ~/csky_wrapper（幂等，可重复执行）
# 由 setup_env.sh / doctor.sh 调用，不要手改 ~/csky_wrapper 下的文件
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "非 macOS，跳过 wrapper 生成"
  exit 0
fi

mkdir -p "$HOME/csky_wrapper"
for t in gcc g++ cpp ld as ar nm objcopy objdump ranlib readelf size strings strip addr2line elfedit gcov gprof; do
  W="$HOME/csky_wrapper/csky-abiv2-elf-$t"
  cat > "$W" <<'WRAP'
#!/bin/bash
# CSKY toolchain wrapper: 在 macOS 上通过 Colima 运行 x86_64 Linux 工具
: "${HOME:=$(eval echo "~$(id -un)")}"   # SCons 等调用方可能清空 HOME
: "${CSKY_TOOLCHAIN_DIR:=$HOME/yoc_sdk/csky_toolchain}"
: "${COLIMA_SSH_CONFIG:=$HOME/.colima/colima_ssh_config}"
: "${QEMU_LD_PREFIX:=$HOME/x86_64-rootfs}"
export QEMU_LD_PREFIX
TOOL_NAME=$(basename "$0")
CWD="$(pwd)"
cmd="cd '$CWD' && exec '$CSKY_TOOLCHAIN_DIR/bin/$TOOL_NAME'"
for arg in "$@"; do
    esc=${arg//\'/\'\\\'\'}
    cmd="$cmd '$esc'"
done
exec ssh -F "$COLIMA_SSH_CONFIG" colima "$cmd"
WRAP
  chmod +x "$W"
done
echo "✓ 已生成 18 个 wrapper: $HOME/csky_wrapper (toolchain: $CSKY_TOOLCHAIN_DIR)"