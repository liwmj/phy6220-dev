#!/usr/bin/env bash
# PHY6220 冒烟测试：配置解析（默认） + 可选实机 + 可选 Docker 端到端
#
# 用法:
#   bash scripts/smoke_test.sh                   # 只测配置解析（不碰硬件/Docker）
#   bash scripts/smoke_test.sh --with-hardware   # 加测实机：check_fcds + quick_check
#   bash scripts/smoke_test.sh --with-docker     # 加测 Docker：构建镜像 + 容器内编译
#   bash scripts/smoke_test.sh --all             # 全部
#
# 环境变量:
#   SERIAL_PORT    指定实机测试使用的串口（未指定则走 .env / 自动检测）
#   SMOKE_IMAGE    Docker 测试专用镜像名（默认 phy6220-yoc-smoke，不覆盖日常镜像）
#   SMOKE_KEEP=1   保留 Docker 镜像与测试工程，便于排查
set -u
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
FLASHER_DIR="$PROJECT_DIR/tools/flasher"
LOG_DIR="${TMPDIR:-/tmp}"
LOG_DIR="${LOG_DIR%/}/phy6220_smoke"
mkdir -p "$LOG_DIR"

WITH_HW=0
WITH_DOCKER=0
case "${1:-}" in
  --with-hardware) WITH_HW=1 ;;
  --with-docker)   WITH_DOCKER=1 ;;
  --all)           WITH_HW=1; WITH_DOCKER=1 ;;
  -h|--help)       sed -n '2,14p' "$0"; exit 0 ;;
  '')              ;;
  *)               echo "未知参数: $1（--help 查看用法）"; exit 2 ;;
esac

PASS=0
FAIL=0
SKIP=0
ok()   { PASS=$((PASS + 1)); echo "  [PASS] $*"; }
bad()  { FAIL=$((FAIL + 1)); echo "  [FAIL] $*"; }
skip() { SKIP=$((SKIP + 1)); echo "  [SKIP] $*"; }

ENV_FILE="$PROJECT_DIR/.env"
ENV_BAK="$PROJECT_DIR/.env.smoke.bak"
SOLUTION=""
# 工作区路径与 env.sh 保持一致（.env 里可能自定义 YOC_WORKSPACE）
YOC_WS="$(
  # shellcheck disable=SC1091
  . "$SCRIPT_DIR/env.sh" >/dev/null 2>&1
  printf '%s' "${YOC_WORKSPACE:-$HOME/yoc_workspace}"
)"
CLEANED=0
cleanup() {
  # 幂等：信号与 EXIT 都可能触发，只执行一次
  [ "$CLEANED" = 1 ] && return 0
  CLEANED=1
  restore_env
  if [ "${SMOKE_KEEP:-0}" != 1 ]; then
    [ -n "$SOLUTION" ] && rm -rf "$YOC_WS/solutions/$SOLUTION"
    # 镜像清理不依赖 SOLUTION（new_project 失败时镜像可能已构建）
    [ -n "${SMOKE_IMAGE:-}" ] && docker rmi -f "$SMOKE_IMAGE" >/dev/null 2>&1
  fi
}
trap cleanup EXIT
# 信号先以非零码退出，再让 EXIT trap 做清理（否则 bash 会继续往下执行）
trap 'exit 130' INT
trap 'exit 143' TERM

move_env_aside() {
  [ -f "$ENV_FILE" ] || return 0
  mv "$ENV_FILE" "$ENV_BAK"
}
restore_env() {
  [ -f "$ENV_BAK" ] && mv "$ENV_BAK" "$ENV_FILE"
}

# 上次被 SIGKILL 等硬终止时 trap 不会执行：启动时先自愈残留备份
if [ -f "$ENV_BAK" ]; then
  if [ -f "$ENV_FILE" ]; then
    echo "  提示: 发现上次残留的 ${ENV_BAK}，当前 .env 完好，删除残留"
    rm -f "$ENV_BAK"
  else
    mv "$ENV_BAK" "$ENV_FILE"
    echo "  提示: 已从上次异常退出残留的备份还原 .env"
  fi
fi

# 读取 flasher 最终生效的 SERIAL_PORT / SERIAL_BAUD（隔离外部环境变量）
cfg() {
  ( cd "$FLASHER_DIR" && env -u SERIAL_PORT -u SERIAL_BAUD "$@" \
      python3 -c 'import config; print(config.SERIAL_PORT); print(config.SERIAL_BAUD)' \
      2>"$LOG_DIR/config.err" )
}

echo "========================================"
echo "  PHY6220 冒烟测试"
echo "  仓库: $PROJECT_DIR"
echo "  日志: $LOG_DIR"
echo "========================================"

# ---------- 1. .env 默认值 ----------
echo ""
echo "== 1) 仓库根 .env 生效 =="
if [ -f "$ENV_FILE" ] && grep -qE '^[[:space:]]*SERIAL_PORT=' "$ENV_FILE"; then
  want="$(grep -E '^[[:space:]]*SERIAL_PORT=' "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d '"')"
  # shellcheck disable=SC2086
  want="$(eval echo "$want")"
  got="$(cfg | sed -n 1p)"
  if [ "$got" = "$want" ]; then
    ok ".env 的 SERIAL_PORT 生效: $got"
  else
    bad ".env 期望 ${want}，实际 ${got}"
  fi
else
  skip "仓库根 .env 未配置 SERIAL_PORT"
fi

# ---------- 2. 环境变量优先 ----------
echo ""
echo "== 2) 环境变量覆盖 .env =="
got="$(cfg SERIAL_PORT=/dev/ttySMOKE99 | sed -n 1p)"
if [ "$got" = "/dev/ttySMOKE99" ]; then
  ok "SERIAL_PORT 环境变量优先"
