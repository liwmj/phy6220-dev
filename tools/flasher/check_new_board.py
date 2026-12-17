#!/usr/bin/env python3
"""检查新板子 FCDS 和 bomtb 状态（兼容不同接线方式）"""
import os
import sys
import serial
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from phy6220_flash import phyflasher

from config import SERIAL_PORT as PORT
# 方式1: 先手动发 reset 命令试试（芯片可能已经在下载模式）
print("=== 尝试连接 %s ===" % PORT)
print("")

# 先直接打开串口看看有没有 cmd>> 提示
ser = serial.Serial(PORT, 115200, timeout=1)
ser.dtr = False
ser.rts = False
time.sleep(0.1)
# 尝试 RTS 复位
ser.rts = True
time.sleep(0.1)
ser.rts = False
time.sleep(0.5)
data = ser.read(2048)
print("RTS复位后读到: %s" % repr(data[:100]))

if b'cmd>>:' not in data and b'fct>>:' not in data:
    # 尝试 DTR=False + RTS 复位
    print("尝试 DTR=False + RTS 复位...")
    ser.dtr = False
    ser.rts = True
    time.sleep(0.1)
    ser.rts = False
    time.sleep(0.5)
    ser.dtr = True
    time.sleep(0.5)
    data = ser.read(2048)
    print("DTR+RTS复位后读到: %s" % repr(data[:100]))

if b'cmd>>:' not in data and b'fct>>:' not in data:
    # 尝试不发 DTR，只 RTS
    print("尝试纯 RTS 复位（DTR 保持 False）...")
    ser.dtr = False
    ser.rts = True
    time.sleep(0.1)
    ser.rts = False
    time.sleep(1.0)
    data = ser.read(2048)
    print("读到: %s" % repr(data[:100]))

if b'cmd>>:' in data or b'fct>>:' in data:
    print("\n✓ 芯片已进入下载模式!")
    # 用 phyflasher 的后续方法
    phy = phyflasher.__new__(phyflasher)
    phy._port = ser
    phy.debug = False
    phy.tm = False
    phy.next = False
    phy.chip = 'Unknown'
    phy.cpbin = 0
    phy.autoerase = True
    phy.old_erase_start = 0x400000
    phy.old_erase_end = 0x400000
    phy.port = PORT
    phy.tg7100 = False
    phy.baud = 115200

    ser.baudrate = 115200
    ser.timeout = 0.2

    if not phy.ReadRevision():
        print("读取芯片版本失败")
        ser.close()
        sys.exit(1)
    phy.flash_size = 0x80000
    phy.patch_addr_flash = 0
    phy.ExpFlashSize()

    # 读 FCDS
    fcds_data = phy.ReadBusTobArray(0x11004000, 0x1000)
    if fcds_data is None:
        print("读取 FCDS 失败")
        ser.close()
        sys.exit(1)

    non_ff = sum(1 for b in fcds_data if b != 0xFF)
    print("")
    print("FCDS 非空字节数: %d / 4096" % non_ff)
    if non_ff > 0:
        print("状态: ✓ FCDS 有数据（完好）")
        print("")
        print("前 64 字节:")
        for i in range(0, 64, 4):
            word = int.from_bytes(fcds_data[i:i+4], 'little')
            print("  0x%04X: 0x%08X" % (0x4000 + i, word))
    else:
        print("状态: ✗ FCDS 为空")

    # 检查 bomtb
    bomtb0 = phy.read_reg(0x11002000)
    bomtb2 = phy.read_reg(0x11002008)
    b0_ok = "OK" if bomtb0 == 0x00000001 else "BAD"
    b2_ok = "OK" if bomtb2 == 0x1FFF2000 else "BAD"
    print("")
    print("bomtb[0]: 0x%08X (%s)" % (bomtb0, b0_ok))
    print("bomtb[2]: 0x%08X (%s)" % (bomtb2, b2_ok))

    ser.close()
else:
    print("\n✗ 无法进入下载模式")
    print("请检查:")
    print("  1. TM 引脚是否接 VDD（下载模式）")
    print("  2. TXD/RXD 是否接反")
    print("  3. 板子是否供电")
    ser.close()
    sys.exit(1)
