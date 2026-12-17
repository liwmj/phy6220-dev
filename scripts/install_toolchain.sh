#!/usr/bin/env bash
# 安装官方 C-SKY 工具链（幂等）：已存在则跳过；否则下载官方包、校验、解压到 $CSKY_TOOLCHAIN_DIR
# 被 setup_env.sh / doctor.sh 调用，一般不直接使用
# 可用环境变量覆盖：
#   CSKY_TOOLCHAIN_URL     安装包地址（支持 https / file://）
#   CSKY_TOOLCHAIN_SHA256  期望的 SHA256（默认已内置官方包值；显式设为空字符串可关闭校验）
set -e
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck disable=SC1091
source "$SCRIPT_DIR/env.sh"

URL="${CSKY_TOOLCHAIN_URL:-https://occ-oss-prod.oss-cn-hangzhou.aliyuncs.com/resource/1356021/1619529111421/csky-elfabiv2-tools-x86_64-minilibc-20210423.tar.gz}"
DEFAULT_SHA256="8b9a353c157e4d44001a21974254a21cc0f3c7ea2bf3c894f18a905509a7048f"
SHA256="${CSKY_TOOLCHAIN_SHA256-$DEFAULT_SHA256}"   # 未设置用默认；显式置空则跳过校验
MIN_BYTES=$((10 * 1024 * 1024))   # 小于 10MB 视为非完整包（防代理返回 HTML）
RETRIES=3

has_tc() {
  [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-elfabiv2-gcc" ] || [ -x "$CSKY_TOOLCHAIN_DIR/bin/csky-abiv2-elf-gcc" ]
}

if has_tc; then
  echo "✓ 工具链已存在: $CSKY_TOOLCHAIN_DIR"
  exit 0
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PKG="$TMP/toolchain.tar.gz"

verify_pkg() {
  local f="$1" sz
  [ -s "$f" ] || { echo "⚠ 文件为空"; return 1; }
  sz=$(wc -c < "$f" | tr -d ' ')
  if [ "$sz" -lt "$MIN_BYTES" ]; then
    echo "⚠ 文件过小（$sz 字节），可能是错误页/半包"
    return 1
  fi
  if ! tar tzf "$f" > "$TMP/pkg.list" 2>/dev/null; then
    echo "⚠ 压缩包完整性校验失败（gzip/tar 损坏或下载不完整）"
    return 1
  fi
  if ! grep -qE '(^|/)bin/csky-(elfabiv2|abiv2-elf)-gcc$' "$TMP/pkg.list"; then
    echo "⚠ 包内容不符（找不到 bin/csky-*-gcc），不是有效的工具链包"
    return 1
  fi
  if [ -n "${SHA256:-}" ]; then
    local actual
    actual=$( { shasum -a 256 "$f" 2>/dev/null || sha256sum "$f"; } | awk '{print $1}')
    if [ "$actual" != "$SHA256" ]; then
      echo "⚠ SHA256 不匹配: 期望 $SHA256 实际 $actual"
      return 1
    fi
  fi
  if [ -n "${SHA256:-}" ]; then
    echo "✓ 安装包校验通过（$((sz / 1024 / 1024)) MB，SHA256 OK）"
  else
    echo "✓ 安装包校验通过（$((sz / 1024 / 1024)) MB，未校验 SHA256）"
  fi
  return 0
}

fetch() {
  local attempt
  for attempt in $(seq 1 "$RETRIES"); do
    rm -f "$PKG"                      # 每次都从零开始，避免半包续传
    echo "== 下载工具链（第 $attempt/$RETRIES 次）: $URL"
    if curl -fL --retry 2 --retry-delay 2 --connect-timeout 20 --max-time 1800 \
         -o "$PKG" "$URL" && verify_pkg "$PKG"; then
      return 0
    fi
    echo "   清除缓存，准备重试…"
    sleep 2
  done
  return 1
}

if ! fetch; then
  echo "✗ 工具链下载失败（已重试 $RETRIES 次）。"
  echo "  可设置 CSKY_TOOLCHAIN_URL 指向镜像/本地包，例如："
  echo "  CSKY_TOOLCHAIN_URL=file:///path/to/csky-elfabiv2-tools-x86_64-minilibc-20210423.tar.gz bash scripts/install_toolchain.sh"
  exit 1
fi

echo "== 解压到临时目录并校验结构 =="
STAGE="$TMP/stage"
mkdir -p "$STAGE"
tar xzf "$PKG" -C "$STAGE"

# 官方包可能带一层目录：找到含 bin/ 的那一层
SRC=""
for cand in "$STAGE" "$STAGE"/*; do
  [ -d "$cand/bin" ] && { SRC="$cand"; break; }
done
if [ -z "$SRC" ]; then
  echo "✗ 包结构异常：未找到 bin/ 目录。请检查 CSKY_TOOLCHAIN_URL 指向的包。"
  exit 1
fi

echo "== 写入 $CSKY_TOOLCHAIN_DIR =="
mkdir -p "$CSKY_TOOLCHAIN_DIR"
( cd "$SRC" && tar cf - . ) | ( cd "$CSKY_TOOLCHAIN_DIR" && tar xf - )
chmod +x "$CSKY_TOOLCHAIN_DIR"/bin/* 2>/dev/null || true

has_tc || { echo "✗ 安装后仍未找到 bin/csky-elfabiv2-gcc，请检查包结构"; exit 1; }
echo "✓ 工具链安装完成: ${CSKY_TOOLCHAIN_DIR}（$(du -sh "$CSKY_TOOLCHAIN_DIR" 2>/dev/null | cut -f1)）"
echo "  提示：macOS 还需生成 wrapper（scripts/gen_csky_wrapper.sh），doctor.sh 会自动处理。"