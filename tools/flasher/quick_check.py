#!/usr/bin/env python3
"""快速验证串口输出"""
from config import SERIAL_PORT
import serial, time

ser = serial.Serial(SERIAL_PORT, 115200, timeout=0.1)
ser.dtr = True
ser.rts = True
time.sleep(0.1)
ser.rts = False
time.sleep(3.0)

data = b''
for i in range(30):
    time.sleep(0.1)
    read = ser.read(1024)
    if read:
        data += read

text = ''.join(chr(b) for b in data if 32 <= b < 127)
print(f'Output ({len(data)} bytes): {repr(text[:80])}')
ser.close()
