// Offline VU1 replay for the Ghost Rider port.
//
// Re-executes the microprogram calls captured with PS2X_VU1_DUMP (code, data memory and register
// state before and after every MSCAL/MSCNT) through the runtime's own VU1 interpreter, without the
// game. It times the interpreter and hashes everything a call produces (VU data memory, register
// state except the cycle counter, PATH1 packets), so an optimized interpreter can be checked to be
// bit-identical to the original one.
//
// usage: vu1replay <dump dir> [--count N] [--repeat R] [--hash out.txt] [--check] [--mask-status]
//   --check   also compares every call with the recorded post-execution data/state
//   --hash    writes one line per call: index, data hash, state hash, packet hash, packet bytes
//   --mask-status  state hashes without the status flag's Z/S/U/O and sticky bits
//
// Branch exploration (2026-12-05), to record block variants of paths the game rarely takes:
//   vu1replay <dump dir> --explore <runs.txt> [--depth D] [--window W] [--mask-status]
//             [--explored-in <file>] [--explored-out <file>]
//     needs PS2X_VU1_COMPILED=0 and PS2X_VU1_RECORD=<recording> (the recorder writes the variants
//     at exit, for tools/vu1gen). Each call first runs as recorded; then, for every conditional
//     branch (IBEQ/IBNE/IBLTZ/IBGTZ/IBLEZ/IBGEZ) whose (block key, other direction) no run has
//     taken yet, the call runs again with that branch flipped and is followed for W cycles after
//     the flip (default 2000; this also bounds data-dependent loops). With --depth 2 or more, the
//     branches met after a flip are flipped in turn (one more each time). A block variant depends
//     only on its instructions and the pipeline state at its entry, never on data, so the
//     variants met on a flipped path are valid ones (the recorder re-verifies every key it meets
//     again). After a flip a JR/JALR may only go to an address a JR/JALR of the same code image
//     went to in the recorded runs, or to a return address set by a BAL/JALR of this run;
//     anything else stops the run (a register loaded from data that the flipped path did not
//     prepare). PATH1 packets only feed the hashes here. runs.txt gets one line per flipped run:
//     call, stop (0 end or cycle budget, 1 window, 2 JR target), cycle budget for the check,
//     flipped branch indices, data/state/packet/pipeline hashes. --explored-in/--explored-out
//     carry the (block key, direction) pairs already taken from one dump to the next.
//   vu1replay <dump dir> --explore-check <runs.txt> [--mask-status]
//     (compiled build, PS2X_VU1_COMPILED unset): runs each flipped run again with the interpreter
//     up to its last flip and the compiled blocks after it, within the same cycle budget, and
//     compares the hashes with the interpreter's ("[compiled] block runs/misses" at exit count
//     only the blocks after the flips; a miss there is a block the run's stop cuts). The pipeline
//     hash covers what the pending commits can still make visible (pipeHash).
//     VU1REPLAY_PIPE_DEBUG=1 prints the pending items of a mismatching run, compiled and
//     interpreted. PS2X_VU1_CONTENT_KEYS=force checks the content lookup instead of image keys.
#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iostream>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

// Test harness only: reach PS2Memory's VU code pointer and generation without constructing the
// whole memory subsystem (the interpreter only reads those two fields and calls submitGifPacket).
#define _ALLOW_KEYWORD_MACROS
#define private public
#define protected public
#include "runtime/ps2_memory.h"
#undef private
#undef protected
#include "runtime/ps2_vu1.h"
#include "runtime/gs/gs_frontend.h"
#include "ps2_log.h"

namespace
{
    constexpr uint32_t kCodeSize = 0x4000u;
    constexpr uint32_t kDataSize = 0x4000u;
    constexpr uint32_t kDefaultBudget = 65536u;

    uint64_t fnv1a(const void *data, size_t size, uint64_t hash = 1469598103934665603ull)
    {
        const auto *bytes = static_cast<const uint8_t *>(data);
        for (size_t i = 0; i < size; ++i)
        {
            hash ^= bytes[i];
            hash *= 1099511628211ull;
        }
        return hash;
    }

    uint64_t g_packetHash = 0;
    uint64_t g_packetBytes = 0;

    bool readFile(const std::filesystem::path &path, void *out, size_t size)
    {
        std::ifstream f(path, std::ios::binary);
        if (!f)
            return false;
        f.read(static_cast<char *>(out), static_cast<std::streamsize>(size));
        return f.gcount() == static_cast<std::streamsize>(size);
    }

    struct Dump
    {
        uint32_t meta[4]{};
        std::vector<uint8_t> code = std::vector<uint8_t>(kCodeSize);
        std::vector<uint8_t> pre = std::vector<uint8_t>(kDataSize);
        std::vector<uint8_t> post = std::vector<uint8_t>(kDataSize);
        VU1State preState{};
        VU1State postState{};
    };

