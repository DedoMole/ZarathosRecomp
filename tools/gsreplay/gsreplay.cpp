// gsreplay - offline replayer for GS command traces recorded by the runtime with
// PS2X_GS_TRACE=<file>. Links the runtime's own GS frontend + CPU backend, so a fix in
// those files can be checked in seconds instead of re-running the game.
//
// usage: gsreplay <trace> <outdir> [options]
//   --every N          write every Nth presented frame as BMP (default 0 = off)
//   --frames A-B       write frames A..B (inclusive) as BMP
//   --draws F          log every primitive/transfer drawn during frame F to draws_F.txt
//   --gif F            log every GIF packet header during frame F to gif_F.txt
//   --tex F tbp tbw psm w h   after frame F, decode a VRAM region to tex_F_<tbp>.bmp
//   --stop F           stop after frame F
//   --time-from F      with --time: only count frames >= F (e.g. gameplay after the menus)
//   --prof-from F      with PS2X_HOSTPROF=<s>: start the sampling profiler at frame F
//   --hash FILE        write a 64-bit hash of the whole VRAM after every presented frame
//                      (bit-exact regression check of rasterizer changes)
//   --time             print GS processing time (the trace is read in 64 MiB windows, outside the timed part)
//   --threaded         rasterize on a worker thread (GSThreadedBackend), like the runtime
//   --flipcap          (with --threaded) present like the game since 2026-12-04: each 'P' records the
//                      flip in the GS command queue (no wait for the worker) and a consumer thread
//                      converts the copies the worker makes (ps2_runtime.cpp's capture thread)
//   --nolatch          (with --threaded) skip the presentation entirely: the GS alone, streaming
//   --caphash FILE     with --flipcap: one line per captured frame (index, display FBP, hash of
//                      the converted pixels), to check that a change keeps every capture identical
//   With --flipcap or --nolatch and --time-from F, the wall time from frame F to the end (the GS
//   worker and the consumer drained) is printed: the GS throughput with and without captures.
#include "runtime/gs/gs_frontend.h"
#include "runtime/gs/gs_cpu_backend.h"
#include "runtime/gs/gs_threaded_backend.h"
#include "runtime/ps2_memory.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>
#include <thread>
#include <vector>

// gs_threaded_backend.cpp: flip capture
void grportGsSetAsyncPresent(int mode);
void grportGsFlushPendingCapture(int minAgeMs);
bool grportGsTakeCapturedFrame(PresentationFrame &out, uint32_t &rowBytes, int timeoutMs);
uint64_t grportGsCapturedFlipsDropped();

namespace
{
    FILE *g_drawLog = nullptr;
    FILE *g_gifLog = nullptr;
    uint32_t g_drawCount = 0;

    const char *primName(uint32_t t)
    {
        static const char *names[] = {"POINT", "LINE", "LSTRIP", "TRI", "TSTRIP", "TFAN", "SPRITE", "INV"};
        return names[t & 7u];
    }

    class LoggingBackend final : public GSRasterBackend
    {
    public:
        LoggingBackend() : m_inner(std::make_unique<GSCpuBackend>()) {}

        void Initialize(uint8_t *vram, uint32_t vramSize) override { m_inner->Initialize(vram, vramSize); }
        void Reset() override { m_inner->Reset(); }

