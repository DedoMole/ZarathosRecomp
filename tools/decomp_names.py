"""Names the functions of the decompiled C (DecompileAll output) and writes a readable copy.

Names come from:
  1. the SDK/libc symbols PS2Recomp's analyzer identified (names_sdk.txt: "hexaddr name");
  2. the game's class registry: static initializers (GCC 2.95 __static_initialization_and_
     destruction(initialize, 0xffff)) call Register(registry, "ClassName", factory, size); the
     factory calls operator new and the constructor; the constructor calls its base constructor
     and stores the class's vtables. GCC 2.95 vtable entries are 8 bytes ({delta, index}, pfn),
     entry 0 is the (empty) RTTI slot. Methods get Class::vfN, constructors Class::ctor;
  3. a curated list (tools/decomp_manual_names.txt, "hexaddr name" per line), which wins.

usage: python tools/decomp_names.py <raw dir> <elf> <out dir> <names_sdk.txt> [manual names]
Writes <out dir>/ee_*.c, names.csv, classes.txt. Game-derived output: keep it local.
"""
import collections
import glob
import os
import re
import struct
import sys

REGISTER = 0x262EA8
OPERATOR_NEW = 0x266E68
TEXT_LO, TEXT_HI = 0x100000, 0x3A29B0

raw, elf_path, out = sys.argv[1], sys.argv[2], sys.argv[3]
sdk_path = sys.argv[4]
manual_path = sys.argv[5] if len(sys.argv) > 5 else None
os.makedirs(out, exist_ok=True)

elf = open(elf_path, 'rb').read()
SEG_OFF, SEG_VA, SEG_SIZE = 0x1000, 0x100000, 0x4B1250


def word(a):
    off = a - SEG_VA
    if off < 0 or off + 4 > SEG_SIZE:
        return None
    return struct.unpack_from('<I', elf, SEG_OFF + off)[0]


def cstring(a):
    off = a - SEG_VA
    if off < 0 or off >= SEG_SIZE:
        return None
    end = elf.index(b'\0', SEG_OFF + off)
    s = elf[SEG_OFF + off:end]
    try:
        s = s.decode('ascii')
    except UnicodeDecodeError:
        return None
    return s if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', s) else None


# --- parse the decompiled functions -----------------------------------------------------------
HEAD = re.compile(r'^ \* (\S+) @ 0x([0-9a-f]+) \.\. 0x([0-9a-f]+) \((\d+) bytes\)')
funcs = {}
files = sorted(glob.glob(os.path.join(raw, 'ee_*.c')))
for path in files:
    cur = None
    for line in open(path, encoding='utf-8', errors='replace'):
        m = HEAD.match(line)
        if m:
            cur = int(m.group(2), 16)
            funcs[cur] = {'name': m.group(1), 'text': []}
        if cur is not None:
            funcs[cur]['text'].append(line)
for f in funcs.values():
    f['body'] = ''.join(f['text'])

CALL = re.compile(r'\bFUN_([0-9a-f]{8})\(')


def calls_in_order(body):
    body = body.split('*/', 1)[-1]
    return [int(m.group(1), 16) for m in CALL.finditer(body[body.find('{') + 1:])]


def vtable_entries(vt):
    """[(index, delta, pfn)] of a GCC 2.95 vtable at vt, or None if it does not look like one."""
    w0, w1 = word(vt), word(vt + 4)
    if w0 is None or w1 != 0:
        return None
    entries = []
    i = 1
    while True:
        d, p = word(vt + 8 * i), word(vt + 8 * i + 4)
        if d is None or p is None or p == 0 or not (TEXT_LO <= p < TEXT_HI) or (d >> 16) not in (0, 0xFFFF):
            break
        delta = d & 0xFFFF
        entries.append((i, delta - 0x10000 if delta & 0x8000 else delta, p))
        i += 1
    return entries or None


STORE_VT = re.compile(r'=\s*&?(?:DAT|PTR_[A-Za-z0-9_]*?)_([0-9a-f]{8});')
STORE_VT2 = re.compile(r'=\s*\(\w+\s*\*+\)\s*0x([0-9a-f]{6,8});')


def ctor_info(addr):
    """(base ctor or None, [vtables]) for a constructor."""
    f = funcs.get(addr)
    if f is None:
        return None, []
    body = f['body'].split('*/', 1)[-1]
    body = body[body.find('{') + 1:]  # skip the signature (it matches CALL)
    vts = []
    for m in list(STORE_VT.finditer(body)) + list(STORE_VT2.finditer(body)):
        vt = int(m.group(1), 16)
        if vt not in vts and vtable_entries(vt):
            vts.append(vt)
    first_store = min([m.start() for m in STORE_VT.finditer(body)] + [len(body)])
    base = None
    for m in CALL.finditer(body):
        if m.start() > first_store:
            break
        base = int(m.group(1), 16)
        break
    return base, vts


# --- 1. SDK names ------------------------------------------------------------------------------
names = {}
source = {}


def put(addr, name, src, force=False):
    if addr in names and not force:
        return
    names[addr] = name
    source[addr] = src


for line in open(sdk_path):
    p = line.split()
    if len(p) >= 2:
        put(int(p[0], 16), p[1], 'sdk')

