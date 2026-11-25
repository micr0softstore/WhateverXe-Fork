#!/usr/bin/env python3
"""Decode the WhateverXe GPU hang journal (WhateverXe/kern_gpu_journal.hpp).

Reads the NVRAM variables written after a GPU hang:
  4D1FDA02-38C7-4A6A-9CC6-4BCCA8B30102:wex-gpu-journal       (latest boot with a hang)
  4D1FDA02-38C7-4A6A-9CC6-4BCCA8B30102:wex-gpu-journal-prev  (the one before)
or a raw file given with --file. Read-only.
"""
import argparse
import datetime
import struct
import subprocess
import sys
import urllib.parse

GUID = '4D1FDA02-38C7-4A6A-9CC6-4BCCA8B30102'
MAGIC = 0x4A475857
HEADER = struct.Struct('<IBBHII')
EVENT = struct.Struct('<IBBH6I')
TYPES = {1: 'features', 2: 'reset-begin', 3: 'reset-end', 4: 'recovery', 5: 'accel-stall'}
# Engine MMIO bases (Gen12): identify the engine of a reset-begin event.
BASES = {0x2000: 'RCS', 0x22000: 'BCS', 0x1A000: 'CCS', 0x1C0000: 'VCS0', 0x1D0000: 'VCS2', 0x1C8000: 'VECS0'}


def read_nvram(name):
    try:
        out = subprocess.run(['nvram', f'{GUID}:{name}'], capture_output=True, check=True).stdout
    except subprocess.CalledProcessError:
        return None
    value = out.split(b'\t', 1)[1].rstrip(b'\n') if b'\t' in out else b''
    return urllib.parse.unquote_to_bytes(value)


def describe(kind, v):
    if kind == 1:
        flags = [n for b, n in ((1, 'recovery'), (2, 'release'), (4, 'errorReport'), (8, 'domainReinit')) if v[0] & b]
        return f"active={','.join(flags) or 'none'} hangWake calls={v[1]} balanced={v[2]}"
    if kind == 2:
        stamp = v[1] - (1 << 32) if v[1] & 0x80000000 else v[1]
        base = v[0] & 0x7FFFFFFF
        return (f"{BASES.get(base, 'engine')} base=0x{base:x} sibling={v[0] >> 31} killedStamp={stamp} wiped=0x{v[2]:x} "
                f"IPEHR=0x{v[3]:08x} ACTHD=0x{v[4]:08x} EXECLIST=0x{v[5]:08x}")
    if kind == 3:
        return (f"HEAD=0x{v[0]:x} TAIL=0x{v[1]:x} EXECLIST=0x{v[2]:08x} MODE=0x{v[3]:08x} HWS=0x{v[4]:08x} "
                f"stampCompleted={v[5] >> 31} target=0x{v[5] & 0x7FFFFFFF:x}")
    if kind == 4:
        blit = {0: 'not run', 1: 'complete', 2: 'timed out'}.get((v[0] >> 1) & 3, '?')
        wake = (v[5] >> 16) - 0x10000 if v[5] & 0x80000000 else v[5] >> 16
        return (f"resetOK={v[0] & 1} blitStamp={blit} attributedCompleted={(v[0] >> 3) & 1} index={v[0] >> 8} "
                f"failures={v[1] >> 16}->{v[1] & 0xFFFF} duration={v[2]}us "
                f"release busy={v[3] & 0xFF} semaphore={(v[3] >> 8) & 0xFF} stalled={(v[3] >> 16) & 0xFF} "
                f"resets={v[3] >> 24} RC_STATE=0x{v[4]:08x} GT={v[5] & 0xFFFF}MHz gtWakeCount={wake}")
    if kind == 5:
        return f"accelerator startup stage {v[0]} still running {v[1]}s after boot (detail 0x{v[3]:x}{v[2]:08x})"
    return ' '.join(f'0x{x:x}' for x in v)


def decode(data, label):
    if not data:
        print(f'{label}: not present')
        return
    if len(data) < HEADER.size:
        print(f'{label}: too short ({len(data)} bytes)')
        return
    magic, version, capacity, written, first, _ = HEADER.unpack_from(data)
    if magic != MAGIC:
        print(f'{label}: not a WhateverXe GPU journal')
        return
    kept = min(written, capacity)
    when = datetime.datetime.fromtimestamp(first).isoformat(sep=' ') if first else '-'
    print(f'{label}: version {version}, {written} event(s) this boot, first at {when}, showing the last {kept}')
    for i in range(kept):
        off = HEADER.size + i * EVENT.size
        if off + EVENT.size > len(data):
            break
        seconds, kind, engine, seq, *v = EVENT.unpack_from(data, off)
        t = datetime.datetime.fromtimestamp(seconds).strftime('%Y-%m-%d %H:%M:%S')
        eng = f'e{engine}' if kind in (2, 3, 4) else ''
        print(f'  #{seq:<3} {t} {TYPES.get(kind, kind):<11} {eng:<5} {describe(kind, v)}')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--file', help='decode a raw journal file instead of NVRAM')
    a = p.parse_args()
    if a.file:
        decode(open(a.file, 'rb').read(), a.file)
        return 0
    decode(read_nvram('wex-gpu-journal'), 'wex-gpu-journal')
    decode(read_nvram('wex-gpu-journal-prev'), 'wex-gpu-journal-prev')
    return 0


if __name__ == '__main__':
    sys.exit(main())
