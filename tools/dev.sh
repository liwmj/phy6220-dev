#!/usr/bin/env bash
# phy6220-dev/tools/dev.sh — PHY6220 项目一键编译+烧录
#
# 标准化入口：编译 → 生成 bin → 拷贝固件 → 烧录，一条命令搞定。
# 上层产品仓库的脚本只需调用本入口，不要复制实现（避免多处漂移）。
#
# 用法:
#   bash ../phy6220-dev/tools/dev.sh <solution> <model> [选项]
#
# 参数:
#   solution  YoC solution 名（必须是可构建的真实目录名，如 myapp）
#   model     型号/编译期变体，透传为 GB_MODEL；传 - 表示不注入
#
# 选项:
#   --port <串口|auto>   烧录串口；auto=自动探测唯一串口（不指定则不烧录）
#   --no-build           跳过编译（只烧录已有固件）
#   --no-flash           跳过烧录（只编译+拷贝）
#   --clean              编译前清理该 solution 的构建产物（scons -c）
#   --force [soft|hard]  烧录时强制进下载路径（只写 --force 时取 soft）
#   --production         拷贝到 firmware/production/（带版本号）
#   --listen 6           烧录后监听 APP 输出秒数（默认 6；0=不校验型号）
#   --native             编译走原生工具链（csky_wrapper / 原生 bin），不用 Docker
#   --docker             编译强制走 Docker（需 Docker 守护 + 镜像）
#                        默认 auto：Docker 守护可用则用 Docker，否则回退原生编译
#
# 示例:
#   # 编译 + 拷贝固件（不烧录）
#   bash ../phy6220-dev/tools/dev.sh myapp -
#
#   # 编译 + 烧录（自动探测唯一串口）
#   bash ../phy6220-dev/tools/dev.sh myapp A100 --port auto
#
#   # 只烧录（已有固件）
#   bash ../phy6220-dev/tools/dev.sh myapp A100 --port /dev/cu.usbserial-XXXX --no-build
#
#   # 无 RST 线的板
#   bash ../phy6220-dev/tools/dev.sh myapp A100 --port /dev/cu.usbserial-XXXX --force soft
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PHY_DEV="$(cd "$SCRIPT_DIR/.." && pwd)"

# source 环境配置
source "$PHY_DEV/scripts/env.sh"

SOLUTION="${1:?用法: dev.sh <solution> <model> [选项]}"
MODEL="${2:?用法: dev.sh <solution> <model> [选项]}"
shift 2

# 解析选项
PORT=""
PORT_AUTO=0
NO_BUILD=0
NO_FLASH=0
CLEAN=0
FORCE=""
PRODUCTION=""
LISTEN="6"
BUILD_MODE="${BUILD_MODE:-auto}"   # auto | docker | native
while [ $# -gt 0 ]; do
    case "$1" in
        --port)
            [ $# -ge 2 ] || { echo "--port 缺少参数（串口路径或 auto）"; exit 1; }
            PORT="$2"
            if [ "$PORT" = "auto" ]; then
                PORT_AUTO=1
                PORT=""
            fi
            shift 2;;
        --no-build) NO_BUILD=1; shift;;
        --no-flash) NO_FLASH=1; shift;;
        --clean) CLEAN=1; shift;;
        --force)
            # 值的可选：--force 后跟 soft/hard 才取值，否则默认 soft
            if [ $# -ge 2 ] && [ "${2:0:2}" != "--" ]; then
                case "$2" in
                    soft|hard) FORCE="$2"; shift 2;;
                    *) echo "未知 --force 取值: $2（可选 soft|hard）"; exit 1;;
                esac
            else
                FORCE="soft"; shift
            fi;;
        --production) PRODUCTION="--production"; shift;;
        --listen)
            [ $# -ge 2 ] || { echo "--listen 缺少参数（秒）"; exit 1; }
            LISTEN="$2"; shift 2;;
        --native) BUILD_MODE="native"; shift;;
        --docker) BUILD_MODE="docker"; shift;;
        *) echo "未知选项: $1"; exit 1;;
    esac
done

# ── 计时与日志工具 ────────────────────────────────────
_STAGE_START=0
_STAGE_NAME=""
_STAGE_NUM=""
_STAGE_TOTAL="5"
_STAGE_TIMINGS=""   # 累积各步耗时，最终汇总打印

