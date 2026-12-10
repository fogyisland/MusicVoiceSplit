@echo off
REM ============================================================
REM  MusicSplit quality gate.
REM  Run this BEFORE generating / uploading any deploy bundle.
REM  Any failure means: do not package, do not upload.
REM
REM  Usage:
REM     verify.bat          run everything (includes Android APK)
REM     verify.bat --fast   skip the Android build
REM
REM  Env overrides:
REM     PYTHON_EXE   python executable (default: server\.venv if present)
REM     JAVA_HOME    JDK 17 root           (Android step)
REM     ANDROID_HOME Android SDK root      (Android step)
REM     GRADLE_BIN   gradle executable     (Android step)
REM ============================================================
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "FAST=0"
if /i "%~1"=="--fast" set "FAST=1"
set "FAILED=0"

set "PYTHON_EXE=python"
if exist "server\.venv\Scripts\python.exe" set "PYTHON_EXE=server\.venv\Scripts\python.exe"
set "PYTHONIOENCODING=utf-8"

echo.
echo  ============================================
echo   MusicSplit - verify
echo  ============================================

REM ---------- 1. Python syntax ----------
echo.
echo  [1/5] python -m compileall
"%PYTHON_EXE%" -m compileall -q server\musicsplit_server server\tests
if errorlevel 1 (
    echo    [FAIL] compileall
    set "FAILED=1"
) else (
    echo    [OK]
)

REM ---------- 2. Python tests ----------
echo.
echo  [2/5] pytest
"%PYTHON_EXE%" -m pytest server\tests -q
if errorlevel 1 (
    echo    [FAIL] pytest
    set "FAILED=1"
) else (
    echo    [OK]
)

REM ---------- 3. Gateway syntax ----------
echo.
echo  [3/5] node --check
set "NODE_OK=1"
for %%f in (nodejs\server\*.mjs) do (
    node --check "%%f" >nul 2>nul
    if errorlevel 1 (
        echo    [FAIL] node --check %%f
        set "NODE_OK=0"
    )
)
if "!NODE_OK!"=="1" (
    echo    [OK]
) else (
    set "FAILED=1"
)

REM ---------- 4. WPF build ----------
echo.
echo  [4/5] dotnet build (Release)
dotnet build wpf\MusicSplit.Desktop\MusicSplit.Desktop.csproj -c Release -v minimal
if errorlevel 1 (
    echo    [FAIL] dotnet build
    set "FAILED=1"
) else (
    echo    [OK]
)

REM ---------- 5. Android build ----------
echo.
if "%FAST%"=="1" (
    echo  [5/5] Android build skipped ^(--fast^)
) else (
    echo  [5/5] gradle :app:assembleDebug
    set "ANDROID_OK=1"

    if "%JAVA_HOME%"=="" (
        echo    [FAIL] JAVA_HOME is not set ^(need JDK 17^)
        set "ANDROID_OK=0"
    )
    if "%ANDROID_HOME%"=="" if "%ANDROID_SDK_ROOT%"=="" (
        echo    [FAIL] ANDROID_HOME is not set
        set "ANDROID_OK=0"
    )

    if "%GRADLE_BIN%"=="" (
        where gradle >nul 2>nul
        if errorlevel 1 (
            echo    [FAIL] gradle not found ^(install Gradle 8.x or set GRADLE_BIN^)
            set "ANDROID_OK=0"
        ) else (
            set "GRADLE_BIN=gradle"
        )
    )

    if "!ANDROID_OK!"=="1" (
        pushd android
        call "!GRADLE_BIN!" :app:assembleDebug --console=plain
        if errorlevel 1 (
            echo    [FAIL] gradle assembleDebug
            set "FAILED=1"
        ) else (
            echo    [OK]
        )
        popd
    ) else (
        set "FAILED=1"
    )
)

REM ---------- Summary ----------
echo.
if "%FAILED%"=="1" (
    echo  ============================================
    echo   VERIFY FAILED - do not package / upload
    echo  ============================================
    endlocal & exit /b 1
)

echo  ============================================
echo   VERIFY PASSED
echo  ============================================
endlocal & exit /b 0
