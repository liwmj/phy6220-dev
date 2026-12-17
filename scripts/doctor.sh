#!/usr/bin/env bash
# 环境体检 + 自动修复：wrapper / yoctools patch / board 补丁 / Python 依赖
# 用法: bash scripts/doctor.sh [--dry-run]
#   --dry-run  只报告问题，不执行修复
set +e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"

DRY=0
[ "$1" = "--dry-run" ] && DRY=1
LOG="${DOCTOR_LOG:-/tmp/doctor_fix.log}"
OS="$(uname -s)"

ok=0; fixed=0; bad=0
pass() { echo "  [OK] $1"; ok=$((ok+1)); }
info() { echo "  [--] $1"; }
fail() { echo "  [!!] $1"; bad=$((bad+1)); }

# 通过 $2 判断；不通过则执行 $3... 修复，并复验
verify_or_fix() {
  local desc="$1" test_cmd="$2"; shift 2
  if eval "$test_cmd" >/dev/null 2>&1; then pass "$desc"; return; fi
  if [ "$DRY" = 1 ]; then
    echo "  [FIX?] $desc  ->  $*"
    fixed=$((fixed+1)); return
  fi
  echo "  [FIX] $desc"
  echo "---- $desc : $* ----" >> "$LOG"
  "$@" >> "$LOG" 2>&1
  if eval "$test_cmd" >/dev/null 2>&1; then
    echo "  [OK] $desc（已自动修复）"; fixed=$((fixed+1))
  else
    echo "  [!!] $desc（修复失败，见 $LOG）"; bad=$((bad+1))
  fi
}

echo "========================================"
echo "  PHY6220 环境体检 ($OS)  配置源: scripts/env.sh"
echo "========================================"
printf '  %-20s = %s\n' \
  CSKY_TOOLCHAIN_DIR "$CSKY_TOOLCHAIN_DIR" \
  YOC_WORKSPACE "$YOC_WORKSPACE" \
  YOC_VENV "$YOC_VENV" \
  SERIAL_PORT "$SERIAL_PORT"
echo

# ---------- 1. 工具链本体（无法自动修复，需要官方包） ----------
if [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-abiv2-elf-gcc" ] || [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-elfabiv2-gcc" ]; then
  pass "工具链存在: $CSKY_TOOLCHAIN_DIR"
else
  fail "工具链缺失: $CSKY_TOOLCHAIN_DIR
       请下载官方 csky-elfabiv2 包并解压到该目录，或设置 CSKY_TOOLCHAIN_DIR"
fi

# ---------- 2. macOS wrapper ----------
if [ "$OS" = "Darwin" ]; then
  verify_or_fix "工具链 wrapper (~/csky_wrapper)" \
    '[ -x "$HOME/csky_wrapper/csky-abiv2-elf-gcc" ] && [ -x "$HOME/csky_wrapper/csky-abiv2-elf-objcopy" ] \
     && grep -q "yoc_sdk/csky_toolchain" "$HOME/csky_wrapper/csky-abiv2-elf-gcc" \
     && grep -q "id -un" "$HOME/csky_wrapper/csky-abiv2-elf-gcc"' \
    bash "$SCRIPT_DIR/gen_csky_wrapper.sh"
fi

# ---------- 3. 工具链可执行（wrapper 生成后复验） ----------
verify_or_fix "工具链可执行(csky-abiv2-elf-gcc --version)" \
  'PATH="$HOME/csky_wrapper:$CSKY_TOOLCHAIN_DIR/bin:$PATH" csky-abiv2-elf-gcc --version' \
  bash "$SCRIPT_DIR/gen_csky_wrapper.sh"

# ---------- 4. Python 环境（venv + yoctools + SCons） ----------
PYTEST='[ -x "$YOC_VENV/bin/python" ] && "$YOC_VENV/bin/python" -c "import SCons, yoctools"'
if eval "$PYTEST" >/dev/null 2>&1; then
  pass "Python 环境: $YOC_VENV (yoctools + SCons)"
elif [ "$DRY" = 1 ]; then
  echo "  [FIX?] Python 环境缺失  ->  bash scripts/setup_env.sh（会重装依赖，可能耗时）"
  fixed=$((fixed+1))
else
  echo "  [FIX] Python 环境缺失，执行 setup_env.sh（重装 yoctools/SCons，可能耗时）"
  bash "$SCRIPT_DIR/setup_env.sh" >> "$LOG" 2>&1
  if eval "$PYTEST" >/dev/null 2>&1; then
    echo "  [OK] Python 环境（已自动修复）"; fixed=$((fixed+1))
  else
    echo "  [!!] Python 环境修复失败，见 $LOG"; bad=$((bad+1))
  fi
fi

# ---------- 5. yoctools patch（ARFLAGS -rcs / RANLIB 置空） ----------
patch_ok() {
  local b
  b="$("$YOC_VENV/bin/python" -c 'import yoctools.builder as b; print(b.__file__)' 2>/dev/null)"
  [ -n "$b" ] && grep -q "ARFLAGS='-rcs'" "$b" && grep -q "RANLIB=''" "$b"
}
verify_or_fix "yoctools macOS patch" 'patch_ok' \
  "$YOC_VENV/bin/python" "$SCRIPT_DIR/patch_yoctools.py"

# ---------- 6. YoC 工作区 ----------
verify_or_fix "YoC 工作区: $YOC_WORKSPACE/solutions" \
  '[ -d "$YOC_WORKSPACE/solutions" ]' \
  bash "$SCRIPT_DIR/setup_env.sh"

# ---------- 7. 官方 board 补丁 ----------
verify_or_fix "board UART 补丁 (rvm_uart_drv_register)" \
  'grep -q rvm_uart_drv_register "$YOC_WORKSPACE/boards/phy6220_evb/src/uart/board_uart.c"' \
  bash "$SCRIPT_DIR/apply_yoc_patches.sh"
verify_or_fix "board CliRegion 补丁 (KEEP CliRegion)" \
  'grep -qF "KEEP (*(CliRegion))" "$YOC_WORKSPACE/boards/phy6220_evb/configs/gcc_csky.ld"' \
  bash "$SCRIPT_DIR/apply_yoc_patches.sh"

# ---------- 8. 只提示，不修复 ----------
if [ -e "$SERIAL_PORT" ]; then
  pass "串口设备: $SERIAL_PORT"
else
  info "串口不存在（未接板或端口号不同）: $SERIAL_PORT —— 改 .env 或 SERIAL_PORT=... 覆盖"
fi
if [ "$OS" = "Darwin" ]; then
  if colima status >/dev/null 2>&1; then
    pass "Colima VM"
  else
    fail "Colima VM 未运行 —— 执行: colima start --arch x86_64 --cpu 4 --memory 4 --disk 20 --vz-rosetta"
  fi
fi

echo
echo "结果：OK=$ok  FIXED=$fixed  BAD=$bad"
if [ "$bad" -eq 0 ]; then
  echo "环境正常，可以编译/烧录。"
  exit 0
fi
echo "仍有 $bad 项未解决；修复日志: $LOG"
exit 1