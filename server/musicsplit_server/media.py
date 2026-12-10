"""音频探测、解码与编码工具（依赖 ffmpeg）。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import soundfile as sf

WORKING_SAMPLE_RATE = 44100
WORKING_CHANNELS = 2


class MediaError(RuntimeError):
    """音频处理失败。"""


@dataclass(slots=True)
class AudioInfo:
    duration_sec: float
    sample_rate: int
    channels: int
    codec: str


def which_ffmpeg(configured: str) -> str:
    if configured:
        candidate = Path(configured)
        if candidate.is_file():
            return str(candidate)
        found = shutil.which(configured)
        if found:
            return found
        raise MediaError(f"找不到 ffmpeg: {configured}")
    found = shutil.which("ffmpeg")
    if not found:
        raise MediaError("未找到 ffmpeg，请安装 ffmpeg 并加入 PATH，或设置 MUSICSPLIT_FFMPEG。")
    return found


def probe_audio(ffmpeg: str, source: Path) -> AudioInfo:
    """读取音频元数据。

    优先使用 ffprobe（只解析容器头，不解码音频数据）；ffprobe 不可用时
    回退到 `ffmpeg -f null`，后者会完整解码一遍文件，长音频可能较慢。
    """
    if not source.is_file():
        raise MediaError(f"源文件不存在: {source}")

    quick = _probe_with_ffprobe(ffmpeg, source)
    if quick is not None:
        return quick

    command = [ffmpeg, "-hide_banner", "-i", str(source), "-f", "null", "-"]
    completed = _run(command, timeout=120)
    text = completed.stderr
    duration = _extract_duration(text)
    sample_rate, channels, codec = _extract_stream(text)
    if duration <= 0:
        raise MediaError("无法解析音频时长，文件可能已损坏或不是音频。")
    return AudioInfo(duration_sec=duration, sample_rate=sample_rate, channels=channels, codec=codec)


def _probe_with_ffprobe(ffmpeg: str, source: Path) -> Optional[AudioInfo]:
    """用 ffprobe 快速读取时长与音频流参数，失败时返回 None 交给慢路径。"""
    payload = probe_json(ffmpeg, source)
    if not payload:
        return None
    format_info = payload.get("format") or {}
    try:
        duration = float(format_info.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= 0:
        return None

    streams = [
        stream
        for stream in payload.get("streams") or []
        if isinstance(stream, dict) and stream.get("codec_type") == "audio"
    ]
    first = streams[0] if streams else {}
    try:
        sample_rate = int(first.get("sample_rate") or WORKING_SAMPLE_RATE)
    except (TypeError, ValueError):
        sample_rate = WORKING_SAMPLE_RATE
    try:
        channels = int(first.get("channels") or WORKING_CHANNELS)
    except (TypeError, ValueError):
        channels = WORKING_CHANNELS
    codec = str(first.get("codec_name") or "unknown")
    return AudioInfo(
        duration_sec=duration,
        sample_rate=sample_rate if sample_rate > 0 else WORKING_SAMPLE_RATE,
        channels=channels if channels > 0 else WORKING_CHANNELS,
        codec=codec,
    )


def decode_to_wav(ffmpeg: str, source: Path, target: Path) -> AudioInfo:
    """把任意输入格式转成 44.1kHz 双声道 WAV，便于 demucs 稳定处理。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(source),
        "-vn",
        "-ac",
        str(WORKING_CHANNELS),
        "-ar",
        str(WORKING_SAMPLE_RATE),
        "-c:a",
        "pcm_s16le",
        str(target),
    ]
    _run(command, timeout=1800)
    if not target.is_file() or target.stat().st_size == 0:
        raise MediaError("解码失败，输出文件为空。")
    data, sample_rate = sf.read(str(target), dtype="float32", always_2d=True)
    duration = float(data.shape[0]) / float(sample_rate) if sample_rate > 0 else 0.0
    return AudioInfo(duration_sec=duration, sample_rate=sample_rate, channels=int(data.shape[1]), codec="pcm_s16le")


