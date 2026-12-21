#!/usr/bin/env python3
"""MAC 地址分配管理器

逻辑：
  1. 如果存在 oui.txt（购买了 IEEE OUI）→ 方案 B：从指定范围递增分配
  2. 如果不存在 oui.txt               → 方案 A：从 SN 派生（自生成）

已分配地址记录在 mac_registry.csv，防止重复分配。

注册表和 OUI 文件按产品仓库隔离：
  - 优先用 MAC_REGISTRY_DIR 环境变量指定的目录
  - 其次用 SOLUTION 对应的设备仓库 firmware/ 目录
  - 最后回退到脚本所在目录（兼容旧用法）

用法:
  python3 mac_manager.py allocate --sn BG03H6FY        # 方案 A：从 SN 派生并登记
  python3 mac_manager.py allocate --board-no 0001       # 方案 B：递增分配并登记
  python3 mac_manager.py lookup --sn BG03H6FY           # 查询已登记的 MAC
  python3 mac_manager.py list                           # 列出所有已登记
  python3 mac_manager.py check --mac C8A001D9A596       # 检查 MAC 是否已登记
  python3 mac_manager.py set-oui ACDE48                 # 设置购买的 OUI 前缀（切换方案 B）
  python3 mac_manager.py show-oui                       # 查看当前 OUI 配置
"""
import sys, os, hashlib, csv

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 方案 A 的默认前缀（SDK 自带，locally administered）
AUTO_OUI = [0xC8, 0xA0, 0x01]

# 方案 B 的起始地址后缀（3 字节，递增）
B_START_SUFFIX = 0x000001

# ── 日志工具 ──────────────────────────────────────────────
def _log(tag, msg, **kwargs):
    """结构化日志：[mac_manager][tag] msg key=val key=val"""
    fields = ''.join(' %s=%s' % (k, v) for k, v in kwargs.items())
    print('[mac_manager][%s] %s%s' % (tag, msg, fields))
    sys.stdout.flush()


def _resolve_data_dir():
    """定位 mac_registry.csv 和 oui.txt 的目录。

    优先级：
      1. MAC_REGISTRY_DIR 环境变量（产线脚本可显式指定）
      2. SOLUTION 对应的设备仓库 firmware/ 目录（通过 yoc_workspace 软链解析）
      3. PROJECTS_ROOT 环境变量 + SOLUTION 名拼接
      4. 脚本所在目录（兼容旧用法）

    作为开源工具，不硬编码任何项目路径，全部通过环境变量配置。
    """
    # 1. 环境变量直接指定
    env_dir = os.environ.get('MAC_REGISTRY_DIR', '')
    if env_dir and os.path.isdir(env_dir):
        _log('path', 'MAC_REGISTRY_DIR 命中', dir=env_dir)
        return env_dir
    if env_dir:
        _log('path', 'MAC_REGISTRY_DIR 已设但目录不存在', dir=env_dir)

    # 2. SOLUTION → yoc_workspace 软链解析回真实仓库
    solution = os.environ.get('SOLUTION', '')
    if solution:
        candidates = []

        # 2a. yoc_workspace 解析（不依赖任何硬编码路径）
        #     solution 目录可能是软链（直接软链到仓库），
        #     也可能是真实目录+内部条目软链（link_solution.sh 创建）。
        #     两种情况都要处理：先试目录本身，再试内部 VERSION 软链。
        ws = os.environ.get('YOC_WORKSPACE', os.path.expanduser('~/yoc_workspace'))
        ws_solution = os.path.join(ws, 'solutions', solution)

        # 2a-1. solution 目录本身是软链
        if os.path.islink(ws_solution):
            real = os.path.realpath(ws_solution)
            _log('path', 'solution 目录是软链', link=ws_solution, real=real)
            candidates.append(os.path.join(real, 'firmware'))

        # 2a-2. solution 是真实目录，但内部 VERSION 是软链（link_solution.sh 模式）
        version_link = os.path.join(ws_solution, 'VERSION')
        if os.path.islink(version_link):
            real = os.path.realpath(version_link)
            real_repo = os.path.dirname(real)
            _log('path', 'VERSION 软链解析', link=version_link, real_repo=real_repo)
            candidates.append(os.path.join(real_repo, 'firmware'))

        # 2b. PROJECTS_ROOT 环境变量 + 仓库名
        projects_root = os.environ.get('PROJECTS_ROOT', '')
        if projects_root:
            # device_gb_t7_70x00 → device-gb-T7-70X00
            parts = solution.replace('_', '-').split('-')
            if len(parts) >= 3 and parts[0] == 'device' and parts[1] == 'gb':
                parts[2] = parts[2].upper()
                for i in range(3, len(parts)):
                    parts[i] = parts[i].upper()
                repo_name = '-'.join(parts)
            else:
                repo_name = solution
            candidates.append(os.path.join(projects_root, repo_name, 'firmware'))
            candidates.append(os.path.join(projects_root, repo_name))
            _log('path', 'PROJECTS_ROOT 候选', root=projects_root, repo=repo_name)

        for c in candidates:
            if os.path.isdir(c):
                _log('path', '命中候选目录', dir=c)
                return c
        _log('path', '所有候选均未命中，回退脚本目录', tried=candidates)

    # 3. 回退到脚本目录
    _log('path', '回退到脚本目录', dir=SCRIPT_DIR)
    return SCRIPT_DIR


