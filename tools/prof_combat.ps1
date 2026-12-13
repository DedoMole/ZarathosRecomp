# Host profile of the first level in combat (combat_pad.ps1 loop from 108 s): PS2X_HOSTPROF sampling
# starts at -Delay seconds (enemies arrive at ~170 s) and the per-thread summary comes from
# prof_threads.py over the line dump. PS2X_HOSTPROF costs ~10-20% fps: use it for where the time
# goes, ab_gameplay.ps1 -Combat for how fast.
# -Air: air-combo cycles too (combat_pad.ps1 -Air); -Interval: report period in seconds (the line dump
# gets one cumulative block per thread per report: tools/prof_windows.py turns them into per-window shares).
# usage: prof_combat.ps1 -Tag prof_combat1 [-Delay 180] [-ExtraSeconds 260] [-Air] [-Interval 10] [-ExtraEnv "NAME=VALUE;..."]
param(
    [Parameter(Mandatory = $true)][string]$Tag,
    [int]$Delay = 180,
    [int]$ExtraSeconds = 260,
    [string]$ExtraEnv = "",
    [switch]$Air,
    [int]$Interval = 10,
    [string]$Exe = (Join-Path $PSScriptRoot "..\build\Release\ZarathosRecomp.exe"),
    # logs, frame dumps and the line dump (time_to_menu.ps1 -WorkDir)
    [string]$WorkDir = (Join-Path $PSScriptRoot "..\build\runs")
)
. (Join-Path $PSScriptRoot "combat_pad.ps1")
$events = @("32:DOWN", "35:DOWN", "38:UP", "41:UP", "44:CROSS", "50:CROSS", "88:START", "92:CROSS", "96:START:700", "101:TRIANGLE")
$events += Get-CombatPadEvents -From 108 -To ($ExtraSeconds + 20) -Air:$Air
New-Item -ItemType Directory -Force $WorkDir | Out-Null
$lineDump = Join-Path $WorkDir "${Tag}_lines.txt"
Remove-Item $lineDump -ErrorAction SilentlyContinue
$vars = @{
    PS2X_PAD_SCRIPT = $events -join ","; PS2X_SCHED_STATS = "1"; PS2X_HOSTPROF = "$Interval"; PS2X_HOSTPROF_DELAY = "$Delay"
    PS2X_HOSTPROF_LINES = "1"; PS2X_HOSTPROF_LINEDUMP = $lineDump
}
foreach ($pair in $ExtraEnv.Split(";") | Where-Object { $_ -match "=" }) { $k, $v = $pair.Split("=", 2); $vars[$k.Trim()] = $v }
foreach ($k in $vars.Keys) { Set-Item -Path "Env:$k" -Value $vars[$k] }
& (Join-Path $PSScriptRoot "time_to_menu.ps1") -Tag $Tag -TimeoutSeconds ($ExtraSeconds + 120) -ExtraSeconds $ExtraSeconds -Exe $Exe -WorkDir $WorkDir | Out-Null
foreach ($k in $vars.Keys) { Remove-Item -Path "Env:$k" -ErrorAction SilentlyContinue }
python (Join-Path $PSScriptRoot "prof_threads.py") $lineDump 3
$ee = Select-String -Path (Join-Path $WorkDir "$Tag.err.txt") -Pattern "eeflips/s=([0-9.]+)" | Select-Object -Last 12 | ForEach-Object { $_.Matches[0].Groups[1].Value }
"eeflips (last windows): " + ($ee -join " ")
