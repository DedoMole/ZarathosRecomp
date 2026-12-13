"""Minimal PS2 VU micro-mode disassembler (upper + lower pairs).

usage: python vudis.py <code.bin> [start_qw_hex] [count]
Each 64-bit pair is printed as: addr(byte/8) | upper | lower.
"""
import struct
import sys

BC = 'xyzw'


def dest(d):
    return ''.join(c for i, c in enumerate('xyzw') if d & (8 >> i))


UPPER = {}
for i, n in enumerate(['ADD', 'SUB', 'MADD', 'MSUB', 'MAX', 'MINI', 'MUL']):
    for b in range(4):
        UPPER[i * 4 + b] = (n + BC[b], 'bc')
UPPER.update({
    0x1C: ('MULq', 'q'), 0x1D: ('MAXi', 'i'), 0x1E: ('MULi', 'i'), 0x1F: ('MINIi', 'i'),
    0x20: ('ADDq', 'q'), 0x21: ('MADDq', 'q'), 0x22: ('ADDi', 'i'), 0x23: ('MADDi', 'i'),
    0x24: ('SUBq', 'q'), 0x25: ('MSUBq', 'q'), 0x26: ('SUBi', 'i'), 0x27: ('MSUBi', 'i'),
    0x28: ('ADD', '3'), 0x29: ('MADD', '3'), 0x2A: ('MUL', '3'), 0x2B: ('MAX', '3'),
    0x2C: ('SUB', '3'), 0x2D: ('MSUB', '3'), 0x2E: ('OPMSUB', '3'), 0x2F: ('MINI', '3'),
})
UPPER2 = {}
for i, n in enumerate(['ADDA', 'SUBA', 'MADDA', 'MSUBA']):
    for b in range(4):
        UPPER2[i * 4 + b] = (n + BC[b], 'abc')
for b in range(4):
    UPPER2[0x18 + b] = ('MULA' + BC[b], 'abc')
UPPER2.update({
    0x10: ('ITOF0', 'cv'), 0x11: ('ITOF4', 'cv'), 0x12: ('ITOF12', 'cv'), 0x13: ('ITOF15', 'cv'),
    0x14: ('FTOI0', 'cv'), 0x15: ('FTOI4', 'cv'), 0x16: ('FTOI12', 'cv'), 0x17: ('FTOI15', 'cv'),
    0x1C: ('MULAq', 'aq'), 0x1D: ('ABS', 'cv'), 0x1E: ('MULAi', 'ai'), 0x1F: ('CLIP', 'clip'),
    0x20: ('ADDAq', 'aq'), 0x21: ('MADDAq', 'aq'), 0x22: ('ADDAi', 'ai'), 0x23: ('MADDAi', 'ai'),
    0x24: ('SUBAq', 'aq'), 0x25: ('MSUBAq', 'aq'), 0x26: ('SUBAi', 'ai'), 0x27: ('MSUBAi', 'ai'),
    0x28: ('ADDA', 'a3'), 0x29: ('MADDA', 'a3'), 0x2A: ('MULA', 'a3'), 0x2C: ('SUBA', 'a3'),
    0x2D: ('MSUBA', 'a3'), 0x2E: ('OPMULA', 'a3'), 0x2F: ('NOP', 'nop'),
})