_stage_begin() {
    _STAGE_NUM="$1"
    _STAGE_NAME="$2"
    _STAGE_START=$SECONDS
    echo ""
    echo "=== [$_STAGE_NUM/$_STAGE_TOTAL] $_STAGE_NAME ==="
}

_stage_end() {
    local elapsed=$((SECONDS - _STAGE_START))
    local status="${1:-OK}"
    _STAGE_TIMINGS="$_STAGE_TIMINGS
  [$_STAGE_NUM/$_STAGE_TOTAL] $_STAGE_NAME ...... $status  ${elapsed}s"
    echo "  --> $_STAGE_NAME [${status}]  elapsed=${elapsed}s"
}

_stage_skip() {
    _STAGE_TIMINGS="$_STAGE_TIMINGS
  [$_STAGE_NUM/$_STAGE_TOTAL] $_STAGE_NAME ...... SKIP"
    echo "  --> $_STAGE_NAME [SKIP]"
}

# 编译失败时打印错误日志并中止（防止烧录旧固件）
_abort() {
    local msg="$1"
    local log_file="${2:-}"
    echo ""
    echo "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!"
    echo "  !! 中止: $msg"
    [ -n "$log_file" ] && echo "  !! 日志: $log_file"
    echo "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!"
    if [ -n "$log_file" ]; then
        if [ -f "$log_file" ]; then
            echo ""
            echo "--- 错误日志（最后 60 行）---"
            tail -60 "$log_file"
            echo "--- 日志完整路径: $log_file ---"
        else
            echo "  (日志文件不存在: $log_file)"
        fi
    fi
    echo ""
    echo "  已中止。"
    echo "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!"
    exit 1
}

# 推导项目目录：solution 名 → 仓库根目录
SOLUTION_DIR="$YOC_WORKSPACE/solutions/$SOLUTION"
if [ ! -d "$SOLUTION_DIR" ]; then
    echo "!! solution 不存在: $SOLUTION_DIR"
    echo "   先运行项目目录下的 tools/link_solution.sh"
    exit 1
fi

# 通过 SConstruct 软链找到真实仓库根
REPO_DIR="$(readlink "$SOLUTION_DIR/SConstruct" 2>/dev/null | xargs dirname 2>/dev/null || true)"
if [ -z "$REPO_DIR" ] || [ ! -d "$REPO_DIR" ]; then
    REPO_DIR="$(cd "$SOLUTION_DIR" && pwd -P)"
fi

_MODEL_TAG="$(printf '%s' "$MODEL" | tr -c 'A-Za-z0-9._-' '_')"
_BUILD_LOG="/tmp/dev_build_${SOLUTION}_${_MODEL_TAG}.log"
_FLASH_LOG="/tmp/dev_flash_${SOLUTION}_${_MODEL_TAG}.log"

# 打印文件信息（路径/大小/修改时间），便于确认产物是否本次生成
_file_info() {
    local f="$1"
    if [ -f "$f" ]; then
        echo "$f ($(wc -c < "$f" | tr -d ' ') bytes, $(date -r "$f" '+%Y-%m-%d %H:%M:%S'))"
    else
        echo "$f (不存在)"
    fi
}

echo "========================================"
echo "  dev.sh — 一键编译+烧录"
echo "  solution=$SOLUTION  model=$MODEL"
echo "  solution_dir=$SOLUTION_DIR"
echo "  repo=$REPO_DIR"
if [ "$PORT_AUTO" = "1" ]; then
    echo "  port=auto  force=$FORCE"
elif [ -n "$PORT" ]; then
    echo "  port=$PORT  force=$FORCE"
fi
echo "  build_log=$_BUILD_LOG"
echo "  flash_log=$_FLASH_LOG"
echo "  started: $(date '+%Y-%m-%d %H:%M:%S')"
echo "========================================"

