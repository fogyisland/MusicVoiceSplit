"""
Android 端到端验证脚本。

流程：
  1. 等待模拟器/设备就绪（adb wait-for-device + boot_completed）
  2. 安装 APK
  3. 启动应用并截图
  4. 用 adb 直接推送一份音频并触发分享 Intent（模拟真实使用）
  5. 再次截图，收集 logcat 中的异常

用法：
  python android/scripts/e2e_test.py --apk <path> [--serial emulator-5554] [--audio <file>]

前置：adb 在 PATH，模拟器已启动。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

SHOT_DIR = Path(r"D:\Temp\opencode\shots\android")


class AdbError(RuntimeError):
    pass


def run(args: list[str], *, timeout: int = 120, check: bool = True) -> str:
    process = subprocess.run(
        args,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if check and process.returncode != 0:
        raise AdbError(f"命令失败: {' '.join(args)}\nstdout: {process.stdout}\nstderr: {process.stderr}")
    return process.stdout


class Adb:
    def __init__(self, adb_path: str, serial: str) -> None:
        self._adb = adb_path
        self._serial = serial

    def __call__(self, *args: str, timeout: int = 120, check: bool = True) -> str:
        return run([self._adb, "-s", self._serial, *args], timeout=timeout, check=check)

    def shell(self, *args: str, timeout: int = 120, check: bool = True) -> str:
        return self(*args, timeout=timeout, check=check)


def wait_boot(adb: Adb, timeout: int = 420) -> None:
    print("等待设备连接…")
    run([adb._adb, "wait-for-device"], timeout=timeout)
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = adb("shell", "getprop", "sys.boot_completed", check=False).strip()
        if status == "1":
            boot_anim = adb("shell", "getprop", "init.svc.bootanim", check=False).strip()
            if boot_anim in ("stopped", ""):
                print("设备已就绪")
                return
        time.sleep(2)
    raise AdbError("等待设备启动超时")


def screenshot(adb: Adb, name: str) -> Path:
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    remote = f"/sdcard/{name}.png"
    adb("shell", "screencap", "-p", remote)
    target = SHOT_DIR / f"{name}.png"
    adb("pull", remote, str(target))
    adb("shell", "rm", "-f", remote)
    print(f"截图: {target}")
    return target


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apk", required=True)
    parser.add_argument("--serial", default="")
    parser.add_argument("--audio", default=r"D:\Temp\opencode\test_in.wav")
    parser.add_argument("--package", default="com.vectortide.musicsplit")
    parser.add_argument("--activity", default=".MainActivity")
    parser.add_argument("--skip-install", action="store_true")
    args = parser.parse_args()

    adb_path = os.environ.get("ADB", "adb")
    apk = Path(args.apk)
    if not apk.is_file():
        print(f"APK 不存在: {apk}")
        return 1

    # 选择设备
    serial = args.serial
    if not serial:
        devices = run([adb_path, "devices"]).strip().splitlines()[1:]
        connected = [line.split()[0] for line in devices if line.strip() and "\tdevice" in line]
        if not connected:
            print("没有已连接的设备")
            return 1
        serial = connected[0]
    print(f"使用设备: {serial}")

    adb = Adb(adb_path, serial)

    try:
        wait_boot(adb)

        if not args.skip_install:
            print(f"安装 {apk.name} …")
            output = adb("install", "-r", "-t", str(apk), timeout=600)
            if "Success" not in output:
                print("安装失败:", output)
                return 1
            print("安装成功")

        adb("shell", "am", "force-stop", args.package)
        print("启动应用…")
        adb("shell", "am", "start", "-n", f"{args.package}/{args.package}{args.activity}")
        time.sleep(6)
        screenshot(adb, "01-launch")

        # 本地网络检查：模拟器访问宿主机需用 10.0.2.2
        print("检查模拟器到宿主机的网络连通性…")
        host_check = adb(
            "shell",
            "sh",
            "-c",
            "command -v curl >/dev/null && curl -s -m 5 -o /dev/null -w '%{http_code}' http://10.0.2.2:8711/api/health || echo nocurl",
            check=False,
        ).strip()
        print(f"宿主机 /api/health 响应: {host_check}")

        # 推送音频并触发分享 Intent（等价于用户从文件管理器分享到本应用）
        audio = Path(args.audio)
        if audio.is_file():
            remote_audio = "/sdcard/Download/musicsplit-test.wav"
            print(f"推送测试音频 {audio.name} …")
            adb("push", str(audio), remote_audio)
            adb("shell", "am", "force-stop", args.package)
            # 用 file:// 分享需要 FileProvider，这里用 content:// 触发系统的媒体库
            media_uri = "content://media/external/audio/media/1"
            result = adb(
                "shell",
                "am",
                "start",
                "-a",
                "android.intent.action.SEND",
                "-t",
                "audio/wav",
                "--eu",
                "android.intent.extra.STREAM",
                media_uri,
                "-n",
                f"{args.package}/{args.package}{args.activity}",
                check=False,
            )
            print("分享 Intent 结果:", result.strip()[:200])
            time.sleep(5)
            screenshot(adb, "02-shared")

        # 收集崩溃日志
        print("\n检查 logcat 中的崩溃…")
        logs = adb("logcat", "-d", "-b", "crash", timeout=60, check=False)
        if args.package in logs:
            print("发现崩溃记录：")
            print(logs[-3000:])
            return 1
        print("没有崩溃记录")

        # 收集应用自身的错误日志
        app_logs = adb("logcat", "-d", "-s", "AndroidRuntime:E", "MainViewModel:W", "SplitApiClient:W", timeout=60, check=False)
        if app_logs.strip():
            print("应用日志：")
            print(app_logs[-2000:])

        print("\nAndroid 端验证完成")
        return 0
    except AdbError as exc:
        print(f"adb 操作失败: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())