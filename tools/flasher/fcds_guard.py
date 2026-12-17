#!/usr/bin/env python3
"""
FCDS 保护模块

所有烧录工具 import 此模块，在擦除前自动检查是否涉及 FCDS 分区。
如果检测到对 FCDS 区域（0x4000-0x4FFF）的擦除操作，拒绝执行。

用法（在其他脚本中）:
    from fcds_guard import check_erase_safe, FCDS_START, FCDS_END
    
    # 擦除前检查
    if not check_erase_safe(offset, size):
        print("拒绝：涉及 FCDS 分区！")
        sys.exit(1)
"""

# FCDS 分区定义
FCDS_START = 0x4000    # Flash 偏移
FCDS_END   = 0x5000    # 不含此地址
FCDS_SIZE  = 0x1000    # 4KB

# 其他保护分区（按需添加）
PROTECTED_RANGES = [
    (FCDS_START, FCDS_END, "FCDS（出厂校准数据）"),
    # bomtb 也很重要，但有时需要重写，不强制保护
]

# 已备份标记
BACKUP_FILE = None  # 由 backup_fcds() 设置


def check_erase_safe(offset, size=0x1000):
    """
    检查擦除范围是否涉及 FCDS 分区。
    返回 True = 安全，False = 危险。
    """
    erase_start = offset
    erase_end = offset + size
    
    for prot_start, prot_end, prot_name in PROTECTED_RANGES:
        # 检查范围是否重叠
        if erase_start < prot_end and erase_end > prot_start:
            print(f"⚠️  拒绝擦除：范围 0x{erase_start:X}-0x{erase_end:X} "
                  f"与 {prot_name}（0x{prot_start:X}-0x{prot_end:X}）重叠！")
            print(f"    此分区包含出厂校准数据，擦除后 BLE 将无法工作！")
            return False
    return True


def check_write_safe(offset, data_len):
    """
    检查写入范围是否涉及 FCDS 分区。
    允许写入 FCDS（恢复数据时），但会警告。
    """
    write_start = offset
    write_end = offset + data_len
    
    for prot_start, prot_end, prot_name in PROTECTED_RANGES:
        if write_start < prot_end and write_end > prot_start:
            print(f"⚠️  警告：即将写入 {prot_name}（0x{prot_start:X}-0x{prot_end:X}）")
            print(f"    确保你知道在做什么！错误的 FCDS 数据会导致 BLE 异常！")
            return True  # 允许但警告
    return True


# 测试
if __name__ == '__main__':
    print("=== FCDS 保护测试 ===")
    print(f"FCDS 分区: 0x{FCDS_START:X}-0x{FCDS_END:X} ({FCDS_SIZE} bytes)")
    print()
    
    tests = [
        (0x9000, 0x1000, "boot 扇区", True),   # 安全
        (0x2000, 0x1000, "bomtb 扇区", True),  # 安全
        (0x4000, 0x1000, "FCDS 扇区", False),  # 危险
        (0x3000, 0x2000, "跨 FCDS", False),    # 危险（0x3000-0x5000 跨越 FCDS）
        (0x11000, 0x1000, "prim 扇区", True),  # 安全
    ]
    
    for offset, size, name, expected_safe in tests:
        safe = check_erase_safe(offset, size)
        result = "✓ 通过" if safe == expected_safe else "✗ 失败"
        status = "安全" if safe else "已拦截"
        print(f"  {name} (0x{offset:X}, {size:#X}): {status} {result}")
