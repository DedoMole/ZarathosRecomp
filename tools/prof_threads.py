"""Per-thread category breakdown of a PS2X_HOSTPROF_LINEDUMP from the game (last cumulative report
of each thread): wait, VU1, GS frontend / raster, VIF, IOP, recompiled game code, runtime...
usage: prof_threads.py <linedump> [min share %, default 5]"""
import re
import sys
from collections import Counter

blocks = open(sys.argv[1], encoding='utf-8', errors='replace').read().split('# thread ')
min_share = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0
last = {}
for b in blocks[1:]:
    head, _, body = b.partition('\n')
    last[head.split()[0]] = (int(head.split('total ')[1]), body)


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


for tid, (total, body) in sorted(last.items(), key=lambda kv: -kv[1][0]):
    cat = Counter()
    for line in body.split('\n'):
        if not line.strip():
            continue
        c, k = line.split(' ', 1)
        name = re.sub(r':\d+$', '', k.replace(' (no line)', ''))
        cat[classify(name)] += int(c)
    busy = total - cat['wait']
    if busy * 100 < total * min_share:
        continue
    print(f'thread {tid}: busy {100.0 * busy / total:.1f}%  ' +
          '  '.join(f'{k} {100.0 * v / total:.1f}%' for k, v in cat.most_common() if k != 'wait' and v * 200 >= total))
