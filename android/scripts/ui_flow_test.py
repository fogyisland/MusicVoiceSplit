"""
在模拟器内真正走一遍「选文件 → 分离 → 播放」流程的验证脚本。

它会：
  1. 把测试音频放到模拟器媒体库可访问的位置
  2. 通过 UI 自动化点击选择文件
  3. 触发分离，轮询界面直到出现音轨
  4. 逐步截图

由于系统文件选择器样式因设备而异，脚本使用多种定位方式并记录实际 UI 树，
便于后续维护。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

SHOT_DIR = Path(r"D:\Temp\opencode\shots\android")
PKG = "com.vectortide.musicsplit"


def adb(*args: str, timeout: int = 120, check: bool = False) -> str:
    result = subprocess.run(
        ["adb", "-s", "emulator-5554", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if check and result.returncode != 0:
        raise RuntimeError(f"adb {' '.join(args)} failed: {result.stderr}")
    return result.stdout


def shot(name: str) -> Path:
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    remote = f"/sdcard/{name}.png"
    adb("shell", "screencap", "-p", remote)
    target = SHOT_DIR / f"{name}.png"
    adb("pull", remote, str(target))
    adb("shell", "rm", "-f", remote)
    print(f"  screenshot -> {target.name}")
    return target


def dump_ui() -> str:
    """导出 UI 树。

    用 pull 取回文件再本地读取，避免 adb shell 的编码/换行差异导致内容丢失。
    """
    remote = "/sdcard/ui-dump.xml"
    adb("shell", "rm", "-f", remote)
    adb("shell", "uiautomator", "dump", remote)
    local = SHOT_DIR / "_ui-dump.xml"
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    if local.exists():
        local.unlink()
    adb("pull", remote, str(local))
    adb("shell", "rm", "-f", remote)
    if not local.is_file():
        return ""
    return local.read_text(encoding="utf-8", errors="replace")


def wait_for_ui(needles: list[str], timeout: int = 90, interval: float = 2.0) -> tuple[str, str | None]:
    """轮询直到 UI 树里出现任一关键字，返回 (xml, 命中的关键字)。"""
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        last = dump_ui()
        if last:
            for needle in needles:
                if needle and needle in last:
                    return last, needle
        time.sleep(interval)
    return last, None


def find_bounds(xml: str, needle: str) -> tuple[int, int] | None:
    """在 UI 树里按 text/content-desc 找节点，返回中心点。"""
    import re

    # 优先精确匹配 text="needle"
    for pattern in (f'text="{needle}"', f'content-desc="{needle}"', needle):
        for match in re.finditer(r"<node[^>]*>", xml):
            node = match.group(0)
            if pattern not in node:
                continue
            bounds = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node)
            if not bounds:
                continue
            x1, y1, x2, y2 = (int(g) for g in bounds.groups())
            if x2 <= x1 or y2 <= y1:
                continue
            return (x1 + x2) // 2, (y1 + y2) // 2
    return None


def main() -> int:
    audio = Path(sys.argv[1] if len(sys.argv) > 1 else r"D:\Temp\opencode\test_in.wav")
    if not audio.is_file():
        print(f"音频不存在: {audio}")
        return 1

    print("1) 推送音频到模拟器")
    remote_music = "/sdcard/Music/musicsplit-e2e.wav"
    adb("shell", "mkdir", "-p", "/sdcard/Music")
    adb("push", str(audio), remote_music)
    # 触发媒体扫描，使文件出现在系统文件选择器
    adb("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
        "-d", f"file://{remote_music}")
    # 让 Download 目录也有一份（部分选择器默认打开 Download）
    adb("shell", "cp", remote_music, "/sdcard/Download/musicsplit-e2e.wav")
    adb("shell", "am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
        "-d", "file:///sdcard/Download/musicsplit-e2e.wav")
    time.sleep(2)

    print("2) 重启应用")
    adb("shell", "am", "force-stop", PKG)
    adb("shell", "am", "start", "-n", f"{PKG}/.MainActivity")
    xml, hit = wait_for_ui(["选择音频文件"], timeout=90)
    if hit is None:
        print("  应用界面未就绪，保存现场供分析")
        shot("10-not-ready")
        (SHOT_DIR / "ui-not-ready.xml").write_text(xml, encoding="utf-8")
        return 1
    print(f"  界面已就绪（{hit}）")
    shot("10-idle")

    print("3) 打开文件选择器")
    (SHOT_DIR / "ui-idle.xml").write_text(xml, encoding="utf-8")
    target = find_bounds(xml, "选择音频文件")
    if not target:
        print("  未找到「选择音频文件」按钮")
        return 1
    adb("shell", "input", "tap", str(target[0]), str(target[1]))
    time.sleep(5)
    shot("11-picker")

    print("4) 在选择器中定位音频")
    picker_xml, hit = wait_for_ui(["musicsplit-e2e", "Audio", "音频", "Downloads", "下载"], timeout=45)
    (SHOT_DIR / "ui-picker.xml").write_text(picker_xml, encoding="utf-8")
    print(f"  选择器关键字: {hit}")
    # 常见路径：抽屉里的「音频」/ 文件列表中的文件名
    for needle in ("musicsplit-e2e", "音频", "Audio", "下载", "Downloads"):
        point = find_bounds(picker_xml, needle)
        if point:
            print(f"  点击 {needle} @ {point}")
            adb("shell", "input", "tap", str(point[0]), str(point[1]))
            time.sleep(3)
            picker_xml, hit = wait_for_ui(["musicsplit-e2e"], timeout=20)
            (SHOT_DIR / "ui-picker2.xml").write_text(picker_xml, encoding="utf-8")
            file_point = find_bounds(picker_xml, "musicsplit-e2e")
            if file_point:
                print(f"  选中文件 @ {file_point}")
                adb("shell", "input", "tap", str(file_point[0]), str(file_point[1]))
                break
    time.sleep(4)
    shot("12-picked")

    print("5) 点击开始分离")
    xml, hit = wait_for_ui(["musicsplit-e2e"], timeout=30)
    (SHOT_DIR / "ui-picked.xml").write_text(xml, encoding="utf-8")
    if hit is None:
        print("  文件似乎未选中；保留截图供分析")
        shot("12-not-picked")
        return 2
    start = find_bounds(xml, "开始分离")
    if not start:
        print("  未找到「开始分离」按钮")
        return 1
    adb("shell", "input", "tap", str(start[0]), str(start[1]))

    print("6) 等待分离完成")
    for index in range(60):
        time.sleep(2)
        xml = dump_ui()
        if "人声" in xml and "伴奏" in xml and "开始分离" in xml:
            if "分离中" not in xml:
                print(f"  第 {index * 2}s 检测到音轨")
                break
        if index % 5 == 0:
            shot(f"13-progress-{index * 2:03d}s")
    shot("14-done")
    (SHOT_DIR / "ui-done.xml").write_text(dump_ui(), encoding="utf-8")

    print("7) 检查崩溃")
    crash = adb("logcat", "-d", "-b", "crash")
    if PKG in crash:
        print(crash[-2500:])
        return 1
    print("无崩溃")
    return 0


if __name__ == "__main__":
    sys.exit(main())