#!/usr/bin/env python3
"""烧 yoc_new.bin + 官方 boot，进/出下载模式全部走"先软后硬、全程日志"的流程：
  - 进入下载：enter_download()  —— 软入口(AT+REBOOT + TM 高)，超时自动 DTR 兜底
  - 握手：ReadRevision / FlashUnlock / SetBaud
  - 烧录：boot@0x9000 + prim@0x11000
  - 回 APP：return_to_app()    —— 先 bootloader 'reset '，失败自动 DTR 兜底
"""
import serial, time, sys, os, io, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from phy6220_flash import phyflasher
from fcds_guard import check_erase_safe
from enter_download import enter_download, return_to_app

_ap = argparse.ArgumentParser(description='烧录 boot + yoc_new.bin（先软后硬进下载）')
_ap.add_argument('listen', nargs='?', type=float, default=6.0,
                 help='烧录后监听 APP 输出的秒数（默认 6.0）')
_ap.add_argument('--force', choices=['soft', 'hard'], default=None,
                 help='强制进下载路径：soft=只软入口(失败不兜底)；hard=跳过软入口直接 DTR 复位')
_args = _ap.parse_args()

from config import SERIAL_PORT as PORT

# 路径均可通过环境变量覆盖（见 scripts/env.sh / .env）
YOC_WORKSPACE = os.environ.get('YOC_WORKSPACE', os.path.expanduser('~/yoc_workspace'))
SOLUTION = os.environ.get('SOLUTION', 'helloworld')
BOOT = os.environ.get('BOOT_BIN') or os.path.join(
    YOC_WORKSPACE, 'solutions', SOLUTION, 'generated', 'data', 'boot')
if not os.path.isfile(BOOT):
    BOOT = os.path.join(YOC_WORKSPACE, 'boards', 'phy6220_evb', 'bootimgs', 'boot')
PRIM = os.environ.get('PRIM_BIN') or os.path.join(
    YOC_WORKSPACE, 'solutions', SOLUTION, 'yoc_new.bin')
LISTEN = _args.listen
FORCE = _args.force

boot = open(BOOT, 'rb').read()
prim = open(PRIM, 'rb').read()
print('boot %d bytes, prim(yoc_new.bin) %d bytes, prim hdr=%s'
      % (len(boot), len(prim), prim[:12].hex()))

phy = phyflasher(PORT, tm=True)     # 打开端口(115200)
port = phy._port

# 1) 进下载模式：先软后硬（--force soft/hard 可强制指定）
print('\n=== 进入下载模式（force=%s；先软入口，失败自动 DTR 兜底） ===' % FORCE)
mode = enter_download(port, soft_timeout=5.0, hard_timeout=1.5, soft_retries=3,
                      force=FORCE)
if mode is None:
    print('!! 无法进入下载模式，中止'); port.close(); sys.exit(1)
print('>>> 已进入下载模式，方式 = %s' % mode)

# 2) bootloader 握手（等价于 phy.Connect 的后半段）
port.baudrate = 115200
port.timeout = 0.2
if not phy.ReadRevision():
    print('!! ReadRevision 失败'); port.close(); sys.exit(1)
if not phy.FlashUnlock():
    print('!! FlashUnlock 失败'); port.close(); sys.exit(1)
phy.SetBaud(115200)
phy.flash_size = 0x80000
phy.patch_addr_flash = 0
phy.ExpFlashSize()

# 3) 烧录
def flash_blob(data, base, sectors, name):
    print('%s -> 0x%X, %d bytes, %d sectors' % (name, base, len(data), sectors))
    assert check_erase_safe(base, sectors * 0x1000)
    for i in range(sectors):
        phy.cmd_era4k(base + i * 0x1000); time.sleep(0.08)
    off = 0
    while off < len(data):
        ch = data[off:off+0x800]
        if not phy.WriteBlockFlash(io.BytesIO(ch), base + off, len(ch)):
            print('WRITE FAIL @0x%X' % (base + off)); port.close(); sys.exit(1)
        off += len(ch)
    print('  ok')

print('\n=== 烧录 ===')
flash_blob(boot, 0x9000, (len(boot) + 0xFFF) // 0x1000, 'boot')
flash_blob(prim, 0x11000, (len(prim) + 0xFFF) // 0x1000, 'prim_new')
print('VERIFY prim[0]=0x%08X  FCDS[0]=0x%08X'
      % (phy.read_reg(0x11011000), phy.read_reg(0x11004000)))

# 4) 回 APP：先 reset 命令；force=soft 时禁用 DTR 兜底（全程不碰 DTR）
print('\n=== 回到 APP（reset 命令，失败 %s 兜底） ==='
      % ('DTR' if FORCE != 'soft' else '无：force=soft 禁用 DTR'))
ok = return_to_app(port, timeout=6.0, dtr_fallback=(FORCE != 'soft'))

# 5) 再听一会儿确认 app 在跑
if ok and LISTEN > 0:
    buf = bytearray(); t0 = time.time()
    port.timeout = 0.2
    while time.time() - t0 < LISTEN:
        d = port.read(256)
        if d:
            buf.extend(d)
    txt = buf.decode('ascii', 'replace')
    print('--- APP 输出(%d 字节) ---' % len(buf))
    print(txt[:800])
    print('=== app 运行确认: %s ===' % ('hello world' in txt or '###Welcome' in txt))

port.close()