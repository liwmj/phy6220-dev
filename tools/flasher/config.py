#!/usr/bin/env python3
"""共享配置：串口等，均可通过环境变量覆盖。

所有 flasher 脚本通过 `from config import SERIAL_PORT` 使用，
避免各脚本写死设备路径。设置方式：
    export SERIAL_PORT=/dev/cu.usbserial-XXXX
或写入仓库根目录 .env（见 scripts/env.sh）。
"""
import os

# 串口设备：优先 SERIAL_PORT 环境变量
SERIAL_PORT = os.environ.get('SERIAL_PORT', '/dev/cu.usbserial-BG03H6FY')
SERIAL_BAUD = int(os.environ.get('SERIAL_BAUD', '115200'))