def load_waveform(wav_path: Path) -> tuple[np.ndarray, int]:
    if not wav_path.is_file():
        raise MediaError(f"待处理文件不存在: {wav_path}")
    data, sample_rate = sf.read(str(wav_path), dtype="float32", always_2d=True)
    if data.size == 0:
        raise MediaError("音频内容为空。")
    return data, int(sample_rate)


def write_waveform(wav_path: Path, data: np.ndarray, sample_rate: int) -> None:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(data, -1.0, 1.0)
    sf.write(str(wav_path), clipped, sample_rate, subtype="PCM_16")


def encode_output(ffmpeg: str, wav_path: Path, target: Path, fmt: str) -> None:
    """把中间 WAV 转成目标格式；目标格式不可用时保留 WAV。"""
    fmt = fmt.lower()
    if fmt == "wav":
        if target != wav_path:
            shutil.copyfile(wav_path, target)
        return
    codec_map = {
        "flac": ["-c:a", "flac", "-compression_level", "5"],
        "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    }
    codec_args = codec_map.get(fmt)
    if codec_args is None:
        raise MediaError(f"不支持的输出格式: {fmt}")
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(wav_path),
        "-vn",
        *codec_args,
        str(target),
    ]
    _run(command, timeout=1800)
    if not target.is_file() or target.stat().st_size == 0:
        raise MediaError(f"编码 {fmt} 失败，输出文件为空。")


def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise MediaError(f"无法执行 {command[0]}，请确认已安装。") from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaError(f"{command[0]} 执行超时（{timeout}s）。") from exc
    # ffmpeg 的 -f null 探测会返回 1（无输出文件），只在明显失败时抛错
    if completed.returncode not in (0, 1) and "Error" in (completed.stderr or ""):
        tail = (completed.stderr or "").strip().splitlines()[-6:]
        raise MediaError("ffmpeg 执行失败: " + " | ".join(tail))
    return completed


def _extract_duration(stderr: str) -> float:
    marker = "Duration: "
    index = stderr.find(marker)
    if index < 0:
        return 0.0
    fragment = stderr[index + len(marker) : index + len(marker) + 32]
    stamp = fragment.split(",")[0].strip()
    parts = stamp.split(":")
    if len(parts) != 3:
        return 0.0
    try:
        hours, minutes, seconds = (float(part) for part in parts)
    except ValueError:
        return 0.0
    return hours * 3600 + minutes * 60 + seconds


def _extract_stream(stderr: str) -> tuple[int, int, str]:
    marker = "Audio: "
    index = stderr.find(marker)
    if index < 0:
        return WORKING_SAMPLE_RATE, WORKING_CHANNELS, "unknown"
    line = stderr[index:].splitlines()[0]
    codec = line[len(marker) :].split(",")[0].strip().split(" ")[0]
    sample_rate = WORKING_SAMPLE_RATE
    rate_marker = ", "
    for token in line.split(","):
        token = token.strip()
        if token.endswith("Hz") and token[:-2].isdigit():
            sample_rate = int(token[:-2])
            break
    channels = WORKING_CHANNELS
    for token in line.split(","):
        token = token.strip()
        if token in ("mono", "stereo"):
            channels = 1 if token == "mono" else 2
            break
        if token.endswith(" channels") and token.split(" ")[0].isdigit():
            channels = int(token.split(" ")[0])
            break
    del rate_marker
    return sample_rate, channels, codec


def probe_json(ffmpeg: str, source: Path) -> Optional[dict]:
    """用 ffprobe（若存在）取更精确的元数据。"""
    ffprobe = _find_ffprobe(ffmpeg)
    if not ffprobe:
        return None
    command = [
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(source),
    ]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError:
        return None


def _find_ffprobe(ffmpeg: str) -> Optional[str]:
    """优先使用与 ffmpeg 同目录的 ffprobe，其次才查 PATH。"""
    name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
    if ffmpeg:
        sibling = Path(ffmpeg).with_name(name)
        if sibling.is_file():
            return str(sibling)
    return shutil.which("ffprobe")