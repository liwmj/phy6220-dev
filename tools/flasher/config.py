#!/usr/bin/env python3
"""共享配置：串口等，可被环境变量或仓库根 `.env` 覆盖。

串口优先级（高 -> 低）：
  1. 环境变量 SERIAL_PORT（命令行临时覆盖，最常用）
  2. 仓库根 `.env` 里的 SERIAL_PORT（项目默认值，已 gitignore）
  3. 自动检测：系统上恰好只有一个 USB 串口时直接使用
  4. 以上都没有 -> 空字符串，并在 stderr 提示（打开串口时会报错）
"""
import glob
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_DOTENV = os.path.join(_ROOT, '.env')

_PORT_PATTERNS = (
    '/dev/cu.usbserial-*',    # macOS（FTDI/CH340 等）
    '/dev/cu.wchusbserial*',  # macOS（WCH）
    '/dev/ttyUSB*',           # Linux
    '/dev/ttyACM*',           # Linux CDC-ACM
)


def _load_dotenv():
    """读取仓库根 .env；已导出的环境变量优先，文件里的值不会覆盖它。"""
    if not os.path.isfile(_DOTENV):
        return
    try:
        with open(_DOTENV, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                key, value = line.split('=', 1)
                key = key.strip()
                value = value.strip().strip('"\'')
                if not key or os.environ.get(key):
                    continue
                os.environ[key] = os.path.expandvars(os.path.expanduser(value))
    except OSError as e:
        sys.stderr.write('[config] 读取 %s 失败: %s\n' % (_DOTENV, e))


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


_load_dotenv()
SERIAL_BAUD = int(os.environ.get('SERIAL_BAUD', '115200'))
SERIAL_PORT = os.environ.get('SERIAL_PORT') or _auto_port()