# Decompiles the functions containing the given EE addresses (Ghidra headless, read-only project).
# Output: disassembly + C + callers of each function. The output is decompiled game code: keep it
# local (do not version it).
# usage: tools\ghidra_dump.ps1 -Out build\dump_x.txt 0x290C08 0x290DA8
#        (-Project <ghidra project dir> -ProjectName <name> -Program <program name in the project>)
param(
    [Parameter(Mandatory = $true)][string]$Out,
    [string]$Project = (Join-Path $PSScriptRoot "..\ghidra_project"),
    [string]$ProjectName = "GhostRider",
    [string]$Program = "SLES_543.17",
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Addresses
)
$root = Split-Path -Parent $PSScriptRoot
if (-not $env:GHIDRA_INSTALL_DIR) { throw "Set GHIDRA_INSTALL_DIR to your Ghidra 12.2 folder (JDK 25 in JAVA_HOME)." }
$env:GHIDRA_HEADLESS_MAXMEM = "6G"
$headless = Join-Path $env:GHIDRA_INSTALL_DIR "support\analyzeHeadless.bat"
$outPath = if ([System.IO.Path]::IsPathRooted($Out)) { $Out } else { Join-Path $root $Out }
New-Item -ItemType Directory -Force (Join-Path $root "build") | Out-Null
$log = Join-Path $root "build\ghidra_dump.log"
& $headless $Project $ProjectName -process $Program -noanalysis -readOnly `
    -scriptPath (Join-Path $root "re\scripts") -postScript DumpFunc.java $outPath @Addresses *> $log
if (Select-String -Path $log -Pattern "ERROR|Exception" -Quiet) {
    Select-String -Path $log -Pattern "ERROR|Exception" | Select-Object -First 5
}
"wrote $outPath"
