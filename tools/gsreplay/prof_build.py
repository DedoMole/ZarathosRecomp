# Run-building share of the GS worker in a PS2X_HOSTPROF_LINEDUMP file (last cumulative block of
# each thread). A sampled line belongs to the function whose definition (a column-0 line with "("
# that does not end in ";") comes last before it in the given sources, so the sources must be the
# ones the profiled build was compiled from.
# usage: python tools/gsreplay/prof_build.py <dump> <gs_threaded_backend.cpp> <gs_threaded_backend.h> <gs_cpu_backend_fast.inl> [tid]
# Without tid, the worker is the thread with the most samples in executeWork.
import collections
import re
import sys

dump, cpp, hdr, inl = sys.argv[1:5]
want_tid = sys.argv[5] if len(sys.argv) > 5 else None
SKIP = ('#', 'namespace', 'struct', 'class', 'static_assert', 'using', 'typedef', 'extern', 'template', '}', '{', '//')


def definitions(path):
    out = []
    for i, line in enumerate(open(path, encoding='utf-8', errors='replace'), 1):
        if not re.match(r'[A-Za-z_]', line) or line.startswith(SKIP):
            continue
        s = line.rstrip()
        if '(' not in s or s.endswith(';'):
            continue
        m = re.search(r'([A-Za-z_~][\w:~]*)\s*\(', s)
        if m:
            out.append((i, m.group(1)))
    return out


DEFS = {'gs_threaded_backend.cpp': definitions(cpp), 'gs_cpu_backend_fast.inl': definitions(inl)}


def function_of(key):
    m = re.match(r'(.*):(\d+)$', key)
    if not m:
        return key.split(' ')[0]
    f, ln = m.group(1), int(m.group(2))
    if f == 'gs_threaded_backend.h':
        return 'gs_threaded_backend.h'
    defs = DEFS.get(f)
    if not defs:
        return f
    name = f
    for start, fn in defs:
        if start > ln:
            break
        name = fn
    return name


BUILD = re.compile(r'commandPages|drawStateInfo|laneCommand|PageSet|addRectPages|bufferPages|clutSkipMasks|'
                   r'executeWork|hoistableTransfer|capturePages|captureCommutes|LaneEligible|LaneWriteRect|'
                   r'LaneTexelRect|wrapTexelSpan|gs_threaded_backend\.h')


def category(fn):
    if BUILD.search(fn):
        return 'build: ' + fn.split('::')[-1] if 'gs_threaded_backend.h' not in fn else 'build: header (inline)'
    if 'publishRun' in fn:
        return 'publishRun'
    if re.search(r'claimLanes|waitLanesDone|waitInFlight|ZwWait|WaitOnAddress|SleepConditionVariable', fn):
        return 'claim/wait'
    return None


blocks = {}
cur = None
for line in open(dump, encoding='utf-8', errors='replace'):
    m = re.match(r'# thread (\d+) total (\d+)', line)
    if m:
        cur = m.group(1)
        blocks[cur] = (int(m.group(2)), [])
        continue
    if cur is None or not line.strip():
        continue
    n, key = line.rstrip('\n').split(' ', 1)
    blocks[cur][1].append((int(n), key))

if want_tid is None:
    def ew(tid):
        return sum(n for n, key in blocks[tid][1] if function_of(key).endswith('executeWork'))
    want_tid = max(blocks, key=ew)
total, rows = blocks[want_tid]
agg = collections.Counter()
for n, key in rows:
    c = category(function_of(key))
    if c:
        agg[c] += n
build = sum(n for c, n in agg.items() if c.startswith('build'))
print(f'thread {want_tid}: {total} samples; run building {100.0 * build / total:.2f}%')
for c, n in sorted(agg.items(), key=lambda x: -x[1]):
    print(f'  {100.0 * n / total:5.2f}%  {c}')
print('  hottest build lines:')
for n, key in sorted(rows, reverse=True):
    c = category(function_of(key))
    if c and c.startswith('build') and 100.0 * n / total >= 0.10:
        print(f'    {100.0 * n / total:5.2f}%  {key}  [{function_of(key)}]')
