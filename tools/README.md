# Ferramentas (`tools/`)

Pasta reservada para ferramentas externas usadas no pipeline (como o clone local do `PS2Recomp`) e scripts de automação do projeto.

## PAL port tools (`SLES-543.17`)

Tools written for the independent port of the PAL release (see `context/04-pal-sles54317-notes.md`). None contains
game data: they all read your own copy of the game, or dumps and traces you record yourself.

Conventions:
- The C++ tools (`vu1replay`, `gsreplay`) build from the runtime's own sources and need PS2Recomp with the patches in
  `patches/ps2recomp/`. Their `.bat` files look for PS2Recomp in `tools/PS2Recomp` (or `PS2RECOMP_DIR`) and write to
  `build/<tool>` (or `OUT`).
- The scripts that run the game take `-Exe` (default `build/Release/ZarathosRecomp.exe`), `-Elf` (default
  `game/SLES_543.17`), `-GameDir` (default `game`) and `-WorkDir` (logs and frame dumps, default `build/runs`). The
  log readers take `--dir` (default `build/runs`).
- The GS replay scripts read traces from `build/traces` (`menu49`, `game93`, `gamefix` and `combat` are the names the
  notes use for a menu trace, a level trace, a level trace after the `SQRT.S` fix and a combat trace) and reference
  hashes from `build/gsreplay/base`.
- The Git Bash scripts in `vu1replay/` take the dump folder, the reference folder and the dump names from `DUMPS`,
  `REFS` and `NAMES`.
- Everything under `build/` is your own data and stays out of the repository.

### Offline replays (bit-exact validation and timing)

- `vu1replay/`: re-runs the VU1 calls recorded with `PS2X_VU1_DUMP=<dir>` (`PS2X_VU1_DUMP_AFTER=<s>`,
  `PS2X_VU1_DUMP_COUNT=<n>`) with the runtime's interpreter or compiled blocks, without the game. Build with
  `build.bat [dir] ["cl options"]`.
  - `--hash <file>` writes one hash per call (data memory, registers, PATH1 packets), to prove a change alters nothing;
    `--mask-status` leaves out of the state hash the status bits that `--status-dead` blocks do not maintain;
  - `--check` compares with the state recorded in the game; `--repeat N` measures time; `--call-times <file>` writes
    the time of each call (input of `vu_program_costs.py --times`);
  - `--packets <file>` saves the PATH1 packets: `packet_mix.py` counts zero-area triangles per microprogram and
    `packet_colors.py` lists the vertex colours of each call with their screen box;
  - `--explore <runs> [--depth D] [--window W] [--explored-in f] [--explored-out f]`, with `PS2X_VU1_COMPILED=0` and
    `PS2X_VU1_RECORD=<file>`, inverts one data-dependent branch at a time and records the variants of the inverted
    paths; `--explore-check <runs>` runs those paths with the compiled blocks and compares with the interpreter;
  - `explore_all.sh <vu1replay.exe> <out dir> [depth]` explores a set of dumps in a row, carrying the explored pairs
    over; `check_dumps.sh <vu1replay.exe> normal|force|off <out dir> [runs dir]` checks the compiled blocks against the
    interpreter on a set of dumps, in each content-lookup mode;
  - `VU1REPLAY_NO_PACKET_HASH=1` skips the packet hash (timing only); `VU1REPLAY_PIPE_DEBUG=1` prints the pending
    pipeline items of a diverging run;
  - `build.bat` with `"/DVU1_COUNT_LANES"` counts how the FMAC fast path decides per kernel, and with
    `/DVU1_COUNT_EXACT` why a lane took the exact path;
  - `build_variant.bat <ps2_vu1_core.cpp> <dir>` builds against another copy of the VU core (A/B);
  - `pack_dump.py <dump dir> [...]` writes `<dump dir>/pack.bin`, the 6 files of every call in one file. `vu1replay`
    reads it when it exists, so a dump of 3,000 calls loads in seconds instead of ~2 minutes of file opens.