# --- 2. class registry -------------------------------------------------------------------------
REG = re.compile(r'\bFUN_%08x\(0x([0-9a-f]+),0x([0-9a-f]+),0x([0-9a-f]+),0x([0-9a-f]+)\)' % REGISTER)
classes = collections.OrderedDict()
for addr in sorted(funcs):
    body = funcs[addr]['body']
    for m in REG.finditer(body):
        cname = cstring(int(m.group(2), 16))
        factory = int(m.group(3), 16)
        if not cname:
            continue
        c = classes.setdefault(cname, {'size': int(m.group(4), 16), 'factory': factory, 'init': addr,
                                       'ctor': None, 'base': None, 'vtables': []})
        fb = funcs.get(factory)
        if fb:
            seq = calls_in_order(fb['body'])
            if OPERATOR_NEW in seq:
                rest = [x for x in seq[seq.index(OPERATOR_NEW) + 1:] if x != OPERATOR_NEW]
                if rest:
                    c['ctor'] = rest[0]

ctor_class = {c['ctor']: n for n, c in classes.items() if c['ctor']}
# Base constructors that are not registered classes get a placeholder class name.
pending = [c['ctor'] for c in classes.values() if c['ctor']]
seen = set()
ctor_data = {}
while pending:
    a = pending.pop()
    if a in seen:
        continue
    seen.add(a)
    base, vts = ctor_info(a)
    ctor_data[a] = (base, vts)
    if base is not None and base not in ctor_class and base in funcs and ctor_info(base)[1]:
        ctor_class[base] = 'Base_%06x' % base
    if base is not None and base in ctor_class:
        pending.append(base)

parent = {}
for a, (base, vts) in ctor_data.items():
    if base in ctor_class:
        parent[ctor_class[a]] = ctor_class[base]


def ancestors(cls):
    out_ = []
    while cls in parent and parent[cls] not in out_:
        cls = parent[cls]
        out_.append(cls)
    return out_


method_owner = collections.defaultdict(set)
method_slot = {}
class_vtables = collections.defaultdict(list)
for a, (base, vts) in ctor_data.items():
    cls = ctor_class.get(a)
    if not cls:
        continue
    for k, vt in enumerate(vts):
        class_vtables[cls].append(vt)
        for idx, _delta, pfn in vtable_entries(vt):
            method_owner[pfn].add(cls)
            method_slot.setdefault((pfn, cls), (k, idx))

for a, cls in ctor_class.items():
    put(a, '%s::ctor' % cls, 'class')
for n, c in classes.items():
    put(c['factory'], '%s::Create' % n, 'class')
    put(c['init'], 'StaticInit_%s' % n, 'class')

for pfn, owners in method_owner.items():
    owners = sorted(owners)
    # The owner is the class all the others derive from, if there is one.
    owner = owners[0]
    for cand in owners:
        if all(cand == o or cand in ancestors(o) for o in owners):
            owner = cand
            break
    k, idx = method_slot[(pfn, owner)]
    label = '%s::vf%d' % (owner, idx) if k == 0 else '%s::vt%d_vf%d' % (owner, k, idx)
    put(pfn, label, 'vtable')

# --- 3. curated names ---------------------------------------------------------------------------
if manual_path and os.path.exists(manual_path):
    for line in open(manual_path, encoding='utf-8'):
        line = line.split('#', 1)[0].strip()
        if line:
            p = line.split()
            put(int(p[0], 16), p[1], 'manual', force=True)

# Unique names: a repeated name gets the address appended.
count = collections.Counter(names.values())
final = {a: (n if count[n] == 1 else '%s_%06x' % (n, a)) for a, n in names.items()}

# --- write ---------------------------------------------------------------------------------------
SUB = re.compile(r'\b(?:thunk_)?FUN_([0-9a-f]{8})\b')


def rename(m):
    a = int(m.group(1), 16)
    return final.get(a, m.group(0))


for path in files:
    text = open(path, encoding='utf-8', errors='replace').read()
    open(os.path.join(out, os.path.basename(path)), 'w', encoding='utf-8').write(SUB.sub(rename, text))

with open(os.path.join(out, 'names.csv'), 'w', encoding='utf-8') as f:
    f.write('address,name,source\n')
    for a in sorted(final):
        f.write('0x%08x,%s,%s\n' % (a, final[a], source[a]))
with open(os.path.join(out, 'classes.txt'), 'w', encoding='utf-8') as f:
    f.write('# class  size  factory  ctor  parent  vtables(methods)\n')
    for cls in sorted(set(ctor_class.values())):
        c = classes.get(cls, {})
        ctor = next(a for a, n in ctor_class.items() if n == cls)
        vts = class_vtables.get(cls, [])
        f.write('%-34s %5s %8s %08x %-26s %s\n' % (
            cls, hex(c['size']) if c else '-', '%08x' % c['factory'] if c else '-', ctor,
            parent.get(cls, '-'), ' '.join('%08x(%d)' % (vt, len(vtable_entries(vt))) for vt in vts)))

by_src = collections.Counter(source.values())
print('functions: %d, named: %d (%s)' % (len(funcs), len(final), ', '.join('%s %d' % kv for kv in sorted(by_src.items()))))
print('registered classes: %d, classes with a constructor: %d, with vtables: %d, base-only classes: %d' % (
    len(classes), len(ctor_class), len(class_vtables), sum(1 for n in ctor_class.values() if n.startswith('Base_'))))
