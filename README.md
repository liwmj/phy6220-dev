# PHY6220 YoC Devkit

一套面向 **PHY6220（C-SKY CK802 BLE SoC）** 的 macOS / Linux 开发、构建、烧录与量产工具箱。
仓库只包含**自研工具与文档**；官方 YoC SDK、板级包、C-SKY 工具链由脚本自动安装，不随仓库分发。

## 特性

- **一条命令起步**：`scripts/doctor.sh` 体检 + 自动安装/修复（工具链、wrapper、Python 依赖、YoC 工作区、board 补丁）。
- **一键构建**：`scripts/build.sh` / `scripts/make_prim_from_elf.sh` 生成可烧 `yoc_new.bin`。
- **全自动烧录**：`tools/flasher/flash_new_prim.py`
  - 软入口：APP 内 `AT+REBOOT` + `TM` 高，**不接 DTR 也能烧**；
  - 硬兜底：DTR 脉冲复位；
  - 支持 `--force soft|hard`，全程带耗时/状态日志。
- **量产工具**：FCDS/MAC 写入（`write_fcds.py`）、擦除保护（`fcds_guard.py`）、分区检查与恢复（`check_flash.py` / `recover.py`）。
- **新建工程脚手架**：`scripts/new_project.sh <name>`。

## 开箱即用

新用户的第一条命令就是它——缺什么补什么（缺工具链会自动下载官方包，约 80 MB）：

```bash
git clone https://github.com/liwmj/phy6220-dev.git
cd phy6220-dev

bash scripts/doctor.sh          # 体检 + 自动安装/修复；每个检查项打印结果与耗时
```

然后即可编译、烧录：

```bash
cp .env.example .env            # 可选：改串口等项目默认值（.env 不入库）
bash scripts/build.sh           # 默认编译 helloworld；也可 build.sh myapp
bash scripts/make_prim_from_elf.sh
cd tools/flasher
SERIAL_PORT=/dev/cu.usbserial-XXXX python3 flash_new_prim.py
```

> `doctor.sh` 默认把完整日志写到 `/tmp/doctor.log`（`DOCTOR_LOG=...` 可改）。

### 自动化边界（哪些真的会自动装）

| 依赖 | 处理方式 |
|---|---|
| C-SKY 工具链 | **自动下载官方包并解压**到 `~/yoc_sdk/csky_toolchain`；下载不完整/损坏会清缓存重试 3 次；可用 `CSKY_TOOLCHAIN_URL` 换镜像、`CSKY_TOOLCHAIN_SHA256` 强校验 |
| macOS Colima + Python 3.11 | `setup_env.sh` 用 Homebrew 安装并启动 Colima；**前提是已装 Homebrew** |
| Python venv + yoctools + SCons | 自动创建并安装、打 macOS 兼容 patch |
| YoC SDK / board / solutions | 自动 `yoc init` + `yoc install` |
| 官方 board 补丁（UART/CliRegion） | 自动用 `overlay/` 覆盖（幂等） |
| 工具链 wrapper（macOS） | 自动生成到 `~/csky_wrapper` |
| Colima 未启动 | 只给启动命令（不做耗时/重操作） |
| 原生 Windows | **未验证**；请用 WSL2（等同 Linux x86_64）或 `docker/` |

### 安装落点与 `YOC_WORKSPACE`

脚本装的东西都在仓库之外，共三类：

| 内容 | 默认位置 | 覆盖变量 |
|---|---|---|
| C-SKY 工具链 | `~/yoc_sdk/csky_toolchain` | `CSKY_TOOLCHAIN_DIR` |
| YoC 工作区（官方 SDK、板级包、solutions） | `~/yoc_workspace/{components,boards,solutions}` | `YOC_WORKSPACE` |
| Python venv（yoctools / SCons） | `~/yoc_venv` | `YOC_VENV` |

