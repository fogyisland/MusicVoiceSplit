param(
    [string]$Exe = "E:\ToolDevelop\MusicVoiceSplit\wpf\MusicSplit.Desktop\bin\Debug\net8.0-windows\MusicSplit.Desktop.exe",
    [string]$Out = "D:\Temp\opencode\shots\wpf.png",
    [int]$WaitMs = 3000
)

Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class WinShooter {
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
}
"@

$proc = Start-Process -FilePath $Exe -PassThru
Start-Sleep -Milliseconds $WaitMs

$proc.Refresh()
if ($proc.MainWindowHandle -eq 0) {
    Write-Error "窗口未创建，进程可能已退出：$($proc.ExitCode)"
    exit 1
}

[WinShooter]::ShowWindow($proc.MainWindowHandle, 5) | Out-Null
[WinShooter]::SetForegroundWindow($proc.MainWindowHandle) | Out-Null
Start-Sleep -Milliseconds 1200

$rect = New-Object WinShooter+RECT
[WinShooter]::GetWindowRect($proc.MainWindowHandle, [ref]$rect) | Out-Null
$width = $rect.Right - $rect.Left
$height = $rect.Bottom - $rect.Top
Write-Host "window ${width}x${height} at $($rect.Left),$($rect.Top)"

$bitmap = New-Object System.Drawing.Bitmap $width, $height
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$graphics.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bitmap.Size)
New-Item -ItemType Directory -Force -Path (Split-Path $Out) | Out-Null
$bitmap.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$graphics.Dispose()
$bitmap.Dispose()

Write-Host "saved $Out"
Write-Host "pid $($proc.Id)"
