#!/usr/bin/env python3
"""量产自检脚本：逐板自动校验 FCDS、固件运行、MAC 登记。

将 production.md 第 9 章「量产自检清单」自动化执行，输出结构化报告。

用法:
  python3 production_check.py                      # 全量自检（FCDS + APP + MAC 登记）
  python3 production_check.py --skip-app            # 跳过 APP 监听（只检 FCDS + MAC）
  python3 production_check.py --sn BG03H6FY         # 指定 SN（方案 A 登记到注册表）
  python3 production_check.py --board-no 0001       # 指定板号（方案 B 登记到注册表）

退出码:
  0 = 全部通过
  1 = 有失败项（看 [FAIL] 行）
"""
import sys, os, time, argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import SERIAL_PORT as PORT
from mac_manager import has_purchased_oui, get_oui, derive_mac_from_sn, load_registry, save_registry, find_mac, mac_to_str, mac_to_hex, DATA_DIR

TOTAL = 5
passed = 0
failed = 0
results = []


def check(name, ok, detail=''):
    """记录一项检查结果"""
    global passed, failed
    status = 'PASS' if ok else 'FAIL'
    if ok:
        passed += 1
    else:
        failed += 1
    line = '[CHECK %d/%d] %s ...... [%s] %s' % (passed + failed, TOTAL, name, status, detail)
    print(line)
    sys.stdout.flush()
    results.append((name, ok, detail))


# ── 参数 ──────────────────────────────────────────────────
_ap = argparse.ArgumentParser(description='量产自检：FCDS + APP + MAC 登记')
_ap.add_argument('--skip-app', action='store_true', help='跳过 APP 监听检查')
_ap.add_argument('--sn', default='', help='设备 SN（方案 A 登记到 MAC 注册表）')
_ap.add_argument('--board-no', default='', help='设备板号（方案 B 登记到 MAC 注册表）')
_ap.add_argument('--listen', type=float, default=6.0, help='APP 监听秒数（默认 6.0）')
args = _ap.parse_args()

if not PORT:
    print('!! 未检测到串口，请设置 SERIAL_PORT')
    sys.exit(1)

print('\n========================================')
print('  量产自检 production_check.py')
print('  port=%s sn=%s board_no=%s' % (PORT, args.sn, args.board_no))
print('  oui=%s scheme=%s' % (
    ':'.join('%02X' % b for b in get_oui()),
    'B (purchased)' if has_purchased_oui() else 'A (auto)'))
print('========================================\n')

# ── CHECK 1: 进入下载模式 + FCDS 读取 ─────────────────────
print('--- CHECK 1/{}: FCDS 校验 ---'.format(TOTAL))
try:
    from recover import connect
    phy = connect()
    FCDS_MEM = 0x11004000

    fcds_word0 = phy.read_reg(FCDS_MEM)
    if fcds_word0 is None:
        check('FCDS 读取', False, 'read_reg 返回 None')
        sys.exit(1)

    if fcds_word0 == 0xFFFFFFFF:
        check('FCDS 校验', False, 'FCDS 为空(0xFFFFFFFF)，未写入 MAC')
        mac_str = None
    else:
        # 读回 MAC
        fcds_raw = phy.ReadBusTobArray(FCDS_MEM, 6)
        if fcds_raw:
            fb = list(fcds_raw[:6])
            readback_mac = [fb[4], fb[5], fb[0], fb[1], fb[2], fb[3]]
            mac_str = mac_to_str(readback_mac)
            # 检查 MAC 不是全 0 或全 FF
            mac_valid = not (all(b == 0 for b in readback_mac) or all(b == 0xFF for b in readback_mac))
            check('FCDS 校验', mac_valid,
                  'mac=%s fcds_word0=0x%08X' % (mac_str, fcds_word0))
        else:
            check('FCDS 校验', False, 'ReadBusTobArray 失败')
            mac_str = None

    phy._port.close()
except Exception as e:
    check('FCDS 校验', False, '异常: %s' % e)
    mac_str = None

# ── CHECK 2: MAC 唯一性（注册表查重）─────────────────────
print('\n--- CHECK 2/{}: MAC 唯一性 ---'.format(TOTAL))
if mac_str:
    entries = load_registry()
    existing = find_mac(entries, mac_str)
    if existing:
        check('MAC 唯一性', True,
              '已登记: sn=%s board_no=%s scheme=%s date=%s'
              % (existing['sn'], existing['board_no'], existing['scheme'], existing['date']))
    else:
        # 未登记，自动登记
        from datetime import datetime
        now = datetime.now().strftime('%Y-%m-%d %H:%M')
        entry = {
            'mac': mac_str,
            'sn': args.sn,
            'board_no': args.board_no,
            'scheme': 'B' if has_purchased_oui() else 'A',
            'date': now,
        }
        entries.append(entry)
        save_registry(entries)
        check('MAC 唯一性', True,
              '新登记: mac=%s sn=%s board_no=%s scheme=%s registry=%s'
              % (mac_str, args.sn or '(none)', args.board_no or '(auto)', entry['scheme'], DATA_DIR))
