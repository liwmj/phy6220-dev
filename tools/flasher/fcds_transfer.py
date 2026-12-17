#!/usr/bin/env python3
"""
FCDS 分区备份与恢复工具

用法:
  python3 fcds_transfer.py backup [文件路径]    # 从当前板子读出 FCDS，保存到文件
  python3 fcds_transfer.py restore [文件路径]   # 从文件恢复 FCDS 到当前板子
  python3 fcds_transfer.py check                # 检查当前板子 FCDS 状态

典型场景:
  1. 有一块好板子（FCDS 完好），一块坏板子（FCDS 被擦）
  2. 在好板子上: python3 fcds_transfer.py backup fcds_good.bin
  3. 换到坏板子上: python3 fcds_transfer.py restore fcds_good.bin

注意:
  - FCDS 包含芯片特定数据（MAC、射频校准、时钟微调）
  - 从另一块板子拷贝的 FCDS 会导致 MAC 重复、射频参数不精确匹配
  - 仅作为临时调试方案，正式产品请用 PhyPlusKit（Windows）重新校准
"""
import serial
import time
import sys
import os
import io

from config import SERIAL_PORT as PORT
FCDS_FLASH_OFFSET = 0x4000
FCDS_MEM_ADDR = 0x11004000
FCDS_SIZE = 0x1000  # 4KB

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BACKUP = os.path.join(SCRIPT_DIR, '..', '..', 'firmware', 'fcds_backup.bin')


def connect():
    """连接芯片（下载模式）"""
    sys.path.insert(0, SCRIPT_DIR)
    from phy6220_flash import phyflasher

    phy = phyflasher(PORT, tm=True)
    if not phy.Connect(115200):
        print("错误: 无法连接芯片！")
        print("检查:")
        print("  1. USB-TTL 是否已连接")
        print("  2. TM 引脚是否接 DTR 或 GND（下载模式）")
        print("  3. RTS 是否接 RST")
        sys.exit(1)

    phy.flash_size = 0x80000
    phy.patch_addr_flash = 0
    if not phy.ExpFlashSize():
        print("错误: 无法扩展 Flash 窗口")
        phy._port.close()
        sys.exit(1)

    return phy


def backup_fcds(outfile):
    """从当前板子读出 FCDS 数据，保存到文件"""
    phy = connect()

    print(f"=== 备份 FCDS ===")
    print(f"读取 Flash 0x{FCDS_FLASH_OFFSET:X}-0x{FCDS_FLASH_OFFSET + FCDS_SIZE:X} (4KB)...")

    data = phy.ReadBusTobArray(FCDS_MEM_ADDR, FCDS_SIZE)
    if data is None:
        print("错误: 读取 FCDS 失败！")
        phy._port.close()
        sys.exit(1)

    # 统计非 0xFF 的字节
    non_ff = sum(1 for b in data if b != 0xFF)
    print(f"读取成功: {len(data)} bytes, 其中 {non_ff} bytes 非空")

    if non_ff == 0:
        print("⚠️  FCDS 全部为 0xFF — 这块板子的 FCDS 已经是空的！")
        print("    备份出来没有意义，应该找一块 FCDS 完好的板子。")
        phy._port.close()
        sys.exit(1)

    # 打印前 32 字节摘要
    print(f"\n前 32 字节:")
    for i in range(0, 32, 4):
        word = int.from_bytes(data[i:i+4], 'little')
        print(f"  0x{FCDS_FLASH_OFFSET + i:04X}: 0x{word:08X}")

    # 保存
    with open(outfile, 'wb') as f:
        f.write(data)
    print(f"\n已保存到: {outfile}")

    phy._port.close()


