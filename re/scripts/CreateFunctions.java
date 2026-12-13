// Disassembles and creates functions at the addresses listed in a text file (one "name@0xADDR"
// or "0xADDR" per line), in ascending order, skipping addresses that already fall inside a function
// body (so early returns in the middle of a function do not split it).
// Usage (headless): -postScript CreateFunctions.java <listfile> <reportfile>
// @category GhostRiderPort

import ghidra.app.cmd.disassemble.DisassembleCommand;
import ghidra.app.cmd.function.CreateFunctionCmd;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressSet;
import ghidra.program.model.listing.Function;

import java.io.PrintWriter;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

public class CreateFunctions extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        List<Long> addrs = new ArrayList<>();
        for (String line : Files.readAllLines(Paths.get(args[0]))) {
            line = line.trim();
            if (line.isEmpty()) continue;
            int at = line.indexOf('@');
            String hex = (at >= 0 ? line.substring(at + 1) : line).replace("0x", "").replace("0X", "");
            addrs.add(Long.parseLong(hex, 16));
        }
        Collections.sort(addrs);
        int created = 0, inside = 0, failed = 0;
        try (PrintWriter rep = new PrintWriter(args[1])) {
            for (long v : addrs) {
                Address a = toAddr(v);
                Function existing = getFunctionContaining(a);
                if (existing != null) {
                    inside++;
                    rep.printf("inside %08X %s%n", v, existing.getName());
                    continue;
                }
                if (getInstructionAt(a) == null) {
                    DisassembleCommand dis = new DisassembleCommand(new AddressSet(a), null, true);
                    dis.applyTo(currentProgram, monitor);
                }
                CreateFunctionCmd cmd = new CreateFunctionCmd(a);
                if (cmd.applyTo(currentProgram, monitor) && getFunctionAt(a) != null) {
                    created++;
                    rep.printf("created %08X %s size=%d%n", v, getFunctionAt(a).getName(), getFunctionAt(a).getBody().getNumAddresses());
                } else {
                    failed++;
                    rep.printf("failed %08X %s%n", v, cmd.getStatusMsg());
                }
            }
            rep.printf("TOTAL created=%d inside=%d failed=%d%n", created, inside, failed);
        }
        println("CreateFunctions: created=" + created + " inside=" + inside + " failed=" + failed);
    }
}
