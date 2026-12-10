param(
    [string]$Exe = "E:\ToolDevelop\MusicVoiceSplit\wpf\MusicSplit.Desktop\bin\Debug\net8.0-windows\MusicSplit.Desktop.exe",
    [string]$Out = "D:\Temp\opencode\shots\wpf.png",
    [int]$WaitMs = 4000,
    [int]$KeepPid = 0
)

Add-Type -AssemblyName System.Drawing

Add-Type @"
using System;
using System.Runtime.InteropServices;

public class Capture {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }

    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdcBlt, uint nFlags);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
}
"@

$proc = $null
if ($KeepPid -gt 0) {
    $proc = Get-Process -Id $KeepPid -ErrorAction SilentlyContinue
    if (-not $proc) { Write-Error "process not found: $KeepPid"; exit 1 }
} else {
    $proc = Start-Process -FilePath $Exe -PassThru
    Start-Sleep -Milliseconds $WaitMs
}

$proc.Refresh()
if ($proc.HasExited) {
    Write-Error "process exited with code $($proc.ExitCode)"
    exit 1
}
if ($proc.MainWindowHandle -eq 0) {
    Write-Error "main window handle is 0"
    exit 1
}

$hwnd = $proc.MainWindowHandle
Write-Host "hwnd=$hwnd visible=$([Capture]::IsWindowVisible($hwnd))"

[Capture]::ShowWindow($hwnd, 9) | Out-Null
[Capture]::SetForegroundWindow($hwnd) | Out-Null
Start-Sleep -Milliseconds 1500

$rect = New-Object Capture+RECT
[Capture]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
$width = $rect.Right - $rect.Left
$height = $rect.Bottom - $rect.Top
if ($width -le 0 -or $height -le 0) { Write-Error "bad size ${width}x${height}"; exit 1 }
Write-Host "rect ${width}x${height} at $($rect.Left),$($rect.Top)"

$bitmap = New-Object System.Drawing.Bitmap $width, $height
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$hdc = $graphics.GetHdc()
$ok = [Capture]::PrintWindow($hwnd, $hdc, 2)
$graphics.ReleaseHdc($hdc)
Write-Host "PrintWindow=$ok"
$graphics.Dispose()

New-Item -ItemType Directory -Force -Path (Split-Path $Out) | Out-Null
$bitmap.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bitmap.Dispose()
Write-Host "saved $Out"
Write-Host "pid $($proc.Id)"
