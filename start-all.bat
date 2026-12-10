@echo off
REM ============================================================
REM  MusicSplit 一键启动（Windows）
REM  用法: start-all.bat [引擎端口] [网关端口]   默认 8710 / 8711
REM  依次启动：分离引擎（Python）→ 网关与 Web 控制台（Node）
REM ============================================================
setlocal
cd /d "%~dp0"

set "ENGINE_PORT=8710"
set "GATEWAY_PORT=8711"
if not "%~1"=="" set "ENGINE_PORT=%~1"
if not "%~2"=="" set "GATEWAY_PORT=%~2"

echo.
echo  ============================================
echo   MusicSplit - 人声 / 伴奏 分离
echo   引擎端口: %ENGINE_PORT%   网关端口: %GATEWAY_PORT%
echo  ============================================
echo.

REM ---------- 检查 Node ----------
where node >nul 2>nul
if errorlevel 1 (
    echo  [错误] 未找到 Node.js，请先安装 Node.js 20 或更高版本。
    echo         下载地址: https://nodejs.org/
    pause
    exit /b 1
)

REM ---------- 检查 Python ----------
set "PYTHON_EXE=python"
if exist "server\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=server\.venv\Scripts\python.exe"
)
"%PYTHON_EXE%" -c "import demucs, fastapi, uvicorn" >nul 2>nul
if errorlevel 1 (
    echo  [警告] 当前 Python 环境缺少依赖 demucs / fastapi / uvicorn。
    echo         请先执行：
    echo             pip install -r server\requirements.txt
    echo.
    echo         如需 GPU 加速，请按 PyTorch 官网指引安装 CUDA 版 torch。
    echo.
    pause
)

echo  [1/2] 启动分离引擎（窗口将保持打开）...
start "MusicSplit Engine" cmd /k "cd /d "%~dp0server" && set PYTHONIOENCODING=utf-8 && set MUSICSPLIT_PORT=%ENGINE_PORT% && "%PYTHON_EXE%" -m musicsplit_server --host 0.0.0.0 --port %ENGINE_PORT%"

echo  等待引擎就绪...
timeout /t 8 /nobreak >nul

echo  [2/2] 启动网关与 Web 控制台...
start "MusicSplit Gateway" cmd /k "cd /d "%~dp0nodejs" && set MUSICSPLIT_ENGINE_PORT=%ENGINE_PORT% && set MUSICSPLIT_GATEWAY_PORT=%GATEWAY_PORT% && npm start"

echo.
echo  网关启动后会打印本机与局域网访问地址：
echo    本机:    http://127.0.0.1:%GATEWAY_PORT%/
echo    局域网:  http://你的IP:%GATEWAY_PORT%/
echo.
echo  WPF 桌面端与安卓端都填这个地址即可。
echo.
timeout /t 5 /nobreak >nul
start "" "http://127.0.0.1:%GATEWAY_PORT%/"

endlocal