# ── 步骤 1: link_solution（确保软链最新）──────────────
if [ -f "$REPO_DIR/tools/link_solution.sh" ]; then
    _stage_begin 1 "link_solution"
    echo "  脚本: $REPO_DIR/tools/link_solution.sh"
    bash "$REPO_DIR/tools/link_solution.sh" 2>&1
    echo "  构建入口: $SOLUTION_DIR"
    if [ -L "$SOLUTION_DIR" ]; then
        echo "  !! 入口是软链（真实路径 $(cd "$SOLUTION_DIR" && pwd -P)）；YoC 可能无法识别，建议用真实目录名"
    fi
    echo "  SConstruct -> $(readlink "$SOLUTION_DIR/SConstruct" 2>/dev/null || echo '(非软链/不存在)')"
    echo "  yoc.elf: $(_file_info "$SOLUTION_DIR/yoc.elf")"
    _stage_end OK
else
    _stage_begin 1 "link_solution"
    echo "  (无 link_solution.sh，跳过)"
    _stage_skip
fi

# ── 步骤 2: 编译（Docker 或原生，自动选择）──────────────
if [ "$NO_BUILD" = "1" ]; then
    _stage_begin 2 "编译"
    echo "  (--no-build，跳过)"
    _stage_skip
else
    # 自动判定编译方式：--native/--docker 显式优先；auto 时 Docker 守护可用走 Docker
    _RESOLVED_MODE="$BUILD_MODE"
    _MODE_REASON=""
    if [ "$_RESOLVED_MODE" = "auto" ]; then
        if docker info >/dev/null 2>&1; then
            _RESOLVED_MODE="docker"
            _MODE_REASON="auto: docker 守护可用"
        else
            _RESOLVED_MODE="native"
            _MODE_REASON="auto: docker 守护不可用，回退原生"
        fi
    else
        _MODE_REASON="显式指定 --$_RESOLVED_MODE"
    fi
    if [ "$_RESOLVED_MODE" = "docker" ] && ! docker info >/dev/null 2>&1; then
        echo ""
        echo "  !! --docker 指定但 Docker 守护不可用（colima status / docker info 检查）"
        _abort "Docker 不可用" ""
    fi

    _stage_begin 2 "编译 (${_RESOLVED_MODE})"
    echo "  编译方式: ${_RESOLVED_MODE}（${_MODE_REASON}）"
    echo "  YOC_WORKSPACE=$YOC_WORKSPACE"
    echo "  YOC_VENV=$YOC_VENV"
    echo "  SOLUTION_DIR=$SOLUTION_DIR"
    echo "  构建日志: $_BUILD_LOG"

    # --clean：先清掉该 solution 的构建产物，避免配置/型号切换后残留
    if [ "$CLEAN" = "1" ]; then
        echo "  clean: scons --board=phy6220_evb -c"
        set +e
        (
            # 与 build.sh 相同的环境（venv 里的 scons）
            [ -f "$YOC_VENV/bin/activate" ] && source "$YOC_VENV/bin/activate"
            cd "$SOLUTION_DIR" && scons --board=phy6220_evb -c
        ) >> "$_BUILD_LOG" 2>&1
        _CLEAN_RC=$?
        set -e
        rm -f "$SOLUTION_DIR/yoc.elf" "$SOLUTION_DIR/yoc_new.bin"
        if [ "$_CLEAN_RC" != "0" ]; then
            echo "  !! scons -c 退出码 ${_CLEAN_RC}（已强制删除 elf/bin，继续编译）"
        else
            echo "  已清理构建产物"
        fi
    fi

    # 确保 configs/gcc_csky.ld 在 solution 目录可用（Docker/原生都需要）
    BOARD_LD="$YOC_WORKSPACE/boards/phy6220_evb/configs/gcc_csky.ld"
    if [ -f "$BOARD_LD" ]; then
        mkdir -p "$SOLUTION_DIR/configs"
        ln -sfn "$BOARD_LD" "$SOLUTION_DIR/configs/gcc_csky.ld"
    fi

    if [ "$_RESOLVED_MODE" = "native" ]; then
        # 原生编译：复用 scripts/build.sh（原生 scons + csky_wrapper），产物落 solution 目录
        # 关键：把 MODEL 作为 GB_MODEL 传给编译（与 Docker 分支 -e GB_MODEL 等价）
        echo "  原生编译：$PHY_DEV/scripts/build.sh $SOLUTION"
        echo "  GB_MODEL=${MODEL}（- 表示不注入）"
        echo "  csky gcc: $(command -v csky-abiv2-elf-gcc || echo '未在 PATH')"
        echo "  scons: $(command -v scons || echo '未在 PATH（build.sh 会激活 venv）')"
        echo "  构建日志：$_BUILD_LOG"
        set +e
        if [ -n "$MODEL" ] && [ "$MODEL" != "-" ]; then
            SOLUTION="$SOLUTION" LOG="$_BUILD_LOG" GB_MODEL="$MODEL" \
                bash "$PHY_DEV/scripts/build.sh" "$SOLUTION" 2>&1 | tee -a "$_BUILD_LOG"
        else
            SOLUTION="$SOLUTION" LOG="$_BUILD_LOG" \
                bash "$PHY_DEV/scripts/build.sh" "$SOLUTION" 2>&1 | tee -a "$_BUILD_LOG"
        fi
        _BUILD_RC=${PIPESTATUS[0]}
        set -e
        if [ "$_BUILD_RC" != "0" ]; then
            _abort "原生编译失败 (exit=$_BUILD_RC)" "$_BUILD_LOG"
        fi
    else
        # Docker 编译（镜像检查 + buildx 构建）
        IMAGE="${IMAGE:-phy6220-yoc}"
        if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
            echo "  构建镜像 $IMAGE..."
            bash "$PHY_DEV/docker/build.sh" || _abort "Docker 镜像构建失败" "$_BUILD_LOG"
        fi

        DOCKER_ARGS=(
            --rm --platform linux/amd64
            -v "$REPO_DIR:$REPO_DIR"
            -v "$YOC_WORKSPACE:/yoc_workspace"
            -v "$CSKY_TOOLCHAIN_DIR:/opt/csky_toolchain"
            -e "JOBS=${JOBS:-4}"
            -e "YOC_WORKSPACE=/yoc_workspace"
        )
        # model=- 表示不注入型号；非 - 时透传为 GB_MODEL
        if [ -n "$MODEL" ] && [ "$MODEL" != "-" ]; then
            DOCKER_ARGS+=( -e "GB_MODEL=$MODEL" )
        fi
        DOCKER_ARGS+=(
            -w /yoc_workspace/solutions/$SOLUTION
            "$IMAGE"
            bash -c "export PATH=/opt/csky_toolchain/bin:\$PATH && scons --board=phy6220_evb -j\${JOBS:-4}"
        )

        echo "  docker run ... > $_BUILD_LOG"
        echo "  镜像: $IMAGE"
        echo "  挂载: $REPO_DIR  $YOC_WORKSPACE -> /yoc_workspace  $CSKY_TOOLCHAIN_DIR -> /opt/csky_toolchain"
        echo "  工作目录: /yoc_workspace/solutions/$SOLUTION"
        echo "  GB_MODEL=${MODEL}（- 表示不注入）  JOBS=${JOBS:-4}"
        [ -d "$CSKY_TOOLCHAIN_DIR" ] || echo "  !! 工具链目录不存在: ${CSKY_TOOLCHAIN_DIR}（容器内编译会失败）"
        set +e
        docker run "${DOCKER_ARGS[@]}" 2>&1 | tee "$_BUILD_LOG"
        _BUILD_RC=${PIPESTATUS[0]}
        set -e
        if [ "$_BUILD_RC" != "0" ]; then
            _abort "Docker 编译失败 (exit=$_BUILD_RC)" "$_BUILD_LOG"
        fi
    fi

    # 产物校验：yoc.elf 必须存在且非空，否则视为编译失败
    if [ ! -s "$SOLUTION_DIR/yoc.elf" ]; then
        _abort "编译产物 yoc.elf 不存在或为空" "$_BUILD_LOG"
    fi

    ELF_SIZE=$(wc -c < "$SOLUTION_DIR/yoc.elf" | tr -d ' ')
    echo "  编译成功: yoc.elf ($ELF_SIZE bytes)"
    echo "  产物: $(_file_info "$SOLUTION_DIR/yoc.elf")"
    _stage_end OK
