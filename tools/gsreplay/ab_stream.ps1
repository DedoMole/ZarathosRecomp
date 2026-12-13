# A/B of GS options on the replay in streaming mode (the GS queue kept full, like a GS-bound scene
# in the game): wall ms per frame from frame -From to the end, each configuration in turn, -Rounds
# times (alternating, so thermal/power drift hits every side alike; even rounds in reverse order).
# -Mode flipcap (default): each flip queues its capture like the game (--flipcap); nolatch: no
# presentation at all (--nolatch), the GS commands alone.
# A configuration is "NAME=VALUE;NAME2=VALUE2" (empty string = defaults), optionally prefixed with
# "<exe path>|" to compare builds.
# -PauseSeconds: idle time before each run (2026-12-07). A laptop CPU can drop its clock after a few
# minutes of all-core load, so back-to-back runs got slower as the series went on (here 14-15
# ms/frame -> 18-19 ms/frame for both builds); a pause lets every run start from the same state.
# usage: ab_stream.ps1 -Configs "", "PS2X_GS_OVERLAP=1" [-Rounds 2] [-Mode flipcap|nolatch]
#        [-Trace ...combat.trace] [-From 5500] [-Exe ...] [-PauseSeconds 0]
param(
    [Parameter(Mandatory = $true)][AllowEmptyString()][string[]]$Configs,
    [int]$Rounds = 2,
    [string]$Trace = (Join-Path $PSScriptRoot "..\..\build\traces\combat.trace"),
    [int]$From = 5500,
    [string]$Exe = (Join-Path $PSScriptRoot "..\..\build\gsreplay\gsreplay.exe"),
    [ValidateSet("flipcap", "nolatch")][string]$Mode = "flipcap",
    [int]$PauseSeconds = 0,
    # scratch output of the replays
    [string]$OutDir = (Join-Path $PSScriptRoot "..\..\build\gsreplay\out_check")
)
$o = $OutDir
New-Item -ItemType Directory -Force $o | Out-Null
$results = @()
for ($r = 1; $r -le $Rounds; $r++) {
    # even rounds run the configurations in reverse order: the machine warms up during a round,
    # and a fixed order would always hand the warmest part of it to the last configurations
    # (a copy: @() keeps the same array in PowerShell 5.1, and Reverse works in place)
    $order = [string[]]$Configs.Clone()
    if ($r % 2 -eq 0) { [array]::Reverse($order) }
    foreach ($cfg in $order) {
        $exeRun = $Exe
        $spec = $cfg
        if ($cfg -match "\|") { $exeRun, $spec = $cfg.Split("|", 2) }
        $pairs = @($spec.Split(";") | Where-Object { $_ -match "=" } | ForEach-Object { $k, $v = $_.Split("=", 2); [pscustomobject]@{ Name = $k.Trim(); Value = $v } })
        foreach ($p in $pairs) { Set-Item -Path "Env:$($p.Name)" -Value $p.Value }
        if ($PauseSeconds -gt 0) { Start-Sleep -Seconds $PauseSeconds }
        $line = & $exeRun $Trace $o --threaded "--$Mode" --time --time-from $From 2>&1 | Select-String -Pattern "stream from frame" | ForEach-Object { $_.Line }
        foreach ($p in $pairs) { Remove-Item -Path "Env:$($p.Name)" -ErrorAction SilentlyContinue }
        $ms = if ($line -match "([0-9.]+) ms/frame wall") { [double]$Matches[1] } else { [double]::NaN }
        $label = if ($cfg) { $cfg } else { "(defaults)" }
        $results += [pscustomobject]@{ Round = $r; Config = $label; Ms = $ms }
        "{0} {1,-40} {2,7:N2} ms/frame" -f $r, $label, $ms
    }
}
"--- mean per configuration"
foreach ($cfg in $Configs) {
    $label = if ($cfg) { $cfg } else { "(defaults)" }
    $rows = @($results | Where-Object { $_.Config -eq $label })
    "{0,-40} {1,7:N2} ms/frame" -f $label, ($rows | Measure-Object Ms -Average).Average
}
