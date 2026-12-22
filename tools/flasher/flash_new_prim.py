#!/usr/bin/env python3
"""烧 yoc_new.bin + 官方 boot，进/出下载模式全部走"先软后硬、全程日志"的流程：
  - 进入下载：enter_download()  —— 软入口(AT+REBOOT + TM 高)，超时自动 DTR 兜底
  - 握手：ReadRevision / FlashUnlock / SetBaud
  - 烧录：boot@0x9000 + prim@0x11000
  - FCDS：空则自动写 MAC，已有则跳过
  - 回 APP：return_to_app()    —— 先 bootloader 'reset '，失败自动 DTR 兜底

产线日志格式：
  [STAGE x/N] 阶段名 ...... [OK|FAIL|SKIP] elapsed=Xs
  关键字段用 key=value 打印，便于 grep/解析
"""
import serial, time, sys, os, io, argparse, hashlib, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from phy6220_flash import phyflasher
from fcds_guard import check_erase_safe
from enter_download import enter_download, return_to_app

# ── 日志工具 ──────────────────────────────────────────────
_stage_start = None

def stage_log(stage, total, name, status='OK', **kwargs):
    """产线日志：[STAGE x/N] name ...... status  key=val key=val"""
    global _stage_start
    elapsed = ''
    if _stage_start is not None:
        elapsed = ' elapsed=%.2fs' % (time.time() - _stage_start)
        _stage_start = None
    fields = ''.join(' %s=%s' % (k, v) for k, v in kwargs.items())
    print('[STAGE %d/%d] %s ...... [%s]%s%s' % (stage, total, name, status, fields, elapsed))
    sys.stdout.flush()

def stage_begin():
    global _stage_start
    _stage_start = time.time()

TOTAL_STAGES = 7

# ── 参数解析 ──────────────────────────────────────────────
_ap = argparse.ArgumentParser(description='烧录 boot + yoc_new.bin（先软后硬进下载）')
_ap.add_argument('listen', nargs='?', type=float, default=6.0,
                 help='烧录后监听 APP 输出的秒数（默认 6.0）')
_ap.add_argument('--force', choices=['soft', 'hard'], default=None,
                 help='强制进下载路径：soft=只软入口(失败不兜底)；hard=跳过软入口直接 DTR 复位')
_args = _ap.parse_args()

from config import SERIAL_PORT as PORT

# ── 路径解析 ──────────────────────────────────────────────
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

# ── STAGE 1: 文件检查 ────────────────────────────────────
stage_begin()
print('\n========================================')
print('  flash_new_prim.py — 产线烧录')
print('  port=%s solution=%s force=%s' % (PORT, SOLUTION, FORCE))
print('========================================')

if not os.path.isfile(BOOT):
    stage_log(1, TOTAL_STAGES, '文件检查', 'FAIL', boot=BOOT, error='not found')
    sys.exit(1)
if not os.path.isfile(PRIM):
    stage_log(1, TOTAL_STAGES, '文件检查', 'FAIL', prim=PRIM, error='not found')
    sys.exit(1)

boot = open(BOOT, 'rb').read()
prim = open(PRIM, 'rb').read()
stage_log(1, TOTAL_STAGES, '文件检查', 'OK',
          boot_size=len(boot), prim_size=len(prim),
          prim_hdr=prim[:12].hex())

# ── STAGE 2: 打开串口 ────────────────────────────────────
stage_begin()
try:
    phy = phyflasher(PORT, tm=True)
    port = phy._port
except Exception as e:
    stage_log(2, TOTAL_STAGES, '打开串口', 'FAIL', port=PORT, error=str(e))
    sys.exit(1)
stage_log(2, TOTAL_STAGES, '打开串口', 'OK', port=PORT)

# ── STAGE 3: 进入下载模式 ────────────────────────────────
stage_begin()
mode = enter_download(port, soft_timeout=5.0, hard_timeout=1.5, soft_retries=3,
                      force=FORCE)
