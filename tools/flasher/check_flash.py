#!/usr/bin/env python3
"""检查 flash 关键分区数据"""
from config import SERIAL_PORT
import serial, time

ser = serial.Serial(SERIAL_PORT, 115200, timeout=1.0)

def rdreg(addr):
    cmd = f'rdreg{addr:08x} '.encode()
    ser.write(cmd)
    time.sleep(0.15)
    resp = ser.read(2048)
    if b'=0x' in resp and b'#OK>>:' in resp:
        return int(resp[3:11], 16)
    return None

# 进入下载模式
ser.dtr = False; ser.rts = True; time.sleep(0.1); ser.rts = False; time.sleep(0.5)
resp = ser.read(2048)
print(f"Mode: {resp.strip()}")

# 检查关键地址
checks = [
    ("bomtb@0x2000", 0x11002000, 0x00000001),  # 应该是 0x00000001
    ("bomtb@0x2008", 0x11002008, 0x1FFF2000),  # 应该是 SRAM 地址
    ("FCDS@0x4000",  0x11004000, None),         # 可能是 0xFFFFFFFF
    ("boot@0x9000",  0x11009000, 0x1FFF2080),  # 我们的固件第一字
    ("boot@0x9004",  0x11009004, 0x1FFF2080),  # 向量表第二字
]

print("\nFlash 检查:")
for name, addr, expected in checks:
    val = rdreg(addr)
    status = ""
    if expected is not None:
        status = " ✓" if val == expected else f" ✗ (期望 0x{expected:08x})"
    print(f"  {name}: 0x{val:08x}{status}")

ser.close()
