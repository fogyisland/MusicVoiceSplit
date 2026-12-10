param(
    [int]$KeepPid = 0,
    [string]$Exe = "E:\ToolDevelop\MusicVoiceSplit\wpf\MusicSplit.Desktop\bin\Debug\net8.0-windows\MusicSplit.Desktop.exe",
    [string]$Out = "D:\Temp\opencode\shots\wpf.png",
    [int]$WaitMs = 5000
)

Add-Type -AssemblyName System.Drawing

Add-Type @"
using System;
using System.Runtime.InteropServices;

public class Win {
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }

    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int x, int y, int cx, int cy, uint flags);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern IntPtr SetActiveWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool fAttach);
    [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
}
"@

if ($KeepPid -gt 0) {
    $proc = Get-Process -Id $KeepPid -ErrorAction SilentlyContinue
    if (-not $proc) { Write-Error "process not found: $KeepPid"; exit 1 }
} else {
    $proc = Start-Process -FilePath $Exe -PassThru
    Start-Sleep -Milliseconds $WaitMs
}

$proc.Refresh()
if ($proc.HasExited) { Write-Error "process exited: $($proc.ExitCode)"; exit 1 }
$hwnd = $proc.MainWindowHandle
if ($hwnd -eq 0) { Write-Error "no main window"; exit 1 }

$HWND_TOPMOST = [IntPtr](-1)
$SWP_NOSIZE = 0x0001
$SWP_NOMOVE = 0x0002
$SWP_SHOWWINDOW = 0x0040

[Win]::ShowWindow($hwnd, 9) | Out-Null
[Win]::SetWindowPos($hwnd, $HWND_TOPMOST, 0, 0, 0, 0, $SWP_NOMOVE -bor $SWP_NOSIZE -bor $SWP_SHOWWINDOW) | Out-Null

# AttachThreadInput trick to actually steal focus
$myThread = [Win]::GetCurrentThreadId()
$targetPid = 0
$targetThread = [Win]::GetWindowThreadProcessId($hwnd, [ref]$targetPid)
[Win]::AttachThreadInput($myThread, $targetThread, $true) | Out-Null
[Win]::BringWindowToTop($hwnd) | Out-Null
[Win]::SetForegroundWindow($hwnd) | Out-Null
[Win]::SetActiveWindow($hwnd) | Out-Null
[Win]::AttachThreadInput($myThread, $targetThread, $false) | Out-Null

Start-Sleep -Milliseconds 2000

$rect = New-Object Win+RECT
[Win]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
$width = $rect.Right - $rect.Left
$height = $rect.Bottom - $rect.Top
Write-Host "rect ${width}x${height} at $($rect.Left),$($rect.Top); foreground=$([Win]::GetForegroundWindow())"

$bitmap = New-Object System.Drawing.Bitmap $width, $height
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$graphics.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bitmap.Size)
$graphics.Dispose()

New-Item -ItemType Directory -Force -Path (Split-Path $Out) | Out-Null
$bitmap.Save($Out, [System.Drawing.Imaging.ImageFormat]::Png)
$bitmap.Dispose()

# release topmost
[Win]::SetWindowPos($hwnd, [IntPtr](-2), 0, 0, 0, 0, $SWP_NOMOVE -bor $SWP_NOSIZE) | Out-Null
Write-Host "saved $Out"
Write-Host "pid $($proc.Id)"
