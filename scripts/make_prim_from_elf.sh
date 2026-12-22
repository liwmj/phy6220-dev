#!/usr/bin/env bash
# 由 yoc.elf 生成可烧录镜像 yoc_new.bin（绕过 macOS 无法运行的 product 打包）
# 用法: ./make_prim_from_elf.sh [solution]
#
# 退出码：0 = 成功；非 0 = 失败（调用方据此中止，避免继续烧录旧镜像）
set -uo pipefail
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

[ -f "$SRC_DIR/yoc.elf" ] || { echo "缺少 $SRC_DIR/yoc.elf（先跑 build.sh）"; exit 1; }
cd "$SRC_DIR" || exit 1

# 先删旧产物：objcopy 失败时绝不能留下上一次的 yoc_new.bin 供后续烧录
rm -f yoc_new.bin
: > "$LOG"
echo "== objcopy yoc.elf -> yoc_new.bin $(date) ==" >> "$LOG"
csky-abiv2-elf-objcopy -O binary yoc.elf yoc_new.bin >> "$LOG" 2>&1
OBJCOPY_RC=$?
echo "objcopy rc=$OBJCOPY_RC" >> "$LOG"

if [ "$OBJCOPY_RC" != "0" ] || [ ! -s yoc_new.bin ]; then
  echo "!! objcopy 失败 (rc=$OBJCOPY_RC) 或产物为空，详见 $LOG"
  rm -f yoc_new.bin
  tail -20 "$LOG"
  exit 1
fi

# 产物必须不旧于 yoc.elf，否则说明没有重新生成
if [ yoc_new.bin -ot yoc.elf ]; then
  echo "!! yoc_new.bin 比 yoc.elf 旧，疑似未重新生成（$LOG）"
  exit 1
fi

ls -l yoc_new.bin >> "$LOG" 2>&1
cat "$LOG"
exit 0