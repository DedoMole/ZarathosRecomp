"""Per-window table of a game run log (<tag>.err.txt): one row per PS2X_SCHED_STATS report (every 5 s)
with the game's frame rate (eeflips/s), the frames shown, the worst gap and the VU1 activity of the
same window (compiled block runs, interpreted pairs, misses).
usage: python tools/run_windows.py <tag>.err.txt [first window] [last window]"""
import re
import sys

path = sys.argv[1]
first = int(sys.argv[2]) if len(sys.argv) > 2 else 0
last = int(sys.argv[3]) if len(sys.argv) > 3 else 10 ** 9
rows = []
cur = None
for line in open(path, encoding='utf-8', errors='replace'):
    if line.startswith('[sched/s]'):
        def f(name):
            m = re.search(r'\b' + re.escape(name) + r'=([0-9.]+)', line)
            return float(m.group(1)) if m else 0.0
        cur = {'ee': f('eeflips/s'), 'shown': f('shown/s'), 'gap': f('gapmax'), 'hitch': f('hitches'),
               'blocks': None, 'pairs': None, 'miss': None}
        rows.append(cur)
    elif line.startswith('[vu1] compiled') and cur is not None:
        m = re.search(r'blocks=(\d+) entries without variant=(\d+) .*interpreted pairs=(\d+)', line)
        if m:
            cur['blocks'], cur['miss'], cur['pairs'] = int(m.group(1)), int(m.group(2)), int(m.group(3))
print('win  t(s)  eeflips  shown  gapmax  hitch  vu1 blocks/5s  misses  interp pairs')
for i, r in enumerate(rows):
    if first <= i <= last:
        print('%3d %5d  %7.1f %6.1f %7.0f %6.0f  %12s %7s %12s' % (
            i, 5 * (i + 1), r['ee'], r['shown'], r['gap'], r['hitch'],
            '-' if r['blocks'] is None else r['blocks'], '-' if r['miss'] is None else r['miss'],
            '-' if r['pairs'] is None else r['pairs']))
