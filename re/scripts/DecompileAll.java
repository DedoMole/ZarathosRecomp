// Decompiles every function of the program to C, with several decompiler processes in
// parallel, and writes them to <outdir> grouped by 64 KB of address space
// (ee_00XX0000.c), plus index.csv (one line per function).
// Each function gets a header: address range, size, callers, callees and the strings it
// references. Functions the decompiler cannot finish keep their disassembly.
// Usage (headless, read-only project is fine):
//   -postScript DecompileAll.java <outdir> [threads] [timeout seconds]
// @category GhostRiderPort

import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileOptions;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;
import ghidra.program.model.listing.Listing;
import ghidra.program.model.listing.Program;
import ghidra.program.model.symbol.Reference;
import ghidra.util.task.TaskMonitor;

import java.io.File;
import java.io.PrintWriter;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

public class DecompileAll extends GhidraScript {
    private static final int MAX_LIST = 40;

    private static final class Result {
        String header;
        String body;
        String status;
        String csv;
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        File outDir = new File(args[0]);
        outDir.mkdirs();
        int threads = args.length > 1 ? Integer.parseInt(args[1]) : 4;
        int timeout = args.length > 2 ? Integer.parseInt(args[2]) : 90;

        List<Function> functions = new ArrayList<>();
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
        while (it.hasNext()) {
            functions.add(it.next());
        }
        System.out.println("DecompileAll: " + functions.size() + " functions, " + threads + " threads");

        Map<Long, Result> results = new ConcurrentHashMap<>();
        AtomicInteger next = new AtomicInteger();
        AtomicInteger done = new AtomicInteger();
        long start = System.currentTimeMillis();
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        for (int t = 0; t < threads; t++) {
            pool.submit(() -> {
                DecompInterface dec = new DecompInterface();
                dec.setOptions(new DecompileOptions());
                dec.toggleCCode(true);
                dec.setSimplificationStyle("decompile");
                dec.openProgram(currentProgram);
                try {
                    int i;
                    while ((i = next.getAndIncrement()) < functions.size()) {
                        Function f = functions.get(i);
                        Result r;
                        try {
                            r = decompile(dec, f, timeout);
                        } catch (Throwable e) {
                            r = new Result();
                            r.header = "/* " + f.getName() + " @ " + f.getEntryPoint() + ": " + e + " */\n";
                            r.body = "";
                            r.status = "exception";
                            r.csv = csvLine(f, 0, 0, "exception");
                        }
                        results.put(f.getEntryPoint().getOffset(), r);
                        int n = done.incrementAndGet();
                        if (n % 500 == 0) {
                            System.out.println("DecompileAll: " + n + "/" + functions.size() + " in "
                                + (System.currentTimeMillis() - start) / 1000 + " s");
                        }
                    }
                } finally {
                    dec.dispose();
                }
                return null;
            });
        }
        pool.shutdown();
        pool.awaitTermination(7, TimeUnit.DAYS);

        // Write the files in address order, 64 KB of address space per file.
        TreeMap<Long, Result> sorted = new TreeMap<>(results);
        PrintWriter index = new PrintWriter(new File(outDir, "index.csv"), "UTF-8");
        index.println("address,end,size,name,callers,callees,status,file");
        PrintWriter out = null;
        long currentGroup = -1;
        Map<String, Integer> statusCount = new TreeMap<>();
        for (Map.Entry<Long, Result> e : sorted.entrySet()) {
            long group = e.getKey() & ~0xFFFFL;
            String file = String.format("ee_%08x.c", group);
            if (group != currentGroup) {
                if (out != null) {
                    out.close();
                }
                out = new PrintWriter(new File(outDir, file), "UTF-8");
                out.println("// Ghost Rider (SLES-54317) EE code, decompiled by Ghidra 12.2 + ghidra-emotionengine-reloaded.");
                out.println(String.format("// Functions at 0x%08x-0x%08x. Local reference only: game-derived, never publish.", group, group + 0xFFFF));
                out.println();
                currentGroup = group;
            }
            Result r = e.getValue();
            out.print(r.header);
            out.println(r.body);
            index.println(r.csv + "," + file);
            statusCount.merge(r.status, 1, Integer::sum);
        }
        if (out != null) {
            out.close();
        }
        index.close();
        System.out.println("DecompileAll: done in " + (System.currentTimeMillis() - start) / 1000 + " s, " + statusCount);
    }

