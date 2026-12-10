@echo off
REM 构建 WPF 桌面端（需要 .NET 8 SDK）
setlocal
cd /d "%~dp0wpf"

dotnet build MusicSplit.Desktop\MusicSplit.Desktop.csproj -c Release -v minimal
if errorlevel 1 (
    echo.
    echo  [错误] 构建失败。
    pause
    exit /b 1
)

echo.
echo  输出目录: %CD%\MusicSplit.Desktop\bin\Release\net8.0-windows\
echo.
start "" "MusicSplit.Desktop\bin\Release\net8.0-windows"
endlocal