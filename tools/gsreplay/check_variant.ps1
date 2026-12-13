# usage: check_variant.ps1 <name> [-Stats]
# Builds build\gsreplay_<name> (build_variant.bat) from the current runtime sources, checks the VRAM hashes of
# menu49 (serial), game93 (threaded) and gamefix (threaded, timed from frame 4450) against the
# baselines, and prints the timing line.
param([Parameter(Mandatory = $true)][string]$Name, [string]$Defines = "", [switch]$SkipMenu, [switch]$SkipGame93,
      [string]$TraceDir = (Join-Path $PSScriptRoot "..\..\build\traces"),
      [string]$BaseDir = (Join-Path $PSScriptRoot "..\..\build\gsreplay\base"))
$b = Join-Path $PSScriptRoot "build_variant.bat"
$dir = Join-Path $PSScriptRoot "..\..\build\gsreplay_$Name"
$t0 = Get-Date
cmd /c "`"$b`" $dir $Defines" 2>$null
"build exit=$LASTEXITCODE {0:N0} s" -f ((Get-Date) - $t0).TotalSeconds
Select-String -Path "$dir\build.log" -Pattern " error |error C|warning C" | Select-Object -First 8 | ForEach-Object { $_.Line }
if (-not (Test-Path "$dir\gsreplay.exe")) { "no exe"; exit 1 }
$o = Join-Path $PSScriptRoot "..\..\build\gsreplay\out_check"
New-Item -ItemType Directory -Force $o | Out-Null
function Compare-Base($new, $base) { $a = Get-Content $new; $c = Get-Content $base; "lines $($a.Count)/$($c.Count) diffs " + (Compare-Object $a $c -SyncWindow 0 | Measure-Object).Count }
if (-not $SkipMenu) {
    & "$dir\gsreplay.exe" "$TraceDir\menu49.trace" $o --hash "$o\menu_$Name.txt" 2>&1 | Out-Null
    "menu49 $Name vs baseline: " + (Compare-Base "$o\menu_$Name.txt" "$BaseDir\hash_base.txt")
}
if (-not $SkipGame93) {
    & "$dir\gsreplay.exe" "$TraceDir\game93.trace" $o --threaded --hash "$o\game93_$Name.txt" 2>&1 | Out-Null
    "game93 $Name vs baseline: " + (Compare-Base "$o\game93_$Name.txt" "$BaseDir\hash93_base.txt")
}
& "$dir\gsreplay.exe" "$TraceDir\gamefix.trace" $o --threaded --time --time-from 4450 --hash "$o\gamefix_$Name.txt" 2>&1 | Select-String -Pattern "from frame" | ForEach-Object { $_.Line }
"gamefix $Name vs baseline: " + (Compare-Base "$o\gamefix_$Name.txt" "$BaseDir\hash_gamefix_base.txt")

