#!/usr/bin/env python3
"""读取 FCDS 分区 (0x4000-0x4FFF) 内容，验证是否被擦除"""
from config import SERIAL_PORT
import serial, time

ser = serial.Serial(SERIAL_PORT, 115200, timeout=1.0)

# 进入下载模式
ser.dtr = False; ser.rts = True; time.sleep(0.1); ser.rts = False; time.sleep(0.5)
ser.read(2048)

def rdreg(addr):
    cmd = f'rdreg{addr:08x} '.encode()
    ser.write(cmd); time.sleep(0.15)
    resp = ser.read(2048)
    if b'=0x' in resp and b'#OK>>:' in resp:
        return int(resp[3:11], 16)
    return None

print('=== FCDS 分区 (Flash 0x4000-0x4FFF, 4KB) ===')
print()

all_ff = True
non_ff_count = 0

# 读取前 128 个字 (512 bytes)
for row in range(16):
    vals = []
    for col in range(8):
        offset = (row * 8 + col) * 4
        addr = 0x11004000 + offset
        val = rdreg(addr)
        if val is None:
            vals.append('--------')
        else:
            if val != 0xFFFFFFFF:
                all_ff = False
                non_ff_count += 1
            vals.append(f'{val:08X}')
    offset = row * 8 * 4
    print(f'  0x{0x4000+offset:04X}: {" ".join(vals)}')

print()
if all_ff:
    print('结论: FCDS 全部为 0xFFFFFFFF — 确认已完全擦除')
else:
    print(f'结论: FCDS 有 {non_ff_count} 个非 0xFF 字 — 部分数据存在')

ser.close()
