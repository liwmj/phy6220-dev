#!/usr/bin/env bash
# 把 overlay/ 下的最小补丁覆盖到 YoC 官方 board（~/yoc_workspace/boards/phy6220_evb）
# 幂等：重复执行安全。
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"
YOC_WORKSPACE="${YOC_WORKSPACE:-$HOME/yoc_workspace}"
BOARD_DIR="$YOC_WORKSPACE/boards/phy6220_evb"
SRC="$PROJECT_DIR/overlay/board_phy6220_evb"

[ -d "$BOARD_DIR" ] || {
  echo "未找到 $BOARD_DIR"
  echo "请先运行 scripts/setup_env.sh（其中包含 yoc install）"
  exit 1
}

install_file() {
  local rel="$1"
  local src="$SRC/$rel"
  local dst="$BOARD_DIR/$rel"
  [ -f "$src" ] || { echo "缺少 overlay 文件: $src"; exit 1; }
  mkdir -p "$(dirname "$dst")"
  cp "$src" "$dst"
  echo "  覆盖: $rel"
}

echo "== 应用官方 board 补丁到 $BOARD_DIR =="
# 关键修复：注册 uart0 设备，避免被 --gc-sections 回收导致控制台无输出
install_file "src/uart/board_uart.c"
# 保留 CliRegion 段，启用 ALIOS_CLI_CMD_REGISTER 自注册命令（ccs 等）
install_file "configs/gcc_csky.ld"

# ── 提高 BLE 发射功率 0dBm → +5dBm（QFN32 档位）──────────────────
# 目的：弱信号/未精细校准的板子，广播更易被手机（如 OPPO/ColorOS）接收。
# 幂等：已改过则跳过；用临时文件替换，兼容 macOS/Linux。
HCI_C="$YOC_WORKSPACE/components/drv_bt_phy6220/phy6220_hci.c"
if [ -f "$HCI_C" ]; then
  if grep -q 'g_rfPhyTxPower  = RF_PHY_TX_POWER_5DBM' "$HCI_C"; then
    echo "  BLE TX power 已是 5DBM（跳过）"
  elif grep -q 'g_rfPhyTxPower  = RF_PHY_TX_POWER_0DBM' "$HCI_C"; then
    sed 's/g_rfPhyTxPower  = RF_PHY_TX_POWER_0DBM;/g_rfPhyTxPower  = RF_PHY_TX_POWER_5DBM;/' \
        "$HCI_C" > "$HCI_C.tmp" && mv "$HCI_C.tmp" "$HCI_C"
    echo "  BLE TX power: 0DBM -> 5DBM"
  else
    echo "  [!!] 未找到 g_rfPhyTxPower 赋值行，跳过 TX power 补丁"
  fi
else
  echo "  (无 drv_bt_phy6220/phy6220_hci.c，跳过 TX power 补丁)"
fi
echo "== 完成。重新编译后生效。=="