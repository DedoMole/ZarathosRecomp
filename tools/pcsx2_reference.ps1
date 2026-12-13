# Boots the original game in the user's PCSX2 and captures the game window a few times
# (PrintWindow, no input is sent), to get reference images for the native port.
param(
    [Parameter(Mandatory = $true)][string]$Iso,
    [Parameter(Mandatory = $true)][string]$Pcsx2Exe,
    [string]$OutDir = (Join-Path $PSScriptRoot "..\build\reference"),
    [int[]]$Seconds = @(30, 45, 60, 75, 90)
)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class Win {
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr hdc, uint flags);
    [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr hwnd, out RECT r);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr p);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, System.Text.StringBuilder s, int n);
    public delegate bool EnumProc(IntPtr h, IntPtr p);
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
}
"@
New-Item -ItemType Directory -Force $OutDir | Out-Null
$p = Start-Process -FilePath $Pcsx2Exe -ArgumentList @("-batch", "-nofullscreen", "--", "`"$Iso`"") -PassThru
$start = Get-Date
foreach ($s in $Seconds) {
    while (((Get-Date) - $start).TotalSeconds -lt $s) { Start-Sleep -Milliseconds 500 }
    $wins = New-Object System.Collections.ArrayList
    [Win]::EnumWindows({ param($h, $x) $wpid = 0; [void][Win]::GetWindowThreadProcessId($h, [ref]$wpid); if ($wpid -eq $p.Id -and [Win]::IsWindowVisible($h)) { [void]$wins.Add($h) }; return $true }, [IntPtr]::Zero) | Out-Null
    $best = $null; $bestArea = 0
    foreach ($h in $wins) {
        $r = New-Object Win+RECT; [void][Win]::GetClientRect($h, [ref]$r)
        $area = ($r.Right - $r.Left) * ($r.Bottom - $r.Top)
        if ($area -gt $bestArea) { $bestArea = $area; $best = $h; $bestRect = $r }
    }
    if ($best -eq $null) { "t=$s no window"; continue }
    $w = $bestRect.Right - $bestRect.Left; $hgt = $bestRect.Bottom - $bestRect.Top
    $bmp = New-Object System.Drawing.Bitmap $w, $hgt
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $hdc = $g.GetHdc(); [void][Win]::PrintWindow($best, $hdc, 3); $g.ReleaseHdc($hdc); $g.Dispose()
    $sb = New-Object System.Text.StringBuilder 256; [void][Win]::GetWindowText($best, $sb, 256)
    $file = Join-Path $OutDir ("pcsx2_t{0:D3}.png" -f $s)
    $bmp.Save($file, [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
    "t=$s ${w}x${hgt} '$($sb.ToString())' -> $file"
}
Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
