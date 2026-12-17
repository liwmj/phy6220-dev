#!/usr/bin/env python3
"""
安全烧录 boot 固件到 flash 0x9000
只擦除 0x9000 扇区，不影响 bomtb 等其他分区
"""
import os
import serial, time, sys, io

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from phy6220_flash import phyflasher, ParseHexFile
from fcds_guard import check_erase_safe

from config import SERIAL_PORT as PORT
BINFILE = sys.argv[1] if len(sys.argv) > 1 else \
    os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'firmware', 'hello_world.bin')

# 读取 bin 文件
with open(BINFILE, 'rb') as f:
    bindata = f.read()
print(f"固件: {BINFILE} ({len(bindata)} bytes)")

# 连接芯片
phy = phyflasher(PORT, tm=True)
if not phy.Connect(115200):
    sys.exit(1)
phy.flash_size = 0x80000
phy.patch_addr_flash = 0
phy.ExpFlashSize()

# 只擦除 boot 扇区 (0x9000) — 先检查是否安全
if not check_erase_safe(0x9000):
    phy._port.close()
    sys.exit(1)
print("擦除 boot 扇区 0x9000...")
phy.cmd_era4k(0x9000)
time.sleep(0.5)

# 写入固件
print(f"写入 {len(bindata)} bytes 到 0x9000...")
stream = io.BytesIO(bindata)
ret = phy.WriteBlockFlash(stream, 0x9000, len(bindata))
if not ret:
    print("写入失败!")
    phy._port.close()
    sys.exit(1)
print("写入成功!")

# 验证
val = phy.read_reg(0x11009000)
print(f"验证 0x9000: 0x{val:08x} ({'✓' if val == 0x1FFF2080 else '✗'})")

# 检查 bomtb 是否还在
bomtb = phy.read_reg(0x11002000)
print(f"bomtb 0x2000: 0x{bomtb:08x} ({'✓' if bomtb == 0x00000001 else '✗ 被破坏!'})")

# 切换到正常模式测试（DTR→RST，RTS→TM）
print("\n切换正常启动模式...")
phy._port.rts = True    # TM=GND → 正常启动 APP
phy._port.dtr = True    # RST=LOW → 复位
time.sleep(0.1)
phy._port.dtr = False   # RST=HIGH → 释放启动
time.sleep(3.0)

phy._port.baudrate = 115200
phy._port.timeout = 3.0
data = phy._port.read(4096)
if data:
    text = ''.join(chr(b) for b in data if 32 <= b < 127)
    print(f"输出 ({len(data)} bytes): '{text[:60]}'")
else:
    print("无输出")

phy._port.close()
