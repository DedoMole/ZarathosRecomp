"""Share of the raster threads' busy time per source line in a line range, from a
PS2X_HOSTPROF_LINEDUMP of the GS replay (prof_replay.ps1). The 6 threads with the most samples in
gs_cpu_backend_fast.inl are taken as the raster threads; waits are left out of "busy".
usage: prof_lines.py <dump> <file name in the dump> <first line> <last line> <top N> <source file>
                     [old_from:delta ...]
The optional offsets map the dump's lines to the current source when it was edited after the
profile: a dump line L >= old_from is shown as the current line L + delta (pieces in ascending order).
Example, with prof_replay.ps1's default output and the patched PS2Recomp in tools/PS2Recomp:
  prof_lines.py build/gsreplay/out_check/gsprof_lines.txt gs_cpu_backend_fast.inl 2700 2900 20
                tools/PS2Recomp/ps2xRuntime/src/lib/gs/gs_cpu_backend_fast.inl
(2026-12-12)"""
import collections, re, sys
dump, fname, lo, hi, topn, src = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]
pieces = [tuple(map(int, p.split(':'))) for p in sys.argv[7:]]
def new_line(L):
    d = 0
    for start, delta in pieces:
        if L >= start: d = delta
    return L + d
blocks, cur = {}, None
for line in open(dump, encoding='utf-8', errors='replace'):
    m = re.match(r'# thread (\d+) total (\d+)', line)
    if m:
        cur = m.group(1); blocks[cur] = (int(m.group(2)), []); continue
    if cur and line.strip():
        n, key = line.rstrip('\n').split(' ', 1); blocks[cur][1].append((int(n), key))
fast = lambda t: sum(n for n, k in blocks[t][1] if k.startswith('gs_cpu_backend_fast.inl:'))
raster = sorted(blocks, key=fast, reverse=True)[:6]
busy = 0; lines = collections.Counter()
for t in raster:
    for n, key in blocks[t][1]:
        if 'Wait' in key or 'Sleep' in key: continue
        busy += n
        m = re.match(r'(.*):(\d+)$', key.split(' ')[0])
        if m and m.group(1) == fname and lo <= int(m.group(2)) <= hi:
            lines[int(m.group(2))] += n
text = open(src, encoding='utf-8', errors='replace').read().split('\n')
print(f'old lines {lo}-{hi}: {100.0 * sum(lines.values()) / busy:.2f}% of raster busy')
for L, n in sorted(lines.items(), key=lambda x: -x[1])[:topn]:
    nl = new_line(L)
    print(f'  {100.0 * n / busy:5.2f}%  {L}->{nl}  {text[nl - 1].strip()[:95]}')
