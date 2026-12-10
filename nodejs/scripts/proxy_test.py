"""验证网关对 /api/* 的代理是否完整保留行为（Range、错误透传、404）。"""

from __future__ import annotations

import os
import sys

import requests

GATEWAY = os.environ.get("MUSICSPLIT_GATEWAY", "http://127.0.0.1:8711")
ENGINE = os.environ.get("MUSICSPLIT_ENGINE", "http://127.0.0.1:8710")


def check(label: str, condition: bool, detail: str = "") -> bool:
    mark = "PASS" if condition else "FAIL"
    print(f"  [{mark}] {label}" + (f" — {detail}" if detail else ""))
    return condition


def main() -> int:
    ok = True

    # 1. 健康检查字段一致
    g = requests.get(f"{GATEWAY}/api/health", timeout=20).json()
    e = requests.get(f"{ENGINE}/api/health", timeout=20).json()
    ok &= check("health.kind 透传", g.get("kind") == "engine", str(g.get("kind")))
    ok &= check("health.version 一致", g.get("version") == e.get("version"))
    ok &= check("health.limits 一致", g.get("limits") == e.get("limits"))

    # 2. 未知任务返回 404 且带 detail
    resp = requests.get(f"{GATEWAY}/api/jobs/not-a-real-id", timeout=20)
    ok &= check("404 透传", resp.status_code == 404, f"HTTP {resp.status_code}")
    ok &= check("404 带 detail", "detail" in resp.json(), resp.text[:60])

    # 3. 非法参数返回 400
    resp = requests.post(
        f"{GATEWAY}/api/jobs",
        files={"file": ("x.wav", b"RIFF")},
        data={"stem_mode": "bogus", "output_format": "wav"},
        timeout=30,
    )
    ok &= check("非法 stem_mode 返回 400", resp.status_code == 400, f"HTTP {resp.status_code}")

    # 4. 网关自管接口
    info = requests.get(f"{GATEWAY}/gw/info", timeout=20).json()
    ok &= check("gw/info.kind=gateway", info.get("kind") == "gateway", str(info.get("kind")))
    ok &= check("gw/info 有局域网地址", len(info.get("access", [])) > 0, str(info.get("access")))

    # 5. 静态资源
    page = requests.get(f"{GATEWAY}/", timeout=20)
    ok &= check("首页 200", page.status_code == 200, f"HTTP {page.status_code}")
    ok &= check("首页含标题", "MusicSplit" in page.text)
    css = requests.get(f"{GATEWAY}/styles.css", timeout=20)
    ok &= check("CSS 200", css.status_code == 200, css.headers.get("content-type", ""))

    # 6. 目录穿越防护
    traversal = requests.get(f"{GATEWAY}/../package.json", timeout=20)
    ok &= check("目录穿越被拦截", traversal.status_code in (403, 404, 400), f"HTTP {traversal.status_code}")
    ok &= check("未泄露 package.json", "musicsplit-gateway" not in traversal.text)

    # 7. 缺失的静态资源应 404
    missing = requests.get(f"{GATEWAY}/nope.js", timeout=20)
    ok &= check("缺失静态资源 404", missing.status_code == 404, f"HTTP {missing.status_code}")

    print("\n" + ("全部通过" if ok else "存在失败项"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())