fi

# ── 步骤 3: 生成 yoc_new.bin ────────────────────────
if [ "$NO_BUILD" = "1" ]; then
    _stage_begin 3 "生成 yoc_new.bin"
    echo "  (--no-build，跳过)"
    _stage_skip
else
    _stage_begin 3 "生成 yoc_new.bin"

    echo "  输入: $(_file_info "$SOLUTION_DIR/yoc.elf")"
    echo "  脚本: $PHY_DEV/scripts/make_prim_from_elf.sh $SOLUTION"

    set +e
    bash "$PHY_DEV/scripts/make_prim_from_elf.sh" "$SOLUTION" 2>&1 | tee -a "$_BUILD_LOG"
    _MAKE_RC=${PIPESTATUS[0]}
    set -e

    if [ "$_MAKE_RC" != "0" ]; then
        _abort "make_prim_from_elf.sh 失败 (exit=$_MAKE_RC)" "$_BUILD_LOG"
    fi

    # 产物校验
    if [ ! -s "$SOLUTION_DIR/yoc_new.bin" ]; then
        _abort "yoc_new.bin 不存在或为空" "$_BUILD_LOG"
    fi
    # 防止沿用上一次的镜像：bin 不得比 elf 旧
    if [ "$SOLUTION_DIR/yoc_new.bin" -ot "$SOLUTION_DIR/yoc.elf" ]; then
        _abort "yoc_new.bin 比 yoc.elf 旧（objcopy 未生效？）" "$_BUILD_LOG"
    fi

    PRIM_SIZE=$(wc -c < "$SOLUTION_DIR/yoc_new.bin" | tr -d ' ')
    echo "  产物: $(_file_info "$SOLUTION_DIR/yoc_new.bin")"
    _stage_end OK
