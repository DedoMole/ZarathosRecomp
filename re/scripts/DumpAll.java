// Dumps every function of the current program: disassembly + decompiled C.
// Usage (headless): -postScript DumpAll.java <outfile>
// @category GhostRiderPort

import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;

import java.io.PrintWriter;

public class DumpAll extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        try (PrintWriter out = new PrintWriter(args[0])) {
            DecompInterface dec = new DecompInterface();
            dec.openProgram(currentProgram);
            FunctionIterator functions = currentProgram.getFunctionManager().getFunctions(true);
            while (functions.hasNext()) {
                Function f = functions.next();
                out.println("==================== " + f.getName() + " @ " + f.getEntryPoint());
                for (ghidra.program.model.symbol.Reference ref : getReferencesTo(f.getEntryPoint())) {
                    Function caller = getFunctionContaining(ref.getFromAddress());
                    out.println("  caller: " + ref.getFromAddress() + " " + ref.getReferenceType() + " in " + (caller == null ? "?" : caller.getName()));
                }
                InstructionIterator it = currentProgram.getListing().getInstructions(f.getBody(), true);
                while (it.hasNext()) {
                    Instruction ins = it.next();
                    out.println("  " + ins.getAddress() + "   " + ins);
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
