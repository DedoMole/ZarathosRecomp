"""List primitives of a gsreplay --draws file with their bounding boxes.

usage: python draws_bbox.py draws_F.txt [x0 y0 x1 y1]
With a region, only primitives whose bbox overlaps it are printed.
"""
import re
import sys

path = sys.argv[1]
region = tuple(float(v) for v in sys.argv[2:6]) if len(sys.argv) >= 6 else None

head_re = re.compile(r"^#(\d+) (\w+) (.*)$")
vert_re = re.compile(r"xy=\(([-\d.]+),([-\d.]+)\) z=(\d+) rgba=\((\d+),(\d+),(\d+),(\d+)\)")

prims = []
cur = None
with open(path, encoding="utf-8", errors="replace") as f:
    for line in f:
        m = head_re.match(line)
        if m:
            cur = {"idx": int(m.group(1)), "type": m.group(2), "state": m.group(3).strip(), "verts": []}
            prims.append(cur)
            continue
        if cur is not None and line.startswith("    v"):
            v = vert_re.search(line)
            if v:
                cur["verts"].append(tuple(float(v.group(i)) for i in (1, 2)) + tuple(int(v.group(i)) for i in range(4, 8)))
            continue
        if not line.startswith("    "):
            cur = None


def short_state(s):
    keep = []
    for key in ("ctx", "tme", "abe", "fbp", "tbp", "psm", "tcc", "tfx", "cbp", "cpsm", "alpha", "test"):
        m = re.search(r"\b" + key + r"=([0-9a-fx]+)", s)
        if m:
            keep.append(f"{key}={m.group(1)}")
    return " ".join(keep)


for p in prims:
    if not p["verts"]:
        continue
    xs = [v[0] for v in p["verts"]]
    ys = [v[1] for v in p["verts"]]
    bb = (min(xs), min(ys), max(xs), max(ys))
    if region and (bb[2] < region[0] or bb[0] > region[2] or bb[3] < region[1] or bb[1] > region[3]):
        continue
    cols = sorted(set(v[2:] for v in p["verts"]))
    print(f"#{p['idx']} {p['type']} bb=({bb[0]:.1f},{bb[1]:.1f})-({bb[2]:.1f},{bb[3]:.1f}) {short_state(p['state'])} rgba={cols[:3]}")