    // --mask-status: leave the status flag's Z/S/U/O and sticky bits (0x3CF) out of the state hash
    // (blocks generated with vu1gen --status-dead do not keep them).
    bool g_maskStatus = false;

    // Register state that a call produces, without the free-running cycle counter.
    uint64_t stateHash(const VU1State &state)
    {
        VU1State copy = state;
        copy.cycles = 0;
        if (g_maskStatus)
            copy.status &= ~0x3CFu;
        return fnv1a(&copy, sizeof(copy));
    }

    // Values still in the pipelines (a flipped run stops in the middle of a program): what their
    // commits can still make visible. A pending VF/ACC write or store commits only its lanes, and
    // a flag entry only the parts its lanes name (1 MAC, 2 status Z/S/U/O and the sticky bits they
    // set, 4 FSSET's bits 6-11, 8 clip); the rest of an entry is never read (a compiled block may
    // leave other values there than the interpreter, 2026-12-05). With --mask-status, without the
    // status bits the --status-dead blocks do not keep (0x3CF).
    uint64_t pipeHash(const VU1Interpreter &vu)
    {
        static VU1Interpreter::PipeState st;
        vu.capturePipeState(st);
        uint64_t h = fnv1a(&st.itemCount, sizeof(st.itemCount));
        for (uint32_t i = 0; i < st.itemCount; ++i)
        {
            const VU1Interpreter::PipeItem &item = st.items[i];
            using Cat = VU1Interpreter::PipeItem::Category;
            uint64_t fields[10] = {item.category, item.target, item.lanes, item.latest, static_cast<uint64_t>(item.relReady)};
            switch (item.category)
            {
            case Cat::Flag:
            {
                fields[5] = static_cast<uint64_t>(item.relIssue);
                fields[6] = (item.lanes & 1u) ? item.u[0] : 0u;
                const uint32_t statusPart = (item.lanes & 2u) ? ((item.u[1] & 0xFu) | (((item.u[1] | item.u[2]) & 0xFu) << 6)) : 0u;
                const uint32_t ssetPart = (item.lanes & 4u) ? (item.u[1] & 0xFC0u) : 0u;
                fields[7] = g_maskStatus ? (statusPart & ~0x3CFu) : statusPart;
                fields[8] = g_maskStatus ? (ssetPart & ~0x3CFu) : ssetPart;
                fields[9] = (item.lanes & 8u) ? item.u[3] : 0u;
                break;
            }
            case Cat::Fdiv:
                fields[5] = std::bit_cast<uint32_t>(item.f[0]);
                fields[6] = item.statusDi;
                break;
            case Cat::Efu:
                fields[5] = std::bit_cast<uint32_t>(item.f[0]);
                break;
            case Cat::Store:
                fields[5] = item.address;
                for (uint32_t c = 0; c < 4u; ++c)
                    fields[6 + c] = (item.lanes & (8u >> c)) ? item.u[c] : 0u;
                break;
            case Cat::Vf:
            case Cat::Acc:
                for (uint32_t c = 0; c < 4u; ++c)
                    fields[6 + c] = (item.lanes & (8u >> c)) ? std::bit_cast<uint32_t>(item.f[c]) : 0u;
                break;
            case Cat::Vi:
                fields[5] = item.u[0];
                break;
            default:
                break;
            }
            h = fnv1a(fields, sizeof(fields), h);
        }
        for (uint32_t i = 0; i < st.readyCount; ++i)
        {
            const uint64_t fields[4] = {st.ready[i].kind, st.ready[i].reg, st.ready[i].lane,
                                        static_cast<uint64_t>(st.ready[i].rel)};
            h = fnv1a(fields, sizeof(fields), h);
        }
        return fnv1a(&st.efuResourceRel, sizeof(st.efuResourceRel), h);
    }
}

// --packets FILE: every PATH1 packet of the first pass, as records
// [u32 call index][u32 start pc (0xFFFFFFFF = MSCNT)][u32 size in bytes][packet bytes].
FILE *g_packetDump = nullptr;
uint32_t g_callIndex = 0;
uint32_t g_callPc = 0;

static void dumpPacket(const uint8_t *data, uint32_t sizeBytes)
{
    if (!g_packetDump)
        return;
    const uint32_t header[3] = {g_callIndex, g_callPc, sizeBytes};
    std::fwrite(header, sizeof(header), 1, g_packetDump);
    std::fwrite(data, 1, sizeBytes, g_packetDump);
}

// Sinks for PATH1 output (the real ones live in ps2_memory.cpp / gs_frontend.cpp).
// VU1REPLAY_NO_PACKET_HASH=1 (timing only, 2026-12-07): skip the byte-wise hash of the PATH1
// output, ~12% of the timed part on the combat dump, so that the time is the VU1 code's (the
// hashes and the total then no longer check anything).
static const bool g_noPacketHash = std::getenv("VU1REPLAY_NO_PACKET_HASH") != nullptr;

