"""Fix SQRT.S in already generated C++: the radicand is the ft field, not fs.

The EE encodes SQRT.S fd, ft (COP1 | S | ft | 00000 | fd | 000100), so real code has fs = 0.
PS2Recomp translated it as sqrt(fs), i.e. sqrt($f0) for every such instruction: RenderWare's
RwV3dNormalize then used |z| as the length, and any vector with z = 0 came out as (0, 0, 0).
The generator (fpu_translator.cpp) is fixed; this rewrites the existing output so that only the
affected files recompile (editing ps2_runtime_macros.h would recompile everything).

Each `FPU_SQRT_S(ctx->f[N])` is checked against the instruction word in the comment line above
it (`// 0xADDR: 0xWORD ...`). Idempotent.

usage: python patch_fpu_sqrt.py <dir|file> [...]
"""
import os
import re
import sys

COMMENT = re.compile(r'^\s*// 0x[0-9a-f]+: 0x([0-9a-f]+)\s')
SQRT = re.compile(r'FPU_SQRT_S\(ctx->f\[(\d+)\]\)')


def patch_text(text):
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.split(nl)
    word = None
    changes = 0
    for i, line in enumerate(lines):
        m = COMMENT.match(line)
        if m:
            word = int(m.group(1), 16)
            continue
        s = SQRT.search(line)
        if not s or word is None:
            continue
        if (word >> 26) != 0x11 or ((word >> 21) & 0x1F) != 0x10 or (word & 0x3F) != 0x04:
            raise ValueError(f'FPU_SQRT_S under a non-SQRT.S word 0x{word:08x}: {line.strip()}')
        ft = (word >> 16) & 0x1F
        if int(s.group(1)) != ft:
            lines[i] = SQRT.sub(f'FPU_SQRT_S(ctx->f[{ft}])', line)
            changes += 1
    return nl.join(lines), changes


def patch_file(path):
    with open(path, 'r', encoding='utf-8', newline='') as f:
        text = f.read()
    if 'FPU_SQRT_S(' not in text:
        return 0
    new, changes = patch_text(text)
    if changes:
        with open(path, 'w', encoding='utf-8', newline='') as f:
            f.write(new)
    return changes


def main(args):
    files = changed = total = 0
    for arg in args:
        paths = [arg] if os.path.isfile(arg) else [
            os.path.join(arg, n) for n in sorted(os.listdir(arg)) if n.endswith('.cpp')]
        for p in paths:
            n = patch_file(p)
            files += 1
            if n:
                changed += 1
                total += n
    print(f'scanned={files} files_changed={changed} sqrt_fixed={total}')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1:])