if mode is None:
    stage_log(3, TOTAL_STAGES, '进入下载模式', 'FAIL', force=FORCE)
    port.close(); sys.exit(1)
stage_log(3, TOTAL_STAGES, '进入下载模式', 'OK', mode=mode)

# ── STAGE 4: 握手 ────────────────────────────────────────
stage_begin()
port.baudrate = 115200
port.timeout = 0.2
if not phy.ReadRevision():
    stage_log(4, TOTAL_STAGES, '芯片握手', 'FAIL', step='ReadRevision')
    port.close(); sys.exit(1)
if not phy.FlashUnlock():
    stage_log(4, TOTAL_STAGES, '芯片握手', 'FAIL', step='FlashUnlock')
    port.close(); sys.exit(1)
phy.SetBaud(115200)
phy.flash_size = 0x80000
phy.patch_addr_flash = 0
phy.ExpFlashSize()
stage_log(4, TOTAL_STAGES, '芯片握手', 'OK', flash_size='0x80000')

# ── STAGE 5: 烧录 boot + prim ────────────────────────────
def flash_blob(data, base, name):
    sectors = (len(data) + 0xFFF) // 0x1000
    assert check_erase_safe(base, sectors * 0x1000), 'fcds_guard refused erase at 0x%X' % base
    for i in range(sectors):
        phy.cmd_era4k(base + i * 0x1000); time.sleep(0.08)
    off = 0
    while off < len(data):
        ch = data[off:off+0x800]
        if not phy.WriteBlockFlash(io.BytesIO(ch), base + off, len(ch)):
            raise RuntimeError('WRITE FAIL %s @0x%X' % (name, base + off))
        off += len(ch)

stage_begin()
try:
    flash_blob(boot, 0x9000, 'boot')
    flash_blob(prim, 0x11000, 'prim')
    prim_verify = phy.read_reg(0x11011000)
    fcds_word0 = phy.read_reg(0x11004000)
    stage_log(5, TOTAL_STAGES, '烧录 boot+prim', 'OK',
              boot_addr='0x9000', prim_addr='0x11000',
              prim_verify='0x%08X' % prim_verify,
              fcds_state='0x%08X' % fcds_word0)
except Exception as e:
    stage_log(5, TOTAL_STAGES, '烧录 boot+prim', 'FAIL', error=str(e))
    port.close(); sys.exit(1)

# ── STAGE 6: FCDS 处理 ───────────────────────────────────
FCDS_MEM_ADDR = 0x11004000
FCDS_FLASH_OFFSET = 0x4000
FCDS_SIZE = 0x1000
stage_begin()

if fcds_word0 == 0xFFFFFFFF or fcds_word0 is None:
    # FCDS 空，自动写 MAC
    sn = os.environ.get('BOARD_SN', '') or os.path.basename(PORT).replace('cu.usbserial-', '')
    h = hashlib.md5(sn.encode()).digest()
    mac = [0xC8, 0xA0, 0x01, h[0], h[1], h[2]]
    mac_str = '%02X:%02X:%02X:%02X:%02X:%02X' % tuple(mac)

    flash_mac = [mac[2], mac[3], mac[4], mac[5], mac[0], mac[1]]
    fcds_data = bytearray(b'\xFF' * FCDS_SIZE)
    for i in range(6):
        fcds_data[i] = flash_mac[i]

    from fcds_guard import check_erase_safe as _fcds_check
    assert _fcds_check(FCDS_FLASH_OFFSET, FCDS_SIZE)
    phy.cmd_era4k(FCDS_FLASH_OFFSET); time.sleep(0.5)
    stream = io.BytesIO(bytes(fcds_data))
    if not phy.WriteBlockFlash(stream, FCDS_FLASH_OFFSET, len(fcds_data)):
        stage_log(6, TOTAL_STAGES, 'FCDS 处理', 'FAIL', action='write', mac=mac_str, error='WriteBlockFlash failed')
        port.close(); sys.exit(1)
    verify = phy.ReadBusTobArray(FCDS_MEM_ADDR, 4)
    verify_val = int.from_bytes(verify, 'little') if verify else 0
    stage_log(6, TOTAL_STAGES, 'FCDS 处理', 'OK',
              action='auto_write', mac=mac_str, sn=sn,
              verify='0x%08X' % verify_val)