void PS2Memory::submitGifPacket(GifPathId, const uint8_t *data, uint32_t sizeBytes, bool, bool)
{
    if (!g_noPacketHash)
        g_packetHash = fnv1a(data, sizeBytes, g_packetHash ^ sizeBytes);
    g_packetBytes += sizeBytes;
    dumpPacket(data, sizeBytes);
}

void GS::processGIFPacket(const uint8_t *data, uint32_t sizeBytes)
{
    if (!g_noPacketHash)
        g_packetHash = fnv1a(data, sizeBytes, g_packetHash ^ sizeBytes);
    g_packetBytes += sizeBytes;
    dumpPacket(data, sizeBytes);
}

void grportStartHostProfiler();

namespace
{
    // Runs one dumped call: its code image (a new generation when it differs from the last one),
    // its data memory and register state, then MSCAL (execute) or MSCNT (resume).
    struct CallRunner
    {
        PS2Memory *memory = nullptr;
        GS *gs = nullptr;
        std::vector<uint8_t> code = std::vector<uint8_t>(kCodeSize);
        std::vector<uint8_t> data = std::vector<uint8_t>(kDataSize);
        uint64_t generation = 1;
        bool haveCode = false;

        void load(VU1Interpreter &vu, const Dump &d)
        {
            if (!haveCode || std::memcmp(code.data(), d.code.data(), kCodeSize) != 0)
            {
                std::memcpy(code.data(), d.code.data(), kCodeSize);
                memory->m_vu1CodeGeneration.store(++generation);
                haveCode = true;
            }
            std::memcpy(data.data(), d.pre.data(), kDataSize);
            const uint64_t keepCycles = vu.state().cycles;
            vu.state() = d.preState;
            vu.state().cycles = keepCycles;
            g_packetHash = 1469598103934665603ull;
            g_packetBytes = 0;
        }

        void exec(VU1Interpreter &vu, const Dump &d, uint32_t maxCycles)
        {
            if (d.meta[0] != 0xFFFFFFFFu)
                vu.execute(code.data(), kCodeSize, data.data(), kDataSize, *gs, memory,
                           d.meta[0], d.meta[1], d.meta[2], maxCycles);
            else
                vu.resume(code.data(), kCodeSize, data.data(), kDataSize, *gs, memory,
                          d.meta[1], d.meta[2], maxCycles);
        }
    };

    struct RunHashes
    {
        uint64_t data = 0, state = 0, packets = 0, pipe = 0;
        bool operator==(const RunHashes &o) const
        {
            return data == o.data && state == o.state && packets == o.packets && pipe == o.pipe;
        }
    };

    RunHashes hashRun(const VU1Interpreter &vu, const CallRunner &runner)
    {
        return {fnv1a(runner.data.data(), kDataSize), stateHash(vu.state()), g_packetHash, pipeHash(vu)};
    }

    // The branch hook of the exploration (VU1Interpreter::BranchExplorer).
    struct Explorer final : VU1Interpreter::BranchExplorer
    {
        enum class Mode
        {
            Natural, // the call as recorded: log every conditional branch, collect JR/JALR targets
            Explore, // flip the listed branches, follow the last flip for `window` cycles
            Check    // flip the listed branches in the interpreter, compiled blocks after the last
        };
        struct Occurrence
        {
            uint32_t index; // conditional branches met before it in the run
            bool taken;     // the decision applied
            uint64_t key;   // recorder key of the block the branch ends (0: not recorded)
        };

        Mode mode = Mode::Natural;
        const std::vector<uint32_t> *flips = nullptr;
        size_t nextFlip = 0;
        uint32_t occurrence = 0;
        bool flipped = false;   // the first flip happened
        bool afterLast = false; // the last flip happened
        uint64_t windowEnd = ~0ull;
        uint32_t window = 2000;
        int stop = 0; // 1 window, 2 JR/JALR target
        std::vector<Occurrence> log;
        std::vector<uint32_t> links; // BAL/JALR return addresses of this run
        // JR/JALR targets met in the recorded runs, per code image
        std::unordered_map<uint64_t, std::unordered_set<uint32_t>> naturalJumps;

        void begin(Mode m, const std::vector<uint32_t> *f)
        {
            mode = m;
            flips = f;
            nextFlip = 0;
            occurrence = 0;
            flipped = afterLast = false;
            windowEnd = ~0ull;
            stop = 0;
            log.clear();
            links.clear();
        }

        bool knownJump(uint64_t code, uint32_t target) const
        {
            if (std::find(links.begin(), links.end(), target) != links.end())
                return true;
            const auto it = naturalJumps.find(code);
            return it != naturalJumps.end() && it->second.count(target) != 0;
        }

