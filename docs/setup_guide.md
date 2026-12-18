# PHY6220 macOS 开发环境搭建指南

## 1. 芯片概述

### PHY6220 vs PHY6222

| 特性 | PHY6220 | PHY6222 |
|------|---------|---------|
| CPU 核心 | C-SKY CK802 (32位) | ARM Cortex-M0 (32位) |
| 架构 | C-SKY v2 | ARMv6-M |
| 开发框架 | YoC (Yocto on Chip) | Phyplus SDK |
| 编译器 | csky-elfabiv2-gcc | arm-none-eabi-gcc |
| IDE | CDK / YoC CLI | Keil MDK |
| BLE | 5.0 | 5.0 |
| Flash | 内置 512KB SPI Flash | 内置 512KB SPI Flash |
| SRAM | 128KB | 128KB |

**PHY6220 使用平头哥（T-Head）的 C-SKY 架构，不是 ARM。** 工具链和 SDK 与 PHY6222 完全不同。

### 厂商关系

- **奉加微（Phyplus）**：PHY6220 芯片设计公司
- **平头哥（T-Head / 阿里）**：提供 C-SKY CPU 核、YoC 框架、CSKY 工具链

---

## 2. macOS 环境准备

### 2.1 安装 Colima（aarch64 VM + Rosetta）

CSKY 工具链是 x86_64 Linux 二进制，在 ARM64 Mac 上用 aarch64 VM + Rosetta 2 执行
（比 QEMU 模拟整台 x86_64 虚拟机快很多）。

```bash
# 安装 Colima 和 Docker CLI
brew install colima docker docker-compose

# 启动 aarch64 VM（启用 Rosetta 2）
colima start --arch aarch64 --cpu 4 --memory 4 --disk 20 --vm-type vz --vz-rosetta

# 验证
colima ssh -- uname -m  # 应输出 aarch64
```

> VM 的架构创建后不能修改；如果已有旧 VM（比如 x86_64），先 `colima stop && colima delete` 再启动。

### 2.2 VM 内 x86_64 运行库（脚本自动安装）

aarch64 VM 通过 Rosetta 执行 x86_64 工具链，VM 内必须有 x86_64 的 `ld-linux-x86-64.so.2`
与 glibc。`scripts/gen_csky_wrapper.sh`（`setup_env.sh` / `doctor.sh` 都会调用）检测缺失时会自动执行
（lima 镜像的 apt 源是 `ports.ubuntu.com`，只有 arm64 包，所以脚本会先把 arm64 源 pin 住、再补一个 amd64 源）：

```bash
colima ssh -- sudo sh -c '
  . /etc/os-release
  sed -i "/^Types: deb$/a Architectures: arm64" /etc/apt/sources.list.d/ubuntu.sources
  printf "deb [arch=amd64] http://archive.ubuntu.com/ubuntu %s main\ndeb [arch=amd64] http://archive.ubuntu.com/ubuntu %s-updates main\n" \
    "$VERSION_CODENAME" "$VERSION_CODENAME" > /etc/apt/sources.list.d/amd64-archive.list
  dpkg --add-architecture amd64
  apt-get update -qq
  apt-get install -y -qq libc6:amd64 libstdc++6:amd64 libgcc-s1:amd64'
```

手工验证：

```bash
colima ssh -- ls -l /lib64/ld-linux-x86-64.so.2   # 应存在
```

> 若想绕过 wrapper、在**宿主机**直接运行 x86_64 工具链，才需要自建 `~/x86_64-rootfs` 并软链到宿主机
> `/lib64`；容器构建用的 amd64 镜像内自带 x86_64 根文件系统，也无需此步骤。

### 2.3 生成 SSH 配置

```bash
# Colima 启动后生成 SSH 配置
colima ssh-config > ~/.colima/colima_ssh_config
```

---

## 3. CSKY 工具链

### 3.1 工具链位置

默认安装位置：`~/yoc_sdk/csky_toolchain/bin/`（与 `~/yoc_sdk` 下其他官方资产放一起，不放在仓库内；可用 `CSKY_TOOLCHAIN_DIR` 覆盖）

> 缺失时 `scripts/setup_env.sh` / `scripts/doctor.sh` 会**自动下载官方包**（约 80 MB）并解压；可用 `CSKY_TOOLCHAIN_URL` 指向镜像或本地文件。

```
~/yoc_sdk/csky_toolchain/bin/
├── csky-abiv2-elf-gcc         # C 编译器 (v6.3.0)，SCons 用这个名字
├── csky-elfabiv2-gcc          # 同一套工具的另一种命名（官方包内两者都有）
├── csky-abiv2-elf-ld          # 链接器
├── csky-abiv2-elf-objcopy     # 格式转换
├── csky-abiv2-elf-objdump     # 反汇编
├── csky-abiv2-elf-as          # 汇编器
└── csky-abiv2-elf-gdb         # 调试器
```

