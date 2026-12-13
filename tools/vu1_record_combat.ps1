# Records the VU1/VU0 block variants that still run in the interpreter while the player fights in
# the first level (combat_pad.ps1 loop from 108 s), for tools/vu1gen: the recorder only sees block
# entries without a compiled variant, so a run with the current build records exactly what is
# missing. Optionally also dumps VU1 calls (PS2X_VU1_DUMP) from -DumpAfter seconds on, to check the
# regenerated blocks with vu1replay --check.
# usage: vu1_record_combat.ps1 -Tag vu1rec5 -Out build\vu1_blocks_lvl5.txt
#        [-ExtraSeconds 400] [-DumpDir build\vu1dump_combat -DumpAfter 260 -DumpCount 3000] [-Air]
param(
    [Parameter(Mandatory = $true)][string]$Tag,
    [Parameter(Mandatory = $true)][string]$Out,
    [int]$ExtraSeconds = 400,
    [string]$DumpDir = "",
    [double]$DumpAfter = 260,
    [int]$DumpCount = 3000,
    [string]$Exe = (Join-Path $PSScriptRoot "..\build\Release\ZarathosRecomp.exe"),
    # logs and frame dumps (time_to_menu.ps1 -WorkDir)
    [string]$WorkDir = (Join-Path $PSScriptRoot "..\build\runs"),
    # air-combo cycles between the ground ones (Get-CombatPadEvents -Air)
    [switch]$Air
)
. (Join-Path $PSScriptRoot "combat_pad.ps1")
$events = @("32:DOWN", "35:DOWN", "38:UP", "41:UP", "44:CROSS", "50:CROSS", "88:START", "92:CROSS", "96:START:700", "101:TRIANGLE")
$events += Get-CombatPadEvents -From 108 -To ($ExtraSeconds + 20) -Air:$Air
$env:PS2X_PAD_SCRIPT = $events -join ","
$env:PS2X_SCHED_STATS = "1"
$env:PS2X_VU1_RECORD = $Out
if ($DumpDir) {
    New-Item -ItemType Directory -Force $DumpDir | Out-Null
    $env:PS2X_VU1_DUMP = $DumpDir
    $env:PS2X_VU1_DUMP_AFTER = Format-PadTime $DumpAfter
    $env:PS2X_VU1_DUMP_COUNT = "$DumpCount"
}
"pad events: $($events.Count)"
& (Join-Path $PSScriptRoot "time_to_menu.ps1") -Tag $Tag -TimeoutSeconds 720 -ExtraSeconds $ExtraSeconds -Graceful -Exe $Exe -WorkDir $WorkDir
Remove-Item Env:PS2X_PAD_SCRIPT, Env:PS2X_SCHED_STATS, Env:PS2X_VU1_RECORD, Env:PS2X_VU1_DUMP, Env:PS2X_VU1_DUMP_AFTER, Env:PS2X_VU1_DUMP_COUNT -ErrorAction SilentlyContinue
Select-String -Path (Join-Path $WorkDir "$Tag.err.txt") -Pattern "^\[rec\]" | ForEach-Object { $_.Line }
