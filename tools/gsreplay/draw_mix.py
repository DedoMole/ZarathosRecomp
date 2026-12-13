"""Pixel mix of one frame from `gsreplay --draws F` (draws_F.txt): approximate pixels per primitive
(triangle area / sprite rectangle, clipped to the scissor) grouped by draw state class.
usage: draw_mix.py draws_F.txt"""
import re
import sys
from collections import Counter, defaultdict

head_re = re.compile(r'^#(\d+) (\w+) (.*)$')
vert_re = re.compile(r'^\s+v\d xy=\(([-0-9.]+),([-0-9.]+)\)')


def field(text, name):
    m = re.search(r'\b' + name + r'=([0-9a-fx(),-]+)', text)
    return m.group(1) if m else '?'


prims = []
cur = None
for line in open(sys.argv[1], encoding='utf-8', errors='replace'):
    m = head_re.match(line)
    if m:
        cur = {'type': m.group(2), 'text': m.group(3), 'v': []}
        prims.append(cur)
        continue
    m = vert_re.match(line)
    if m and cur is not None:
        cur['v'].append((float(m.group(1)), float(m.group(2))))


def clip_rect(p):
    sc = re.search(r'sc=\((\d+),(\d+)\)-\((\d+),(\d+)\)', p['text'])
    return tuple(int(x) for x in sc.groups()) if sc else (0, 0, 639, 511)


def pixels(p):
    x0s, y0s, x1s, y1s = clip_rect(p)
    v = p['v']
    if p['type'].lower().startswith('sprite') and len(v) >= 2:
        xa, xb = sorted((v[0][0], v[1][0]))
        ya, yb = sorted((v[0][1], v[1][1]))
        w = max(0.0, min(xb, x1s + 1) - max(xa, x0s))
        h = max(0.0, min(yb, y1s + 1) - max(ya, y0s))
        return w * h
    if len(v) >= 3:
        (ax, ay), (bx, by), (cx, cy) = v[:3]
        area = abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2.0
        # crude clip: scale by the clipped bounding-box fraction
        bx0, bx1 = min(ax, bx, cx), max(ax, bx, cx)
        by0, by1 = min(ay, by, cy), max(ay, by, cy)
        bw, bh = max(1e-6, bx1 - bx0), max(1e-6, by1 - by0)
        cw = max(0.0, min(bx1, x1s + 1) - max(bx0, x0s))
        ch = max(0.0, min(by1, y1s + 1) - max(by0, y0s))
        return area * min(1.0, (cw * ch) / (bw * bh))
    return 0.0


groups = Counter()
counts = Counter()
total = 0.0
for p in prims:
    t = p['text']
    tex1 = field(t, 'tex1')
    try:
        mmag = (int(tex1, 16) >> 37) & 1  # TEX1.MMAG (bilinear magnification)
    except ValueError:
        mmag = '?'
    key = (p['type'], 'tme=' + field(t, 'tme'), 'psm=' + field(t, 'psm') if field(t, 'tme') == '1' else '',
           'lin=' + str(mmag) if field(t, 'tme') == '1' else '', 'abe=' + field(t, 'abe'), 'fpsm=' + field(t, 'fpsm'),
           'zmsk=' + field(t, 'zmsk'), 'fst=' + field(t, 'fst'))
    px = pixels(p)
    groups[key] += px
    counts[key] += 1
    total += px
print(f'{len(prims)} primitives, ~{total / 1e6:.2f} M pixels')
for k, v in groups.most_common(16):
    print(f'{100.0 * v / total:5.1f}%  {v / 1e3:8.0f} kpix  {counts[k]:6d} prims  ' + ' '.join(x for x in k if x))
