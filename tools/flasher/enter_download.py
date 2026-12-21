#!/usr/bin/env python3
"""enter_download：带超时与自动回退的"进下载模式"例程。

判断是否在下载模式的可靠信号：发送 bootloader 命令 `rdreg00000000 `，
  正常回应形如 "=0x........#OK>>:"。APP(CLI) 不会回这个。
流程：
  1) 先探测：已经在下载模式则直接返回 'already'
  2) 软入口：RTS=False(TM=高) + 发 AT+REBOOT，最多等 soft_timeout 秒
     出现 cmd>>: 且 rdreg 确认通过 -> 返回 'soft'
  3) 软入口超时/未确认 -> 回退：RTS=False(TM=高) + DTR 脉冲复位
     rdreg 确认通过 -> 返回 'hard'
  4) 都失败 -> 返回 None
"""
import time


def _poll(port, marker, timeout):
    buf = bytearray()
    t0 = time.time()
    while time.time() - t0 < timeout:
        d = port.read(256)
        if d:
            buf.extend(d)
            if marker in buf:
                return bytes(buf)
    return bytes(buf)


def probe_bootloader(port, timeout=0.5):
    """发 rdreg 确认是否处于下载模式。"""
    port.reset_input_buffer()
    port.write(b'rdreg00000000 ')
    buf = _poll(port, b'#OK>>:', timeout)
    return b'#OK>>:' in buf


def enter_download(port, soft_timeout=5.0, hard_timeout=1.5, soft_retries=3,
                   log=print, skip_soft_cmd=False, app_wait=3.5, force=None):
    """force: None=先硬后软（默认，硬入口快、软入口兜底无RST板）；
              'soft'=只走软入口，失败不兜底；'hard'=只走硬入口，失败不兜底。"""
    port.timeout = 0.08
    t0 = time.time()

    def _tag(path, msg):
        """统一格式 '[enter_download][<soft|hard|auto>] <msg>'，让两条路径日志可直接 diff。"""
        log('[enter_download][%s] %s' % (path, msg))

    # 波特率对齐：软入口的 AT+REBOOT 与 bootloader 的 cmd>>:/rdreg 都走 115200
    baud = getattr(port, 'baudrate', None)
    if baud != 115200:
        _tag('auto', 'baud: %s != 115200, force to 115200' % baud)
        try:
            port.baudrate = 115200
        except Exception as e:
            _tag('auto', 'baud: set failed: %s' % e)

    # 0) 已经在下载模式？
    if probe_bootloader(port, 0.5):
        _tag('auto', 'begin: already in download mode (force=%s ignored) elapsed=%.2fs'
             % (force, time.time() - t0))
        return 'already'

    # 1) 硬入口优先：DTR 脉冲复位（快，0.12s + hard_timeout 等待）
    if force != 'soft':
        _tag('hard', 'begin: rts=HIGH dtr=released')
        port.rts = False            # TM=高（下载）
        port.dtr = False
        time.sleep(0.05)
        port.reset_input_buffer()
        _tag('hard', 'trigger: action=DTR-pulse duration=0.12s')
        port.dtr = True
        time.sleep(0.12)
        port.dtr = False
        buf = _poll(port, b'cmd>>:', hard_timeout)
        got_cmd = b'cmd>>:' in buf
        _tag('hard', 'result: window=%.1fs bytes=%d cmd>>:=%s (bytes 可能含 APP hello world 噪声)'
             % (hard_timeout, len(buf), got_cmd))
        if got_cmd and probe_bootloader(port, 0.6):
            _tag('hard', 'done: ok=True tries=1 via=hard elapsed=%.2fs' % (time.time() - t0))
            return 'hard'
        _tag('hard', 'done: ok=False reason=%s elapsed=%.2fs'
             % ('rdreg_unconfirmed' if got_cmd else 'cmd_marker_missing', time.time() - t0))

    if force == 'hard':
        _tag('hard', 'done: ok=False reason=force_hard_no_fallback elapsed=%.2fs'
             % (time.time() - t0))
        return None

    # 2) 软入口兜底：AT+REBOOT（无 RST 线时靠这个进下载）
    for rnd in range(1, soft_retries + 1):
        _tag('soft', 'round %d/%d begin: rts=LOW dtr=released elapsed=%.2fs'
             % (rnd, soft_retries, time.time() - t0))
        port.dtr = False        # 释放 RST
        port.rts = True         # TM=低 -> 正常启动 APP
        time.sleep(0.05)
        port.reset_input_buffer()
        seen = _poll(port, b'hello world', app_wait)
        # 必须看到 APP 已知输出才算存活，避免串口噪声被误判为 APP 在跑
        got_hello = b'hello world' in seen
        got_welcome = b'###Welcome' in seen
        app_alive = got_hello or got_welcome
        _tag('soft', 'round %d/%d check: window=%.1fs bytes=%d hello_world=%s welcome=%s alive=%s'
             % (rnd, soft_retries, app_wait, len(seen), got_hello, got_welcome, app_alive))
        if not app_alive:
            _tag('soft', 'round %d/%d skip: recv=%r'
                 % (rnd, soft_retries, seen.decode('ascii', 'replace')[:120]))
            continue

        _tag('soft', 'round %d/%d trigger: rts=HIGH action=AT+REBOOT window=%.1fs elapsed=%.2fs'
             % (rnd, soft_retries, soft_timeout, time.time() - t0))
        port.rts = False        # TM=高
        time.sleep(0.05)
        port.reset_input_buffer()
        buf = bytearray()
        deadline = time.time() + soft_timeout
        attempt = 0
        while time.time() < deadline:
            attempt += 1
            if skip_soft_cmd:
                _tag('soft', 'round %d/%d try=%d send: skip(simulate failure)'
                     % (rnd, soft_retries, attempt))
            else:
                _tag('soft', 'round %d/%d try=%d send: AT+REBOOT' % (rnd, soft_retries, attempt))
                # 清空 APP(CLI) 可能残留的未换行输入，再发命令
                port.write(b'\r\n')
                time.sleep(0.05)
                port.write(b'AT+REBOOT\r\n')
            seg = _poll(port, b'cmd>>:', max(0.1, min(0.8, deadline - time.time())))
            buf.extend(seg)
            hit = b'cmd>>:' in buf
            _tag('soft', 'round %d/%d try=%d result: bytes=%d cmd>>:=%s'
                 % (rnd, soft_retries, attempt, len(seg), hit))
            if hit:
                break
        if b'cmd>>:' in buf and probe_bootloader(port, 0.5):
            _tag('soft', 'done: ok=True tries=%d via=soft elapsed=%.2fs' % (attempt, time.time() - t0))
            return 'soft'
        if b'cmd>>:' in buf:
            _tag('soft', 'round %d/%d done: ok=False tries=%d reason=rdreg_unconfirmed elapsed=%.2fs'
                 % (rnd, soft_retries, attempt, time.time() - t0))
        else:
            _tag('soft', 'round %d/%d done: ok=False tries=%d reason=cmd_marker_missing elapsed=%.2fs'
                 % (rnd, soft_retries, attempt, time.time() - t0))

    _tag('auto', 'done: ok=False reason=all_paths_failed elapsed=%.2fs' % (time.time() - t0))
    return None


