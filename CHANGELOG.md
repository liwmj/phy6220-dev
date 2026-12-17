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
- **flasher 自动读取仓库根 `.env`**：`tools/flasher/config.py` 启动时解析 `SERIAL_PORT` /
  `SERIAL_BAUD` 等项目配置，直接 `python3 flash_new_prim.py` 即可生效，无需先 `source env.sh`；
  已导出的环境变量优先级更高。

### Changed

- **串口配置不再写死本地设备**：flasher 统一读 `tools/flasher/config.py`；
  `SERIAL_PORT` 未设置时自动检测唯一 USB 串口；**检测到多个串口时拒绝自动选择**，
  列出候选并提示用 `SERIAL_PORT` 指定（避免烧错板）。
- **`build_helloworld.sh` → `build.sh`**：本质是通用编译入口（`build.sh [solution]`，默认 `helloworld`）。
- **工具链位置**：由仓库内 `tools/csky_toolchain` 迁到 `~/yoc_sdk/csky_toolchain`；
  wrapper 全部改为环境变量驱动，不含任何用户绝对路径。
- `scripts/env.sh` 在 macOS 只把 `~/csky_wrapper` 加进 PATH，Linux 直接用工具链 `bin/`。
- README 增加「开箱即用」「能力入口」「多项目、多串口同时调试」「自动化边界」等章节。

### Fixed

- **macOS 上 SCons 清空 `HOME` 导致 wrapper 找不到 SSH 配置**：wrapper 回退到 passwd 家目录。
- **`grep "KEEP (*(CliRegion))"` 误判**：BRE 中 `*` 被当量词，改用 `grep -F` 字面匹配。
- **工具链安装失败留下半成品目录**：改为临时目录解压 + 结构校验后再写入。
- **新建工程缺 `configs/gcc_csky.ld` 导致链接失败**：`new_project.sh` 自动创建指向官方 board
  链接脚本的相对 symlink（换机器/换 HOME 均可用）。
- **`recover.py` 的 bomtb 路径忽略 `YOC_WORKSPACE`**：改为从环境变量解析。
- 仓库内不再残留写死的本地绝对路径（`/Users/...`）与本地串口设备号。

### Verified

- 删除 `~/csky_wrapper/csky-abiv2-elf-gcc` 后运行 `doctor.sh`：自动重建，`OK=9 FIXED=1 BAD=0`。
- 用 `file://` 本地包模拟全新环境：下载 → 校验（76 MB）→ 解压 → 安装（332 MB）→ `build.sh` 通过。
- 异常包测试：18 字节假包、11 MB 全零文件均在重试 3 次后被拒绝，且不创建目标目录。
- 串口解析四种场景实测：仅 `.env` → 使用 `.env`；环境变量 + `.env` → 环境变量优先；
  无 `.env` 且多串口 → 拒绝并列出候选；模拟单串口 → 自动使用。
- 实机 `recover.py check`（未导出环境变量，仅靠 `.env`）：正确连上 `BG03H6FY`，
  `Chip Reset Ok`，bomtb / boot / FCDS 分区检查全部正常。