DATA_DIR = _resolve_data_dir()
REGISTRY_FILE = os.path.join(DATA_DIR, 'mac_registry.csv')
OUI_FILE = os.path.join(DATA_DIR, 'oui.txt')


def has_purchased_oui():
    """是否已购买 OUI（存在 oui.txt）"""
    return os.path.isfile(OUI_FILE)


def get_oui():
    """返回 OUI 前 3 字节列表"""
    if has_purchased_oui():
        with open(OUI_FILE) as f:
            oui_str = f.read().strip().replace(':', '').replace(' ', '')
        if len(oui_str) != 6:
            _log('oui', 'oui.txt 格式错误', content=oui_str, expected='6 hex chars')
            sys.exit(1)
        oui = [int(oui_str[i:i+2], 16) for i in range(0, 6, 2)]
        _log('oui', '读取 OUI', oui=mac_to_str(oui + [0, 0, 0])[:8], source='oui.txt')
        return oui
    _log('oui', '使用默认 OUI', oui=mac_to_str(AUTO_OUI + [0, 0, 0])[:8], source='auto')
    return AUTO_OUI


def derive_mac_from_sn(sn):
    """方案 A：从 SN 派生 MAC"""
    h = hashlib.md5(sn.encode()).digest()
    oui = get_oui()
    mac = oui + [h[0], h[1], h[2]]
    _log('derive', 'SN → MAC', sn=sn, md5=h.hex()[:8],
         mac=mac_to_str(mac), method='MD5[:3]')
    return mac


