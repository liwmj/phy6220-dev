# Changelog

本文件记录仓库的重要变更，供开源使用者了解「做了什么、为什么」。

## [Unreleased] 2026-12-17

### Added

- **`scripts/doctor.sh`（环境体检 + 自动修复）**
  - 逐项检查：工具链、`~/csky_wrapper`、工具链可执行性、Python venv（yoctools/SCons）、
    yoctools macOS patch、YoC 工作区、board 补丁（UART 注册 / CliRegion）、串口、Colima。
  - 每项输出结果与耗时，末尾汇总 `OK/FIXED/BAD` 与总耗时；完整日志写入 `/tmp/doctor.log`
    （`DOCTOR_LOG` 可覆盖）。
  - 自动修复：重建 wrapper、重装 Python 依赖、重打 yoctools patch、重新覆盖 `overlay/` 补丁；
    环境正常时约 2 秒跑完。
  - `--dry-run` 只报告不修复。
- **`scripts/install_toolchain.sh`（官方工具链自动安装）**
  - 缺失时自动下载官方 C-SKY 工具链（约 80 MB）并解压到 `$CSKY_TOOLCHAIN_DIR`
    （默认 `~/yoc_sdk/csky_toolchain`），已存在则直接跳过（幂等）。
  - 下载健壮性：最多重试 3 次，每次失败清缓存重新下载；文件 `>= 10 MB`、
    `tar tzf` 完整校验、必须包含 `bin/csky-*-gcc`；可选 `CSKY_TOOLCHAIN_SHA256` 强校验。
  - 先解压到临时目录并校验结构，再写入目标路径，失败不会留下半成品。
  - 支持 `file://` 本地包与镜像：`CSKY_TOOLCHAIN_URL=...`。
- **`scripts/gen_csky_wrapper.sh`**：wrapper 生成逻辑独立出来，`setup_env.sh` 与 `doctor.sh` 共用。
- **`scripts/env.sh` + `.env.example` + `scripts/check_env.sh`**：唯一配置源，
  优先级「环境变量 > 仓库根 `.env` > 默认值」。
- **`scripts/new_project.sh` + `templates/solution/`**：跨平台新建可编译 solution。
- **`docker/`**：Linux x86_64 可复现构建镜像（工具链挂载 `/opt/csky_toolchain`，
  `run.sh` 透传 `SERIAL_PORT`）。
- **`CHANGELOG.md`**：本文件。
- **README「安装落点与 `YOC_WORKSPACE`」**：说明工具链（`~/yoc_sdk/csky_toolchain`）、YoC 工作区
  （`YOC_WORKSPACE`，默认 `~/yoc_workspace`）、Python venv（`~/yoc_venv`）三类落点与覆盖变量；
  给出把工作区改到 `~/yoc_sdk/yoc_workspace` 的 `.env` 写法，以及旧目录不自动迁移、容器内固定
  `/yoc_workspace` 等注意事项。
- **CI 验证 `YOC_WORKSPACE` 覆盖**：新增 `setup-env-workspace` 作业，在干净 Linux runner 上把
  `YOC_WORKSPACE` 指向临时目录跑 `setup_env.sh`，并断言 `components/sdk_chip_phy6220`、
  `boards/phy6220_evb`、`solutions/helloworld` 均落在该目录、默认 `~/yoc_workspace` 未被创建。
- **flasher 自动读取仓库根 `.env`**：`tools/flasher/config.py` 启动时解析 `SERIAL_PORT` /
  `SERIAL_BAUD` 等项目配置，直接 `python3 flash_new_prim.py` 即可生效，无需先 `source env.sh`；
  已导出的环境变量优先级更高。
- **CI 与最小测试**：`.github/workflows/ci.yml`（shell 语法、shellcheck、py_compile、单元测试）；
  `tests/test_config.py` 覆盖环境变量 > `.env` > 默认值的优先级。
- **容器内整包编译**：`docker/build_solution.sh` 一次容器启动完成 build + 打包，避免逐条 SSH wrapper；
  容器内默认 `JOBS=4`。
- `.dockerignore`：避免把 SDK/board/docs 等无关目录塞进构建上下文。

### Changed

- **串口配置不再写死本地设备**：flasher 统一读 `tools/flasher/config.py`；
  `SERIAL_PORT` 未设置时自动检测唯一 USB 串口；**检测到多个串口时拒绝自动选择**，
  列出候选并提示用 `SERIAL_PORT` 指定（避免烧错板）。
