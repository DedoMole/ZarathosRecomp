// Dumps disassembly + decompiled C for the functions containing the given addresses.
// Usage (headless): -postScript DumpFunc.java <outfile> <hexaddr> [<hexaddr> ...]
// @category GhostRiderPort

import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;

import java.io.PrintWriter;

public class DumpFunc extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        try (PrintWriter out = new PrintWriter(args[0])) {
            DecompInterface dec = new DecompInterface();
            dec.openProgram(currentProgram);
            for (int i = 1; i < args.length; i++) {
                Address a = toAddr(Long.parseLong(args[i].replace("0x", ""), 16));
                Function f = getFunctionContaining(a);
                out.println("==================== " + args[i] + " in " + (f == null ? "<no function>" : f.getName() + " @ " + f.getEntryPoint()));
                if (f != null) {
                    for (ghidra.program.model.symbol.Reference ref : getReferencesTo(f.getEntryPoint())) {
                        Function caller = getFunctionContaining(ref.getFromAddress());
                        out.println("  caller: " + ref.getFromAddress() + " " + ref.getReferenceType() + " in " + (caller == null ? "?" : caller.getName()));
                    }
                }
                if (f == null) {
                    Address s = a.subtract(0x40);
                    InstructionIterator it = currentProgram.getListing().getInstructions(s, true);
                    for (int n = 0; n < 48 && it.hasNext(); n++) {
                        Instruction ins = it.next();
                        out.println("  " + ins.getAddress() + "  " + ins);
                    }
                    continue;
                }
                InstructionIterator it = currentProgram.getListing().getInstructions(f.getBody(), true);
                while (it.hasNext()) {
                    Instruction ins = it.next();
                    out.println("  " + ins.getAddress() + (ins.getAddress().equals(a) ? " >>" : "   ") + ins);
                }
                DecompileResults r = dec.decompileFunction(f, 60, monitor);
                if (r != null && r.getDecompiledFunction() != null) {
                    out.println("---- decompiled ----");
                    out.println(r.getDecompiledFunction().getC());
                }
            }
        }
    }
}
