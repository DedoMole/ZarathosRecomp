"""Per 5-second window of each run of an ab_gameplay.ps1 A/B: game frames (eeflips/s), the longest
gap between new frames on screen, hitches, and the VU block coverage of the [vu1] line before it
(entries without variant, content hits, interpreted pairs).
usage: python tools/ab_windows.py <tag> [first window to show] [--dir <log folder>]
       reads <log folder>/<tag>_A1.err.txt, <tag>_B1.err.txt, ... (the per-run logs; default:
       build/runs, where ab_gameplay.ps1 writes them)"""
import glob
import os
import re
import sys

args = sys.argv[1:]
log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'build', 'runs')
if '--dir' in args:
    k = args.index('--dir')
    log_dir = args[k + 1]
    del args[k:k + 2]
tag = args[0]
first = int(args[1]) if len(args) > 1 else 0
runs = []
for path in glob.glob(os.path.join(log_dir, f'{tag}_*.err.txt')):
    m = re.search(r'_([AB])(\d+)\.err\.txt$', path)
    if m:
        runs.append((int(m.group(2)), m.group(1), path))
for rnd, side, path in sorted(runs):
    vu1 = None
    rows = []
    for line in open(path, errors='replace'):
        if line.startswith('[vu1] compiled'):
            m = re.search(r'entries without variant=(\d+)', line)
            c = re.search(r'content hits=(\d+)', line)
            p = re.search(r'interpreted pairs=(\d+)', line)
            vu1 = (int(m.group(1)) if m else None, int(c.group(1)) if c else None,
                   int(p.group(1)) if p else None)
        elif line.startswith('[sched/s]'):
            ee = re.search(r'eeflips/s=([0-9.]+)', line)
            gap = re.search(r'gapmax=(\d+)ms', line)
            hit = re.search(r'hitches=(\d+)', line)
            rows.append((float(ee.group(1)) if ee else 0.0, int(gap.group(1)) if gap else 0,
                         int(hit.group(1)) if hit else 0, vu1))
    worst = max((r[3][0] for r in rows if r[3] and r[3][0] is not None), default=0)
    print(f'{os.path.basename(path)[:-8]}: {len(rows)} windows, most misses in a window {worst}')
    for i, (ee, gap, hit, v) in enumerate(rows):
        if i < first:
            continue
        miss, content, pairs = (('-' if x is None else x) for x in v) if v else ('-', '-', '-')
        print(f'  w{i:02d} ~{5 * (i + 1):3d}s ee={ee:5.1f} gap={gap:4d}ms hitches={hit:2d} '
              f'misses={miss} content={content} interp={pairs}')
