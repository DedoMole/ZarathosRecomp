# PS2Recomp patches (runtime, IOP and recompiler)

Changes to [PS2Recomp](https://github.com/ran-j/PS2Recomp) made in an independent port of the **PAL `SLES-543.17`**
release, which plays the first level, combat included. Almost everything is generic: it applies to any build of the
game, and to other games. The technical notes, with causes and addresses, are in `context/04-pal-sles54317-notes.md`.

- **Base:** `ran-j/PS2Recomp` at commit `e563698` ("GIF: treat FLG=3 like IMAGE everywhere a GIFtag is parsed",
  2026-10-23).
- **Size:** 63 files, +13,982 / −1,027 lines.
- **Nothing derived from the game:**
  - the generated `register_functions.cpp` is left out;
  - `ps2xRuntime/src/lib/vu/vu1_gen.inl` ships as an empty stub (see [Compiled VU blocks](#compiled-vu-blocks)).
- Built and tested with MSVC (Visual Studio 2022) on Windows. The GS and VU code use SSE4.1/SSE4.2 intrinsics.

> **Invisible character / models collapsed to a point:** a PS2Recomp from before 2026-11-24 translates `SQRT.S` with
> the wrong register (see [EE](#ee-kernel-scheduler-and-recompiler)). Use a PS2Recomp from commit `ccc1655` on, or
> this patch, and generate the code again; or run `tools/patch_fpu_sqrt.py` on the code already generated.

## How to apply

```powershell
cd tools/PS2Recomp
git checkout e563698
git apply --whitespace=nowarn ../../patches/ps2recomp/0001-ghost-rider-runtime.patch
```

Then rebuild PS2Recomp. The patch makes three CMake changes:
- adds `gs_threaded_backend.cpp` to `ps2xRuntime`;
- turns on `/Ob2` for `ps2_runtime` and `ps2_iop` in RelWithDebInfo (Release already uses it);
- lets the FFmpeg zip point at a local file with `-DFFMPEG_PREBUILT_URL=...`.

The header `ps2_runtime_macros.h` changes (`CVT.W.S`), so every generated file recompiles once.

## What changes

All the optimizations keep the results bit-identical (see [Validation](#validation)); each has a switch to turn it off
for A/B comparisons.

### SIF / IOP
- **EE SIF commands reach the IOP:** `sceSifSendCmd` is delivered to the handlers IOP modules register with
  `sifcmd:AddCmdHandler` (`IopRpcBridge` → `deliverEeCommand` → `PS2IopTransport::deliverSifCommand`), and the extra
  data come from `$t0`/`$t1`, as the EE ABI says. This is what the `RWA.IRX` (RenderWare Audio) handshake needs to work
  without synthesized replies.
- `sceSifSendCmdInternal`: `_sceSifSendCmd` called from game code (e.g. `isceSifSendCmd`) takes its arguments one
  register later than `sceSifSendCmd`; without the repacking, every command sent from inside a SIF handler was lost.
- `setEeSifSendCmdFilter` hook in `game_overrides`, so a game can answer commands on the EE (used by the PAL "null
  audio device").
- IRX modules are started with `argv` built like modload does (`argv[0]` = path, one string per NUL, NULL-terminated).
- IOP heap: first-fit allocator, from 0xA0000 instead of 0x120000 (Ghost Rider's boot modules end below 0x80000).
  RenderWare filled the old heap while loading, and Bink could not get its 8 KiB IOP buffer.
- SPU2 AutoDMA (`ADMAS`) transfers take the playback time (768 IOP cycles per word), so streamed sound asks the EE for
  data at the right rate.
- IOP performance: inline RAM reads, pending DMA checked by a flag, import names compared without `tolower`, the IOP
  run in batches of 4,096 EE cycles, and `PS2X_IOP_LOWPRIO_THROTTLE`: low-priority threads that only poll a semaphore
  run at 1/16, in windows that never pass the next known event.
- IOP PC profile: `PS2X_IOP_PCPROF=<seconds>`.

### EE: kernel, scheduler and recompiler
- **`SQRT.S` with the right operand** (`ps2xRecomp/src/lib/fpu_translator.cpp`). The EE encodes `SQRT.S fd, ft`, with
  the radicand in ft and fs zero; the base translated `sqrt(fs)`, i.e. always `sqrt($f0)`. RenderWare's
  `RwV3dNormalize` then used |z| as the length, every vector with z = 0 became (0, 0, 0), the character's matrix lost
  its rotation and the model collapsed to a point. On PAL, 101 of the 336 `sqrt.s` had ft ≠ 0. Upstream made the same
  fix on 2026-11-24 (`ccc1655`); if you are on that version you do not need this part. New check in
  `ps2xTest/src/ps2_float_semantics_tests.cpp`.
- **`CVT.W.S` truncates** (`ps2xRuntime/include/ps2_runtime_macros.h`). `FPU_CVT_W_S` was `nearbyintf` (round to
  nearest even); the R5900 truncates toward zero and saturates beyond 32 bits. `(int)(x*255.0f + 0.5f)` with
  x = 1 gave 256 and stored 0 in a byte: transparent menu text, black models. New test in
  `ps2xTest/src/ps2_float_semantics_tests.cpp`.
- **Exact MMI** (`ps2xRuntime/include/ps2_mmi_exact.h` + `ps2xRecomp`): `PEXEW`, `PINTEH`, `PSUBUH` (with
  saturation), `PMULTH`, `PMFHL.LW/UW` and others had the wrong semantics. The wrong `PEXEW`, for example, broke the
  material colours built with `PEXEW`+`PPACW`.
- **Interrupts respect `DI`/`EI`:** interrupt-context invocations (`Interrupt`, `Alarm`, `GsCallback`) wait while the
  running thread has `Status.EIE` off, and a DMAC cause raised while the channel is disabled fires on `EnableDmac`
  instead of being lost. RenderWare's DMA queue hung without it once DMAs completed on another thread.
- **Waking the interrupted thread from a handler** is counted (`wakeupCount`) instead of being refused as
  `KE_ILLEGAL_THID`, so the next `SleepThread` returns at once.
- COP0 `Count` follows the EE cycles.
- The EE clock jumps to VBlank and alarm deadlines that have passed on the real clock (`PS2X_EE_REALTIME=0` turns it
  off). The game busy-waits for VBlank, and without this VBlank came 9–19 times per second.
- Event queue without allocation and a fast path in the scheduler.
- `dispatchGuestBranch`: the "pc == entry means the stub returned" heuristic is skipped when a checkpoint yielded
  during the call (fixes recursive functions that yield in their self-call).
- `resolveHandlerByName` returns the handler wrapped in `returnToCallerThen<>`, the same shape as the generated stubs
  (a thread paused at a bound HLE call no longer re-enters it forever).
- New contexts (threads, interrupt handlers, VSync callback, alarms) start with VF0 = (0, 0, 0, 1).
- Heap reserve at the top for the runtime (`setRuntimeHeapTopReserve`), so the runtime's own `malloc` does not walk
  over the game's heap.

### VIF1/VU1/GIF thread
- `PS2X_VU1_THREAD=1` (default): starting a VIF1 or GIF DMA copies the chain and queues it; a thread processes the
  queue in order (UNPACK, VU1 on `MSCAL`, `XGKICK`, PATH2/3 and the GIF arbiter). The channel completes at the start,
  exactly as when the chain ran there (`STR=0`, `QWC=0`, `D_STAT`, handler right after the store), and the queue keeps
  the start order, so a PATH3 upload never passes draws started before it. The EE waits for the thread only where it
  would see its results (VU1 memory, VIF1 registers, FIFO reads, GS privileged registers except `CSR`). Code in
  `ps2_memory.cpp` and `include/runtime/ps2_gs_dma_worker.h`.
- `PS2X_FLIP_AHEAD=<n>` (default 2): writes to the display registers (`PMODE`, `SMODE2`, `DISPFB1/2`, `DISPLAY1/2`,
  `BGCOLOR`) go through the same queue, and the EE may be at most n buffer swaps ahead (0: wait at every display
  write).
- `PS2X_VIF0_SEND_WAIT=0` (default): `sceDmaSend` on VIF0 does not drain the VU1 queue.
- The `FBRST` D/T bits are captured per VIF1 job; the VU1 stop bits come back through the scheduler's `Dmac` event.

### GIF / PATH3
- `PS2X_PATH3_POLICY=1` (default): a masked PATH3 chain is split at EOP boundaries and each `MSKPATH3 0` releases one
  packet. RenderWare sends several textures to the same VRAM address, one per draw.
- The GIF arbiter and the DMA chains reuse their buffers; an `XGKICK` packet goes straight to `GS::processGIFPacket`
  when the arbiter queue is empty.

### GS
- **Rasterizer fast path** (`gs_cpu_backend_fast.inl`): the same arithmetic in the same order, with the state decoded
  once per primitive, rows specialized per primitive and per hot draw state, the Z test before sampling and before the
  frame-buffer read, SIMD inside the pixel, texels reused between neighbouring pixels, sprite U columns computed once
  per column. `PS2X_GS_FASTRAST=0` returns to the reference path.
- **Hot triangles 4 pixels at a time** (`triangleRowHot4`): in the hottest triangle state, when the draw runs on the
  lanes, a row goes 4 pixels at a time with SSE (edge test, Z in double, colour, STQ, bilinear from a palette expanded
  to float, modulate, fog, blend `0x44`, alpha test), with the same rounding as the scalar path. Groups where the bits
  could differ (Z outside [0, 2³¹), frame and Z in the same page on that row) take the scalar path.
  `PS2X_GS_ROW4=0` turns it off.
- **Cheaper setup and palettes:** row limits from each edge's reciprocal, computed once per primitive (the span can
  only widen, and the per-pixel edge test still decides); lane rows stepped block by block instead of a modulo per
  row; palettes expanded from 16 consecutive CLUT entries per group; CLUT loads per VRAM row (the per-entry loop stays
  with `PS2X_GS_TEXCACHE=1`); bilinear quads that moved by one texel reuse the shared column or row.
- **Sprites sample like the GS:** UV at the integer pixel position with the 1/16 fraction kept (the reference and fast
  paths sampled half a texel ahead, which pulled Z-buffer garbage into the border of RenderWare's bloom).
- **GS on a thread with parallel lanes** (`gs_threaded_backend.*`):
  - `PS2X_GS_THREAD=0` turns the thread off; `PS2X_GS_LANES=n` sets the raster threads (default half the host
    threads, at most 8); `PS2X_GS_VLANES=n` sets the row bands they share (default 4 per thread, at most 32), and
    `PS2X_GS_LANE_STEAL=0` keeps each thread on its own bands;
  - exact write/read footprints per page (`LaneWriteRect`, `LaneTexelRect`), CLUT loads counted on the pages of the
    blocks they read, REPEAT ranges that wrap counted as two pieces;
  - per-band CLUT loads skipped when a later load of the same run overwrites them before any draw of that band reads a
    palette (`PS2X_GS_CLUT_SKIP=0`);
  - uploads that touch no page of the run being built run inside it (`PS2X_GS_HOIST_UPLOADS=0`);
  - run assembly with per-draw-state info, no vertex copies, one-page textures and covered texture reads skipping the
    texel math;
  - a compact queue (136-byte commands plus a per-batch table of draw states);
  - experiments left off: `PS2X_GS_PIPELINE=1`, `PS2X_GS_OVERLAP=1`, `PS2X_GS_LANE_SPIN`, `PS2X_GS_LANE_ROWS`.
- Zero-area triangles are dropped in `vertexKick`, with the rasterizer's own test.
- The frontend keeps its primitive batch and rebuilds the draw state only after a register write that can change it;
  `enqueueDraw` skips the byte comparison with the previous draw's state when the batch carries the same
  `stateVersion`.
- Texture uploads written per row segment (`PS2X_GS_FASTUPLOAD=0`) and whole blocks assembled with SSE in the GS
  column order (`PS2X_GS_BLOCKUPLOAD=0`); textures read straight from VRAM (`PS2X_GS_TEXCACHE=1` restores the page
  snapshot).
- **Presentation:** every buffer swap is captured on the GS queue after the draws before it (`PS2X_FLIP_CAPTURE`) and
  the window shows the captured frames in order (`PS2X_PRESENT_QUEUE`, up to 3; `PS2X_VSYNC=1` turns vsync on).
  Captures run inside the lane runs when they can (`PS2X_GS_HOIST_CAPTURES`, `PS2X_GS_DEFER_CAPTURES`). The displayed
  buffer is converted per row, only its pages are copied, buffers are reused, and the window keeps running when
  minimized (`FLAG_WINDOW_ALWAYS_RUN`).

### VU1 (and VU0 microprograms)
- Interpreter ~2× faster, bit-identical to the original; decoding on demand and a cache per microcode image.
- **Compiled blocks:** the runtime side of running generated C++ per block (variants keyed by pipeline state,
  chaining, block traces, a constant exit structure), the FMAC kernels with the fast path for flags, and support for
  blocks without status flags (`--status-dead`; the runtime warns once if a status read ever runs). See
  [Compiled VU blocks](#compiled-vu-blocks).
- **Blocks by content:** after an image-key miss, `findContentBlock` looks the block up by its instruction words in the
  generated content table and uses it only if all its words are in micro memory (`PS2X_VU1_CONTENT_KEYS=0` off,
  `force` for validation).
- VU0 microprograms use the compiled blocks too (`PS2X_VU0_COMPILED=0` keeps them in the interpreter).
- `VU1Interpreter::run` enters compiled blocks only when the code size is the unit's micro memory size, so the
  generator can turn the branch that ends a block into constants (static branches).
- `VU1Interpreter::BranchExplorer`: a hook the interpreter calls before each branch (null in the game), used by
  `tools/vu1replay --explore` to record paths the game rarely takes.
- `XGKICK` advanced in batches of cycles and copied several quadwords at a time. Waits for a PATH1 transfer (a pair
  with `XGKICK` behind a running transfer, the end of a program) skip the cycles with no pipeline commit pending
  instead of stepping one cycle at a time, with the same VU1 cycle count. The VU rounding mode is set in MXCSR
  directly.
- Recording and dumps: `PS2X_VU1_RECORD=<file>` (block recording for the generator; per-thread state, written before
  the runner exits), `PS2X_VU1_DUMP=<dir>` (calls for `tools/vu1replay`), `PS2X_VU1_TRANSITIONS=<file>` (block
  transitions for `vu1gen.py --traces`), `PS2X_VU1_MISS_LOG`, `PS2X_MPG_LOG`, and `[vu1]` coverage lines in
  `PS2X_SCHED_STATS`.

### VIF1
- `UNPACK` fast path (no mask, MODE 0, CL ≥ WL, 32/16/8-bit components). `PS2X_VIF_CHECK=1` runs both paths and
  reports any difference: 0 in 8.65 million UNPACKs on PAL. `PS2X_VIF1_REG_LOG=<n>` logs EE writes to VIF1 registers.

### Controls and diagnostics
- `libpad` HLE, keyboard and gamepad together, and scripted input
  `PS2X_PAD_SCRIPT="sec:BUTTON[+BUTTON][:ms],..."`.
- `PS2X_HOSTPROF=<s>`: sampling profiler, with `PS2X_HOSTPROF_LINES=1`, `PS2X_HOSTPROF_LINEDUMP=<file>` and
  `PS2X_HOSTPROF_RIPS=<name>`.
- `PS2X_SCHED_STATS=1`: `flips/s`, `eeflips/s` (frames the game finishes), `shown/s` and `present/s` (frames that reach
  the window), `gapmax`, `hitches`.
- `PS2X_WATCHDOG=1` shows the EE and IOP threads every 5 s; `PS2X_WATCH_LIST`, `PS2X_WATCH_MEM`, `PS2X_WATCH_WORDS`
  (+ `PS2X_WATCH_FROM`), `PS2X_COUNT_CALLS`, `PS2X_DUMP_EE`/`PS2X_DUMP_IOP`, `PS2X_SIF_TRACE_CID`; when a thread jumps
  to an address without code, the scheduler dumps its last 256 dispatches.
- `PS2X_GS_TRACE=<file>` records a trace for `tools/gsreplay`; `PS2X_GS_NODRAW=1` drops the primitives.
- The PS2Recomp runner (`ps2xRuntime/src/main.cpp`): watchdog, scripted input and the PAL overrides
  (`src/games/ghost_rider_sles54317.inl`). ZarathosRecomp's own runtime does not use that `main.cpp`; the PAL overrides
  in the `runtime/src/` format are in another PR.

### PS2Recomp's tests
- The suite builds with the patch: the `gs_cache` test library also compiles the GS thread and host profiler sources
  and a stub for the display-write hook (`gs_cache_host_stubs.cpp`), and `ps2_gs_tests.cpp` includes
  `runtime/ps2_gs_dma_worker.h` before `Support.h`, which uses it.
- Several runtimes in one process (the tests make one per test): `~PS2Runtime` and `~PS2Memory` wait for the DMA
  worker, the worker binds to the `PS2Memory` that submits once the previous one's jobs are done, and the scheduler
  clears the COP0 `Count` pointer (one for all schedulers) when its loop returns and when it is destroyed. The runner
  makes one runtime and ends with `std::_Exit`, so none of this changes the game.
- `ps2xTest/src/main.cpp` runs the tests with the upstream behaviour unless the environment says otherwise:
  `PS2X_GS_THREAD=0`, `PS2X_VU1_THREAD=0`, `PS2X_PATH3_POLICY=0`, `PS2X_GS_TEXCACHE=1`. The tests read GS VRAM and
  DMA/VIF state right after they submit work, while the runtime's own reads wait for the GS and VIF1/VU1 threads. The
  game's defaults are checked with `tools/vu1replay` and `tools/gsreplay` on calls and traces recorded in the game
  (see [Validation](#validation)). The `gs_cache` tests check the texture page cache, so CTest turns it on for them.
- Two expectations follow the IOP changes above: the heap starts at 0xA0000, and the IOP runs in batches.

## Validation

- **VU1:** `tools/vu1replay` re-runs VU1 calls recorded in the game (data memory, registers, PATH1 packets hashed per
  call). On 7 dumps (level, menu, combat, air combos; 23,934 calls) the compiled blocks give 0 differences against the
  interpreter (status bits masked where `--status-dead` drops them), in every content-lookup mode, and on the
  thousands of runs with an inverted branch. This patch applied to a clean `e563698`, with the stub `vu1_gen.inl`
  (interpreter only), matches the interpreter's reference hashes on all 7 dumps: 0 differences. The batched PATH1
  waits keep the VU1 cycle count of every call (`--call-times`).
- **GS:** `tools/gsreplay` hashes the whole VRAM every frame and every captured frame. The fast path, the thread,
  every lane configuration and every switch above give hashes identical to the reference rasterizer on four traces
  (menu, level, level after the `SQRT.S` fix, combat; tens of thousands of frames). Verification builds check every
  pixel and texel against the predicted lane rectangles (`/DGS_VERIFY_LANE_RECTS`) and every run against the plain
  computation (`/DGS_BUILD_CHECK`), and every palette expansion and CLUT load against the per-entry code
  (`/DGS_VERIFY_PALETTE`): 0 differences. This patch applied to a clean `e563698`: 0 differences in all 6 checks of
  `tools/gsreplay/check_exe.ps1` (the VRAM hashes of the 4 traces and the captured-frame hashes of 2).
- **VIF1:** `PS2X_VIF_CHECK=1` as above.
- **PS2Recomp's tests:** on a clean `e563698` with this patch, everything builds except `ps2xStudio`, which the patch
  does not touch (its CMake fetches ImGuiFileDialog `master`, whose current API no longer matches its `GUI.cpp`).
  `ps2x_tests` passes 447/447 in 10 runs out of 10 (upstream has 446 tests; the patch adds one for `CVT.W.S`),
  and the `gs_cache` CTest suite 45/45.

## Compiled VU blocks

The real `vu1_gen.inl` is generated from recordings of the game's own VU microprograms. Being game-derived, it is not
committed. The stub in this patch has no blocks, so everything runs in the interpreter, with the same results and more
slowly. To generate the real file:

1. Run the game with `PS2X_VU1_RECORD=<file>` and play the parts you want compiled; the runtime writes the file when it
   exits (`tools/time_to_menu.ps1 -Graceful` closes the window instead of killing the process). Combat:
   `tools/vu1_record_combat.ps1`.
2. Merge recordings with `python tools/vu1gen/merge_recordings.py <out> <in...>`. Optionally add the branch
   exploration of `tools/vu1replay --explore` (see `tools/README.md`).
3. `python tools/vu1gen/vu1gen.py <file> tools/PS2Recomp/ps2xRuntime/src/lib/vu/vu1_gen.inl --status-dead`, adding
   `--traces <file>` with the output of `PS2X_VU1_TRANSITIONS` from `vu1replay` for block traces.
4. Rebuild `ps2_runtime`.

On PAL, the first level went from ~3 to ~7 frames per second with the first compiled blocks; with everything in this
patch, combat runs at ~50.
