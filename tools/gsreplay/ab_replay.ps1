# A/B of gsreplay configurations on the level trace: runs each configuration in turn, Rounds times
# (alternating, so the machine's thermal/power drift hits every side alike), and prints the "wait
# for GS worker" time per frame of each run and the mean per configuration.
# A configuration is "<gsreplay folder name>|NAME=VALUE;NAME2=VALUE2" (folder under build\, e.g. from build_variant.bat),
# e.g. -Configs "gsreplay_rows|", "gsreplay_rows|PS2X_GS_LANE_ROWS=4"
param(
    [Parameter(Mandatory = $true)][string[]]$Configs,
    [int]$Rounds = 2,
    [string]$Trace = (Join-Path $PSScriptRoot "..\..\build\traces\gamefix.trace"),
    [int]$From = 4450,
    [string]$BuildDir = (Join-Path $PSScriptRoot "..\..\build")
)
$o = Join-Path $BuildDir "gsreplay\out_check"
New-Item -ItemType Directory -Force $o | Out-Null
$results = @()
for ($r = 1; $r -le $Rounds; $r++) {
    foreach ($cfg in $Configs) {
        $folder, $envSpec = $cfg.Split("|", 2)
        $pairs = @($envSpec.Split(";") | Where-Object { $_ -match "=" } | ForEach-Object { $k, $v = $_.Split("=", 2); [pscustomobject]@{ Name = $k.Trim(); Value = $v } })
        foreach ($p in $pairs) { Set-Item -Path "Env:$($p.Name)" -Value $p.Value }
        $line = & (Join-Path $BuildDir "$folder\gsreplay.exe") $Trace $o --threaded --time --time-from $From 2>&1 | Select-String -Pattern "from frame" | ForEach-Object { $_.Line }
        foreach ($p in $pairs) { Remove-Item -Path "Env:$($p.Name)" -ErrorAction SilentlyContinue }
        $ms = if ($line -match "wait for GS worker ([0-9.]+) ms") { [double]$Matches[1] } else { [double]::NaN }
        $submit = if ($line -match "submit ([0-9.]+) ms") { [double]$Matches[1] } else { [double]::NaN }
        $results += [pscustomobject]@{ Round = $r; Config = $cfg; WaitMs = $ms; SubmitMs = $submit }
        "{0} {1,-50} wait {2,7:N2} ms  submit {3,6:N2} ms" -f $r, $cfg, $ms, $submit
    }
}
"--- mean wait per configuration (submit = untouched frontend work, a gauge of the CPU speed)"
foreach ($cfg in $Configs) {
    $rows = @($results | Where-Object { $_.Config -eq $cfg })
    "{0,-50} {1,7:N2} ms  (submit {2,6:N2})" -f $cfg, ($rows | Measure-Object WaitMs -Average).Average, ($rows | Measure-Object SubmitMs -Average).Average
}
