"""Inventory of all VU microcode shipped in SLES_543.17.

Finds the DMA chains that upload microcode (VIF MPG) in the ELF image, rebuilds each program
as the VU sees it (instruction index -> 64-bit word), disassembles it, and checks the game's
own runs against this static set:
  * the 16 KB code images of VU1 dumps (vu1dump_*/vu1_NNNN_code.bin): which programs are loaded;
  * the recorded blocks (vu1_blocks_*.txt "P <pc> <upper> <lower>" lines): every executed
    instruction must be found at the same address in some static program.

usage: python tools/vu_inventory.py <elf> <outdir> [--dumps dir ...] [--recordings file ...]
Output (game-derived, keep local): <outdir>/programs.txt, <outdir>/prog_<eeaddr>.txt (disassembly).
"""
import argparse
import collections
import glob
import hashlib
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vudis  # noqa: E402

TAG_IDS = ['refe', 'cnt', 'next', 'ref', 'refs', 'call', 'ret', 'end']


def load_image(path):
    elf = open(path, 'rb').read()
    phoff, = struct.unpack_from('<I', elf, 0x1C)
    phnum, = struct.unpack_from('<H', elf, 0x2C)
    segs = []
    for i in range(phnum):
        p_type, p_off, p_va, _pa, p_filesz = struct.unpack_from('<5I', elf, phoff + i * 32)
        if p_type == 1:
            segs.append((p_va, elf[p_off:p_off + p_filesz]))
    return segs


