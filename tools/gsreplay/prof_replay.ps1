# Sampling profile of the GS replay in game mode (threaded + flip captures) from frame -From on,
# with every sampled source line per thread (PS2X_HOSTPROF_LINEDUMP) for prof_build.py.
# usage: prof_replay.ps1 [-Exe <gsreplay.exe>] [-Out <prefix>] [-Env "VAR=value;..."] [-Trace ...] [-From 5500]
#        writes <prefix>.txt (top functions per thread every 10 s, cumulative) and <prefix>_lines.txt
#        (the last block of each thread in it is the whole profile)
param(
    [string]$Exe = (Join-Path $PSScriptRoot "..\..\build\gsreplay\gsreplay.exe"),
    [string]$Out = (Join-Path $PSScriptRoot "..\..\build\gsreplay\out_check\gsprof"),
    [string]$Env = "",
    [string]$Trace = (Join-Path $PSScriptRoot "..\..\build\traces\combat.trace"),
    [int]$From = 5500
)
New-Item -ItemType Directory -Force (Split-Path -Parent $Out) | Out-Null
$env:PS2X_HOSTPROF = "10"
$env:PS2X_HOSTPROF_LINES = "1"
# the runtime appends to the line dump
Remove-Item "${Out}_lines.txt" -ErrorAction SilentlyContinue
$env:PS2X_HOSTPROF_LINEDUMP = "${Out}_lines.txt"
$pairs = @($Env.Split(";") | Where-Object { $_ -match "=" })
foreach ($p in $pairs) { $k, $v = $p.Split("=", 2); Set-Item -Path "Env:$($k.Trim())" -Value $v }
$t0 = Get-Date
& $Exe $Trace (Split-Path -Parent $Out) --threaded --flipcap --time --time-from $From --prof-from $From 2> "$Out.txt" | Out-Null
foreach ($p in $pairs) { $k = $p.Split("=", 2)[0]; Remove-Item -Path "Env:$($k.Trim())" -ErrorAction SilentlyContinue }
Remove-Item Env:PS2X_HOSTPROF, Env:PS2X_HOSTPROF_LINES, Env:PS2X_HOSTPROF_LINEDUMP -ErrorAction SilentlyContinue
"done {0:N0} s -> $Out.txt, ${Out}_lines.txt" -f ((Get-Date) - $t0).TotalSeconds
