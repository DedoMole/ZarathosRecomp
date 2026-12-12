// Ghost Rider (PAL / Europe) - SLES-543.17 - game-specific runtime overrides.
// Applies only to SLES_543.17 (entry 0x0025B858); the NTSC-U build has its own module in
// ghostrider_overrides.cpp. Needs the PS2Recomp patches in patches/ps2recomp/ (SIF EE->IOP delivery,
// setRuntimeHeapTopReserve, setEeSifSendCmdFilter, Bink IOP module loader, libpad HLE).

#include "game_overrides.h"
#include "ps2_runtime.h"
#include "ps2_stubs.h"
#include "Stubs/SIF.h"

#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>

namespace grport
{
    // RenderWare Audio (RWA.IRX) EE<->IOP protocol, observed: EE sends SIF cid 0 packets of 0x30
    // bytes with [0x10]=command, [0x14]=EE thread id to wake, [0x24]=EE result pointer,
    // [0x28]=argument; the IOP answers on cid 1 with command+1 and the same layout, and the EE
    // reply callback (0x36D3C8) stores [0x28] into *[0x24] and calls WakeupThread([0x14]).
    //
    // Bring-up: command 0x32 (create the output/voice object, sent at 0x36C52C by the device-open
    // routine 0x36C3B0) is never answered by the emulated IOP audio stack yet. With audio disabled
    // we answer it ourselves with a NULL handle, which takes the routine's own failure path
    // ("device open failed") so the game continues without sound. Set GR_AUDIO=1 to keep the
    // real IOP path (for audio debugging).
    constexpr uint32_t kRwaCmdCreateOutput = 0x32u;

    // Once the output-open command is faked, the IOP audio stack is considered dead and every
    // further RWA command is answered locally ("null audio device"):
    //  * 7/8  (EE->IOP wave data upload, chunked): reply 0x0B with the last-chunk flag set, which
    //         clears the EE "transfer busy" flag (0x5B1198, polled at 0x361B00) and runs the
    //         completion callback stored at [0x14].
    //  * even commands 0x2A..0x46 (request/response family): reply command+1 with value 0, which
    //         stores 0 into *[0x24] and wakes thread [0x14] (callback 0x36D3C8).
    //  * anything else is swallowed and logged so new waits are easy to spot.
    inline bool g_rwaNullDevice = false;

    inline bool rwaAudioFilter(uint8_t *rdram, PS2Runtime *runtime, uint32_t commandId,
                               const uint8_t *packet, uint32_t size)
    {
        if (commandId != 0u || size < 0x30u)
            return false;
        uint32_t command = 0;
        std::memcpy(&command, packet + 0x10, 4);
        if (!g_rwaNullDevice && command != kRwaCmdCreateOutput)
            return false; // real IOP path until the output-open command
        g_rwaNullDevice = true;

        uint32_t replyCommand = 0u;
        if (command == 7u || command == 8u)
            replyCommand = 0x0Bu;
        else if (command >= 0x2Au && command <= 0x46u && (command & 1u) == 0u)
            replyCommand = command + 1u;

        static uint32_t s_logCount = 0;
        if (replyCommand == 0u)
        {
            if (s_logCount++ < 64u)
                std::cerr << "[GhostRider] null audio: swallowed RWA command 0x" << std::hex << command << std::dec << std::endl;
            return true;
        }

        uint8_t reply[0x30] = {};
        std::memcpy(reply, packet, sizeof(reply));
        const uint32_t header0 = 0x30u; // psize=0x30, no extra data
        const uint32_t replyCid = 1u;
        const uint32_t resultValue = 0u; // NULL handle / zero result
        const uint32_t lastChunk = 1u;
        std::memcpy(reply + 0x00, &header0, 4);
        std::memset(reply + 0x04, 0, 4);
        std::memcpy(reply + 0x08, &replyCid, 4);
        std::memcpy(reply + 0x10, &replyCommand, 4);
        if (replyCommand != 0x0Bu)
            std::memcpy(reply + 0x28, &resultValue, 4);
        std::memcpy(reply + 0x2C, &lastChunk, 4);
        const bool queued = ps2_stubs::dispatchSifCommand(rdram, runtime, replyCid, reply, sizeof(reply));
        if (s_logCount++ < 64u)
            std::cerr << "[GhostRider] null audio: RWA command 0x" << std::hex << command << " -> reply 0x"
                      << replyCommand << " (queued=" << queued << ")" << std::dec << std::endl;
        return true;
    }