- **`build_helloworld.sh` → `build.sh`**：本质是通用编译入口（`build.sh [solution]`，默认 `helloworld`）。
- **工具链位置**：由仓库内 `tools/csky_toolchain` 迁到 `~/yoc_sdk/csky_toolchain`；
  wrapper 全部改为环境变量驱动，不含任何用户绝对路径。
- **flasher 遗留脚本统一实现**：`check_flash.py` / `check_fcds.py` 复用 `recover.py` 的进下载与判定，
  `quick_check.py` 改为标准 DTR 复位时序，不再各写一套。
- **安装链路不再静默失败**：`setup_env.sh` 校验 board / `sdk_chip_phy6220` / helloworld 是否真的装上；
  `doctor.sh` 增加组件检查；`install_toolchain.sh` 默认启用官方包 SHA256 校验。
- `docker/build.sh` 需要 buildx 构建 `linux/amd64` 镜像；缺 buildx 且宿主机不是 x86_64 时直接报错
  并给出安装方法（经典构建器会忽略 `--platform`，在 Apple Silicon 上产出无法运行工具链的 arm64 镜像）。
  `DOCKER_PLATFORM` 仅用于显式覆盖。
- **Colima 统一为 aarch64 + vz + Rosetta**（`setup_env.sh` 启动参数、`doctor.sh` 提示、`docs/setup_guide.md`）：
  x86_64 工具链由 Rosetta 直接执行，比 QEMU 模拟整台 x86_64 虚拟机快；已有旧架构 VM 需先 `colima delete`。
- `scripts/env.sh` 在 macOS 只把 `~/csky_wrapper` 加进 PATH，Linux 直接用工具链 `bin/`。
- **`setup_env.sh` 的 yoc 网络操作加重试**：`yoc init` 与 `yoc install`（含 `sdk_chip_phy6220` /
  `phy6220_evb` 的别名回退）失败自动重试 3 次（共 4 次尝试，间隔 5s），应对 gitee 拉取抖动；
  用尽重试后 `yoc init` 直接失败退出，组件仍走“缺失即报错”的校验。
- **CI 缓存 `YOC_WORKSPACE`**：`setup-env-workspace` 作业用 `actions/cache@v4` 缓存
  `${{ runner.temp }}/yoc_workspace`，key 为 `yoc-workspace-<setup_env.sh 内容 hash>`；
  命中时 `setup_env.sh` 检测到 `components/` 已存在，跳过 `yoc init/install`，只刷新 board 补丁。
- **重试日志可直接排障**：`yoc_retry` 每次失败打印退出码与本次耗时，4 次全失败时附带最后一次输出的末尾
  10 行（区分超时 / 404 / 鉴权）；命令不存在（退出码 127）时不再重试，直接提示检查 `$YOC_VENV/bin/yoc`。
  实现上用 `mktemp` + `tee` 同时保留实时输出与失败回溯。
- **`yoc_retry` 终端感知**：`[ -t 1 ]` 为真（本地终端）时直连执行，保留彩色输出与进度条；只有非交互环境
  （CI / 重定向）才走 `tee` 落盘并在全失败时附末尾 10 行。TTY 模式下失败详情已实时可见，提示改为
  “（本地终端已实时输出，失败详情见上方）”，不重复打印。
- **README CI 章节补充「gitee 重试 + 工作区缓存」说明**：重试次数/间隔、失败退出行为、缓存 key 与命中效果
  （实测冷缓存 4m39s → 命中 29s，缓存包约 164 MB）。
- README 增加「开箱即用」「能力入口」「多项目、多串口同时调试」「自动化边界」等章节。

### Fixed

- **macOS 上 SCons 清空 `HOME` 导致 wrapper 找不到 SSH 配置**：wrapper 回退到 passwd 家目录。
- **`grep "KEEP (*(CliRegion))"` 误判**：BRE 中 `*` 被当量词，改用 `grep -F` 字面匹配。
- **工具链安装失败留下半成品目录**：改为临时目录解压 + 结构校验后再写入。
- **新建工程缺 `configs/gcc_csky.ld` 导致链接失败**：`new_project.sh` 自动创建指向官方 board
  链接脚本的相对 symlink（换机器/换 HOME 均可用）。