想把工作区也收到 `~/yoc_sdk` 下（工具链和 SDK 同一个根，便于整体备份、迁移、清理），在仓库根 `.env` 写一行：

```bash
YOC_WORKSPACE=$HOME/yoc_sdk/yoc_workspace
```

然后重跑安装，落点就变成：

```bash
bash scripts/setup_env.sh
# ✓ ~/yoc_sdk/csky_toolchain
# ✓ ~/yoc_sdk/yoc_workspace/components/sdk_chip_phy6220
# ✓ ~/yoc_sdk/yoc_workspace/boards/phy6220_evb
# ✓ ~/yoc_sdk/yoc_workspace/solutions/<name>
```

- `scripts/env.sh` 是唯一配置源（优先级 **环境变量 > 仓库根 `.env` > 默认值**），`setup_env.sh` / `doctor.sh` /
  `new_project.sh` / `build.sh` / `docker/build_solution.sh` / `smoke_test.sh` 全部读同一个值，改一处即可。
- 目标目录不存在时 `setup_env.sh` 会重新 `yoc init` + `yoc install`；已存在时只做校验和补丁。
- 旧的 `~/yoc_workspace` **不会**自动迁移；确认新目录能正常编译后再自行删除。
- 容器里 `YOC_WORKSPACE` 固定为 `/yoc_workspace`（`docker/` 脚本负责挂载宿主机目录过去）。

## 能力入口

日常只需要这些入口；`env.sh` / `config.py` / `apply_yoc_patches.sh` / `patch_yoctools.py` / `gen_csky_wrapper.sh` / `install_toolchain.sh` 等属于内部实现，由入口自动调用，不用手动执行。

| 场景 | 入口 | 说明 |
|---|---|---|
| 环境体检/自愈 | `bash scripts/doctor.sh [--dry-run]` | 检查并自动修复；`--dry-run` 只看不改 |
| 全量安装/重装 | `bash scripts/setup_env.sh` | Colima、Python 依赖、工具链、YoC 工作区、补丁 |
| 只读检查 | `bash scripts/check_env.sh` | 打印最终生效配置 + 依赖项 |
| 新建工程 | `bash scripts/new_project.sh <name>` | 从 `templates/` 生成 `~/yoc_workspace/solutions/<name>` |
| 编译 | `bash scripts/build.sh [solution]` | 默认 `helloworld`，产物 `yoc.elf` |
| 打包固件 | `bash scripts/make_prim_from_elf.sh` | `yoc.elf` → `yoc_new.bin` |
| 烧录 | `cd tools/flasher && python3 flash_new_prim.py [监听秒数] [--force soft\|hard]` | boot + prim + 回 APP |
| 进下载诊断 | `python3 enter_download.py [--force soft\|hard] [--test-fallback]` | 单独验证软/硬入口 |
| 只烧 boot | `python3 write_boot.py [bin]` | 只擦写 `0x9000` 扇区 |
| 分区检查 | `python3 check_flash.py` | boot/prim/bomtb/FCDS 概况 |
| 断电恢复 | `python3 recover.py check\|boot\|bomtb\|all\|erase` | 分区体检与修复 |
| 串口终端 | `python3 uart_listen.py [baud]` | 交互式查看输出 |
| 复位监听 | `python3 reset_and_listen.py [秒数]` | DTR 复位后监听 |
| 写 MAC/FCDS | `python3 write_fcds.py <MAC>` | 量产写入（加 `--yes` 跳过确认） |
| 校验 FCDS | `python3 check_fcds.py` | 读回比对 |
| 新板首检 | `python3 check_new_board.py` | 进下载 + FCDS/bomtb 现状 |
| FCDS 迁移 | `python3 fcds_transfer.py backup\|restore <file>` | 跨板备份/恢复校准 |
| Docker 构建 | `bash docker/build.sh` | 构建 `phy6220-yoc` 镜像 |
| Docker 运行 | `bash docker/run.sh [串口设备]` | 挂载仓库/工作区/工具链，透传 `SERIAL_PORT` |