### 3.2 Wrapper 脚本（macOS → Linux VM）

工具链是 x86_64 Linux 二进制，需要 wrapper 脚本通过 SSH 在 Colima VM 中执行。wrapper 由 `scripts/setup_env.sh` 自动生成到 `~/csky_wrapper`，内容不含任何硬编码用户路径：

```bash
#!/bin/bash
# ~/csky_wrapper/csky-abiv2-elf-gcc
: "${HOME:=$(eval echo "~$(id -un)")}"   # SCons 等调用方可能清空 HOME
: "${CSKY_TOOLCHAIN_DIR:=$HOME/yoc_sdk/csky_toolchain}"
: "${COLIMA_SSH_CONFIG:=$HOME/.colima/colima_ssh_config}"
: "${QEMU_LD_PREFIX:=$HOME/x86_64-rootfs}"
export QEMU_LD_PREFIX
TOOL_NAME=$(basename "$0")
CWD="$(pwd)"
cmd="cd '$CWD' && exec '$CSKY_TOOLCHAIN_DIR/bin/$TOOL_NAME'"
for arg in "$@"; do
    esc=${arg//\'/\'\\\'\'}
    cmd="$cmd '$esc'"
done
exec ssh -F "$COLIMA_SSH_CONFIG" colima "$cmd"
```

重新生成（会按 `CSKY_TOOLCHAIN_DIR` 更新所有 wrapper）：

```bash
bash scripts/setup_env.sh
```

`scripts/env.sh` 在 macOS 上自动把 `~/csky_wrapper` 加入 PATH（Linux 上则直接用 `$CSKY_TOOLCHAIN_DIR/bin`），无需手改 `~/.zshrc`。

### 3.3 验证工具链

```bash
bash scripts/check_env.sh          # 打印解析后的配置并逐项检查
bash scripts/doctor.sh             # 体检并可自动修复（wrapper/patch/依赖）
csky-abiv2-elf-gcc --version
# csky-abiv2-elf-gcc (T-HEAD C-SKY Tools V3.10.29 ...) 6.3.0
```

---

## 4. YoC SDK

### 4.1 安装 YoC 工具

```bash
# 创建 Python 虚拟环境（Python 3.11）
python3.11 -m venv ~/yoc_venv
source ~/yoc_venv/bin/activate

# 安装 yoctools（本机实测 2.1.11 可用）
pip install yoctools==2.1.11

# (1) 归档兼容 patch：macOS ranlib 会破坏 CSKY 的 .a
python3 phy6220-dev/scripts/patch_yoctools.py

# (2) SCons 引擎修复（关键！否则 import SCons 直接失败）
#     症状：scons 报 "No module named SCons"，或 site-packages 里是嵌套的 scons/SCons 布局
pip install "scons==3.1.2"
# 若 SCons 装在 site-packages/scons/SCons 子目录，用 .pth 把该目录加进 sys.path：
echo "$HOME/yoc_venv/lib/python3.11/site-packages/scons" \
  > "$HOME/yoc_venv/lib/python3.11/site-packages/scons_engine.pth"
python -c "import SCons; print('SCons', SCons.__version__)"   # 应输出 3.1.2

# (3) 运行 scons 前务必 source 本 venv
#     scons 脚本 shebang 是 /usr/bin/env python，不激活会跑到 Homebrew Python 上找错 site-packages
```

### 4.2 初始化 YoC 工作空间

```bash
mkdir -p ~/yoc_workspace
cd ~/yoc_workspace

# 克隆 YoC 组件
yoc init
yoc install chip_phy6220
yoc install board_phy6220_evb
yoc install helloworld
```

工作空间结构：
```
~/yoc_workspace/
├── components/
│   ├── chip_phy6220/      # 芯片驱动
│   └── drivers/           # CSI 驱动
├── boards/
│   └── phy6220_evb/       # 板级支持
│       ├── bootimgs/      # 预编译 boot 固件
│       │   ├── boot       # 官方 boot (32052 bytes)
│       │   ├── boot.elf   # boot ELF (可反汇编)
│       │   └── bomtb      # Boot 内存表
│       └── include/       # 板级配置
└── solutions/
    └── helloworld/        # 示例应用
```

---

## 5. 硬件连接

### 5.1 USB-TTL 接线