def return_to_app(port, log=print, timeout=6.0, dtr_fallback=True,
                  skip_reset_cmd=False):
    """从下载模式回到 APP：
       发 bootloader 命令 'reset '(TM=低) 软复位；若失败则 DTR 硬复位兜底。
       skip_reset_cmd=True 时故意不发 reset，用于本地验证"命令失效->兜底"DTR 路径。
    """
    t0 = time.time()
    baud = getattr(port, 'baudrate', None)
    log('[return_to_app] begin (port baud=%s; reset 命令需 115200) elapsed=0.00s' % baud)
    if baud != 115200:
        log('[return_to_app] WARN baud!=115200，先改回 115200 再发 reset')
        try:
            port.baudrate = 115200
        except Exception as e:
            log('[return_to_app] set baud failed: %s' % e)

    # 0) TM(RTS)=低，释放 RST(DTR)
    port.rts = True
    port.dtr = False
    time.sleep(0.05)
    log('[return_to_app] set TM(RTS)=LOW, RST(DTR)=released')
    port.reset_input_buffer()

    # 1) 发 bootloader reset 命令
    if skip_reset_cmd:
        log('[return_to_app] (skip_reset_cmd=True: 故意不发 reset，模拟命令失效) elapsed=%.2fs'
            % (time.time() - t0))
    else:
        log("[return_to_app] send b'reset ' ... elapsed=%.2fs" % (time.time() - t0))
        port.write(b'reset ')

    buf = _poll(port, b'###Welcome', timeout)
    if (b'###Welcome' in buf) or (b'hello world' in buf):
        log('[return_to_app] OK: app up after reset (got %d bytes) elapsed=%.2fs'
            % (len(buf), time.time() - t0))
        return True

    # 2) 失败分支：打印收到内容 + 判断是否仍停在下载模式
    log('[return_to_app] FAIL: reset 未在 %.1fs 内拉起 APP，收到 %d 字节: %r elapsed=%.2fs'
        % (timeout, len(buf), buf.decode('ascii', 'replace')[:200], time.time() - t0))
    if probe_bootloader(port, 0.5):
        log('[return_to_app] diag: 仍处于下载模式(bootloader 能应答 rdreg) elapsed=%.2fs'
            % (time.time() - t0))
    else:
        log('[return_to_app] diag: bootloader 也无应答(可能已复位/波特率不符/卡死) elapsed=%.2fs'
            % (time.time() - t0))

    # 3) 兜底：DTR 硬复位（TM 保持低）
    if not dtr_fallback:
        log('[return_to_app] FAILED (dtr_fallback disabled) elapsed=%.2fs'
            % (time.time() - t0))
        return False

    log('[return_to_app] fallback: DTR 硬复位 (TM=LOW) ... elapsed=%.2fs'
        % (time.time() - t0))
    port.rts = True
    port.dtr = False
    time.sleep(0.05)
    port.reset_input_buffer()
    port.dtr = True
    time.sleep(0.12)
    port.dtr = False
    buf = _poll(port, b'###Welcome', timeout)
    if (b'###Welcome' in buf) or (b'hello world' in buf):
        log('[return_to_app] OK via DTR fallback (got %d bytes) elapsed=%.2fs'
            % (len(buf), time.time() - t0))
        return True
    log('[return_to_app] DTR fallback FAILED，收到 %d 字节: %r elapsed=%.2fs'
        % (len(buf), buf.decode('ascii', 'replace')[:200], time.time() - t0))
    return False


