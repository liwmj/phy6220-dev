#!/usr/bin/env python3
"""
FCDS 校准写入工具（macOS 原生，不需要 Windows PhyPlusKit）

用法:
  python3 write_fcds.py <MAC地址>          # 写入 FCDS（MAC + 默认 freqoff）
  python3 write_fcds.py C8A001000001
  python3 write_fcds.py C8:A0:01:00:00:01

MAC 地址:
  - 12 位十六进制，可带冒号分隔
  - 建议用 C8A001 前缀（自分配），后 6 位递增
  - 每块板子必须不同

FCDS 结构（来自 SDK dut_test.c dut_factory_data_t）:
  偏移 0x00: mac[6]      — MAC 地址（字节序重排后存储）
  偏移 0x06: reserved[2]  — 对齐填充 0xFF
  偏移 0x08: freqoff[4]   — 频率偏移校准值（0xFFFFFFFF = 用默认值）
  偏移 0x0C: 0xFF * 2584  — 未使用

字节序重排逻辑（来自 dut_hal_mac_store）:
  Flash[0] = MAC[2], Flash[1] = MAC[3], Flash[2] = MAC[4], Flash[3] = MAC[5]
  Flash[4] = MAC[0], Flash[5] = MAC[1]
"""
import sys
import os
import io
import time
import struct
import serial

from config import SERIAL_PORT as PORT
FCDS_FLASH_OFFSET = 0x4000
FCDS_MEM_ADDR = 0x11004000
FCDS_SIZE = 0x1000  # 4KB

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def connect(force=None):
    """进下载模式 + 握手，返回 (phy, port)。兼容无 RST 线的板。"""
    sys.path.insert(0, SCRIPT_DIR)
    from enter_download import connect_download

    port = serial.Serial(PORT, 115200, timeout=0.2)
    port.dtr = False
    port.rts = True
    phy = connect_download(port, force=force)
    if phy is None:
        port.close()
        sys.exit(1)
    return phy, port


def parse_mac(mac_str):
    """解析 MAC 地址字符串，返回 6 字节列表"""
    mac_str = mac_str.replace(':', '').replace('-', '').replace(' ', '')
    if len(mac_str) != 12:
        print("错误: MAC 地址必须是 12 位十六进制（如 C8A001000001）")
        sys.exit(1)
    try:
        mac = [int(mac_str[i:i+2], 16) for i in range(0, 12, 2)]
    except ValueError:
        print("错误: MAC 地址包含非法十六进制字符")
        sys.exit(1)
    return mac


def mac_to_flash(mac):
    """
    MAC 字节序重排（来自 dut_hal_mac_store 的逆逻辑）
    addr[0-5] 是 BLE 看到的 MAC
    flash[0-5] 是写入 FCDS 的字节

    flash[0] = addr[2], flash[1] = addr[3]
    flash[2] = addr[4], flash[3] = addr[5]
    flash[4] = addr[0], flash[5] = addr[1]
    """
    flash = [0] * 6
    flash[0] = mac[2]
    flash[1] = mac[3]
    flash[2] = mac[4]
    flash[3] = mac[5]
    flash[4] = mac[0]
    flash[5] = mac[1]
    return flash


def flash_to_mac(flash):
    """逆变换：FCDS 字节 → BLE MAC（来自 dut_hal_mac_get）"""
    mac = [0] * 6
    mac[0] = flash[4]
    mac[1] = flash[5]
    mac[2] = flash[0]
    mac[3] = flash[1]
    mac[4] = flash[2]
    mac[5] = flash[3]
    return mac