```
USB-TTL          PHY6220
────────         ───────
VCC  ──────────  VCC (3.3V)
GND  ──────────  GND
RX   ──────────  TX (Pin 5)
TX   ──────────  RX (Pin 6)
DTR  ──────────  RST (复位，低有效)
RTS  ──────────  TM  (模式选择)
```

> 接线以本工程实测为准：**DTR→RST，RTS→TM**。TM 是芯片内部弱下拉，悬空默认跑 APP；只有把 TM 拉高才进下载。若只接 TX/RX/GND（不接 DTR/RTS），板上电就跑 APP，只能看输出、不能自动烧录/复位。

### 5.2 TM / RST 引脚逻辑

| pyserial | RTS 引脚(→TM) | TM 电平 | 启动模式 |
|----------|---------------|---------|----------|
| `rts=True`  | LOW  | GND | 正常启动 APP |
| `rts=False` | HIGH | VDD | UART 下载模式 |

| pyserial | DTR 引脚(→RST) | 动作 |
|----------|----------------|------|
| `dtr=True → dtr=False` | LOW→HIGH | 复位脉冲：先拉低复位，再释放启动 |

- **复位**：DTR 脉冲即可，无需手动拔 3.3V。
- **进下载（需 DTR）**：`rts=False`(TM 高) + DTR 复位脉冲。
- **进下载（不接 DTR，软入口）**：`rts=False`(TM 高) + APP 内 `AT+REBOOT` 软复位 → 复位瞬间 ROM 采到 TM 高 → `cmd>>:`（详见 `docs/flasher_tools.md`）。

### 5.3 波特率

| 模式 | 波特率 | 说明 |
|------|--------|------|
| 下载模式 | 115200 | ROM 下载协议 |
| 正常启动 | 115200 | 固件 UART 输出 |

---

## 6. 编译固件

### 6.1 编译 YoC helloworld

```bash
cd ~/yoc_workspace/solutions/helloworld
source ~/yoc_venv/bin/activate
export PATH="$HOME/csky_wrapper:$PATH"

# 必须 -j1：并发构建会让 Colima 的 SSH(ControlMaster) 崩溃，并导致 sec_crypto 归档写坏
scons --board=phy6220_evb -j1

# 生成可烧录镜像（macOS 上直接用 objcopy，绕过 aft_build/product）
csky-abiv2-elf-objcopy -O binary yoc.elf yoc_new.bin
```

> 封装脚本：`scripts/build.sh`（编译任意 solution）+ `scripts/make_prim_from_elf.sh`（objcopy 出 `yoc_new.bin` 并打印头部/校验 UART 注册）。
>
> **macOS 打包限制**：官方 `aft_build.sh` 依赖 `configs/product`（x86_64 Linux ELF）且 `ls *.elf` 会误匹配遗留 `test_*.elf`，在 macOS 上无法直接跑；因此本工程烧录不走 `product` 打包，而是 `boot` + `prim(yoc_new.bin)` 分两块直接烧。

### 6.2 编译最小固件（裸机）

```bash
# 汇编
csky-elfabiv2-gcc -c -mcpu=ck802 -nostdlib firmware/hello_world.S -o hello_world.o

# 链接
csky-elfabiv2-ld -T firmware/hello_world.ld hello_world.o -o hello_world.elf

# 转 bin
csky-elfabiv2-objcopy -O binary hello_world.elf hello_world.bin
```

### 6.3 打包镜像（通过 VM）

```bash
ssh -F ~/.colima/colima_ssh_config colima \
    "cd $(pwd) && product image -o generated/total_image.hex ..."
```

---

## 7. 烧录固件

### 7.1 烧录 boot 固件（推荐方式）

使用 `write_boot.py` 脚本，只擦除 boot 扇区（0x9000），不影响 bomtb 等其他分区：

```bash
python3 tools/flasher/write_boot.py firmware/hello_world.bin
```

脚本自动完成：连接 → 擦除 0x9000 扇区 → 写入固件 → 验证 → 测试输出。

### 7.2 手动烧录（需理解风险）

如果需要手动操作，可以用 phy6220_flash.py，但**注意不要用 `-e` 标志**：

```bash
# 先转 hex（如果还没有）
python3 tools/flasher/bin2hex.py firmware/hello_world.bin firmware/hello_world.hex

# 烧录（不用 -e，避免擦除 bomtb）
python3 tools/flasher/phy6220_flash.py --tm --raw \
    -p /dev/cu.usbserial-XXXX \
    -r wh firmware/hello_world.hex
```

**警告**：`-e` 标志会触发 "Erase Flash work area"，可能擦除 bomtb（0x2000）分区，
导致芯片无法启动。

### 7.3 断电恢复与分区修复

