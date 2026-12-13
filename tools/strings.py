import re,sys
d=open(sys.argv[1],'rb').read()
n=int(sys.argv[2]) if len(sys.argv)>2 else 6
for m in re.finditer(rb'[\x20-\x7e\t]{%d,}'%n, d):
    print(f"{m.start():08x} {m.group().decode('latin1')}")
