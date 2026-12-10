@echo off
REM ============================================================
REM  构建 Android APK（需要 JDK 17 + Android SDK）
REM  可通过环境变量覆盖：
REM    JAVA_HOME      JDK 17 根目录
REM    ANDROID_HOME   Android SDK 根目录
REM    GRADLE_BIN     gradle 可执行文件路径（默认使用 PATH 中的 gradle）
REM ============================================================
setlocal
cd /d "%~dp0android"

if "%ANDROID_HOME%"=="" (
    if exist "local.properties" (
        for /f "tokens=2 delims==" %%i in ('findstr /b "sdk.dir" local.properties') do set "SDK_FROM_FILE=%%i"
    )
)
if "%ANDROID_HOME%"=="" (
    if "%ANDROID_SDK_ROOT%"=="" (
        echo  [错误] 未配置 Android SDK。
        echo         请设置 ANDROID_HOME，或在 android\local.properties 中写入：
        echo         sdk.dir=C:\\path\\to\\android-sdk
        pause
        exit /b 1
    )
)

if "%JAVA_HOME%"=="" (
    echo  [错误] 未配置 JAVA_HOME（需要 JDK 17）。
    pause
    exit /b 1
)

if "%GRADLE_BIN%"=="" (
    where gradle >nul 2>nul
    if errorlevel 1 (
        echo  [错误] 未找到 gradle。请安装 Gradle 8.x 并加入 PATH，或设置 GRADLE_BIN。
        pause
        exit /b 1
    )
    set "GRADLE_BIN=gradle"
)

echo  使用 JAVA_HOME = %JAVA_HOME%
echo  使用 Android SDK = %ANDROID_HOME%
echo.

call "%GRADLE_BIN%" :app:assembleDebug --console=plain
if errorlevel 1 (
    echo.
    echo  [错误] APK 构建失败。
    pause
    exit /b 1
)

set "APK=%CD%\app\build\outputs\apk\debug\app-debug.apk"
echo.
echo  APK 已生成: %APK%
echo.
echo  安装到已连接的手机：
echo     adb install -r "%APK%"
echo.
endlocal