else
  bad "期望 /dev/ttySMOKE99，实际 $got"
fi

# ---------- 3. 多串口拒绝自动选择 ----------
echo ""
echo "== 3) 无 .env 时的自动检测 =="
move_env_aside
ports_info="$(cd "$FLASHER_DIR" && env -u SERIAL_PORT -u SERIAL_BAUD \
  python3 -c 'import config; p=config.detect_ports(); print(len(p)); print("|".join(p))' 2>/dev/null)"
port_count="$(echo "$ports_info" | sed -n 1p)"
port_list="$(echo "$ports_info" | sed -n 2p)"
port_auto="$(cfg | sed -n 1p)"
baud_auto="$(cfg | sed -n 2p)"
case "$port_count" in
  0)
    if [ -z "$port_auto" ]; then ok "未接串口时 SERIAL_PORT 为空，不瞎猜"; else bad "未接串口却选中 $port_auto"; fi
    ;;
  1)
    if [ "$port_auto" = "$port_list" ]; then
      ok "唯一串口自动使用: $port_auto"
    else
      bad "唯一串口 $port_list 未被自动使用（实际 '$port_auto'）"
    fi
    ;;
  *)
    if [ -z "$port_auto" ] && grep -q "检测到多个串口" "$LOG_DIR/config.err"; then
      ok "多串口（${port_count} 个）时拒绝自动选择并列出候选"
    else
      bad "多串口时不应自动选择（实际 '$port_auto'，见 $LOG_DIR/config.err）"
    fi
    ;;
esac
if [ "$baud_auto" = "115200" ]; then
  ok "SERIAL_BAUD 默认 115200"
else
  bad "SERIAL_BAUD 默认值异常: $baud_auto"
fi
restore_env

# ---------- 4. 实机（可选） ----------
echo ""
echo "== 4) 实机检查 =="
if [ "$WITH_HW" != 1 ]; then
  skip "未启用，加 --with-hardware"
else
  hw_port="$(cfg | sed -n 1p)"
  if [ -z "$hw_port" ]; then
    skip "未解析到串口，请用 SERIAL_PORT 指定（多串口时不会自动选）"
  else
    echo "  使用串口: $hw_port"
    if ( cd "$FLASHER_DIR" && python3 check_fcds.py ) > "$LOG_DIR/hw_fcds.log" 2>&1; then
      ok "check_fcds.py 进下载 + 读 FCDS"
    else
      bad "check_fcds.py 失败，日志: $LOG_DIR/hw_fcds.log"
      tail -n 8 "$LOG_DIR/hw_fcds.log" | sed 's/^/    /'
    fi
    if ( cd "$FLASHER_DIR" && python3 quick_check.py ) > "$LOG_DIR/hw_quick.log" 2>&1; then
      ok "quick_check.py 复位到 APP 并收到串口输出"
    else
      bad "quick_check.py 失败，日志: $LOG_DIR/hw_quick.log"
      tail -n 8 "$LOG_DIR/hw_quick.log" | sed 's/^/    /'
    fi
  fi
fi

# ---------- 5. Docker 端到端（可选） ----------
echo ""
echo "== 5) Docker 端到端 =="
if [ "$WITH_DOCKER" != 1 ]; then
  skip "未启用，加 --with-docker"
elif ! docker info >/dev/null 2>&1; then
  skip "Docker 未运行（colima start）"
elif ! docker buildx version >/dev/null 2>&1; then
  skip "缺少 buildx（安装方法见 README「Docker 与加速构建」）"
else
  SMOKE_IMAGE="${SMOKE_IMAGE:-phy6220-yoc-smoke}"
  export SMOKE_IMAGE
  SOLUTION="smoke_$RANDOM$RANDOM"
  if bash "$SCRIPT_DIR/new_project.sh" "$SOLUTION" > "$LOG_DIR/docker_project.log" 2>&1; then
    ok "new_project.sh $SOLUTION"
  else
    bad "new_project.sh 失败，日志: $LOG_DIR/docker_project.log"
  fi
  if [ "$FAIL" -eq 0 ]; then
    if IMAGE="$SMOKE_IMAGE" bash "$PROJECT_DIR/docker/build.sh" > "$LOG_DIR/docker_image.log" 2>&1; then
      ok "docker/build.sh（linux/amd64 镜像）"
    else
      bad "docker/build.sh 失败，日志: $LOG_DIR/docker_image.log"
      tail -n 8 "$LOG_DIR/docker_image.log" | sed 's/^/    /'
    fi
  fi
  if [ "$FAIL" -eq 0 ]; then
    if IMAGE="$SMOKE_IMAGE" bash "$PROJECT_DIR/docker/build_solution.sh" "$SOLUTION" \
         > "$LOG_DIR/docker_solution.log" 2>&1; then
      bin="$YOC_WS/solutions/$SOLUTION/yoc_new.bin"
      if [ -s "$bin" ]; then
        ok "容器内编译产出 yoc_new.bin（$(wc -c < "$bin" | tr -d ' ') 字节）"
      else
        bad "容器内编译未产出 yoc_new.bin"
      fi
    else
      bad "docker/build_solution.sh 失败，日志: $LOG_DIR/docker_solution.log"
      tail -n 8 "$LOG_DIR/docker_solution.log" | sed 's/^/    /'
    fi
  fi
fi

echo ""
echo "========================================"
echo "  结果：PASS=$PASS  SKIP=$SKIP  FAIL=$FAIL"
echo "  日志目录: $LOG_DIR"
if [ "$FAIL" -ne 0 ]; then
  echo "  有失败项，请查看上方日志"
  exit 1
fi
echo "  冒烟测试通过"
echo "========================================"