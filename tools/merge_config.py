"""Merge the Ghidra-exported PS2Recomp config (function boundaries, syscall stubs) with the
ps2_analyzer config (SCE SDK names from the symbol DB, entry points, jump tables)."""
import tomllib, sys
g = tomllib.load(open(sys.argv[1], 'rb')); a = tomllib.load(open(sys.argv[2], 'rb'))
out = sys.argv[3]
def addr(s): return int(s.split('@')[1], 16) if '@' in s else None
stubs, seen = [], set()
for s in g['general'].get('stubs', []) + a['general'].get('stubs', []):
    k = addr(s)
    if k is not None and k in seen: continue
    seen.add(k); stubs.append(s)
entries = [e for e in a['general'].get('entry_points', []) if addr(e) not in seen]
gen = g['general']
L = ['# Ghost Rider (SLES-54317) - merged PS2Recomp config (Ghidra boundaries + analyzer SDK names)', '[general]']
for key in ('input', 'output', 'ghidra_output'):
    L.append(f'{key} = {gen[key].replace(chr(92), "/")!r}'.replace("'", '"'))
L += ['single_file_output = false', 'output_worker_threads = 8', 'patch_syscalls = false', 'patch_cop0 = true', 'patch_cache = true']
L.append('stubs = [' + ''.join(f'\n  "{s}",' for s in stubs) + '\n]')
L.append('entry_points = [' + ''.join(f'\n  "{s}",' for s in entries) + '\n]')
L.append('skip = []')
open(out, 'w', newline='\n').write('\n'.join(L) + '\n')
print(f'stubs={len(stubs)} entry_points={len(entries)} -> {out}')
