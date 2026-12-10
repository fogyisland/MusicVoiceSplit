"""本地冒烟测试：提交任务、轮询、校验输出文件。"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import requests

BASE = os.environ.get("MUSICSPLIT_BASE", "http://127.0.0.1:8710")


def main() -> int:
    source = Path(sys.argv[1] if len(sys.argv) > 1 else r"D:\Temp\opencode\test_in.wav")
    fmt = sys.argv[2] if len(sys.argv) > 2 else "wav"
    mode = sys.argv[3] if len(sys.argv) > 3 else "vocals"

    health = requests.get(f"{BASE}/api/health", timeout=10).json()
    print("health:", json.dumps(health["engine"], ensure_ascii=False))
    print("limits:", json.dumps(health["limits"], ensure_ascii=False))

    started = time.time()
    with source.open("rb") as handle:
        response = requests.post(
            f"{BASE}/api/jobs",
            files={"file": (source.name, handle)},
            data={"stem_mode": mode, "output_format": fmt},
            timeout=600,
        )
    if response.status_code != 201:
        print("create failed:", response.status_code, response.text[:800])
        return 1
    job_id = response.json()["job"]["job_id"]
    print("job:", job_id)

    last_status = None
    while True:
        job = requests.get(f"{BASE}/api/jobs/{job_id}", timeout=30).json()["job"]
        snapshot = f"{job['status']} {job['progress']:.2f} {job['stage']}"
        if snapshot != last_status:
            print(f"  {snapshot}")
            last_status = snapshot
        if job["status"] in ("done", "failed", "canceled"):
            break
        time.sleep(0.5)

    print(f"elapsed: {time.time() - started:.1f}s")
    print("message:", job["message"])
    for item in job["outputs"]:
        audio = requests.get(f"{BASE}/api/jobs/{job_id}/audio/{item['stem']}", timeout=60)
        print(
            f"  {item['stem']:<10} {item['label']:<4} {item['file_name']:<16} "
            f"{item['size_bytes']:>10} bytes  http={audio.status_code} {len(audio.content)} bytes"
        )
        download = requests.get(f"{BASE}/api/jobs/{job_id}/files/{item['stem']}", timeout=60)
        print(f"    download http={download.status_code} disposition={download.headers.get('content-disposition')}")
    print(json.dumps(job, ensure_ascii=False, indent=2))
    return 0 if job["status"] == "done" else 1


if __name__ == "__main__":
    sys.exit(main())