- `gsreplay/`: replays a GS trace (`PS2X_GS_TRACE=<file>`) with the runtime's GS frontend and backend.
  - BMP frames (`--frames A-B`, `--every N`), primitive lists (`--draws F`, summarized by `draw_mix.py`;
    `draws_bbox.py` lists them with their screen box, optionally only those touching a region), a decoded texture
    (`--tex F tbp tbw psm w h`), the packet sequence (`--gif F`);
  - per-frame VRAM hash (`--hash`), timing (`--time`, `--time-from F`, `--prof-from F`), the worker thread and lanes as
    in the game (`--threaded`), game-mode frame captures (`--flipcap`, with `--caphash <file>` hashing every captured
    frame) and no presentation at all (`--nolatch`);
  - `trace_summary.py` / `trace_packets.py` summarize a trace and decode the packets of one frame;
  - `build_variant.bat <dir> [defines]` builds a variant: `/DGS_DRAW_STATS` (cycles and pixels per draw state and
    pixel-loop path: generic, specialized, hot state one pixel or 4 pixels at a time; `PS2X_GS_STATS_FROM=<n>` counts
    from the n-th presentation, so run it without `--flipcap`), `/DGS_LANE_STATS` (parallel and serial runs, lane load,
    uploads, why runs end; `/DGS_LANE_STATS_PERIODIC` adds a report every ~5 s in the game build, read by
    `../gs_windows.py`), `/DGS_VERIFY_LANE_RECTS` (every pixel and texel checked against the predicted lane rectangles),
    `/DGS_BUILD_CHECK` (run assembly checked against the plain computation), `/DGS_VERIFY_PALETTE` (every expanded
    palette checked against `LookupCLUT` and every per-row CLUT load against the per-entry loop, entry by entry),
    `/DGS_PROF_SAMPLER` (the texel sampler kept out of line, so a line profile separates its lines);
  - `check_exe.ps1 [-Exe <gsreplay.exe>] [-Tag <name>] [-Env "VAR=value;..."] [-Skip <checks>]` checks a build against
    every reference: the per-frame VRAM hashes of all traces (the menu serially, the others with the lanes) and the hash
    of every game-mode capture, one line per check ("diffs 0" = identical) with the time; `check_variant.ps1
    -Name <name>` does the same for a `build_variant.bat` folder;
  - `ab_replay.ps1` and `ab_stream.ps1 -Configs "<exe>|VAR=value;..."` alternate replay configurations (A/B), the
    latter with the GS queue always full, as in a GS-bound scene; even rounds run the configurations in reverse order.
    `-PauseSeconds <s>` waits before each run: a laptop that lowers its clock after minutes of load on every core
    otherwise makes the later runs slower for both sides;
  - `prof_replay.ps1` profiles the combat replay per thread; `prof_build.py` attributes the worker's samples to the
    run-assembly functions of the profiled build, and `prof_lines.py <dump> <file> <first> <last> <N> <source>` gives
    the share of the raster threads' busy time per source line in a line range.

### VU1 block compiler

- `vu1gen/vu1gen.py <recording> <vu1_gen.inl> [--traces <transitions>] [--status-dead]`: generates the compiled VU1
  blocks from a `PS2X_VU1_RECORD=<file>` recording of the game's microprograms. `--traces` (input:
  `PS2X_VU1_TRANSITIONS=<file>` from `vu1replay`) also generates block traces; `--status-dead` drops the status flags
  (it refuses if any recorded pair reads them). Variants that generate the same code share one function, and the
  content table (`kVu1ContentEntries`) feeds the runtime's lookup of blocks by content. The branch that ends a block is
  resolved in local variables, with the next pc and the target as constants, and the blocks of a trace after the first
  take their inputs from the previous block's local variables; `--no-static-branch` and `--no-entry-locals` go back to
  passing both through the VU state (A/B). The output is derived from the game and must not be committed.
- `vu1gen/merge_recordings.py <out> <in...>`: merges recordings and drops repeated keys.
- `vu1_record_combat.ps1 -Tag <t> -Out <file> [-Air] [-DumpDir <dir>]`: runs the game with the recorder on (and,
  optionally, a VU1 dump) through the combat input of `combat_pad.ps1` (PAL controls; `-Air` adds air combos).
- `vu_inventory.py`: extracts and disassembles all the VU microcode in the ELF (74 DMA chains with `MPG`) and checks
  recordings and dumps against it. `vu_program_costs.py <elf> <dump...> [--times <file>]`: VU1 cycles (and replay
  time) per microprogram.
