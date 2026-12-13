"""Insert an entry trace (args a0-a3 and ra) at the top of generated function files.

usage: python trace_entry.py <file.cpp> [...]      (idempotent; remove with --remove)
Traces print to stderr with the prefix [fn-trace].
"""
import re
import sys

MARK = '/*fn-trace*/'


def patch(path, remove):
    text = open(path, encoding='utf-8', newline='').read()
    nl = '\r\n' if '\r\n' in text else '\n'
    if remove:
        lines = [l for l in text.split(nl) if MARK not in l]
        open(path, 'w', encoding='utf-8', newline='').write(nl.join(lines))
        return 'removed'
    if MARK in text:
        return 'already'
    m = re.search(r'void (\w+)\(uint8_t\s*\*\s*rdram,\s*R5900Context\s*\*\s*ctx,\s*PS2Runtime\s*\*\s*runtime\)\s*\{', text)
    if not m:
        return 'no function header'
    name = m.group(1)
    insert = (f'{nl}    {MARK} std::fprintf(stderr, "[fn-trace] {name} a0=%08x a1=%08x a2=%08x a3=%08x ra=%08x\\n", '
              f'GPR_U32(ctx, 4), GPR_U32(ctx, 5), GPR_U32(ctx, 6), GPR_U32(ctx, 7), GPR_U32(ctx, 31));')
    text = text[:m.end()] + insert + text[m.end():]
    if '#include <cstdio>' not in text:
        text = text.replace('#include <stdexcept>', '#include <stdexcept>' + nl + '#include <cstdio> ' + MARK, 1)
    open(path, 'w', encoding='utf-8', newline='').write(text)
    return 'patched ' + name


def main():
    remove = '--remove' in sys.argv
    for p in sys.argv[1:]:
        if p == '--remove':
            continue
        print(p, patch(p, remove))


if __name__ == '__main__':
    main()
