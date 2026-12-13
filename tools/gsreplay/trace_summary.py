"""Summarise a GS trace (PS2X_GS_TRACE) per presented frame: record counts and bytes.

usage: python trace_summary.py <trace> [--from F] [--to F]
Only frames with activity are printed.
"""
import struct
import sys


def main():
    path = sys.argv[1]
    lo = 0
    hi = 1 << 30
    if '--from' in sys.argv:
        lo = int(sys.argv[sys.argv.index('--from') + 1])
    if '--to' in sys.argv:
        hi = int(sys.argv[sys.argv.index('--to') + 1])
    with open(path, 'rb') as f:
        assert f.read(8) == b'GSTRACE1'
        frame = 0
        counts = {}
        nbytes = {}
        while True:
            head = f.read(5)
            if len(head) < 5:
                break
            kind = chr(head[0])
            size = struct.unpack_from('<I', head, 1)[0]
            if kind == 'P':
                body = f.read(size)
                if counts and lo <= frame <= hi:
                    desc = ' '.join(f'{k}={counts[k]}({nbytes[k]})' for k in sorted(counts))
                    dispfb1 = struct.unpack_from('<Q', body, 16)[0]
                    print(f'frame {frame}: {desc} dispfb1.fbp={dispfb1 & 0x1ff}')
                counts.clear()
                nbytes.clear()
                frame += 1
                if frame > hi:
                    break
                continue
            f.seek(size, 1)
            counts[kind] = counts.get(kind, 0) + 1
            nbytes[kind] = nbytes.get(kind, 0) + size
        print('total frames', frame)


if __name__ == '__main__':
    main()
