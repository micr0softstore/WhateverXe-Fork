#!/usr/bin/env python3
"""Decode WhateverXe DEBUG display snapshots (WhateverXe/kern_display_snapshot.hpp).

Reads WEXDisplaySnap0..7 and WEXDisplaySnapLatest from the I/O Registry (or a
saved `ioreg -l -w0` text with --file) and prints the display state: CDCLK,
Combo PLLs and their output clock, DDI buffers, and per pipe the transcoder,
mode, timings, plane and FIFO underrun. Temporary diagnostic. Read-only.
"""
import argparse, re, struct, subprocess, sys

MAGIC = 0x50534457
GLOBAL = [0x46000, 0x46070, 0x46010, 0x46014, 0x164284, 0x164288, 0x16428C, 0x164290, 0x164280,
          0x64000, 0x64100, 0x45404, 0x45454, 0x45008, 0x44440, 0xC4000, 0xC4030]
BANKED = [0x60000, 0x60008, 0x6000C, 0x60014, 0x6001C, 0x60400, 0x60404, 0x70008,
          0x70180, 0x70190, 0x7019C, 0x701AC, 0x7027C, 0x70040]
PER_PIPE = len(BANKED) + 4
COUNT = len(GLOBAL) + 3 * PER_PIPE
REF_MHZ = 19.2  # Combo DPLL reference after the 38.4 MHz divider (ICL+)
MODES = {0: 'HDMI', 1: 'DVI', 2: 'DP-SST', 3: 'DP-MST', 4: 'FDI', 5: 'reserved', 6: 'reserved', 7: 'reserved'}
BPC = {0: 8, 1: 10, 2: 6, 3: 12}