        void Submit(const GSPrimitiveBatch &batch) override
        {
            if (g_drawLog)
            {
                const GSDrawState &s = batch.state;
                const GSContext &c = s.context;
                std::fprintf(g_drawLog,
                             "#%u %s ctx=%u tme=%u abe=%u fst=%u iip=%u fge=%u | fbp=%u fbw=%u fpsm=%02x msk=%08x zbp=%u zpsm=%02x zmsk=%u | "
                             "tex tbp=%u tbw=%u psm=%02x tw=%u th=%u tcc=%u tfx=%u cbp=%u cpsm=%02x csm=%u csa=%u cld=%u | clamp=%llx tex1=%llx | "
                             "alpha=%llx test=%llx | sc=(%u,%u)-(%u,%u) of=(%u,%u)\n",
                             g_drawCount++, primName(static_cast<uint32_t>(s.prim.type)), s.prim.ctxt, s.prim.tme, s.prim.abe, s.prim.fst, s.prim.iip, s.prim.fge,
                             c.frame.fbp, c.frame.fbw, c.frame.psm, c.frame.fbmsk, c.zbuf.zbp, c.zbuf.psm, c.zbuf.zmask,
                             c.tex0.tbp0, c.tex0.tbw, c.tex0.psm, c.tex0.tw, c.tex0.th, c.tex0.tcc, c.tex0.tfx, c.tex0.cbp, c.tex0.cpsm, c.tex0.csm, c.tex0.csa, c.tex0.cld,
                             static_cast<unsigned long long>(c.clamp), static_cast<unsigned long long>(c.tex1),
                             static_cast<unsigned long long>(c.alpha), static_cast<unsigned long long>(c.test),
                             c.scissor.x0, c.scissor.y0, c.scissor.x1, c.scissor.y1, c.xyoffset.ofx >> 4, c.xyoffset.ofy >> 4);
                for (uint32_t i = 0; i < batch.vertexCount; ++i)
                {
                    const GSVertex &v = batch.vertices[i];
                    std::fprintf(g_drawLog, "    v%u xy=(%.2f,%.2f) z=%.0f rgba=(%u,%u,%u,%u) uv=(%.2f,%.2f) stq=(%g,%g,%g) f=%u\n",
                                 i, v.x - (c.xyoffset.ofx >> 4), v.y - (c.xyoffset.ofy >> 4), v.z, v.r, v.g, v.b, v.a,
                                 v.u / 16.0, v.v / 16.0, v.s, v.t, v.q, v.fog);
                }
            }
            m_inner->Submit(batch);
        }

        void LoadClut(const GSTex0Reg &tex0, const GSTexClutReg &texclut) override { m_inner->LoadClut(tex0, texclut); }

        void BeginTransfer(const GSTransferCommand &command) override
        {
            if (g_drawLog)
            {
                const auto &b = command.bitbltbuf;
                std::fprintf(g_drawLog, "XFER dir=%u src(bp=%u bw=%u psm=%02x %u,%u) dst(bp=%u bw=%u psm=%02x %u,%u) size=%ux%u\n",
                             command.direction, b.sbp, b.sbw, b.spsm, command.trxpos.ssax, command.trxpos.ssay,
                             b.dbp, b.dbw, b.dpsm, command.trxpos.dsax, command.trxpos.dsay,
                             command.trxreg.rrw, command.trxreg.rrh);
            }
            m_inner->BeginTransfer(command);
        }

        void UploadImage(const uint8_t *data, uint32_t sizeBytes) override
        {
            if (g_drawLog)
                std::fprintf(g_drawLog, "  IMAGE %u bytes\n", sizeBytes);
            m_inner->UploadImage(data, sizeBytes);
        }

        void Flush() override { m_inner->Flush(); }
        void TextureFlush() override
        {
            if (g_drawLog)
                std::fprintf(g_drawLog, "TEXFLUSH\n");
            m_inner->TextureFlush();
        }
        void Sync(GSSyncReason reason) override { m_inner->Sync(reason); }
        PresentationFrame Present(const GSPresentationRequest &request) override { return m_inner->Present(request); }
        bool ClearFramebuffer(const GSContext &context, uint32_t rgba) override { return m_inner->ClearFramebuffer(context, rgba); }
        uint32_t ConsumeLocalToHostBytes(uint8_t *dst, uint32_t maxBytes) override { return m_inner->ConsumeLocalToHostBytes(dst, maxBytes); }
        uint32_t ReadVram(uint32_t psm, uint32_t base, uint32_t bw, uint32_t x, uint32_t y) const override { return m_inner->ReadVram(psm, base, bw, x, y); }
        void WriteVram(uint32_t psm, uint32_t base, uint32_t bw, uint32_t x, uint32_t y, uint32_t value) override { m_inner->WriteVram(psm, base, bw, x, y, value); }
        void SnapshotVram(std::vector<uint8_t> &out) const override { m_inner->SnapshotVram(out); }
        GSTransferSnapshot GetTransferSnapshot() const override { return m_inner->GetTransferSnapshot(); }

