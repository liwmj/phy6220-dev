#!/usr/bin/env python3
"""读取 FCDS 分区（Flash 0x4000-0x4FFF，4KB），确认出厂校准数据是否还在。

与 `recover.py` 共用同一套进下载实现；只读，不写 flash。
退出码：0 = 有数据；1 = 全 0xFF（疑似被擦除/未校准）。
"""
import sys

from recover import connect

FCDS_FLASH = 0x4000
PHY_FLASH_ADDR = 0x11000000
WORDS = 64          # 读前 256 字节做概览


def main():
    phy = connect()
    vals = []
    for i in range(WORDS):
        vals.append(phy.read_reg(PHY_FLASH_ADDR + FCDS_FLASH + i * 4))
    phy._port.close()

    print("\n=== FCDS 分区 (Flash 0x4000-0x4FFF, 4KB) ===")
    for i in range(0, 8):
        v = vals[i]
        print("  0x%04X: %s" % (FCDS_FLASH + i * 4,
                                "读取失败" if v is None else "0x%08X" % v))

    valid = [v for v in vals if v is not None]
    non_ff = sum(1 for v in valid if v != 0xFFFFFFFF)
    print("  ----")
    print("  前 %d 字节: 非 0xFF 字 = %d/%d" % (WORDS * 4, non_ff, len(valid)))

    if not valid:
        print("  结论: 读取失败（检查接线/供电）")
        return 1
    if non_ff == 0:
        print("  结论: 全 0xFF，FCDS 疑似被擦除（未校准或已丢失）")
        return 1
    print("  结论: FCDS 有数据（正常）")
    return 0


if __name__ == '__main__':
    sys.exit(main())