def records(text):
    out = []
    for name, hexdata in re.findall(r'"(WEXDisplaySnap(?:\d|Latest|First\d))" = <([0-9a-f]+)>', text):
        data = bytes.fromhex(hexdata)
        if len(data) != 4 * (4 + COUNT):
            continue
        words = struct.unpack('<%dI' % (len(data) // 4), data)
        if words[0] == MAGIC:
            out.append((name, words))
    return out


def pll(enable, cfg0, cfg1):
    if not enable & 0x80000000:
        return 'off'
    dco = REF_MHZ * ((cfg0 & 0x3FF) + ((cfg0 >> 10) & 0x7FFF) / 32768.0)
    p = {1: 2, 2: 3, 4: 5, 8: 7}.get((cfg1 >> 2) & 0xF, 0)
    k = {1: 1, 2: 2, 4: 3}.get((cfg1 >> 6) & 0x7, 0)
    q = ((cfg1 >> 10) & 0xFF) if cfg1 & (1 << 9) else 1
    clock = dco / (p * k * q * 5) if p and k and q else 0
    return (f"{'locked' if enable & 0x40000000 else 'NOT LOCKED'} DCO {dco:.1f} MHz p{p} k{k} q{q} "
            f"-> HDMI/TMDS pixel clock {clock:.2f} MHz (8 bpc)")


def decode(name, w):
    seconds, trigger, seq = w[1], w[2], w[3]
    v = w[4:]
    g = dict(zip(GLOBAL, v[:len(GLOBAL)]))
    step = (trigger >> 16) & 0xFF
    when = 'periodic' if step == 0xFF else f'hot-plug step {step} (+{[2, 6, 15][step] if step < 3 else "?"} s)'
    print(f'{name}: #{seq} uptime-clock {seconds}s, {when}, port DDI {trigger & 0xFF} HPD {"low" if trigger & 0x100 else "high"}')
    cd = g[0x46000]
    print(f'  CDCLK {((cd & 0x7FF) * 0.5 + 1):.1f} MHz (CTL 0x{cd:08x}), CDCLK PLL '
          f'{"on" if g[0x46070] >> 31 else "off"} ratio {g[0x46070] & 0xFF}')
    print(f'  DPLL0: {pll(g[0x46010], g[0x164284], g[0x164288])}')
    print(f'  DPLL1: {pll(g[0x46014], g[0x16428C], g[0x164290])}')
    mux = g[0x164280]
    for ddi, (shift, off) in enumerate(((0, 10), (2, 11))):
        print(f'  DDI {"AB"[ddi]}: clock {"OFF" if mux & (1 << off) else "on"} from DPLL{(mux >> shift) & 3}, '
              f'buffer {"enabled" if g[0x64000 + 0x100 * ddi] >> 31 else "disabled"}'
              f'{" idle" if g[0x64000 + 0x100 * ddi] & 0x80 else ""} (0x{g[0x64000 + 0x100 * ddi]:08x})')
    print(f'  power well 0x{g[0x45404]:08x} ddi 0x{g[0x45454]:08x} dbuf 0x{g[0x45008]:08x} '
          f'port ISR 0x{g[0x44440]:08x} south ISR 0x{g[0xC4000]:08x} hotplug ctl 0x{g[0xC4030]:08x}')
    for p in range(3):
        b = v[len(GLOBAL) + p * PER_PIPE:len(GLOBAL) + (p + 1) * PER_PIPE]
        r = dict(zip(BANKED, b[:len(BANKED)]))
        clk, scaler, isr, iir = b[len(BANKED):]
        func, conf = r[0x60400], r[0x70008]
        if not (func >> 31) and not (conf >> 31) and not (r[0x70180] >> 31):
            print(f'  pipe {"ABC"[p]}: off')
            continue
        ha, ht = (r[0x60000] & 0xFFFF) + 1, (r[0x60000] >> 16) + 1
        va, vt = (r[0x6000C] & 0xFFFF) + 1, (r[0x6000C] >> 16) + 1
        src = r[0x6001C]
        size = r[0x70190]
        port = (func >> 27) & 0xF
        print(f'  pipe {"ABC"[p]}: transcoder {"ENABLED" if conf >> 31 else "disabled"}'
              f'{" running" if conf & 0x40000000 else " STOPPED"} (CONF 0x{conf:08x}), '
              f'DDI func {"on" if func >> 31 else "off"} -> DDI {"?ABCDEFGHI"[port] if port < 10 else port} '
              f'{MODES[(func >> 24) & 7]} {BPC.get((func >> 20) & 7, "?")} bpc'
              f'{" HIGH-TMDS" if func & 0x10 else ""}{" SCRAMBLING" if func & 1 else ""} (0x{func:08x} ctl2 0x{r[0x60404]:08x})')
        print(f'    timing {ha}x{va} total {ht}x{vt}, source {(src >> 16) + 1}x{(src & 0xFFFF) + 1}, '
              f'clock select DDI {"?ABCDEFGHI"[clk >> 28] if (clk >> 28) < 10 else clk >> 28} (0x{clk:08x})')
        print(f'    plane {"on" if r[0x70180] >> 31 else "off"} {(size & 0xFFFF) + 1}x{(size >> 16) + 1} '
              f'surface 0x{r[0x7019C]:08x} live 0x{r[0x701AC]:08x} DDB {r[0x7027C] & 0x7FF}-{(r[0x7027C] >> 16) & 0x7FF}, '
              f'scaler {"on" if scaler >> 31 else "off"}, frame counter {r[0x70040]}, '
              f'FIFO underrun {"YES" if iir >> 31 else "no"} (ISR 0x{isr:08x} IIR 0x{iir:08x})')


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--file', help='saved ioreg -l -w0 output instead of the live registry')
    args = a.parse_args()
    text = open(args.file).read() if args.file else subprocess.run(
        ['ioreg', '-l', '-d1', '-w0'], capture_output=True, text=True).stdout
    found = records(text)
    if not found:
        print('no WhateverXe display snapshots (DEBUG build with the snapshot diagnostic required)')
        return 0
    for name, words in sorted(found, key=lambda x: (not x[0].startswith('WEXDisplaySnapFirst'), x[1][3])):
        decode(name, words)
    return 0


if __name__ == '__main__':
    sys.exit(main())