        bool onBranch(VU1Interpreter &vu, uint32_t kind, uint32_t, uint32_t target, uint32_t link, bool taken) override
        {
            if (link != 0u)
                links.push_back(link);
            if (mode == Mode::Natural && kind == 2u)
                naturalJumps[vu.codeImageHash()].insert(target);
            if (mode == Mode::Explore && flipped)
            {
                if (kind == 2u && !knownJump(vu.codeImageHash(), target))
                {
                    vu.requestStop();
                    stop = 2;
                    return taken;
                }
                if (afterLast && vu.cycle() >= windowEnd)
                {
                    vu.requestStop();
                    stop = 1;
                    return taken;
                }
            }
            if (kind != 0u)
                return taken;
            const uint32_t index = occurrence++;
            if (flips && nextFlip < flips->size() && (*flips)[nextFlip] == index)
            {
                flipped = true;
                if (++nextFlip == flips->size())
                {
                    afterLast = true;
                    windowEnd = vu.cycle() + window;
                    if (mode == Mode::Check)
                        vu.setCompiledBlocked(false); // the blocks after the last flip run compiled
                }
                return !taken;
            }
            if (mode == Mode::Natural || (mode == Mode::Explore && afterLast))
                log.push_back({index, taken, vu.recordingKey()});
            return taken;
        }
    };

    // (block key, direction) pairs some run has taken (index 1: taken, 0: not taken)
    struct ExploredSet
    {
        std::unordered_set<uint64_t> dir[2];
        bool has(uint64_t key, bool taken) const { return dir[taken ? 1 : 0].count(key) != 0; }
        bool add(uint64_t key, bool taken) { return dir[taken ? 1 : 0].insert(key).second; }
        void load(const char *path)
        {
            std::ifstream f(path);
            unsigned long long key = 0;
            int taken = 0;
            while (f >> std::hex >> key >> std::dec >> taken)
                add(key, taken != 0);
        }
        void save(const char *path) const
        {
            if (FILE *f = std::fopen(path, "w"))
            {
                for (int t = 0; t < 2; ++t)
                    for (uint64_t key : dir[t])
                        std::fprintf(f, "%016llx %d\n", static_cast<unsigned long long>(key), t);
                std::fclose(f);
            }
        }
    };

    struct FlipRun
    {
        uint32_t call = 0;
        int stop = 0;
        uint32_t budget = kDefaultBudget;
        std::vector<uint32_t> flips;
        RunHashes hashes;
    };

    std::string flipList(const std::vector<uint32_t> &flips)
    {
        std::string s;
        for (size_t i = 0; i < flips.size(); ++i)
            s += (i ? "," : "") + std::to_string(flips[i]);
        return s;
    }