def vif_stream_len(cmd, num, imm, pos):
    """Bytes taken by a VIFcode (including itself) at stream byte position pos, or None."""
    if cmd in (0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x10, 0x11, 0x13, 0x14, 0x15, 0x17):
        return 4
    if cmd == 0x20:
        return 8
    if cmd in (0x30, 0x31):
        return 20
    if cmd == 0x4A:
        return 4 + (num or 256) * 8
    if cmd in (0x50, 0x51):
        pad = (-(pos + 4)) % 16
        return 4 + pad + (imm or 65536) * 16
    if cmd >= 0x60:
        vn, vl = (cmd >> 2) & 3, cmd & 3
        n = num or 256
        bits = n * (vn + 1) * (32 >> vl)
        return 4 + ((bits + 31) // 32) * 4
    return None


def parse_chain(mem, base, addr):
    """Follows a DMA chain from the tag at EE address addr. Returns (tags, mpgs, other, end)
    or None if it is not a sane microcode chain."""
    tags, mpgs, other = [], [], []
    seen = set()
    while True:
        off = addr - base
        if off < 0 or off + 16 > len(mem) or addr in seen:
            return None
        seen.add(addr)
        t0, t1 = struct.unpack_from('<2I', mem, off)
        qwc, tid = t0 & 0xFFFF, (t0 >> 28) & 7
        if (t0 >> 16) & 0x3FF or (t0 >> 31):
            return None
        name = TAG_IDS[tid]
        if name not in ('cnt', 'ret', 'end', 'next'):
            return None
        if name in ('cnt', 'ret', 'end') and t1 != 0:
            return None
        tags.append((addr, name, qwc))
        stream = mem[off + 8:off + 16 + qwc * 16]
        pos = 0
        while pos + 4 <= len(stream):
            v, = struct.unpack_from('<I', stream, pos)
            cmd, num, imm = (v >> 24) & 0x7F, (v >> 16) & 0xFF, v & 0xFFFF
            n = vif_stream_len(cmd, num, imm, pos + addr + 8)
            if n is None or pos + n > len(stream):
                return None
            if cmd == 0x4A:
                count = num or 256
                mpgs.append((imm, stream[pos + 4:pos + 4 + count * 8], addr + 8 + pos))
            elif cmd not in (0x00, 0x10, 0x11, 0x13):
                other.append((addr + 8 + pos, cmd, imm))
            pos += n
        if name in ('ret', 'end'):
            return tags, mpgs, other, addr + 16 + qwc * 16
        if name == 'cnt':
            addr = addr + 16 + qwc * 16
        else:  # next
            addr = t1 & 0x7FFFFFF0


def find_programs(segs):
    programs = {}
    continuation = set()
    for base, mem in segs:
        for off in range(0, len(mem) - 16, 16):
            v1, = struct.unpack_from('<I', mem, off + 12)
            if (v1 >> 24) & 0x7F != 0x4A:
                continue
            r = parse_chain(mem, base, base + off)
            if r is None or not r[1]:
                continue
            tags, mpgs, other, end = r
            programs[base + off] = (tags, mpgs, other, end)
            for t in tags[1:]:
                continuation.add(t[0])
    # A program that is the tail of another chain is part of that one.
    return {a: p for a, p in programs.items() if a not in continuation}


def build_image(mpgs):
    image = {}
    for vuaddr, data, _src in mpgs:
        for k in range(len(data) // 8):
            image[(vuaddr + k) & 0x7FF] = struct.unpack_from('<Q', data, k * 8)[0]
    return image


def ranges(indices):
    out = []
    for i in sorted(indices):
        if out and out[-1][1] == i - 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def disassemble(image):
    lines = []
    prev = None
    for i in sorted(image):
        if prev is not None and i != prev + 1:
            lines.append('        ...')
        w = image[i]
        lo, up = w & 0xFFFFFFFF, w >> 32
        lines.append('%04x  %08x %08x  %-34s %s' % (i * 8, up, lo, vudis.upper(up), vudis.lower(lo, i * 8)))
        prev = i
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('elf')
    ap.add_argument('outdir')
    ap.add_argument('--dumps', nargs='*', default=[])
    ap.add_argument('--recordings', nargs='*', default=[])
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    segs = load_image(a.elf)
    programs = find_programs(segs)

    images = {}
    summary = []
    for addr in sorted(programs):
        tags, mpgs, other, end = programs[addr]
        image = build_image(mpgs)
        images[addr] = image
        digest = hashlib.sha1(b''.join(struct.pack('<HQ', i, image[i]) for i in sorted(image))).hexdigest()[:12]
        ebits = [i for i in sorted(image) if (image[i] >> 32) & 0x40000000]
        rs = ' '.join('%03x-%03x' % (r[0], r[1]) for r in ranges(image))
        summary.append((addr, len(tags), end - addr, len(image), rs, len(ebits), digest, other))
        with open(os.path.join(a.outdir, 'prog_%08x.txt' % addr), 'w') as f:
            f.write('; VU microcode uploaded by the DMA chain at EE 0x%08x (%d tags, %d bytes)\n' % (addr, len(tags), end - addr))
            f.write('; %d instructions at %s; E bit at %s\n' % (len(image), rs, ' '.join('%03x' % e for e in ebits)))
            for o in other:
                f.write('; other VIFcode at 0x%08x: cmd 0x%02x imm 0x%04x\n' % o)
            f.write('\n'.join(disassemble(image)) + '\n')

    # Duplicates (same code at the same addresses).
    by_digest = collections.defaultdict(list)
    for s in summary:
        by_digest[s[6]].append(s[0])
    with open(os.path.join(a.outdir, 'programs.txt'), 'w') as f:
        f.write('ee_addr   tags bytes  instr ranges(instr idx)                          ebits digest       same_as\n')
        for s in summary:
            twins = [x for x in by_digest[s[6]] if x != s[0]]
            f.write('%08x  %4d %6d %5d %-48s %5d %s %s\n' % (s[0], s[1], s[2], s[3], s[4], s[5], s[6],
                                                          ' '.join('%08x' % t for t in twins)))
    total = sum(s[3] for s in summary)
    uniq = len(by_digest)
    print('%d microcode upload chains (%d distinct), %d instructions in all' % (len(summary), uniq, total))

    # Static instruction set per address: index -> set of words, and word -> programs.
    at = collections.defaultdict(set)
    owner = collections.defaultdict(set)
    for addr, image in images.items():
        for i, w in image.items():
            at[i].add(w)
            owner[(i, w)].add(addr)

    if a.dumps:
        seen_images = {}
        for d in a.dumps:
            for p in sorted(glob.glob(os.path.join(d, 'vu1_*_code.bin'))):
                code = open(p, 'rb').read()
                h = hashlib.sha1(code).hexdigest()[:16]
                if h in seen_images:
                    continue
                seen_images[h] = p
        print('%d distinct code images in the dumps' % len(seen_images))
        loaded = collections.Counter()
        unexplained = 0
        for h, p in seen_images.items():
            code = open(p, 'rb').read()
            words = struct.unpack('<2048Q', code[:16384])
            full = [addr for addr, image in images.items()
                    if all(words[i] == w for i, w in image.items())]
            for addr in full:
                loaded[addr] += 1
            if not full:
                unexplained += 1
        print('images with no complete static program in them: %d' % unexplained)
        print('programs found complete in dump images:', ', '.join('%08x x%d' % (k, v) for k, v in sorted(loaded.items())))

    if a.recordings:
        total = missing = 0
        miss_examples = collections.Counter()
        progs_used = collections.Counter()
        for rec in a.recordings:
            for line in open(rec):
                if not line.startswith('P '):
                    continue
                parts = line.split()
                # "P <pc bytes> <lower> <upper> ..." (memory order: lower word first)
                pc, lo, up = int(parts[1]), int(parts[2], 16), int(parts[3], 16)
                w = (up << 32) | lo
                i = (pc // 8) & 0x7FF
                total += 1
                if w in at.get(i, ()):
                    for o in owner[(i, w)]:
                        progs_used[o] += 1
                else:
                    missing += 1
                    miss_examples[(i, w)] += 1
        print('recorded instructions: %d, not in any static program at that address: %d' % (total, missing))
        for (i, w), n in miss_examples.most_common(10):
            print('  missing %04x %016x x%d' % (i * 8, w, n))
        print('programs the recorded blocks run from:', len(progs_used))


if __name__ == '__main__':
    main()