def load_registry():
    """加载已分配 MAC 注册表"""
    entries = []
    if os.path.isfile(REGISTRY_FILE):
        try:
            with open(REGISTRY_FILE, encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    entries.append(row)
            _log('registry', '加载注册表', file=REGISTRY_FILE, records=len(entries))
        except Exception as e:
            _log('registry', '注册表读取失败', file=REGISTRY_FILE, error=str(e))
    else:
        _log('registry', '注册表不存在（首次使用）', file=REGISTRY_FILE)
    return entries


def save_registry(entries):
    """保存注册表"""
    try:
        with open(REGISTRY_FILE, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=['mac', 'sn', 'board_no', 'scheme', 'date'])
            writer.writeheader()
            writer.writerows(entries)
        _log('registry', '注册表已保存', file=REGISTRY_FILE, records=len(entries))
    except Exception as e:
        _log('registry', '注册表保存失败', file=REGISTRY_FILE, error=str(e))
        raise


def mac_to_str(mac):
    return ':'.join('%02X' % b for b in mac)


def mac_to_hex(mac):
    return '%02X%02X%02X%02X%02X%02X' % tuple(mac)


def find_mac(entries, mac_str):
    """查找 MAC 是否已登记"""
    mac_upper = mac_str.upper().replace(':', '')
    for e in entries:
        if e['mac'].upper().replace(':', '') == mac_upper:
            return e
    return None


def find_by_sn(entries, sn):
    """通过 SN 查找"""
    for e in entries:
        if e['sn'] == sn:
            return e
    return None


def find_by_board_no(entries, board_no):
    """通过板号查找"""
    for e in entries:
        if e['board_no'] == board_no:
            return e
    return None


def next_mac_b(entries):
    """方案 B：获取下一个可用 MAC（递增）"""
    oui = get_oui()
    used_suffixes = set()
    for e in entries:
        mac_hex = e['mac'].upper().replace(':', '')
        suffix = int(mac_hex[6:], 16)
        used_suffixes.add(suffix)

    suffix = B_START_SUFFIX
    while suffix in used_suffixes:
        suffix += 1

    mac = oui + [(suffix >> 16) & 0xFF, (suffix >> 8) & 0xFF, suffix & 0xFF]
    _log('derive', '递增分配 MAC', mac=mac_to_str(mac),
         suffix='0x%06X' % suffix, used=len(used_suffixes), method='incremental')
    return mac


def cmd_allocate(args):
    entries = load_registry()
    from datetime import datetime
    now = datetime.now().strftime('%Y-%m-%d %H:%M')

    if has_purchased_oui():
        # 方案 B：递增分配
        sn = args.get('sn', '')
        board_no = args.get('board_no', '')
        if not board_no:
            # 自动生成板号（在已有最大编号 +1）
            max_no = 0
            for e in entries:
                try:
                    max_no = max(max_no, int(e['board_no']))
                except (ValueError, TypeError):
                    pass
            board_no = '%04d' % (max_no + 1)

        existing = find_by_board_no(entries, board_no)
        if existing:
            _log('allocate', '板号已分配', board_no=board_no, mac=existing['mac'])
            print('板号 %s 已分配: %s' % (board_no, existing['mac']))
            return

        # 如果传了 SN，先检查 SN 是否已分配
        if sn:
            sn_existing = find_by_sn(entries, sn)
            if sn_existing:
                _log('allocate', 'SN 已分配', sn=sn, mac=sn_existing['mac'])
                print('SN %s 已分配: %s' % (sn, sn_existing['mac']))
                return

        mac = next_mac_b(entries)
        mac_str = mac_to_str(mac)
        entry = {'mac': mac_str, 'sn': sn, 'board_no': board_no,
                 'scheme': 'B', 'date': now}
        entries.append(entry)
        save_registry(entries)
        _log('allocate', '方案 B 分配完成', mac=mac_str, board_no=board_no, sn=sn)
        print('方案 B (OUI) 分配:')
        if sn:
            print('  sn=%s' % sn)
        print('  board_no=%s' % board_no)
        print('  mac=%s' % mac_str)
        print('  scheme=B')
        print('  写入命令: python3 write_fcds.py %s --yes' % mac_str)
    else:
        # 方案 A：SN 派生
        sn = args.get('sn', '')
        if not sn:
            _log('allocate', '方案 A 缺少 --sn 参数')
            print('!! 方案 A 需要 --sn 参数')
            sys.exit(1)

        existing = find_by_sn(entries, sn)
        if existing:
            _log('allocate', 'SN 已分配', sn=sn, mac=existing['mac'])
            print('SN %s 已分配: %s' % (sn, existing['mac']))
            return

        mac = derive_mac_from_sn(sn)
        mac_str = mac_to_str(mac)
        entry = {'mac': mac_str, 'sn': sn, 'board_no': '',
                 'scheme': 'A', 'date': now}
        entries.append(entry)
        save_registry(entries)
        _log('allocate', '方案 A 分配完成', mac=mac_str, sn=sn)
        print('方案 A (SN 派生) 分配:')
        print('  sn=%s' % sn)
        print('  mac=%s' % mac_str)
        print('  scheme=A')
        print('  (flash_new_prim.py 会自动写入，无需手动 write_fcds)')


def cmd_lookup(args):
    entries = load_registry()
    if 'sn' in args and args['sn']:
        e = find_by_sn(entries, args['sn'])
    elif 'board_no' in args and args['board_no']:
        e = find_by_board_no(entries, args['board_no'])
    else:
        print('!! 需要 --sn 或 --board_no')
        sys.exit(1)

    if e:
        print('mac=%s sn=%s board_no=%s scheme=%s date=%s'
              % (e['mac'], e['sn'], e['board_no'], e['scheme'], e['date']))
    else:
        print('未找到')
        sys.exit(1)


def cmd_list(args):
    entries = load_registry()
    if not entries:
        print('注册表为空')
        return
    print('%-20s %-20s %-10s %-6s %-4s %s'
          % ('MAC', 'SN', 'BoardNo', 'Scheme', '', 'Date'))
    print('-' * 80)
    for e in entries:
        print('%-20s %-20s %-10s %-6s %-4s %s'
              % (e['mac'], e['sn'], e['board_no'], e['scheme'], '', e['date']))
    print('\n共 %d 条记录' % len(entries))


def cmd_check(args):
    entries = load_registry()
    mac_str = args.get('mac', '')
    e = find_mac(entries, mac_str)
    if e:
        print('已登记: mac=%s sn=%s board_no=%s scheme=%s date=%s'
              % (e['mac'], e['sn'], e['board_no'], e['scheme'], e['date']))
    else:
        print('未登记: %s' % mac_str)
        sys.exit(1)


def cmd_set_oui(args):
    oui_str = args.get('oui', '').replace(':', '').replace(' ', '')
    if len(oui_str) != 6:
        print('!! OUI 必须是 6 位十六进制（如 ACDE48）')
        sys.exit(1)
    try:
        oui_bytes = [int(oui_str[i:i+2], 16) for i in range(0, 6, 2)]
    except ValueError:
        print('!! OUI 包含非法十六进制字符')
        sys.exit(1)
    with open(OUI_FILE, 'w') as f:
        f.write(oui_str.upper())
    _log('set-oui', 'OUI 已写入', file=OUI_FILE, oui=oui_str.upper())
    print('OUI 已设置: %s' % mac_to_str(oui_bytes + [0, 0, 0])[:8])
    print('方案已切换为 B（购买 OUI）')
    print('后续 allocate 将使用此 OUI 前缀递增分配')


def cmd_show_oui(args):
    print('数据目录: %s' % DATA_DIR)
    print('  registry: %s' % REGISTRY_FILE)
    print('  oui_file: %s' % OUI_FILE)
    print()
    if has_purchased_oui():
        oui = get_oui()
        print('OUI: %s (方案 B，已购买)' % mac_to_str(oui + [0, 0, 0])[:8])
    else:
        print('OUI: %s (方案 A，自生成，未购买)' % mac_to_str(AUTO_OUI + [0, 0, 0])[:8])
        print('如已购买 OUI，执行: python3 mac_manager.py set-oui ACDE48')


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]
    args = {}
    i = 2
    while i < len(sys.argv):
        if sys.argv[i].startswith('--'):
            key = sys.argv[i][2:].replace('-', '_')  # --board-no → board_no
            val = sys.argv[i + 1] if i + 1 < len(sys.argv) else ''
            args[key] = val
            i += 2
        else:
            args['_positional'] = sys.argv[i]
            i += 1

    if cmd == 'allocate':
        cmd_allocate(args)
    elif cmd == 'lookup':
        cmd_lookup(args)
    elif cmd == 'list':
        cmd_list(args)
    elif cmd == 'check':
        cmd_check(args)
    elif cmd == 'set-oui':
        cmd_set_oui(args)
    elif cmd == 'show-oui':
        cmd_show_oui(args)
    else:
        print('未知命令: %s' % cmd)
        print(__doc__)
        sys.exit(1)


if __name__ == '__main__':
    main()
