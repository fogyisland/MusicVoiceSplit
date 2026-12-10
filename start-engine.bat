@echo off
REM ============================================================
REM  只启动分离引擎（供 WPF / 安卓直连使用）
REM  用法: start-engine.bat [引擎端口]   默认 8710
REM ============================================================
setlocal
cd /d "%~dp0server"

set "ENGINE_PORT=8710"
if not "%~1"=="" set "ENGINE_PORT=%~1"

set "PYTHON_EXE=python"
if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=.venv\Scripts\python.exe"

set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
echo  分离引擎监听端口: %ENGINE_PORT%
"%PYTHON_EXE%" -m musicsplit_server --host 0.0.0.0 --port %ENGINE_PORT%
pause
endlocal
