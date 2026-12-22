#!/usr/bin/env bash
# 环境体检 + 自动修复：工具链 / wrapper / yoctools patch / board 补丁 / Python 依赖
# 用法: bash scripts/doctor.sh [--dry-run]
#   --dry-run  只报告问题，不执行修复
# 日志: 默认 /tmp/doctor.log（可用 DOCTOR_LOG 覆盖）；每个检查项打印结果与耗时
set +e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"

DRY=0
[ "$1" = "--dry-run" ] && DRY=1
LOG="${DOCTOR_LOG:-/tmp/doctor.log}"
OS="$(uname -s)"
: > "$LOG"

ok=0; fixed=0; bad=0
_start=0
_now() { perl -MTime::HiRes=time -e 'printf "%.2f", time' 2>/dev/null || date +%s; }
start_t() { _start="$(_now)"; }
el() { awk -v a="$_start" -v b="$(_now)" 'BEGIN{printf "%.2f", b-a}'; }
say() { echo "$*"; echo "$*" >> "$LOG"; }
pass() { say "  [OK] $1 ($(el)s)"; ok=$((ok+1)); }
info() { say "  [--] $1 ($(el)s)"; }
fail() { say "  [!!] $1 ($(el)s)"; bad=$((bad+1)); }

# 通过 $2 判断；不通过则执行 $3... 修复，并复验
verify_or_fix() {
  local desc="$1" test_cmd="$2"; shift 2
  start_t
  if eval "$test_cmd" >/dev/null 2>&1; then pass "$desc"; return; fi
  if [ "$DRY" = 1 ]; then
    say "  [FIX?] $desc ($(el)s)  ->  $*"
    fixed=$((fixed+1)); return
  fi
  say "  [FIX] $desc -> $*"
  { echo "---- $desc : $* ----"; "$@"; } >> "$LOG" 2>&1
  if eval "$test_cmd" >/dev/null 2>&1; then
    say "  [OK] ${desc}（已自动修复） ($(el)s)"; fixed=$((fixed+1))
  else
    say "  [!!] ${desc}（修复失败，见 ${LOG}） ($(el)s)"; bad=$((bad+1))
  fi
}

SCRIPT_T0="$(_now)"
say "========================================"
say "  PHY6220 环境体检 ($OS)  配置源: scripts/env.sh"
say "========================================"
say "  CSKY_TOOLCHAIN_DIR = $CSKY_TOOLCHAIN_DIR"
say "  YOC_WORKSPACE      = $YOC_WORKSPACE"
say "  YOC_VENV           = $YOC_VENV"
say "  SERIAL_PORT        = ${SERIAL_PORT:-（未设置，flasher 自动检测）}"
say "  LOG                = $LOG"
say ""

has_tc() { [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-elfabiv2-gcc" ] || [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-abiv2-elf-gcc" ]; }

# ---------- 1. 工具链本体（缺失时自动下载官方包） ----------
verify_or_fix "工具链: $CSKY_TOOLCHAIN_DIR" 'has_tc' \
  bash "$SCRIPT_DIR/install_toolchain.sh"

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
start_t
if eval "$PYTEST" >/dev/null 2>&1; then
  pass "Python 环境: $YOC_VENV (yoctools + SCons)"
elif [ "$DRY" = 1 ]; then
  say "  [FIX?] Python 环境缺失 ($(el)s)  ->  bash scripts/setup_env.sh（会重装依赖，可能耗时）"
  fixed=$((fixed+1))
else
  say "  [FIX] Python 环境缺失，执行 setup_env.sh（重装 yoctools/SCons，可能耗时）"
  bash "$SCRIPT_DIR/setup_env.sh" >> "$LOG" 2>&1
  if eval "$PYTEST" >/dev/null 2>&1; then
    pass "Python 环境（已自动修复）"
  else
    fail "Python 环境修复失败，见 $LOG"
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
verify_or_fix "YoC 组件: board + sdk_chip" \
  '[ -d "$YOC_WORKSPACE/boards/phy6220_evb" ] && [ -d "$YOC_WORKSPACE/components/sdk_chip_phy6220" ]' \
  bash "$SCRIPT_DIR/setup_env.sh"

# ---------- 7. 官方 board 补丁 ----------
verify_or_fix "board UART 补丁 (rvm_uart_drv_register)" \
  'grep -q rvm_uart_drv_register "$YOC_WORKSPACE/boards/phy6220_evb/src/uart/board_uart.c"' \
  bash "$SCRIPT_DIR/apply_yoc_patches.sh"
verify_or_fix "board CliRegion 补丁 (KEEP CliRegion)" \
  'grep -qF "KEEP (*(CliRegion))" "$YOC_WORKSPACE/boards/phy6220_evb/configs/gcc_csky.ld"' \
  bash "$SCRIPT_DIR/apply_yoc_patches.sh"
# BLE 发射功率 +5dBm：与 board 补丁独立检测，确保已装好的旧工作区也会补上
verify_or_fix "BLE TX power 补丁 (0dBm->+5dBm)" \
  'grep -q "g_rfPhyTxPower  = RF_PHY_TX_POWER_5DBM" "$YOC_WORKSPACE/components/drv_bt_phy6220/phy6220_hci.c" 2>/dev/null' \
  bash "$SCRIPT_DIR/apply_yoc_patches.sh"

# ---------- 8. 只提示，不修复 ----------
start_t
if [ -z "$SERIAL_PORT" ]; then
  info "SERIAL_PORT 未设置（flasher 自动检测唯一串口；多板请显式指定）"
elif [ -e "$SERIAL_PORT" ]; then
  pass "串口设备: $SERIAL_PORT"
else
  info "串口不存在（未接板或端口号不同）: $SERIAL_PORT —— 改 .env 或 SERIAL_PORT=... 覆盖"
fi
if [ "$OS" = "Darwin" ]; then
  start_t
  if colima status >/dev/null 2>&1; then
    pass "Colima VM"
  else
    fail "Colima VM 未运行 —— 执行: colima start --arch aarch64 --cpu 4 --memory 4 --disk 20 --vm-type vz --vz-rosetta"
  fi
fi

TOTAL="$(awk -v a="$SCRIPT_T0" -v b="$(_now)" 'BEGIN{printf "%.1f", b-a}')"
say ""
say "结果：OK=$ok  FIXED=$fixed  BAD=$bad  总耗时=${TOTAL}s"
if [ "$bad" -eq 0 ]; then
  say "环境正常，可以编译/烧录。日志: $LOG"
  exit 0
fi
say "仍有 $bad 项未解决；修复日志: $LOG"
exit 1