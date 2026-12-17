#!/usr/bin/env python3
"""
PHY6220 Flash 恢复工具

用法:
  python3 recover.py check          # 检查 flash 状态
  python3 recover.py bomtb          # 恢复 bomtb 分区
  python3 recover.py boot [binfile] # 恢复 boot 分区（默认用 firmware/hello_world.bin）
  python3 recover.py all            # 恢复 bomtb + boot
  python3 recover.py erase          # 擦除 boot 扇区（危险！仅用于完全重置）

断电恢复说明:
  1. 如果烧录中途断电，flash 可能处于半写入状态
  2. 先运行 'check' 查看 bomtb 和 boot 是否完好
  3. 如果 bomtb 损坏 → 运行 'bomtb' 恢复
  4. 如果 boot 损坏 → 运行 'boot' 恢复
  5. 如果两者都损坏 → 运行 'all' 全部恢复
"""
import serial
import time
import sys
import os
import io
import struct
from fcds_guard import check_erase_safe

# 路径配置
from config import SERIAL_PORT as PORT
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(os.path.dirname(SCRIPT_DIR))  # phy6220-dev/
YOC_WORKSPACE = os.environ.get('YOC_WORKSPACE', os.path.expanduser('~/yoc_workspace'))
BOMTB_SRC = os.path.join(YOC_WORKSPACE, 'boards', 'phy6220_evb', 'bootimgs', 'bomtb')
BOOT_DEFAULT = os.path.join(PROJECT_DIR, 'firmware', 'hello_world.bin')

# Flash 地址
BOMTB_FLASH = 0x2000
BOOT_FLASH = 0x9000
PHY_FLASH_ADDR = 0x11000000

# 预期值
BOMTB_WORD0 = 0x00000001
BOMTB_WORD2 = 0x1FFF2000


def _is_sram_vector(val):
    """boot 首字应是 SRAM(0x1FFFxxxx) 内的向量地址；不同固件具体值不同。"""
    return val is not None and (val & 0xFFFF0000) == 0x1FFF0000


def connect():
    """连接芯片（下载模式）"""
    sys.path.insert(0, SCRIPT_DIR)
    from phy6220_flash import phyflasher

    phy = phyflasher(PORT, tm=True)
    if not phy.Connect(115200):
        print("错误: 无法连接芯片！")
        print("检查:")
        print("  1. USB-TTL 是否已连接")
        print("  2. 接线：DTR→RST，RTS→TM（TM 可接 GND 跑 APP）")
        print("  3. TX/RX 是否交叉接（TX→RX, RX→TX）")
        sys.exit(1)

    phy.flash_size = 0x80000
    phy.patch_addr_flash = 0
    if not phy.ExpFlashSize():
        print("错误: 无法扩展 Flash 窗口")
        phy._port.close()
        sys.exit(1)

    return phy


def check_flash(phy):
    """检查 flash 关键分区"""
    results = {}

    print("\n=== Flash 分区检查 ===")
    print(f"{'分区':<12} {'地址':<12} {'实际值':<12} {'预期/判定':<14} {'状态'}")
    print("-" * 64)

    # bomtb 有固定校验字；FCDS 允许为空；boot 首字是 SRAM 向量地址（随固件不同）
    checks = [
        ("bomtb[0]", 0x11002000, BOMTB_WORD0, "bomtb"),
        ("bomtb[2]", 0x11002008, BOMTB_WORD2, "bomtb"),
        ("FCDS",     0x11004000, None,        "fcds"),
        ("boot[0]",  0x11009000, None,        "boot"),
        ("boot[1]",  0x11009004, None,        "boot"),
    ]

    all_ok = True
    for name, addr, expected, kind in checks:
        val = phy.read_reg(addr)
        if val is None:
            print(f"{name:<12} 0x{addr:08X}   读取失败")
            results[name] = None
            all_ok = False
            continue

        if kind == "fcds":
            status = "空（正常）" if val == 0xFFFFFFFF else f"有数据 0x{val:08X}"
            print(f"{name:<12} 0x{addr:08X}   0x{val:08X}   -              {status}")
            results[name] = val
            continue

        if kind == "boot":
            ok = _is_sram_vector(val)
            status = "✓ 正常" if ok else "✗ 损坏(非SRAM向量)"
            if not ok:
                all_ok = False
            print(f"{name:<12} 0x{addr:08X}   0x{val:08X}   0x1FFFxxxx     {status}")
            results[name] = val
            continue

        ok = val == expected
        status = "✓ 正常" if ok else "✗ 损坏"
        if not ok:
            all_ok = False
        print(f"{name:<12} 0x{addr:08X}   0x{val:08X}   0x{expected:08X}   {status}")
        results[name] = val

    print("-" * 64)
    if all_ok:
        print("结论: 所有关键分区正常")
    else:
        print("结论: 有分区损坏，需要恢复")
        if results.get("bomtb[0]") != BOMTB_WORD0:
            print("  → bomtb 损坏，运行: python3 recover.py bomtb")
        if not _is_sram_vector(results.get("boot[0]")):
            print("  → boot 损坏，运行: python3 recover.py boot")

    return all_ok, results


def write_data(phy, flash_offset, data, name):
    """写入数据到指定 flash 偏移"""
    # 擦除扇区 — 先检查是否涉及 FCDS
    if not check_erase_safe(flash_offset):
        return False
    print(f"擦除 {name} 扇区 0x{flash_offset:X}...")
    phy.cmd_era4k(flash_offset)
    time.sleep(0.5)

    # 写入
    print(f"写入 {len(data)} bytes 到 0x{flash_offset:X}...")
    stream = io.BytesIO(data)
    ret = phy.WriteBlockFlash(stream, flash_offset, len(data))
    if not ret:
        print(f"错误: 写入 {name} 失败！")
        return False
    print(f"写入成功!")

    # 验证第一字
    addr = PHY_FLASH_ADDR + flash_offset
    val = phy.read_reg(addr)
    print(f"验证 0x{flash_offset:X}: 0x{val:08X}")
    return True