    private Result decompile(DecompInterface dec, Function f, int timeout) {
        Program p = currentProgram;
        Listing listing = p.getListing();
        TaskMonitor mon = TaskMonitor.DUMMY;
        Set<Function> callers = f.getCallingFunctions(mon);
        Set<Function> callees = f.getCalledFunctions(mon);

        // Strings referenced from the body.
        TreeSet<String> strings = new TreeSet<>();
        InstructionIterator ii = listing.getInstructions(f.getBody(), true);
        while (ii.hasNext()) {
            Instruction ins = ii.next();
            for (Reference ref : ins.getReferencesFrom()) {
                Data d = listing.getDataAt(ref.getToAddress());
                if (d != null && d.hasStringValue()) {
                    String s = d.getDefaultValueRepresentation();
                    if (s.length() > 100) {
                        s = s.substring(0, 100) + "...\"";
                    }
                    strings.add(s.replace("*/", "* /"));
                }
            }
        }

        StringBuilder h = new StringBuilder();
        long size = f.getBody().getNumAddresses();
        h.append("/* =====================================================================\n");
        h.append(String.format(" * %s @ 0x%08x .. 0x%08x (%d bytes)\n", f.getName(), f.getEntryPoint().getOffset(),
            f.getBody().getMaxAddress().getOffset(), size));
        appendList(h, " * called by: ", callers);
        appendList(h, " * calls:     ", callees);
        if (!strings.isEmpty()) {
            int n = 0;
            h.append(" * strings:\n");
            for (String s : strings) {
                if (++n > MAX_LIST) {
                    h.append(" *   ... ").append(strings.size() - MAX_LIST).append(" more\n");
                    break;
                }
                h.append(" *   ").append(s).append('\n');
            }
        }
        h.append(" */\n");

        Result r = new Result();
        r.header = h.toString();
        DecompileResults dr = dec.decompileFunction(f, timeout, mon);
        if (dr != null && dr.decompileCompleted() && dr.getDecompiledFunction() != null) {
            r.body = dr.getDecompiledFunction().getC();
            r.status = "ok";
        } else {
            StringBuilder b = new StringBuilder();
            b.append("/* decompiler failed: ").append(dr == null ? "no result" : dr.getErrorMessage())
                .append("\n   disassembly:\n");
            InstructionIterator di = listing.getInstructions(f.getBody(), true);
            while (di.hasNext()) {
                Instruction ins = di.next();
                b.append("   ").append(ins.getAddress()).append("   ").append(ins.toString().replace("*/", "* /")).append('\n');
            }
            b.append("*/\n");
            r.body = b.toString();
            r.status = (dr != null && dr.isTimedOut()) ? "timeout" : "failed";
        }
        r.csv = csvLine(f, callers.size(), callees.size(), r.status);
        return r;
    }

    private static void appendList(StringBuilder h, String label, Set<Function> fs) {
        if (fs.isEmpty()) {
            return;
        }
        TreeMap<Long, Function> byAddr = new TreeMap<>();
        for (Function g : fs) {
            byAddr.put(g.getEntryPoint().getOffset(), g);
        }
        h.append(label);
        int n = 0;
        for (Function g : byAddr.values()) {
            if (n > 0) {
                h.append(n % 4 == 0 ? ",\n *            " : ", ");
            }
            if (n == MAX_LIST) {
                h.append("... ").append(fs.size() - MAX_LIST).append(" more");
                break;
            }
            h.append(g.getName());
            n++;
        }
        h.append('\n');
    }

    private static String csvLine(Function f, int callers, int callees, String status) {
        Address a = f.getEntryPoint();
        return String.format("0x%08x,0x%08x,%d,%s,%d,%d,%s", a.getOffset(), f.getBody().getMaxAddress().getOffset(),
            f.getBody().getNumAddresses(), f.getName(), callers, callees, status);
    }
}