- `vu1gen/prof_classify.py`, `vu1gen/prof_kinds.py` (understands trace-local names) and `vu1gen/prof_norm_origin.py`
  group a `PS2X_HOSTPROF_LINEDUMP` by kind of generated code; `vu1gen/asm_vu1core.bat` makes the assembly listing and
  `vu1gen/asm_lines.py <listing> <function>` counts instructions per source line; `vu1gen/norm_test.cpp` checks the
  operand normalization and the exponent-range test on all 2^32 bit patterns.

### Measuring in the game

- `time_to_menu.ps1`: runs the game to the first `BinkOpen` (main menu) plus `-ExtraSeconds`, with logs and frames
  in `-WorkDir`. `-Graceful` closes the window instead of killing the process, so the runtime writes what it writes at
  exit (`PS2X_VU1_RECORD`).
- `ab_gameplay.ps1 -ExeA ... -ExeB ...`: alternating A/B in the first level with the same scripted input
  (`PS2X_PAD_SCRIPT`). `-EnvA`/`-EnvB` set variables for one side only; `-Combat` fights, `-Air` adds air combos,
  `-ExtraSeconds 420` reaches the demon fight. Columns: `EeFlips` (frames the game finishes), `Shown` (new frames that
  reach the window), `GapMax`, `Hitches` (gaps ≥ 100 ms), `Drops`. Runs that hang at boot are left out of the mean.
- `ab_windows.py <tag>` (every 5 s window of an A/B, with the VU1 coverage), `run_windows.py <log>` (the same for any
  run), `fight_windows.py <tag>|<log>` (finds the mid-level demon cutscene and shows the fight after it),
  `gs_windows.py <log>` (periodic GS worker statistics next to the frame rate).
- `boot_loop.ps1`: boots the game many times in a row to catch the occasional boot hang.
- `prof_combat.ps1`: profile per thread in combat; `prof_threads.py <linedump>` (time of each thread by category:
  wait, VU1, GS, VIF, IOP, game code), `prof_windows.py <linedump>` (the same per 5 s window) and
  `prof_top.py <linedump> <thread> <from> <to>` (hottest functions, with the names of `decomp_names.py`).
- `pcsx2_reference.ps1 -Iso <iso> -Pcsx2Exe <pcsx2-qt.exe>`: captures reference images in PCSX2.

### Reverse engineering

- `find_gap_functions.py`: finds functions Ghidra did not see by scanning the gaps of `.text`.
- `merge_config.py`: merges the Ghidra `.toml` with the `ps2_analyzer` one (SDK names).
- `sync_runner.py`: copies into PS2Recomp's runner only the generated files that changed.
- `patch_mmi.py`: rewrites already generated code to use the exact MMI (`ps2_mmi_exact.h`).
- `patch_fpu_sqrt.py <dir|file> [...]`: fixes `SQRT.S` in code generated by a PS2Recomp from before 2026-11-24. That
  PS2Recomp translates `sqrt(fs)` instead of `sqrt(ft)`, which makes `RwV3dNormalize` zero vectors and the character
  invisible. Each `FPU_SQRT_S(...)` is checked against the instruction word in the comment above it. The script is
  idempotent and only rewrites the files that change.
- `ghidra_decompile_all.ps1` + `re/scripts/DecompileAll.java`: decompiles every function of the executable (Ghidra
  headless, several processes in parallel) into `build/decomp/raw`. `-Ghidra` (or `GHIDRA_INSTALL_DIR`),
  `-ProjectDir`, `-ProjectName` and `-Program` point at your Ghidra and the analyzed project.
- `decomp_names.py`: names the decompiled functions (SDK symbols, the game's class registry, vtables and
  `decomp_manual_names.txt`) and writes a readable copy; `decomp_show.py <dir> <address...>` prints functions;
  `decomp_anchors.py` summarizes strings and SDK names per address range. The decompiled output is game-derived and
  stays out of the repository.
- `trace_entry.py`: puts an entry trace in generated functions.
- `mipsscan.py`, `elfinfo.py`, `find_refs.py` (`lui`/`addiu` pairs that build an address) and `strings.py`.
- `vudis.py`: VU microcode disassembler.
- `irx_imports.py`: imports of an IOP module.
- `iso9660.py`: reads files straight from the ISO.
- `grarc.py`: reads `GR.ARC` / `Embeded.arc` (`A2.0` format).
- `ghidra_dump.ps1` + `re/scripts/DumpFunc.java` / `DumpAll.java`: headless decompilation of selected functions.
- `re/scripts/CreateFunctions.java`: creates in Ghidra itself the functions found by the gap scan.