def upper(w):
    flags = ''.join(f for b, f in ((31, 'I'), (30, 'E'), (29, 'M'), (28, 'D'), (27, 'T')) if w >> b & 1)
    d = dest((w >> 21) & 0xF)
    ft = (w >> 16) & 0x1F
    fs = (w >> 11) & 0x1F
    fd = (w >> 6) & 0x1F
    op = w & 0x3F
    if (op & 0x3C) == 0x3C:
        op2 = (((w >> 6) & 0x1F) << 2) | (w & 3)
        name, kind = UPPER2.get(op2, (f'?u2_{op2:02x}', 'nop'))
        if kind == 'abc':
            txt = f'{name}.{d} ACC, vf{fs:02d}, vf{ft:02d}{BC[w & 3]}'
        elif kind == 'cv':
            txt = f'{name}.{d} vf{ft:02d}, vf{fs:02d}'
        elif kind == 'aq':
            txt = f'{name}.{d} ACC, vf{fs:02d}, Q'
        elif kind == 'ai':
            txt = f'{name}.{d} ACC, vf{fs:02d}, I'
        elif kind == 'a3':
            txt = f'{name}.{d} ACC, vf{fs:02d}, vf{ft:02d}'
        elif kind == 'clip':
            txt = f'CLIPw.xyz vf{fs:02d}, vf{ft:02d}w'
        else:
            txt = name
    else:
        name, kind = UPPER.get(op, (f'?u_{op:02x}', '3'))
        if kind == 'bc':
            txt = f'{name}.{d} vf{fd:02d}, vf{fs:02d}, vf{ft:02d}{BC[op & 3]}'
        elif kind == 'q':
            txt = f'{name}.{d} vf{fd:02d}, vf{fs:02d}, Q'
        elif kind == 'i':
            txt = f'{name}.{d} vf{fd:02d}, vf{fs:02d}, I'
        else:
            txt = f'{name}.{d} vf{fd:02d}, vf{fs:02d}, vf{ft:02d}'
    return (f'[{flags}] ' if flags else '') + txt


