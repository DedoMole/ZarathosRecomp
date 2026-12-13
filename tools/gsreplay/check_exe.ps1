# usage: check_exe.ps1 [-Exe <gsreplay.exe>] [-Tag <name>] [-Env "VAR=value;..."] [-Skip menu,game93,gamefix,combat,cap93,capcombat]
#        [-TraceDir <traces>] [-BaseDir <baselines>]
# Checks an already built gsreplay against every baseline (2026-12-07): the VRAM hashes of
# menu49 (serial), game93, gamefix and combat (threaded), and the hash of each captured frame in the
# game's presentation mode (--flipcap --caphash) for game93 and combat. Prints one line per check
# ("diffs 0" = identical) with its wall time. The baselines are the --hash / --caphash outputs of a
# reference build: hash_base.txt (menu49), hash93_base.txt, hash_gamefix_base.txt, hash_combat_base.txt,
# cap_game93_base.txt and cap_combat_base.txt; the traces are PS2X_GS_TRACE recordings of your own runs.
param([string]$Exe = (Join-Path $PSScriptRoot '..\..\build\gsreplay\gsreplay.exe'), [string]$Tag = 'check', [string]$Env = '',
      [string[]]$Skip = @(),
      [string]$TraceDir = (Join-Path $PSScriptRoot '..\..\build\traces'),
      [string]$BaseDir = (Join-Path $PSScriptRoot '..\..\build\gsreplay\base'),
      [string]$OutDir = (Join-Path $PSScriptRoot '..\..\build\gsreplay\out_check'))
$o = $OutDir
$base = $BaseDir
$tr = $TraceDir
if (-not (Test-Path $o)) { New-Item -ItemType Directory -Force $o | Out-Null }
foreach ($kv in ($Env -split ';')) { if ($kv -match '^\s*(\w+)=(.*)$') { Set-Item -Path "env:$($Matches[1])" -Value $Matches[2] } }

function Compare-Base($new, $ref)
{
    if (-not (Test-Path $new)) { return 'no output' }
    $a = Get-Content $new
    $c = Get-Content $ref
    "lines $($a.Count)/$($c.Count) diffs " + (Compare-Object $a $c -SyncWindow 0 | Measure-Object).Count
}

function Run-Check($name, $trace, [string[]]$extra, $out, $ref)
{
    if ($Skip -contains $name) { return }
    if (Test-Path $out) { Remove-Item $out }
    $t = Get-Date
    & $Exe $trace $o @extra 2>&1 | Out-Null
    "{0,-10} {1}  ({2:N0} s)" -f $name, (Compare-Base $out $ref), ((Get-Date) - $t).TotalSeconds
}

"exe $Exe  env '$Env'"
Run-Check 'menu49' "$tr\menu49.trace" @('--hash', "$o\menu_$Tag.txt") "$o\menu_$Tag.txt" "$base\hash_base.txt"
Run-Check 'game93' "$tr\game93.trace" @('--threaded', '--hash', "$o\game93_$Tag.txt") "$o\game93_$Tag.txt" "$base\hash93_base.txt"
Run-Check 'gamefix' "$tr\gamefix.trace" @('--threaded', '--hash', "$o\gamefix_$Tag.txt") "$o\gamefix_$Tag.txt" "$base\hash_gamefix_base.txt"
Run-Check 'combat' "$tr\combat.trace" @('--threaded', '--hash', "$o\combat_$Tag.txt") "$o\combat_$Tag.txt" "$base\hash_combat_base.txt"
Run-Check 'cap93' "$tr\game93.trace" @('--threaded', '--flipcap', '--caphash', "$o\cap93_$Tag.txt") "$o\cap93_$Tag.txt" "$base\cap_game93_base.txt"
Run-Check 'capcombat' "$tr\combat.trace" @('--threaded', '--flipcap', '--caphash', "$o\capcombat_$Tag.txt") "$o\capcombat_$Tag.txt" "$base\cap_combat_base.txt"