def recover_bomtb(phy):
    """恢复 bomtb 分区"""
    if not os.path.exists(BOMTB_SRC):
        print(f"错误: bomtb 源文件不存在: {BOMTB_SRC}")
        print("请确保 YoC 工作空间已初始化:")
        print("  cd ~/yoc_workspace && yoc install phy6220_evb")
        return False

    with open(BOMTB_SRC, 'rb') as f:
        data = f.read()
    print(f"\n=== 恢复 bomtb ===")
    print(f"源文件: {BOMTB_SRC} ({len(data)} bytes)")

    if not write_data(phy, BOMTB_FLASH, data, "bomtb"):
        return False

    # 验证
    val0 = phy.read_reg(PHY_FLASH_ADDR + BOMTB_FLASH)
    val2 = phy.read_reg(PHY_FLASH_ADDR + BOMTB_FLASH + 0x08)
    ok = (val0 == BOMTB_WORD0 and val2 == BOMTB_WORD2)
    print(f"bomtb[0]: 0x{val0:08X} ({'✓' if val0 == BOMTB_WORD0 else '✗'})")
    print(f"bomtb[2]: 0x{val2:08X} ({'✓' if val2 == BOMTB_WORD2 else '✗'})")
    return ok


def recover_boot(phy, binfile):
    """恢复 boot 分区"""
    if not os.path.exists(binfile):
        print(f"错误: boot 固件不存在: {binfile}")
        return False

    with open(binfile, 'rb') as f:
        data = f.read()
    print(f"\n=== 恢复 boot ===")
    print(f"固件: {binfile} ({len(data)} bytes)")

    if not write_data(phy, BOOT_FLASH, data, "boot"):
        return False

    # 验证（boot 首字应是 SRAM 向量地址，官方 boot / hello_world 各不相同）
    val = phy.read_reg(PHY_FLASH_ADDR + BOOT_FLASH)
    ok = _is_sram_vector(val)
    print(f"boot[0]: 0x{val:08X} ({'✓' if ok else '✗'})")
    return ok


def reconnect(phy):
    """测试启动后重新进入下载模式（DTR→RST，RTS→TM）"""
    phy._port.rts = False  # TM=VDD → 下载模式
    phy._port.dtr = True   # RST=LOW → 复位
    time.sleep(0.1)
    phy._port.dtr = False  # RST=HIGH → 释放，ROM 采到 TM 高进下载
    time.sleep(0.5)
    phy._port.read(2048)   # 清空缓冲
    phy._port.timeout = 0.2


def test_output(phy):
    """测试正常启动输出（DTR→RST，RTS→TM）"""
    print("\n=== 测试正常启动 ===")
    phy._port.rts = True   # TM=GND → 正常启动 APP
    phy._port.dtr = True   # RST=LOW → 复位
    time.sleep(0.1)
    phy._port.dtr = False  # RST=HIGH → 释放启动
    time.sleep(3.0)

    phy._port.baudrate = 115200
    phy._port.timeout = 3.0
    data = phy._port.read(4096)
    if data:
        text = ''.join(chr(b) for b in data if 32 <= b < 127)
        print(f"输出 ({len(data)} bytes): '{text[:60]}'")
        return True
    else:
        print("无输出（可能固件未正确运行）")
        return False


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1].lower()

    if cmd == 'check':
        phy = connect()
        ok, _ = check_flash(phy)
        phy._port.close()

    elif cmd == 'bomtb':
        phy = connect()
        # 先检查当前状态
        check_flash(phy)
        # 恢复
        if recover_bomtb(phy):
            print("\nbomtb 恢复成功!")
        else:
            print("\nbomtb 恢复失败!")
            sys.exit(1)
        # 再检查
        check_flash(phy)
        phy._port.close()

    elif cmd == 'boot':
        binfile = sys.argv[2] if len(sys.argv) > 2 else BOOT_DEFAULT
        phy = connect()
        check_flash(phy)
        if recover_boot(phy, binfile):
            print("\nboot 恢复成功!")
            test_output(phy)
            reconnect(phy)
        else:
            print("\nboot 恢复失败!")
            sys.exit(1)
        check_flash(phy)
        phy._port.close()

    elif cmd == 'all':
        binfile = sys.argv[2] if len(sys.argv) > 2 else BOOT_DEFAULT
        phy = connect()
        print("=== 完整恢复（bomtb + boot）===")
        check_flash(phy)

        ok1 = recover_bomtb(phy)
        ok2 = recover_boot(phy, binfile)

        if ok1 and ok2:
            print("\n=== 全部恢复成功! ===")
            test_output(phy)
            reconnect(phy)
        else:
            print("\n=== 恢复不完整，请检查上面的错误 ===")
            sys.exit(1)

        check_flash(phy)
        phy._port.close()

    elif cmd == 'erase':
        phy = connect()
        print("⚠️  即将擦除 boot 扇区 0x9000（固件将无法启动）")
        if not check_erase_safe(BOOT_FLASH):
            phy._port.close()
            sys.exit(1)
        phy.cmd_era4k(BOOT_FLASH)
        time.sleep(0.5)
        print("已擦除。运行 'python3 recover.py boot' 恢复固件。")
        check_flash(phy)
        phy._port.close()

    else:
        print(f"未知命令: {cmd}")
        print(__doc__)
        sys.exit(1)


if __name__ == '__main__':
    main()
