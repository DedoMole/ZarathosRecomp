"""Per-window, per-thread breakdown of a PS2X_HOSTPROF_LINEDUMP (the dump gets one cumulative block
per thread at every profiler report; consecutive blocks are subtracted to get each window).
Categories are the ones of prof_threads.py (wait, VU1, GS raster, GS other, VIF, game code...).
usage: prof_windows.py <linedump> [min busy % to show a thread, default 20] [--from R] [--to R]
       [--sum] (also print the sum over the selected reports)"""
import re
import sys
from collections import Counter, defaultdict


def classify(n):
    if re.match(r'(Zw|Nt)(WaitFor|Delay|Alert|Remove)|Rtl(Sleep|Wait)|Cnd_(timed)?wait|SleepConditionVariable', n):
        return 'wait'
    if n.startswith(('Vu1Gen::', 'VU1Interpreter::', 'ps2_vu1', 'vu1_gen')):
        return 'VU1'
    if n.startswith(('GSCpuBackend::Draw', '`anonymous namespace\'::sample', '`anonymous namespace\'::fetch',
                     '`anonymous namespace\'::readTexel', '`anonymous namespace\'::writePixel', '`anonymous namespace\'::classify',
                     'gs_cpu_backend_fast', 'std::move<std::unique_ptr<GSCpuBackend::RasterLane',
                     'std::vector<std::unique_ptr<GSCpuBackend::RasterLane', 'std::exchange<GSCpuBackend::RasterLane',
                     # symbol-less raster code lands on this tiny neighbour (game exe without line info)
                     'std::to_address<unsigned short>')):
        return 'GS raster'
    # page sets (bitset<512> = the 512 GS pages) and rectangle min/max of the GS run builder
    if n.startswith(('std::bitset<512>', 'std::less<void>')):
        return 'GS other'
    if n.startswith(('GS::', 'GSThreadedBackend::', 'GifArbiter::', 'GSCpuBackend::', 'GSMem::', 'gs_', 'ps2_gif', 'ps2_gs')):
        return 'GS other'
    if 'VIF' in n or n.startswith('ps2_vif'):
        return 'VIF'
    if n.startswith(('ps2x::iop', 'iop_')):
        return 'IOP'
    if n.startswith('FUN_'):
        return 'game code'
    if n.startswith(('PS2Runtime::', 'PS2Memory::', 'ps2_memory', 'ps2_runtime')):
        return 'runtime'
    if n.startswith(('EeScheduler', 'Ee')):
        return 'EE scheduler'
    if n.startswith(('memmove', 'memcpy', 'memset')):
        return 'memmove/memcpy'
    return 'other'


args = sys.argv[1:]
path = args[0]
min_busy = 20.0
r_from, r_to, do_sum = 0, 10 ** 9, False
rest = args[1:]
i = 0
while i < len(rest):
    if rest[i] == '--from':
        r_from = int(rest[i + 1])
        i += 2
    elif rest[i] == '--to':
        r_to = int(rest[i + 1])
        i += 2
    elif rest[i] == '--sum':
        do_sum = True
        i += 1
    else:
        min_busy = float(rest[i])
        i += 1

blocks = open(path, encoding='utf-8', errors='replace').read().split('# thread ')[1:]
report = 0
seen = set()
prev = {}
windows = defaultdict(dict)  # report -> tid -> (total, Counter of categories)
for b in blocks:
    head, _, body = b.partition('\n')
    tid = head.split()[0]
    total = int(head.split('total ')[1])
    if tid in seen:
        report += 1
        seen = set()
    seen.add(tid)
    lines = Counter()
    for line in body.split('\n'):
        if line.strip():
            c, k = line.split(' ', 1)
            lines[k] += int(c)
    p_total, p_lines = prev.get(tid, (0, Counter()))
    prev[tid] = (total, lines)
    delta = lines - p_lines
    cat = Counter()
    for k, v in delta.items():
        cat[classify(re.sub(r':\d+$', '', k.replace(' (no line)', '')))] += v
    windows[report][tid] = (total - p_total, cat)

summed = defaultdict(lambda: [0, Counter()])
for r in sorted(windows):
    if not (r_from <= r <= r_to):
        continue
    print('report %d' % r)
    for tid, (total, cat) in sorted(windows[r].items(), key=lambda kv: -kv[1][0]):
        if total <= 0:
            continue
        summed[tid][0] += total
        summed[tid][1] += cat
        busy = total - cat['wait']
        if busy * 100 < total * min_busy:
            continue
        print('  thread %s: busy %.1f%%  %s' % (tid, 100.0 * busy / total, '  '.join(
            '%s %.1f%%' % (k, 100.0 * v / total) for k, v in cat.most_common() if k != 'wait' and v * 200 >= total)))
if do_sum:
    print('sum of reports %d..%d' % (r_from, min(r_to, max(windows))))
    for tid, (total, cat) in sorted(summed.items(), key=lambda kv: -kv[1][0]):
        busy = total - cat['wait']
        if total <= 0 or busy * 100 < total * min_busy:
            continue
        print('  thread %s: busy %.1f%%  %s' % (tid, 100.0 * busy / total, '  '.join(
            '%s %.1f%%' % (k, 100.0 * v / total) for k, v in cat.most_common() if k != 'wait' and v * 200 >= total)))
