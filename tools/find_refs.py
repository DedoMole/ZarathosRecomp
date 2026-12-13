"""Find lui/addiu (or lui/load) pairs in .text that build a given address.

usage: python find_refs.py <elf> <hexaddr> [<hexaddr> ...]
"""
import struct
import sys

TEXT_OFF = 0x1000
TEXT_VA = 0x100000
TEXT_SIZE = 0x2A29A4


def refs(d, target):
    hi = ((target + 0x8000) >> 16) & 0xFFFF
    lo = target & 0xFFFF
    out = []
    for off in range(TEXT_OFF, TEXT_OFF + TEXT_SIZE, 4):
        w = struct.unpack_from('<I', d, off)[0]
        if (w >> 26) == 0x0F and (w & 0xFFFF) == hi:
            rt = (w >> 16) & 31
            for k in range(1, 16):
                w2 = struct.unpack_from('<I', d, off + 4 * k)[0]
                op = w2 >> 26
                if op in (0x09, 0x0D, 0x23, 0x2B, 0x20, 0x24, 0x21, 0x25, 0x1E, 0x1F, 0x37, 0x3F) and \
                        ((w2 >> 21) & 31) == rt and (w2 & 0xFFFF) == lo:
                    out.append(off - TEXT_OFF + TEXT_VA)
                    break
    return out


def main():
    d = open(sys.argv[1], 'rb').read()
    for a in sys.argv[2:]:
        t = int(a, 16)
        print(hex(t), [hex(x) for x in refs(d, t)])


if __name__ == '__main__':
    main()
