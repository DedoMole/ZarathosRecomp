"""Vertex colours and positions produced by each VU1 call (from `vu1replay --packets FILE`).

usage: packet_colors.py packets.bin [offx offy]
Prints, per call, the distinct RGBAQ colours with the screen bbox of the vertices drawn with them.
"""
import struct
import sys
from collections import defaultdict

data = open(sys.argv[1], 'rb').read()
offx = float(sys.argv[2]) if len(sys.argv) > 2 else 1728.0
offy = float(sys.argv[3]) if len(sys.argv) > 3 else 1792.0

# call -> colour -> [n, x0, y0, x1, y1]
calls = defaultdict(dict)
call_pc = {}


def add(call, col, x, y):
    e = calls[call].get(col)
    if e is None:
        calls[call][col] = [1, x, y, x, y]
    else:
        e[0] += 1
        e[1] = min(e[1], x); e[2] = min(e[2], y); e[3] = max(e[3], x); e[4] = max(e[4], y)


def handle(call, pkt):
    pos = 0
    col = None
    while pos + 16 <= len(pkt):
        lo, hi = struct.unpack_from('<QQ', pkt, pos)
        pos += 16
        nloop = lo & 0x7FFF
        flg = (lo >> 58) & 3
        nreg = (lo >> 60) & 0xF or 16
        regs = [(hi >> (4 * i)) & 0xF for i in range(nreg)]
        if flg == 0:
            for _ in range(nloop):
                for r in regs:
                    if pos + 16 > len(pkt):
                        return
                    a, b = struct.unpack_from('<QQ', pkt, pos)
                    pos += 16
                    if r == 0x1:
                        col = (a & 0xFF, (a >> 32) & 0xFF, b & 0xFF, (b >> 32) & 0xFF)
                    elif r in (0x4, 0x5):
                        x = (a & 0xFFFF) / 16.0 - offx
                        y = ((a >> 32) & 0xFFFF) / 16.0 - offy
                        add(call, col, x, y)
        elif flg == 1:
            pos += ((nloop * nreg + 1) // 2) * 16
        else:
            pos += nloop * 16
        if (lo >> 15) & 1:
            return


off = 0
while off + 12 <= len(data):
    call, pc, size = struct.unpack_from('<III', data, off)
    off += 12
    call_pc[call] = pc
    handle(call, data[off:off + size])
    off += size

for call in sorted(calls):
    for col, (n, x0, y0, x1, y1) in calls[call].items():
        print(f'call {call:4d} pc=0x{call_pc[call]:04x} rgba={col} n={n} bb=({x0:.1f},{y0:.1f})-({x1:.1f},{y1:.1f})')
