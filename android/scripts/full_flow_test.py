"""
Android 全链路验证：通过分享 Intent 传入真实 content:// URI，走完整的
「选择 → 分离 → 结果」流程。

相比 UI 点击文件选择器，这个方式更稳定：
  · 绕过 DocumentsUI 的预览与多选差异
  · 仍然调用应用内真实的 onFilePicked → startSeparation → watchJob 代码路径
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import requests

SHOT_DIR = Path(r"D:\Temp\opencode\shots\android")
PKG = "com.vectortide.musicsplit"
SERIAL = "emulator-5554"
SERVER = os.environ.get("MUSICSPLIT_SERVER", "http://127.0.0.1:8711")
ENGINE = os.environ.get("MUSICSPLIT_ENGINE", "http://127.0.0.1:8710")


def adb(*args: str, timeout: int = 120, check: bool = False) -> str:
    result = subprocess.run(
        ["adb", "-s", SERIAL, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"adb {' '.join(args)} 失败: {result.stderr}")
    return result.stdout


def shot(name: str) -> Path:
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    remote = f"/sdcard/{name}.png"
    adb("shell", "screencap", "-p", remote)
    target = SHOT_DIR / f"{name}.png"
    if target.exists():
        target.unlink()
    adb("pull", remote, str(target))
    adb("shell", "rm", "-f", remote)
    print(f"  截图 -> {target.name}")
    return target


def dump_ui() -> str:
    remote = "/sdcard/ui-flow.xml"
    local = SHOT_DIR / "_ui-flow.xml"
    adb("shell", "rm", "-f", remote)
    adb("shell", "uiautomator", "dump", remote)
    if local.exists():
        local.unlink()
    adb("pull", remote, str(local))
    adb("shell", "rm", "-f", remote)
    return local.read_text(encoding="utf-8", errors="replace") if local.is_file() else ""


def all_texts(xml: str) -> list[str]:
    return re.findall(r'text="([^"]*)"', xml)


def find_bounds(xml: str, needle: str) -> tuple[int, int] | None:
    for match in re.finditer(r"<node[^>]*>", xml):
        node = match.group(0)
        if f'text="{needle}"' not in node and f'content-desc="{needle}"' not in node:
            continue
        bounds = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node)
        if not bounds:
            continue
        x1, y1, x2, y2 = (int(g) for g in bounds.groups())
        if x2 <= x1 or y2 <= y1:
            continue
        return (x1 + x2) // 2, (y1 + y2) // 2
    return None


def wait_for(predicate, timeout: int, interval: float = 2.0, label: str = "") -> tuple[bool, str]:
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        last = dump_ui()
        if last and predicate(last):
            return True, last
        time.sleep(interval)
    return False, last


def find_job(name: str) -> dict | None:
    """从网关或引擎查询最新任务，避免依赖屏幕上的文字。"""
    for base in (SERVER, ENGINE):
        try:
            payload = requests.get(f"{base}/api/jobs?limit=20", timeout=5).json()
        except (requests.RequestException, ValueError):
            continue
        for job in payload.get("jobs", []):
            if job.get("source_name") == name:
                return job
    return None


def main() -> int:
    audio_name = sys.argv[1] if len(sys.argv) > 1 else "musicsplit-e2e.wav"

    print("1) 查找媒体库中的音频")
    rows = adb(
        "shell",
        "content",
        "query",
        "--uri",
        "content://media/external/audio/media",
        "--projection",
        "_id:_display_name:_size",
    )
    media_id = None
    for line in rows.splitlines():
        if f"_display_name={audio_name}" in line:
            match = re.search(r"_id=(\d+)", line)
            if match:
                media_id = match.group(1)
                break
    if media_id is None:
        print(f"  媒体库中没有 {audio_name}")
        return 1
    uri = f"content://media/external/audio/media/{media_id}"
    print(f"  使用 URI: {uri}")

    print("2) 通过分享 Intent 打开应用")
    adb("shell", "am", "force-stop", PKG)
    time.sleep(1)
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
        uri,
        "-n",
        f"{PKG}/.MainActivity",
    )
    print(f"  {result.strip()[:120]}")

    print("3) 等待文件被识别")
    ok, xml = wait_for(lambda text: audio_name in text and "开始分离" in text, timeout=90)
    if not ok:
        print("  应用未识别到文件")
        shot("20-not-recognized")
        (SHOT_DIR / "ui-not-recognized.xml").write_text(xml, encoding="utf-8")
        print("  UI 文本:", [t for t in all_texts(xml) if t][:20])
        return 1
    print("  文件已识别")
    shot("20-picked")

    print("4) 选择 4 轨 + MP3，再开始分离")
    tracks = find_bounds(xml, "人声/鼓/贝斯/其他")
    if tracks:
        adb("shell", "input", "tap", str(tracks[0]), str(tracks[1]))
        time.sleep(1)
    mp3 = find_bounds(xml, "MP3")
    if mp3:
        adb("shell", "input", "tap", str(mp3[0]), str(mp3[1]))
        time.sleep(1)
    xml = dump_ui()
    shot("21-options")

    start = find_bounds(xml, "开始分离")
    if not start:
        print("  未找到「开始分离」按钮")
        return 1
    adb("shell", "input", "tap", str(start[0]), str(start[1]))
    print("  已点击开始分离")

    print("5) 等待分离完成（以服务端任务状态为准）")
    deadline = time.time() + 300
    finished = False
    last_marker = ""
    while time.time() < deadline:
        time.sleep(3)
        job = find_job(audio_name)
        if job is None:
            print("  等待任务出现在服务端…")
            continue
        progress = int(round(float(job.get("progress", 0.0)) * 100))
        marker = f"{job.get('status')} {progress}% {job.get('stage', '')}"
        if marker != last_marker:
            print(f"  状态: {marker}")
            last_marker = marker
        if job.get("status") == "done":
            finished = True
            break
        if job.get("status") in ("failed", "canceled"):
            print(f"  任务失败/取消: {job.get('message', '')}")
            shot("22-failed")
            return 1

    time.sleep(2)
    shot("22-result")
    xml = dump_ui()
    (SHOT_DIR / "ui-result.xml").write_text(xml, encoding="utf-8")
    texts = [t for t in all_texts(xml) if t]
    print("  最终界面文本:", texts[:24])

    if not finished:
        print("  未检测到完成状态")
        return 1

    print("6) 试听第一条音轨")
    play = find_bounds(xml, "试听") or find_bounds(xml, "▶")
    if play:
        adb("shell", "input", "tap", str(play[0]), str(play[1]))
        time.sleep(6)
        shot("23-playing")
        xml = dump_ui()
        paused = "暂停" in xml
        print(f"  播放状态（出现暂停按钮）: {paused}")

    print("7) 检查崩溃")
    crash = adb("logcat", "-d", "-b", "crash")
    if PKG in crash:
        print(crash[-2500:])
        return 1
    print("  无崩溃")
    print("\nAndroid 全链路验证通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())