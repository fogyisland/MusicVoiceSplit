"""用 Playwright 走一遍 Web 控制台的完整流程并截图。"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8711/"
AUDIO = Path(sys.argv[2] if len(sys.argv) > 2 else r"D:\Temp\opencode\test_in.wav")
SHOT_DIR = Path(r"D:\Temp\opencode\shots")
SHOT_DIR.mkdir(parents=True, exist_ok=True)


def main() -> int:
    console_errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: console_errors.append(f"pageerror: {exc}"))

        page.goto(BASE, wait_until="networkidle")
        page.wait_for_selector("#enginePill")
        page.wait_for_timeout(2500)
        print("engine pill:", page.inner_text("#engineText"))
        page.screenshot(path=str(SHOT_DIR / "01-idle.png"), full_page=True)

        page.set_input_files("#fileInput", str(AUDIO))
        page.wait_for_timeout(600)
        print("file card:", page.inner_text("#fileName"), "|", page.inner_text("#fileDetail"))
        print("start disabled:", page.is_disabled("#startBtn"))

        page.click("#outputFormat button[data-value='mp3']")
        page.screenshot(path=str(SHOT_DIR / "02-selected.png"), full_page=True)

        page.click("#startBtn")
        page.wait_for_timeout(1200)
        page.screenshot(path=str(SHOT_DIR / "03-progress.png"), full_page=True)

        page.wait_for_selector(".stem-card", timeout=180_000)
        page.wait_for_timeout(800)
        cards = page.query_selector_all(".stem-card")
        print("stem cards:", len(cards))
        for card in cards:
            print("  -", card.inner_text().replace("\n", " | "))
        page.screenshot(path=str(SHOT_DIR / "04-done.png"), full_page=True)

        # 播放器可用性：检查 audio 元素的 readyState 是否能拉到数据
        probe = page.evaluate(
            """async () => {
                const audio = document.querySelector('.stem-card audio');
                if (!audio) return { ok: false, reason: 'no audio element' };
                const res = await fetch(audio.src, { headers: { Range: 'bytes=0-2047' } });
                return { ok: true, status: res.status, bytes: (await res.arrayBuffer()).byteLength,
                         contentType: res.headers.get('content-type'), acceptRanges: res.headers.get('accept-ranges') };
            }"""
        )
        print("audio range probe:", probe)

        page.click("#openSettings")
        page.wait_for_timeout(2500)
        page.screenshot(path=str(SHOT_DIR / "05-settings.png"), full_page=True)
        print("lan list:", page.inner_text("#lanList").replace("\n", " | "))

        browser.close()

    if console_errors:
        print("console errors:")
        for item in console_errors:
            print("  !", item)
        return 1
    print("no console errors")
    return 0


if __name__ == "__main__":
    sys.exit(main())