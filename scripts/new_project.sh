#!/usr/bin/env bash
# 基于 templates/solution 在 YoC 工作区新建一个可编译的 solution
# 用法: ./new_project.sh <name>
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"
YOC_WORKSPACE="${YOC_WORKSPACE:-$HOME/yoc_workspace}"
NAME="${1:-}"

if [ -z "$NAME" ]; then
  echo "用法: $0 <name>"; exit 1
fi
DEST="$YOC_WORKSPACE/solutions/$NAME"
if [ -e "$DEST" ]; then
  echo "目标已存在: $DEST"; exit 1
fi

mkdir -p "$YOC_WORKSPACE/solutions"
cp -R "$PROJECT_DIR/templates/solution" "$DEST"

# 链接官方 board 的链接脚本（相对路径 symlink，换机器/换 HOME 都可用）
mkdir -p "$DEST/configs"
ln -sfn "../../../boards/phy6220_evb/configs/gcc_csky.ld" "$DEST/configs/gcc_csky.ld"

# 替换占位符 __PROJECT_NAME__
python3 - "$DEST" "$NAME" <<'PY'
import os, sys
dest, name = sys.argv[1], sys.argv[2]
for root, _, files in os.walk(dest):
    for fn in files:
        p = os.path.join(root, fn)
        try:
            s = open(p, encoding='utf-8').read()
        except Exception:
            continue
        if '__PROJECT_NAME__' in s:
            open(p, 'w', encoding='utf-8').write(s.replace('__PROJECT_NAME__', name))
PY

echo "已创建: $DEST"
echo "下一步:"
echo "  source \$HOME/yoc_venv/bin/activate"
echo "  cd $DEST && scons --board=phy6220_evb -j1"
echo "  # 或用封装脚本: YOC_WORKSPACE=$YOC_WORKSPACE SOLUTION=$NAME bash $PROJECT_DIR/scripts/build.sh $NAME"
echo "  # 烧录: cd $PROJECT_DIR/tools/flasher && python3 flash_new_prim.py"