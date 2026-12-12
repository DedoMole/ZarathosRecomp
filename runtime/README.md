# Runtime (`runtime/`)

Esta pasta receberá o código C/C++ da camada de runtime e stubs HLE específicos do *Ghost Rider* (PS2) que se integram ao runtime base do `PS2Recomp` (Fase 4 em diante).

## PAL version (`SLES-543.17`)

`src/ghostrider_overrides_sles54317.cpp` is the override module for the European release. It registers for
`SLES_543.17` (entry `0x0025B858`) and does not affect NTSC-U: only the module whose ELF matches is applied.

Prerequisite: PS2Recomp with the patches in `patches/ps2recomp/`. The module uses:
- the EE→IOP SIF command delivery;
- `setRuntimeHeapTopReserve` and `setEeSifSendCmdFilter`;
- `bindAddressHandler`;
- the `libpad` HLE.

To build:

```powershell
# 1. PS2Recomp with the patches (see patches/ps2recomp/README.md), built in Release
# 2. The ELF from your PAL copy in game/SLES_543.17
.\tools\PS2Recomp\b\ps2xRecomp\Release\ps2_recomp.exe re\ghostrider_pal.toml
cmake -S . -B build -DGHOSTCOMP_DEFAULT_ELF=game/SLES_543.17
cmake --build build --config Release --parallel
```

`re/ghostrider_pal.toml` and `re/ghostrider_pal_functions.csv` are the configuration and the function map of the PAL
version:
- function boundaries from Ghidra;
- functions found by scanning the gaps, then created in Ghidra itself;
- 3,702 entry points referenced by data (vtables, callbacks);
- SDK names from `ps2_analyzer`.

What the module does:

| Override | Address (PAL) | Why |
|---|---|---|
| 1 MiB reserved at the top of the heap for the runtime | — | The runtime's internal heap started at the game's `_end` (`0x6050E4`) and corrupted the first allocations. The loader queue's sentinel (`0x5D4038`) was overwritten, which gave an infinite loop at `0x269DD8` |
| "Null audio device" (`sceSifSendCmd` filter) | RWA protocol, cid 0 | Command `0x32` (create the audio output) is never answered by the emulated IOP's audio stack. From it on, RWA commands are answered on the EE: 7/8 → `0x0B` (clears the transfer flag `0x5B1198`); the even family `0x2A`–`0x46` → cmd+1 with value 0. `GR_AUDIO=1` keeps the real path |
| Loader of the Bink IOP module | wrapper `0x39F1D0`, init `0x291700` | Bink loads its own IRX (`RAD_IOP_SIDE`, embedded in the ELF at `0x5A4740`) with `sceSifLoadModuleBuffer`. The emulated IOP does not serve the game's LOADFILE path, so the override hands it the copy that is in EE memory. `GR_BINK=0` turns the videos off |
| `_sceSifSendCmd` → the runtime's internal version | `0x39CDC0` | Packets sent by `isceSifSendCmd` were dropped |
| `libpad` HLE | `0x3169E0`…`0x317698` | Binds the game's `libpad` entry points to the runtime's pad HLE (keyboard + gamepad). `GR_PAD=0` turns it off |
| Skip the language screen (English) | `0x37B738`, `0x1B7530` | `sceScfGetLanguage` returns English and "language already chosen" returns 1. `GR_LANGSELECT=1` shows the screen |
| `PS2X_IOP_LOWPRIO_THROTTLE=126` | IOP | With null audio, `RWA.IRX`'s streaming thread (priority 0x7E) only spins on a free semaphore; it now runs at 1/16 |

Details and the full write-up are in `context/04-pal-sles54317-notes.md`.