    private:
        std::unique_ptr<GSCpuBackend> m_inner;
    };

    bool writeBmp(const std::string &path, const uint8_t *rgba, uint32_t width, uint32_t height)
    {
        FILE *f = std::fopen(path.c_str(), "wb");
        if (!f)
            return false;
        const uint32_t rowBytes = width * 4u;
        const uint32_t imageBytes = rowBytes * height;
        uint8_t header[54] = {};
        header[0] = 'B';
        header[1] = 'M';
        const uint32_t fileSize = 54u + imageBytes;
        std::memcpy(header + 2, &fileSize, 4);
        const uint32_t dataOffset = 54u;
        std::memcpy(header + 10, &dataOffset, 4);
        const uint32_t infoSize = 40u;
        std::memcpy(header + 14, &infoSize, 4);
        const int32_t w = static_cast<int32_t>(width);
        const int32_t h = -static_cast<int32_t>(height);
        std::memcpy(header + 18, &w, 4);
        std::memcpy(header + 22, &h, 4);
        const uint16_t planes = 1, bpp = 32;
        std::memcpy(header + 26, &planes, 2);
        std::memcpy(header + 28, &bpp, 2);
        std::memcpy(header + 34, &imageBytes, 4);
        std::fwrite(header, 1, sizeof(header), f);
        std::vector<uint8_t> row(rowBytes);
        for (uint32_t y = 0; y < height; ++y)
        {
            const uint8_t *src = rgba + static_cast<size_t>(y) * rowBytes;
            for (uint32_t x = 0; x < width; ++x)
            {
                row[x * 4 + 0] = src[x * 4 + 2];
                row[x * 4 + 1] = src[x * 4 + 1];
                row[x * 4 + 2] = src[x * 4 + 0];
                row[x * 4 + 3] = 255;
            }
            std::fwrite(row.data(), 1, rowBytes, f);
        }
        std::fclose(f);
        return true;
    }

    void logGifPacket(const uint8_t *data, uint32_t size, char kind)
    {
        if (!g_gifLog)
            return;
        std::fprintf(g_gifLog, "%c packet %u bytes\n", kind, size);
        uint32_t offset = 0;
        int guard = 0;
        while (offset + 16 <= size && guard++ < 4096)
        {
            uint64_t lo, hi;
            std::memcpy(&lo, data + offset, 8);
            std::memcpy(&hi, data + offset + 8, 8);
            const uint32_t nloop = static_cast<uint32_t>(lo & 0x7FFF);
            const uint32_t eop = static_cast<uint32_t>((lo >> 15) & 1);
            const uint32_t pre = static_cast<uint32_t>((lo >> 46) & 1);
            const uint32_t prim = static_cast<uint32_t>((lo >> 47) & 0x7FF);
            const uint32_t flg = static_cast<uint32_t>((lo >> 58) & 3);
            uint32_t nreg = static_cast<uint32_t>((lo >> 60) & 0xF);
            if (nreg == 0)
                nreg = 16;
            std::fprintf(g_gifLog, "  @%u tag nloop=%u eop=%u pre=%u prim=%03x flg=%u nreg=%u regs=%016llx\n",
                         offset, nloop, eop, pre, prim, flg, nreg, static_cast<unsigned long long>(hi));
            offset += 16;
            if (flg == 0)
                offset += nloop * nreg * 16;
            else if (flg == 1)
                offset += ((nloop * nreg + 1) & ~1u) * 8;
            else
                offset += nloop * 16;
        }
        if (offset != size)
            std::fprintf(g_gifLog, "  !! parse ended at %u of %u\n", offset, size);
    }
}