烧录中途断电或误用 `-e` 标志可能导致 bomtb/boot 分区损坏，芯片无法启动。
使用 `recover.py` 工具恢复：

```bash
# 1. 检查 flash 分区状态
python3 tools/flasher/recover.py check

# 2. 如果 bomtb 损坏，单独恢复
python3 tools/flasher/recover.py bomtb

# 3. 如果 boot 损坏，单独恢复
python3 tools/flasher/recover.py boot firmware/hello_world.bin

# 4. 如果全部损坏，一键恢复 bomtb + boot
python3 tools/flasher/recover.py all firmware/hello_world.bin
```

recover.py 命令一览：

| 命令 | 用途 |
|------|------|
| `check` | 检查 bomtb/boot/FCDS 分区数据完整性 |
| `bomtb` | 恢复 bomtb 分区（从 YoC SDK 的 bootimgs/bomtb） |
| `boot [binfile]` | 恢复 boot 固件（默认用 firmware/hello_world.bin） |
| `all [binfile]` | 恢复 bomtb + boot，并自动测试输出 |
| `erase` | 擦除 boot 扇区（危险，仅用于完全重置） |

**断电恢复流程**：

1. 重新连接 USB-TTL（确保 TM 接 DTR 或 GND）
2. 运行 `recover.py check` 查看哪些分区损坏
3. 根据检查结果运行 `recover.py bomtb` / `recover.py boot` / `recover.py all`
4. 脚本自动写入 + 验证 + 测试输出，看到 `Hello World!` 即恢复成功

**bomtb 源文件依赖**：recover.py 需要从 YoC SDK 读取 bomtb 数据：
```
~/yoc_workspace/boards/phy6220_evb/bootimgs/bomtb
```
如果该文件不存在，需要先初始化 YoC 工作空间（详见第 4 节）。

---

## 8. 串口调试

### 8.1 串口终端（自动控制 DTR）

```bash
python3 tools/flasher/uart_listen.py
# 默认 115200，自动设 DTR=True（正常启动）+ 复位
# 按 Ctrl+] 退出
```

### 8.2 pyserial 内置终端

```bash
python3 -m serial.tools.miniterm /dev/cu.usbserial-XXXX 115200
```

---

## 9. Flash 分区布局

| 偏移 | 分区 | 大小 | 说明 |
|------|------|------|------|
| 0x0000 | - | 0x2000 | 空（保留） |
| 0x2000 | bomtb | 0x2000 | Boot 内存表（ROM 读取） |
| 0x4000 | FCDS | 0x1000 | 出厂校准数据（MAC/射频/时钟） |
| 0x5000 | imtb | 0x4000 | 镜像分区表 |
| 0x9000 | boot | 0x8000 | Boot 固件 |
| 0x11000 | prim | ~0x34000 | 应用固件 |
| 0x45000 | misc | 0x36000 | 杂项数据 |
| 0x7B000 | kp | 0x1000 | 密钥分区 |
| 0x7C000 | kv | 0x4000 | 键值存储 |

### bomtb 格式

```
Offset 0x00: 0x00000001 (version)
Offset 0x08: 0x1FFF2000 (SRAM 加载地址)
Offset 0x100: boot 信息
  +0x00: flash_addr (0x00009000)
  +0x04: size (0x00007D34)
  +0x08: run_addr (0x1FFF2000)
  +0x0C: reserved
```

---

## 10. 关键技术参数

### 10.1 系统时钟

| 模式 | 频率 | freq_idx |
|------|------|----------|
| 下载模式 | 16 MHz | 2 |
| 正常启动 | 32 MHz | 0 或 1 |

频率表（boot 固件内）：

| idx | 频率 |
|-----|------|
| 0 | 32 MHz |
| 1 | 32 MHz |
| 2 | 16 MHz |
| 3 | 48 MHz |
| 4 | 64 MHz |
| 5 | 96 MHz |

### 10.2 UART0 寄存器

| 寄存器 | 地址 | 说明 |
|--------|------|------|
| THR | 0x40004000 | 发送数据（写） |
| RBR | 0x40004000 | 接收数据（读） |
| IER | 0x40004004 | 中断使能 |
| FCR | 0x40004008 | FIFO 控制 |
| LCR | 0x4000400C | 行控制 |
| LSR | 0x40004014 | 行状态 |

### 10.3 UART 配置（115200 baud @ 32MHz）

