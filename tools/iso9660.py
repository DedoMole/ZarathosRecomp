"""Minimal ISO9660 reader (no Joliet) - lists and reads files directly from a PS2 ISO."""
import struct, sys
SECTOR = 2048
class Iso:
    def __init__(self, path):
        self.f = open(path, 'rb')
        pvd = self.read_sectors(16, 1)
        assert pvd[1:6] == b'CD001', 'not ISO9660'
        root = pvd[156:156+34]
        self.root = self._rec(root)
    def read_sectors(self, lba, n):
        self.f.seek(lba*SECTOR); return self.f.read(n*SECTOR)
    def _rec(self, r):
        lba = struct.unpack_from('<I', r, 2)[0]; size = struct.unpack_from('<I', r, 10)[0]
        flags = r[25]; nl = r[32]; name = r[33:33+nl].decode('latin1')
        return dict(lba=lba, size=size, dir=bool(flags & 2), name=name)
    def listdir(self, d):
        data = self.read_sectors(d['lba'], (d['size']+SECTOR-1)//SECTOR); out=[]; i=0
        while i < len(data):
            l = data[i]
            if l == 0:
                i = (i//SECTOR+1)*SECTOR; continue
            e = self._rec(data[i:i+l]); i += l
            if e['name'] in ('\x00', '\x01'): continue
            e['name'] = e['name'].split(';')[0]; out.append(e)
        return out
    def walk(self, d=None, prefix=''):
        d = d or self.root
        for e in self.listdir(d):
            p = prefix + e['name']
            if e['dir']: yield from self.walk(e, p + '/')
            else: yield p, e
    def find(self, path):
        for p, e in self.walk():
            if p.upper() == path.upper(): return e
    def read(self, e, off=0, n=None):
        n = e['size'] - off if n is None else n
        self.f.seek(e['lba']*SECTOR + off); return self.f.read(n)
if __name__ == '__main__':
    iso = Iso(sys.argv[1])
    for p, e in iso.walk(): print(f"{e['lba']:8} {e['size']:12} {p}")
