"""分离工作进程的生命周期管理与任务调度。

对外只暴露"提交任务 / 取消任务 / 查询引擎状态"三个能力。
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from .config import ServerConfig
from .jobs import JobRecord, JobStatus, JobStore, OutputFile, StemMode


class WorkerError(RuntimeError):
    """工作进程相关的错误。"""


class WorkerManager:
    """串行执行分离任务，模型常驻子进程。"""

    def __init__(self, config: ServerConfig, store: JobStore) -> None:
        self._config = config
        self._store = store
        self._lock = threading.RLock()
        self._process: Optional[subprocess.Popen[str]] = None
        self._reader: Optional[threading.Thread] = None
        self._dispatcher: Optional[threading.Thread] = None
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._canceled: set[str] = set()
        self._current_job: Optional[str] = None
        self._job_done: Dict[str, threading.Event] = {}
        self._job_result: Dict[str, Dict[str, Any]] = {}
        self._payloads: Dict[str, Dict[str, Any]] = {}
        self._engine_info: Dict[str, Any] = {}
        self._ready_event = threading.Event()
        self._fatal_message: str = ""
        self._shutdown = threading.Event()
        self._started = False
        self._init_started = False

    # ---------------- 生命周期 ----------------

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
        self._dispatcher = threading.Thread(target=self._dispatch_loop, name="musicsplit-dispatcher", daemon=True)
        self._dispatcher.start()
        if self._config.warm_up_on_start:
            self.warm_up()

    def shutdown(self) -> None:
        self._shutdown.set()
        self._queue.put("__shutdown__")
        with self._lock:
            process = self._process
        if process is not None and process.poll() is None:
            try:
                self._send({"cmd": "shutdown"})
            except WorkerError as exc:
                print(f"[worker] 发送关闭命令失败: {exc}")
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                print("[worker] 工作进程未按时退出，强制结束。")
                process.kill()

    # ---------------- 对外接口 ----------------

    def warm_up(self) -> None:
        """启动时后台加载模型，让 /api/health 尽快从「加载中」变为「就绪」。"""

        def _warm() -> None:
            try:
                self._ensure_process()
                if self._begin_init():
                    self._send({"cmd": "init", "model": self._config.model, "device": self._config.device})
                    if self._ready_event.wait(timeout=900):
                        device = self._engine_info.get("device", self._config.device)
                        print(f"[worker] 模型预热完成（device={device}）。")
                    else:
                        print("[worker] 模型预热超时（首次运行需要下载模型），将在首个任务时重试。")
            except WorkerError as exc:
                print(f"[worker] 模型预热失败，将在首个任务时重试: {exc}")
            except BaseException as exc:  # noqa: BLE001 - 预热线程必须存活
                print(f"[worker] 模型预热异常: {exc}")

        threading.Thread(target=_warm, name="musicsplit-warmup", daemon=True).start()

    def submit(self, record: JobRecord, source_path: Path, out_dir: Path) -> None:
        payload = {
            "cmd": "separate",
            "job_id": record.job_id,
            "source": str(source_path),
            "out_dir": str(out_dir),
            "stem_mode": record.stem_mode.value,
            "format": record.output_format.value,
            "shifts": self._config.shifts,
            "overlap": self._config.overlap,
            # 6 轨模式使用 htdemucs_6s，worker 会按需切换并缓存对应模型
            "model": "htdemucs_6s" if record.stem_mode is StemMode.SIX else self._config.model,
        }
        with self._lock:
            self._job_done[record.job_id] = threading.Event()
            self._job_result.pop(record.job_id, None)
            self._payloads[record.job_id] = payload
        self._queue.put(record.job_id)

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            record = self._store.get(job_id)
            if record is None:
                return False
            if record.status in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELED):
                return False
            self._canceled.add(job_id)
            is_current = self._current_job == job_id
        if is_current:
            try:
                self._send({"cmd": "cancel", "job_id": job_id})
            except WorkerError as exc:
                print(f"[worker] 发送取消命令失败: {exc}")
                return False
        return True

    def status(self) -> Dict[str, Any]:
        with self._lock:
            process = self._process
            info = dict(self._engine_info)
            return {
                "running": process is not None and process.poll() is None,
                "ready": self._ready_event.is_set(),
                "current_job": self._current_job,
                "queued": self._queue.qsize(),
                "device": info.get("device", self._config.device),
                "model": info.get("model", self._config.model),
                "sample_rate": info.get("sample_rate", 44100),
                "sources": info.get("sources", []),
                "torch": info.get("torch", ""),
                "cuda": info.get("cuda", False),
                "fatal": self._fatal_message,
            }

    # ---------------- 内部：进程管理 ----------------

    def _ensure_process(self) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return
            python = sys.executable
            command = [python, "-u", "-m", "musicsplit_server.worker"]
            creationflags = 0
            if os.name == "nt":
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            env = dict(os.environ)
            env.setdefault("PYTHONIOENCODING", "utf-8")
            env.setdefault("PYTHONUTF8", "1")
            env.setdefault("PYTHONUNBUFFERED", "1")
            process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=str(Path(__file__).resolve().parent.parent),
                env=env,
                creationflags=creationflags,
            )
            self._process = process
            self._ready_event.clear()
            self._init_started = False
            self._reader = threading.Thread(
                target=self._read_loop, args=(process,), name="musicsplit-worker-reader", daemon=True
            )
            self._reader.start()
            stderr_reader = threading.Thread(
                target=self._stderr_loop, args=(process,), name="musicsplit-worker-stderr", daemon=True
            )
            stderr_reader.start()

    def _stderr_loop(self, process: subprocess.Popen[str]) -> None:
        stream = process.stderr
        if stream is None:
            return
        for line in stream:
            text = line.rstrip()
            if text:
                print(f"[worker:stderr] {text}")

    def _read_loop(self, process: subprocess.Popen[str]) -> None:
        stream = process.stdout
        if stream is None:
            return
        for line in stream:
            text = line.strip()
            if not text:
                continue
            try:
                event = json.loads(text)
            except json.JSONDecodeError:
                print(f"[worker] 非 JSON 输出: {text[:300]}")
                continue
            if isinstance(event, dict):
                self._handle_event(event)
        # stdout 关闭意味着进程退出
        with self._lock:
            if self._process is process:
                self._ready_event.clear()
                self._init_started = False
                current = self._current_job
            else:
                current = None
        print("[worker] 分离进程已退出。")
        if current is not None:
            self._fail_job(current, "分离进程意外退出，请重试。")

    def _handle_event(self, event: Dict[str, Any]) -> None:
        name = str(event.get("event", ""))
        if name == "log":
            print(f"[worker] {event.get('message', '')}")
            return
        if name in ("ready", "fatal"):
            if name == "ready":
                with self._lock:
                    self._engine_info = dict(event)
                    self._fatal_message = ""
                self._ready_event.set()
            else:
                self._fatal_message = str(event.get("message", "未知错误"))
                print(f"[worker] 致命错误: {self._fatal_message}")
                print(event.get("traceback", ""))
                self._ready_event.set()
                current = self._current_job
                if current is not None:
                    self._fail_job(current, self._fatal_message)
            return
        if name == "pong":
            return
        if name == "progress":
            job_id = str(event.get("job_id", ""))
            record = self._store.get(job_id)
            if record is None or record.status != JobStatus.RUNNING:
                return
            progress = float(event.get("progress", record.progress))
            record.progress = max(record.progress, min(1.0, progress))
            record.stage = str(event.get("stage", record.stage))
            self._store.update(record)
            return
        if name == "done":
            self._finish_job(event)
            return
        if name == "error":
            message = str(event.get("message", "分离失败"))
            print(f"[worker] 任务失败: {message}")
            print(event.get("traceback", ""))
            self._fail_job(str(event.get("job_id", "")), message)
            return
        if name == "canceled":
            self._cancel_job_finish(str(event.get("job_id", "")))
            return
        if name == "bye":
            return
        print(f"[worker] 未知事件: {name}")

    def _finish_job(self, event: Dict[str, Any]) -> None:
        job_id = str(event.get("job_id", ""))
        record = self._store.get(job_id)
        if record is None:
            return
        raw_outputs = event.get("outputs", [])
        outputs = [
            OutputFile(
                stem=str(item.get("stem", "")),
                label=str(item.get("label", "")),
                file_name=str(item.get("file_name", "")),
                size_bytes=int(item.get("size_bytes", 0)),
                duration_sec=float(item.get("duration_sec", 0.0)),
                format=str(item.get("format", record.output_format.value)),
            )
            for item in raw_outputs
        ]
        record.outputs = outputs
        record.progress = 1.0
        record.stage = "完成"
        record.status = JobStatus.DONE
        record.finished_at = time.time()
        record.duration_sec = float(event.get("duration_sec", record.duration_sec) or record.duration_sec)
        record.sample_rate = int(event.get("sample_rate", record.sample_rate) or record.sample_rate)
        record.channels = int(event.get("channels", record.channels) or record.channels)
        record.device = str(event.get("device", record.device) or record.device)
        self._store.update(record)
        self._notify(job_id, {"status": "done"})
        self._finalize_job(job_id)

    def _fail_job(self, job_id: str, message: str) -> None:
        if not job_id:
            return
        record = self._store.get(job_id)
        if record is None:
            return
        if record.status in (JobStatus.DONE, JobStatus.CANCELED, JobStatus.FAILED):
            return
        record.status = JobStatus.FAILED
        record.stage = "失败"
        record.message = message
        record.finished_at = time.time()
        self._store.update(record)
        self._notify(job_id, {"status": "failed"})
        self._finalize_job(job_id, drop_outputs=True)

    def _cancel_job_finish(self, job_id: str) -> None:
        if not job_id:
            return
        record = self._store.get(job_id)
        if record is None:
            return
        record.status = JobStatus.CANCELED
        record.stage = "已取消"
        record.message = "任务已取消。"
        record.finished_at = time.time()
        self._store.update(record)
        self._notify(job_id, {"status": "canceled"})
        self._finalize_job(job_id, drop_outputs=True)

    def _finalize_job(self, job_id: str, drop_outputs: bool = False) -> None:
        """任务进入终态后清掉中间文件，并按数量清理旧任务。"""
        try:
            self._store.drop_intermediates(job_id, drop_outputs=drop_outputs)
            self._store.prune()
        except Exception as exc:  # noqa: BLE001 - 清理失败不能影响任务状态
            print(f"[worker] 清理任务 {job_id} 失败: {exc}")

    def _notify(self, job_id: str, result: Dict[str, Any]) -> None:
        with self._lock:
            self._job_result[job_id] = result
            waiter = self._job_done.get(job_id)
        if waiter is not None:
            waiter.set()

    # ---------------- 内部：调度 ----------------

    def _dispatch_loop(self) -> None:
        while not self._shutdown.is_set():
            job_id = self._queue.get()
            if job_id == "__shutdown__":
                return
            with self._lock:
                canceled = job_id in self._canceled
                self._canceled.discard(job_id)
            if canceled:
                self._cancel_job_finish(job_id)
                continue
            record = self._store.get(job_id)
            if record is None:
                continue
            self._run_job(record)

    def _run_job(self, record: JobRecord) -> None:
        with self._lock:
            self._current_job = record.job_id
            payload = self._payloads.pop(record.job_id, None)
            waiter = self._job_done.get(record.job_id) or threading.Event()
            self._job_done[record.job_id] = waiter
        try:
            if payload is None or payload.get("job_id") != record.job_id:
                raise WorkerError("任务载荷丢失，请重新提交。")
            record.status = JobStatus.RUNNING
            record.stage = "加载模型" if not self._ready_event.is_set() else "启动分离"
            record.started_at = time.time()
            record.device = self._engine_info.get("device", self._config.device)
            self._store.update(record)

            self._ensure_process()
            if not self._ready_event.is_set():
                # init 只允许发起一次（预热线程可能已经在做）；其余等待同一个 ready 事件
                if self._begin_init():
                    self._send({"cmd": "init", "model": self._config.model, "device": self._config.device})
                if not self._ready_event.wait(timeout=900):
                    raise WorkerError("模型加载超时（15 分钟）。首次运行需要下载模型，请检查网络。")
                if self._fatal_message:
                    raise WorkerError(self._fatal_message)
                ready_record = self._store.get(record.job_id)
                if ready_record is not None:
                    ready_record.device = self._engine_info.get("device", ready_record.device)
                    ready_record.stage = "启动分离"
                    self._store.update(ready_record)

            current = self._store.get(record.job_id)
            if current is None:
                return
            if current.status == JobStatus.CANCELED:
                self._notify(record.job_id, {"status": "canceled"})
                return

            self._send(payload)
            waiter.wait(timeout=3 * 3600)
            if not waiter.is_set():
                self._fail_job(record.job_id, "任务超时（3 小时）。")
        except WorkerError as exc:
            self._fail_job(record.job_id, str(exc))
        except BaseException as exc:  # noqa: BLE001 - 调度线程必须存活
            self._fail_job(record.job_id, f"调度异常: {exc}")
        finally:
            with self._lock:
                self._current_job = None
                self._job_done.pop(record.job_id, None)
                self._job_result.pop(record.job_id, None)

    def _begin_init(self) -> bool:
        """保证 init 命令只发送一次（启动预热与首个任务可能并发）。"""
        with self._lock:
            if self._init_started or self._ready_event.is_set():
                return False
            self._init_started = True
            return True

    def _send(self, payload: Dict[str, Any]) -> None:
        with self._lock:
            process = self._process
            if process is None or process.poll() is not None or process.stdin is None:
                raise WorkerError("分离进程不可用。")
            try:
                process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                process.stdin.flush()
            except OSError as exc:
                raise WorkerError(f"与分离进程通信失败: {exc}") from exc