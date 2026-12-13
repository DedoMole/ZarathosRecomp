"""Ghost Rider (PS2) GR.ARC / Embeded.arc 'A2.0' archive reader.
Layout (little endian, reverse engineered):
  0x00 char[4] magic 'A2.0'
  0x04 u32 count
  0x08 u32 data_start (end of entry table, 32-aligned)
  0x0C u32 names_offset
  0x10 u32 names_size
  0x14 entry[count] { u32 name_off; u32 data_off; u32 comp_size; u32 raw_size }
  data: zlib streams (78 DA), 32-byte aligned
  names: NUL-terminated strings at names_offset + name_off
"""
import struct, sys, zlib, os
def parse(read):
    h = read(0, 20)
    magic, count, data_start, names_off, names_size = struct.unpack('<4sIIII', h)
    assert magic == b'A2.0', magic
    tbl = read(20, count*16); names = read(names_off, names_size)
    out = []
    for i in range(count):
        no, off, cs, rs = struct.unpack_from('<4I', tbl, i*16)
        name = names[no:names.index(b'\0', no)].decode('latin1')
        out.append(dict(name=name, off=off, comp=cs, raw=rs))
    return out
def extract(read, entries, outdir, filt=None):
    for e in entries:
        if filt and filt.lower() not in e['name'].lower(): continue
        blob = read(e['off'], e['comp'])
        data = zlib.decompress(blob) if e['comp'] != e['raw'] or blob[:2] == b'\x78\xda' else blob
        assert len(data) == e['raw'], (e['name'], len(data), e['raw'])
        p = os.path.join(outdir, e['name'].replace(chr(92), '/').lstrip('/'))
        os.makedirs(os.path.dirname(p) or '.', exist_ok=True); open(p, 'wb').write(data)
if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(__file__))
    from iso9660 import Iso
    iso = Iso(sys.argv[1]); e = iso.find('GR.ARC')
    read = lambda off, n: iso.read(e, off, n)
    ents = parse(read)
    if len(sys.argv) > 2 and sys.argv[2] == 'x':
        extract(read, ents, sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
    else:
        for x in ents: print(f"{x['off']:10} {x['comp']:10} {x['raw']:10} {x['name']}")
