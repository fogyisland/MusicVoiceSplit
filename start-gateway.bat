@echo off
REM ============================================================
REM  只启动网关与 Web 控制台（需引擎已在运行，或由网关自动拉起）
REM  用法: start-gateway.bat [网关端口] [引擎端口]
REM        默认网关 8711、引擎 8710
REM ============================================================
setlocal
cd /d "%~dp0nodejs"

if not "%~1"=="" set "MUSICSPLIT_GATEWAY_PORT=%~1"
if not "%~2"=="" set "MUSICSPLIT_ENGINE_PORT=%~2"

echo  网关端口: %MUSICSPLIT_GATEWAY_PORT%（默认 8711）  引擎端口: %MUSICSPLIT_ENGINE_PORT%（默认 8710）
npm start
pause
endlocal
