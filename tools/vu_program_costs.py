"""Which VU microprograms the VU1 time goes to: maps every call of a PS2X_VU1_DUMP directory to the
static program it runs (tools/vu_inventory.py finds the 74 programs in the ELF) and sums the VU1
cycles of each (VU1State.cycles after - before the call).
With --times <file> (one dump dir only; written by `vu1replay <dir> --call-times <file>`) it also sums
the host time of each call in the replay.
usage: python tools/vu_program_costs.py <elf> <dump dir> [<dump dir> ...] [--times <file>]"""
import collections
import glob
import hashlib
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vu_inventory  # noqa: E402

CYCLES_OFFSET = 624  # VU1State: vf 512, vi 64, acc 16, q p i r pc(608) mac clip status 32, then u64 cycles


def main():
    args = sys.argv[1:]
    times = {}
    if '--times' in args:
        k = args.index('--times')
        for line in open(args[k + 1]):
            parts = line.split()
            times[int(parts[0])] = float(parts[3])
        del args[k:k + 2]
    elf, dirs = args[0], args[1:]
    segs = vu_inventory.load_image(elf)
    programs = vu_inventory.find_programs(segs)
    images = {a: vu_inventory.build_image(p[1]) for a, p in programs.items()}
    by_size = sorted(images, key=lambda a: -len(images[a]))
    cache = {}
    total_cycles = 0
    per_prog = collections.Counter()
    per_entry = collections.Counter()
    calls = collections.Counter()
    host = collections.Counter()
    host_entry = collections.Counter()
    for d in dirs:
        for meta_path in sorted(glob.glob(os.path.join(d, 'vu1_*_meta.bin'))):
            base = meta_path[:-len('meta.bin')]
            try:
                meta_raw = open(meta_path, 'rb').read()
                code = open(base + 'code.bin', 'rb').read()
                pre = open(base + 'prestate.bin', 'rb').read()
                post = open(base + 'poststate.bin', 'rb').read()
            except OSError:
                continue
            if len(meta_raw) < 16 or len(code) < 16384 or len(pre) < 640 or len(post) < 640:
                continue  # the last call of a dump cut off at exit
            meta = struct.unpack('<4I', meta_raw[:16])
            index = int(os.path.basename(meta_path).split('_')[1])
            cyc = struct.unpack_from('<Q', post, CYCLES_OFFSET)[0] - struct.unpack_from('<Q', pre, CYCLES_OFFSET)[0]
            pc = meta[0] if meta[0] != 0xFFFFFFFF else struct.unpack_from('<I', pre, 608)[0]
            h = hashlib.sha1(code).digest()
            if h not in cache:
                words = struct.unpack('<2048Q', code)
                found = None
                for a in by_size:
                    img = images[a]
                    if all(words[i] == w for i, w in img.items()):
                        found = a
                        break
                cache[h] = found
            prog = cache[h]
            total_cycles += cyc
            per_prog[prog] += cyc
            per_entry[(prog, pc)] += cyc
            calls[prog] += 1
            ns = times.get(index, 0.0)
            host[prog] += ns
            host_entry[(prog, pc)] += ns
    total_host = sum(host.values()) or 1.0
    print('calls %d, VU1 cycles %d, host time %.1f ms' % (sum(calls.values()), total_cycles, total_host / 1e6))
    print('program   share   cycles      calls  cycles/call  instr   host%   ns/cycle')
    for prog, c in per_prog.most_common():
        n = len(images[prog]) if prog else 0
        print('%-8s %6.1f%% %10d %8d %10.0f  %5d  %6.1f%%  %6.2f' % (
            '%08x' % prog if prog else '?', 100.0 * c / total_cycles, c, calls[prog], c / max(1, calls[prog]), n,
            100.0 * host[prog] / total_host, host[prog] / max(1, c)))
    print('hottest entries (program, entry pc): cycles%, host%, ns/cycle')
    for (prog, pc), c in per_entry.most_common(14):
        print('  %s @%04x  %5.1f%%  %5.1f%%  %6.2f' % ('%08x' % prog if prog else '?', pc, 100.0 * c / total_cycles,
                                                   100.0 * host_entry[(prog, pc)] / total_host,
                                                   host_entry[(prog, pc)] / max(1, c)))


if __name__ == '__main__':
    main()
