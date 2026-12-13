# Measures how long the native build takes to reach the first menu (first BinkOpen of the menu
# background: the main menu, FMVN.BIK, since the language screen is skipped; the language menu
# with GR_LANGSELECT=1), then keeps running a few seconds and stops the game.
param(
    [string]$Tag = "timing",
    [int]$TimeoutSeconds = 720,
    [int]$ExtraSeconds = 20,
    # another build of the runner (A/B comparisons); default: the current build
    [string]$Exe = (Join-Path $PSScriptRoot "..\build\Release\ZarathosRecomp.exe"),
    # the ELF of your own copy of the game, and the folder the runner reads the disc files from
    [string]$Elf = (Join-Path $PSScriptRoot "..\game\SLES_543.17"),
    [string]$GameDir = (Join-Path $PSScriptRoot "..\game"),
    # logs (<Tag>.out.txt / <Tag>.err.txt) and frame dumps (frames_<Tag>)
    [string]$WorkDir = (Join-Path $PSScriptRoot "..\build\runs"),
    # close the window instead of killing the process, so the runtime exits normally and writes
    # what it writes at exit (e.g. PS2X_VU1_RECORD); killed anyway after 60 s
    [switch]$Graceful
)
$exe = $Exe
New-Item -ItemType Directory -Force $WorkDir | Out-Null
$log = Join-Path $WorkDir $Tag
$frames = Join-Path $WorkDir "frames_$Tag"
New-Item -ItemType Directory -Force $frames | Out-Null
$env:PS2X_FRAME_DUMP = $frames
$start = Get-Date
$p = Start-Process -FilePath $exe -ArgumentList "`"$Elf`"" -WorkingDirectory $GameDir -RedirectStandardOutput "$log.out.txt" -RedirectStandardError "$log.err.txt" -PassThru
$menuAt = $null
while (-not $p.HasExited) {
    Start-Sleep -Milliseconds 500
    $elapsed = ((Get-Date) - $start).TotalSeconds
    if (-not $menuAt -and (Select-String -Path "$log.err.txt" -Pattern "bink-trace\] BinkOpen\(" -Quiet)) {
        $menuAt = $elapsed
        "menu reached after {0:N1} s" -f $menuAt
    }
    if ($menuAt -and $elapsed -ge $menuAt + $ExtraSeconds) { break }
    if ($elapsed -ge $TimeoutSeconds) { "timeout after $TimeoutSeconds s"; break }
}
if (-not $p.HasExited -and $Graceful) {
    $null = $p.CloseMainWindow()
    if ($p.WaitForExit(60000)) { "closed normally" } else { "did not exit in 60 s, killing" }
}
if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force }
Remove-Item Env:PS2X_FRAME_DUMP -ErrorAction SilentlyContinue
$last = Get-ChildItem $frames -Filter *.bmp | Sort-Object Name | Select-Object -Last 1
if ($last) { "last frame: $($last.FullName)" }
# With PS2X_SCHED_STATS=1: game frames per second (DISPFB flips) in the last 5-second windows.
$flips = Select-String -Path "$log.err.txt" -Pattern "flips/s=([0-9.]+)" | Select-Object -Last 4 | ForEach-Object { $_.Matches[0].Groups[1].Value }
if ($flips) { "game fps (last windows): " + ($flips -join ", ") }