```asm
; IOMUX
lrw r1, 0x40003800
movi r2, 0x18
stw r2, (r1, 0)          ; Analog_IO_en

lrw r1, 0x4000380C
movi r2, 0x60
stw r2, (r1, 0)          ; full_mux0_en (pin 5,6)

lrw r1, 0x4000381C
lrw r2, 0x00050400
stw r2, (r1, 0)          ; gpio_sel[1] (pin5=UART0_TX, pin6=UART0_RX)

; UART0
lrw r1, 0x40004000
movi r0, 0x80
stb r0, (r1, 0x0C)       ; LCR: DLAB=1
movi r0, 17              ; divisor=17 (117647 baud @ 32MHz)
stb r0, (r1, 0x00)       ; DLL
movi r0, 0
stb r0, (r1, 0x04)       ; DLM=0
movi r0, 3
stb r0, (r1, 0x0C)       ; LCR: 8N1, DLAB=0
movi r0, 0xC1
stb r0, (r1, 0x08)       ; FCR: FIFO enable + reset

; 发送字符（必须用 stw，不能用 stb）
movi r2, 0x48            ; 'H'
stw r2, (r1, 0)          ; 写 THR
```

### 10.4 Boot 固件向量表格式

C-SKY CK802 的向量表第一字是 **Reset_Handler 的地址**（不是指令）：

```asm
.section .vectors, "a"
    .align 10
__Vectors:
    .long Reset_Handler      ; word 0: Reset_Handler 地址
    .rept 31
    .long Reset_Handler      ; word 1-31: 默认指向 Reset
    .endr
```

### 10.5 ROM 下载模式命令

| 命令 | 格式 | 说明 |
|------|------|------|
| 读寄存器 | `rdreg<addr> ` | 返回 `=0x<value>#OK>>:` |
| 写寄存器 | `wrreg<addr> <data> ` | 返回 `#OK>>:` |
| 擦除 4KB | `era4k <offset>` | 擦除 flash 扇区 |
| 复位 | `reset ` | 软复位 |
| 读版本 | `rdrev+ ` | 返回芯片版本信息 |

---

## 11. 已知问题与解决方案

### 11.1 FCDS 分区为空

`--allerase` 会擦除 FCDS（0x4000），导致出厂校准数据丢失。**不影响基本固件运行**，但可能影响射频/时钟校准。

**解决方案**：烧录时用 `write_boot.py`（只擦目标扇区），不要用 `--allerase` 或 `-e`（会擦除 bomtb 等其他分区）。详见第 7 节。

### 11.2 官方 prim 无任何串口输出（已定位并修复）

现象：官方 boot + prim 烧录后 UART 完全无输出，像是卡死。

根因：**不是崩溃，是控制台"哑巴"**。phy6220 板级 `board_uart_init()` 只配置了 UART 引脚，没有注册 uart0 设备；`rvm_uart_drv_register(0)` / `uart_csky_open` 被链接器 `--gc-sections` 回收 → `rvm_hal_uart_open("uart0")` 返回 NULL → `printf` 静默丢弃。

修复（已落在 `~/yoc_workspace/boards/phy6220_evb/src/uart/board_uart.c`）：

```c
void board_uart_init(void) {
    drv_pinmux_config(BOARD_UART0_TX_PIN, FMUX_UART0_TX);
    drv_pinmux_config(BOARD_UART0_RX_PIN, FMUX_UART0_RX);
    rvm_uart_drv_register(0);   // ← 关键：注册 uart0 设备，防止被 --gc-sections 回收
}
```

修复后原生打印 `###Welcome to YoC###` + CLI + ulog + `hello world`。官方 boot 本身正常，无需 patch。

### 11.3 SCons `imp` 模块缺失

Python 3.12+ 移除了 `imp` 模块，导致 SCons 失败。

**解决方案**：使用 Python 3.11 + SCons 3.1.2（若 `import SCons` 失败，再按 4.1 的 `scons_engine.pth` 修正引擎路径）。

### 11.4 macOS ranlib 破坏 CSKY 归档

macOS 的 ranlib 会破坏 CSKY 的 .a 文件（变成空文件）。

**解决方案**：修改 yoctools 的 `builder.py`，设 `ARFLAGS='-rcs'`, `RANLIB=''`。

### 11.5 CLI 命令注册（`CliRegion` / iobox）—— 已定稿为「关闭 iobox」

现象：启动打印 `usr cli register fail`。

原因：`ALIOS_CLI_CMD_REGISTER` 类命令依赖链接段 `CliRegion`。phy6220 链接脚本原先既没定义 `_cli_region_begin/_cli_region_end`、也没 `KEEP`，该段被 `--gc-sections` 回收，只剩 `cli.c` 里的 weak 占位结构体；`usr_cli_register_init()` 扫到全零条目 → `CLI_ERR_INVALID` → 打印一次该消息并返回。

处理：在 `boards/phy6220_evb/configs/gcc_csky.ld` 的 `.rodata` 末尾加入：