    int explore(const std::vector<Dump> &dumps, CallRunner &runner, const char *runsPath, uint32_t depth,
                uint32_t window, const char *exploredIn, const char *exploredOut)
    {
        const char *compiled = std::getenv("PS2X_VU1_COMPILED");
        if (!compiled || compiled[0] != '0' || !std::getenv("PS2X_VU1_RECORD"))
        {
            std::fprintf(stderr, "--explore needs PS2X_VU1_COMPILED=0 and PS2X_VU1_RECORD=<recording>\n");
            return 1;
        }
        FILE *runsFile = std::fopen(runsPath, "w");
        if (!runsFile)
        {
            std::fprintf(stderr, "cannot write %s\n", runsPath);
            return 1;
        }
        const auto start = std::chrono::steady_clock::now();
        Explorer explorer;
        explorer.window = window;
        ExploredSet explored;
        if (exploredIn)
            explored.load(exploredIn);
        const size_t exploredBefore = explored.dir[0].size() + explored.dir[1].size();

        // 1. Every call as recorded: the directions the game takes, and the JR/JALR targets.
        std::vector<std::vector<std::pair<uint64_t, bool>>> natural(dumps.size());
        uint64_t naturalBranches = 0;
        {
            auto vu = std::make_unique<VU1Interpreter>(VU1Interpreter::Unit::VU1);
            vu->setBranchExplorer(&explorer);
            for (size_t i = 0; i < dumps.size(); ++i)
            {
                runner.load(*vu, dumps[i]);
                explorer.begin(Explorer::Mode::Natural, nullptr);
                runner.exec(*vu, dumps[i], kDefaultBudget);
                auto &occ = natural[i];
                occ.reserve(explorer.log.size());
                for (const Explorer::Occurrence &o : explorer.log)
                {
                    occ.emplace_back(o.key, o.taken);
                    if (o.key != 0u)
                        explored.add(o.key, o.taken);
                }
                naturalBranches += occ.size();
            }
        }
        const size_t exploredNatural = explored.dir[0].size() + explored.dir[1].size();

        // 2. Each call again, from the same interpreter state as in pass 1 (MSCNT calls continue the
        // previous program), with one more flip per level.
        uint64_t runs = 0, runsByDepth[8] = {}, stops[3] = {}, followedBranches = 0;
        auto vu = std::make_unique<VU1Interpreter>(VU1Interpreter::Unit::VU1);
        auto before = std::make_unique<VU1Interpreter>(VU1Interpreter::Unit::VU1);
        auto after = std::make_unique<VU1Interpreter>(VU1Interpreter::Unit::VU1);
        vu->setBranchExplorer(&explorer);
        std::vector<std::vector<uint32_t>> work;
        for (size_t i = 0; i < dumps.size(); ++i)
        {
            *before = *vu;
            runner.load(*vu, dumps[i]);
            explorer.begin(Explorer::Mode::Natural, nullptr);
            runner.exec(*vu, dumps[i], kDefaultBudget);
            *after = *vu;

            work.clear();
            const auto &occ = natural[i];
            for (uint32_t j = 0; j < occ.size(); ++j)
                if (occ[j].first != 0u && explored.add(occ[j].first, !occ[j].second))
                    work.push_back({j});
            while (!work.empty())
            {
                const std::vector<uint32_t> flips = std::move(work.back());
                work.pop_back();
                *vu = *before;
                runner.load(*vu, dumps[i]);
                explorer.begin(Explorer::Mode::Explore, &flips);
                const uint64_t c0 = vu->cycle();
                runner.exec(*vu, dumps[i], kDefaultBudget);
                FlipRun run;
                run.call = static_cast<uint32_t>(i);
                run.stop = explorer.stop;
                run.budget = explorer.stop ? static_cast<uint32_t>(vu->cycle() - c0) : kDefaultBudget;
                run.hashes = hashRun(*vu, runner);
                std::fprintf(runsFile, "%u %d %u %s %016llx %016llx %016llx %016llx\n", run.call, run.stop, run.budget,
                             flipList(flips).c_str(), static_cast<unsigned long long>(run.hashes.data),
                             static_cast<unsigned long long>(run.hashes.state),
                             static_cast<unsigned long long>(run.hashes.packets),
                             static_cast<unsigned long long>(run.hashes.pipe));
                ++runs;
                ++runsByDepth[std::min<size_t>(flips.size(), 7)];
                ++stops[explorer.stop];
                followedBranches += explorer.log.size();
                // the directions this run took after its last flip count as explored...
                for (const Explorer::Occurrence &o : explorer.log)
                    if (o.key != 0u)
                        explored.add(o.key, o.taken);
                // ...and, one level deeper, the other ones are flipped in turn
                if (flips.size() < depth)
                    for (const Explorer::Occurrence &o : explorer.log)
                        if (o.key != 0u && explored.add(o.key, !o.taken))
                        {
                            std::vector<uint32_t> deeper = flips;
                            deeper.push_back(o.index);
                            work.push_back(std::move(deeper));
                        }
            }
            *vu = *after;
        }
        std::fclose(runsFile);
        if (exploredOut)
            explored.save(exploredOut);
        const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
        std::printf("explore: calls=%zu conditional branches=%llu (block, direction) pairs: before %zu, recorded runs %zu, now %zu\n",
                    dumps.size(), static_cast<unsigned long long>(naturalBranches), exploredBefore, exploredNatural,
                    explored.dir[0].size() + explored.dir[1].size());
        std::printf("explore: flipped runs=%llu (depth 1: %llu, 2: %llu, 3+: %llu), stops: end/budget %llu, window %llu, JR target %llu; "
                    "branches followed after the last flip %llu; window=%u cycles, %.1f s\n",
                    static_cast<unsigned long long>(runs), static_cast<unsigned long long>(runsByDepth[1]),
                    static_cast<unsigned long long>(runsByDepth[2]),
                    static_cast<unsigned long long>(runs - runsByDepth[1] - runsByDepth[2]),
                    static_cast<unsigned long long>(stops[0]), static_cast<unsigned long long>(stops[1]),
                    static_cast<unsigned long long>(stops[2]), static_cast<unsigned long long>(followedBranches),
                    window, seconds);
        return 0;
    }

