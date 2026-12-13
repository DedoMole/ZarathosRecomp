"""Like prof_classify.py but handles trace-local names (bN_tK, bN_knK) and reports shares of the
generated code only. usage: prof_kinds.py <dump> <vu1_gen.inl>"""
import re, sys
from collections import Counter
dump_path, inl_path = sys.argv[1], sys.argv[2]
inl = open(inl_path, encoding='utf-8').read().split('\n')
blocks = open(dump_path, encoding='utf-8', errors='replace').read().split('# thread ')
best = max(blocks[1:], key=lambda b: int(b.split('\n', 1)[0].split('total ')[1]))
total = int(best.split('\n', 1)[0].split('total ')[1])
L = r'(?:b\d+_)?'
def kind_of(t):
    t = t.strip()
    t2 = re.sub(r'\bb\d+_', '', t)  # drop trace prefixes
    if re.match(r'kn\d+ = vu\.fmacKernel', t2) or t2.startswith('vu.fmacKernel'):
        return 'FMAC kernel'
    if re.match(r'n(v\d+|acc) = vuNormalize4\(_mm_loadu_ps', t2):
        return 'operand normalization (load)'
    if re.match(r'nq = |ni = ', t2):
        return 'operand normalization Q/I'
    if re.match(r'n(v\d+|acc) = (kn\d+|genBlend<|_mm_loadu_ps\(t\d+\))', t2) or t2.startswith('{ const __m128 m = _mm_castsi128_ps'):
        return 'cache refresh'
    if 'genFtoi4' in t2 or 'vuNormalize4(genLoad' in t2:
        return 'FTOI/ITOF etc (inline upper)'
    if '_mm_max_ps' in t2 or '_mm_min_ps' in t2:
        return 'MAX/MINI (inline upper)'
    if t2.startswith('{ const float num = vu.normalizeOperand'):
        return 'DIV/SQRT/RSQRT inline'
    if t2.startswith(('std::memcpy(s.vf[', 'genStore(s.vf[', 'std::memcpy(s.acc', 'genStore(s.acc')):
        return 'commit VF/ACC'
    if t2.startswith('s.mac') :
        return 'commit MAC'
    if t2.startswith('s.q') or t2.startswith('s.p ') or t2.startswith('{ const uint32_t di'):
        return 'commit Q/status DI'
    if t2.startswith('s.status') or t2.startswith('s.clip') or 'const uint32_t cur =' in t2:
        return 'commit flags other'
    if t2.startswith('s.vi['):
        return 'commit VI'
    if t2.startswith('std::memcpy(mem +') or t2.startswith('if (mem &&') or t2.startswith('ow['):
        return 'commit store (mem)'
    if 'progressXgkick' in t2:
        return 'xgkick progress'
    if t2.startswith('{ auto &o = ') or t2.startswith('o.') or t2.startswith('out.'):
        return 'exit state write (items)'
    if t2.startswith('{ const uint32_t a ='):
        if 'GenStore' in t2 or '.valid = true' in t2:
            return 'SQ/ISW (store setup)'
        return 'LQ/ILW (load)'
    if 'recordViWriteForBranch' in t2:
        return 'recordViWriteForBranch'
    if 'm_viBranchBackupValid' in t2:
        return 'vi branch backup flag'
    if 'readBranchVi' in t2:
        return 'branch (inline)'
    if 'nextPc' in t2 or 'branchPending' in t2 or t2.startswith('s.pc'):
        return 'pc/branch bookkeeping'
    if t2.startswith('if (vu.m_state.pc !=') or 'm_traceLast' in t2:
        return 'trace checks'
    if t2.startswith('++g_compiledRuns'):
        return 'g_compiledRuns'
    if t2.startswith(('c0 = ', 'xg = ')):
        return 'block entry (c0/xg)'
    if t2.startswith('vu.m_cycle') or t2.startswith('s.cycles'):
        return 'cycle'
    if t2.startswith('return ') or t2 == '}' or t2 == '{':
        return 'epilogue/braces'
    if t2.startswith('for (bool first'):
        return 'loop head'
    if t2.startswith('VU1GEN_SAFEBUFFERS') or t2.startswith('auto &s') or t2.startswith('uint8_t *__restrict') or t2.startswith('const uint32_t memSize'):
        return 'prologue'
    if t2.startswith('{ ') and ('= static_cast<int' in t2 or '= s.vi' in t2):
        return 'integer ops (inline lower)'
    if t2.startswith('genStore(t') or t2.startswith('std::memcpy(t'):
        return 'inline upper/lower to temp'
    if t2.startswith('{ s.vi') or t2.startswith('s.i ') or t2.startswith('{ s.i'):
        return 'integer ops (inline lower)'
    return 'other: ' + t2[:50]
groups = Counter(); gen = 0
for line in best.split('\n')[1:]:
    if not line.strip(): continue
    count, key = line.split(' ', 1); count = int(count)
    m = re.match(r'vu1_gen\.inl:(\d+)$', key)
    if m:
        gen += count
        groups[kind_of(inl[int(m.group(1)) - 1])] += count
print(f'generated code: {100*gen/total:.1f}% of the thread')
for k, v in groups.most_common(45):
    print(f'{100.0 * v / gen:5.1f}%  {k}')
