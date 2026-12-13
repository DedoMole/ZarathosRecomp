"""Prints decompiled functions by address from the decompiled C (DecompileAll output).
usage: python tools/decomp_show.py <decomp dir> <hexaddr> [<hexaddr> ...] [--max-lines N]"""
import os
import re
import sys

args = [a for a in sys.argv[1:]]
max_lines = 10 ** 9
if '--max-lines' in args:
    i = args.index('--max-lines')
    max_lines = int(args[i + 1])
    del args[i:i + 2]
root, addrs = args[0], [int(a, 16) for a in args[1:]]
head = re.compile(r'^ \* \S+ @ 0x([0-9a-f]+) \.\. ')
for a in addrs:
    path = os.path.join(root, 'ee_%08x.c' % (a & ~0xFFFF))
    lines = open(path, encoding='utf-8', errors='replace').read().split('\n')
    start = None
    for k, line in enumerate(lines):
        m = head.match(line)
        if m and int(m.group(1), 16) <= a:
            start = k - 1
        elif m and int(m.group(1), 16) > a:
            break
    if start is None:
        print('0x%08x: not found' % a)
        continue
    end = start + 1
    while end < len(lines) and not lines[end].startswith('/* ====='):
        end += 1
    body = lines[start:end]
    print('\n'.join(body[:max_lines]))
    if len(body) > max_lines:
        print('... (%d more lines)' % (len(body) - max_lines))