def build_fcds(mac):
    """构建 4KB FCDS 数据"""
    data = bytearray(b'\xFF' * FCDS_SIZE)

    # MAC（字节序重排后）
    flash_mac = mac_to_flash(mac)
    for i in range(6):
        data[i] = flash_mac[i]

    # 偏移 0x06-0x07: 对齐填充，保持 0xFF

    # 偏移 0x08-0x0B: freqoff = 0xFFFFFFFF（代码自动用默认值）
    # 已经是 0xFF，不需要改

    return bytes(data)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        print("\n选项:")
        print("  --force soft   只走软入口(无RST线时用)")
        print("  --force hard   跳过软入口,直接DTR复位")
        print("  --yes          跳过确认")
        sys.exit(1)

    # 解析参数
    mac_str = None
    force = None
    auto_yes = False
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == '--force':
            force = args[i + 1] if i + 1 < len(args) else 'soft'
            i += 2
        elif arg.startswith('--force='):
            force = arg.split('=', 1)[1]
            i += 1
        elif arg == '--yes':
            auto_yes = True
            i += 1
        else:
            mac_str = arg
            i += 1

    if not mac_str:
        print("错误: 请提供 MAC 地址")
        sys.exit(1)

    mac = parse_mac(mac_str)
    mac_str = '%02X:%02X:%02X:%02X:%02X:%02X' % tuple(mac)
    print("=== FCDS 校准写入 ===")
    print("MAC 地址: %s" % mac_str)
    print("")

    # 显示字节序重排
    flash_mac = mac_to_flash(mac)
    print("Flash 存储字节: %s" % ' '.join('%02X' % b for b in flash_mac))
    print("freqoff: 0xFFFFFFFF（默认值）")
    print("")

    # 构建 FCDS 数据
    fcds_data = build_fcds(mac)
    print("FCDS 数据: %d bytes" % len(fcds_data))
    print("前 16 字节: %s" % ' '.join('%02X' % b for b in fcds_data[:16]))
    print("")

    # 连接芯片（用 enter_download，兼容无 RST 线）
    print("=== 连接芯片（force=%s）===" % force)
    phy, port = connect(force=force)
    print("芯片连接成功!")
    print("")

    # 先读取当前 FCDS
    current = phy.ReadBusTobArray(FCDS_MEM_ADDR, FCDS_SIZE)
    if current is not None:
        non_ff = sum(1 for b in current if b != 0xFF)
        print("当前 FCDS 非空字节数: %d / %d" % (non_ff, FCDS_SIZE))
        if non_ff > 0:
            print("⚠️  FCDS 已有数据，将被覆盖!")
    print("")

    # 确认
    if not auto_yes:
        confirm = input("确认写入 FCDS? (输入 yes): ")
        if confirm.strip().lower() != 'yes':
            print("已取消")
            port.close()
            sys.exit(0)

    # 擦除 FCDS 扇区
    print("擦除 FCDS 扇区 0x4000...")
    phy.cmd_era4k(FCDS_FLASH_OFFSET)
    time.sleep(0.5)

    # 写入
    print("写入 %d bytes..." % len(fcds_data))
    stream = io.BytesIO(fcds_data)
    ret = phy.WriteBlockFlash(stream, FCDS_FLASH_OFFSET, len(fcds_data))
    if not ret:
        print("写入失败!")
        port.close()
        sys.exit(1)
    print("写入成功!")
    print("")

    # 验证
    print("=== 验证 ===")
    verify = phy.ReadBusTobArray(FCDS_MEM_ADDR, FCDS_SIZE)
    if verify is None:
        print("验证读取失败!")
        port.close()
        sys.exit(1)

    mismatches = sum(1 for i in range(len(fcds_data)) if fcds_data[i] != verify[i])
    if mismatches == 0:
        print("✓ 数据完全匹配 (%d bytes)" % len(fcds_data))
    else:
        print("✗ %d bytes 不匹配" % mismatches)

    # 显示前 16 字节
    print("")
    print("FCDS 前 16 字节:")
    for i in range(0, 16, 4):
        word = int.from_bytes(verify[i:i+4], 'little')
        print("  0x%04X: 0x%08X" % (FCDS_FLASH_OFFSET + i, word))

    # 验证 MAC 字节序
    verify_mac = flash_to_mac(list(verify[:6]))
    verify_mac_str = '%02X:%02X:%02X:%02X:%02X:%02X' % tuple(verify_mac)
    print("")
    print("读回 MAC: %s" % verify_mac_str)
    if verify_mac == mac:
        print("✓ MAC 地址正确!")
    else:
        print("✗ MAC 地址不匹配! 期望: %s" % mac_str)

    port.close()
    print("")
    print("完成! FCDS 已写入。")
    print("提示: 请断电重上电让芯片冷启动跑 APP。")


if __name__ == '__main__':
    main()
