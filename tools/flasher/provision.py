#!/usr/bin/env python3
"""
PHY6220 量产配置工具 — 新板一站式配置

把「MAC 分配 → FCDS 写入 → 固件烧录 → 启动验证」串成一条命令，
并维护 MAC 分配账本，确保每块板子 MAC 唯一、可追溯。

用法:
  python3 provision.py                    # 完整流程（自动分配 MAC）
  python3 provision.py --mac C8A001000003 # 指定 MAC
  python3 provision.py --force soft       # 无 RST 线的板
  python3 provision.py --skip-flash       # 只写 FCDS，不烧固件（已烧过的板）
  python3 provision.py --list             # 查看 MAC 账本
  python3 provision.py --port /dev/...    # 指定串口

流程（7 个 STAGE）:
  1. MAC 分配（查账本 → 分配下一个可用 MAC）
  2. 进入下载模式 + 握手
  3. 检查 flash 状态（bomtb / FCDS / boot / prim）
  4. 写入 FCDS（MAC + 默认 freqoff）
  5. 烧录固件（boot + prim，如 --skip-flash 则跳过）
  6. 回 APP
  7. 启动验证（抓 hello world / STEP 日志）

MAC 账本: phy6220-dev/tools/flasher/mac_ledger.csv
  格式: mac,serial,port,date,status
"""
import sys
import os
import io
import time
import csv
import serial
import argparse
import hashlib
from datetime import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

from config import SERIAL_PORT as DEFAULT_PORT
from enter_download import connect_download, return_to_app
from phy6220_flash import phyflasher
from fcds_guard import check_erase_safe
from write_fcds import parse_mac, mac_to_flash, flash_to_mac, build_fcds

# ── 常量 ──────────────────────────────────────────────────
PHY_FLASH_ADDR = 0x11000000
FCDS_FLASH_OFFSET = 0x4000
FCDS_MEM_ADDR = 0x11004000
FCDS_SIZE = 0x1000
BOMTB_FLASH = 0x2000
BOOT_FLASH = 0x9000
PRIM_FLASH = 0x11000
BOMTB_WORD0 = 0x00000001
BOMTB_WORD2 = 0x1FFF2000

MAC_PREFIX = [0xC8, 0xA0, 0x01]  # 自分配 OUI 前缀
LEDGER_PATH = os.path.join(SCRIPT_DIR, 'mac_ledger.csv')

YOC_WORKSPACE = os.environ.get('YOC_WORKSPACE', os.path.expanduser('~/yoc_workspace'))
SOLUTION = os.environ.get('SOLUTION', 'helloworld')
BOOT_PATH = os.environ.get('BOOT_BIN') or os.path.join(
    YOC_WORKSPACE, 'boards', 'phy6220_evb', 'bootimgs', 'boot')
PRIM_PATH = os.environ.get('PRIM_BIN') or os.path.join(
    YOC_WORKSPACE, 'solutions', SOLUTION, 'yoc_new.bin')

TOTAL_STAGES = 8

# ── 日志工具 ──────────────────────────────────────────────
_stage_start = None

def stage_begin():
    global _stage_start
    _stage_start = time.time()

def stage_log(stage, name, status='OK', **kwargs):
    global _stage_start
    elapsed = ''
    if _stage_start is not None:
        elapsed = ' elapsed=%.2fs' % (time.time() - _stage_start)
        _stage_start = None
    fields = ''.join(' %s=%s' % (k, v) for k, v in kwargs.items())
    print('[STAGE %d/%d] %s ...... [%s]%s%s' % (stage, TOTAL_STAGES, name, status, fields, elapsed))
    sys.stdout.flush()