fi

# ── 步骤 4: 拷贝固件到项目 firmware/ ────────────────
if [ "$NO_BUILD" = "1" ]; then
    _stage_begin 4 "拷贝固件"
    echo "  (--no-build，跳过)"
    _stage_skip
else
    _stage_begin 4 "拷贝固件"

    if [ -f "$REPO_DIR/tools/copy_firmware.sh" ]; then
        echo "  脚本: $REPO_DIR/tools/copy_firmware.sh  GB_MODEL=${MODEL}"
        echo "  源: $(_file_info "$SOLUTION_DIR/yoc_new.bin")"
        set +e
        if [ -n "$MODEL" ] && [ "$MODEL" != "-" ]; then
            GB_MODEL="$MODEL" bash "$REPO_DIR/tools/copy_firmware.sh" $PRODUCTION 2>&1 | tee -a "$_BUILD_LOG"
        else
            bash "$REPO_DIR/tools/copy_firmware.sh" $PRODUCTION 2>&1 | tee -a "$_BUILD_LOG"
        fi
        _COPY_RC=${PIPESTATUS[0]}
        set -e

        if [ "$_COPY_RC" != "0" ]; then
            _abort "copy_firmware.sh 失败 (exit=$_COPY_RC)" "$_BUILD_LOG"
        fi
        echo "  固件已拷贝到 $REPO_DIR/firmware/latest/"
    else
        echo "  (无 copy_firmware.sh，跳过)"
    fi
    _stage_end OK
fi

# ── 步骤 5: 烧录 ─────────────────────────────────────
if [ "$NO_FLASH" = "1" ] || { [ -z "$PORT" ] && [ "$PORT_AUTO" = "0" ]; }; then
    _stage_begin 5 "烧录"
    if [ "$NO_FLASH" = "1" ]; then
        echo "  (--no-flash，跳过)"
    else
        echo "  (未指定 --port，跳过；可用 --port auto 自动探测唯一串口)"
        echo "  烧录命令: bash $PHY_DEV/tools/dev.sh $SOLUTION $MODEL --port auto"
    fi
    _stage_skip
