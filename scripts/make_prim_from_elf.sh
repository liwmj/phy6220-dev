#!/usr/bin/env bash
# 由 yoc.elf 生成可烧录镜像 yoc_new.bin（绕过 macOS 无法运行的 product 打包）
# 用法: ./make_prim_from_elf.sh [solution]
set +e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"
YOC_WORKSPACE="${YOC_WORKSPACE:-$HOME/yoc_workspace}"
YOC_VENV="${YOC_VENV:-$HOME/yoc_venv}"
SOLUTION="${1:-${SOLUTION:-helloworld}}"
SRC_DIR="$YOC_WORKSPACE/solutions/$SOLUTION"
LOG="${LOG:-/tmp/prim_make.log}"

[ -f "$YOC_VENV/bin/activate" ] && source "$YOC_VENV/bin/activate"
if command -v csky-abiv2-elf-gcc >/dev/null 2>&1; then :;
elif [ -d "$HOME/csky_wrapper" ]; then export PATH="$HOME/csky_wrapper:$PATH";
elif [ -d "${CSKY_TOOLCHAIN_DIR:-$HOME/yoc_sdk/csky_toolchain}/bin" ]; then export PATH="${CSKY_TOOLCHAIN_DIR:-$HOME/yoc_sdk/csky_toolchain}/bin:$PATH";
fi

[ -f "$SRC_DIR/yoc.elf" ] || { echo "缺少 $SRC_DIR/yoc.elf（先跑 build_helloworld.sh）"; exit 1; }
: > "$LOG"
cd "$SRC_DIR" || exit 1
{
  echo "== objcopy yoc.elf -> yoc_new.bin $(date) =="
  csky-abiv2-elf-objcopy -O binary yoc.elf yoc_new.bin
  echo "objcopy rc=$?"
  ls -l yoc_new.bin
} >> "$LOG" 2>&1
cat "$LOG"
exit 0