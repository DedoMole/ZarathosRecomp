"""Count the instructions of one function of a /FAs listing per source line.
usage: asm_lines.py <listing.asm> <function name substring>"""
import re
import sys
from collections import Counter

text = open(sys.argv[1], encoding='latin-1').read().split('\n')
name = sys.argv[2]
start = next(i for i, t in enumerate(text) if name in t and 'PROC' in t)
end = next(i for i in range(start + 1, len(text)) if 'ENDP' in text[i])
cur_file = cur_line = None
by = Counter()
for t in text[start:end]:
    m = re.match(r';\s*File\s+(.*)$', t)
    if m:
        cur_file = re.split(r'[\\/]', m.group(1).strip())[-1]
        continue
    m = re.match(r';\s*(\d+)\s*:', t)
    if m:
        cur_line = int(m.group(1))
        continue
    if re.match(r'^\s+[a-z][a-z0-9]*(\s|$)', t):
        by[(cur_file, cur_line)] += 1
total = sum(by.values())
files = Counter()
for (f, _), n in by.items():
    files[f] += n
print('instructions', total)
for f, n in files.most_common():
    print(f'  {n:5d}  {f}')
print('--- top source lines')
for (f, l), n in by.most_common(int(sys.argv[3]) if len(sys.argv) > 3 else 25):
    print(f'  {n:4d}  {f}:{l}')
