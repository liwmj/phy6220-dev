#!/usr/bin/env bash
# 通用构建：在 YoC 工作区编译指定 solution，产物 yoc.elf
# 用法: ./build.sh [solution]   默认 helloworld；例如 ./build.sh myapp
# 环境变量: YOC_WORKSPACE(默认 ~/yoc_workspace) YOC_VENV(~/yoc_venv) JOBS(1) LOG(/tmp/yoc_build.log)
set +e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"
YOC_WORKSPACE="${YOC_WORKSPACE:-$HOME/yoc_workspace}"
YOC_VENV="${YOC_VENV:-$HOME/yoc_venv}"
SOLUTION="${1:-${SOLUTION:-helloworld}}"
JOBS="${JOBS:-1}"                      # 默认 -j1：并发会让 Colima SSH 崩溃 / 归档写坏
LOG="${LOG:-/tmp/yoc_build.log}"
SRC_DIR="$YOC_WORKSPACE/solutions/$SOLUTION"

[ -f "$YOC_VENV/bin/activate" ] && source "$YOC_VENV/bin/activate"

# 工具链优先级：PATH 已有 > macOS wrapper > 项目内工具链
if command -v csky-abiv2-elf-gcc >/dev/null 2>&1; then :;
elif [ -d "$HOME/csky_wrapper" ]; then export PATH="$HOME/csky_wrapper:$PATH";
elif [ -d "${CSKY_TOOLCHAIN_DIR:-$HOME/yoc_sdk/csky_toolchain}/bin" ]; then export PATH="${CSKY_TOOLCHAIN_DIR:-$HOME/yoc_sdk/csky_toolchain}/bin:$PATH";
fi

[ -d "$SRC_DIR" ] || { echo "solution 不存在: ${SRC_DIR}（先跑 scripts/setup_env.sh）"; exit 1; }

: > "$LOG"
cd "$SRC_DIR" || exit 1
# 清掉可能卡死的 colima SSH 复用（仅 macOS 有该配置时）
[ -f "$HOME/.colima/colima_ssh_config" ] && ssh -F "$HOME/.colima/colima_ssh_config" -O exit colima 2>/dev/null

{
  echo "== python: $(command -v python) $(python -V 2>&1)"
  echo "== scons : $(command -v scons)"
  echo "== gcc   : $(command -v csky-abiv2-elf-gcc)"
  echo "== build $SOLUTION start $(date) =="
} >> "$LOG" 2>&1

scons --board=phy6220_evb -j"$JOBS" >> "$LOG" 2>&1
RC=$?
echo "== BUILD EXIT $RC $(date) ==" >> "$LOG"
[ -f yoc.elf ] && stat -f "%Sm %N" yoc.elf >> "$LOG" 2>/dev/null || ls -l yoc.elf >> "$LOG" 2>/dev/null
exit $RC