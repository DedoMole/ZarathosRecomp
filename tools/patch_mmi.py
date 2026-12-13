"""Rewrite generated C++ to use the exact MMI helpers from ps2_mmi_exact.h.

The original PS2Recomp macros/translations for PEXEW, PEXCW, PEXEH, PEXCH, PROT3W, PINTH,
PINTEH, PSUBUH, PMULTH and PMFHL.LW/UW do not match the EE manual (see the header).
Patching only the affected files keeps the unity rebuild small (editing
ps2_runtime_macros.h would recompile all ~55k generated functions).

usage: python patch_mmi.py <dir|file> [...]     (idempotent)
"""
import os
import re
import sys

SIMPLE = [
    ('PS2_PEXEW(', 'ps2x_pexew('),
    ('PS2_PEXEH(', 'ps2x_pexeh('),
    ('PS2_PROT3W(', 'ps2x_prot3w('),
    ('PS2_PINTH(', 'ps2x_pinth('),
    ('PS2_PINTEH(', 'ps2x_pinteh('),
    ('PS2_PMFHL_UW(ctx->hi, ctx->lo)', 'ps2x_pmfhl_uw(ctx)'),
    ('PS2_PMFHL_LW(ctx->hi, ctx->lo)', 'ps2x_pmfhl_lw(ctx)'),
]
COMMENT = re.compile(r'^\s*// 0x[0-9a-f]+: 0x[0-9a-f]+\s+(\S+)')
MADD = re.compile(r'_mm_madd_epi16\(GPR_VEC\(ctx, (\d+)\), GPR_VEC\(ctx, (\d+)\)\)')
SETU64 = re.compile(r'SET_GPR_U64\(ctx, (\d+), result\)')
PEXCW = re.compile(r'_mm_shuffle_epi32\((GPR_VEC\(ctx, \d+\)), _MM_SHUFFLE\(1,0,3,2\)\)')
PEXCH = re.compile(r'_mm_shufflelo_epi16\(_mm_shufflehi_epi16\((GPR_VEC\(ctx, \d+\)), _MM_SHUFFLE\(2,3,0,1\)\), _MM_SHUFFLE\(2,3,0,1\)\)')
NEEDS = re.compile(r'PS2_PEXEW|PS2_PEXEH|PS2_PROT3W|PS2_PINTH|PS2_PINTEH|PS2_PMFHL_[UL]W|  (?:pmulth|psubuh|pexcw|pexch) ')


def patch_text(text):
    nl = '\r\n' if '\r\n' in text else '\n'
    changes = 0
    for old, new in SIMPLE:
        n = text.count(old)
        if n:
            text = text.replace(old, new)
            changes += n

    lines = text.split(nl)
    out = []
    current = None
    i = 0
    while i < len(lines):
        line = lines[i]
        m = COMMENT.match(line)
        if m:
            current = m.group(1)
            out.append(line)
            i += 1
            continue
        if current == 'pmulth' and '__m128i prod = _mm_madd_epi16(' in line:
            mm = MADD.search(line)
            end = i
            while end < len(lines) and not SETU64.search(lines[end]):
                end += 1
            rd = SETU64.search(lines[end]).group(1)
            indent = line[:len(line) - len(line.lstrip())]
            out.append(f'{indent}ps2x_pmulth(ctx, {rd}, GPR_VEC(ctx, {mm.group(1)}), GPR_VEC(ctx, {mm.group(2)}));')
            changes += 1
            current = None
            i = end + 1
            continue
        if current == 'psubuh' and '_mm_sub_epi16(' in line:
            line = line.replace('_mm_sub_epi16(', 'ps2x_psubuh(')
            changes += 1
        elif current == 'pexcw' and PEXCW.search(line):
            line = PEXCW.sub(r'ps2x_pexcw(\1)', line)
            changes += 1
        elif current == 'pexch' and PEXCH.search(line):
            line = PEXCH.sub(r'ps2x_pexch(\1)', line)
            changes += 1
        out.append(line)
        i += 1
    text = nl.join(out)

    include = '#include "ps2_mmi_exact.h"'
    if changes and include not in text:
        anchor = '#include "ps2_runtime.h"' + nl
        idx = text.find(anchor)
        if idx < 0:
            raise RuntimeError('no ps2_runtime.h include')
        idx += len(anchor)
        text = text[:idx] + include + nl + text[idx:]
    return text, changes


def iter_files(paths):
    for p in paths:
        if os.path.isdir(p):
            for name in sorted(os.listdir(p)):
                if name.endswith('.cpp'):
                    yield os.path.join(p, name)
        else:
            yield p


def main():
    total_files = 0
    total = 0
    for path in iter_files(sys.argv[1:]):
        with open(path, 'r', encoding='utf-8', newline='') as f:
            text = f.read()
        if not NEEDS.search(text):
            continue
        new, n = patch_text(text)
        if n and new != text:
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(new)
            total_files += 1
            total += n
            print(f'{os.path.basename(path)}: {n}')
    print(f'patched {total} sites in {total_files} files')


if __name__ == '__main__':
    main()
