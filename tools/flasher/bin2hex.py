#!/usr/bin/env python3
"""Convert binary file to Intel HEX at specified flash address."""
import sys

def bin_to_hex(binfile, hexfile, base_addr):
    with open(binfile, 'rb') as f:
        data = f.read()

    with open(hexfile, 'w') as f:
        addr_hi = (base_addr >> 16) & 0xFFFF
        # Extended Linear Address record
        f.write(f':02000004{addr_hi:04X}')
        checksum = (2 + 4 + (addr_hi & 0xFF) + ((addr_hi >> 8) & 0xFF)) & 0xFF
        f.write(f'{(-checksum) & 0xFF:02X}\n')

        addr_lo = base_addr & 0xFFFF
        offset = 0
        while offset < len(data):
            chunk = data[offset:offset+16]
            chunk_len = len(chunk)
            record_addr = (addr_lo + offset) & 0xFFFF
            # If we cross a 64KB boundary, emit new extended address
            new_hi = ((base_addr + offset) >> 16) & 0xFFFF
            if new_hi != addr_hi:
                addr_hi = new_hi
                f.write(f':02000004{addr_hi:04X}')
                checksum = (2 + 4 + (addr_hi & 0xFF) + ((addr_hi >> 8) & 0xFF)) & 0xFF
                f.write(f'{(-checksum) & 0xFF:02X}\n')
                record_addr = (base_addr + offset) & 0xFFFF

            line = f':{chunk_len:02X}{record_addr:04X}00'
            checksum = chunk_len + (record_addr & 0xFF) + ((record_addr >> 8) & 0xFF)
            for b in chunk:
                line += f'{b:02X}'
                checksum += b
            checksum = checksum & 0xFF
            line += f'{(-checksum) & 0xFF:02X}\n'
            f.write(line)
            offset += chunk_len

        # End record
        f.write(':00000001FF\n')

    print(f"Converted {binfile} ({len(data)} bytes) to {hexfile} at 0x{base_addr:X}")

if __name__ == '__main__':
    binfile = sys.argv[1] if len(sys.argv) > 1 else \
        '/Users/liwmj/codes/国强标工程源码/phy6222-toolchain/hello_world/test_boot_v4.bin'
    hexfile = sys.argv[2] if len(sys.argv) > 2 else \
        '/Users/liwmj/codes/国强标工程源码/phy6222-toolchain/hello_world/test_boot_v4.hex'
    # Flash address 0x11009000 (PHY_FLASH_ADDR + 0x9000)
    base_addr = 0x11009000
    bin_to_hex(binfile, hexfile, base_addr)
