"""Find functions Ghidra missed: linear-sweep the .text gaps not covered by the Ghidra CSV map.
A new function starts at the first non-NOP word of a gap and after every `jr $ra` + delay slot.
Also report .data/.rodata words that point at those starts (vtables / callback tables)."""
import csv, struct, sys
elf, csvp, out = sys.argv[1], sys.argv[2], sys.argv[3]
d = open(elf, 'rb').read()
TEXT_VA, TEXT_OFF, TEXT_END = 0x100000, 0x1000, 0x100000 + 0x2a29a4
def word(va): return struct.unpack_from('<I', d, TEXT_OFF + (va - TEXT_VA))[0]
rows = [(int(r['Start'], 16), int(r['End'], 16)) for r in csv.DictReader(open(csvp))]
cov = bytearray((TEXT_END - TEXT_VA) // 4)
for s, e in rows:
    for a in range(max(s, TEXT_VA), min(e, TEXT_END), 4): cov[(a - TEXT_VA) // 4] = 1
JR_RA = 0x03e00008
starts = []; gap_words = 0
i = 0; n = len(cov)
while i < n:
    if cov[i]: i += 1; continue
    j = i
    while j < n and not cov[j]: j += 1
    gap_words += j - i
    k = i; expect_start = True
    while k < j:
        va = TEXT_VA + k * 4; w = word(va)
        if expect_start:
            if w != 0: starts.append(va); expect_start = False
        if w == JR_RA: k += 2; expect_start = True; continue
        k += 1
    i = j
# data references into code
DATA = [(0x3a5600, 0x2a6600, 0x1d2aa8), (0x578180, 0x479180, 0x37c48), (0x5b0800, 0x4b1800, 0xa50)]
refs = set()
for va, off, sz in DATA:
    for o in range(0, sz, 4):
        v = struct.unpack_from('<I', d, off + o)[0]
        if TEXT_VA <= v < TEXT_END and v % 4 == 0: refs.add(v)
s_set = set(starts)
print(f"uncovered .text: {gap_words} words ({gap_words*4/1024:.1f} KiB); gap function starts: {len(starts)}; "
      f"of those referenced from data: {len(s_set & refs)}")
gap_refs = sorted(r for r in refs if not cov[(r - TEXT_VA) // 4] and r not in s_set)
print(f"data-referenced addresses inside gaps (not gap starts): {len(gap_refs)}")
with open(out, 'w') as f:
    for a in sorted(set(starts) | set(gap_refs)): f.write(f"sub_{a:08X}@0x{a:08X}\n")
