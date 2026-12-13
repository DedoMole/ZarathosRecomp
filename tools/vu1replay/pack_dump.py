"""Packs a PS2X_VU1_DUMP directory into <dir>/pack.bin for vu1replay (2026-12-13).
Opening the 6 files of each call took ~2 minutes for 3,000 calls on this PC (18,000 file opens);
vu1replay reads pack.bin instead when it exists, in one sequential read.
Format: for each call in index order, its 6 files (meta, code, pre, post, prestate, poststate),
each as a little-endian uint32 length followed by the file's bytes.
usage: pack_dump.py <dump dir> [<dump dir> ...]"""
import os
import struct
import sys

PARTS = ('meta', 'code', 'pre', 'post', 'prestate', 'poststate')

for d in sys.argv[1:]:
    out_path = os.path.join(d, 'pack.bin')
    tmp_path = out_path + '.tmp'
    calls = 0
    with open(tmp_path, 'wb') as out:
        while True:
            names = [os.path.join(d, 'vu1_%04u_%s.bin' % (calls, p)) for p in PARTS]
            if not all(os.path.exists(n) for n in names):
                break
            for n in names:
                with open(n, 'rb') as f:
                    data = f.read()
                out.write(struct.pack('<I', len(data)))
                out.write(data)
            calls += 1
    os.replace(tmp_path, out_path)
    print(f'{d}: {calls} calls -> {out_path} ({os.path.getsize(out_path) / 1e6:.1f} MB)')
