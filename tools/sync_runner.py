"""Sync a PS2Recomp output dir into ps2xRuntime (runner .cpp + generated headers), copying only changed files."""
import os, sys, shutil, filecmp
src, rt = sys.argv[1], sys.argv[2]
runner = os.path.join(rt, 'src', 'runner'); inc = os.path.join(rt, 'include')
new = set(); copied = 0
for f in os.listdir(src):
    dst_dir = inc if f.endswith('.h') else runner
    if f.endswith('.cpp'): new.add(f)
    s = os.path.join(src, f); d = os.path.join(dst_dir, f)
    if not os.path.exists(d) or not filecmp.cmp(s, d, shallow=False):
        shutil.copy2(s, d); copied += 1
removed = 0
for f in os.listdir(runner):
    if f.endswith('.cpp') and f not in new and f != 'main.cpp':
        os.remove(os.path.join(runner, f)); removed += 1
print(f"copied/updated={copied} removed={removed} runner_cpp={len(new)}")