def connect_download(port, force=None, log=print):
    """进下载模式 + 完成握手（ReadRevision/FlashUnlock/SetBaud/ExpFlashSize）。

    返回 phyflasher 对象（已就绪，可直接读写 flash），失败返回 None。
    兼容无 RST 线的板：force='soft' 时不碰 DTR。
    """
    import sys, os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from phy6220_flash import phyflasher

    mode = enter_download(port, soft_timeout=5.0, hard_timeout=1.5,
                          soft_retries=3, force=force, log=log)
    if mode is None:
        log('!! 无法进入下载模式，中止')
        return None
    log('>>> 已进入下载模式，方式 = %s' % mode)

    # 用 phyflasher 包装已打开的端口（不重新 open）
    phy = phyflasher.__new__(phyflasher)
    phy._port = port
    phy.debug = False
    phy.tm = True
    phy.next = False
    phy.chip = 'Unknown'
    phy.cpbin = 0
    phy.autoerase = True
    phy.old_erase_start = 0x400000
    phy.old_erase_end = 0x400000
    phy.port = getattr(port, 'portstr', '')
    phy.tg7100 = False
    phy.baud = 115200

    port.baudrate = 115200
    port.timeout = 0.2

    if not phy.ReadRevision():
        log('!! ReadRevision 失败'); return None
    if not phy.FlashUnlock():
        log('!! FlashUnlock 失败'); return None
    phy.SetBaud(115200)
    phy.flash_size = 0x80000
    phy.patch_addr_flash = 0
    phy.ExpFlashSize()
    return phy


if __name__ == '__main__':
    import sys
    import argparse
    sys.path.insert(0, '.')
    import serial

    ap = argparse.ArgumentParser(description='enter_download 单独测试')
    ap.add_argument('--force', choices=['soft', 'hard'], default=None,
                    help='强制走 soft(只软入口, 失败不兜底) 或 hard(跳过软入口直接 DTR 复位)')
    ap.add_argument('--test-fallback', action='store_true',
                    help='验证 reset 命令失效后 DTR 兜底回 APP')
    ap.add_argument('--soft-timeout', type=float, default=3.0)
    ap.add_argument('--soft-retries', type=int, default=3)
    ap.add_argument('--app-wait', type=float, default=3.5)
    a = ap.parse_args()

    from config import SERIAL_PORT as PORT
    p = serial.Serial(PORT, 115200, timeout=0.08)
    p.dtr = False
    p.rts = True                # 先保证 APP 在跑
    # 等 APP 的 CLI 就绪（看到欢迎/提示符），否则软入口会因 CLI 未就绪而超时
    _poll(p, b'hello world', 4.0)
    p.reset_input_buffer()

    print('=== enter_download 测试：force=%s test_fallback=%s ==='
          % (a.force, a.test_fallback))
    r = enter_download(p, soft_timeout=a.soft_timeout, soft_retries=a.soft_retries,
                       app_wait=a.app_wait, force=a.force)
    print('enter_download ->', r)
    if r:
        ok = return_to_app(p, timeout=4.0 if a.test_fallback else 6.0,
                           skip_reset_cmd=a.test_fallback)
        print('return_to_app ->', ok)
    else:
        p.rts = True; p.dtr = True; time.sleep(0.15); p.dtr = False
    p.close()