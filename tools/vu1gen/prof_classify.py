"""Group a PS2X_HOSTPROF_LINEDUMP by kind of code: lines of vu1_gen.inl are classified by their
text; other files by file name. usage: prof_classify.py <dump> <vu1_gen.inl>"""
import re
import sys
from collections import Counter

dump_path, inl_path = sys.argv[1], sys.argv[2]
inl = open(inl_path, encoding='utf-8').read().split('\n')

# keep only the last report of the busiest thread
blocks = open(dump_path, encoding='utf-8', errors='replace').read().split('# thread ')
best = max(blocks[1:], key=lambda b: int(b.split('\n', 1)[0].split('total ')[1]))
lines = best.split('\n')[1:]
total = int(best.split('\n', 1)[0].split('total ')[1])


def kind_of(text):
    t = text.strip()
    if t.startswith('vu.fmacKernel') or re.match(r'kn\d+ = vu\.fmacKernel', t):
        return 'kernel call (inlined FMAC)'
    if t.startswith('{ const __m128 m = _mm_castsi128_ps') or re.match(r'n(v\d+|acc) = (kn\d+|_mm_loadu_ps\(t\d+\));', t):
        return 'cache refresh (normalized commit)'
    if t.startswith('{ float n[4]; _mm_storeu_ps(n, vuNormali') or t.startswith('for (int c = 0; c < 4; ++c) { const int3') or 'genFtoi4' in t:
        return 'inline FTOI'
    if re.match(r'n(v\d+|acc) = genBlend<', t):
        return 'cache refresh (normalized commit)'
    if t.startswith(('std::memcpy(s.vf[', 'genStore(s.vf[', 'std::memcpy(s.acc', 'genStore(s.acc')):
        return 'commit VF/ACC'
    if t.startswith(('std::memcpy(o.', 'std::memset(o.')):
        return 'exit state'
    if t.startswith(('genStore(t', 'if (a + 16u <= memSize) std::memcpy(t')):
        return 'inline lower/upper'
    if re.match(r'nv\d+ = |nacc = |nq = |ni = ', t):
        return 'operand normalization'
    if t.startswith('s.vf[') or t.startswith('s.acc['):
        return 'commit VF/ACC'
    if t.startswith('s.mac') or 'const uint32_t cur =' in t or t.startswith('s.status') or t.startswith('s.clip'):
        return 'commit flags'
    if t.startswith('s.vi['):
        return 'commit VI'
    if t.startswith('if (mem &&') or t.startswith('ow[') or t.startswith('std::memcpy(mem +'):
        return 'commit store'
    if 'progressXgkick' in t:
        return 'xgkick check'
    if t.startswith('{ auto &o = out.items') or t.startswith('o.') or t.startswith('out.'):
        return 'exit state'
    if t.startswith('return ') or t == '}':
        return 'epilogue'
    if t.startswith('static int blk_') or t == '{' or t.startswith('auto &s') or 'VU1Interpreter::' in t and t.endswith(';') and '=' not in t or t.startswith('float t') or t.startswith('__m128 n') or t.startswith('int32_t t'):
        return 'prologue/locals'
    if 'const uint64_t c0' in t or 'mem = vu.' in t or 'memSize = vu.' in t or 'const bool xg' in t:
        return 'prologue/locals'
    if t.startswith('{ const uint32_t a =') or 'applyDest' in t or t.startswith('{ s.branchPending') or 'readBranchVi' in t or t.startswith('t') and '=' in t:
        return 'inline lower/upper'
    if 'nextPc' in t or 'branchPending' in t or t.startswith('s.pc'):
        return 'pc/branch'
    if 'execLower' in t or 'execUpper' in t or 'Capture' in t or 'm_cap' in t:
        return 'interpreter call'
    if 'm_viBranchBackupValid' in t or 'recordViWrite' in t:
        return 'vi branch backup'
    if t.startswith('vu.m_cycle') or t.startswith('s.cycles'):
        return 'cycle'
    return 'other generated: ' + t[:40]


groups = Counter()
for line in lines:
    if not line.strip():
        continue
    count, key = line.split(' ', 1)
    count = int(count)
    m = re.match(r'(.+):(\d+)$', key)
    if m and m.group(1) == 'vu1_gen.inl':
        groups[kind_of(inl[int(m.group(2)) - 1])] += count
    elif m:
        groups['file ' + m.group(1)] += count
    else:
        groups[key.replace(' (no line)', '')] += count
for k, v in groups.most_common(30):
    print(f'{100.0 * v / total:5.1f}%  {k}')
