import struct, sys
p = sys.argv[1]
d = open(p,'rb').read()
assert d[:4]==b'\x7fELF', d[:4]
ei_class, ei_data = d[4], d[5]
e = struct.unpack_from('<HHIIIIIHHHHHH', d, 16)
(e_type,e_machine,e_version,e_entry,e_phoff,e_shoff,e_flags,e_ehsize,e_phentsize,e_phnum,e_shentsize,e_shnum,e_shstrndx)=e
print(f"class={ei_class} data={ei_data} type={e_type} machine={e_machine} entry={e_entry:#x} flags={e_flags:#x}")
print(f"phnum={e_phnum} shnum={e_shnum} shoff={e_shoff:#x}")
for i in range(e_phnum):
    t,off,va,pa,fs,ms,fl,al = struct.unpack_from('<8I', d, e_phoff+i*e_phentsize)
    print(f"  PH{i}: type={t:#x} off={off:#x} va={va:#x} filesz={fs:#x} memsz={ms:#x} flags={fl} align={al:#x}")
secs=[]
for i in range(e_shnum):
    secs.append(struct.unpack_from('<10I', d, e_shoff+i*e_shentsize))
if secs:
    sh = secs[e_shstrndx]
    strtab = d[sh[4]:sh[4]+sh[5]]
    def nm(o): return strtab[o:strtab.index(b'\0',o)].decode()
    for i,s in enumerate(secs):
        print(f"  SH{i:2}: {nm(s[0]):24} type={s[1]:#x} flags={s[2]:#x} addr={s[3]:#010x} off={s[4]:#x} size={s[5]:#x} link={s[6]} entsz={s[9]}")
    # symbols
    for s in secs:
        if s[1]==2:
            strs = secs[s[6]]
            st = d[strs[4]:strs[4]+strs[5]]
            n = s[5]//16
            funcs=0
            for j in range(n):
                name,val,size,info,oth,shn = struct.unpack_from('<IIIBBH', d, s[4]+j*16)
                if info&0xf==2: funcs+=1
            print(f"SYMTAB entries={n} funcs={funcs}")