```ld
_cli_region_begin = .;
KEEP (*(CliRegion))
_cli_region_end = .;
```

之后 `ccs` 恢复可用（`help` 可见），`usr cli register fail` 消失。

**iobox（ls/cat/echo/mkdir…）保持关闭**（`components/cli/package.yaml` 中 `CLI_IOBOX_ENABLE: 0`）。实测开启后编不过：`cp.c` 缺 `libgen.h`、`ls/rm/mkdir/hexdump/rwspeed` 缺 POSIX `getopt/optind/optarg/optopt`（CSKY 工具链未提供）；且本地无 ramfs/littlefs 可挂载。当前产品只需 UART 控制台 + 日志，不提供文件命令。

---

## 12. 创建 YoC C 语言工程

### 12.1 工程结构

YoC 工程由 **solution**（应用）+ **board**（板级）+ **components**（组件）组成：

```
~/yoc_workspace/
├── solutions/
│   └── myapp/                    # 你的应用工程
│       ├── app/
│       │   ├── include/
│       │   │   └── app_main.h
│       │   └── src/
│       │       ├── app_init.c    # 板级初始化
│       │       ├── app_main.c    # main() 入口
│       │       └── cli_cmd.c     # CLI 命令（可选）
│       ├── SConstruct            # SCons 构建入口
│       ├── Makefile              # make 封装
│       └── package.yaml          # 工程配置（核心）
├── boards/
│   └── phy6220_evb/              # 板级支持（已提供）
│       ├── bootimgs/             # 预编译 boot 固件
│       ├── configs/              # 链接脚本、分区表、密钥
│       ├── include/              # 板级头文件（board.h, pin.h）
│       ├── src/                  # 板级驱动（UART, GPIO, LED 等）
│       └── package.yaml          # 板级配置
└── components/                   # 公共组件（aos, rhino, ble_host 等）
```

### 12.2 package.yaml（工程配置）

```yaml
# 基本信息
name: myapp
version: v1.0.0
type: solution

# 依赖
sdk_chip: sdk_chip_phy6220:v7.7.0

# 硬件信息
hw_info:
  cpu_id: cpu0
  board_name: phy6220_evb
  chip_name: chip_phy6220
  cpu_name: CK802
  ld_script: configs/gcc_csky.ld      # 引用 board 的链接脚本
  toolchain_prefix: csky-abiv2-elf

# 编译配置
build_config:
  cflag: -Os
  include: app/include
  ldflag: -Wl,-zmax-page-size=1024 -Wl,-Map=yoc.map
  source_file:
    - app/src/*.c
    - app/src/*.cpp

# 宏定义
def_config:
  CONFIG_DEBUG: 2
```

### 12.3 main.c 入口

```c
#include <app_main.h>
#include <aos/log.h>
#include <aos/kernel.h>

#define TAG "app"

int main(int argc, char *argv[])
{
    board_yoc_init();              // 板级初始化（UART、GPIO、内核）
    LOGI(TAG, "app start........\n");

    while (1) {
        LOGI(TAG, "hello world");
        aos_msleep(3000);         // 3秒间隔
    }
}
```

`board_yoc_init()` 调用链：
1. `board_init()` → 看门狗、GPIO、UART 初始化
2. `console_init(0, 115200, 128)` → 控制台串口
3. `event_service_init()` → 事件服务
4. `ulog_init()` → 日志系统

### 12.4 SConstruct

```python
from yoctools import Make
defconfig = Make(elf='yoc.elf', objcopy='yoc.bin', objdump='yoc.asm')
Export('defconfig')
defconfig.build_components()
```

### 12.5 编译

```bash
cd ~/yoc_workspace/solutions/myapp
source ~/yoc_venv/bin/activate
export PATH="$HOME/csky_wrapper:$PATH"

# 方式1: scons
scons --board=phy6220_evb -j4

# 方式2: make
make SDK=sdk_chip_phy6220

# 生成: yoc.elf, yoc.bin, yoc.asm
```

### 12.6 打包镜像（product 工具）

`product` 是平头哥的镜像打包工具（x86_64 Linux 二进制），通过 Colima VM 运行。

打包流程（由 `board/phy6220_evb/script/aft_build.sh` 自动执行）：

