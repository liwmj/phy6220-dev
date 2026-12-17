#!/usr/bin/env python3
"""共享配置：串口等，均可通过环境变量覆盖。

串口优先级：
  1. 环境变量 SERIAL_PORT
  2. 自动检测：系统上恰好只有一个 USB 串口时直接使用
  3. 都没有 -> 空字符串，并在 stderr 给出提示（脚本打开串口时会报错）
"""
import glob
import os
import sys

SERIAL_BAUD = int(os.environ.get('SERIAL_BAUD', '115200'))

_PORT_PATTERNS = (
    '/dev/cu.usbserial-*',    # macOS（FTDI/CH340 等）
    '/dev/cu.wchusbserial*',  # macOS（WCH）
    '/dev/ttyUSB*',           # Linux
    '/dev/ttyACM*',           # Linux CDC-ACM
)


def detect_ports():
    """返回系统上看起来像 USB 串口的设备列表。"""
    found = []
    for pattern in _PORT_PATTERNS:
        found.extend(sorted(glob.glob(pattern)))
    return found


def _auto_port():
    ports = detect_ports()
    if len(ports) == 1:
        sys.stderr.write('[config] 使用自动检测串口: %s\n' % ports[0])
        return ports[0]
    if len(ports) > 1:
        sys.stderr.write(
            '[config] 检测到多个串口，请用 SERIAL_PORT 指定: %s\n' % ', '.join(ports))
    else:
        sys.stderr.write(
            '[config] 未检测到串口，请设置 SERIAL_PORT=/dev/...（见 README「多项目、多串口同时调试」）\n')
    return ''


SERIAL_PORT = os.environ.get('SERIAL_PORT') or _auto_port()