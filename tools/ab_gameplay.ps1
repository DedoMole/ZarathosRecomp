# A/B of two runner builds in the first level: alternates A, B, A, B ... with the same scripted
# input (menu -> difficulty -> skip the intro video -> level) and reports the game frames per
# second (DISPFB flips, PS2X_SCHED_STATS) of the gameplay windows of each run. Alternating keeps
# the machine's thermal state from favouring one side.
# -EnvA / -EnvB: environment variables for one side only, "NAME=VALUE;NAME2=VALUE2" (e.g. the same
# executable with -EnvB "PS2X_GS_LANES=6"). A run whose windows are all 0 fps (hung at boot) is
# shown but left out of the mean.
# -Combat: from 108 s on the player walks, attacks, blocks, shoots, jumps and uses the powers in a
# 6-second loop (PAL controls: SQUARE light, TRIANGLE heavy, L2 chain attack, R1 block (held), R2
# shotgun, CROSS jump / double jump, CIRCLE grab / penance stare, L1 retribution), and the run lasts
# until ~250 s. The first enemies reach a player who stands still ~45 s into the level; the default
# run (no -Combat) ends just before that. The mean is over the last -Windows five-second windows;
# EeMin is the slowest of them.
param(
    [Parameter(Mandatory = $true)][string]$ExeA,
    [Parameter(Mandatory = $true)][string]$ExeB,
    [int]$Rounds = 2,
    [string]$Tag = "ab",
    [string]$EnvA = "",
    [string]$EnvB = "",
    [switch]$Combat,
    # with -Combat: air-combo cycles between the ground ones (Get-CombatPadEvents -Air)
    [switch]$Air,
    [int]$ExtraSeconds = 0,
    [int]$Windows = 0,
    # logs and frame dumps of each run (time_to_menu.ps1 -WorkDir)
    [string]$WorkDir = (Join-Path $PSScriptRoot "..\build\runs")
)
$script = Join-Path $PSScriptRoot "time_to_menu.ps1"
. (Join-Path $PSScriptRoot "combat_pad.ps1")
$env:PS2X_SCHED_STATS = "1"
# START held at 96 s skips the intro video even when its timing shifts; TRIANGLE closes the pause
# menu if that START opened it (in the level it is just one attack). Check frames_<tag> of both sides.
$padEvents = @("32:DOWN", "35:DOWN", "38:UP", "41:UP", "44:CROSS", "50:CROSS", "88:START", "92:CROSS", "96:START:700", "101:TRIANGLE")
if ($ExtraSeconds -le 0) { $ExtraSeconds = if ($Combat) { 230 } else { 128 } }
if ($Combat) {
    # the input lasts as long as the run (260 s with the default 230): a longer run (-ExtraSeconds
    # 420, to reach the demon fight after the mid-level cinematic) keeps fighting instead of standing still
    $padEvents += Get-CombatPadEvents -From 108 -To ([math]::Max(260, $ExtraSeconds + 30)) -Air:$Air
}
# combat: the last 80 s (enemies arrive at ~170 s); otherwise the last 30 s
if ($Windows -le 0) { $Windows = if ($Combat) { 16 } else { 6 } }
$env:PS2X_PAD_SCRIPT = $padEvents -join ","
function Get-EnvPairs([string]$spec) {
    $spec.Split(";") | Where-Object { $_ -match "=" } | ForEach-Object {
        $k, $v = $_.Split("=", 2)
        [pscustomobject]@{ Name = $k.Trim(); Value = $v }
    }
}
$results = @()
for ($r = 1; $r -le $Rounds; $r++) {
    foreach ($side in "A", "B") {
        $exe = if ($side -eq "A") { $ExeA } else { $ExeB }
        $pairs = @(Get-EnvPairs $(if ($side -eq "A") { $EnvA } else { $EnvB }))
        foreach ($p in $pairs) { Set-Item -Path "Env:$($p.Name)" -Value $p.Value }
        $runTag = "${Tag}_${side}$r"
        & $script -Tag $runTag -TimeoutSeconds ($ExtraSeconds + 120) -ExtraSeconds $ExtraSeconds -Exe $exe -WorkDir $WorkDir | Out-Null
        foreach ($p in $pairs) { Remove-Item -Path "Env:$($p.Name)" -ErrorAction SilentlyContinue }
        # gameplay windows: the last five-second windows (the level is reached at ~100 s)
        $lines = Select-String -Path (Join-Path $WorkDir "$runTag.err.txt") -Pattern " flips/s=([0-9.]+)" | Select-Object -Last $Windows
        $flips = $lines | ForEach-Object { [double]$_.Matches[0].Groups[1].Value }
        # eeflips/s (builds from 2026-11-30 on): DISPFB writes the EE issued, i.e. frames the game
        # finished; flips/s counts VBlanks on which DISPFB changed
        $ee = $lines | ForEach-Object { if ($_.Line -match "eeflips/s=([0-9.]+)") { [double]$Matches[1] } }
        # shown/s (builds from 2026-12-02 on): new game frames uploaded to the window, i.e. what the
        # player sees; present/s: uploads (VSync ticks the render loop caught, at most 60)
        $shown = $lines | ForEach-Object { if ($_.Line -match "shown/s=([0-9.]+)") { [double]$Matches[1] } }
        $present = $lines | ForEach-Object { if ($_.Line -match "present/s=([0-9.]+)") { [double]$Matches[1] } }
        # gapmax / hitches (builds from 2026-12-05 on): the longest time without a new frame on
        # screen in a window, and gaps of 100 ms or more (visible hitches)
        $gaps = $lines | ForEach-Object { if ($_.Line -match "gapmax=([0-9.]+)ms") { [double]$Matches[1] } }
        $hitchCounts = $lines | ForEach-Object { if ($_.Line -match "hitches=([0-9]+)") { [int]$Matches[1] } }
        $gapMax = if ($gaps) { ($gaps | Measure-Object -Maximum).Maximum } else { "" }
        $hitches = if ($hitchCounts) { ($hitchCounts | Measure-Object -Sum).Sum } else { "" }
        # window loop (builds from 2026-12-05 on): the slowest window's loop iterations per second
        # (0 = the window stopped updating) and the window states seen (m minimized, u not focused,
        # h hidden): a run whose window was minimized or covered does not measure the game
        $rloops = $lines | ForEach-Object { if ($_.Line -match "rloop/s=([0-9.]+)") { [double]$Matches[1] } }
        $rloopMin = if ($rloops) { ($rloops | Measure-Object -Minimum).Minimum } else { "" }
        $winStates = ($lines | ForEach-Object { if ($_.Line -match "win=([-a-z]{3})") { $Matches[1] } }) -join ""
        $win = (@("m", "u", "h") | Where-Object { $winStates.Contains($_) }) -join ""
        $avg = if ($flips) { ($flips | Measure-Object -Average).Average } else { 0 }
        $eeAvg = if ($ee) { [math]::Round(($ee | Measure-Object -Average).Average, 2) } else { "" }
        $eeMin = if ($ee) { ($ee | Measure-Object -Minimum).Minimum } else { "" }
        $shownAvg = if ($shown) { [math]::Round(($shown | Measure-Object -Average).Average, 2) } else { "" }
        $presentAvg = if ($present) { [math]::Round(($present | Measure-Object -Average).Average, 2) } else { "" }
        $hung = -not ($flips | Where-Object { $_ -gt 0 })
        # Average (flips/s) counts VBlanks on which DISPFB changed; when it falls clearly below
        # EeFlips, finished frames were dropped (two flips between vblanks)
        $drops = ($eeAvg -ne "") -and ($eeAvg - $avg -gt 1.0)
        $results += [pscustomobject]@{ Run = $runTag; Side = $side; Windows = ($flips -join " "); Average = [math]::Round($avg, 2); EeFlips = $eeAvg; EeMin = $eeMin; Shown = $shownAvg; Present = $presentAvg; GapMax = $gapMax; Hitches = $hitches; RloopMin = $rloopMin; Win = $win; Drops = $drops; Hung = $hung }
    }
}
Remove-Item Env:PS2X_SCHED_STATS, Env:PS2X_PAD_SCRIPT -ErrorAction SilentlyContinue
$results | Format-Table -AutoSize | Out-String -Width 220
foreach ($side in "A", "B") {
    $ok = @($results | Where-Object { $_.Side -eq $side -and -not $_.Hung })
    $avg = if ($ok.Count) { ($ok | Measure-Object Average -Average).Average } else { 0 }
    $eeOk = @($ok | Where-Object { $_.EeFlips -ne "" })
    $eeMean = if ($eeOk.Count) { [math]::Round(($eeOk | Measure-Object EeFlips -Average).Average, 2) } else { "?" }
    $shownOk = @($ok | Where-Object { $_.Shown -ne "" })
    $shownMean = if ($shownOk.Count) { [math]::Round(($shownOk | Measure-Object Shown -Average).Average, 2) } else { "?" }
    $hungCount = @($results | Where-Object { $_.Side -eq $side -and $_.Hung }).Count
    "$side mean fps: $([math]::Round($avg, 2)) (eeflips $eeMean, shown $shownMean)" + $(if ($hungCount) { " ($hungCount run(s) hung at boot, left out)" } else { "" })
}
