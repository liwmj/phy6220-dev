#!/usr/bin/env python3
"""检查 flash 关键分区（boot / prim / bomtb / FCDS）

与 `recover.py check` 共用同一套进下载与时序实现，避免两套逻辑漂移。
"""
import sys

from recover import connect, check_flash


def main():
    phy = connect()
    ok, _ = check_flash(phy)
    phy._port.close()
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())