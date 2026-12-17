#!/usr/bin/env python3
"""
PHY6220 串口终端工具
用法: python3 uart_listen.py [baud]
默认 115200 波特率

功能：
  - 自动设置 DTR=True（正常启动模式）
  - 自动复位芯片
  - 实时显示串口输出
  - 支持键盘输入发送数据
  - 按 Ctrl+] 退出（Ctrl+C 也可以）

接线（DTR→RST，RTS→TM）时：
  - 本脚本自动控制 RTS=True(TM 低) → 正常启动 APP
  - 烧录脚本自动控制 RTS=False(TM 高) → 下载模式
  - DTR 脉冲(RST) 用于复位
  无需手动拔插线！
"""
import serial
import time
import sys
import threading
import termios
import tty

from config import SERIAL_PORT as PORT
baud = int(sys.argv[1]) if len(sys.argv) > 1 else 115200

ser = serial.Serial(PORT, baud, timeout=0.05)
print(f"串口 {PORT} @ {baud} baud")
print("RTS=True (TM低→正常启动), DTR 脉冲复位...")
print("按 Ctrl+] 或 Ctrl+C 退出\n")

# 设置正常启动模式并复位（DTR→RST，RTS→TM）
ser.rts = True   # TM=GND → 正常启动 APP
ser.dtr = True   # RST=LOW → 复位
time.sleep(0.1)
ser.dtr = False  # RST=HIGH → 释放，芯片启动
time.sleep(0.2)

running = True

def read_serial():
    """后台线程：持续读取串口输出"""
    while running:
        data = ser.read(256)
        if data:
            try:
                sys.stdout.write(data.decode('utf-8', errors='replace'))
                sys.stdout.flush()
            except:
                pass

def read_keyboard():
    """后台线程：读取键盘输入发送到串口"""
    global running
    old_settings = termios.tcgetattr(sys.stdin)
    try:
        tty.setraw(sys.stdin.fileno())
        while running:
            ch = sys.stdin.read(1)
            if ch == '\x1d':  # Ctrl+]
                running = False
                break
            if ch == '\x03':  # Ctrl+C
                running = False
                break
            ser.write(ch.encode())
    except:
        pass
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, old_settings)

# 启动线程
t_read = threading.Thread(target=read_serial, daemon=True)
t_key = threading.Thread(target=read_keyboard, daemon=True)
t_read.start()
t_key.start()

try:
    while running:
        time.sleep(0.1)
except KeyboardInterrupt:
    pass

running = False
print("\n\n退出")
ser.close()