- **`recover.py` 的 bomtb 路径忽略 `YOC_WORKSPACE`**：改为从环境变量解析。
- **`check_flash.py` 会误报**：旧的复位序列进不了下载，且 boot 期望值写死 `0x1FFF2080`（官方为 `0x1FFF2084`）；
  已改为复用 `recover.py` 的 `_is_sram_vector()` 判定。
- **`quick_check.py` 复位时序错误**：RST 一直被拉低；改为 120ms DTR 脉冲后监听。
- **PHY6220 被误报 `Wrong Version!`**：ROM 版本串校验只认 `6222`，已兼容 `6220`。
- **bash 3.2 下 `$VAR（全角括号` 输出乱码/变量丢失**：macOS 自带 bash 3.2 在 UTF-8 locale
  下会把全角字符首字节吞进变量名（如 `$SOLUTION（` 被解析为未定义变量 `SOLUTION\xef`）。
  全仓改为 `${VAR}（`，涉及 `build_solution.sh`、`build.sh`、`install_toolchain.sh`、`doctor.sh`。
- **aarch64 Colima VM 下 wrapper 报 `rosetta error: failed to open elf at /lib64/ld-linux-x86-64.so.2`**：
  `gen_csky_wrapper.sh` 现在每次刷新 `colima ssh-config`（VM 重建后端口会变），并在 VM 缺 x86_64
  运行库时自动安装 `libc6/libstdc++6/libgcc-s1:amd64`。
- 仓库内不再残留写死的本地绝对路径（`/Users/...`）与本地串口设备号。

### Verified

- 删除 `~/csky_wrapper/csky-abiv2-elf-gcc` 后运行 `doctor.sh`：自动重建，`OK=9 FIXED=1 BAD=0`。
- 重建为 aarch64 + vz + Rosetta 的 Colima VM 后运行 `doctor.sh`：自动补装 VM 内 x86_64 运行库，
  最终 `OK=11 FIXED=0 BAD=0`（1.4s），`csky-abiv2-elf-gcc 6.3.0` 经 wrapper 可正常执行。
- 用 `file://` 本地包模拟全新环境：下载 → 校验（76 MB）→ 解压 → 安装（332 MB）→ `build.sh` 通过。
- 异常包测试：18 字节假包、11 MB 全零文件均在重试 3 次后被拒绝，且不创建目标目录。
- 串口解析四种场景实测：仅 `.env` → 使用 `.env`；环境变量 + `.env` → 环境变量优先；
  无 `.env` 且多串口 → 拒绝并列出候选；模拟单串口 → 自动使用。
- 实机 `recover.py check`（未导出环境变量，仅靠 `.env`）：正确连上 `BG03H6FY`，
  `Chip Reset Ok`，bomtb / boot / FCDS 分区检查全部正常。
- 容器链路实测（Apple Silicon + colima aarch64/Rosetta，干净环境：删除镜像 + prune 构建缓存后重来）：
  `buildx` 构建 `linux/amd64` 镜像 39s（镜像内 `uname -m` = `x86_64`，`csky-elfabiv2-gcc 6.3.0` 可执行）；
  `new_project.sh docker_e2e` 新建工程后 `docker/build_solution.sh docker_e2e` 69s 完成编译 + objcopy，
  产出 78,928 字节 `yoc_new.bin`（md5 `369857601b4e52a9d9760097f9d6495e`），两步退出码均为 0。
- `YOC_WORKSPACE` 覆盖实测（`YOC_WORKSPACE=$HOME/yoc_sdk/yoc_workspace bash scripts/setup_env.sh`）：
  工具链/官方组件/solutions 全部落在 `~/yoc_sdk/yoc_workspace`（324 MB），board 补丁写入新路径，
  `check_env.sh` 为 `OK=6 BAD=0`；同一配置写进 `.env` 亦生效；不设变量时仍解析为 `~/yoc_workspace`。
- 删除该临时工作区后，默认 `~/yoc_workspace` 经 `bash scripts/build.sh helloworld` 验证可用：
  `== BUILD EXIT 0`（约 3.5 分钟），`yoc.elf` 正常生成。
- CI `setup-env-workspace` 首次运行通过（`e46121b`，13m42s）：`YOC_WORKSPACE` 指向
  `/home/runner/work/_temp/yoc_workspace`，组件全部落在该目录、默认 `~/yoc_workspace` 未被创建，
  `check_env.sh` 为 `OK=5 BAD=0`；`yoc init` 从 gitee 拉取索引耗时约 11 分钟。