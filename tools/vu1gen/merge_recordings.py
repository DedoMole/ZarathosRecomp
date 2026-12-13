"""Merge VU1 block recordings (PS2X_VU1_RECORD files) into one file for vu1gen.py.

Each variant is a block from its "V <key> ..." line to "END". A key met again in a later file is
dropped (the table of compiled blocks in vu1_gen.inl is searched by key, one row per key); the
counts per input are printed.

usage: python merge_recordings.py <out.txt> <in1.txt> [<in2.txt> ...]
"""
import sys


def blocks(path):
    current = []
    key = None
    for line in open(path):
        if line.startswith('V '):
            current = [line]
            key = line.split()[1]
        elif current:
            current.append(line)
            if line.startswith('END'):
                yield key, current
                current = []
                key = None


def main():
    out_path, inputs = sys.argv[1], sys.argv[2:]
    seen = set()
    total = 0
    with open(out_path, 'w', newline='\n') as out:
        for path in inputs:
            added = dropped = 0
            for key, lines in blocks(path):
                if key in seen:
                    dropped += 1
                    continue
                seen.add(key)
                out.writelines(lines)
                added += 1
            total += added
            print(f'{path}: {added} variants added, {dropped} duplicates dropped')
    print(f'{out_path}: {total} variants')


if __name__ == '__main__':
    main()
