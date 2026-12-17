#!/usr/bin/env bash
# 安装官方 C-SKY 工具链（幂等）：已存在则跳过；否则下载官方包并解压到 $CSKY_TOOLCHAIN_DIR
# 被 setup_env.sh / doctor.sh 调用，一般不直接使用
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"

# 官方 OCC 直链（V3.10.29 / 20210423，x86_64 Linux）；可用 CSKY_TOOLCHAIN_URL 覆盖
URL="${CSKY_TOOLCHAIN_URL:-https://occ-oss-prod.oss-cn-hangzhou.aliyuncs.com/resource/1356021/1619529111421/csky-elfabiv2-tools-x86_64-minilibc-20210423.tar.gz}"

has_tc() {
  [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-elfabiv2-gcc" ] || [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-abiv2-elf-gcc" ]
}

if has_tc; then
  echo "✓ 工具链已存在: $CSKY_TOOLCHAIN_DIR"
  exit 0
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "== 下载官方工具链（约 80 MB）=="
echo "   $URL"
curl -fL --retry 3 --connect-timeout 20 -o "$TMP/tc.tar.gz" "$URL"
[ -s "$TMP/tc.tar.gz" ] || { echo "✗ 下载失败；可设置 CSKY_TOOLCHAIN_URL 指向本地/镜像包"; exit 1; }

echo "== 解压到 $CSKY_TOOLCHAIN_DIR =="
mkdir -p "$CSKY_TOOLCHAIN_DIR"
tar xzf "$TMP/tc.tar.gz" -C "$CSKY_TOOLCHAIN_DIR"

# 官方包可能带一层目录，把 bin 所在层提升到根
if ! has_tc; then
  SRC="$(find "$CSKY_TOOLCHAIN_DIR" -maxdepth 3 -type d -name bin -print -quit 2>/dev/null)"
  if [ -n "$SRC" ]; then
    SRC="$(dirname "$SRC")"
    echo "  包内目录: $SRC，提升到 $CSKY_TOOLCHAIN_DIR"
    ( cd "$SRC" && tar cf - . ) | ( cd "$CSKY_TOOLCHAIN_DIR" && tar xf - )
    [ "$SRC" != "$CSKY_TOOLCHAIN_DIR" ] && rm -rf "$SRC"
  fi
fi

has_tc || { echo "✗ 解压后仍未找到 bin/csky-elfabiv2-gcc，请检查包结构或 CSKY_TOOLCHAIN_DIR"; exit 1; }
echo "✓ 工具链安装完成: $CSKY_TOOLCHAIN_DIR（$(du -sh "$CSKY_TOOLCHAIN_DIR" 2>/dev/null | cut -f1)）"