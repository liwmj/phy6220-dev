#!/usr/bin/env python3
"""
Patch yoctools for macOS compatibility.

问题：yoctools 的 builder.py 使用 ARFLAGS='-rc'（让 macOS ranlib 创建符号表），
但 macOS ranlib 会破坏 CSKY 的 .a 归档文件（变成空文件）。

修复：
  1. ARFLAGS 从 '-rc' 改为 '-rcs'（让 CSKY ar 自己创建符号表）
  2. RANLIB 设为 ''（禁用 macOS ranlib）

这个脚本不修改 yoctools 源码仓库，只 patch 已安装的 pip 包。
每次 pip install/reinstall yoctools 后需要重新运行此脚本。
"""
import os
import sys
import site
import fileinput
import re

def find_builder_py():
    """查找已安装的 yoctools/builder.py"""
    # 搜索所有 site-packages 路径
    for path in site.getsitepackages() + [site.getusersitepackages()]:
        builder = os.path.join(path, 'yoctools', 'builder.py')
        if os.path.exists(builder):
            return builder
    return None


def patch_file(filepath):
    """应用 patch"""
    with open(filepath, 'r') as f:
        content = f.read()

    original = content
    changes = []

    # 1. ARFLAGS: '-rc' → '-rcs'
    if "ARFLAGS='-rc'," in content:
        content = content.replace("ARFLAGS='-rc',", "ARFLAGS='-rcs',")
        changes.append("ARFLAGS: '-rc' → '-rcs' (让 CSKY ar 自己创建符号表)")

    # 2. 添加 RANLIB='' （如果不存在）
    if "RANLIB" not in content:
        # 在 ARFLAGS 行后添加 RANLIB
        content = content.replace(
            "ARFLAGS='-rcs',",
            "ARFLAGS='-rcs',\n        RANLIB='',"
        )
        changes.append("RANLIB: 添加 '' (禁用 macOS ranlib)")
    elif "RANLIB=''," in content:
        changes.append("RANLIB: 已是 '' (无需修改)")
    elif "RANLIB" in content:
        # 替换现有 RANLIB 值
        content = re.sub(r"RANLIB='[^']*',", "RANLIB='',", content)
        changes.append("RANLIB: 设为 '' (禁用 macOS ranlib)")

    if content == original:
        print("✓ builder.py 已是最新 patch 状态，无需修改")
        return True

    # 备份原文件
    backup = filepath + '.orig'
    if not os.path.exists(backup):
        import shutil
        shutil.copy2(filepath, backup)
        print(f"备份原文件: {backup}")

    # 写入修改
    with open(filepath, 'w') as f:
        f.write(content)

    print(f"✓ Patched: {filepath}")
    for change in changes:
        print(f"  {change}")
    return True


def main():
    print("=== Patch yoctools for macOS ===")

    builder = find_builder_py()
    if not builder:
        print("✗ 未找到 yoctools/builder.py")
        print("  请先安装 yoctools: pip install yoctools==2.1.11")
        sys.exit(1)

    print(f"找到: {builder}")
    if patch_file(builder):
        print("\n✓ Patch 完成")
        print("注意: 每次 pip install/reinstall yoctools 后需重新运行此脚本")
    else:
        print("\n✗ Patch 失败")
        sys.exit(1)


if __name__ == '__main__':
    main()
