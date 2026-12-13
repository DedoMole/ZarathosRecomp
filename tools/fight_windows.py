"""The demon fight of the first level in game run logs: finds the mid-level demon
cinematic by its letterbox frames and prints the 5-second windows from there on, so runs of an A/B
that reached the fight can be compared on it.
The runtime logs "[frame N] WxH nonBlack=K ..." every 60 uploads when PS2X_FRAME_DUMP is set
(time_to_menu.ps1 sets it): K is ~310-325 thousand in gameplay, ~215-221 thousand in the cinematic
(black bars) and ~227-236 thousand with the tutorial boxes that follow it. A window is the 5 seconds
before its [sched/s] line.
For every run it also prints the mean of all combat windows from 170 s on (enemies arrive then),
leaving out the windows with cinematic or tutorial-box frames, so runs that did not reach the fight
still compare on normal combat.
usage: python tools/fight_windows.py <tag> [windows to show, default 10] [--dir <log folder>]
       reads <log folder>/<tag>_A1.err.txt, <tag>_B1.err.txt, ... (ab_gameplay.ps1 run logs;
       default build/runs),
       or one log: python tools/fight_windows.py path/to/run.err.txt"""
import glob
import os
import re
import sys

CINEMATIC = (205000, 224999)  # letterbox frames
MIN_CINEMATIC_FRAMES = 3
COMBAT_FROM_WINDOW = 34  # the window that starts at 170 s
# the opening video (before the level, up to ~105 s) also has letterbox frames: the demon
# cinematic is searched for from the window that starts at 110 s on
SEARCH_FROM_WINDOW = 22


def windows(path):
    rows = []  # (eeflips, shown, gapmax, hitches, [nonBlack of the frames in the window])
    frames = []
    for line in open(path, errors='replace'):
        if line.startswith('[frame '):
            m = re.search(r'nonBlack=(\d+)', line)
            if m:
                frames.append(int(m.group(1)))
        elif line.startswith('[sched/s]'):
            def f(name):
                m = re.search(r'\b' + re.escape(name) + r'=([0-9.]+)', line)
                return float(m.group(1)) if m else 0.0
            rows.append((f('eeflips/s'), f('shown/s'), f('gapmax'), f('hitches'), frames))
            frames = []
    return rows


def cinematic_end(rows):
    """Index of the last window of the first run of >= MIN_CINEMATIC_FRAMES letterbox frames."""
    run, start, last = 0, None, None
    for i, r in enumerate(rows):
        if i < SEARCH_FROM_WINDOW:
            continue
        for k in r[4]:
            if CINEMATIC[0] <= k <= CINEMATIC[1]:
                run += 1
                if run >= MIN_CINEMATIC_FRAMES and start is None:
                    start = i
                if start is not None:
                    last = i
            else:
                if start is not None and run >= MIN_CINEMATIC_FRAMES:
                    return start, last
                run = 0
    return (start, last) if start is not None else (None, None)


def main():
    args = sys.argv[1:]
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'build', 'runs')
    if '--dir' in args:
        k = args.index('--dir')
        log_dir = args[k + 1]
        del args[k:k + 2]
    arg = args[0]
    show = int(args[1]) if len(args) > 1 else 10
    def run_key(p):
        m = re.search(r'_([AB])(\d+)\.err\.txt$', p)
        return (int(m.group(2)), m.group(1)) if m else (0, p)

    if arg.endswith('.txt'):
        paths = [arg]
    else:
        paths = sorted(glob.glob(os.path.join(log_dir, f'{arg}_*.err.txt')), key=run_key)
    for path in paths:
        rows = windows(path)
        start, end = cinematic_end(rows)
        name = os.path.basename(path)[:-8]
        # all combat windows from 170 s on (enemies arrive then), without the windows that show
        # the cinematic or the tutorial boxes (letterbox or box frames: nonBlack 205-240 thousand)
        combat = [r for r in rows[COMBAT_FROM_WINDOW:]
                  if not any(205000 <= k <= 240000 for k in r[4])]
        if combat:
            ee = [r[0] for r in combat]
            print(f'{name}: combat from {5 * COMBAT_FROM_WINDOW} s, {len(combat)} windows: '
                  f'eeflips {sum(ee) / len(ee):.2f} (min {min(ee):.1f}), '
                  f'shown {sum(r[1] for r in combat) / len(combat):.2f}, '
                  f'hitches {sum(r[3] for r in combat):.0f}')
        if start is None:
            print(f'{name}: {len(rows)} windows, no demon cinematic')
            continue
        after = rows[end + 1:end + 1 + show]
        mean_ee = sum(r[0] for r in after) / len(after) if after else 0.0
        mean_shown = sum(r[1] for r in after) / len(after) if after else 0.0
        print(f'{name}: cinematic in windows {start}-{end} (~{5 * start}-{5 * (end + 1)} s); '
              f'next {len(after)} windows: eeflips {mean_ee:.1f}, shown {mean_shown:.1f}')
        for i, r in enumerate(after, end + 1):
            nb = ' '.join(f'{k // 1000}k' for k in r[4])
            print(f'  w{i:02d} ~{5 * (i + 1):3d}s ee={r[0]:5.1f} shown={r[1]:5.1f} gap={r[2]:4.0f}ms '
                  f'hitches={r[3]:2.0f}  frames {nb}')


if __name__ == '__main__':
    main()
