"""Dump GIF packets of one frame of a GS trace with A+D register decoding.

usage: python trace_packets.py <trace> <frame> [--max-ad N] [--packet K]
"""
import struct
import sys

REG_NAMES = {
    0x00: 'PRIM', 0x01: 'RGBAQ', 0x02: 'ST', 0x03: 'UV', 0x04: 'XYZF2', 0x05: 'XYZ2', 0x06: 'TEX0_1', 0x07: 'TEX0_2',
    0x08: 'CLAMP_1', 0x09: 'CLAMP_2', 0x0A: 'FOG', 0x0C: 'XYZF3', 0x0D: 'XYZ3', 0x14: 'TEX1_1', 0x15: 'TEX1_2',
    0x16: 'TEX2_1', 0x17: 'TEX2_2', 0x18: 'XYOFFSET_1', 0x19: 'XYOFFSET_2', 0x1A: 'PRMODECONT', 0x1B: 'PRMODE',
    0x1C: 'TEXCLUT', 0x22: 'SCANMSK', 0x34: 'MIPTBP1_1', 0x35: 'MIPTBP1_2', 0x36: 'MIPTBP2_1', 0x37: 'MIPTBP2_2',
    0x3B: 'TEXA', 0x3D: 'FOGCOL', 0x3F: 'TEXFLUSH', 0x40: 'SCISSOR_1', 0x41: 'SCISSOR_2', 0x42: 'ALPHA_1',
    0x43: 'ALPHA_2', 0x44: 'DIMX', 0x45: 'DTHE', 0x46: 'COLCLAMP', 0x47: 'TEST_1', 0x48: 'TEST_2', 0x49: 'PABE',
    0x4A: 'FBA_1', 0x4B: 'FBA_2', 0x4C: 'FRAME_1', 0x4D: 'FRAME_2', 0x4E: 'ZBUF_1', 0x4F: 'ZBUF_2',
    0x50: 'BITBLTBUF', 0x51: 'TRXPOS', 0x52: 'TRXREG', 0x53: 'TRXDIR', 0x54: 'HWREG', 0x60: 'SIGNAL',
    0x61: 'FINISH', 0x62: 'LABEL', 0x7F: 'NOP',
}


def frame_packets(path, want):
    with open(path, 'rb') as f:
        assert f.read(8) == b'GSTRACE1'
        frame = 0
        while True:
            head = f.read(5)
            if len(head) < 5:
                return
            kind = chr(head[0])
            size = struct.unpack_from('<I', head, 1)[0]
            if kind == 'P':
                f.seek(size, 1)
                frame += 1
                if frame > want:
                    return
                continue
            if frame == want:
                yield kind, f.read(size)
            else:
                f.seek(size, 1)


def dump_packet(data, max_ad):
    off = 0
    while off + 16 <= len(data):
        lo, hi = struct.unpack_from('<QQ', data, off)
        nloop = lo & 0x7FFF
        eop = (lo >> 15) & 1
        pre = (lo >> 46) & 1
        prim = (lo >> 47) & 0x7FF
        flg = (lo >> 58) & 3
        nreg = (lo >> 60) & 0xF or 16
        regs = [(hi >> (4 * i)) & 0xF for i in range(nreg)]
        print(f'  @{off} GIFtag nloop={nloop} eop={eop} pre={pre} prim={prim:03x} flg={flg} nreg={nreg} regs={regs}')
        off += 16
        if flg == 0:
            shown = 0
            for loop in range(nloop):
                for r in regs:
                    qlo, qhi = struct.unpack_from('<QQ', data, off)
                    off += 16
                    if shown >= max_ad:
                        continue
                    shown += 1
                    if r == 0xE:
                        reg = qhi & 0xFF
                        print(f'      A+D {REG_NAMES.get(reg, hex(reg))} = {qlo:016x}')
                    elif r == 0x5 or r == 0x4:
                        x = (qlo & 0xFFFF) / 16.0
                        y = ((qlo >> 32) & 0xFFFF) / 16.0
                        adc = (qhi >> 47) & 1
                        print(f'      XYZ{"F" if r == 4 else ""}2 ({x:.2f},{y:.2f}) adc={adc}')
                    else:
                        print(f'      r{r:x} lo={qlo:016x} hi={qhi:016x}')
            if shown >= max_ad and nloop * nreg > max_ad:
                print(f'      ... ({nloop * nreg - max_ad} more)')
        elif flg == 1:
            off += ((nloop * nreg + 1) & ~1) * 8
        else:
            off += nloop * 16


def main():
    path = sys.argv[1]
    frame = int(sys.argv[2])
    max_ad = 8
    only = None
    if '--max-ad' in sys.argv:
        max_ad = int(sys.argv[sys.argv.index('--max-ad') + 1])
    if '--packet' in sys.argv:
        only = int(sys.argv[sys.argv.index('--packet') + 1])
    for i, (kind, data) in enumerate(frame_packets(path, frame)):
        if only is not None and i != only:
            continue
        if kind == 'M':
            code, a, b = struct.unpack_from('<III', data, 0)
            names = {1: 'MSKPATH3', 2: 'FLUSH', 3: 'GIF-DMA', 4: 'P3-RELEASE', 5: 'MSCAL', 6: 'DIRECT', 7: 'VIF1-DMA'}
            print(f'[{i}] M {names.get(code, code)} a={a:#x} b={b}')
            continue
        print(f'[{i}] {kind} {len(data)} bytes')
        if kind in 'GN':
            dump_packet(data, max_ad)


if __name__ == '__main__':
    main()
