"""Per-window GS worker statistics of a game run built with GS_LANE_STATS_PERIODIC
(gs_threaded_backend.cpp): where the worker's time goes in each ~5 s window (parallel runs, runs
of one command that reads what it writes = 'alone', small serial runs, commands outside runs,
run building), next to the game's frame rate of the same moment (the last [sched/s] line).
usage: python tools/gs_windows.py <tag>.err.txt [--sum A B] [--alone A B]"""
import re
import sys

path = sys.argv[1]
rows = []
cur = None
ee = 0.0
alone_samples = []
for line in open(path, encoding='utf-8', errors='replace'):
    if line.startswith('[sched/s]'):
        m = re.search(r'eeflips/s=([0-9.]+)', line)
        ee = float(m.group(1)) if m else 0.0
        continue
    m = re.match(r'\[gs-stats\] ---- window of ([0-9.]+) s', line)
    if m:
        cur = {'win': float(m.group(1)), 'ee': ee, 'nonlane': 0.0, 'nonlane_cmds': 0, 'upload': 0.0}
        rows.append(cur)
        continue
    if cur is None:
        continue
    m = re.search(r'run building ([0-9.]+) s', line)
    if m:
        cur['build'] = float(m.group(1))
        m2 = re.search(r'hoisted into runs: (\d+) \(([0-9.]+) s\)', line)
        cur['hoist'] = float(m2.group(2)) if m2 else 0.0
    m = re.search(r'slowest lane summed ([0-9.]+) s, mean lane summed ([0-9.]+) s', line)
    if m:
        cur['maxlane'], cur['meanlane'] = float(m.group(1)), float(m.group(2))
    m = re.match(r'\s+(serial-alone|serial-small|parallel)\s+runs=(\d+) cmds=(\d+) pixels=(\d+) time=([0-9.]+) s', line)
    if m:
        cur[m.group(1)] = (int(m.group(2)), int(m.group(3)), int(m.group(4)), float(m.group(5)))
    m = re.match(r'\s+(tri|sprite|other draw|clut|transfer|upload|texflush|writevram|capture)\s+cmds=(\d+) pixels=(\d+) time=([0-9.]+) s', line)
    if m:
        cur['nonlane'] += float(m.group(4))
        cur['nonlane_cmds'] += int(m.group(2))
        if m.group(1) in ('transfer', 'upload'):
            cur['upload'] += float(m.group(4))
    m = re.match(r'\s+alone: sprites=(\d+) \(([0-9.]+) s\) tris=(\d+) \(([0-9.]+) s\)', line)
    if m:
        cur['alone_spr'] = (int(m.group(1)), float(m.group(2)))
        cur['alone_tri'] = (int(m.group(3)), float(m.group(4)))
    if line.startswith('[gs-stats] alone '):
        alone_samples.append((len(rows) - 1, line.strip()))

print('win  ee/s   window  parallel(runs,s)   alone(runs,s)   small(runs,s)   non-lane s  build s  maxlane/meanlane')
for i, r in enumerate(rows):
    def b(k):
        v = r.get(k)
        return '%6d %6.2f' % (v[0], v[4 - 1]) if v else '     -      -'
    print('%3d %5.1f %6.2f  %s  %s  %s  %8.2f  %6.2f  %5.2f/%5.2f' % (
        i, r['ee'], r['win'], b('parallel'), b('serial-alone'), b('serial-small'), r['nonlane'],
        r.get('build', 0.0), r.get('maxlane', 0.0), r.get('meanlane', 0.0)))
if '--alone' in sys.argv:
    k = sys.argv.index('--alone')
    a, z = int(sys.argv[k + 1]), int(sys.argv[k + 2])
    for w, s in alone_samples:
        if a <= w <= z:
            print('w%d %s' % (w, s[:400]))