def simm(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def lower(w, addr):
    op = (w >> 25) & 0x7F
    d = dest((w >> 21) & 0xF)
    it = (w >> 16) & 0x1F
    is_ = (w >> 11) & 0x1F
    id_ = (w >> 6) & 0x1F
    imm11 = simm(w & 0x7FF, 11)
    imm24 = w & 0xFFFFFF
    tgt = lambda: f'{(addr + 1 + imm11) & 0x7FF:03x}'
    if op == 0x40:
        f = w & 0x3F
        if (f & 0x3C) == 0x3C:
            f2 = (((w >> 6) & 0x1F) << 2) | (w & 3)
            fsf = (w >> 21) & 3
            ftf = (w >> 23) & 3
            table = {
                0x30: f'MOVE.{d} vf{it:02d}, vf{is_:02d}', 0x31: f'MR32.{d} vf{it:02d}, vf{is_:02d}',
                0x34: f'LQI.{d} vf{it:02d}, (vi{is_:02d}++)', 0x35: f'SQI.{d} vf{is_:02d}, (vi{it:02d}++)',
                0x36: f'LQD.{d} vf{it:02d}, (--vi{is_:02d})', 0x37: f'SQD.{d} vf{is_:02d}, (--vi{it:02d})',
                0x38: f'DIV Q, vf{is_:02d}{BC[fsf]}, vf{it:02d}{BC[ftf]}',
                0x39: f'SQRT Q, vf{it:02d}{BC[ftf]}', 0x3A: f'RSQRT Q, vf{is_:02d}{BC[fsf]}, vf{it:02d}{BC[ftf]}',
                0x3B: 'WAITQ', 0x3C: f'MTIR vi{it:02d}, vf{is_:02d}{BC[fsf]}', 0x3D: f'MFIR.{d} vf{it:02d}, vi{is_:02d}',
                0x3E: f'ILWR.{d} vi{it:02d}, (vi{is_:02d})', 0x3F: f'ISWR.{d} vi{it:02d}, (vi{is_:02d})',
                0x40: f'RNEXT.{d} vf{it:02d}, R', 0x41: f'RGET.{d} vf{it:02d}, R', 0x42: f'RINIT R, vf{is_:02d}{BC[fsf]}',
                0x43: f'RXOR R, vf{is_:02d}{BC[fsf]}', 0x64: f'MFP.{d} vf{it:02d}, P', 0x68: f'XTOP vi{it:02d}',
                0x69: f'XITOP vi{it:02d}', 0x6C: f'XGKICK vi{is_:02d}', 0x70: f'ESADD P, vf{is_:02d}',
                0x71: f'ERSADD P, vf{is_:02d}', 0x72: f'ELENG P, vf{is_:02d}', 0x73: f'ERLENG P, vf{is_:02d}',
                0x74: f'EATANxy P, vf{is_:02d}', 0x75: f'EATANxz P, vf{is_:02d}', 0x76: f'ESUM P, vf{is_:02d}',
                0x78: f'ESQRT P, vf{is_:02d}{BC[fsf]}', 0x79: f'ERSQRT P, vf{is_:02d}{BC[fsf]}',
                0x7A: f'ERCPR P, vf{is_:02d}{BC[fsf]}', 0x7B: 'WAITP', 0x7C: f'ESIN P, vf{is_:02d}{BC[fsf]}',
                0x7D: f'EATAN P, vf{is_:02d}{BC[fsf]}', 0x7E: f'EEXP P, vf{is_:02d}{BC[fsf]}',
            }
            return table.get(f2, f'?l2_{f2:02x}')
        table = {
            0x30: f'IADD vi{id_:02d}, vi{is_:02d}, vi{it:02d}', 0x31: f'ISUB vi{id_:02d}, vi{is_:02d}, vi{it:02d}',
            0x32: f'IADDI vi{it:02d}, vi{is_:02d}, {simm((w >> 6) & 0x1F, 5)}',
            0x34: f'IAND vi{id_:02d}, vi{is_:02d}, vi{it:02d}', 0x35: f'IOR vi{id_:02d}, vi{is_:02d}, vi{it:02d}',
        }
        return table.get(f, f'?l_{f:02x}')
    imm15 = (w & 0x7FF) | (((w >> 21) & 0xF) << 11)
    table = {
        0x00: f'LQ.{d} vf{it:02d}, {imm11}(vi{is_:02d})', 0x01: f'SQ.{d} vf{is_:02d}, {imm11}(vi{it:02d})',
        0x04: f'ILW.{d} vi{it:02d}, {imm11}(vi{is_:02d})', 0x05: f'ISW.{d} vi{it:02d}, {imm11}(vi{is_:02d})',
        0x08: f'IADDIU vi{it:02d}, vi{is_:02d}, {imm15:#x}', 0x09: f'ISUBIU vi{it:02d}, vi{is_:02d}, {imm15:#x}',
        0x10: f'FCEQ vi01, {imm24:#08x}', 0x11: f'FCSET {imm24:#08x}', 0x12: f'FCAND vi01, {imm24:#08x}',
        0x13: f'FCOR vi01, {imm24:#08x}', 0x14: f'FSEQ vi{it:02d}, {w & 0xFFF:#x}', 0x15: f'FSSET {w & 0xFFF:#x}',
        0x16: f'FSAND vi{it:02d}, {w & 0xFFF:#x}', 0x17: f'FSOR vi{it:02d}, {w & 0xFFF:#x}',
        0x18: f'FMEQ vi{it:02d}, vi{is_:02d}', 0x1A: f'FMAND vi{it:02d}, vi{is_:02d}', 0x1B: f'FMOR vi{it:02d}, vi{is_:02d}',
        0x1C: f'FCGET vi{it:02d}', 0x20: f'B {tgt()}', 0x21: f'BAL vi{it:02d}, {tgt()}', 0x24: f'JR vi{is_:02d}',
        0x25: f'JALR vi{it:02d}, vi{is_:02d}', 0x28: f'IBEQ vi{it:02d}, vi{is_:02d}, {tgt()}',
        0x29: f'IBNE vi{it:02d}, vi{is_:02d}, {tgt()}', 0x2C: f'IBLTZ vi{is_:02d}, {tgt()}',
        0x2D: f'IBGTZ vi{is_:02d}, {tgt()}', 0x2E: f'IBLEZ vi{is_:02d}, {tgt()}', 0x2F: f'IBGEZ vi{is_:02d}, {tgt()}',
    }
    return table.get(op, f'?lo_{op:02x}')


def main():
    code = open(sys.argv[1], 'rb').read()
    start = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0
    count = int(sys.argv[3]) if len(sys.argv) > 3 else len(code) // 8 - start
    for a in range(start, min(start + count, len(code) // 8)):
        lo, up = struct.unpack_from('<II', code, a * 8)
        u = upper(up)
        if up >> 31 & 1:
            l = f'LOI {struct.unpack("<f", struct.pack("<I", lo))[0]!r}'
        else:
            l = lower(lo, a)
        print(f'{a:03x}: {u:<44} | {l}')


if __name__ == '__main__':
    main()
