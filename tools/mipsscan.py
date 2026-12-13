"""Quick static census of the R5900 (EE) code in a PS2 ELF: function entry candidates,
instruction-class usage (MMI/128-bit/VU0 macro/FPU), hardware register touch points, syscalls."""
import struct, sys, collections
d = open(sys.argv[1], 'rb').read()
TEXT_VA, TEXT_OFF, TEXT_SZ = 0x100000, 0x1000, 0x2a29a4
words = struct.unpack_from('<%dI' % (TEXT_SZ // 4), d, TEXT_OFF)
jal_t = collections.Counter(); classes = collections.Counter(); hw = collections.Counter(); sysc = 0
prolog = set(); lui = {}
for i, w in enumerate(words):
    pc = TEXT_VA + i * 4; op = w >> 26
    rs = (w >> 21) & 31; rt = (w >> 16) & 31; imm = w & 0xffff
    if op == 3: jal_t[((pc + 4) & 0xf0000000) | ((w & 0x3ffffff) << 2)] += 1
    if op == 9 and rs == 29 and rt == 29 and imm & 0x8000: prolog.add(pc)  # addiu sp,sp,-N
    if op == 0x1c: classes['MMI (128-bit integer SIMD)'] += 1
    elif op in (0x1e, 0x1f): classes['LQ/SQ (128-bit load/store)'] += 1
    elif op == 0x12: classes['COP2 / VU0 macro mode'] += 1
    elif op in (0x36, 0x3e): classes['LQC2/SQC2 (VU0 regs)'] += 1
    elif op == 0x11: classes['COP1 (FPU single)'] += 1
    elif op == 0x10: classes['COP0 (system)'] += 1
    elif op == 0 and (w & 0x3f) == 0x0c: sysc += 1
    if op == 0x0f:  # lui
        if imm in (0x1000, 0x1001, 0x1100, 0x1200): hw[f'lui {imm:#06x}'] += 1
print(f"text: {len(words)} instructions ({TEXT_SZ/1024/1024:.2f} MiB)")
print(f"distinct jal targets: {len(jal_t)}; addiu sp,-N prologues: {len(prolog)}")
print(f"union function-entry candidates: {len(set(jal_t) | prolog)}")
print(f"syscall instructions: {sysc}")
for k, v in classes.most_common(): print(f"  {k:32} {v}")
print("hardware register page loads (EE regs 0x1000xxxx, VU mem 0x1100xxxx, GS priv 0x1200xxxx):")
for k, v in hw.most_common(): print(f"  {k} x{v}")
