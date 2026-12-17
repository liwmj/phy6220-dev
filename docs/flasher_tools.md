# 烧录脚本与「软/硬入口」机制

本文件说明 `tools/flasher/` 下各脚本的作用、进入下载模式的两种路径，以及排查用日志格式。

## 1. 硬件前提（DTR→RST，RTS→TM）

| 信号 | 接到 | 说明 |
|------|------|------|
| TX / RX | Pin5 / Pin6 | 交叉接 |
| DTR | RST | 复位（脉冲：dtr=True 拉低复位 → dtr=False 释放） |
| RTS | TM | rts=True→TM 低→跑 APP；rts=False→TM 高→下载模式 |

- TM 是芯片内部弱下拉，**悬空默认为 APP**；只接 TX/RX/GND 也能看输出，但无法自动烧录/复位。
- 所有新脚本统一用 **DTR→RST、RTS→TM**。若看到旧脚本用「DTR→TM」注释，那是 bring-up 早期的旧接线假设，已不再采用。

## 2. 核心脚本一览

| 脚本 | 作用 |
|------|------|
| `phy6220_flash.py` | 底层协议库（`phyflasher` 类：Connect/ReadRevision/FlashUnlock/SetBaud/ExpFlashSize/cmd_era4k/WriteBlockFlash/ReadBusTobArray/read_reg） |
| `enter_download.py` | **进入下载模式**：软入口 AT+REBOOT（可多轮重试）→ 失败再 DTR 硬复位兜底；带 `--force soft/hard`、`--test-fallback` |
| `flash_new_prim.py` | **主烧录脚本**：进下载 → 握手 → 烧 `boot@0x9000` + `prim@0x11000` → 回 APP → 监听确认；支持 `--force` |
| `write_boot.py` | 只烧 boot 扇区（0x9000），不碰 bomtb（裸机 hello_world 用） |
| `recover.py` | 断电/误擦恢复：`check` / `bomtb` / `boot` / `all` / `erase` |
| `check_flash.py` | 复用 `recover.connect/check_flash` 读 bomtb/boot/FCDS 做完整性检查（与 `recover.py check` 同一实现） |
| `check_new_board.py` | 新板首检：尝试多种复位方式进下载，打印 FCDS 非空字节数、bomtb 校验 |
| `write_fcds.py` | **量产**：写 MAC + freqoff 到 FCDS（4KB） |
| `check_fcds.py` | 复用 `recover.connect` 读 FCDS 前 64 个 word，打印非 0xFF 字数判断是否已校准 |
| `fcds_guard.py` | 擦除保护：任何擦除若与 FCDS(0x4000-0x4FFF) 重叠则拒绝（被各烧录脚本 import） |
| `fcds_transfer.py` | FCDS 跨板 `backup` / `restore`（仅调试，量产请用 write_fcds 或原厂工具） |
| `reset_and_listen.py` | DTR 脉冲复位 + 监听 N 秒（无需手动拔 3.3V） |
| `uart_listen.py` | 交互式串口终端（可发键） |
| `quick_check.py` | 复位到 APP 并监听一段串口输出（默认 3s），确认固件在跑 |
| `bin2hex.py` | bin→hex 转换 |
| `archive/` | bring-up 期一次性诊断脚本（flash_official*、monitor_*、analyze_*、dump_*、test_* 等），**不参与日常流程**，仅留档 |

## 3. 进入下载模式：两条路径

```
enter_download(port, force=None)
  ├─ 0) probe_bootloader(rdreg) 已在下载模式 -> 'already'
  ├─ 1) 软入口（默认先试，force != 'hard'）：
  │     每轮：rts=True(TM低) 等 hello world 确认 APP 活着
  │           -> rts=False(TM高) + 发 AT+REBOOT，窗口内重发
  │           -> 收到 cmd>>: 且 rdreg 确认 -> 'soft'
  │     重试 soft_retries(默认3) 轮
  └─ 2) 硬入口（软失败兜底 / force=='hard' 直接走）：
        rts=False(TM高) + DTR 脉冲复位 -> cmd>>: + rdreg -> 'hard'
```

- `force='soft'`：只走软入口，失败直接返回 None（不碰 DTR）。
- `force='hard'`：跳过软入口，直接 DTR 硬复位。
- `force=None`：先软后硬（日常默认）。

`flash_new_prim.py` 把 `--force` 透传给 `enter_download`；`--force soft` 时回 APP 也禁用 DTR 兜底（全程不碰 DTR）。

## 4. 日志格式（便于 diff 排查）

统一前缀 `[enter_download][soft|hard|auto]`，字段 `key=value`，关键分支带 `elapsed=%.2fs`：

```
[enter_download][soft] round 1/3 begin: rts=LOW dtr=released elapsed=0.58s
[enter_download][soft] round 1/3 check: window=3.5s bytes=42 hello_world=True welcome=False alive=True
[enter_download][soft] round 1/3 trigger: rts=HIGH action=AT+REBOOT window=3.0s elapsed=2.97s
[enter_download][soft] round 1/3 try=1 result: bytes=66 cmd>>:=True
[enter_download][soft] done: ok=True tries=1 via=soft elapsed=3.25s
```
```
[enter_download][hard] begin: rts=HIGH dtr=released
[enter_download][hard] trigger: action=DTR-pulse duration=0.12s
[enter_download][hard] result: window=1.5s bytes=6 cmd>>:=True (bytes 可能含 APP hello world 噪声)
[enter_download][hard] done: ok=True tries=1 hard elapsed=0.85s
```

`return_to_app` 的失败诊断（reset 未生效时）：
```
[return_to_app] FAIL: reset 未在 6.0s 内拉起 APP，收到 0 字节: '' elapsed=6.07s
[return_to_app] diag: 仍处于下载模式(bootloader 能应答 rdreg) elapsed=6.16s
[return_to_app] fallback: DTR 硬复位 (TM=LOW) ... elapsed=6.16s
```

## 5. 常用命令

```bash
cd phy6220-dev/tools/flasher

python3 flash_new_prim.py                # 日常烧录（soft→hard 兜底）
python3 flash_new_prim.py --force hard   # 强制 DTR 进入
python3 flash_new_prim.py 3              # 烧完监听 3 秒
python3 enter_download.py --force soft   # 单独验证软入口
python3 enter_download.py --test-fallback# 验证 reset 失效→DTR 兜底回 APP
python3 reset_and_listen.py 30           # DTR 复位后监听 30 秒
python3 recover.py check                 # 分区体检
```

> 串口由 `config.py` 解析：`SERIAL_PORT` 环境变量优先；其次自动读取仓库根 `.env`（无需 `source env.sh`）；
> 都没有时自动检测（macOS `/dev/cu.usbserial-*`、Linux `/dev/ttyUSB*`），仅一个设备才自动使用，多个会拒绝并列出候选。波特率 `SERIAL_BAUD`=115200。
> 换板无需改代码：`SERIAL_PORT=/dev/... python3 flash_new_prim.py`，或写进仓库根 `.env`。