void grportStartHostProfiler();

// ps2_runtime.cpp wakes the window's presentation capture thread here; the replay has no window.
void grportHostNoteDisplayWrite() {}

int main(int argc, char **argv)
{
    // PS2X_HOSTPROF=<s>; with --prof-from F the sampler starts when frame F is reached.
    uint32_t profFrom = UINT32_MAX;
    for (int i = 3; i + 1 < argc; ++i)
        if (std::string(argv[i]) == "--prof-from")
            profFrom = std::strtoul(argv[i + 1], nullptr, 0);
    if (profFrom == UINT32_MAX)
        grportStartHostProfiler();
    if (argc < 3)
    {
        std::fprintf(stderr, "usage: gsreplay <trace> <outdir> [--every N] [--frames A-B] [--draws F] [--gif F] [--tex F tbp tbw psm w h] [--stop F]\n");
        return 1;
    }
    const std::string tracePath = argv[1];
    const std::string outDir = argv[2];
    uint32_t timeFrom = 0;
    uint32_t every = 0, frameA = UINT32_MAX, frameB = 0, drawsFrame = UINT32_MAX, gifFrame = UINT32_MAX, stopFrame = UINT32_MAX;
    struct TexDump
    {
        uint32_t frame, tbp, tbw, psm, w, h;
    };
    std::vector<TexDump> texDumps;
    std::string hashPath;
    std::string capHashPath;
    bool timing = false;
    bool threaded = false;
    bool flipCapture = false;
    bool noLatch = false;
    for (int i = 3; i < argc; ++i)
    {
        const std::string a = argv[i];
        if (a == "--flipcap")
            flipCapture = true;
        else if (a == "--nolatch")
            noLatch = true;
        else if (a == "--caphash" && i + 1 < argc)
            capHashPath = argv[++i];
        else if (a == "--every" && i + 1 < argc)
            every = std::strtoul(argv[++i], nullptr, 0);
        else if (a == "--frames" && i + 1 < argc)
        {
            const char *spec = argv[++i];
            frameA = std::strtoul(spec, nullptr, 0);
            const char *dash = std::strchr(spec, '-');
            frameB = dash ? std::strtoul(dash + 1, nullptr, 0) : frameA;
        }
        else if (a == "--draws" && i + 1 < argc)
            drawsFrame = std::strtoul(argv[++i], nullptr, 0);
        else if (a == "--gif" && i + 1 < argc)
            gifFrame = std::strtoul(argv[++i], nullptr, 0);
        else if (a == "--hash" && i + 1 < argc)
            hashPath = argv[++i];
        else if (a == "--time")
            timing = true;
        else if (a == "--threaded")
            threaded = true;
        else if (a == "--stop" && i + 1 < argc)
            stopFrame = std::strtoul(argv[++i], nullptr, 0);
        else if (a == "--time-from" && i + 1 < argc)
            timeFrom = std::strtoul(argv[++i], nullptr, 0);
        else if (a == "--prof-from" && i + 1 < argc)
            ++i; // handled above
        else if (a == "--tex" && i + 6 < argc)
        {
            TexDump t{};
            t.frame = std::strtoul(argv[++i], nullptr, 0);
            t.tbp = std::strtoul(argv[++i], nullptr, 0);
            t.tbw = std::strtoul(argv[++i], nullptr, 0);
            t.psm = std::strtoul(argv[++i], nullptr, 0);
            t.w = std::strtoul(argv[++i], nullptr, 0);
            t.h = std::strtoul(argv[++i], nullptr, 0);
            texDumps.push_back(t);
        }
    }

    FILE *trace = std::fopen(tracePath.c_str(), "rb");
    if (!trace)
    {
        std::fprintf(stderr, "cannot open %s\n", tracePath.c_str());
        return 1;
    }
    // The trace is read through a window (gameplay traces reach several GiB, more than this
    // machine can hold): ensure(n) makes n bytes available at `pos`, moving the unread tail to the
    // front and refilling in large reads. A record's bytes stay valid until the next ensure().
    struct TraceReader
    {
        FILE *file = nullptr;
        std::vector<uint8_t> buf = std::vector<uint8_t>(64u << 20u);
        size_t pos = 0;
        size_t end = 0;
        bool eof = false;
        bool ensure(size_t n)
        {
            if (end - pos >= n)
                return true;
            if (pos != 0)
            {
                std::memmove(buf.data(), buf.data() + pos, end - pos);
                end -= pos;
                pos = 0;
            }
            if (buf.size() < n)
                buf.resize(std::max(n, buf.size() * 2u));
            while (end < n && !eof)
            {
                const size_t got = std::fread(buf.data() + end, 1, buf.size() - end, file);
                if (got == 0)
                    eof = true;
                end += got;
            }
            return end - pos >= n;
        }
    } reader;
    reader.file = trace;
    if (!reader.ensure(8) || std::memcmp(reader.buf.data(), "GSTRACE1", 8) != 0)
    {
        std::fprintf(stderr, "bad trace magic\n");
        return 1;
    }
    reader.pos = 8;
    FILE *hashFile = hashPath.empty() ? nullptr : std::fopen(hashPath.c_str(), "w");
    using Clock = std::chrono::steady_clock;
    Clock::duration gsTime{};
    Clock::duration presentTime{};
    Clock::duration drainTime{}; // waiting for the GS worker to finish a frame (threaded backend)

    static GSRegisters privRegs{};
    std::vector<uint8_t> vram(4u * 1024u * 1024u, 0u);
    GS gs;
    if (threaded)
        gs.setRasterBackend(std::make_unique<GSThreadedBackend>(std::make_unique<GSCpuBackend>())); // lanes need the CPU backend directly
    else
        gs.setRasterBackend(std::make_unique<LoggingBackend>());
    gs.init(vram.data(), static_cast<uint32_t>(vram.size()), &privRegs);

    // --flipcap / --nolatch: no wait for the worker at 'P'; the consumer below stands in for
    // ps2_runtime.cpp's capture thread (minus the window).
    const bool streaming = threaded && (flipCapture || noLatch);
    std::atomic<bool> capStop{false};
    std::atomic<uint64_t> capFrames{0};
    // --caphash: the replay waits at each flip until the consumer has every copy, so none is
    // dropped and two runs hash the same frames (no timing then). Flips counted as the backend
    // counts them: a frame-buffer change of either display circuit.
    uint64_t capFlips = 0;
    uint32_t capFbp[2] = {~0u, ~0u};
    FILE *capHashFile = capHashPath.empty() ? nullptr : std::fopen(capHashPath.c_str(), "w");
    std::thread capThread;
    if (threaded && flipCapture && !noLatch)
    {
        capThread = std::thread([&]()
                                {
            PresentationFrame captured;
            for (;;)
            {
                uint32_t rowBytes = 0;
                if (grportGsTakeCapturedFrame(captured, rowBytes, 2))
                {
                    if (capHashFile)
                    {
                        uint64_t hv = 1469598103934665603ull;
                        if (captured)
                            for (uint32_t y = 0; y < captured.height; ++y)
                            {
                                const size_t rowStart = static_cast<size_t>(y) * rowBytes;
                                if (rowStart + static_cast<size_t>(captured.width) * 4u > captured.pixels.size())
                                    break;
                                const uint8_t *row = captured.pixels.data() + rowStart;
                                for (uint32_t x = 0; x < captured.width; ++x)
                                {
                                    uint32_t px;
                                    std::memcpy(&px, row + x * 4u, 4u);
                                    hv = (hv ^ px) * 1099511628211ull;
                                    hv ^= hv >> 29;
                                }
                            }
                        std::fprintf(capHashFile, "%llu %u %ux%u %016llx\n", static_cast<unsigned long long>(capFrames.load()),
                                     captured.displayFbp, captured.width, captured.height, static_cast<unsigned long long>(hv));
                    }
                    capFrames.fetch_add(1u, std::memory_order_release);
                    continue;
                }
                if (capStop.load(std::memory_order_acquire))
                    break;
            } });
    }
    Clock::time_point streamStart = Clock::now();

    uint32_t frame = 0; // index of the frame currently being built; 'P' finishes it
    uint64_t counts[256] = {};
    auto openFrameLogs = [&]()
    {
        if (frame == drawsFrame && !g_drawLog)
        {
            g_drawLog = std::fopen((outDir + "/draws_" + std::to_string(frame) + ".txt").c_str(), "w");
            g_drawCount = 0;
        }
        if (frame == gifFrame && !g_gifLog)
            g_gifLog = std::fopen((outDir + "/gif_" + std::to_string(frame) + ".txt").c_str(), "w");
    };
    openFrameLogs();

    for (;;)
    {
        if (!reader.ensure(5))
            break;
        const int kind = reader.buf[reader.pos];
        uint32_t bytes = 0;
        std::memcpy(&bytes, reader.buf.data() + reader.pos + 1, 4);
        if (!reader.ensure(5u + static_cast<size_t>(bytes)))
            break;
        const uint8_t *p = reader.buf.data() + reader.pos + 5;
        reader.pos += 5u + static_cast<size_t>(bytes);
        ++counts[kind & 0xFF];
        const auto recordStart = Clock::now();
        switch (kind)
        {
        case 'G':
            logGifPacket(p, bytes, 'G');
            gs.processGIFPacket(p, bytes);
            break;
        case 'N':
            logGifPacket(p, bytes, 'N');
            gs.processNativePackedGIFPacket(p, bytes);
            break;
        case 'U':
        {
            uint64_t h[4];
            std::memcpy(h, p, sizeof(h));
            if (g_gifLog)
                std::fprintf(g_gifLog, "U upload %u bytes\n", bytes - 32u);
            gs.uploadImageNative(h[0], h[1], h[2], h[3], p + 32, bytes - 32u);
            break;
        }
        case 'R':
        {
            uint64_t h[2];
            std::memcpy(h, p, sizeof(h));
            if (g_drawLog)
                std::fprintf(g_drawLog, "REG %02llx = %016llx\n", static_cast<unsigned long long>(h[0]), static_cast<unsigned long long>(h[1]));
            gs.writeRegister(static_cast<uint8_t>(h[0]), h[1]);
            break;
        }
        case 'C':
        {
            uint32_t h[2];
            std::memcpy(h, p, sizeof(h));
            if (g_drawLog)
                std::fprintf(g_drawLog, "CLEAR ctx=%u rgba=%08x\n", h[0], h[1]);
            gs.clearFramebufferContext(h[0], h[1]);
            break;
        }
        case 'A':
        {
            uint32_t rgba;
            std::memcpy(&rgba, p, 4);
            gs.clearActiveFramebuffer(rgba);
            break;
        }
        case 'V':
        {
            uint32_t h[6];
            std::memcpy(h, p, sizeof(h));
            gs.WriteVram(h[0], h[1], h[2], h[3], h[4], h[5]);
            break;
        }
        case 'X':
            gs.reset();
            break;
        case 'M':
        {
            uint32_t h[3];
            std::memcpy(h, p, sizeof(h));
            static const char *names[] = {"?", "MSKPATH3", "FLUSH", "GIF-DMA", "P3-RELEASE", "MSCAL", "DIRECT", "VIF1-DMA"};
            const char *name = h[0] < 8 ? names[h[0]] : "?";
            if (g_gifLog)
                std::fprintf(g_gifLog, "M %s %08x %u\n", name, h[1], h[2]);
            if (g_drawLog)
                std::fprintf(g_drawLog, "M %s %08x %u\n", name, h[1], h[2]);
            break;
        }
        case 'P':
        {
            uint64_t h[8];
            std::memcpy(h, p, sizeof(h));
            privRegs.pmode = h[0];
            privRegs.smode2 = h[1];
            privRegs.dispfb1 = h[2];
            privRegs.display1 = h[3];
            privRegs.dispfb2 = h[4];
            privRegs.display2 = h[5];
            privRegs.bgcolor = h[6];
            privRegs.vsyncTick.store(h[7]);
            if (timing && !streaming)
            {
                const auto drainStart = Clock::now();
                (void)gs.ReadVram(0u, 0u, 1u, 0u, 0u); // waits for a threaded backend to catch up
                if (frame >= timeFrom)
                    drainTime += Clock::now() - drainStart;
            }
            const auto latchStart = Clock::now();
            if (!streaming)
            {
                gs.latchHostPresentationFrame();
            }
            else if (flipCapture && !noLatch)
            {
                // ps2_runtime.cpp grportHostNoteDisplayWrite with flip capture
                grportGsSetAsyncPresent(1);
                gs.latchHostPresentationFrame();
                grportGsSetAsyncPresent(0);
                const uint32_t fbp1 = static_cast<uint32_t>(privRegs.dispfb1 & 0x1FFu);
                const uint32_t fbp2 = static_cast<uint32_t>(privRegs.dispfb2 & 0x1FFu);
                if (fbp1 != capFbp[0] || fbp2 != capFbp[1])
                {
                    capFbp[0] = fbp1;
                    capFbp[1] = fbp2;
                    ++capFlips;
                    if (capHashFile)
                    {
                        // queued now (same place in the stream: before the next command), then
                        // wait for the consumer
                        grportGsFlushPendingCapture(0);
                        while (capFrames.load(std::memory_order_acquire) + grportGsCapturedFlipsDropped() < capFlips)
                            std::this_thread::sleep_for(std::chrono::microseconds(200));
                    }
                }
            }
            if (frame >= timeFrom)
                presentTime += Clock::now() - latchStart;
            if (hashFile)
            {
                (void)gs.ReadVram(0u, 0u, 1u, 0u, 0u); // waits for a threaded backend to catch up
                uint64_t hv = 1469598103934665603ull;
                for (size_t k = 0; k + 8 <= vram.size(); k += 8)
                {
                    uint64_t word;
                    std::memcpy(&word, vram.data() + k, 8);
                    hv = (hv ^ word) * 1099511628211ull;
                    hv ^= hv >> 29;
                }
                std::fprintf(hashFile, "%u %016llx\n", frame, static_cast<unsigned long long>(hv));
            }
            if (timing && (frame % 100u) == 0u)
                std::printf("frame %u gs=%.3f s\n", frame, std::chrono::duration<double>(gsTime).count());
            if (frame + 1u == profFrom)
                grportStartHostProfiler();
            const bool want = (every != 0u && (frame % every) == 0u) || (frame >= frameA && frame <= frameB);
            if (want)
            {
                std::vector<uint8_t> pixels;
                uint32_t w = 0, hgt = 0, dfbp = 0, sfbp = 0;
                if (gs.copyLatchedHostPresentationFrame(pixels, w, hgt, &dfbp, &sfbp))
                {
                    char name[64];
                    std::snprintf(name, sizeof(name), "/frame_%05u.bmp", frame);
                    writeBmp(outDir + name, pixels.data(), w, hgt);
                    std::printf("frame %u %ux%u dispfb=%u src=%u\n", frame, w, hgt, dfbp, sfbp);
                }
            }
            for (const TexDump &t : texDumps)
            {
                if (t.frame != frame)
                    continue;
                std::vector<uint8_t> rgba(static_cast<size_t>(t.w) * t.h * 4u);
                for (uint32_t y = 0; y < t.h; ++y)
                    for (uint32_t x = 0; x < t.w; ++x)
                    {
                        uint32_t v = gs.ReadVram(t.psm, t.tbp, t.tbw, x, y);
                        if (t.psm == 0x13 || t.psm == 0x14 || t.psm == 0x1B || t.psm == 0x24 || t.psm == 0x2C)
                        {
                            const uint32_t g = (t.psm == 0x13 || t.psm == 0x1B) ? (v & 0xFF) : ((v & 0xF) * 17);
                            v = g | (g << 8) | (g << 16) | 0xFF000000u;
                        }
                        else if (t.psm == 0x02 || t.psm == 0x0A)
                        {
                            v = ((v & 0x1F) << 3) | (((v >> 5) & 0x1F) << 11) | (((v >> 10) & 0x1F) << 19);
                        }
                        std::memcpy(&rgba[(static_cast<size_t>(y) * t.w + x) * 4u], &v, 4);
                    }
                char name[96];
                std::snprintf(name, sizeof(name), "/tex_%u_%u_%02x.bmp", frame, t.tbp, t.psm);
                writeBmp(outDir + name, rgba.data(), t.w, t.h);
            }
            if (g_drawLog)
            {
                std::fclose(g_drawLog);
                g_drawLog = nullptr;
            }
            if (g_gifLog)
            {
                std::fclose(g_gifLog);
                g_gifLog = nullptr;
            }
            if (frame == stopFrame)
                goto done;
            ++frame;
            if (frame == timeFrom)
                streamStart = Clock::now();
            openFrameLogs();
            break;
        }
        default:
            std::fprintf(stderr, "unknown record '%c' (%d)\n", kind, kind);
            break;
        }
        if (kind != 'P' && frame >= timeFrom)
            gsTime += Clock::now() - recordStart;
    }
done:
    if (streaming)
    {
        // the flip still pending (no command after it), then everything queued, then the copies
        grportGsFlushPendingCapture(0);
        (void)gs.ReadVram(0u, 0u, 1u, 0u, 0u); // waits for the worker
        capStop.store(true, std::memory_order_release);
        if (capThread.joinable())
            capThread.join();
        const uint32_t counted = frame >= timeFrom ? frame - timeFrom : 0u;
        const double wallMs = std::chrono::duration<double, std::milli>(Clock::now() - streamStart).count();
        std::printf("stream from frame %u: %u frames, %.2f ms/frame wall, flips %llu, captures %llu, dropped %llu\n", timeFrom, counted,
                    counted ? wallMs / counted : 0.0, static_cast<unsigned long long>(capFlips),
                    static_cast<unsigned long long>(capFrames.load()), static_cast<unsigned long long>(grportGsCapturedFlipsDropped()));
    }
    if (capHashFile)
        std::fclose(capHashFile);
    if (hashFile)
        std::fclose(hashFile);
    std::printf("gs time %.3f s (presentation %.3f s)\n", std::chrono::duration<double>(gsTime).count(),
                std::chrono::duration<double>(presentTime).count());
    if (timing)
    {
        const uint32_t counted = frame >= timeFrom ? frame - timeFrom + 1u : 0u;
        const double gsS = std::chrono::duration<double>(gsTime).count();
        const double drainS = std::chrono::duration<double>(drainTime).count();
        std::printf("from frame %u: %u frames, submit %.2f ms/frame, wait for GS worker %.2f ms/frame, latch %.2f ms/frame\n",
                    timeFrom, counted, counted ? gsS * 1e3 / counted : 0.0, counted ? drainS * 1e3 / counted : 0.0,
                    counted ? std::chrono::duration<double>(presentTime).count() * 1e3 / counted : 0.0);
    }
    std::printf("frames=%u G=%llu N=%llu U=%llu R=%llu C=%llu A=%llu V=%llu X=%llu P=%llu\n", frame,
                (unsigned long long)counts['G'], (unsigned long long)counts['N'], (unsigned long long)counts['U'],
                (unsigned long long)counts['R'], (unsigned long long)counts['C'], (unsigned long long)counts['A'],
                (unsigned long long)counts['V'], (unsigned long long)counts['X'], (unsigned long long)counts['P']);
    return 0;
}
