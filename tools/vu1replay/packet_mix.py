"""Triangles produced by each VU1 call, from `vu1replay <dumps> --packets FILE`: counts zero-area
(collapsed) triangles per microprogram start pc, and lists the calls that produce them.
usage: packet_mix.py packets.bin [max calls listed]"""
import struct
import sys
from collections import Counter, defaultdict

data = open(sys.argv[1], 'rb').read()
max_list = int(sys.argv[2]) if len(sys.argv) > 2 else 20

per_pc_tris = Counter()
per_pc_deg = Counter()
per_call = defaultdict(lambda: [0, 0, None])  # tris, degenerate, pc
sample_points = defaultdict(Counter)


def area2(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])


def handle_packet(call, pc, pkt):
    pos = 0
    prim_type = 3
    verts = []

    def kick(xy, adc):
        nonlocal verts
        verts.append(xy)
        if prim_type in (3,):  # triangle list
            if len(verts) == 3:
                tri = verts
                verts = []
                if not adc:
                    emit(tri)
        elif prim_type == 4:  # strip
            if len(verts) > 3:
                verts = verts[-3:]
            if len(verts) == 3 and not adc:
                emit(verts)
        elif prim_type == 5:  # fan
            if len(verts) > 3:
                verts = [verts[0]] + verts[-2:]
            if len(verts) == 3 and not adc:
                emit(verts)
        else:
            verts = verts[-3:]

    def emit(tri):
        per_call[call][0] += 1
        per_pc_tris[pc] += 1
        if abs(area2(*tri)) < 0.001:
            per_call[call][1] += 1
            per_pc_deg[pc] += 1
            sample_points[pc][(round(tri[0][0], 1), round(tri[0][1], 1))] += 1

    while pos + 16 <= len(pkt):
        lo, hi = struct.unpack_from('<QQ', pkt, pos)
        pos += 16
        nloop = lo & 0x7FFF
        pre = (lo >> 46) & 1
        prim = (lo >> 47) & 0x7FF
        flg = (lo >> 58) & 3
        nreg = (lo >> 60) & 0xF or 16
        regs = [(hi >> (4 * i)) & 0xF for i in range(nreg)]
        if pre:
            prim_type = prim & 7
            verts = []
        if flg == 0:  # PACKED
            for _ in range(nloop):
                for r in regs:
                    if pos + 16 > len(pkt):
                        return
                    a, b = struct.unpack_from('<QQ', pkt, pos)
                    pos += 16
                    if r == 0x0:  # PRIM
                        prim_type = a & 7
                        verts = []
                    elif r in (0x4, 0x5):  # XYZF2 / XYZ2 (packed)
                        x = (a & 0xFFFF) / 16.0
                        y = ((a >> 32) & 0xFFFF) / 16.0
                        adc = (b >> 47) & 1
                        kick((x, y), adc)
                    elif r == 0xE:  # A+D
                        addr = b & 0xFF
                        if addr == 0x00:
                            prim_type = a & 7
                            verts = []
                        elif addr in (0x04, 0x05, 0x0C, 0x0D):
                            x = (a & 0xFFFF) / 16.0
                            y = ((a >> 16) & 0xFFFF) / 16.0
                            kick((x, y), addr in (0x0C, 0x0D))
        elif flg == 1:  # REGLIST
            n = nloop * nreg
            words = []
            for _ in range((n + 1) // 2):
                if pos + 16 > len(pkt):
                    return
                words += struct.unpack_from('<QQ', pkt, pos)
                pos += 16
            for i in range(n):
                r = regs[i % nreg]
                a = words[i]
                if r == 0x0:
                    prim_type = a & 7
                    verts = []
                elif r in (0x4, 0x5):
                    kick(((a & 0xFFFF) / 16.0, ((a >> 16) & 0xFFFF) / 16.0), False)
        else:  # IMAGE
            pos += nloop * 16
        if (lo >> 15) & 1:  # EOP
            return


off = 0
while off + 12 <= len(data):
    call, pc, size = struct.unpack_from('<III', data, off)
    off += 12
    handle_packet(call, pc, data[off:off + size])
    off += size

tris = sum(per_pc_tris.values())
deg = sum(per_pc_deg.values())
print(f'{len(per_call)} calls with triangles, {tris} triangles, {deg} zero-area ({100.0 * deg / max(1, tris):.1f}%)')
print('by microprogram start pc:')
for pc, n in per_pc_tris.most_common(16):
    d = per_pc_deg[pc]
    pcs = 'MSCNT' if pc == 0xFFFFFFFF else f'0x{pc:04x}'
    print(f'  {pcs:>6}: {n:7d} triangles, {d:7d} zero-area ({100.0 * d / n:5.1f}%)  common points {sample_points[pc].most_common(3)}')
print('calls with the most zero-area triangles:')
for call, (n, d, _) in sorted(per_call.items(), key=lambda kv: -kv[1][1])[:max_list]:
    print(f'  call {call}: {n} triangles, {d} zero-area')
