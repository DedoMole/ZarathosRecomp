"""For each normalization load in vu1_gen.inl (nvK = vuNormalize4(_mm_loadu_ps(s.vf[K])) and
nacc = ...s.acc...), find what last wrote the register inside the same block function and group
the profile samples (PS2X_HOSTPROF_LINEDUMP) by that origin.
usage: prof_norm_origin.py <linedump> <vu1_gen.inl>"""
import re
import sys
from collections import Counter, defaultdict

dump_path, inl_path = sys.argv[1], sys.argv[2]
inl = open(inl_path, encoding='utf-8').read().split('\n')

blocks = open(dump_path, encoding='utf-8', errors='replace').read().split('# thread ')
best = max(blocks[1:], key=lambda b: int(b.split('\n', 1)[0].split('total ')[1]))
total = int(best.split('\n', 1)[0].split('total ')[1])
samples = Counter()
for line in best.split('\n')[1:]:
    if not line.strip():
        continue
    count, key = line.split(' ', 1)
    m = re.match(r'vu1_gen\.inl:(\d+)$', key)
    if m:
        samples[int(m.group(1))] += int(count)

load_re = re.compile(r'^\s+(nv(\d+)|nacc) = vuNormalize4\(_mm_loadu_ps\((s\.vf\[(\d+)\]|s\.acc)\)\);')
groups = Counter()
counts = Counter()
dist = defaultdict(list)
for i, text in enumerate(inl):
    m = load_re.match(text)
    if not m:
        continue
    reg = m.group(3)  # s.vf[K] or s.acc
    origin = 'first read in block'
    gap = None
    for j in range(i - 1, -1, -1):
        t = inl[j]
        if 'static int blk_' in t:
            break
        if 'vu.exec' in t or 'Capture' in t:
            origin = 'after interpreter call'
            gap = i - j
            break
        if t.strip().startswith(reg + '['):
            # what kind of commit: scalar lanes copied from a local
            origin = 'after lane-wise commit'
            gap = i - j
            break
    key = origin
    if gap is not None:
        key += ' (<=12 lines)' if gap <= 12 else ' (>12 lines)'
    groups[key] += samples.get(i + 1, 0)
    counts[key] += 1
for k, v in groups.most_common():
    print(f'{100.0 * v / total:5.2f}% of thread  {counts[k]:5d} loads  {k}')
