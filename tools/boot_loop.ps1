# Boots the game N times up to the point where the first RenderWare Audio wave command (RWA 0x7)
# follows the output-open command 0x32, and reports the runs that hung there (the sporadic boot
# hang: EE asleep after RWA 0x32, 2026-12-01) and the runs where a handler woke the thread it ran
# on ("[ee] wakeup of thread ... counted"). Each run is killed as soon as it passes that point.
# usage: boot_loop.ps1 [-Runs 20] [-TimeoutSeconds 40] [-Exe <runner>] [-Elf ...] [-GameDir ...] [-WorkDir ...]
param(
    [int]$Runs = 20,
    [int]$TimeoutSeconds = 40,
    [string]$Exe = (Join-Path $PSScriptRoot "..\build\Release\ZarathosRecomp.exe"),
    # the ELF of your own copy of the game, and the folder the runner reads the disc files from
    [string]$Elf = (Join-Path $PSScriptRoot "..\game\SLES_543.17"),
    [string]$GameDir = (Join-Path $PSScriptRoot "..\game"),
    # logs of the runs that did not pass (bootloop_<n>.out.txt / .err.txt)
    [string]$WorkDir = (Join-Path $PSScriptRoot "..\build\runs")
)
New-Item -ItemType Directory -Force $WorkDir | Out-Null
$results = @()
for ($i = 1; $i -le $Runs; $i++) {
    $log = Join-Path $WorkDir "bootloop_$i"
    Remove-Item "$log.err.txt", "$log.out.txt" -ErrorAction SilentlyContinue
    $start = Get-Date
    $p = Start-Process -FilePath $Exe -ArgumentList "`"$Elf`"" -WorkingDirectory $GameDir `
        -RedirectStandardOutput "$log.out.txt" -RedirectStandardError "$log.err.txt" -PassThru
    $passed = $false
    while (((Get-Date) - $start).TotalSeconds -lt $TimeoutSeconds -and -not $p.HasExited) {
        Start-Sleep -Milliseconds 500
        if (Select-String -Path "$log.err.txt" -Pattern "RWA command 0x7 " -Quiet) { $passed = $true; break }
    }
    $secs = [math]::Round(((Get-Date) - $start).TotalSeconds, 1)
    if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force }
    $counted = (Select-String -Path "$log.err.txt" -Pattern "\[ee\] wakeup of thread" | Measure-Object).Count
    $results += [pscustomobject]@{ Run = $i; Passed = $passed; Seconds = $secs; HandlerWakeups = $counted }
    if ($passed) { Remove-Item "$log.err.txt", "$log.out.txt" -ErrorAction SilentlyContinue }
}
$results | Format-Table -AutoSize | Out-String -Width 120
"passed: " + @($results | Where-Object Passed).Count + " of $Runs; runs with a counted handler wakeup: " + @($results | Where-Object { $_.HandlerWakeups -gt 0 }).Count