```bash
# 1. ELF 转 BIN
csky-abiv2-elf-objcopy -O binary yoc.elf yoc.bin

# 2. 准备数据目录
mkdir -p generated/data
cp yoc.bin generated/data/prim
cp bootimgs/boot generated/data/boot
cp bootimgs/bomtb generated/data/bomtb
cp configs/config.yaml generated/data/

# 3. 打包镜像（通过 VM SSH）
ssh -F ~/.colima/colima_ssh_config colima \
    "cd $(pwd) && product image generated/images.zip \
     -i generated/data -l -v 'v1.0.0' -p"

# 4. 签名加密
ssh -F ~/.colima/colima_ssh_config colima \
    "cd $(pwd) && product image generated/images.zip \
     -v 'v1.0.0' \
     -spk configs/aes_128_ccm.key \
     -dt SHA1 -st AES_128_CCM \
     -iv 101112131415161718191a1b \
     -aad 000102030405060708090a0b0c0d0e0f10111213 \
     -tlen 16"

# 5. 解包导出烧录文件
ssh -F ~/.colima/colima_ssh_config colima \
    "cd $(pwd) && product image generated/images.zip \
     -e generated -x -kp"

# 输出: generated/total_image.hex（完整 Flash 烧录镜像）
```

product 工具的三个子命令：
- `product image` — 打包、签名、解包镜像
- `product diff` — 生成 FOTA 差分升级包
- `product flash` — 通过 PhyPlusKit 烧录

### 12.7 手动烧录（不用 product flash）

**烧录 boot 固件**（到 flash 0x9000）：

```bash
# 推荐：用 write_boot.py（只擦 0x9000 扇区，不碰 bomtb）
python3 tools/flasher/write_boot.py generated/data/prim
```

**烧录完整镜像**（bomtb + boot + prim 等）：

```bash
# 先转 hex
python3 tools/flasher/bin2hex.py generated/data/prim generated/prim.hex

# 烧录完整镜像（首次烧录用，包含所有分区）
# 注意：-e 会擦除工作区，仅在首次完整烧录时使用
python3 tools/flasher/phy6220_flash.py --tm --raw \
    -p /dev/cu.usbserial-XXXX \
    -e -r wh generated/total_image.hex

# 烧录后需检查 bomtb 是否完好
python3 tools/flasher/check_flash.py
```

### 12.8 链接脚本

板级链接脚本位于 `board/phy6220_evb/configs/gcc_csky.ld`：

```
XROM1 : ORIGIN = 0x11011000, LENGTH = 0x35000    # Flash 代码区 (212KB)
SRAM  : ORIGIN = 0x1FFF1a40, LENGTH = 0xe5c0     # SRAM 数据区 (57KB)
```

- 代码在 Flash 中 XIP 执行（eXecute In Place）
- 数据/堆栈/BSS 在 SRAM
- 入口点: `Reset_Handler`
- 最小堆: 6KB

### 12.9 分区表

`board/phy6220_evb/configs/config.yaml`：

```yaml
flash:
  base_address: 0x11000000      # Flash 基地址
  run_base_address: 0x1fff2000  # SRAM 加载地址
  sector: 4096
  size: 524288                  # 512KB

partitions:
  - { name: bomtb, address: 0x11002000, size: 0x002000 }   # Boot 内存表
  - { name: FCDS,  address: 0x11004000, size: 0x001000 }   # 出厂校准
  - { name: imtb,  address: 0x11005000, size: 0x002000 }   # 镜像表
  - { name: boot,  address: 0x11009000, size: 0x008000 }   # Boot 固件
  - { name: prim,  address: 0x11011000, size: 0x034000 }   # 应用固件
  - { name: misc,  address: 0x11045000, size: 0x036000 }   # OTA 数据
  - { name: kp,    address: 0x1107B000, size: 0x001000 }   # 密钥
  - { name: kv,    address: 0x1107C000, size: 0x004000 }   # 键值存储
```

---

## 13. Dockerfile 说明（已弃用）

开发初期使用 Docker 容器运行 CSKY 工具链，后改用 Colima VM + Rosetta 2。

### 为什么弃用 Docker

| 问题 | Docker | Colima + Rosetta 2 |
|------|--------|---------------------|
| x86_64 工具链运行 | QEMU 翻译，随机 segfault | Rosetta 2 原生翻译，稳定 |
| 文件挂载 | 慢（osxfs 9pshare） | 快（VirtioFS） |
| SSH 访问 | 需要 docker exec | 标准 SSH |
| 环境变量 | 容器隔离，HOME 丢失 | SSH 保留 HOME |

Dockerfile 已删除，改用 Colima 方案。详见第 2 节。

---

## 14. Hello World 源码说明

### 14.1 裸机汇编版（firmware/hello_world.S）

这是验证芯片可运行的最小固件，直接配置寄存器，不依赖任何 SDK：

