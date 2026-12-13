"""Hottest symbols of one thread over a range of profiler reports of a PS2X_HOSTPROF_LINEDUMP (the
dump is cumulative per report: the range's samples are last block - block before the range).
Recompiled game functions (FUN_xxxxxxxx) get their decompiled name from names.csv
(tools/decomp_names.py) when they have one.
usage: prof_top.py <linedump> <thread id> <from report> <to report> [top N, default 25]
       [--names build/decomp/named/names.csv]"""
import os
import re
import sys
from collections import Counter

args = sys.argv[1:]
names_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'build', 'decomp', 'named', 'names.csv')
if '--names' in args:
    k = args.index('--names')
    names_path = args[k + 1]
    del args[k:k + 2]
path, tid, r_from, r_to = args[0], args[1], int(args[2]), int(args[3])
top = int(args[4]) if len(args) > 4 else 25

names = {}
try:
    for line in open(names_path, encoding='utf-8'):
        parts = line.rstrip('\n').split(',')
        if len(parts) >= 2 and re.fullmatch(r'(0x)?[0-9a-fA-F]{8}', parts[0]):
            names[int(parts[0], 16)] = parts[1]
except OSError:
    pass

blocks = open(path, encoding='utf-8', errors='replace').read().split('# thread ')[1:]
report, seen = 0, set()
snap = {}  # report -> (total, Counter) for this thread
for b in blocks:
    head, _, body = b.partition('\n')
    t = head.split()[0]
    if t in seen:
        report += 1
        seen = set()
    seen.add(t)
    if t != tid:
        continue
    c = Counter()
    for line in body.split('\n'):
        if line.strip():
            n, k = line.split(' ', 1)
            c[re.sub(r':\d+$', '', k.replace(' (no line)', ''))] += int(n)
    snap[report] = (int(head.split('total ')[1]), c)
end = max(r for r in snap if r <= r_to)
start = max([r for r in snap if r < r_from], default=None)
total, cur = snap[end]
if start is not None:
    total -= snap[start][0]
    cur = cur - snap[start][1]
print('thread %s, reports %d..%d: %d samples' % (tid, r_from, end, total))
for k, v in cur.most_common(top):
    m = re.match(r'FUN_([0-9a-fA-F]{8})', k)
    extra = ''
    if m and int(m.group(1), 16) in names and not names[int(m.group(1), 16)].startswith('FUN_'):
        extra = '  = ' + names[int(m.group(1), 16)]
    print('  %5.1f%%  %s%s' % (100.0 * v / max(1, total), k[:90], extra))