    int exploreCheck(const std::vector<Dump> &dumps, CallRunner &runner, const char *runsPath)
    {
        std::ifstream in(runsPath);
        if (!in)
        {
            std::fprintf(stderr, "cannot read %s\n", runsPath);
            return 1;
        }
        std::vector<FlipRun> runs;
        std::string line;
        while (std::getline(in, line))
        {
            std::istringstream ls(line);
            FlipRun r;
            std::string flips;
            unsigned long long h[4] = {};
            if (!(ls >> r.call >> r.stop >> r.budget >> flips >> std::hex >> h[0] >> h[1] >> h[2] >> h[3]))
                continue;
            std::istringstream fs(flips);
            std::string item;
            while (std::getline(fs, item, ','))
                r.flips.push_back(static_cast<uint32_t>(std::stoul(item)));
            r.hashes = {h[0], h[1], h[2], h[3]};
            if (r.call < dumps.size())
                runs.push_back(std::move(r));
        }
        std::stable_sort(runs.begin(), runs.end(), [](const FlipRun &a, const FlipRun &b)
                         { return a.call < b.call; });

        Explorer explorer;
        auto vu = std::make_unique<VU1Interpreter>(VU1Interpreter::Unit::VU1);
        auto before = std::make_unique<VU1Interpreter>(VU1Interpreter::Unit::VU1);
        auto after = std::make_unique<VU1Interpreter>(VU1Interpreter::Unit::VU1);
        vu->setBranchExplorer(&explorer);
        uint64_t mismatches = 0, checked = 0;
        size_t next = 0;
        const auto start = std::chrono::steady_clock::now();
        for (size_t i = 0; i < dumps.size() && next < runs.size(); ++i)
        {
            // the recorded call in the interpreter only, as in --explore
            *before = *vu;
            runner.load(*vu, dumps[i]);
            vu->setCompiledBlocked(true);
            explorer.begin(Explorer::Mode::Natural, nullptr);
            runner.exec(*vu, dumps[i], kDefaultBudget);
            *after = *vu;
            for (; next < runs.size() && runs[next].call == i; ++next)
            {
                const FlipRun &r = runs[next];
                *vu = *before;
                runner.load(*vu, dumps[i]);
                vu->setCompiledBlocked(true);
                explorer.begin(Explorer::Mode::Check, &r.flips);
                runner.exec(*vu, dumps[i], r.budget);
                const RunHashes got = hashRun(*vu, runner);
                ++checked;
                if (!(got == r.hashes) && mismatches++ < 20)
                {
                    std::fprintf(stderr, "[explore-check] call %u flips %s: data %s state %s packets %s pipeline %s\n", r.call,
                                 flipList(r.flips).c_str(), got.data == r.hashes.data ? "ok" : "DIFF",
                                 got.state == r.hashes.state ? "ok" : "DIFF", got.packets == r.hashes.packets ? "ok" : "DIFF",
                                 got.pipe == r.hashes.pipe ? "ok" : "DIFF");
                    // VU1REPLAY_PIPE_DEBUG: the pending items of this run and of the same run in the
                    // interpreter only
                    if (std::getenv("VU1REPLAY_PIPE_DEBUG") && got.pipe != r.hashes.pipe)
                    {
                        const auto print = [](const char *what, const VU1Interpreter &v)
                        {
                            static VU1Interpreter::PipeState st;
                            v.capturePipeState(st);
                            std::fprintf(stderr, "  %s: pc=%04x cycle=%llu items=%u ready=%u efu=%lld\n", what, v.state().pc,
                                         static_cast<unsigned long long>(v.cycle()), st.itemCount, st.readyCount,
                                         static_cast<long long>(st.efuResourceRel));
                            for (uint32_t k = 0; k < st.itemCount; ++k)
                            {
                                const auto &it = st.items[k];
                                std::fprintf(stderr, "    item cat=%u tgt=%u lanes=%x latest=%x rdy=%lld iss=%lld f=%08x %08x %08x %08x u=%08x %08x %08x %08x addr=%x di=%x\n",
                                             it.category, it.target, it.lanes, it.latest, static_cast<long long>(it.relReady),
                                             static_cast<long long>(it.relIssue), std::bit_cast<uint32_t>(it.f[0]),
                                             std::bit_cast<uint32_t>(it.f[1]), std::bit_cast<uint32_t>(it.f[2]),
                                             std::bit_cast<uint32_t>(it.f[3]), it.u[0], it.u[1], it.u[2], it.u[3], it.address,
                                             it.statusDi);
                            }
                            for (uint32_t k = 0; k < st.readyCount; ++k)
                                std::fprintf(stderr, "    ready kind=%u reg=%u lane=%u rel=%lld\n", st.ready[k].kind, st.ready[k].reg,
                                             st.ready[k].lane, static_cast<long long>(st.ready[k].rel));
                        };
                        print("compiled", *vu);
                        auto ref = std::make_unique<VU1Interpreter>(*before);
                        ref->setBranchExplorer(&explorer);
                        runner.load(*ref, dumps[i]);
                        ref->setCompiledBlocked(true);
                        explorer.begin(Explorer::Mode::Natural, &r.flips); // flips without unblocking
                        runner.exec(*ref, dumps[i], r.budget);
                        print("interpreter", *ref);
                    }
                }
            }
            *vu = *after;
        }
        const double seconds = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
        std::printf("explore-check: runs=%llu of %zu, mismatches=%llu, %.1f s\n", static_cast<unsigned long long>(checked),
                    runs.size(), static_cast<unsigned long long>(mismatches), seconds);
        return mismatches == 0 ? 0 : 2;
    }
}

