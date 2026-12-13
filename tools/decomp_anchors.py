"""Prints, per 16 KB of EE code, how many functions there are and which strings and SDK names
they reference, to find library boundaries in the decompiled output.
usage: python tools/decomp_anchors.py <decomp raw dir> <names_sdk.txt> [step_kb]"""
import glob
import os
import re
import sys

raw, sdk = sys.argv[1], sys.argv[2]
step = int(sys.argv[3]) * 1024 if len(sys.argv) > 3 else 16384
names = {}
for line in open(sdk):
    a, n = line.split()[:2]
    names[int(a, 16)] = n
head = re.compile(r'^ \* (\S+) @ 0x([0-9a-f]+) \.\. 0x([0-9a-f]+) \((\d+) bytes\)')
funcs = []
for path in sorted(glob.glob(os.path.join(raw, 'ee_*.c'))):
    cur = None
    in_str = False
    for line in open(path, encoding='utf-8', errors='replace'):
        m = head.match(line)
        if m:
            cur = {'addr': int(m.group(2), 16), 'size': int(m.group(4)), 'strings': []}
            funcs.append(cur)
            in_str = False
            continue
        if cur is None:
            continue
        if line.startswith(' * strings:'):
            in_str = True
            continue
        if in_str:
            if line.startswith(' *   '):
                cur['strings'].append(line[5:].strip())
                continue
            in_str = False
groups = {}
for f in funcs:
    g = groups.setdefault(f['addr'] // step, {'n': 0, 'bytes': 0, 'strings': [], 'sdk': []})
    g['n'] += 1
    g['bytes'] += f['size']
    if f['addr'] in names:
        g['sdk'].append(names[f['addr']])
    g['strings'].extend(f['strings'])
for k in sorted(groups):
    g = groups[k]
    strs = [s for s in g['strings'] if len(s) > 6]
    print('%08x %4d fn %7d B | sdk: %s | %s' % (k * step, g['n'], g['bytes'], ' '.join(g['sdk'][:4]),
                                              ' ; '.join(s[:60] for s in strs[:5])))