# ── MAC 账本 ──────────────────────────────────────────────
def load_ledger():
    """读取 MAC 账本，返回 list of dict"""
    if not os.path.isfile(LEDGER_PATH):
        return []
    rows = []
    with open(LEDGER_PATH, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return rows

def save_ledger(rows):
    """写入 MAC 账本"""
    with open(LEDGER_PATH, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['mac', 'serial', 'port', 'date', 'status'])
        writer.writeheader()
        for row in rows:
            writer.writerow(row)

def get_used_macs(rows):
    """已成功占用的 MAC（去掉冒号统一大写）。FAIL 记录不算占用，允许返工重试。"""
    return {row['mac'].replace(':', '').upper() for row in rows
            if not str(row['status']).upper().startswith('FAIL')}

def _norm_mac(mac_str):
    return mac_str.replace(':', '').upper()

def _fmt_mac(mac_str):
    m = _norm_mac(mac_str)
    return ':'.join(m[i:i + 2] for i in range(0, 12, 2))

def allocate_mac(rows, requested_mac=None):
    """分配下一个可用 MAC。requested_mac 优先，冲突则报错。"""
    used = get_used_macs(rows)
    if requested_mac:
        mac_str = _fmt_mac(requested_mac)
        if _norm_mac(mac_str) in used:
            print('错误: MAC %s 已在账本中且状态非 FAIL，拒绝重复使用！' % mac_str)
            sys.exit(1)
        mac = parse_mac(mac_str)
        return mac, mac_str

    # 自动分配：从 C8A010000001 开始递增
    for suffix in range(1, 0x1000000):
        mac = MAC_PREFIX + [(suffix >> 16) & 0xFF, (suffix >> 8) & 0xFF, suffix & 0xFF]
        mac_str = '%02X:%02X:%02X:%02X:%02X:%02X' % tuple(mac)
        if _norm_mac(mac_str) not in used:
            return mac, mac_str
    print('错误: MAC 地址耗尽')
    sys.exit(1)

def record_mac(rows, mac_str, serial, port, status):
    """记录 MAC 到账本"""
    rows.append({
        'mac': mac_str,
        'serial': serial or '',
        'port': port or '',
        'date': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'status': status,
    })
    save_ledger(rows)


# ── Flash 检查 ────────────────────────────────────────────
def check_flash(phy):
    """检查 flash 关键分区，返回 dict"""
    results = {}
    b0 = phy.read_reg(PHY_FLASH_ADDR + BOMTB_FLASH)
    b2 = phy.read_reg(PHY_FLASH_ADDR + BOMTB_FLASH + 0x08)
    results['bomtb_ok'] = (b0 == BOMTB_WORD0 and b2 == BOMTB_WORD2)

    fcds_word0 = phy.read_reg(PHY_FLASH_ADDR + FCDS_FLASH_OFFSET)
    results['fcds_empty'] = (fcds_word0 == 0xFFFFFFFF or fcds_word0 is None)
    results['fcds_word0'] = fcds_word0 or 0

    if not results['fcds_empty']:
        fcds_raw = phy.ReadBusTobArray(FCDS_MEM_ADDR, 6)
        if fcds_raw:
            flash_bytes = list(fcds_raw[:6])
            existing_mac = flash_to_mac(flash_bytes)
            results['existing_mac'] = '%02X:%02X:%02X:%02X:%02X:%02X' % tuple(existing_mac)

    # boot 首字应是 SRAM 向量（0x1FFFxxxx）
    boot0 = phy.read_reg(PHY_FLASH_ADDR + BOOT_FLASH)
    results['boot_ok'] = (boot0 is not None and (boot0 & 0xFFFF0000) == 0x1FFF0000)

    # prim 首字
    prim0 = phy.read_reg(PHY_FLASH_ADDR + PRIM_FLASH)
    results['prim_present'] = (prim0 is not None and prim0 != 0xFFFFFFFF)

    return results

def flash_blob(phy, data, base, name):
    """擦除+写入一个 blob"""
    sectors = (len(data) + 0xFFF) // 0x1000
    assert check_erase_safe(base, sectors * 0x1000), 'fcds_guard refused erase at 0x%X' % base
    for i in range(sectors):
        phy.cmd_era4k(base + i * 0x1000)
        time.sleep(0.08)
    off = 0
    while off < len(data):
        ch = data[off:off + 0x800]
        if not phy.WriteBlockFlash(io.BytesIO(ch), base + off, len(ch)):
            raise RuntimeError('WRITE FAIL %s @0x%X' % (name, base + off))
        off += len(ch)

def write_fcds(phy, mac):
    """写入 FCDS（MAC + 默认 freqoff=0xFFFFFFFF）
    注意：FCDS 擦除是 provision 的合法操作，不经过 fcds_guard（与 write_fcds.py 一致）。
    """
    fcds_data = build_fcds(mac)
    phy.cmd_era4k(FCDS_FLASH_OFFSET)
    time.sleep(0.5)
    stream = io.BytesIO(bytes(fcds_data))
    if not phy.WriteBlockFlash(stream, FCDS_FLASH_OFFSET, len(fcds_data)):
        return False
    # 验证
    verify = phy.ReadBusTobArray(FCDS_MEM_ADDR, 6)
    if not verify:
        return False
    # ReadBusTobArray 实际可能多返回字节，只取前 6 字节比较
    verify_mac = flash_to_mac(list(verify)[:6])
    return verify_mac == list(mac)


# ── 设备证书注入（AT+CERT） ───────────────────────────────
CERT_CHUNK = 64   # AT+CERT DATA 单片字节数（CLI 输入缓冲 256B，64B→128 hex，留足余量）

def did_from_mac(vid_hex, mac):
    """DeviceID = VID(3B) + MAC(6B) + 序号(2B=0001)，22 位大写 hex。"""
    return vid_hex.upper() + ''.join('%02X' % b for b in mac) + '0001'

def _first_existing(paths):
    for p in paths:
        if p and os.path.isfile(p):
            return p
    return None

def resolve_cert_files(cert_dir, did, intermediate):
    """返回 (device_cert.der, device_key.raw, intermediate_ca_cert.der|None)。

    支持两种目录布局：
      cert_dir/<DID>/device_cert.der   （按设备分目录）
      cert_dir/device_cert.der         （已指向具体设备）
    """
    dev = _first_existing([
        os.path.join(cert_dir, did, 'device_cert.der'),
        os.path.join(cert_dir, 'device_cert.der'),
    ])
    key = _first_existing([
        os.path.join(cert_dir, did, 'device_key.raw'),
        os.path.join(cert_dir, 'device_key.raw'),
    ])
    if not dev:
        return None, None, None
    if not key:
        raise RuntimeError('device_key.raw not found (32B scalar). '
                           'run device-gb-factorytools/pki/issue_device_cert.sh first')
    inter = _first_existing([
        intermediate,
        os.path.join(cert_dir, 'intermediate_ca_cert.der'),
        os.path.join(cert_dir, '..', 'intermediate_ca_cert.der'),
        # <repo>/<device-repo>/certs/intermediate_ca_cert.der
        os.path.join(cert_dir, '..', '..', 'certs', 'intermediate_ca_cert.der'),
        # <repo>/certs/<品类>/<DID>/ 时，仓库根 certs/intermediate_ca_cert.der
        os.path.join(cert_dir, '..', '..', '..', 'certs', 'intermediate_ca_cert.der'),
    ])
    return dev, key, inter

def at_cmd(port, cmd, timeout=6.0):
    """发一条 AT 风格命令并等待行首 OK/ERR（APP 日志会混在串口输出里）。

    注意：不调用 reset_input_buffer —— macOS 某些 USB 串口上 tcflush 会连带丢掉
    紧随其后的响应；改为直接写命令、按行匹配。
    """
    try:
        port.write((cmd + '\r\n').encode('ascii'))
    except Exception:
        return False, '(write failed)'
    buf = bytearray()
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            d = port.read(256)
        except Exception:
            time.sleep(0.02)
            continue
        if not d:
            continue
        buf.extend(d)
        txt = buf.decode('ascii', 'replace')
        for line in txt.replace('\r', '\n').split('\n'):
            s = line.strip()
            if s.startswith('OK') or s.startswith('ERR'):
                return s.startswith('OK'), s
    return False, '(timeout)'

def query_did(port, retries=6, interval=0.6):
    """向设备查询自报 DeviceID（AT+DID）。

    BLE 未就绪时设备回 'ERR: DID not ready'，此时重试等待；全部失败返回 None。
    绝不用本地 MAC 兜底——FCDS 存储字节序与 BLE 实际 MAC 可能不一致，猜错会绑错设备。
    """
    for _ in range(retries):
        try:
            port.write(b'AT+DID\r\n')
        except Exception:
            time.sleep(interval)
            continue
        buf = bytearray()
        t0 = time.time()
        got = None
        while time.time() - t0 < 2.0:
            try:
                d = port.read(256)
            except Exception:
                time.sleep(0.02)
                continue
            if not d:
                continue
            buf.extend(d)
            txt = buf.decode('ascii', 'replace')
            for line in txt.replace('\r', '\n').split('\n'):
                s = line.strip()
                if s.startswith('DID='):
                    v = s.split('=', 1)[1].strip().upper()
                    if v and set(v) != {'0'} and len(v) == 22:
                        got = v
                        break
                if s.startswith('ERR') and 'DID not ready' in s:
                    got = 'NOT_READY'
            if got:
                break
        if got and got != 'NOT_READY':
            time.sleep(0.2)
            return got
        time.sleep(interval)
    return None

def hard_reset(port, settle=1.2):
    """DTR 脉冲复位（同 enter_download 的硬复位用法），随后等 settle 秒。"""
    try:
        port.dtr = True
        time.sleep(0.12)
        port.dtr = False
    except Exception:
        pass
    time.sleep(settle)

def reset_into_window(port, timeout=8.0):
    """复位并等产测窗口横幅出现。

    返回 (ok, text)。窗口只在 NVS 无证书时打开，所以 ok=False 通常意味着
    设备已有证书（此时 AT+DID 可用，可回落到设备自报）。
    """
    hard_reset(port, settle=0.2)
    buf = bytearray()
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            d = port.read(256)
        except Exception:
            time.sleep(0.02)
            continue
        if not d:
            continue
        buf.extend(d)
        if b'cert window' in bytes(buf):
            return True, buf.decode('ascii', 'replace')
    return False, buf.decode('ascii', 'replace')

def push_cert(port, chain, key_raw):
    """按 AT+CERT 协议分片写入证书链与 32B 私钥，返回 (ok, last_msg)。"""
    ok, msg = at_cmd(port, 'AT+CERT BEGIN cert %d' % len(chain))
    if not ok:
        return False, 'BEGIN cert: %s' % msg
    for off in range(0, len(chain), CERT_CHUNK):
        frag = chain[off:off + CERT_CHUNK].hex()
        ok, msg = at_cmd(port, 'AT+CERT DATA cert %d %s' % (off, frag))
        if not ok:
            return False, 'DATA cert @%d: %s' % (off, msg)
    ok, msg = at_cmd(port, 'AT+CERT BEGIN key %d' % len(key_raw))
    if not ok:
        return False, 'BEGIN key: %s' % msg
    ok, msg = at_cmd(port, 'AT+CERT DATA key 0 %s' % key_raw.hex())
    if not ok:
        return False, 'DATA key: %s' % msg
    ok, msg = at_cmd(port, 'AT+CERT COMMIT', timeout=10.0)
    if not ok:
        return False, 'COMMIT: %s' % msg
    return True, msg


# ── 主流程 ────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(description='PHY6220 量产配置工具')
    ap.add_argument('--mac', default=None, help='指定 MAC（如 C8A001000003），不指定则自动分配')
    ap.add_argument('--force', choices=['soft', 'hard'], default=None,
                    help='强制进下载路径：soft=只软入口(无RST线)；hard=只DTR硬复位')
    ap.add_argument('--skip-flash', action='store_true', help='跳过固件烧录（只写 FCDS）')
    ap.add_argument('--port', default=DEFAULT_PORT, help='串口设备（默认自动检测）')
    ap.add_argument('--list', action='store_true', help='查看 MAC 账本')
    ap.add_argument('--yes', action='store_true', help='跳过确认')
    ap.add_argument('--vid', default=os.environ.get('GB_VID', ''),
                    help='厂商 ID（如 B1C01A）；配合 --cert-dir 按 MAC 推导 DeviceID，留空跳过写证书')
    ap.add_argument('--cert-dir', default=os.environ.get('GB_CERT_DIR', ''),
                    help='证书目录：含 <DID>/device_cert.der 与 device_key.raw，'
                         '或直接平铺 device_cert.der/device_key.raw')
    ap.add_argument('--intermediate', default=os.environ.get('GB_INTERMEDIATE', ''),
                    help='中间 CA DER（可选；默认在 cert-dir 及其上一级找 intermediate_ca_cert.der）')
    args = ap.parse_args()

    if args.list:
        rows = load_ledger()
        if not rows:
            print('MAC 账本为空（%s）' % LEDGER_PATH)
        else:
            print('MAC 账本 (%d 条):' % len(rows))
            print('%-20s %-16s %-24s %-12s %s' % ('MAC', 'Serial', 'Port', 'Date', 'Status'))
            for row in rows:
                print('%-20s %-16s %-24s %-12s %s' %
                      (row['mac'], row['serial'], row['port'], row['date'], row['status']))
        return

    port_path = args.port
    if not port_path:
        print('错误: 未指定串口。用 --port /dev/... 或设置 SERIAL_PORT 环境变量')
        sys.exit(1)

    # ── STAGE 1: MAC 分配 ────────────────────────────────
    stage_begin()
    rows = load_ledger()
    serial_str = os.path.basename(port_path).replace('cu.usbserial-', '').replace('cu.wchusbserial', '')
    print('\n========================================')
    print('  provision.py — PHY6220 量产配置')
    print('  port=%s  mac=%s  force=%s' % (port_path, args.mac or 'auto', args.force))
    print('  skip_flash=%s' % args.skip_flash)
    print('========================================')

    print('  [1.1] 读取 MAC 账本: %s (%d 条)' % (LEDGER_PATH, len(rows)))
    mac, mac_str = allocate_mac(rows, args.mac)
    print('  [1.2] 分配 MAC=%s (serial=%s)' % (mac_str, serial_str))
    if not args.mac:
        used = get_used_macs(rows)
        print('  [1.3] 自动分配: 已用 %d 个 MAC，分配下一个可用' % len(used))
    else:
        print('  [1.3] 指定 MAC: %s' % args.mac)
    stage_log(1, 'MAC 分配', 'OK', mac=mac_str, serial=serial_str,
              ledger='%d records' % len(rows))

    # 确认
    if not args.yes:
        confirm = input('\n确认配置 MAC=%s 到 %s? (yes): ' % (mac_str, port_path))
        if confirm.strip().lower() != 'yes':
            print('已取消')
            sys.exit(0)

    # ── STAGE 2: 进入下载模式 + 握手 ────────────────────
    stage_begin()
    print('  [2.1] 打开串口 %s @115200' % port_path)
    port = serial.Serial(port_path, 115200, timeout=0.2)
    port.dtr = False
    port.rts = True
    print('  [2.2] DTR=False RTS=True (TM=低=APP模式)')
    print('  [2.3] 调用 connect_download(force=%s)...' % args.force)
    phy = connect_download(port, force=args.force)
    if phy is None:
        stage_log(2, '进入下载模式', 'FAIL', port=port_path)
        print('  [2.FAIL] 无法进入下载模式')
        print('          可能原因: APP没跑起来(FCDS空/TM悬空) + 无RST线无法硬复位')
        port.close()
        record_mac(rows, mac_str, serial_str, port_path, 'FAIL:download')
        sys.exit(1)
    print('  [2.4] 握手成功: ReadRevision/FlashUnlock/SetBaud/ExpFlashSize 全通过')
    stage_log(2, '进入下载模式', 'OK', mode='connected')

    # ── STAGE 3: 检查 flash 状态 ────────────────────────
    stage_begin()
    print('  [3.1] 读取 bomtb[0]/bomtb[2]...')
    print('  [3.2] 读取 FCDS[0]...')
    print('  [3.3] 读取 boot[0]...')
    print('  [3.4] 读取 prim[0]...')
    flash = check_flash(phy)
    details = 'bomtb=%s fcds=%s boot=%s prim=%s' % (
        'OK' if flash['bomtb_ok'] else 'BAD',
        'empty' if flash['fcds_empty'] else flash.get('existing_mac', '?'),
        'OK' if flash['boot_ok'] else 'BAD',
        'present' if flash['prim_present'] else 'empty')
    print('  [3.5] 结果: %s' % details)
    if not flash['bomtb_ok']:
        print('  [3.WARN] bomtb 损坏! boot@0x9000 可能需要重写')
    if flash['fcds_empty']:
        print('  [3.WARN] FCDS 为空! APP 可能无法启动(BLE 初始化失败)')
    if not flash['boot_ok']:
        print('  [3.WARN] boot 分区损坏!')
    if not flash['prim_present']:
        print('  [3.WARN] prim 分区为空!')
    stage_log(3, 'Flash 检查', 'OK', details=details)

    # ── STAGE 4: 写入 FCDS ──────────────────────────────
    stage_begin()
    if not flash['fcds_empty']:
        existing = flash.get('existing_mac', '?')
        if existing.replace(':', '').upper() == mac_str.replace(':', '').upper():
            print('  [4.1] FCDS 已有相同 MAC=%s，跳过' % existing)
            stage_log(4, 'FCDS 写入', 'SKIP', reason='same_mac', existing=existing)
        else:
            print('  [4.1] FCDS 已有 MAC=%s，将覆盖为 %s' % (existing, mac_str))
            if not args.yes:
                c = input('  确认覆盖? (yes): ')
                if c.strip().lower() != 'yes':
                    stage_log(4, 'FCDS 写入', 'SKIP', reason='user_cancelled')
                    port.close()
                    sys.exit(0)
            print('  [4.2] 擦除 FCDS 扇区 0x4000...')
            print('  [4.3] 写入 MAC + freqoff=0xFFFFFFFF...')
            ok = write_fcds(phy, mac)
            print('  [4.4] 验证: %s' % ('通过' if ok else '失败'))
            stage_log(4, 'FCDS 写入', 'OK' if ok else 'FAIL',
                      action='overwrite', mac=mac_str)
            if not ok:
                port.close()
                record_mac(rows, mac_str, serial_str, port_path, 'FAIL:fcds')
                sys.exit(1)
    else:
        print('  [4.1] FCDS 为空，写入新 MAC=%s' % mac_str)
        print('  [4.2] 擦除 FCDS 扇区 0x4000...')
        print('  [4.3] 写入 MAC + freqoff=0xFFFFFFFF...')
        ok = write_fcds(phy, mac)
        print('  [4.4] 验证: %s' % ('通过' if ok else '失败'))
        stage_log(4, 'FCDS 写入', 'OK' if ok else 'FAIL',
                  action='new', mac=mac_str)
        if not ok:
            port.close()
            record_mac(rows, mac_str, serial_str, port_path, 'FAIL:fcds')
            sys.exit(1)

    # ── STAGE 5: 烧录固件 ───────────────────────────────
    if args.skip_flash:
        stage_begin()
        print('  [5.SKIP] --skip-flash 指定跳过固件烧录')
        stage_log(5, '固件烧录', 'SKIP', reason='--skip-flash')
    else:
        stage_begin()
        print('  [5.1] 检查固件文件...')
        if not os.path.isfile(BOOT_PATH):
            stage_log(5, '固件烧录', 'FAIL', error='boot not found: %s' % BOOT_PATH)
            port.close()
            record_mac(rows, mac_str, serial_str, port_path, 'FAIL:no_boot')
            sys.exit(1)
        if not os.path.isfile(PRIM_PATH):
            stage_log(5, '固件烧录', 'FAIL', error='prim not found: %s' % PRIM_PATH)
            port.close()
            record_mac(rows, mac_str, serial_str, port_path, 'FAIL:no_prim')
            sys.exit(1)

        boot_data = open(BOOT_PATH, 'rb').read()
        prim_data = open(PRIM_PATH, 'rb').read()
        print('  [5.2] boot=%d bytes  prim=%d bytes' % (len(boot_data), len(prim_data)))
        print('  [5.3] 烧录 boot@0x9000...')
        try:
            flash_blob(phy, boot_data, BOOT_FLASH, 'boot')
            print('  [5.4] 烧录 prim@0x11000...')
            flash_blob(phy, prim_data, PRIM_FLASH, 'prim')
            prim_verify = phy.read_reg(PHY_FLASH_ADDR + PRIM_FLASH)
            print('  [5.5] 验证 prim[0]=0x%08X' % prim_verify)
            stage_log(5, '固件烧录', 'OK',
                      boot_size=len(boot_data), prim_size=len(prim_data),
                      prim_verify='0x%08X' % prim_verify)
        except Exception as e:
            stage_log(5, '固件烧录', 'FAIL', error=str(e))
            port.close()
            record_mac(rows, mac_str, serial_str, port_path, 'FAIL:flash')
            sys.exit(1)

    # ── STAGE 6: 回 APP ─────────────────────────────────
    stage_begin()
    dtr_fb = (args.force != 'soft')
    print('  [6.1] return_to_app: reset命令(TM=低) -> DTR兜底=%s' % dtr_fb)
    ok = return_to_app(port, timeout=6.0, dtr_fallback=dtr_fb)
    if not ok:
        stage_log(6, '回 APP', 'FAIL', dtr_fallback=dtr_fb)
        print('  [6.FAIL] reset 和 DTR 兜底都未能拉起 APP')
        if args.force == 'soft':
            print('          --force soft 模式: 无 RST 线，DTR 兜底被禁用')
            print('          若 APP 之前没跑起来(FCDS空/TM悬空)，reset 软复位也无法跳转到 APP')
            print('          解决: 接好 TM→RTS 线 或 TM 接 10K 下拉电阻后断电重上电')
        port.close()
        record_mac(rows, mac_str, serial_str, port_path, 'FAIL:return_app')
        sys.exit(1)
    print('  [6.2] APP 已拉起')
    stage_log(6, '回 APP', 'OK')

    # ── STAGE 7: 写设备证书到 kv（可选，需 --vid/--cert-dir） ──
    cert_written = False
    stage_begin()
    if not args.vid or not args.cert_dir:
        print('  [7.SKIP] 未指定 --vid/--cert-dir，跳过证书注入')
        stage_log(7, '写证书', 'SKIP', reason='no_vid_or_cert_dir')
    else:
        did_guess = did_from_mac(args.vid, mac)
        print('  [7.1] MAC=%s → DeviceID(推算)=%s' % (mac_str, did_guess))
        # 复位进入产测窗口：AT+CERT 只能赶在 BLE 起来之前下发，
        # 所以这里必须重新复位一次，拿满 20s 窗口（STAGE 6 的回 APP 可能已用掉大半）。
        win_ok, win_txt = reset_into_window(port)
        if win_ok:
            print('  [7.1] 产测窗口已打开，按产线 MAC 推算 DeviceID')
            did = did_guess
        else:
            # 设备已有证书（不开窗口）→ 退回设备自报 DID
            dev_did = query_did(port, retries=3, interval=0.4)
            if dev_did is None:
                print('  [7.1] 未见产测窗口且 AT+DID 无响应，按产线分配 MAC 推算')
                did = did_guess
            else:
                if dev_did != did_guess:
                    print('  [7.1] 推算 DID 与设备自报不一致，以设备为准（设备=%s 推算=%s）'
                          % (dev_did, did_guess))
                did = dev_did
        print('  [7.1] DeviceID=%s' % did)
        try:
            dev_path, key_path, inter_path = resolve_cert_files(
                args.cert_dir, did, args.intermediate)
        except Exception as e:
            stage_log(7, '写证书', 'FAIL', error=str(e))
            port.close()
            record_mac(rows, mac_str, serial_str, port_path, 'FAIL:cert_key')
            sys.exit(1)
        if not dev_path:
            print('  [7.2] 未找到 %s 的证书，跳过（先跑 device-gb-factorytools/pki/issue_device_cert.sh）' % did)
            stage_log(7, '写证书', 'SKIP', reason='cert_not_found', did=did)
        else:
            device_cert = open(dev_path, 'rb').read()
            key_raw = open(key_path, 'rb').read()
            # PHY6220 只存设备证书：GB_CERT_CHAIN_MAX=600，中间 CA 由 App 从
            # /authinfo 的 CaCerts 取（SRAM 只有 57.4KB，放不下 1KB 链）。
            chain = device_cert
            inter_len = os.path.getsize(inter_path) if inter_path else 0
            print('  [7.2] device_cert=%dB (inter=%dB 不入 kv) chain=%dB key=%dB' % (
                len(device_cert), inter_len, len(chain), len(key_raw)))
            if len(key_raw) != 32:
                stage_log(7, '写证书', 'FAIL', error='key_raw must be 32B, got %dB' % len(key_raw))
                port.close()
                record_mac(rows, mac_str, serial_str, port_path, 'FAIL:cert_key_size')
                sys.exit(1)
            if len(chain) > 600:
                stage_log(7, '写证书', 'FAIL', error='chain %dB > 600' % len(chain))
                port.close()
                record_mac(rows, mac_str, serial_str, port_path, 'FAIL:cert_size')
                sys.exit(1)
            print('  [7.3] AT+CERT 分片写入（每片 %dB）...' % CERT_CHUNK)
            ok, msg = push_cert(port, chain, key_raw)
            if ok:
                cert_written = True
                print('  [7.4] %s' % msg)
                stage_log(7, '写证书', 'OK', did=did, cert=len(chain), key=len(key_raw))
            else:
                print('  [7.FAIL] %s' % msg)
                stage_log(7, '写证书', 'FAIL', error=msg)
                port.close()
                record_mac(rows, mac_str, serial_str, port_path, 'FAIL:cert_push')
                sys.exit(1)

    # ── STAGE 8: 重启 + 启动验证 ─────────────────────────
    stage_begin()
    if cert_written:
        # 窗口里 COMMIT 成功后窗口即退出并起 BLE，此时 CLI 已收不到 AT+REBOOT，
        # 所以用 DTR 硬复位让 gb_assoc_init 重新读一次 kv。
        print('  [8.1] DTR 复位使新证书生效...')
        hard_reset(port, settle=0.0)   # 立刻开监听，别错过启动日志里的证书行
    print('  [8.2] 监听 APP 输出 6 秒 @115200...')
    buf = bytearray()
    t0 = time.time()
    port.timeout = 0.2
    while time.time() - t0 < 6.0:
        try:
            d = port.read(256)
        except Exception:
            time.sleep(0.02)
            continue
        if d:
            buf.extend(d)
    txt = buf.decode('ascii', 'replace')
    app_ok = '###' in txt or 'hello world' in txt or 'STEP' in txt
    cert_ok = True
    if cert_written:
        # gb_assoc_init 日志：device cert chain=<n>B priv=1
        cert_ok = ('device cert chain=' in txt and 'priv=1' in txt)
    first_line = txt.strip().split('\n')[0][:80] if txt.strip() else '(empty)'
    print('  [8.3] 收到 %d bytes, app_ok=%s cert_ok=%s' % (len(buf), app_ok, cert_ok))
    if buf:
        print('  [8.4] 首行: %s' % first_line)
    port.close()

    if app_ok and cert_ok:
        stage_log(8, '启动验证', 'OK', app_running=True, cert_loaded=cert_written,
                  bytes=len(buf), first_line=first_line)
        record_mac(rows, mac_str, serial_str, port_path, 'OK')
    else:
        stage_log(8, '启动验证', 'WARN', app_running=app_ok, cert_loaded=cert_ok,
                  bytes=len(buf), first_line=first_line)
        if not app_ok:
            print('  [8.WARN] 未检测到 hello world / ###Welcome')
        if not cert_ok:
            print('  [8.WARN] 未在日志中看到证书生效（期望 device cert chain=<n>B priv=1）')
        if args.force == 'soft' and not app_ok:
            print('         无 RST 线的板: APP 起不来是 TM 引脚悬空导致，非固件问题')
        status = 'OK' if (app_ok and cert_ok) else (
            'WARN:cert_not_loaded' if app_ok else 'WARN:app_not_running')
        record_mac(rows, mac_str, serial_str, port_path, status)
        print('--- APP 输出 ---')
        print(txt[:500] if txt else '(empty)')

    # ── 汇总 ─────────────────────────────────────────────
    print('\n========================================')
    print('  配置完成')
    print('  MAC=%s  port=%s' % (mac_str, port_path))
    print('  app_running=%s  cert_written=%s' % (app_ok, cert_written))
    print('  账本: %s (%d 条)' % (LEDGER_PATH, len(rows) + 1))
    print('========================================')


if __name__ == '__main__':
    main()