int main(int argc, char **argv)
{
    grportStartHostProfiler(); // PS2X_HOSTPROF=<s>: sample this process (HostProfiler.cpp)
    if (argc < 2)
    {
        std::fprintf(stderr, "usage: vu1replay <dump dir> [--count N] [--repeat R] [--hash out.txt] [--check] [--mask-status]\n"
                             "       vu1replay <dump dir> --explore <runs.txt> [--depth D] [--window W] [--explored-in f] [--explored-out f]\n"
                             "       vu1replay <dump dir> --explore-check <runs.txt> [--mask-status]\n");
        return 1;
    }
    const std::filesystem::path dir = argv[1];
    uint32_t maxCount = 0xFFFFFFFFu;
    int repeat = 1;
    const char *hashOut = nullptr;
    const char *callTimesOut = nullptr; // --call-times: per call "index entryPc vuCycles hostNs" (summed over passes)
    bool check = false;
    const char *exploreOut = nullptr;
    const char *exploreCheckIn = nullptr;
    const char *exploredIn = nullptr;
    const char *exploredOut = nullptr;
    uint32_t depth = 1;
    uint32_t window = 2000;
    for (int i = 2; i < argc; ++i)
    {
        if (!std::strcmp(argv[i], "--count") && i + 1 < argc)
            maxCount = static_cast<uint32_t>(std::strtoul(argv[++i], nullptr, 0));
        else if (!std::strcmp(argv[i], "--repeat") && i + 1 < argc)
            repeat = std::max(1, std::atoi(argv[++i]));
        else if (!std::strcmp(argv[i], "--hash") && i + 1 < argc)
            hashOut = argv[++i];
        else if (!std::strcmp(argv[i], "--call-times") && i + 1 < argc)
            callTimesOut = argv[++i];
        else if (!std::strcmp(argv[i], "--check"))
            check = true;
        else if (!std::strcmp(argv[i], "--mask-status"))
            g_maskStatus = true;
        else if (!std::strcmp(argv[i], "--packets") && i + 1 < argc)
            g_packetDump = std::fopen(argv[++i], "wb");
        else if (!std::strcmp(argv[i], "--explore") && i + 1 < argc)
            exploreOut = argv[++i];
        else if (!std::strcmp(argv[i], "--explore-check") && i + 1 < argc)
            exploreCheckIn = argv[++i];
        else if (!std::strcmp(argv[i], "--depth") && i + 1 < argc)
            depth = static_cast<uint32_t>(std::max(1, std::atoi(argv[++i])));
        else if (!std::strcmp(argv[i], "--window") && i + 1 < argc)
            window = static_cast<uint32_t>(std::max(1, std::atoi(argv[++i])));
        else if (!std::strcmp(argv[i], "--explored-in") && i + 1 < argc)
            exploredIn = argv[++i];
        else if (!std::strcmp(argv[i], "--explored-out") && i + 1 < argc)
            exploredOut = argv[++i];
    }

    std::vector<Dump> dumps;
    // <dir>/pack.bin (pack_dump.py, 2026-12-13): the same 6 files per call in one file, each as a
    // uint32 length and its bytes. Opening the 18,000 files of a dump took ~2 minutes here.
    std::ifstream pack(dir / "pack.bin", std::ios::binary);
    const auto readPacked = [&pack](void *out, size_t size)
    {
        uint32_t length = 0;
        if (!pack.read(reinterpret_cast<char *>(&length), sizeof(length)) || length < size)
            return false;
        pack.read(static_cast<char *>(out), static_cast<std::streamsize>(size));
        if (pack.gcount() != static_cast<std::streamsize>(size))
            return false;
        if (length > size)
            pack.seekg(static_cast<std::streamoff>(length - size), std::ios::cur);
        return true;
    };
    for (uint32_t index = 0; index < maxCount; ++index)
    {
        char prefix[32];
        std::snprintf(prefix, sizeof(prefix), "vu1_%04u_", index);
        const auto name = [&](const char *tag)
        { return dir / (std::string(prefix) + tag + ".bin"); };
        const auto part = [&](const char *tag, void *out, size_t size)
        { return pack.is_open() ? readPacked(out, size) : readFile(name(tag), out, size); };
        Dump d;
        if (!part("meta", d.meta, sizeof(d.meta)) ||
            !part("code", d.code.data(), kCodeSize) ||
            !part("pre", d.pre.data(), kDataSize) ||
            !part("post", d.post.data(), kDataSize) ||
            !part("prestate", &d.preState, sizeof(VU1State)) ||
            !part("poststate", &d.postState, sizeof(VU1State)))
            break;
        dumps.push_back(std::move(d));
    }
    if (pack.is_open())
        std::fprintf(stderr, "[vu1replay] %zu calls from %s\n", dumps.size(), (dir / "pack.bin").string().c_str());
    if (dumps.empty())
    {
        std::fprintf(stderr, "no dumps in %s\n", dir.string().c_str());
        return 1;
    }

    // Fake memory object: only m_vu1Code and m_vu1CodeGeneration are read by the interpreter.
    alignas(64) static uint8_t memoryStorage[sizeof(PS2Memory)]{};
    PS2Memory *memory = reinterpret_cast<PS2Memory *>(memoryStorage);
    alignas(64) static uint8_t gsStorage[sizeof(GS)]{};
    GS &gs = *reinterpret_cast<GS *>(gsStorage);

    CallRunner runner;
    runner.memory = memory;
    runner.gs = &gs;
    memory->m_vu1Code = runner.code.data();
    memory->m_vu1CodeGeneration.store(runner.generation);

    if (exploreOut || exploreCheckIn)
    {
        if (g_packetDump)
        {
            std::fclose(g_packetDump); // no packet dump in these modes
            g_packetDump = nullptr;
        }
        return exploreOut ? explore(dumps, runner, exploreOut, depth, window, exploredIn, exploredOut)
                          : exploreCheck(dumps, runner, exploreCheckIn);
    }

    struct Result
    {
        uint64_t dataHash, stateHash, packetHash, packetBytes;
    };
    std::vector<Result> results(dumps.size());
    uint32_t dataMismatch = 0, stateMismatch = 0, mscnt = 0;
    double seconds = 0.0;
    uint64_t vuCycles = 0;
    std::vector<double> callSeconds(callTimesOut ? dumps.size() : 0);
    std::vector<uint64_t> callCycles(callTimesOut ? dumps.size() : 0);

    for (int pass = 0; pass < repeat; ++pass)
    {
        auto vuOwner = std::make_unique<VU1Interpreter>(VU1Interpreter::Unit::VU1);
        VU1Interpreter &vu = *vuOwner;
        runner.haveCode = false;
        for (size_t i = 0; i < dumps.size(); ++i)
        {
            const Dump &d = dumps[i];
            const uint64_t keepCycles = vu.state().cycles;
            runner.load(vu, d);
            g_callIndex = static_cast<uint32_t>(i);
            g_callPc = d.meta[0];
            if (pass > 0 && g_packetDump)
            {
                std::fclose(g_packetDump); // only the first pass is recorded
                g_packetDump = nullptr;
            }

            const auto start = std::chrono::steady_clock::now();
            runner.exec(vu, d, kDefaultBudget);
            const double callTime = std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
            seconds += callTime;
            if (pass == 0)
                vuCycles += vu.state().cycles - keepCycles;
            if (callTimesOut)
            {
                callSeconds[i] += callTime;
                if (pass == 0)
                    callCycles[i] = vu.state().cycles - keepCycles;
            }

            if (pass == 0)
            {
                results[i] = {fnv1a(runner.data.data(), kDataSize), stateHash(vu.state()), g_packetHash, g_packetBytes};
                if (d.meta[0] == 0xFFFFFFFFu)
                    ++mscnt;
                if (check)
                {
                    if (std::memcmp(runner.data.data(), d.post.data(), kDataSize) != 0)
                        ++dataMismatch;
                    if (stateHash(vu.state()) != stateHash(d.postState))
                        ++stateMismatch;
                }
            }
        }
    }

    if (g_packetDump)
    {
        std::fclose(g_packetDump);
        g_packetDump = nullptr;
    }
    uint64_t total = 1469598103934665603ull, packetBytes = 0;
    for (const Result &r : results)
    {
        total = fnv1a(&r, sizeof(r), total);
        packetBytes += r.packetBytes;
    }
    std::printf("calls=%zu (mscnt=%u) repeat=%d time=%.3f s (%.1f us/call) packets=%llu bytes total=%016llx\n",
                dumps.size(), mscnt, repeat, seconds, seconds * 1e6 / (static_cast<double>(dumps.size()) * repeat),
                static_cast<unsigned long long>(packetBytes), static_cast<unsigned long long>(total));
    std::printf("VU1 cycles=%llu (%.1f per call), host time per VU1 cycle=%.1f ns\n",
                static_cast<unsigned long long>(vuCycles), static_cast<double>(vuCycles) / dumps.size(),
                seconds * 1e9 / (static_cast<double>(vuCycles) * repeat));
    if (check)
        std::printf("vs recorded post: data mismatches=%u state mismatches=%u\n", dataMismatch, stateMismatch);
    if (callTimesOut)
    {
        if (FILE *f = std::fopen(callTimesOut, "w"))
        {
            for (size_t i = 0; i < dumps.size(); ++i)
                std::fprintf(f, "%zu %u %llu %.0f\n", i,
                             dumps[i].meta[0] != 0xFFFFFFFFu ? dumps[i].meta[0] : dumps[i].preState.pc,
                             static_cast<unsigned long long>(callCycles[i]), callSeconds[i] * 1e9);
            std::fclose(f);
        }
    }
    if (hashOut)
    {
        if (FILE *f = std::fopen(hashOut, "w"))
        {
            for (size_t i = 0; i < results.size(); ++i)
                std::fprintf(f, "%zu %016llx %016llx %016llx %llu\n", i,
                             static_cast<unsigned long long>(results[i].dataHash),
                             static_cast<unsigned long long>(results[i].stateHash),
                             static_cast<unsigned long long>(results[i].packetHash),
                             static_cast<unsigned long long>(results[i].packetBytes));
            std::fclose(f);
        }
    }
    return 0;
}
