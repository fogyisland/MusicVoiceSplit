"""服务端运行配置。

所有配置均可通过环境变量覆盖，默认值面向「本机 PC + 局域网手机」的日常使用场景。
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path


def _env_str(name: str, default: str) -> str:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip()


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"环境变量 {name} 必须是整数，当前值: {raw!r}") from exc


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"环境变量 {name} 必须是数字，当前值: {raw!r}") from exc


def _resolve_ffmpeg(configured: str) -> str:
    """优先使用显式配置，其次在 PATH 中查找 ffmpeg。"""
    if configured:
        candidate = Path(configured)
        if candidate.is_file():
            return str(candidate)
        found = shutil.which(configured)
        if found:
            return found
        raise FileNotFoundError(f"找不到 ffmpeg: {configured}")
    found = shutil.which("ffmpeg")
    return found or ""


@dataclass(slots=True)
class ServerConfig:
    """服务运行参数。"""

    host: str = "0.0.0.0"
    port: int = 8710
    data_dir: Path = Path("data")
    model: str = "htdemucs"
    device: str = "auto"
    shifts: int = 1
    overlap: float = 0.25
    max_upload_mb: int = 300
    keep_jobs: int = 200
    discovery_port: int = 47777
    ffmpeg: str = ""
    max_concurrent: int = 1
    warm_up_on_start: bool = True
    auth_file: str = ""
    service_name: str = "MusicSplit"

    @classmethod
    def from_env(cls) -> "ServerConfig":
        ffmpeg = _resolve_ffmpeg(_env_str("MUSICSPLIT_FFMPEG", ""))
        data_dir = Path(_env_str("MUSICSPLIT_DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
        config = cls(
            host=_env_str("MUSICSPLIT_HOST", "0.0.0.0"),
            port=_env_int("MUSICSPLIT_PORT", 8710),
            data_dir=data_dir,
            model=_env_str("MUSICSPLIT_MODEL", "htdemucs"),
            device=_env_str("MUSICSPLIT_DEVICE", "auto"),
            shifts=_env_int("MUSICSPLIT_SHIFTS", 1),
            overlap=_env_float("MUSICSPLIT_OVERLAP", 0.25),
            max_upload_mb=_env_int("MUSICSPLIT_MAX_UPLOAD_MB", 300),
            keep_jobs=_env_int("MUSICSPLIT_KEEP_JOBS", 200),
            discovery_port=_env_int("MUSICSPLIT_DISCOVERY_PORT", 47777),
            ffmpeg=ffmpeg,
            max_concurrent=_env_int("MUSICSPLIT_MAX_CONCURRENT", 1),
            warm_up_on_start=_env_str("MUSICSPLIT_WARM_UP", "1").lower() not in ("0", "false", "no", "off"),
            auth_file=_env_str("MUSICSPLIT_AUTH_FILE", ""),
            service_name=_env_str("MUSICSPLIT_SERVICE_NAME", "MusicSplit"),
        )
        config.data_dir.mkdir(parents=True, exist_ok=True)
        (config.data_dir / "jobs").mkdir(parents=True, exist_ok=True)
        return config

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024