def restore_fcds(infile):
    """从文件恢复 FCDS 数据到当前板子"""
    if not os.path.exists(infile):
        print(f"错误: 文件不存在: {infile}")
        sys.exit(1)

    with open(infile, 'rb') as f:
        data = f.read()

    if len(data) != FCDS_SIZE:
        print(f"错误: 文件大小 {len(data)} bytes，预期 {FCDS_SIZE} bytes (0x{FCDS_SIZE:X})")
        sys.exit(1)

    non_ff = sum(1 for b in data if b != 0xFF)
    if non_ff == 0:
        print("错误: 文件内容全为 0xFF，没有有效数据！")
        sys.exit(1)

    phy = connect()

    # 先检查当前 FCDS 状态
    current = phy.ReadBusTobArray(FCDS_MEM_ADDR, 4)
    current_word = int.from_bytes(current, 'little') if current else 0xFFFFFFFF
    print(f"=== 恢复 FCDS ===")
    print(f"当前 FCDS[0]: 0x{current_word:08X}")
    print(f"备份文件: {infile} ({len(data)} bytes, {non_ff} bytes 非空)")

    if current_word != 0xFFFFFFFF:
        print("⚠️  当前 FCDS 不为空，恢复将覆盖现有数据！")

    # 确认
    print(f"\n⚠️  即将擦除并写入 FCDS 分区 (0x{FCDS_FLASH_OFFSET:X}-0x{FCDS_FLASH_OFFSET + FCDS_SIZE:X})")
    print(f"    此操作会修改出厂校准数据区域。")
    confirm = input("确认继续？(输入 yes): ")
    if confirm.strip().lower() != 'yes':
        print("已取消。")
        phy._port.close()
        sys.exit(0)

    # 擦除 FCDS 扇区（此处是唯一允许擦除 FCDS 的场景，故不调用 check_erase_safe）
    print(f"\n擦除 FCDS 扇区 0x{FCDS_FLASH_OFFSET:X}...")
    phy.cmd_era4k(FCDS_FLASH_OFFSET)
    time.sleep(0.5)

    # 写入
    print(f"写入 {len(data)} bytes 到 0x{FCDS_FLASH_OFFSET:X}...")
    stream = io.BytesIO(data)
    ret = phy.WriteBlockFlash(stream, FCDS_FLASH_OFFSET, len(data))
    if not ret:
        print("错误: 写入 FCDS 失败！")
        phy._port.close()
        sys.exit(1)
    print("写入成功!")

    # 验证
    verify = phy.ReadBusTobArray(FCDS_MEM_ADDR, len(data))
    if verify is None:
        print("错误: 验证读取失败！")
        phy._port.close()
        sys.exit(1)

    mismatches = sum(1 for i in range(len(data)) if data[i] != verify[i])
    if mismatches == 0:
        print(f"验证通过: {len(data)} bytes 完全匹配 ✓")
    else:
        print(f"验证失败: {mismatches} bytes 不匹配 ✗")

    # 打印恢复后的前 32 字节
    print(f"\n恢复后前 32 字节:")
    for i in range(0, 32, 4):
        word = int.from_bytes(verify[i:i+4], 'little')
        print(f"  0x{FCDS_FLASH_OFFSET + i:04X}: 0x{word:08X}")

    phy._port.close()


def check_fcds():
    """检查当前板子 FCDS 状态"""
    phy = connect()

    print(f"=== FCDS 状态检查 ===")
    print(f"地址: 0x{FCDS_FLASH_OFFSET:X}-0x{FCDS_FLASH_OFFSET + FCDS_SIZE:X} (4KB)")

    data = phy.ReadBusTobArray(FCDS_MEM_ADDR, FCDS_SIZE)
    if data is None:
        print("错误: 读取 FCDS 失败！")
        phy._port.close()
        sys.exit(1)

    non_ff = sum(1 for b in data if b != 0xFF)
    print(f"非空字节数: {non_ff} / {len(data)}")

    if non_ff == 0:
        print("状态: ✗ FCDS 为空（已被擦除）")
        print("    BLE 将无法正常工作。")
        print("    恢复方法:")
        print("      1. 从另一块好板子备份: python3 fcds_transfer.py backup fcds_good.bin")
        print("      2. 写回本板子:         python3 fcds_transfer.py restore fcds_good.bin")
        print("      3. 正式恢复: 用 Windows PhyPlusKit 重新校准")
    else:
        print("状态: ✓ FCDS 有数据")
        print(f"\n前 64 字节:")
        for i in range(0, 64, 4):
            word = int.from_bytes(data[i:i+4], 'little')
            print(f"  0x{FCDS_FLASH_OFFSET + i:04X}: 0x{word:08X}")

    phy._port.close()


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1].lower()

    if cmd == 'backup':
        outfile = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_BACKUP
        backup_fcds(outfile)

    elif cmd == 'restore':
        if len(sys.argv) < 3:
            print("错误: 请指定备份文件路径")
            print("用法: python3 fcds_transfer.py restore <文件路径>")
            sys.exit(1)
        restore_fcds(sys.argv[2])

    elif cmd == 'check':
        check_fcds()

    else:
        print(f"未知命令: {cmd}")
        print(__doc__)
        sys.exit(1)


if __name__ == '__main__':
    main()