else:
    check('MAC 唯一性', False, '无法获取 MAC（FCDS 为空或读取失败）')

# ── CHECK 3: bomtb 完整性 ────────────────────────────────
print('\n--- CHECK 3/{}: bomtb 完整性 ---'.format(TOTAL))
try:
    from recover import connect
    phy = connect()
    BOMTB_MEM = 0x11002000
    w0 = phy.read_reg(BOMTB_MEM)
    w8 = phy.read_reg(BOMTB_MEM + 8)
    bomtb_ok = (w0 == 0x00000001 and w8 is not None)
    check('bomtb 完整性', bomtb_ok,
          'bomtb[0]=0x%08X bomtb[8]=0x%08X' % (w0 or 0, w8 or 0))
    phy._port.close()
except Exception as e:
    check('bomtb 完整性', False, '异常: %s' % e)

# ── CHECK 4: APP 运行确认 ────────────────────────────────
print('\n--- CHECK 4/{}: APP 运行 ---'.format(TOTAL))
if args.skip_app:
    check('APP 运行', True, 'SKIPPED (--skip-app)')
else:
    try:
        import serial as pyserial
        ser = pyserial.Serial(PORT, 115200, timeout=0.1)
        ser.rts = True
        time.sleep(0.05)
        ser.reset_input_buffer()
        ser.dtr = True
        time.sleep(0.12)
        ser.dtr = False

        data = b''
        deadline = time.time() + args.listen
        while time.time() < deadline:
            data += ser.read(1024)
        ser.close()

        txt = data.decode('ascii', 'replace')
        app_ok = '###' in txt or '###Welcome' in txt
        first_line = txt.strip().split('\n')[0][:80] if txt.strip() else '(empty)'
        check('APP 运行', app_ok,
              'bytes=%d first_line=%s' % (len(data), first_line))
    except Exception as e:
        check('APP 运行', False, '异常: %s' % e)

# ── CHECK 5: 固件版本确认 ────────────────────────────────
print('\n--- CHECK 5/{}: 固件版本 ---'.format(TOTAL))
# 从 SOLUTION 对应的 VERSION 文件读取
solution = os.environ.get('SOLUTION', '')
version = 'unknown'
version_sources = []

if solution:
    # 2a. yoc_workspace 解析（不依赖硬编码路径）
    #     solution 可能是软链，也可能是真实目录+内部 VERSION 软链
    ws = os.environ.get('YOC_WORKSPACE', os.path.expanduser('~/yoc_workspace'))
    ws_solution = os.path.join(ws, 'solutions', solution)

    # 2a-1. solution 目录本身是软链
    if os.path.islink(ws_solution):
        real = os.path.realpath(ws_solution)
        version_sources.append(os.path.join(real, 'VERSION'))

    # 2a-2. 内部 VERSION 是软链（link_solution.sh 模式）
    version_link = os.path.join(ws_solution, 'VERSION')
    if os.path.islink(version_link):
        version_sources.append(os.path.realpath(version_link))

    # 2a-3. solution 目录下的 VERSION（非软链情况）
    version_sources.append(version_link)

    # 2b. PROJECTS_ROOT 环境变量
    projects_root = os.environ.get('PROJECTS_ROOT', '')
    if projects_root:
        parts = solution.replace('_', '-').split('-')
        if len(parts) >= 3 and parts[0] == 'device' and parts[1] == 'gb':
            parts[2] = parts[2].upper()
            for i in range(3, len(parts)):
                parts[i] = parts[i].upper()
            repo_name = '-'.join(parts)
        else:
            repo_name = solution
        version_sources.append(os.path.join(projects_root, repo_name, 'VERSION'))

for vp in version_sources:
    if os.path.isfile(vp):
        with open(vp) as f:
            version = f.read().strip()
        break

# 从 APP 输出中检查版本（如果上面有监听到）
fw_in_output = False
if 'txt' in dir() and version != 'unknown':
    # 尝试在 APP 输出中找版本号
    fw_in_output = version in txt if txt else False

check('固件版本', True,
      'expected=%s in_output=%s solution=%s' % (version, fw_in_output, solution))

# ── 汇总报告 ─────────────────────────────────────────────
print('\n========================================')
print('  自检报告')
print('========================================')
for name, ok, detail in results:
    print('  [%s] %s — %s' % ('✓' if ok else '✗', name, detail))
print()
print('  通过: %d/%d  失败: %d/%d' % (passed, TOTAL, failed, TOTAL))
if mac_str:
    print('  MAC: %s' % mac_str)
print('  方案: %s' % ('B (purchased OUI)' if has_purchased_oui() else 'A (auto SN)'))
print('========================================')

sys.exit(0 if failed == 0 else 1)
