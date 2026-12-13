# Decompiles every EE function of SLES_543.17 to C (Ghidra headless, read-only project
# -ProjectDir/-ProjectName, script re/scripts/DecompileAll.java), at below-normal priority.
# Output: <Out>\ee_00XX0000.c (64 KB of address space each), <Out>\index.csv, <Out>\decompile.log.
# The output is game-derived: keep it local (build/ is not versioned), never publish it.
# usage: tools\ghidra_decompile_all.ps1 [-Out build\decomp\raw] [-Threads 6] [-Timeout 90]
#        [-Ghidra <Ghidra install>] [-ProjectDir <project folder>] [-ProjectName GhostRider] [-Program SLES_543.17]
param(
    [string]$Out = (Join-Path $PSScriptRoot "..\build\decomp\raw"),
    [int]$Threads = 6,
    [int]$Timeout = 90,
    [string]$MaxMem = "3G",
    # Ghidra 12.x with the Emotion Engine extension (the folder with support\analyzeHeadless.bat),
    # and the project that holds the analyzed program
    [string]$Ghidra = $(if ($env:GHIDRA_INSTALL_DIR) { $env:GHIDRA_INSTALL_DIR } else { Join-Path $PSScriptRoot "ghidra" }),
    [string]$ProjectDir = (Join-Path $PSScriptRoot "..\ghidra_project"),
    [string]$ProjectName = "GhostRider",
    [string]$Program = "SLES_543.17"
)
$root = Split-Path -Parent $PSScriptRoot
if (-not $env:JAVA_HOME) { $env:JAVA_HOME = (Get-ChildItem "C:\Program Files\Eclipse Adoptium" -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -like "jdk-25*" } | Select-Object -First 1).FullName }
$env:GHIDRA_HEADLESS_MAXMEM = $MaxMem
$headless = Join-Path $Ghidra "support\analyzeHeadless.bat"
New-Item -ItemType Directory -Force $Out | Out-Null
$log = Join-Path $Out "decompile.log"
$started = Get-Date
$argList = @("`"$ProjectDir`"", $ProjectName, "-process", $Program, "-noanalysis", "-readOnly",
    "-scriptPath", "`"$(Join-Path $root 're\scripts')`"", "-postScript", "DecompileAll.java", "`"$Out`"", "$Threads", "$Timeout")
$p = Start-Process -FilePath $headless -ArgumentList $argList -PassThru -NoNewWindow -RedirectStandardOutput $log -RedirectStandardError "$log.err"
try { $p.PriorityClass = 'BelowNormal' } catch {}
# The .bat starts java, and java starts one decompiler process per thread: keep them all below normal.
while (-not $p.HasExited) {
    Get-Process -Name java, decompile -ErrorAction SilentlyContinue |
        Where-Object { $_.StartTime -ge $started -and $_.PriorityClass -ne 'BelowNormal' } |
        ForEach-Object { try { $_.PriorityClass = 'BelowNormal' } catch {} }
    Start-Sleep -Seconds 5
}
"exit $($p.ExitCode) after $([int]((Get-Date) - $started).TotalSeconds) s"
Select-String -Path $log -Pattern "DecompileAll: done|ERROR|Exception" | Select-Object -First 8 | ForEach-Object { $_.Line }