    // Bink video (menu background loop DATA/MOVIES/FMV*.BIK, logos, cutscenes) does its file
    // I/O through RAD's own IOP module, embedded in the ELF at 0x5A4740 ("RAD_IOP_SIDE", 0x1C08
    // bytes). The Bink I/O init (0x291700) sceSifSetDma's it into IOP RAM and then calls
    // sceSifLoadModuleBuffer(iopAddress, argLen, args) (wrapper at 0x39F1D0). The game's own
    // _sceSifLoadModuleBuffer goes through the LOADFILE RPC, which the emulated IOP does not
    // serve, so the init failed, the "Bink I/O ready" counter (0x4AAFE0) went back to 0 and
    // every BinkOpen failed -> the menu background mesh was drawn untextured (gold shapes).
    // The runtime's buffer loader reads the image from EE memory, so hand it the EE copy.
    // Only the call made by the Bink I/O init is redirected; the boot-time module loads that
    // also use this wrapper keep running the original guest code.
    constexpr uint32_t kSceSifLoadModuleBufferWrapper = 0x0039F1D0u;
    constexpr uint32_t kRadIopImageEe = 0x005A4740u;
    constexpr uint32_t kBinkIoInitBegin = 0x00291700u;
    constexpr uint32_t kBinkIoInitEnd = 0x00291B00u;
    inline PS2Runtime::RecompiledFunction g_originalLoadModuleBuffer = nullptr;

    inline void loadModuleBufferFromEeCopy(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        const uint32_t ra = static_cast<uint32_t>(_mm_cvtsi128_si32(ctx->r[31]));
        const bool fromBinkInit = ra >= kBinkIoInitBegin && ra < kBinkIoInitEnd &&
                                  std::memcmp(rdram + kRadIopImageEe, "\x7f" "ELF", 4) == 0;
        if (!fromBinkInit)
        {
            if (g_originalLoadModuleBuffer)
                g_originalLoadModuleBuffer(rdram, ctx, runtime);
            return;
        }
        const uint32_t iopAddress = static_cast<uint32_t>(_mm_cvtsi128_si32(ctx->r[4]));
        // The RAD IOP module streams the .BIK files: SIF commands both ways on the channel
        // given as its argument, an IOP thread reading CD sectors, extra data copied back into
        // EE memory. It works since the IOP loader passes argc/argv and isceSifSendCmd delivers
        // its packets. GR_BINK=0 reports the load as failed instead (BinkOpen then fails fast
        // and the menu background stays black).
        const char *binkEnv = std::getenv("GR_BINK");
        if (binkEnv && binkEnv[0] == '0')
        {
            ctx->r[2] = _mm_cvtsi32_si128(-1);
            ctx->pc = ra;
            return;
        }
        ctx->r[4] = _mm_cvtsi32_si128(static_cast<int>(kRadIopImageEe));
        ps2_stubs::sceSifLoadModuleBuffer(rdram, ctx, runtime);
        std::cerr << "[GhostRiderPort] Bink IOP module (iop=0x" << std::hex << iopAddress
                  << ") loaded from EE copy 0x" << kRadIopImageEe << " -> " << std::dec
                  << _mm_cvtsi128_si32(ctx->r[2]) << std::endl;
        ctx->pc = ra; // return to the caller like the replaced guest function would
    }

    // libsif's internal _sceSifSendCmd(cid, mode, packet, packetSize, src, dest, size) is mapped by
    // the recompiler to the sceSifSendCmd HLE, whose arguments start one register earlier. The
    // game's isceSifSendCmd (guest code at 0x39CF38) calls it, so commands sent from interrupt
    // context were lost. Route it to the adapter that re-packs the arguments.
    constexpr uint32_t kSceSifSendCmdInternal = 0x0039CDC0u;

    inline void sifSendCmdInternal(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        ctx->pc = static_cast<uint32_t>(_mm_cvtsi128_si32(ctx->r[31]));
        ps2_stubs::sceSifSendCmdInternal(rdram, ctx, runtime);
    }

    // Language selection (PAL multi-language build), port decision: English fixed, no language
    // screen. The language index lives at 0x4A84EC (0 = English; the Strings.* files are loaded
    // for it by 0x25A6A8) and is set once at boot by the main init (0x2464F8) from the game's
    // sceScfGetLanguage (0x37B738): SCE code 1 (English) and anything outside 2..5 map to 0.
    // LanguageSelectScreen::Enter (0x21F040) asks the "language already chosen" getter (0x1B7530,
    // flag 0x3A67B0, initially 0): clear -> set it and show the flags; set -> the screen skips
    // itself and posts its "next" message, the path the frontend takes when it comes back to
    // this screen later in the same boot. Reporting "already chosen" from the start therefore
    // goes straight to the next screen with no strings reload. GR_LANGSELECT=1 keeps the screen.
    constexpr uint32_t kLanguageChosenGetter = 0x001B7530u;
    constexpr uint32_t kSceScfGetLanguage = 0x0037B738u;
    constexpr int32_t kSceLanguageEnglish = 1;

    inline void languageAlreadyChosen(uint8_t *, R5900Context *ctx, PS2Runtime *)
    {
        static bool s_logged = false;
        if (!s_logged)
        {
            s_logged = true;
            std::cerr << "[GhostRiderPort] language screen skipped (English)" << std::endl;
        }
        ctx->r[2] = _mm_cvtsi32_si128(1);
        ctx->pc = static_cast<uint32_t>(_mm_cvtsi128_si32(ctx->r[31]));
    }