else:
    # FCDS 已有数据，读回 MAC
    fcds_raw = phy.ReadBusTobArray(FCDS_MEM_ADDR, 6)
    if fcds_raw:
        flash_bytes = list(fcds_raw[:6])
        readback_mac = [flash_bytes[4], flash_bytes[5], flash_bytes[0], flash_bytes[1],
                        flash_bytes[2], flash_bytes[3]]
        mac_str = '%02X:%02X:%02X:%02X:%02X:%02X' % tuple(readback_mac)
    else:
        mac_str = 'unknown'
    stage_log(6, TOTAL_STAGES, 'FCDS 处理', 'SKIP',
              action='existing', mac=mac_str,
              fcds_word0='0x%08X' % fcds_word0)

# ── STAGE 7: 回 APP + 监听确认 ───────────────────────────
stage_begin()
# capture 收集 return_to_app 期间读到的启动日志：APP 的 "boot model=" 往往在
# return_to_app 判定已启动时就被读走，若丢弃，本阶段监听会误判 app_running=False
boot_capture = bytearray()
ok = return_to_app(port, timeout=6.0, dtr_fallback=(FORCE != 'soft'),
                   capture=boot_capture)
if not ok:
    stage_log(7, TOTAL_STAGES, '回 APP', 'FAIL', dtr_fallback=(FORCE != 'soft'))
    port.close(); sys.exit(1)

# 监听 APP 输出
app_ok = False
if LISTEN > 0:
    # 发换行触发 CLI 提示符，获取新鲜 APP 输出
    try:
        port.write(b'\r\n')
    except Exception:
        pass
    buf = bytearray(); t0 = time.time()
    port.timeout = 0.2
    while time.time() - t0 < LISTEN:
        try:
            d = port.read(256)
        except Exception:
            time.sleep(0.02)
            continue
        if d:
            buf.extend(d)
    txt = buf.decode('ascii', 'replace')
    # 合并 return_to_app 阶段已读走的启动日志，避免漏判
    full_txt = boot_capture.decode('ascii', 'replace') + txt
    app_ok = any(m in full_txt for m in ['###', 'hello world', '###Welcome',
                                          'cli-uart', 'boot model='])
    # 解析 APP 打印的型号（如 "boot model=myapp-A100 gang=1"），供上层校验烧录型号
    _mm = re.search(r'boot model=(\S+)', full_txt)
    model_field = {'boot_model': _mm.group(1)} if _mm else {}
    # 打印 APP 输出摘要
    first_line = txt.strip().split('\n')[0][:80] if txt.strip() else (
        full_txt.strip().split('\n')[0][:80] if full_txt.strip() else '(empty)')
    stage_log(7, TOTAL_STAGES, '回 APP', 'OK' if app_ok else 'WARN',
              listen_sec=LISTEN, bytes=len(buf) + len(boot_capture),
              app_running=app_ok, first_line=first_line, **model_field)
    if not app_ok:
        print('--- APP 输出 ---')
        print((boot_capture.decode('ascii', 'replace') + txt)[:800])
else:
    stage_log(7, TOTAL_STAGES, '回 APP', 'OK', listen_sec=0)

port.close()

# ── 汇总 ─────────────────────────────────────────────────
print('\n========================================')
print('  烧录完成')
print('  port=%s solution=%s mode=%s' % (PORT, SOLUTION, mode))
print('  boot=%d prim=%d' % (len(boot), len(prim)))
if fcds_word0 == 0xFFFFFFFF or fcds_word0 is None:
    print('  mac=%s (auto from SN=%s)' % (mac_str, sn))
else:
    print('  mac=%s (existing, preserved)' % mac_str)
print('  app_running=%s' % app_ok)
print('========================================')
