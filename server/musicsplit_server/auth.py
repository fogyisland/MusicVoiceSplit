"""可选的 Token 鉴权与任务隔离。

通过环境变量 MUSICSPLIT_AUTH_FILE 指向一个 JSON 文件即可启用：

    {"tokens": [{"token": "msk_xxx", "user": "alice", "created": 1700000000}]}

- 所有 /api/* 请求需要携带 `Authorization: Bearer <token>` 或 `X-MusicSplit-Token`
- token 对应的用户只能看到/操作自己创建的任务（owner 标记）
- 文件支持热更新：修改后无需重启引擎
- 未设置该变量时完全开放（局域网/本机使用）
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Dict, Optional


class TokenRegistry:
    """读取 auth 文件并校验 token；文件变更自动重载。"""

    def __init__(self, path: str = "") -> None:
        self._path = Path(path) if path else None
        self._lock = threading.Lock()
        self._tokens: Dict[str, str] = {}
        self._mtime = 0.0
        if self._path is not None:
            self._reload()

    @property
    def enabled(self) -> bool:
        return self._path is not None

    @property
    def path(self) -> str:
        return str(self._path) if self._path else ""

    def authenticate(self, token: str) -> Optional[str]:
        """返回 token 对应的用户名；无效返回 None。"""
        if not self.enabled:
            return ""
        if not token:
            return None
        self._reload()
        with self._lock:
            return self._tokens.get(token)

    def _reload(self) -> None:
        assert self._path is not None
        try:
            mtime = self._path.stat().st_mtime
        except OSError:
            with self._lock:
                self._tokens = {}
                self._mtime = 0.0
            return
        if mtime == self._mtime:
            return
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            mapping: Dict[str, str] = {}
            for item in payload.get("tokens", []):
                token = str(item.get("token", "")).strip()
                user = str(item.get("user", "")).strip() or "user"
                if token:
                    mapping[token] = user
            with self._lock:
                self._tokens = mapping
                self._mtime = mtime
        except (OSError, ValueError) as exc:
            print(f"[auth] 读取鉴权文件失败 {self._path}: {exc}")

    def extract_token(self, request) -> str:
        """从请求头提取 token：优先 Authorization: Bearer，其次 X-MusicSplit-Token。"""
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            return header[7:].strip()
        return request.headers.get("x-musicsplit-token", "").strip()


def generate_token() -> str:
    """生成新 token：msk_ 前缀 + 43 位 url-safe 随机串。"""
    return f"msk_{secrets.token_urlsafe(32)}"


def write_auth_file(path: str, tokens: list[dict]) -> None:
    """写入鉴权文件（供网关/管理脚本使用）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"tokens": tokens, "updated": time.time()}
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