    inline void scfGetLanguageEnglish(uint8_t *, R5900Context *ctx, PS2Runtime *)
    {
        ctx->r[2] = _mm_cvtsi32_si128(kSceLanguageEnglish);
        ctx->pc = static_cast<uint32_t>(_mm_cvtsi128_si32(ctx->r[31]));
    }

    // Controller. The game links SCE libpad 3.0.2 (0x3169E0-0x317708), which talks to PADMAN.IRX
    // over SIF RPC (servers 0x80000100/0x80000101) and reads the pad frames padman DMAs into EE
    // memory. The emulated IOP runs padman, but there is no SIO2 hardware behind it: the frames
    // keep the values scePadPortOpen wrote (state 5 "executing command", request busy), so the
    // pad manager (0x1C2690 setup, 0x1C27E0 per-frame check, 0x1C4040 read) never reads buttons.
    // The libpad entry points the game calls go to the runtime's scePad* HLE instead, which reads
    // the host gamepad/keyboard (PSPadBackend). The internal helpers (0x316B30/0x316B78/0x316C78/
    // 0x316F78) are only reached from these. GR_PAD=0 keeps the original guest libpad.
    struct LibpadEntry
    {
        uint32_t address;
        const char *handler;
    };
    constexpr LibpadEntry kLibpadEntries[] = {
        {0x003169E0u, "scePadInit"},
        {0x00316D90u, "scePadPortOpen"},
        {0x003170D0u, "scePadRead"},
        {0x00317148u, "scePadGetState"},
        {0x003171C8u, "scePadSetReqState"},
        {0x00317280u, "scePadGetReqState"},
        {0x003172E8u, "scePadInfoMode"},
        {0x00317420u, "scePadSetMainMode"},
        {0x003174D8u, "scePadSetActDirect"},
        {0x003175A0u, "scePadSetActAlign"},
        {0x00317698u, "scePadGetModVersion"},
    };

    // The game keeps its own newlib sbrk/malloc as guest code: sbrk grows from _end (0x6050E4)
    // up to EndOfHeap(). The runtime's internal guest heap (SIF packets, IOP host buffers) used to
    // start at the same address after SetupHeap(_end, -1), corrupting the game's first `new`
    // allocations (e.g. the loader queue sentinel stored at 0x5D4038 -> infinite list walk at
    // 0x269DD8). Keep runtime allocations in the top 1 MiB of the heap range instead.
    inline void applyGhostRiderOverrides(PS2Runtime &runtime)
    {
        ps2_game_overrides::setRuntimeHeapTopReserve(0x00100000u);
        g_originalLoadModuleBuffer = runtime.lookupFunction(kSceSifLoadModuleBufferWrapper);
        if (!runtime.replaceFunction(kSceSifLoadModuleBufferWrapper, &loadModuleBufferFromEeCopy))
            std::cerr << "[GhostRiderPort] could not hook sceSifLoadModuleBuffer" << std::endl;
        if (!runtime.replaceFunction(kSceSifSendCmdInternal, &sifSendCmdInternal))
            std::cerr << "[GhostRiderPort] could not hook _sceSifSendCmd" << std::endl;
        const char *padEnv = std::getenv("GR_PAD");
        if (!padEnv || padEnv[0] != '0')
        {
            for (const LibpadEntry &entry : kLibpadEntries)
            {
                if (!ps2_game_overrides::bindAddressHandler(runtime, entry.address, entry.handler))
                    std::cerr << "[GhostRiderPort] could not bind libpad " << entry.handler << std::endl;
            }
        }
        const char *langSelect = std::getenv("GR_LANGSELECT");
        if (!langSelect || langSelect[0] != '1')
        {
            if (!runtime.replaceFunction(kSceScfGetLanguage, &scfGetLanguageEnglish) ||
                !runtime.replaceFunction(kLanguageChosenGetter, &languageAlreadyChosen))
                std::cerr << "[GhostRiderPort] could not hook the language selection" << std::endl;
        }
        const char *audio = std::getenv("GR_AUDIO");
        if (!audio || audio[0] != '1')
        {
            ps2_game_overrides::setEeSifSendCmdFilter(&rwaAudioFilter);
            // With the null audio device, RWA.IRX's lowest-priority stream thread (prio 0x7E,
            // loop at IOP 0x2D570) only spins on a free semaphore and burned ~50% of the host
            // time interpreting it. Run priority >= 0x7E IOP threads at 1/16 speed.
            if (!std::getenv("PS2X_IOP_LOWPRIO_THROTTLE"))
                _putenv_s("PS2X_IOP_LOWPRIO_THROTTLE", "126");
        }
    }
}

PS2_REGISTER_GAME_OVERRIDE("Ghost Rider (SLES-54317): heap reserve + audio bring-up",
                           "SLES_543.17", 0x0025B858u, 0u, &grport::applyGhostRiderOverrides)