```asm
.section .vectors, "a"
    .align 10
__Vectors:
    .long Reset_Handler          ; 向量表：第一字是地址
    .rept 31
    .long Reset_Handler
    .endr

.section .text
Reset_Handler:
    lrw r0, 0x1FFF0D88
    mov r14, r0                  ; 设置 SP
    ; 配置 IOMUX（Pin 5/6 = UART0 TX/RX）
    ; 配置 UART0（divisor=17, 115200 baud @ 32MHz）
    ; 输出 "Hello World!"
    ; 循环输出 0x55
```

编译：
```bash
csky-abiv2-elf-gcc -c -mcpu=ck802 -nostdlib hello_world.S -o hello_world.o
csky-abiv2-elf-ld -T hello_world.ld hello_world.o -o hello_world.elf
csky-abiv2-elf-objcopy -O binary hello_world.elf hello_world.bin
```

烧录到 boot 分区（0x9000）：

```bash
# 推荐：用 write_boot.py（只擦 0x9000，不碰 bomtb）
python3 tools/flasher/write_boot.py hello_world.bin

# 或手动方式（不用 -e！）
python3 tools/flasher/bin2hex.py hello_world.bin hello_world.hex
python3 tools/flasher/phy6220_flash.py --tm --raw -p /dev/cu.usbserial-XXXX -r wh hello_world.hex
```

### 14.2 YoC C 语言版（yoc_workspace/solutions/helloworld/）

完整的 YoC 框架应用，包含 OS（Rhino）、驱动、日志、CLI：

```c
// app/src/app_main.c
int main(int argc, char *argv[])
{
    board_yoc_init();
    LOGI(TAG, "app start........\n");
    while (1) {
        LOGI(TAG, "hello world");
        aos_msleep(3000);
    }
}
```

**注意**：YoC C 版依赖官方 boot 正常工作。当前官方 boot 已验证可用；若 UART 无输出，见 11.2 的 `rvm_uart_drv_register(0)` 修复。裸机汇编版不依赖 boot，可直接烧到 0x9000 运行。

---

## 15. 目录结构

```
phy6220-dev/
├── docs/
│   ├── setup_guide.md                    # 本文档：环境→编译→烧录→建工程
│   ├── architecture.md                   # 官方 vs 私有分离、升级影响
│   ├── flasher_tools.md                  # 烧录脚本作用、软/硬入口机制
│   ├── production.md                     # 量产准备：FCDS、MAC、bomtb、分区
│   └── *.pdf                             # 数据手册、原理图
├── scripts/                              # 构建封装（编译/打包）
│   ├── env.sh                            # ★唯一配置源（环境变量 > .env > 默认值）
│   ├── setup_env.sh                      # 一键搭建环境
│   ├── check_env.sh                      # 自检：打印配置 + 依赖检查
│   ├── doctor.sh                         # 体检 + 自动修复（wrapper/patch/依赖）
│   ├── gen_csky_wrapper.sh               # 生成 macOS 工具链 wrapper（被 setup/doctor 调用）
│   ├── install_toolchain.sh              # 缺失时自动下载官方工具链（被 setup/doctor 调用）
│   ├── build.sh                          # scons -j1 编译（默认 helloworld）
│   ├── make_prim_from_elf.sh             # objcopy 出 yoc_new.bin
│   ├── apply_yoc_patches.sh              # 覆盖官方 board 补丁（overlay/）
│   ├── new_project.sh                    # 从 templates/ 新建 solution
│   └── patch_yoctools.py                 # yoctools macOS 归档兼容 patch
├── tools/
│   └── flasher/                          # 烧录工具（详见 flasher_tools.md）
│       ├── phy6220_flash.py              #   底层协议库
│       ├── config.py                     #   串口配置（SERIAL_PORT / SERIAL_BAUD）
│       ├── enter_download.py             #   软/硬入口（AT+REBOOT / DTR）
│       ├── flash_new_prim.py             #   ★主烧录脚本（boot+prim+回APP）
│       ├── write_boot.py / recover.py    #   单区烧录 / 断电恢复
│       ├── write_fcds.py / check_fcds.py #   FCDS 量产写入/校验
│       ├── fcds_guard.py                 #   擦除前 FCDS 保护
│       ├── reset_and_listen.py           #   自动复位监听
│       ├── uart_listen.py                #   串口终端
│       └── archive/                      #   一次性诊断脚本（历史留档）
├── sdk/  board/                          # 芯片 SDK / 板级副本（只读参考）
├── firmware/                             # 裸机诊断/验证固件
└── README.md
```

> 仓库外（官方资产，setup 生成/安装）：`~/yoc_sdk/csky_toolchain`（工具链）、`~/csky_wrapper`（macOS wrapper）、`~/yoc_workspace`（YoC SDK/board/solutions）、`~/yoc_venv`（Python 环境）。
