#!/usr/bin/env python3
"""快速验证串口输出：DTR 复位（RST）后监听几秒，打印 APP 启动日志。

用法: python3 quick_check.py [端口] [监听秒数]
接线: DTR->RST, RTS->TM；复位时保持 TM 低（跑 APP）。
"""
import sys
import time

import serial

from config import SERIAL_PORT

port = sys.argv[1] if len(sys.argv) > 1 else SERIAL_PORT
secs = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0

if not port:
    sys.exit('请用 SERIAL_PORT 或第一个参数指定串口')

ser = serial.Serial(port, 115200, timeout=0.1)
ser.rts = True          # TM 低 -> 复位后跑 APP
time.sleep(0.05)
ser.reset_input_buffer()

ser.dtr = True          # DTR -> RST，低有效
time.sleep(0.12)
ser.dtr = False         # 释放复位

data = b''
deadline = time.time() + secs
while time.time() < deadline:
    data += ser.read(1024)
ser.close()

text = ''.join(chr(b) for b in data if 32 <= b < 127)
print('Output (%d bytes): %r' % (len(data), text[:200]))
sys.exit(0 if data else 1)