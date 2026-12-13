# PAL version notes (SLES-543.17): an independent native port

> Technical notes from an independent port of the **PAL/European `SLES-543.17`** release of *Ghost Rider*, built with
> the same pipeline (Ghidra + ghidra-emotionengine-reloaded + PS2Recomp). It plays the first level, combat included.
> **All addresses are for `SLES-543.17`.** The NTSC-U `SLUS_213.06` has different addresses but the same engine, so the
> causes and the runtime fixes carry over. The runtime fixes are in the PS2Recomp patch PR, the PAL overrides in the
> `runtime/` PR and the tools mentioned here in the `tools/` PR.
> Nothing here contains game files or generated code. Screenshots are not included.

## Contents

1. [Status](#1-status)
2. [The disc and the executable](#2-the-disc-and-the-executable)
3. [Pipeline](#3-pipeline)
4. [Boot bring-up](#4-boot-bring-up)
5. [Menus: Bink video, language screen, controls](#5-menus-bink-video-language-screen-controls)
6. [Rendering bugs](#6-rendering-bugs)
7. [Performance](#7-performance)
8. [The game's code in C](#8-the-games-code-in-c)
9. [Diagnostics](#9-diagnostics)
10. [Open issues](#10-open-issues)

## 1. Status

State on 2026-12-13:
- Boots to the main menu in about 25 s with no input (English; the language screen is skipped).
- The menus with the Bink background video, the difficulty screen, the chapter loading screen, the opening video and
  the first level work with a gamepad or the keyboard. The level is drawn correctly: character, enemies, HUD and
  full-screen effects such as the bloom.
- The first level plays through, combat included. On a 6-core/12-thread 15 W laptop CPU, combat averages ~50 frames
  per second (single runs 44–56) and the demon fight after the mid-level cutscene 37–44. Menus run at 38–59.
- No sound: RenderWare Audio is answered by a null device.
- Moving on to the next level hangs on the loading screen, and about one run in ten hangs at boot or on a loading
  screen (see [Open issues](#10-open-issues)).

How: PS2Recomp recompiles the game's code once; the hardware is PS2Recomp's runtime with the fixes of the patch PR. The
VU1 and VU0 microcode runs as C++ generated from recordings of the reference interpreter and checked call by call
against it. The GS is a multi-threaded software rasterizer whose VRAM output is bit-identical to the reference
rasterizer on every recorded frame.

## 2. The disc and the executable

| Item | Contents | In a native port |
|---|---|---|
| `SLES_543.17` | Main executable (MIPS R5900 ELF, 4.9 MB, **no symbols**) | Recompiled to x86-64 |
| `GR.ARC` (562 MB) | "A2.0" archive with 1,700 zlib files: levels, TXD, audio, XML, images | Format decoded below (`tools/grarc.py`) |
| `DATA/MOVIES/*.BIK` | Bink 1 videos, 640×512, 30 fps | Played by the game's own recompiled Bink decoder |
| `DATA/MUSIC/*.RWS` | Music as RenderWare Audio streams (PS-ADPCM) | Known format |
| `MODULES/*.IRX` | IOP modules (sound, pad, memory card, CD) | Run in the emulated IOP |

`SYSTEM.CNF`: `BOOT2 = cdrom0:\SLES_543.17;1`, `VMODE = PAL`.

**Executable.**
- Entry `0x25B858`. A single loaded segment at `0x100000`, 0x5050E4 bytes in memory.
- Sections: `.text` with 2.64 MiB (690,793 instructions), `.vutext` plus 10 DVP overlays (VU microcode), `.data` with
  1.8 MB (including an `Embeded.arc`), `.rodata`, `.gcc_except_table` (C++ with exceptions).
- Instruction mix: 50,530 FPU, 39,172 128-bit `LQ/SQ`, 1,431 MMI and about 880 VU0 macro-mode instructions.
- Direct hardware access: 356 pages at `0x1000xxxx` (DMA, VIF, GIF, timers), 35 at `0x1200xxxx` (GS privileged
  registers) and 34 at `0x1100xxxx` (VU memory). 156 `syscall` sites.

**Middleware** (from strings): RenderWare Graphics 3.7 with the PS2 `sky2` driver (stamp `0x1C020065`), RenderWare
Physics 3.7, RenderWare Audio (`RWA.IRX`, chunks `0x809`), the Sony SDK (`libgraph 3000`, `libpad`, `libcdvd`,
`libmc2`, `libdbc`, `sif`/`rpc`), libjpeg 6 (the comic pages in `GR.ARC`) and Climax's own C++ engine (`CSceneObject`,
`CStyledSceneObject`, ...).

**`GR.ARC` format.**

```
0x00 'A2.0'   0x04 count   0x08 data_start   0x0C names_offset   0x10 names_size
0x14 entry[count] { u32 name_off; u32 data_off; u32 comp_size; u32 raw_size }
data: zlib streams (78 DA), 32-byte aligned. Names: strings at the end of the file.
```

Contents: 266 `.txd` (310 MB of textures), 841 `.jpg` (comic pages), 66 `.rws`, audio in 5 languages
(`.eng/.fre/.ger/.ita/.spa`, RWA chunks), about 100 levels (`1_1`, `4B_3_B`, ...: RenderWare Studio streams with
chunks `0x71C/0x716/0x704`) and XML configuration (e.g. `unlockables.xml`).

## 3. Pipeline

| Step | Tool | Result |
|---|---|---|
| Function map | Ghidra 12.2 + ghidra-emotionengine-reloaded 2.1.39 (headless) | 8,455 functions and 45,376 callable labels |
| SDK functions | `ps2_analyzer` (built-in SCE symbol database) | 324 Sony/libc functions identified, 89 with a native implementation |
| Missed functions | `tools/find_gap_functions.py` (linear scan of the gaps) | +1,763 entry points (code reached only through vtables/callbacks) |
| MIPS → C++ | `ps2_recomp` | about 55,500 C++ functions, 0 unsupported instructions |
| C++ → x86-64 | MSVC 14.44 (`/O2`, unity build) | PS2Recomp's `ps2EntryRunner.exe` |

How the map was built:
1. Export the map from Ghidra headless (`ExportPS2Functions.java`).
2. Find the code Ghidra did not see: `python tools/find_gap_functions.py <elf> <functions.csv> <gaps.txt>`.
3. Create those functions in Ghidra itself (`re/scripts/CreateFunctions.java`) so it computes the bodies, then export
   again. Ghidra does not create functions from pointers in `.data`: all 7,069 code pointers in
   `.data`/`.rodata`/`.sdata` were passed to `CreateFunctions.java` too (74 new functions; 3,702 inner addresses became
   `entry_points`).
4. Merge with the SDK names: `python tools/merge_config.py <ghidra.toml> <analyzer.toml> <out.toml>`, then add as
   `entry_points` the data-referenced addresses that ended up inside functions.
5. Recompile, copy the output into the runner (`tools/sync_runner.py`) and build.

The PAL configuration is `re/ghostrider_pal.toml` with `re/ghostrider_pal_functions.csv` (in the `runtime/` PR).

## 4. Boot bring-up

| # | Symptom | Cause | Fix |
|---|---|---|---|
| 1 | `missing-target JALR → 0x2C8080` | A function called only through a vtable; Ghidra never disassembled it | Linear scan of the gaps → `entry_points` |
| 2 | Infinite loop at `0x269DD8` (linked-list count) | The runtime's internal heap (SIF packets, IOP buffers) started at `0x605100`, where the game's `sbrk`/`malloc` heap starts too. The loader queue's sentinel (`0x5D4038`) was overwritten | 1 MiB reserved at the top for the runtime; `EndOfHeap()` returns the start of the reserve (`setRuntimeHeapTopReserve` in `game_overrides`) |
| 3 | `missing-target … op=EE scheduler pc=0x2FB978` | The linear scan cut functions at early returns (`jr ra` in the middle), and the pieces had no resume points | Functions are created by Ghidra (`CreateFunctions.java`): 1,626 created, 137 absorbed |
| 4 | The audio handshake times out (600 VSyncs) and the send thread is destroyed | The EE's `sceSifSendCmd` never reached the IOP, and the IOP's `sifcmd:AddCmdHandler` was ignored: PS2Recomp had no EE→IOP command path | Handlers registered in `IopRpcBridge`; synchronous delivery in `deliverEeCommand`, through `IopEmulator`, `IopSubsystem` and `PS2IopTransport::deliverSifCommand` |
| 5 | `sceSifSendCmd` extra data written to EE RAM | The `ps2_syscalls` version copied into RDRAM and read arguments 5 and 6 from the stack; in the EE ABI they are in `$t0`/`$t1` | It delegates to the `ps2_stubs` version, which uses `$t0`/`$t1` and writes to IOP RAM |
| 6 | The main thread sleeps after audio command `0x32` | `RWA.IRX` (cid 0 handler at `0x4AEAC`) answers commands 1, 2, 0x11, 0x13, 0x15, 0x30, 0x2A, 0x38 and 0x3A but not `0x32` (create the audio output). The cause in the emulated IOP is not found yet | **Null audio device:** `setEeSifSendCmdFilter` answers `0x32` with a NULL handle (`0x33`); routine `0x36C3B0` takes its own failure path and the game runs without sound. `GR_AUDIO=1` restores the real path |
| 7 | `missing-target JALR → 0x259200` | A leaf function (a C++ `AddRef`) referenced only by the vtable at `0x4A8460` | See step 3 of the pipeline (code pointers in data) |
| 8 | Infinite loop at `0x361B00` (`while (device->status() == 1)`) while loading | The "IOP transfer in progress" flag (`0x5B1198`) was never cleared: the stuck audio IOP never acknowledged the wave uploads (cmd 7) | In null-audio mode every RWA command from `0x32` on is answered on the EE (7/8 → `0x0B`; the even family `0x2A`–`0x46` → cmd+1 with value 0). Cmd `0x14` is swallowed and logged |
| 9 | Loading-screen background with swapped, striped and garbage blocks | RenderWare sends the background textures in one GIF DMA chain (PATH3), one EOP packet per texture, several to the same VRAM address. Before each draw the VIF1 does `MSKPATH3 0` (let one texture through) and `MSKPATH3 1`. The runtime kept the whole chain as one block and released it at once, so each draw saw the last texture sent to that address | `PS2X_PATH3_POLICY=1` (default): a masked chain is split at EOP boundaries; each `MSKPATH3 0` releases one packet and an unmasked `FLUSHA` releases the rest (`ps2_memory.cpp`, `ps2_vif1_interpreter.cpp`) |
| 10 | The 3D menu object "exploded" (W ~1e19), wrong material colors (magenta instead of grey), "LANGUAGE SELECTION" title missing | Wrong EE MMI instructions in PS2Recomp. The material color is built with `PEXEW`+`PPACW` (`FUN_002a6140`); `PEXEW` swapped neighbouring word pairs, so alpha became a VIFcode and W became ~6e26. `PINTEH`, `PSUBUH` (no saturation), `PMULTH` (summed the products) and `PMFHL.LW/UW` (ignored bits 127:64 of HI/LO) were wrong too | `include/ps2_mmi_exact.h` with the manual's semantics; the `ps2xRecomp` generator emits the new versions (`tools/patch_mmi.py` rewrites already generated code) |

Other runtime fixes found during boot and in the menus:
- **IOP heap:** a bump allocator filled up (`sceSifAllocIopHeap` of 8 KiB failed). Now first-fit, from `0xA0000`.
- **IRX arguments:** the emulated IOP called a module's `start(argc, argv)` with (argument size, raw buffer). Now
  `argv` is built like modload does: `argv[0]` = path, one string per NUL, NULL-terminated
  (`ps2xIOP/src/emulator/iop_emulator.cpp`, `loadImage`).

## 5. Menus: Bink video, language screen, controls

### Bink video of the menu

The fire video behind the menu plays, decoded by the game's own (recompiled) Bink 1 code, with its I/O done by RAD's IOP
module (`RAD_IOP_SIDE`, embedded in the ELF at `0x5A4740`). Five defects, each hidden behind the previous one:

| # | Symptom | Cause | Fix |
|---|---|---|---|
| 1 | An 8 KiB `sceSifAllocIopHeap` failed | Full IOP heap (bump allocator) | First-fit allocator (above) |
| 2 | EE busy-waiting at `0x290C08` on the ready flag `0x5D446C` | `RAD_IOP_SIDE` requires `argc == 3` (name, SIF channel, audio flag) and returned "not resident" without creating the thread that sends the ready command | `argv` built like modload (above). Applies to every module |
| 3 | `BinkOpen` stopped after two 4 KiB blocks | `isceSifSendCmd` (game code at `0x39CF38`) calls `_sceSifSendCmd(cid, mode, packet, size, src, dst, len)`, which the recompiler bound to the `sceSifSendCmd` HLE, whose arguments start one register earlier. The packet became address `1` and the command vanished with a success code. Every command sent from inside a SIF handler was lost | `ps2_stubs::sceSifSendCmdInternal` (repacks the registers) + an override at `0x39CDC0` |
| 4 | The video opened but only frame 1 was decoded (`BinkWait` always said wait) | RAD's clock (`0x2922A0`) reads COP0 `Count`; the generated code reads `ctx->cop0_count`, which nothing updated | `EeScheduler`: the running context's `Count` follows the EE cycle counter, which the scheduler keeps in real time |
| 5 | After ~70–180 frames the main thread hung or jumped to `0x5DCBE4` | Dispatcher bug: if after a call `ctx->pc` is still the target's entry, `dispatchGuestBranch` assumes a stub returned and forces the return. In the recursion `0x35D840` → `0x36DB30` → `0x35D840`, the inner call yielded at a checkpoint with `pc = 0x35D840`; the outer one "faked" the return and the caller continued on the inner call's stack frame | `PS2Runtime::dispatchGuestBranch` applies the heuristic only if no checkpoint yielded during the call (`EeScheduler::yieldSerial`). A generic runtime bug: any recursive function that yields in its self-call is affected |

`GR_BINK=0` turns the video off (`BinkOpen` fails, black background). The video's audio is silent (null audio device).

### Language screen skipped

The port uses English and skips the flag screen; the game reaches the main menu without input.
- The language index is at `0x4A84EC` (0 = English). At startup (`0x2464F8`) the game reads the system language with
  its `sceScfGetLanguage` (`0x37B738`).
- `LanguageSelectScreen::Enter` (`0x21F040`) checks a "language already chosen" flag (`0x3A67B0`, getter `0x1B7530`):
  when set, the screen skips itself (the path the game uses when the menu returns to it in the same session).
- Choosing a flag (`LanguageSelectButton`, `0x21F1D8`) calls `0x25A800(language, 1)`, which stores the language and
  reloads the texts (`0x25A6A8`).
- Override: `0x37B738` always returns English (SCE code 1) and the getter `0x1B7530` always returns 1.
  `GR_LANGSELECT=1` brings the screen back.

### Controls

The game embeds SCE `libpad` 3.0.2 (`0x3169E0`–`0x317708`), which talks to `PADMAN.IRX` over SIF RPC and reads the
state frames the padman DMAs into EE memory. The emulated IOP runs the padman, but there is no SIO2 hardware behind it:
the frames keep what `scePadPortOpen` wrote (state 5, "executing command"), and the game's pad manager (`0x1C2690`
setup, `0x1C27E0` per-frame check, `0x1C4040` read) only reads buttons in states 6 (stable) or 2.

Fix: the `libpad` functions the game calls are bound to the runtime's `scePad*` emulation, which reads the PC pad
(`GR_PAD=0` restores the original `libpad`):

| Address | Function |
|---|---|
| `0x3169E0` | `scePadInit` |
| `0x316D90` | `scePadPortOpen` |
| `0x3170D0` | `scePadRead` |
| `0x317148` | `scePadGetState` |
| `0x3171C8` / `0x317280` | `scePadSetReqState` / `scePadGetReqState` |
| `0x3172E8` / `0x317420` | `scePadInfoMode` / `scePadSetMainMode` |
| `0x3174D8` / `0x3175A0` | `scePadSetActDirect` / `scePadSetActAlign` (vibration: ignored) |
| `0x317698` | `scePadGetModVersion` |

Mapping (`ps2xRuntime/src/lib/ps2_pad.cpp`; gamepad and keyboard work at the same time):
- Gamepad, PCSX2 layout: face buttons by position (bottom = ✕, right = ○, left = □, top = △), LB/RB = L1/R1, LT/RT =
  L2/R2, stick clicks = L3/R3, Back = Select, Start = Start, both sticks (scaled by 1.33 like PCSX2's `AxisScale`).
- Keyboard: arrows = D-pad; WASD = left stick; IJKL = right stick; X or Space = ✕; C, Esc or Backspace = ○; Z = □;
  V = △; Q/E = L1/R1; left/right Shift = L2/R2; left/right Ctrl = L3/R3; Enter = Start; Tab = Select.
- Scripted input for tests: `PS2X_PAD_SCRIPT="32:DOWN,44:CROSS,130:LUP:3000"`. Each event is
  `seconds:inputs[:ms]` from the start (200 ms by default); inputs join with `+`. Names: `UP DOWN LEFT RIGHT CROSS
  CIRCLE SQUARE TRIANGLE L1 R1 L2 R2 L3 R3 START SELECT`, sticks at full tilt (`LUP LDOWN LLEFT LRIGHT RUP RDOWN RLEFT
  RRIGHT`) and `NONE`. An active event replaces the PC pad.
- PAL controls in the level: SQUARE light attack, TRIANGLE heavy, L2 chain attack, R1 block (held), R2 shotgun, CROSS
  jump / double jump, CIRCLE grab / penance stare, L1 retribution.

Two defects found on the way:

| Symptom | Cause | Fix |
|---|---|---|
| After a few seconds of menu the image froze; the main thread spun in `0x3174D8` (`scePadSetActDirect`) | `bindAddressHandler` bound the raw emulated handler. The stubs the recompiler generates set `ctx->pc = $ra` before calling the emulation; the raw handler left `pc` at the entry, so a thread paused right at the call came back at the entry and the scheduler called the handler again, forever | `game_overrides.cpp`: `resolveHandlerByName` returns the handler wrapped in `returnToCallerThen<>`, the same shape as the generated stubs |
| The opening video (`FMV1N.BIK`, with sound) froze on its first frame; ~97% of the EE in RAD's audio mixer (`0x295030`/`0x295210`) | `RAD_IOP_SIDE` plays sound with `sceSdBlockTrans` in a loop (AutoDMA) and asks the EE for 2 more KiB every half buffer played. The emulated IOP finished the SPU2 DMA in ~2 cycles per word (~27 µs per half instead of ~10.7 ms): requests came ~400× too fast | `ps2xIOP/src/emulator/core/iop_memory.cpp`: with AutoDMA on (ADMAS register, `0x1B0`) the SPU2 DMA takes the playback time, 768 IOP cycles per word (48 kHz, stereo, 16-bit). Plain copies to SPU2 RAM stay fast |

### RenderWare Audio on PAL, cross-checked with the NTSC-U notes

What the NTSC-U notes in `context/` describe holds on PAL too:
- **Synchronous** RWA commands follow the pattern `GetThreadId()` (`0x39A090`) → thread id in `$t1`, command in `$a3`
  → send (`0x36BD60`; NTSC-U `0x36BC20`) → `SleepThread()` (`0x39A0C0`; NTSC-U `0x399F00`). The reply callback
  (`0x36D3C8`) stores the result and calls `WakeupThread` (`0x39A0D0`) on the packet's thread.
- The synchronous wrappers are at 0x36C3B0, 0x36C930, 0x36CDB0, 0x36D1D0, 0x36D2A8, 0x36E6C8, 0x36E728, 0x36E998,
  0x366358 and 0x3663B8 (e.g. 0x36CDB0 sends command 0x34).
- The send takes a semaphore (`WaitSema`) and jumps through a table at `0x5AD680` indexed by `command − 3` (commands
  3–0x19). Only 7 and 8 (wave upload in 0x8000-byte blocks) set the DMA-busy flag at `gp − 0x6E58` (`0x5B1198`), the
  flag the NTSC-U notes call `RwaDmaIsBusy`.
- Command **0x14** leaves `0x36DB30` with a 0x680-byte buffer and `$t1 = 0`: it is asynchronous, nobody sleeps on it
  and it does not touch the DMA flag, so swallowing it in null-audio mode cannot hang anything by itself.

The difference from the NTSC-U approach: here the EE→IOP command path was fixed in the runtime (boot table, step 4), so
`cid 0` packets reach the real `RWA.IRX`, and commands are answered locally only after audio falls back to the null
device.

## 6. Rendering bugs

### Invisible character and HUD: `SQRT.S` read the wrong register

**Symptom.** In the level neither the character nor the HUD was drawn, and 85% of the level's primitives had zero
area. The main menu had large gold triangles over it.

**Path to the cause.**
1. The VU1 was right. The skinning microprogram (entry `0x000`; pair 1 is `LQ.xyw vf28, 0x3F0`) loads the
   world-view-projection matrix from qwords 1008–1011. In a VU1 dump of the level, 1,096 of the 1,121 matrices of
   this program were complete. The character's arrived with rows 0–2 zeroed (16 calls) or with only row 1 (9 calls),
   and its vertices collapsed onto the projection of the translation: the screen centre and ~130 px below it, where
   the character stands.
2. Row 1 in the second case equals row 1 of the camera matrix, so the object matrix was `right = 0, up = (0,1,0),
   at = 0` plus the position. An EE RAM snapshot taken at the `MSCAL` of a bad matrix has exactly such a matrix at
   `0x01526190`, with the character's position.
3. RenderWare's `RwV3dNormalize` (`0x2E5C78`) sums x²+y²+z² into `$f1` and executes `sqrt.s $f1, $f1`
   (`0x46010044`). The generated code was `f[1] = FPU_SQRT_S(f[0])`, and `$f0` holds z² at that point. The "length"
   became |z|, so every vector with z = 0 (like `right = (1,0,0)`) normalized to (0,0,0), and `at = right × up = 0`.

**Cause.** On the EE, `SQRT.S fd, ft` takes the radicand from the **ft** field (bits 20..16); fs is 0 (EE Core manual,
binutils' EE opcode entry `"D,T"`, PCSX2). PS2Recomp used fs, so it always computed `sqrt($f0)`. Of the 336 `sqrt.s`
in the executable, the 101 with ft ≠ 0 (in 64 functions) gave wrong results: the game's `sqrtf` (`0x2936A0`),
`RwV3dNormalize` and other RenderWare and game vector/matrix functions. None has fs ≠ 0.

**Fix.** `ps2xRecomp/src/lib/fpu_translator.cpp` reads ft. Upstream PS2Recomp made the same fix on `main` on
2026-11-24 (commit `ccc1655`). The `e563698` base (2026-10-22) still has the bug, as does any PS2Recomp build from before
that date. `tools/patch_fpu_sqrt.py` fixes already generated code: it checks each line against the instruction word in
the comment and is idempotent. Test case in `ps2xTest/src/ps2_float_semantics_tests.cpp`.

**Result.** The character and the HUD appear. The gold shapes in the menus are gone and the menu's 3D background
appears. Degenerate skinning matrices went from ~25 per frame (2.4% of the calls) to 6 in 262,144 calls, all at one
instant (two objects ~30 units from the camera).

Ruled out on the way: the VU0's 4,096-cycle budget; VF0 in new threads (fixed anyway: `initVu0Constants` sets
VF0 = (0,0,0,1) in new contexts); the VU0 macro translation and COP2 transfers; sine and cosine (`0x2933D8` and
`0x2936C8` only build audio FFT tables); the VIF0.

### Highlighted menu item without text: `CVT.W.S` rounded instead of truncating

**Symptom.** In every menu the highlighted item showed its frame but no text. Moving the cursor brought back the
previous item's text and hid the new one's.

**Path to the cause.**
1. GS: the highlighted text reaches the GS with vertex colour (109,94,51) and alpha **0**, the RGB changing every
   frame; the other items arrive with (63,63,63,127). With alpha 0 and the blend `(Cs−Cd)·As+Cd` (`ALPHA=0x44`) the
   text is transparent. Tool: `tools/gsreplay/draws_bbox.py` over `gsreplay --draws F`.
2. VU1: the microprogram already receives alpha 0. The colour comes from a `UNPACK V4-8` of the packet RenderWare
   instances and pulses from frame to frame: (217,189,103,0), (226,203,136,0), …, (255,255,255,0) and, at the peak,
   (0,0,0,0): a 256 overflowing the byte. Tool: `tools/vu1replay/packet_colors.py` over `vu1replay --packets`.
3. EE: the pulse colour lives in a font structure at `0xA60E80` (floats 0–255). `PS2X_WATCH_WORDS=00A60E80:4` with
   `PS2X_WATCH_FROM=24` showed the writer: a call to `0x2100A0` inside `FUN_0020fc58`, which draws an item's text.
4. `FUN_0020fc58` computes `t = (cos(...)+1)/2` and mixes white (1,1,1,1) with gold (0.8, 0.651, 0.2, 1), both
   constants at `0x591440`. Each channel is converted with `(int)(x*255.0f + 0.5f)` (`mul.s`, `add.s` of 0.5,
   `cvt.w.s`, `sb`). Alpha gives exactly 255.5, and the RGB reaches 255.5 at the peak of the pulse.

**Cause.** The runtime's `FPU_CVT_W_S` was `(int32_t)nearbyintf(x)`, round to nearest even. The R5900's `CVT.W.S`
truncates toward zero: the EE has no rounding modes, and ee-gcc uses `cvt.w.s` for `(int)x` because the R5900 has no
`TRUNC.W.S`. So 255.5 became 256 and the `sb` stored 0. PCSX2 truncates too, and saturates from 2^31 on. The executable
has 715 `cvt.w.s` in 293 functions; every conversion with a fraction ≥ 0.5 came out one too high.

**Fix.** `ps2xRuntime/include/ps2_runtime_macros.h`: `ps2_cvt_w_s()` truncates and saturates like the hardware
(`0x7FFFFFFF` or `0x80000000` by sign), and `FPU_CVT_W_S` calls it. The generator already emits `FPU_CVT_W_S`, so it
does not change, but the header is included by every generated file and everything recompiles. Test case "FPU
CVT.W.S truncates toward zero and saturates beyond 32 bits" in `ps2xTest/src/ps2_float_semantics_tests.cpp`.
Left as is: the VU0 macro `VFTOI` already truncates (`_mm_cvttps_epi32`), but a positive overflow gives `0x80000000`
instead of `0x7FFFFFFF`.

**Result.** The highlighted item shows its text, pulsing between gold and white. In the level, the two wall
gargoyles that were solid black silhouettes now have texture and dark red shading: the same pattern, a colour that gave
256 and became 0.

### Magenta borders in the level: sprites sampled half a texel ahead

**Symptom.** A magenta strip of ~10 px on the right and ~8 px at the bottom of the level.

**Path to the cause.**
1. The border pixels come last from a full-screen pass: 32×128 sprites with additive blend (`Cs·FIX+Cd`,
   `FIX=0x80`) reading `tbp=10240` in CT32.
2. `tbp=10240` is `zbp=320` × 32: the game reuses the Z buffer's memory as a 512-wide target for a bloom. It shrinks
   the screen to 320×256 (80 sprites), clears a quarter-size area with (115,115,115,38), builds a 160×128 image there
   with a bright-pass `(Cs−Cd)·Ad`, i.e. (Cs−115)·38/128, runs a few blur passes and adds the result to the screen.
   The last pass uses `REGION_CLAMP` (u 320–479, v 0–127), which the runtime already handled.
3. The decoded buffer (`gsreplay --tex 3901 10240 8 0 512 256`) showed the last column and the last row of the
   quarter-size image in magenta. Around them is the rest of the Z memory, which read as colour gives magenta stripes.
4. The intermediate passes use `REPEAT` with coordinates built for the GS convention. A 32 px target with `uv` from 257
   to 321 (2:1, bilinear) reads u = 257 + 2i at pixel i, i.e. texels 256+2i and 257+2i, and texels 318 and 319 at the
   last pixel. No pass leaves its area.

**Cause.** The runtime's sprite rasterizer evaluated UV at the pixel centre, `(x − x0 + 0.5)/W` (the D3D
convention), and truncated the UV fraction (`v0.u >> 4`, so 472.5 became 472). The GS evaluates at the integer pixel
position, `U0 + (U1−U0)·(x−X0)/(X1−X0)`, like PCSX2's software renderer. With the extra half pixel each pass read one
texel past its area and carried Z garbage into the border.

**Fix** (`ps2xRuntime/src/lib/gs/`). `DrawSpriteReference` (`gs_cpu_backend.cpp`) and `DrawSprite`
(`gs_cpu_backend_fast.inl`) keep the 1/16 fraction and evaluate at `(x − x0)/W`; `LaneTexelRect` uses the same UV.
Triangles still use the pixel centre (`x + 0.5`): changing that affects all geometry and needs its own validation.

**Validation.** Identical VRAM hashes between the reference, fast and lane paths on both traces (3,931 and 1,540
frames), and 0 out-of-area pixels or texels in the `GS_VERIFY_LANE_RECTS` build. Against the old references, 1,941
level frames and 185 menu frames changed (textured sprites now sample elsewhere; on the menu's loading screen the change
is resampling only, 6,150 pixels with at most 15 of difference in the RGB sum). In the trace and in the game the level
has 0 magenta pixels in the last 16 columns and rows.

## 7. Performance

### How it is measured

- **Frames per second** means frames the game finishes (`eeflips/s`: EE writes to `DISPFB1` that change the frame
  buffer) and frames that reach the window (`shown/s`). Both are in the `[sched/s]` line of `PS2X_SCHED_STATS=1`.
  `flips/s` (VBlanks where `DISPFB` changed) over-counts once display writes are queued, because the game rewrites
  `DBY` every field.
- **A/B runs.** `tools/ab_gameplay.ps1` alternates two executables (or two environments of one executable) A, B, A, B
  with the same scripted input. `-Combat` fights with the PAL controls, `-Air` adds air combos and `-ExtraSeconds 420`
  reaches the demon fight. The laptop used here (6 cores, 12 threads, 15 W) varies ±15% with temperature and about 2×
  on battery, so only alternating runs of the same session are compared. It also lowers its clock after a few minutes
  of load on every core, so replay A/Bs wait 30 s before each run (`gsreplay/ab_stream.ps1 -PauseSeconds 30`).
  Combat also varies between runs because the fight is different each time (two runs of the same build can differ by
  16%).
- **Replays** measure one component at a time: `tools/vu1replay` re-runs recorded VU1 calls, `tools/gsreplay`
  re-runs a recorded GS trace (both with the runtime's own code).
- **Nothing changes the output.** Every VU1 change keeps the `vu1replay` hashes of every call identical to the
  interpreter's on all recorded dumps (data memory, registers, PATH1 packets). Every GS change keeps the per-frame
  VRAM hash and the hash of every captured frame identical on all traces (menu, level, level after the SQRT fix,
  combat).

### Milestones in the first level

| Date | Main change | Standing | Combat |
|---|---|---|---|
| 11-25 | GS and VU1 in software, VU1 interpreter | ~1.7 | |
| 11-25 | VU1 interpreter 2× faster | ~2.9 | |
| 11-25 | VU1 block compiler, first version | 7.0–7.4 | |
| 11-26 | GS lanes, IOP batching, buffer reuse, generator v2–v5 | 16.3 | |
| 11-26 | 6 GS lanes instead of 4 | 17.3 | |
| 11-29 | character and HUD now drawn (SQRT.S) | 15.8–17.2 | |
| 11-29 | VU1 recorded again, VIF1/VU1 thread | 17.4–18.8 | |
| 11-30 | GS rasterizer and uploads | 17.1 → 23.0–25.8 | |
| 11-30 | display writes queued, SIMD pixel, cheaper presentation | 25.2 → 28.9 | |
| 11-30 | VIF1/VU1 thread work | 26.2 → 30.35 | |
| 12-01 | combat recordings, VIF0 send without waiting | | 21.8 → 25.6 |
| 12-02 | VU1 generator v8 | | +11–12% |
| 12-02 | lighter GS (hot states, early Z) | | frames shown ~13 → ~36 |
| 12-04 | VU1 block traces, `blendps`, presentation queue | | 38.9 → 42.9 |
| 12-05 | VU0 compiled, compact GS queue, air-combo recordings | | 28.9 → 40.5 with air combos |
| 12-05 | VU1 blocks found by content | | 37.1 → 39.1 |
| 12-06 | GS palette pages, virtual lanes | | no change (combat is limited by the VU1 thread) |
| 12-07 | FMAC fast path, GS block uploads, cheaper run assembly | | 38.5 → 43.8 |
| 12-12 | GS hot triangles 4 pixels at a time, VU1 branches in local variables | | 44.3 → 47.5 |
| 12-13 | cheaper GS triangle setup, palettes and CLUT loads | | within the run-to-run spread (replay −6.6%) |
| 12-13 | VU1 PATH1 waits in batches, GS draw state built once per change | | 47.0 → 52.7 |

Numbers from different rows come from different sessions and are not comparable with each other; each row is an
A/B of that day. The last row was measured together with an early GS frontend thread that is not in the patches;
alone, that version of the thread measured +1–3%, so most of the gain comes from the two changes of the row. Combat
now averages ~50 frames per second and the demon fight 37–44.

### Boot and menus

Time to the language menu (`tools/time_to_menu.ps1`, marker: the first `BinkOpen`):

| Step | Time | Cause / fix |
|---|---|---|
| Start | ~470 s | — |
| One log line per copied word removed | — | `PS2Memory::markModified` logged every word of scratchpad→RAM DMAs (~600 KB/s of stdout, ~30% of the EE thread) |
| IOP in batches, IOP scheduler | 140.6 s | The EE accounts 8 cycles per function call, and each accounting ran the IOP for 1–4 cycles. Now the IOP runs in batches of 512 cycles (`IopEmulator::runEeCycles`) |
| EE event queue without allocation | 109.4 s | `std::deque` replaced by two alternating vectors in `processPendingEvents` |
| Idle RWA thread throttled | 71.1 s | `RWA.IRX`'s streaming thread (priority 0x7E) only spins on a free semaphore. With null audio, `PS2X_IOP_LOWPRIO_THROTTLE=126` runs threads of priority ≥ 0x7E at 1/16 |
| Scheduler fast path | 41.5 s | `processPendingEvents` returns early with no event, deadline or timer |
| EE clock in real time | ~25 s | The game busy-waits for VBlank, and each spin counted only ~8 cycles, so VBlank came 9–19 times per second. When a deadline (VBlank/alarm) has passed on the real clock, the EE clock jumps to it (`PS2X_EE_REALTIME=0` turns it off) |

The software GS took 74% of the EE thread in the menu; with drawing off (`PS2X_GS_NODRAW=1`) the menu ran at 60.
- **Rasterizer fast path** (`gs_cpu_backend_fast.inl`): each row walks a conservative x interval, the pixel state is
  decoded once per primitive, frame and Z are addressed directly with the swizzle done once per row, the CLUT is
  expanded into a cached palette, and `floor`/`ceil`/bilinear use SSE4.1 with the same rounding.
  `PS2X_GS_FASTRAST=0` returns to the reference path.
- **`/Ob2`** for `ps2_runtime` and `ps2_iop` (RelWithDebInfo uses `/Ob1`).
- **GS on its own thread** (`GSThreadedBackend`): draws, CLUT loads, uploads and `TEXFLUSH` run in order on a worker;
  VRAM reads wait for the queue. `PS2X_GS_THREAD=0` turns it off.
- **Lanes** (`PS2X_GS_LANES`): lane i draws the rows with `(y/8) % n == i`, each with its own CLUT, palette and
  texture page cache. A sequence of commands runs on all lanes in the same order; it is cut when a command reads as
  texture/CLUT pages the sequence writes (or the reverse), on uploads, and when two draws write the same pages with
  different layouts.
- Menu: ~15 → 53–60 frames per second.

### VU1: from the interpreter to generated code

The interpreter simulates the VU1 cycle by cycle: delayed write queues for VF/VI/ACC, MAC/status/clip flags with a
4-cycle latency, Q/P, stores, XGKICK (PATH1) advancing one quadword every 2 cycles, and the "exact" result of each
FMAC in `long double` to decide overflow/underflow. The level made ~1,000 microprogram calls per frame, ~1,760 VU1
cycles each.

**Interpreter** (`vu1replay`, 3,000 calls recorded in the level): 565 → 281 µs per call, bit-identical. Commits only
when an entry is due, bit masks of the valid entries of each queue, the decoded pair used by reference, the operand
helpers inlined, SSE operand normalization, the 64 KiB XGKICK buffer no longer cleared on every XGKICK, and each FMAC's
operation decoded once per instruction (`FmacPlan`). `ps2_vu1.h` left `ps2_runtime.h`, so changing the VU1 no longer
recompiles the generated code.

**Block compiler.** The VU1 runs RenderWare's microprograms, and a few thousand block entries cover what the level
executes. The compiler does not re-create the pipeline: it records how the reference interpreter executed each block
and generates C++ that only computes the values.
1. **Recording.** With `PS2X_VU1_RECORD=<file>`, the interpreter records each variant (block, pipeline state at
   entry): the instruction pairs, the cycle each was issued, the queued values, the commits (with the lanes that
   actually reach the register) and the pipeline state at exit. The entry state becomes a canonical key (`PipeState`
   + hash of the microcode image); the same key always behaves the same way. The recorder re-verifies every key it
   meets again.
2. **Generation.** `python tools/vu1gen/vu1gen.py <recording> ps2xRuntime/src/lib/vu/vu1_gen.inl` emits one function
   per variant with all timing fixed: commits become assignments at the recorded cycle, and values still pending at
   exit are returned in canonical form.
3. **Execution.** At each block entry `run()` looks the variant up by key. If found, it runs the generated function and
   chains directly to the next block (successor cache); otherwise it interprets. `PS2X_VU1_COMPILED=0` turns it off.

| Version | What changed | µs per call |
|---|---|---|
| interpreter | (after the optimizations above) | 281 |
| v1 | timing compiled, chaining, template FMAC, SIMD FMAC with exact results in `double` | 84 |
| v2 | common lower and upper instructions as direct C++, fast path for FMAC flags | 62 |
| v2, later | FMAC kernel split, more lowers inline, zero lanes in the fast path | 48 |
| v3 | normalized register copies kept per block, exit state written field by field | 28.9 |
| v4 | FMAC returns its normalized result | 28.0 |
| v5 | everything written 16 bytes at a time, constant exit structure moved out of the block | 20.6 |
| v6/v7 | XGKICK advanced in batches, SQRT/RSQRT inline, `__restrict` | 19.3 |

The fast path for FMAC flags: if every written lane's float result has an exponent in [2, 253] (and, for product-sums,
the rounded product too, at most 2²⁰ times larger than the result), then |exact − result| < |result|/7, the exact value
is normal with the same sign, and the flags come from the sign bits alone. Otherwise the exact path runs. Lanes whose
exact value is zero without rounding are accepted too (ADD/SUB giving ±0, MUL with a zero factor, product-sums with a
zero factor or a zero accumulator and product).

Later versions, all measured with `vu1replay` on a combat dump:
- **v8, dead flags.** The generator tracks flag commits and readers (`FMAND`, `FMEQ`/`FMOR` read MAC;
  `FSEQ`/`FSSET`/`FSAND`/`FSOR` read status; any interpreted pair counts as a reader). A commit is dead when a later
  commit writes the same bit before any reader and the flag is not in the block's exit state; its FMAC then computes
  only the sticky bits. 54% of the 45,284 FMAC flags were dead. Temporaries without initializers (the hot block's
  stack frame went from 1,936 to 704 bytes), memory accesses without a redundant bounds test, operands normalized from
  the temporary just written. 21.9 → 19.9 µs per call.
- **Block traces.** A block almost always hands over to the same successor (98% in the median), and chains are ~73
  blocks long. `PS2X_VU1_TRANSITIONS=<file>` (in `vu1replay`) counts block-to-block transitions, and
  `vu1gen.py --traces <file>` follows the dominant successor (≥ 60%) from the hottest block no trace has. A trace runs
  several blocks in one function body with the normalized register copies carried across; a trace whose last block
  returns to its first is a loop and iterates itself. Before each block after the first it makes the dispatcher's
  checks (pc, D/T bits, cycle budget, stop request) and, if one fails, returns to the dispatcher with the last block run
  and the parity of its exit state. 167 traces (69 loops), 589 blocks; 85% of block transitions stay inside a trace.
  22.4 → 20.2 µs per call.
- **Fewer instructions per pair.** The lane merge of a commit (`genBlend<DEST>`, 69,621 uses) is one SSE4.1 `blendps`;
  `vuNormalize4` went from 12 to 9 operations (checked against the old one on all 2³² bit patterns). 17.7–18.8 →
  16.2–17.0 µs per call.
- **No status flags** (`vu1gen.py --status-dead`). None of the 135 recorded programs reads the status register;
  only `FMAND` reads MAC. Dead flag commits compute nothing and live ones that are not pending at exit compute only MAC.
  The status bits (Z/S/U/O and sticky) of compiled blocks no longer match the PS2's; the D/I bits (from FDIV) still
  do. The generator refuses if any recorded pair reads the status, and the runtime warns once if a
  `FSEQ`/`FSAND`/`FSOR` runs. `vu1replay --mask-status` hashes the state without bits 0x3CF. 16.1 → 15.4 µs per call.
- **FMAC fast path, V1c.** `vuNormalize4` in 6 operations (same bits on all 2³² patterns, `tools/vu1gen/norm_test.cpp`),
  the exponent tests as one compare on the magnitude bits, a cheaper product-sum test, zero factors without flags
  (with a or b zero the exact value is c, a normalized operand, so r = c ± 0), and the MAC-only test in two levels.
  11.75 → 10.83 µs per call (−7.9%, without the replay's packet hash).
- **Branches in local variables.** A block that ends normally ends with a branch and its delay slot (the recorder
  closes the block right after the delay slot, and blocks start with no branch pending). The branch result now stays in
  local variables (taken, target) instead of going through `branchPending`/`branchTarget`/`branchDelay`; the delay
  slot sets the pc from them and leaves exactly what the interpreter leaves. The next pc and the target are constants,
  which is valid because `VU1Interpreter::run` now enters compiled blocks only when the code size is the unit's micro
  memory size. Inside a trace, the check before each block compares that pc instead of reading it back, and the blocks
  after the first take their inputs from the previous block's local variables instead of the buffer (a VF/ACC value
  from an FMAC kernel brings its normalized copy along). 2,594 static branches; `vu1_gen.inl` 21.6 → 20.2 MB.
  `vu1replay`: −5.3% per call in combat, −4.0% with air combos. `vu1gen.py --no-static-branch` and
  `--no-entry-locals` go back to the old code (A/B).
- **PATH1 waits in batches** (12-13). The interpreter waited for the end of an `XGKICK` transfer one cycle at a time:
  a pair with `XGKICK` waits while the previous transfer runs, and at the end of a program (E bit) `flushPipelines`
  stepped `advanceOneCycle` while anything was pending, each step committing the pipelines and moving the transfer
  (one quadword every 2 cycles). Now `advanceTo` jumps over the cycles with no commit pending and applies the PATH1
  steps in one go, `advanceWhileXgkick` does the same up to the next commit while a transfer runs, and
  `progressXgkickCycles(n)` returns in how many of the n steps the transfer was still running. A commit that is
  already due is never skipped (every function that queues on the pipelines updates `m_nextCommitCycle`).
  `vu1replay`: the same hashes and the same VU1 cycle count in every call of the 7 dumps; −10.4% in combat, −9.6%
  with air combos.

**Coverage.** A variant exists only if someone played that code with the recorder on:
- the recording from before the SQRT fix missed the character's skinning paths (~20% of block entries went to the
  interpreter); a new recording made the level fully compiled;
- the intro cutscene uploads its own set of microprograms; combat (`tools/combat_pad.ps1`,
  `tools/vu1_record_combat.ps1`) and air combos (`combat_pad.ps1 -Air`) needed recordings of their own.
  `tools/vu1gen/merge_recordings.py` merges recordings and drops repeated keys;
- **branch exploration** (`vu1replay --explore`): the interpreter calls a hook (`VU1Interpreter::BranchExplorer`)
  before each conditional branch (null in the game; compiled blocks never call it). The replay runs each recorded call
  as it was and again with one data-dependent branch (IBEQ/IBNE/IBLTZ/IBGTZ/IBLEZ/IBGEZ) inverted at a time, for the
  (block, direction) pairs no execution has taken, with the recorder on. The inverted path runs for up to 2,000 cycles
  (`--window`); a JR/JALR may only go where some JR/JALR of the same image went in the recorded runs, or to a return
  address of this run. A variant depends only on the instructions and the pipeline state, never on data, so what the
  inverted path records is valid in the game. `--depth 2` inverts one more branch after the first. On 7 dumps this
  added 4,048 variants (+26%), 0 divergences on re-verification;
- **blocks by content.** A key starts with the hash of the whole 16 KB microcode image, so a known block under a new
  combination of microprograms was a miss: the 15,827 variants recorded were only 2,238 distinct blocks under 207
  images, and 72–100% of each new recording's keys were known blocks under new images. The generated code of a block
  does not depend on the image, so `vu1gen.py` emits each block function once (19,875 variants → 2,117 block functions
  and 231 exit functions; `vu1_gen.inl` went from 118 MB to 21.6 MB) and writes a content table
  (`kVu1ContentEntries`: the key with a constant instead of the image hash, the pc, the instruction words and why the
  block ended). After an image-key miss the runtime (`VU1Interpreter::findContentBlock`) computes the content key and
  uses the block only if **all** its words, the last pair included, are in microcode memory now. Results (including
  "none") are cached per (image hash, pc, state). `PS2X_VU1_CONTENT_KEYS=0` turns it off; `force` sends every lookup
  through the table (validation: all 4,562,411 block executions of the 7 dumps came from the table, 0 differences).
- All of the game's VU microcode is in the executable (`tools/vu_inventory.py`): 74 DMA chains with `MPG`, 99,250
  instructions. The 207 images are combinations of them, so the missing code can be enumerated from the executable.

### The VIF1/VU1/GIF thread

`PS2X_VU1_THREAD=1` (default): starting a VIF1 or GIF DMA copies the chain and queues it; a thread processes the queue
in order (UNPACK, VU1 on MSCAL, XGKICK, PATH2/3 and the GIF arbiter). Code in `ps2_memory.cpp` ("VIF1/GIF DMA worker")
and `include/runtime/ps2_gs_dma_worker.h`.
- A first version kept `STR=1` until the thread finished: no gain, because RenderWare's DMA manager (`FUN_002f37f8`)
  waits for VIF1/GIF `STR`, `VIF1_STAT`, `VPU_STAT` and `GIF_STAT` to be idle before every GIF start and FIFO write.
- The final version **completes the channel at the start**, exactly as when the chain ran there (`STR=0`, `QWC=0`,
  `D_STAT`, handler right after the store). The queue keeps the start order, so a texture upload (PATH3) never passes
  draws (PATH1/2) started before it. VIF1 FIFO writes become queue work too.
- The EE waits for the thread only where it would see its results: VU1 memory, VIF1 registers, FIFO reads, GS
  privileged registers except CSR, `processPendingTransfers` (stubs) and the native GIF path. The `FBRST` D/T bits
  are captured per VIF1 job; the VU1 stop bits come back through the scheduler's `Dmac` event. Backpressure: the EE
  waits above 64 MB of queued work.
- **Display registers on the queue** (`PS2X_FLIP_AHEAD`, default 2): writes to `PMODE`, `SMODE2`, `DISPFB1/2`,
  `DISPLAY1/2` and `BGCOLOR` (game stores and the `sceGsPutDispEnv` HLE) are applied by the thread in DMA order, and
  the EE may be at most N buffer swaps ahead. Before, every swap made the EE wait for the VU1 to finish the frame.
  A/B: 1 swap 27.5 fps, 2 swaps 29.2, 3 swaps 29.3. Each extra swap can add a frame of input latency.
- **VIF0 send** (`PS2X_VIF0_SEND_WAIT`, default 0 since 12-01): `sceDmaSend` on VIF0 (VU0 microcode) no longer waits for
  the VU1 thread, which drained its queue in the middle of every frame. Combat A/B: 22.7 and 25.0 → 25.5 and 25.4.
- **VIF1 UNPACK fast path** (`ps2_vif1_interpreter.cpp`): the common case (no mask, MODE 0, CL ≥ WL, 32/16/8-bit
  components) with the format fixed per call, incremental destinations and fixed-size copies. `PS2X_VIF_CHECK=1`
  runs the generic loop on a copy as well: 0 differences in 8.65 million UNPACKs.
- **GS frontend:** zero-area primitives (53% of what reached the backend) are dropped in `vertexKick` with the
  rasterizer's own test, and draw commands are built directly in the queue (`enqueueDraw`). The XGKICK packet goes to
  `GS::processGIFPacket` straight from the VU buffer when the arbiter queue is empty. The VU rounding mode goes into
  MXCSR directly instead of `fesetround`.
- **Draw state built once per change** (12-13). Combat draws ~23,000 primitives per frame. For each one the frontend
  built a new `GSPrimitiveBatch` (zeroing ~330 bytes and copying ~200 bytes of draw state field by field), and
  `enqueueDraw` compared that state byte by byte with the previous draw's. Now the GS keeps its batch and rebuilds the
  state only after a register write that can change it (every write except the vertex registers, `TEXFLUSH`, the
  transfer registers and `SIGNAL`/`FINISH`/`LABEL`); `enqueueDraw` skips the comparison when the batch carries the
  same `stateVersion` as the previous draw (batches from other sources have version 0 and are compared as before).
  Frontend time in the combat replay: 2.29 → 2.04 ms per frame (−11%); `check_exe.ps1`: 0 differences in the 6 checks.
- **VU0 compiled** (`PS2X_VU0_COMPILED`, default on): `--status-dead` blocks do not update status, and the runner's
  `CFC2` reads only vi1, vi2, vi28 and vi29, so VU0 microprograms use compiled blocks too. Interpreted VU0 reached 2.5
  million pairs per 5 s on the EE thread in combat.

### The GS

All of these keep the VRAM bit-identical (per-frame hash, per-capture hash) on every trace.
- **Footprints.** The write footprint is the rectangle the rasterizer actually visits (`LaneWriteRect`); the read
  footprint is the texels sampling can touch after each axis's wrap/clamp (`LaneTexelRect`). A verification build
  (`/DGS_VERIFY_LANE_RECTS`) checks every pixel written and texel read: 0 outside, on tens of millions of draws.
- **Lanes.** Default min(8, threads/2). More lanes help the replay but not the game, where they compete with the EE and
  VU1 threads; 6 on a 12-thread CPU.
- **Rasterizer.** Texture read straight from VRAM (`PS2X_GS_TEXCACHE=1` restores the page snapshot); row loops
  specialized per primitive (`triangleRowPixels`); bilinear "quads" with the row part of the address computed once per
  texel row (`TexelRowT`); FST sprites with V per row; `FBMSK` all ones never touches the frame buffer; Z-only clears;
  Z test before the frame-buffer read; SIMD inside the pixel (RGBA, STQ+fog interpolation, packed MODULATE/fog/blend,
  −10.5%).
- **Hot states.** One state took 56% of the combat cycles (Gouraud triangles, T4 bilinear, STQ, REPEAT, CT32 frame,
  Z16S GEQUAL, `ALPHA 0x44`, alpha test GEQUAL 0x40 with FB_ONLY, fog); CT32 bilinear sprites without Z took another
  21%. These rows run with the state fixed at compile time (`triangleRowHot`, `SpritePixelNoDepth`, `blendT<ALPHA>`).
  Early Z test before sampling (+8% in game), sprite U columns computed once per column (+4.4%), texels reused when a
  pixel's quad is the previous pixel's, CLUT version bumped only when an entry changes. Combat replay: 21.5 → 12.4 ms
  per frame.
- **Uploads.** `UploadImage` writes row segments (`VramRowWriter`, 3.9× faster; `PS2X_GS_FASTUPLOAD=0`), and since
  12-07 whole blocks (16×8 pixels of 16 bits or 8×8 of 32 bits, 256 contiguous bytes) assembled with SSE in the GS's
  column order (`writeBlock16`/`writeBlock32`; `PS2X_GS_BLOCKUPLOAD=0`). Uploads that touch no page of the run being
  built run inside it, in order (`hoistableTransfer`; `PS2X_GS_HOIST_UPLOADS=0`).
- **Palette pages.** Runs were short: 63% ended on a texture upload, and 94% of those were false conflicts. RenderWare
  puts each texture's palette in the block right before it (texture at `dbp=14656`, palette at `cbp=14655`), and the
  CLUT load marked the CBP page and the next one as read. Now only the pages of the blocks the load reads count (CSM1:
  the CBP block, or CBP+0..3 for 32 bits and CBP+0..1 for 16 bits; CSM2 still reads all of VRAM). Sprites have no
  1-pixel margin, and a REPEAT range that wraps counts as two pieces. Runs per frame: 38 → 20 (−47%).
- **Virtual lanes and CLUT skip.** `PS2X_GS_VLANES` (default 4 per thread, up to 32) row bands shared by
  `PS2X_GS_LANES` threads: each thread takes its own bands first, then steals others (a CAS on the band's run number);
  `PS2X_GS_LANE_STEAL=0` disables stealing. A band skips a CLUT load when a later load in the same run always loads,
  rewrites every 16-entry group the first wrote, and no draw of that band reads a palette in between
  (`PS2X_GS_CLUT_SKIP=0`). −3.5% GS time in the replay.
- **Cheaper run assembly.** Per-draw-state info computed once per state index (`DrawStateInfo`), no vertex copies,
  textures that fit in one page skip the texel math, and a texture read adds nothing when the run already reads all its
  pages and nobody writes them. A check build (`/DGS_BUILD_CHECK`) recomputes every command the old way: 0
  differences on 57 million draws. Block uploads + cheaper assembly: −9.2% GS time in the combat replay.
- **Compact queue.** A queued command went from ~410 bytes to 136: vertices plus an index into a per-batch table of
  draw states.
- **Hot triangles 4 pixels at a time** (`triangleRowHot4`, 12-12). The pixel of the hot triangle state was a chain of
  ~250 instructions. When such a draw runs on the lanes, a row now goes 4 pixels at a time: weights, edge test, Z,
  colour, S/T/Q and 1/Q for 4 pixels at once; the 4 texels of each pixel come from the palette already expanded to
  float, through the same bilinear rounding as the scalar path; modulate, fog, blend 0x44 and alpha test in 16-bit
  integers, 4 pixels per instruction; frame and Z reads and writes per pixel, only for the pixels still active in the
  group. Why it stays bit-identical:
  - Z is computed in double, as in the scalar path, only for values in [0, 2³¹); otherwise the group falls back to the
    scalar path (MSVC converts double to u32 through the low 32 bits of a 64-bit `cvttsd2si`);
  - the edge test uses `cmpnlt`, so NaN passes as in the scalar path;
  - blend 0x44 in 16 bits is exact, because (Cs−Cd)·As>>7 fits in an int16;
  - reads and writes change order inside a group, which is safe: different x are different addresses, the texture
    pages are not written in the run (the lanes guarantee it), and frame and Z in the same 8 KB page are checked per
    row (`rowFrameDepthOverlap`), falling back to the scalar path.

  `PS2X_GS_ROW4=0` turns it off. Combat replay −7%; in game, combat 44.3 → 47.5 frames per second together with the
  VU1 branch change above.
- **Cheaper triangle setup and palettes** (12-13). Triangles of 1 to 6 pixels took ~15% of the raster cycles, at
  1,500–1,900 cycles per primitive, nearly all setup. Each part now does the same arithmetic with less work around it:
  - row limits: the reciprocal of each edge's coefficient once per primitive instead of a division per edge and row,
    widened outwards by 2⁻³⁰. Where the limit can matter (|limit/a| < 4096, since the scissor is below 2048) the product
    differs from the quotient by less than 2⁻³⁸, so the new span contains the old one, and the per-pixel edge test still
    decides;
  - lane rows: the row loops start at the lane's first row and step from one 8-row block of the lane to the next
    (`laneFirstRow`/`laneNextRow`) instead of testing `(y >> 3) % lanes` on every row;
  - the expanded palette reads 16 consecutive CLUT entries per group (`expandPalette`, CT32 with SSE2) instead of
    calling `LookupCLUT` 256 times; the float palette of the 4-pixel path stays in the lane until the palette changes;
  - CLUT loads work per VRAM row instead of per entry (the per-entry loop stays with `PS2X_GS_TEXCACHE=1`, which
    depends on the order of reads);
  - a bilinear quad that moved one texel sideways (or up or down) while the other coordinate stayed reuses the shared
    column (row) and reads only 2 texels.

  A check build (`/DGS_VERIFY_PALETTE`) compares every expansion with `LookupCLUT` and every CLUT load with the old
  loop, entry by entry: 0 differences on 13.4 million expansions and 16.3 million loads over the 4 traces. Combat
  replay −6.6% (4 alternating rounds, all 4 won); in game the difference is smaller than the spread between runs.

Tried without gain and removed or left off: `PS2X_GS_PIPELINE=1` (all lanes on threads of their own while the worker
assembles), `PS2X_GS_OVERLAP=1`, spinning lanes, a separate GS frontend thread, a higher VU1 thread priority, CPU
affinity, more than 6 lanes in game, `/arch:AVX` and `/arch:AVX2` for the VU (bit-identical but ~5% at most, and it
would require AVX2 on every PC).

### Presentation

The window took one frame per EE VSync tick its 60 Hz loop saw. The EE VBlank and raylib's 60 Hz limiter are two
unsynchronized ~60 Hz clocks, and the game swaps buffers when the VU1 thread finishes a frame, not on a tick: 7–20% of
the game's frames never reached the window, and with a saturated GS only 9.7–21 ticks per second were caught.
- **Presentation queue** (`PS2X_PRESENT_QUEUE`, default on): every buffer swap (FBP change in `DISPFB1/2`) is captured
  and the window shows the captured frames in order, one per loop (up to 3 queued). `PS2X_VSYNC=1` enables vsync.
- **Capture on the GS queue** (`PS2X_FLIP_CAPTURE`, default on): the thread that applies a display write latches in
  capture mode; the GS worker copies the pages the conversion reads after all earlier draws
  (`GSCpuBackend::SnapshotPresentation`), and a capture thread converts the copy (`PresentFromSnapshot`). Captures
  whose pages the runs do not write run at once (`PS2X_GS_HOIST_CAPTURES`), and the common case, a run drawing the end
  of the frame being captured, is taken when the run ends (`PS2X_GS_DEFER_CAPTURES`).
- Conversion of the displayed buffer per row, the half-field done in place, the two circuits merged in SIMD, only the
  displayed pages copied (7.75 → 3.45 ms per presentation, then 3.36 → 3.18 ms). Buffers are reused (an early
  version leaked ~25 MB/s). The window is created with `FLAG_WINDOW_ALWAYS_RUN`: when minimized, raylib otherwise
  blocks the window loop in `glfwWaitEvents`.
- Combat A/B: frames shown 34.5 → 40.2 with the queue; every finished frame now reaches the window.

### Where the time goes now

- **Combat** is limited by the VIF1/VU1 thread. In a profile of 12-13, before the PATH1 and draw-state changes, it
  was 96% busy (compiled VU1 blocks 52%, the rest of the VU1 18.5%, GS frontend 13.4%) while the GS lanes sat idle
  ~35% of the time. One program, `004aec70` (RenderWare sky2 transform without clipping,
  table `0x004ab540`/`0x004ab760`, registered by `FUN_00246be0`), takes 51% of the VU1 cycles
  (`tools/vu_program_costs.py`). On average the generated code spends 8.9 ns per VU1 cycle; the PS2 spends 3.4 ns.
  Inside the generated code (profile before the 12-07 FMAC work) the FMAC kernel is ~49%, operand normalization
  ~10%, trace prologue/epilogue ~5%.
- **The demon fight** (after the mid-level cutscene) is limited by the GS. In the combat replay with the 4-pixel path
  the six raster threads are 73% busy (76% before); of that, `triangleRowHot4` takes 38% (16.5 points are texel reads),
  sprites ~14%, the other triangles ~10% and triangle setup ~5%. Per draw state, the hot triangle state is half of the
  raster cycles at ~98 cycles per pixel, and CT32 bilinear sprites with blend 0x68 (`Cs·FIX + Cd`, the glow) another
  12%. Candidates: those sprites 4 pixels at a time; a decoded copy of each T4 texture per palette version.
- **Runtime fixes found during this work:** interrupts are no longer delivered while the running thread has
  `Status.EIE` off (`DI`/`EI`), and a DMAC cause raised with the channel disabled fires on `EnableDmac`
  (`EeScheduler.cpp`; without this the level hung after ~20 s with the VU1 thread); waking the interrupted thread from
  inside a handler is counted (`wakeupCount`) instead of being refused as `KE_ILLEGAL_THID`; the VU recorder's state is
  `thread_local` (VU0 and VU1 record at the same time); the recorder is flushed before `main` exits with `std::_Exit`.

## 8. The game's code in C

To understand the game before changing it, all 10,155 functions of the executable were decompiled with Ghidra 12.2 and
the Emotion Engine extension (`tools/ghidra_decompile_all.ps1` + `re/scripts/DecompileAll.java`, 4 processes in
parallel, 77 s; 2 functions failed and stay as disassembly). The output is game-derived and is **not** included.
- **Names** (`tools/decomp_names.py`): 2,274 functions named: 384 from the SDK and libc, 570 from the game's class
  registry (`StaticInit`/`Create`/`ctor`), 1,291 virtual methods read from the vtables (GCC 2.95 layout) and 29 by hand
  (`tools/decomp_manual_names.txt`). `tools/decomp_show.py` prints functions by address and
  `tools/decomp_anchors.py` summarizes strings per address range.
- **Classes:** 212 game classes, with the hierarchy from the calls to base constructors.
- **Modules by address range:** Climax's game code (1.4 MB, 5,683 functions), RenderWare Graphics 3.7 with `sky2`
  (438 KB), Bink, zlib/JPEG, libm, Sony libraries, RenderWare Audio, and a 257 KB range that uses VU0 microprograms
  (probably the physics).
- **Main loop:** `main` (`0x2464F8`) ends in `while (true) GameFrame()` (`0x244878`).
- **Full-screen effects** have classes of their own: `CBloomCfg`, `CMotionBlurCfg`, `CFMABorder`, `cBlackOutFSE`,
  `CDistortionTrigger`, `CZoneTransitionFX`.

## 9. Diagnostics

Runtime switches added by the patch (all off by default unless noted):

| Variable | What it does |
|---|---|
| `PS2X_WATCHDOG=1` | Every 5 s: EE threads, a live PC histogram, IOP threads (state, PC, wait) |
| `PS2X_WATCH_LIST=<hex>` | Walks a game linked list and checks the whole doubly linked list |
| `PS2X_WATCH_MEM=<hex>:<len>,@<hex>:<len>` | The watchdog dumps EE memory (`@` follows the pointer stored at the address) |
| `PS2X_WATCH_WORDS=<hex>:<n>` (+ `PS2X_WATCH_FROM=<s>`) | Approximate watchpoint: compares up to 8 words at every EE checkpoint and logs PC/RA when they change |
| `PS2X_COUNT_CALLS=<hex>,...` | Counts calls to game functions (up to 12) |
| `PS2X_DUMP_IOP=<file>` / `PS2X_DUMP_EE=<file>` (+ `PS2X_DUMP_EE_AT`) | Dumps IOP RAM (2 MiB) or EE RAM (32 MiB) |
| `PS2X_SIF_TRACE_CID=<cid>` | Every SIF command of a channel, both ways, with the packet words |
| `PS2X_GS_TRACE=<file>` | Records everything that reaches the GS plus VIF1/DMA sync markers, for `gsreplay` |
| `PS2X_VU1_DUMP=<dir>` (+ `_AFTER`, `_COUNT`) | Code, data memory and registers of the VU1 before and after each `MSCAL`/`MSCNT`, for `vu1replay` |
| `PS2X_VU1_RECORD=<file>` | Records VU1 block variants for `vu1gen.py` |
| `PS2X_VU1_MISS_LOG=<n>`, `PS2X_MPG_LOG=<n>`, `PS2X_VIF1_REG_LOG=<n>` | Block entries without a variant, microcode uploads, EE writes to VIF1 registers |
| `PS2X_SCHED_STATS=1` | Per 5 s: scheduler loops, events, `flips/s`, `eeflips/s`, `shown/s`, `present/s`, `gapmax`, `hitches`, VU1 coverage (`[vu1]` lines) |
| `PS2X_HOSTPROF=<s>` (+ `_DELAY`, `_LINES`, `_LINEDUMP`, `_RIPS`) | Sampling profiler of the host threads (link with `/DEBUG:FULL /OPT:REF /OPT:ICF` for names without changing the code layout) |
| `PS2X_IOP_PCPROF=<s>` | IOP PC profile, slices, instructions and imports per second |
| `PS2X_VIF_CHECK=1` | Runs every fast-path UNPACK through the generic loop too and reports differences |
| `PS2X_GS_NODRAW=1` | Drops primitives, to measure the EE side alone |
| `PS2X_PAD_SCRIPT=...` | Scripted pad input (see Controls) |

Game switches (PAL overrides, in the `runtime/` PR): `GR_AUDIO=1` (real audio path), `GR_BINK=0` (no Bink),
`GR_LANGSELECT=1` (language screen), `GR_PAD=0` (original `libpad`).

When a thread jumps to an address without code, the scheduler dumps the last 256 dispatches (thread, invocation depth,
PC, SP, RA). At the end of each handler invocation it warns if the interrupted thread's context changed.

The offline tools (`tools/` PR):
- `vu1replay`: re-runs `PS2X_VU1_DUMP` calls with the runtime's interpreter or compiled blocks, with hashes per call,
  `--check` against the game, `--mask-status`, `--explore`/`--explore-check`, `--packets`, `--call-times`.
- `gsreplay`: re-runs a `PS2X_GS_TRACE` with the runtime's GS: BMP frames, primitive lists (`--draws`), per-frame VRAM
  hashes (`--hash`), timing (`--time`, `--time-from`), lanes (`--threaded`), game-mode captures (`--flipcap`,
  `--caphash`); `gsreplay/check_exe.ps1` checks a build against every reference hash.
- A/B and log readers: `ab_gameplay.ps1`, `ab_windows.py`, `run_windows.py`, `fight_windows.py`, `gs_windows.py`,
  `prof_threads.py`, `prof_top.py`, `gsreplay/ab_stream.ps1`, `gsreplay/ab_replay.ps1`.

## 10. Open issues

- **Occasional hang at boot.** A few long runs in twenty hang early, while 80 short boots in a row
  (`tools/boot_loop.ps1`) never did. Logs of a hung and a normal run are identical up to IRX module 9 (the Bink I/O,
  loaded from the copy in EE memory); in the normal run the IOP sends a second `cid 4` message and module 10 loads, in
  the hung one that message never comes. Next step: catch one with `PS2X_WATCHDOG=1`.
- **More hangs in the latest A/Bs.** In the A/Bs of 12-12 and 12-13, 2 of 10 runs of the newer builds hung, against 0
  of 6 for the build before them. One hung at boot like the earlier boot hangs (~1,000 scheduler loops per second, no
  frame after the first 5 s). The other hung on the chapter loading screen with the EE idle (14.8 million scheduler
  loops per second), VBlank interrupts still arriving, the window presenting the same image and the VU1 running
  nothing. Too few to blame those changes, but one hang in ~10 runs would hit players too. The loading-screen one may
  be the same as the next-level hang below.
- **Next level.** Moving on from the first level hangs on the loading screen (reported, not investigated yet).
- **Audio.** The RenderWare Audio output (`0x32`) is answered by a null device; the cause in the emulated IOP is not
  found yet.
- **Triangles** still sample at the pixel centre (`x + 0.5`); sprites use the GS convention.
- **VU1 status flags** are not maintained by compiled blocks (`--status-dead`). Safe for this game's recorded programs;
  the runtime warns if a status read ever runs.
- **Coverage of later levels.** New microprogram combinations are covered by the content table, but code no recording
  or dump has seen runs in the interpreter until it is recorded (dump, explore from the already explored pairs, merge,
  regenerate).
