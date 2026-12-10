"""验证取消任务：提交长音频后立即取消，确认状态变为 canceled。"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import numpy as np
import requests
import soundfile as sf

BASE = os.environ.get("MUSICSPLIT_BASE", "http://127.0.0.1:8711")


def make_long_track(path: Path, seconds: int = 240) -> None:
    sr = 44100
    t = np.arange(sr * seconds) / sr
    left = 0.3 * np.sin(2 * np.pi * 220 * t) + 0.2 * np.sin(2 * np.pi * 660 * t)
    right = 0.3 * np.sin(2 * np.pi * 277 * t) + 0.2 * np.sin(2 * np.pi * 880 * t)
    data = np.stack([left, right], axis=1).astype(np.float32)
    sf.write(str(path), data, sr)


def main() -> int:
    track = Path(os.environ.get("TEMP", ".")) / "musicsplit-cancel-test.wav"
    if not track.is_file() or track.stat().st_size < 1024:
        print("生成 4 分钟测试音频…")
        make_long_track(track)
    print(f"文件: {track} ({track.stat().st_size / 1024 / 1024:.1f} MB)")

    with track.open("rb") as handle:
        response = requests.post(
            f"{BASE}/api/jobs",
            files={"file": (track.name, handle)},
            data={"stem_mode": "four", "output_format": "wav"},
            timeout=900,
        )
    if response.status_code != 201:
        print("创建失败:", response.status_code, response.text[:400])
        return 1
    job_id = response.json()["job"]["job_id"]
    print("job:", job_id)

    # 等它真的开始分离再取消
    for _ in range(60):
        job = requests.get(f"{BASE}/api/jobs/{job_id}", timeout=30).json()["job"]
        if job["status"] == "running" and job["progress"] > 0.1:
            print(f"  进入分离阶段 progress={job['progress']:.2f}")
            break
        time.sleep(0.4)

    started = time.time()
    cancel = requests.post(f"{BASE}/api/jobs/{job_id}/cancel", timeout=30)
    print("cancel 请求:", cancel.status_code, cancel.json().get("canceled"))

    final_status = ""
    for _ in range(120):
        job = requests.get(f"{BASE}/api/jobs/{job_id}", timeout=30).json()["job"]
        final_status = job["status"]
        if final_status in ("canceled", "done", "failed"):
            break
        time.sleep(0.4)

    elapsed = time.time() - started
    print(f"最终状态: {final_status}（{elapsed:.1f}s 内响应取消）")
    print("stage:", job["stage"], "| message:", job["message"])

    # 清理
    if final_status in ("canceled", "failed", "done"):
        requests.delete(f"{BASE}/api/jobs/{job_id}", timeout=30)

    if final_status != "canceled":
        print("失败：任务未被取消")
        return 1
    print("取消功能验证通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())