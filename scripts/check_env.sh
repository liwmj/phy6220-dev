#!/usr/bin/env bash
# 环境自检：打印解析后的所有路径并检查关键依赖
set +e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"

echo "==== 解析后的配置（优先级：环境变量 > .env > 默认值）===="
printf '  %-20s = %s\n' \
  PROJECT_DIR "$PROJECT_DIR" \
  YOC_SDK_HOME "$YOC_SDK_HOME" \
  CSKY_TOOLCHAIN_DIR "$CSKY_TOOLCHAIN_DIR" \
  YOC_WORKSPACE "$YOC_WORKSPACE" \
  YOC_VENV "$YOC_VENV" \
  SERIAL_PORT "${SERIAL_PORT:-（未设置，flasher 自动检测）}" \
  SERIAL_BAUD "$SERIAL_BAUD" \
  JOBS "$JOBS"
echo

ok=0; bad=0
chk() { if eval "$2" >/dev/null 2>&1; then echo "  [OK] $1"; ok=$((ok+1)); else echo "  [!!] $1"; bad=$((bad+1)); fi; }

echo "==== 依赖检查 ===="
chk "C-SKY 工具链 (PATH/wrapper/dir)" 'command -v csky-abiv2-elf-gcc || [ -d "$HOME/csky_wrapper" ] || [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-elfabiv2-gcc" ] || [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-abiv2-elf-gcc" ]'
chk "Python venv" '[ -f "$YOC_VENV/bin/activate" ]'
chk "YoC 工作区 solutions" '[ -d "$YOC_WORKSPACE/solutions" ]'
chk "board UART 补丁(rvm_uart_drv_register)" 'grep -q rvm_uart_drv_register "$YOC_WORKSPACE/boards/phy6220_evb/src/uart/board_uart.c"'
chk "board CliRegion 补丁" 'grep -q CliRegion "$YOC_WORKSPACE/boards/phy6220_evb/configs/gcc_csky.ld"'
if [ -z "$SERIAL_PORT" ]; then
  echo "  [??] SERIAL_PORT 未设置（flasher 会自动检测唯一串口；多板请显式指定）"
elif [ -e "$SERIAL_PORT" ]; then echo "  [OK] 串口 $SERIAL_PORT"; ok=$((ok+1)); else echo "  [??] 串口不存在(未接板子?) $SERIAL_PORT"; fi

echo
echo "结果：OK=$ok  BAD=$bad"
[ "$bad" -eq 0 ] && echo "环境看起来正常。" || echo "有检查未通过；请对照上面 [!!] 项修复，或编辑 $PROJECT_DIR/.env"