#!/usr/bin/env python3
"""自动复位进【正常模式】并监听 UART（无需手动拔 3.3V）
   RTS -> TM : rts=True  => TM=GND  => 正常启动
   DTR -> RST: dtr=True 0.1s => 拉低复位, dtr=False => 释放, 芯片启动
用法: python3 reset_and_listen.py [秒数]
"""
import serial, time, sys

from config import SERIAL_PORT as PORT
secs = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0

p = serial.Serial(PORT, 115200, timeout=0.3)
# 先确保 TM=GND（正常模式）
p.rts = True
p.dtr = False
time.sleep(0.05)
p.reset_input_buffer()

# DTR 脉冲复位
print('pulse RST via DTR ...', flush=True)
p.dtr = True
time.sleep(0.15)
p.reset_input_buffer()
p.dtr = False
print('released, listening %.0fs ...' % secs, flush=True)

buf = bytearray()
t0 = time.time()
last = -1
while time.time() - t0 < secs:
    d = p.read(256)
    if d:
        buf.extend(d)
        sys.stdout.write(d.decode('ascii', 'replace')); sys.stdout.flush()
    s = int(time.time() - t0)
    if s != last and s % 10 == 0:
        last = s
        print('\n[%ds %d bytes]' % (s, len(buf)), flush=True)

print('\n=== total %d bytes ===' % len(buf))
for i in range(0, min(len(buf), 2048), 16):
    h = ' '.join('%02X' % b for b in buf[i:i+16])
    a = ''.join(chr(b) if 32 <= b < 127 else '.' for b in buf[i:i+16])
    print('  %04X: %-48s |%s|' % (i, h, a))
p.close()