> **烧录前注意**：系统里插了多个 USB 串口（下载器、调试口、多块板）时，flasher **不会自动猜端口**——
> 会列出候选并直接退出，避免烧错板。用 `SERIAL_PORT=/dev/cu.usbserial-XXXX python3 flash_new_prim.py`
> 临时指定，或把 `SERIAL_PORT` 写进仓库根 `.env` 作为项目默认值
> （优先级：环境变量 > `.env` > 唯一串口自动检测）。详见[多项目、多串口同时调试](#多项目多串口同时调试)。

## 多项目、多串口同时调试

配置只有一个入口：`scripts/env.sh`，优先级 **环境变量 > 仓库根 `.env` > 默认值**。
flasher 所有脚本统一从 `tools/flasher/config.py` 读取串口：没设 `SERIAL_PORT` 且系统只有一个 USB 串口时自动使用它；检测到多个时会提示必须指定。

**一块板、一个项目**（把端口写进项目默认值）：

```bash
cd phy6220-dev
cp .env.example .env
# 只接一块板时可留空（自动检测唯一串口）；固定端口就取消注释并填写：
# SERIAL_PORT=/dev/cu.usbserial-XXXX
cd tools/flasher && python3 flash_new_prim.py
```

**两块板同时调**（两个终端，各自带端口，互不影响）：

```bash
ls /dev/cu.usbserial-*                 # 先确认两块板的设备名
# 终端 A
cd phy6220-dev/tools/flasher
SERIAL_PORT=/dev/cu.usbserial-AAA python3 flash_new_prim.py
# 终端 B
cd phy6220-dev/tools/flasher
SERIAL_PORT=/dev/cu.usbserial-BBB python3 flash_new_prim.py
```

### 多个串口时，为什么不会自动选

自动检测只认「系统上恰好一个 USB 串口」。插着下载器、调试串口、其他板子时，猜错端口等于烧错板，
所以 `config.py` 会**直接拒绝**并列出候选（随后退出，不碰任何设备）：

```
[config] 检测到多个串口，请用 SERIAL_PORT 指定: /dev/cu.usbserial-0001, /dev/cu.usbserial-BG03H6FY
Error: Open , 115200 baud! Error: [Errno 2] could not open port : ...
```

指定端口有三种方式，优先级 **环境变量 > 仓库根 `.env` > 自动检测**：

| 方式 | 写法 | 适用场景 |
|---|---|---|
| 临时（本次命令） | `SERIAL_PORT=/dev/cu.usbserial-AAA python3 flash_new_prim.py` | 同时调多块板、借用别人的板 |
| 项目默认 | 仓库根 `.env` 写 `SERIAL_PORT=/dev/cu.usbserial-AAA` | 这个项目固定用某块板 |
| 当前终端 | `export SERIAL_PORT=/dev/cu.usbserial-AAA` | 一个终端长时间只操作同一块板 |

> flasher 启动时会自动读取仓库根 `.env`（不需要 `source env.sh`）；shell 里已 `export` 的变量始终优先。

同一套覆盖方式适用于所有工具，例如：

```bash
SERIAL_PORT=/dev/cu.usbserial-AAA python3 uart_listen.py        # 看 A 板输出
SERIAL_PORT=/dev/cu.usbserial-BBB python3 recover.py check      # 体检 B 板
SERIAL_PORT=/dev/cu.usbserial-BBB python3 write_fcds.py 11:22:33:44:55:66 --yes
```

**多个项目（各自 clone）同时开发**：每个仓库的 `.env` 各写自己的默认串口即可；
多个项目共用同一个 `~/yoc_workspace` 没问题，solution 按名字区分：

```bash
bash scripts/build.sh myapp            # 编译 ~/yoc_workspace/solutions/myapp
bash scripts/build.sh helloworld       # 编译官方示例
```

**临时一次性覆盖**（CI / 借别人的板）：

```bash
SERIAL_PORT=/dev/cu.usbserial-CCC JOBS=1 bash scripts/build.sh
SERIAL_PORT=/dev/cu.usbserial-CCC python3 tools/flasher/flash_new_prim.py
```

> 注意：同一个串口不要同时被两个进程占用；换板时只改变量、不要改代码。

## Docker 与加速构建

```bash
bash docker/build.sh                                   # 构建镜像 phy6220-yoc
bash docker/run.sh /dev/ttyUSB0                        # 交互式容器（含烧录串口）
```

**macOS 加速构建（推荐）**：一次容器启动内完成整包编译，避免每个 gcc/ar 调用都走 SSH wrapper：

```bash
bash docker/build_solution.sh            # 默认 helloworld
bash docker/build_solution.sh myapp      # 指定 solution；产出 yoc_new.bin
```

工具链不打进镜像，脚本会把 `$CSKY_TOOLCHAIN_DIR` 挂到 `/opt/csky_toolchain`；官方工具链是 x86_64 Linux，
因此镜像必须是 `linux/amd64`（`DOCKER_PLATFORM=` 可覆盖）。

### 前置：Docker 需要 buildx 插件

`docker/build.sh` 依赖 `docker buildx` 来指定镜像架构。**没有 buildx 时经典构建器会忽略 `--platform`**，
在 Apple Silicon 上会静默构建出 arm64 镜像——镜像能启动，但容器内的 x86_64 工具链会报
`rosetta error: failed to open elf at /lib64/ld-linux-x86-64.so.2`。因此脚本检测不到 buildx 时会直接报错退出
（仅在 x86_64 Linux 宿主机上允许回退经典构建器）。

安装与验证：

```bash
# macOS（Homebrew）
brew install docker-buildx
mkdir -p ~/.docker/cli-plugins
ln -sfn "$(brew --prefix)/opt/docker-buildx/bin/docker-buildx" ~/.docker/cli-plugins/docker-buildx

# Linux（Debian/Ubuntu）
sudo apt-get install docker-buildx-plugin

# 验证（应输出版本号）
docker buildx version
docker buildx ls        # 能看到 colima/default builder
```

> 首次使用 buildx 会在当前 Docker 上下文中创建 builder；colima 用户无需额外配置。

## 质量保障

```bash
python3 -m unittest discover -s tests -v     # config/.env 优先级等纯逻辑测试
bash -n scripts/*.sh                         # shell 语法
bash scripts/smoke_test.sh                   # 冒烟：.env / 环境变量 / 多串口拒绝自动选择
bash scripts/smoke_test.sh --all             # 追加实机（FCDS/串口输出）与 Docker 端到端
```

CI（`.github/workflows/ci.yml`）在每次 push/PR 跑两个作业：

- `lint-and-test`：shell 语法、shellcheck（error 级）、`py_compile`、单元测试、`smoke_test.sh` 配置解析部分；
- `setup-env-workspace`：把 `YOC_WORKSPACE` 指向 runner 临时目录跑 `setup_env.sh`，断言官方组件落在该目录、
  默认 `~/yoc_workspace` 未被创建（验证配置变量在 CI 环境同样生效）。

`setup-env-workspace` 依赖 gitee（`yoc init` / `yoc install`），海外 runner 上既慢又容易抖，因此做了两层兜底：

1. **gitee 抖动重试**：`setup_env.sh` 里 `yoc init` 与 `yoc install` 失败自动重试 3 次（首次 + 3 次重试 = 共 4 次尝试，
   间隔 5s）。每次失败打印退出码与本次耗时；4 次全失败时再打印最后一次输出的末尾 10 行，便于区分超时 / 404 /
   认证问题。命令不存在（退出码 127）时不重试，直接提示检查 `yoc` 是否已安装。`yoc init` 用尽重试后脚本以
   退出码 1 终止（日志末尾会明确写“✗ yoc init 失败（检查网络 / git 配置）”）；组件安装失败则由后面的
   “缺失即报错”校验兜住。
2. **工作区缓存**：`actions/cache@v4` 缓存 `${{ runner.temp }}/yoc_workspace`，key 为
   `yoc-workspace-<setup_env.sh 内容 hash>`。命中后 `setup_env.sh` 检测到 `components/` 已存在，只走
   “✓ YoC 工作区已存在”，**跳过 `yoc init` / `yoc install`**，仅重新覆盖 board 补丁（实测冷缓存 4m39s → 命中 29s，
   缓存包约 164 MB）。key 跟随 `setup_env.sh` 变化，改脚本后下一次会冷跑一次再重新缓存。

## 环境要求

- **macOS（Apple Silicon）**：Homebrew + Colima + Rosetta 2（脚本自动配置 Colima，Homebrew 需自备）。
- **Linux x86_64**：Python 3.11 + C-SKY 工具链（脚本自动下载；或使用 `docker/`）。
- **Windows**：建议 WSL2 或 Docker（原生未验证）。
- USB-TTL 接线：`DTR→RST`，`RTS→TM`（TM 内部弱下拉，悬空跑 APP）。

## 目录结构

```
phy6220-dev/
├── scripts/          # 环境/构建/补丁/脚手架
├── tools/flasher/    # 烧录、量产、串口工具（自研）
├── overlay/          # 对官方 board 的最小补丁（board_uart.c / gcc_csky.ld）
├── templates/        # 新建 solution 的模板
├── docker/           # 可复现的 Linux 构建镜像
├── firmware/         # 裸机示例（hello_world）
├── docs/             # 文档
└── NOTICE            # 第三方来源说明
```

> **本仓库不包含**：官方 C-SKY 工具链（安装到 `~/yoc_sdk/csky_toolchain`）、YoC 工作区（`YOC_WORKSPACE`，默认 `~/yoc_workspace`，官方 SDK/板级包由 `yoc install` 获取）、`~/csky_wrapper`（自动生成）、`docs/*.pdf`、`tools/flasher/archive/`（bring-up 诊断留档）。

## 烧录机制（简要）

`enter_download.py` 进入下载模式：
1. 软入口：`RTS=False(TM 高)` + APP 内 `AT+REBOOT` 软复位 → ROM 采样到 TM 高 → `cmd>>:`（可多轮重试，无需 DTR）。
2. 硬兜底：软入口全失败 → `RTS=False` + DTR 脉冲复位。
3. `--force soft` 只走软入口；`--force hard` 直接硬复位。

`return_to_app`：bootloader `reset ` 命令回 APP，失败再 DTR 兜底。

## 工程量产

见 [docs/production.md](docs/production.md)：Flash 分区布局、FCDS 结构、MAC 地址分配（自生成/购买 OUI）、量产烧录流程、批量产线操作、校验与排障。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/setup_guide.md](docs/setup_guide.md) | 环境、编译、烧录、建工程、已知问题 |
| [docs/architecture.md](docs/architecture.md) | 官方 vs 私有分层、配置体系、升级影响 |
| [docs/flasher_tools.md](docs/flasher_tools.md) | 烧录脚本作用、软/硬入口、日志格式 |
| [docs/production.md](docs/production.md) | 量产手册（分区/MAC/产线流程/排障） |
| [CHANGELOG.md](CHANGELOG.md) | 重要变更记录 |

## License

主体代码 Apache License 2.0，详见 [LICENSE](LICENSE) 与 [NOTICE](NOTICE)。
`tools/flasher/phy6220_flash.py` 派生自 pvvx 的 `rdwr_phy62x2.py`；官方 SDK/工具链版权归各自所有者。

## 免责声明

固件烧录/擦写有变砖风险，FCDS 为出厂校准区请勿随意擦除。请自行备份并谨慎操作。