"""分离工作进程。

作为常驻子进程运行，通过 stdin/stdout 的按行 JSON 协议与主服务通信。
这样做的原因是：
1. 模型只加载一次，常驻显存，避免每个任务重复加载；
2. 分离计算不阻塞 API 事件循环；
3. 支持通过回调抛出 KeyboardInterrupt 精确取消任务；
4. 子进程崩溃不会拖垮整个服务。

协议（每行一个 JSON）：
  命令: {"cmd": "init", "model": "htdemucs", "device": "auto"}
        {"cmd": "separate", "job_id": "...", "source": "...", "out_dir": "...",
         "stem_mode": "vocals|four", "format": "wav|flac|mp3", "shifts": 1, "overlap": 0.25}
        {"cmd": "cancel", "job_id": "..."}
        {"cmd": "ping"}
        {"cmd": "shutdown"}
  事件: {"event": "ready", ...} / {"event": "progress", ...} / {"event": "done", ...}
        {"event": "error", ...} / {"event": "canceled", ...} / {"event": "pong"} / {"event": "bye"}

分离在独立线程中执行，主线程持续读取命令，因此 cancel 能在计算过程中生效。
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import traceback
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

VOCAL_SOURCE = "vocals"
STEM_LABELS = {
    "vocals": "人声",
    "no_vocals": "伴奏",
    "drums": "鼓",
    "bass": "贝斯",
    "other": "其他",
    "guitar": "吉他",
    "piano": "钢琴",
}
FOUR_STEM_ORDER = ("vocals", "drums", "bass", "other")
SIX_STEM_ORDER = ("vocals", "drums", "bass", "other", "guitar", "piano")
# 6 轨模式需要专用的 htdemucs_6s 模型（其余模式用默认模型即可）
MODEL_BY_STEM_MODE = {"six": "htdemucs_6s"}

_emit_lock = threading.Lock()


def emit(payload: Dict[str, Any]) -> None:
    """向父进程发送一个事件（单行 JSON，UTF-8）。"""
    line = json.dumps(payload, ensure_ascii=False) + "\n"
    with _emit_lock:
        try:
            sys.stdout.write(line)
            sys.stdout.flush()
        except (BrokenPipeError, ValueError):
            # 父进程已退出，直接结束
            raise SystemExit(0)


def emit_log(message: str) -> None:
    emit({"event": "log", "message": message})


class SeparatorHost:
    """持有 demucs 模型，按命令执行分离。"""

    def __init__(self, model_name: str, device: str) -> None:
        import torch

        self._torch = torch
        resolved = self._resolve_device(device)
        self._device = resolved
        self._model_name = model_name
        self._model = _load_model(model_name)
        self._model.eval()
        self._model.to(resolved)
        self._sources = list(self._model.sources)
        self._sample_rate = int(self._model.samplerate)
        self._cancel_lock = threading.Lock()
        self._cancel_job_id: Optional[str] = None

    def _resolve_device(self, requested: str) -> str:
        import torch

        if requested in ("", "auto"):
            return "cuda" if torch.cuda.is_available() else "cpu"
        if requested == "cuda" and not torch.cuda.is_available():
            emit_log("请求使用 CUDA 但不可用，回退到 CPU。")
            return "cpu"
        if requested not in ("cpu", "cuda"):
            emit_log(f"未知设备 {requested}，回退到 cpu。")
            return "cpu"
        return requested

    @property
    def info(self) -> Dict[str, Any]:
        return {
            "event": "ready",
            "device": self._device,
            "model": self._model_name,
            "sources": self._sources,
            "sample_rate": self._sample_rate,
            "torch": self._torch.__version__,
            "cuda": self._torch.cuda.is_available(),
        }

    def cancel(self, job_id: str) -> None:
        with self._cancel_lock:
            self._cancel_job_id = job_id
        emit_log(f"已收到取消请求: {job_id}")

    def release(self) -> None:
        """释放模型显存/内存，供模型切换时调用。"""
        try:
            if self._model is not None:
                self._model.to("cpu")
        except BaseException as exc:  # noqa: BLE001 - 释放失败不阻断切换
            emit_log(f"模型释放到 CPU 失败: {exc}")
        try:
            if self._torch.cuda.is_available():
                self._torch.cuda.empty_cache()
        except BaseException as exc:  # noqa: BLE001
            emit_log(f"清理显存缓存失败: {exc}")
        self._model = None

    def _is_canceled(self, job_id: str) -> bool:
        with self._cancel_lock:
            return self._cancel_job_id == job_id

    def _clear_cancel(self) -> None:
        with self._cancel_lock:
            self._cancel_job_id = None

    def separate(self, command: Dict[str, Any]) -> None:
        from demucs.apply import apply_model

        job_id = str(command["job_id"])
        source = Path(str(command["source"]))
        out_dir = Path(str(command["out_dir"]))
        stem_mode = str(command.get("stem_mode", "vocals"))
        fmt = str(command.get("format", "wav")).lower()
        shifts = int(command.get("shifts", 1))
        overlap = float(command.get("overlap", 0.25))

        if not source.is_file():
            raise RuntimeError(f"待分离文件不存在: {source}")

        out_dir.mkdir(parents=True, exist_ok=True)
        self._clear_cancel()
        emit({"event": "progress", "job_id": job_id, "progress": 0.02, "stage": "读取音频"})

        import soundfile as sf

        data, sample_rate = sf.read(str(source), dtype="float32", always_2d=True)
        if data.size == 0:
            raise RuntimeError("音频内容为空。")
        duration_sec = float(data.shape[0]) / float(sample_rate)

        channels = int(data.shape[1])
        if channels == 1:
            data = np.repeat(data, 2, axis=1)
        elif channels > 2:
            data = data[:, :2]

        if sample_rate != self._sample_rate:
            emit({"event": "progress", "job_id": job_id, "progress": 0.05, "stage": "重采样"})
            data = _resample(data, sample_rate, self._sample_rate)

        emit({"event": "progress", "job_id": job_id, "progress": 0.08, "stage": "准备模型输入"})

        tensor = self._torch.from_numpy(np.ascontiguousarray(data.T))
        ref = tensor.mean(0)
        mean = ref.mean()
        std = ref.std() + 1e-8
        normalized = ((tensor - mean) / std)[None]

        audio_length = int(tensor.shape[-1])
        last_emitted = [0.0]

        def on_progress(payload: Dict[str, Any]) -> None:
            if self._is_canceled(job_id):
                raise KeyboardInterrupt("用户取消")
            shift_idx = int(payload.get("shift_idx", 0) or 0)
            model_idx = int(payload.get("model_idx_in_bag", 0) or 0)
            models_total = max(1, int(payload.get("models", 1) or 1))
            segment_offset = int(payload.get("segment_offset", 0) or 0)
            position = min(1.0, segment_offset / max(1, audio_length))
            total_units = max(1, shifts * models_total)
            fraction = (shift_idx * models_total + model_idx + position) / total_units
            progress = 0.1 + 0.75 * max(0.0, min(1.0, fraction))
            if progress - last_emitted[0] < 0.01:
                return
            last_emitted[0] = progress
            emit(
                {
                    "event": "progress",
                    "job_id": job_id,
                    "progress": round(progress, 4),
                    "stage": "AI 分离中",
                }
            )

        emit({"event": "progress", "job_id": job_id, "progress": 0.1, "stage": "AI 分离中"})

        try:
            with self._torch.no_grad():
                estimates = apply_model(
                    self._model,
                    normalized,
                    device=self._device,
                    shifts=shifts,
                    overlap=overlap,
                    split=True,
                    progress=False,
                    callback=on_progress,
                    callback_arg={"audio_length": audio_length},
                )
        finally:
            self._clear_cancel()

        estimates = estimates * std + mean
        stems: Dict[str, np.ndarray] = {}
        for index, name in enumerate(self._model.sources):
            stems[name] = np.ascontiguousarray(estimates[0, index].detach().cpu().numpy().T)

        emit({"event": "progress", "job_id": job_id, "progress": 0.88, "stage": "写入文件"})

        targets = self._build_targets(stems, stem_mode)
        outputs = []
        for stem_name, label, array in targets:
            file_name = f"{stem_name}.{fmt}"
            final_path = out_dir / file_name
            temp_wav = out_dir / f"{stem_name}.tmp.wav"
            _write_wav(temp_wav, array, self._sample_rate)
            try:
                _encode(temp_wav, final_path, fmt)
            finally:
                if temp_wav.exists() and temp_wav != final_path:
                    try:
                        temp_wav.unlink()
                    except OSError as exc:
                        emit_log(f"删除临时文件 {temp_wav} 失败: {exc}")
            if not final_path.is_file() or final_path.stat().st_size == 0:
                raise RuntimeError(f"输出文件写入失败: {final_path}")
            outputs.append(
                {
                    "stem": stem_name,
                    "label": label,
                    "file_name": file_name,
                    "size_bytes": final_path.stat().st_size,
                    "duration_sec": round(float(array.shape[0]) / float(self._sample_rate), 2),
                    "format": fmt,
                }
            )

        emit(
            {
                "event": "done",
                "job_id": job_id,
                "outputs": outputs,
                "duration_sec": round(duration_sec, 2),
                "sample_rate": self._sample_rate,
                "channels": 2,
                "device": self._device,
            }
        )

    def _build_targets(self, stems: Dict[str, np.ndarray], stem_mode: str):
        if stem_mode in ("four", "six"):
            order = SIX_STEM_ORDER if stem_mode == "six" else FOUR_STEM_ORDER
            targets = []
            for name in order:
                if name in stems:
                    targets.append((name, STEM_LABELS.get(name, name), stems[name]))
            if not targets:
                raise RuntimeError(f"模型未输出预期音轨，实际输出: {list(stems.keys())}")
            if stem_mode == "six" and VOCAL_SOURCE not in stems:
                raise RuntimeError("6 轨模式需要 htdemucs_6s 模型，请确认已下载权重。")
            return targets
        if VOCAL_SOURCE not in stems:
            raise RuntimeError(f"模型未输出人声轨，实际输出: {list(stems.keys())}")
        vocals = stems[VOCAL_SOURCE]
        accompaniment = np.zeros_like(vocals)
        for name, value in stems.items():
            if name != VOCAL_SOURCE:
                accompaniment += value
        return [
            (VOCAL_SOURCE, STEM_LABELS[VOCAL_SOURCE], vocals),
            ("no_vocals", STEM_LABELS["no_vocals"], accompaniment),
        ]


def _load_model(model_name: str):
    """
    加载 demucs 模型。

    demucs 4.x 会先访问 HuggingFace 检查更新，网络不畅时每次要重试约 90 秒。
    这里采用「本地缓存优先」策略：若本地已有权重，直接按离线模式加载；
    只有当本地确实没有缓存时才联网下载，并给出明确提示。
    """
    from demucs.pretrained import get_model

    cached = _find_cached_checkpoint(model_name)
    if cached is not None:
        os.environ["HF_HUB_OFFLINE"] = "1"
        emit_log(f"使用本地模型缓存: {cached.name}")
        return get_model(model_name)

    emit_log(f"本地未找到模型 {model_name} 缓存，开始下载（首次运行约 80 MB，请保持网络畅通）…")
    os.environ.pop("HF_HUB_OFFLINE", None)
    model = get_model(model_name)
    emit_log("模型下载完成。")
    return model


def _find_cached_checkpoint(model_name: str) -> Optional[Path]:
    """在常见缓存位置查找与模型名对应的权重文件。"""
    candidates: list[Path] = []
    torch_home = os.environ.get("TORCH_HOME")
    if torch_home:
        candidates.append(Path(torch_home) / "hub" / "checkpoints")
    candidates.append(Path.home() / ".cache" / "torch" / "hub" / "checkpoints")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "torch" / "hub" / "checkpoints")

    known_signatures = {
        "htdemucs": "955717e8",
        "htdemucs_ft": "f7e0c4bc",
        "htdemucs_6s": "5c90dfd2",
    }
    prefix = known_signatures.get(model_name, "")

    for directory in candidates:
        if not directory.is_dir():
            continue
        try:
            for entry in directory.iterdir():
                if entry.suffix != ".th" or not entry.is_file() or entry.stat().st_size < 1024 * 1024:
                    continue
                if prefix:
                    if entry.name.startswith(prefix):
                        return entry
                else:
                    return entry
        except OSError as exc:
            emit_log(f"读取缓存目录 {directory} 失败: {exc}")
    return None


def _resample(data: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """线性插值重采样，避免额外依赖 torchaudio 带来的版本问题。"""
    if src_rate <= 0 or dst_rate <= 0:
        raise RuntimeError(f"非法采样率: {src_rate} -> {dst_rate}")
    if src_rate == dst_rate:
        return data
    target_len = int(round(data.shape[0] * dst_rate / src_rate))
    if target_len <= 1:
        raise RuntimeError("音频过短，无法处理。")
    src_positions = np.linspace(0.0, 1.0, num=data.shape[0], endpoint=False)
    dst_positions = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
    result = np.empty((target_len, data.shape[1]), dtype=np.float32)
    for channel in range(data.shape[1]):
        result[:, channel] = np.interp(dst_positions, src_positions, data[:, channel]).astype(np.float32)
    return result


def _write_wav(path: Path, array: np.ndarray, sample_rate: int) -> None:
    import soundfile as sf

    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(array, -1.0, 1.0).astype(np.float32)
    sf.write(str(path), clipped, sample_rate, subtype="FLOAT")


def _encode(wav_path: Path, target: Path, fmt: str) -> None:
    import shutil
    import subprocess

    if fmt == "wav":
        if wav_path != target:
            shutil.move(str(wav_path), str(target))
        return
    codec_map = {
        "flac": ["-c:a", "flac", "-compression_level", "5"],
        "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
    }
    codec_args = codec_map.get(fmt)
    if codec_args is None:
        raise RuntimeError(f"不支持的输出格式: {fmt}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("未找到 ffmpeg，无法输出该格式。")
    command = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(wav_path), "-vn", *codec_args, str(target)]
    completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    if completed.returncode != 0 or not target.is_file() or target.stat().st_size == 0:
        tail = (completed.stderr or "").strip().splitlines()[-5:]
        raise RuntimeError("ffmpeg 编码失败: " + " | ".join(tail))


class CommandRunner:
    """主线程读命令，分离线程执行任务。"""

    def __init__(self) -> None:
        self._commands: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._host: Optional[SeparatorHost] = None
        self._host_lock = threading.Lock()
        self._model_name = "htdemucs"
        self._device = "auto"
        self._job_thread: Optional[threading.Thread] = None
        self._shutdown = threading.Event()

    def ensure_host(self, model: str = "") -> SeparatorHost:
        """确保已加载指定模型的宿主；模型名变化时重建（如默认模型 ↔ htdemucs_6s）。"""
        with self._host_lock:
            if self._host is not None:
                if not model or self._model_name == model:
                    return self._host
                self._host.release()
                emit_log(f"切换模型: {self._model_name} -> {model}")
                self._host = None
            if model:
                self._model_name = model
            self._host = SeparatorHost(self._model_name, self._device)
            return self._host

    def read_stdin(self) -> None:
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                command = json.loads(line)
            except json.JSONDecodeError:
                emit_log(f"无法解析命令: {line[:200]}")
                continue
            if isinstance(command, dict):
                self._commands.put(command)
        self._commands.put({"cmd": "shutdown"})

    def run(self) -> int:
        reader = threading.Thread(target=self.read_stdin, name="stdin-reader", daemon=True)
        reader.start()
        while True:
            command = self._commands.get()
            action = str(command.get("cmd", ""))
            if action == "shutdown":
                self._shutdown.set()
                self._wait_job_thread()
                emit({"event": "bye"})
                return 0
            if action == "ping":
                with self._host_lock:
                    loaded = self._host is not None
                emit({"event": "pong", "loaded": loaded})
                continue
            if action == "cancel":
                job_id = str(command.get("job_id", ""))
                with self._host_lock:
                    host = self._host
                if host is not None and job_id:
                    host.cancel(job_id)
                continue
            if action == "init":
                self._model_name = str(command.get("model", self._model_name))
                self._device = str(command.get("device", self._device))
                self._init_host()
                continue
            if action == "separate":
                if self._job_thread is not None and self._job_thread.is_alive():
                    emit(
                        {
                            "event": "error",
                            "job_id": str(command.get("job_id", "")),
                            "message": "引擎正忙，请稍后重试。",
                        }
                    )
                    continue
                self._job_thread = threading.Thread(
                    target=self._run_job, args=(command,), name="separator-job", daemon=True
                )
                self._job_thread.start()
                continue
            emit_log(f"未知命令: {action}")

    def _init_host(self) -> None:
        emit({"event": "progress", "job_id": "", "progress": 0.0, "stage": "加载模型"})
        try:
            host = self.ensure_host()
            emit(host.info)
        except BaseException as exc:  # noqa: BLE001 - 需要把任何加载失败反馈给父进程
            emit({"event": "fatal", "message": f"模型加载失败: {exc}", "traceback": traceback.format_exc()})

    def _run_job(self, command: Dict[str, Any]) -> None:
        job_id = str(command.get("job_id", ""))
        try:
            host = self.ensure_host(str(command.get("model", "")))
            emit(host.info)
            host.separate(command)
        except KeyboardInterrupt:
            emit({"event": "canceled", "job_id": job_id})
        except BaseException as exc:  # noqa: BLE001 - 单任务失败不能杀死常驻进程
            emit(
                {
                    "event": "error",
                    "job_id": job_id,
                    "message": str(exc),
                    "traceback": traceback.format_exc(),
                }
            )

    def _wait_job_thread(self) -> None:
        thread = self._job_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=15)


def main() -> int:
    runner = CommandRunner()
    return runner.run()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:  # noqa: BLE001
        emit({"event": "fatal", "message": "工作进程异常退出", "traceback": traceback.format_exc()})
        sys.exit(1)