else
    _PORT_LABEL="${PORT:-auto}"
    _stage_begin 5 "烧录到 $_PORT_LABEL"

    FLASHER_DIR="$PHY_DEV/tools/flasher"
    FORCE_ARGS=()
    [ -n "$FORCE" ] && FORCE_ARGS=(--force "$FORCE")

    echo "  flasher: $FLASHER_DIR/flash_new_prim.py"
    echo "  串口: ${_PORT_LABEL}（auto = flasher 自动探测唯一串口）  波特率: ${SERIAL_BAUD:-115200}"
    echo "  force: ${FORCE:-auto}  listen: ${LISTEN}s"
    _BOOT_PATH="$SOLUTION_DIR/generated/data/boot"
    [ -f "$_BOOT_PATH" ] || _BOOT_PATH="$YOC_WORKSPACE/boards/phy6220_evb/bootimgs/boot"
    echo "  boot: $(_file_info "$_BOOT_PATH")"
    echo "  prim: $(_file_info "$SOLUTION_DIR/yoc_new.bin")"
    echo "  烧录日志: $_FLASH_LOG"

    # 串口排查信息：看到的设备、指定的入口是否存在
    _PORTS="$(ls /dev/cu.usbserial-* /dev/ttyUSB* /dev/ttyACM* 2>/dev/null | tr '\n' ' ')" || true
    echo "  系统串口: ${_PORTS:-无}"
    if [ "$PORT_AUTO" = "0" ] && [ ! -e "$PORT" ]; then
        echo "  !! 指定串口不存在: ${PORT}（检查 USB 线/驱动，或改用 --port auto）"
    fi

    : > "$_FLASH_LOG"
    set +e
    if [ "$PORT_AUTO" = "1" ]; then
        # 不设 SERIAL_PORT：flasher 自动探测唯一串口
        SOLUTION="$SOLUTION" \
            python3 "$FLASHER_DIR/flash_new_prim.py" ${FORCE_ARGS[@]+"${FORCE_ARGS[@]}"} "$LISTEN" 2>&1 \
            | tee -a "$_BUILD_LOG" "$_FLASH_LOG"
    else
        SERIAL_PORT="$PORT" SOLUTION="$SOLUTION" \
            python3 "$FLASHER_DIR/flash_new_prim.py" ${FORCE_ARGS[@]+"${FORCE_ARGS[@]}"} "$LISTEN" 2>&1 \
            | tee -a "$_BUILD_LOG" "$_FLASH_LOG"
    fi
    _FLASH_RC=${PIPESTATUS[0]}
    set -e

    if [ "$_FLASH_RC" != "0" ]; then
        _abort "烧录失败 (exit=$_FLASH_RC)，串口/接线/进下载模式排查见烧录日志" "$_FLASH_LOG"
    fi

    # 烧录后型号校验：从 APP 串口输出里确认实际运行的型号与请求一致
    if [ -z "$MODEL" ] || [ "$MODEL" = "-" ]; then
        echo "  (model=-，跳过型号校验)"
    elif [ "$LISTEN" = "0" ]; then
        echo "  (--listen 0，跳过型号校验)"
    elif grep -E -q "boot_model=[^ ]*${MODEL}([[:space:]]|$)" "$_FLASH_LOG" 2>/dev/null; then
        echo "  型号校验通过: boot_model 含 $MODEL"
    elif grep -q "boot_model=" "$_FLASH_LOG" 2>/dev/null; then
        _ACTUAL="$(grep -o 'boot_model=[^ ]*' "$_FLASH_LOG" | tail -1)"
        _abort "烧录后型号不符：期望 ${MODEL}，实际 $_ACTUAL" "$_FLASH_LOG"
    else
        _abort "烧录后未捕获 boot_model=...，无法确认固件型号（可加大 --listen 复测）" "$_FLASH_LOG"
    fi
    _stage_end OK
fi

# ── 汇总 ─────────────────────────────────────────────
echo ""
echo "========================================"
echo "  完成"
echo "  solution=$SOLUTION  model=$MODEL"
echo "  finished: $(date '+%Y-%m-%d %H:%M:%S')"
if [ "$NO_BUILD" = "0" ]; then
    echo "  产物: $(_file_info "$SOLUTION_DIR/yoc_new.bin")"
    echo "  固件: $REPO_DIR/firmware/latest/split/"
    { ls -lt "$REPO_DIR/firmware/latest/split" 2>/dev/null | head -6 | sed 's/^/    /'; } || true
fi
if [ "$PORT_AUTO" = "1" ]; then
    echo "  烧录: auto"
elif [ -n "$PORT" ]; then
    echo "  烧录: ${PORT}（日志 ${_FLASH_LOG}）"
fi
echo ""
echo "  各步骤耗时:"
echo "$_STAGE_TIMINGS"
echo ""
echo "  编译日志: $_BUILD_LOG"
echo "========================================"
