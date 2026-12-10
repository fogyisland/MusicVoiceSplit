"""任务数据模型与持久化记录。"""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELED = "canceled"


class OutputFormat(str, Enum):
    WAV = "wav"
    FLAC = "flac"
    MP3 = "mp3"


class StemMode(str, Enum):
    VOCALS = "vocals"  # 人声 + 伴奏（2 轨）
    FOUR = "four"  # 人声 / 鼓 / 贝斯 / 其他（4 轨）
    SIX = "six"  # 人声 / 鼓 / 贝斯 / 其他 / 吉他 / 钢琴（6 轨，htdemucs_6s）


@dataclass(slots=True)
class OutputFile:
    stem: str
    label: str
    file_name: str
    size_bytes: int
    duration_sec: float
    format: str


@dataclass(slots=True)
class JobRecord:
    job_id: str
    source_name: str
    status: JobStatus = JobStatus.QUEUED
    progress: float = 0.0
    stage: str = "排队中"
    message: str = ""
    stem_mode: StemMode = StemMode.VOCALS
    output_format: OutputFormat = OutputFormat.WAV
    device: str = ""
    model: str = ""
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    duration_sec: float = 0.0
    sample_rate: int = 0
    channels: int = 0
    outputs: List[OutputFile] = field(default_factory=list)
    cancel_requested: bool = False
    owner: str = ""

    @property
    def elapsed_sec(self) -> float:
        if self.started_at is None:
            return 0.0
        end = self.finished_at if self.finished_at is not None else time.time()
        return round(end - self.started_at, 1)

    def to_public_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        data["stem_mode"] = self.stem_mode.value
        data["output_format"] = self.output_format.value
        data["elapsed_sec"] = self.elapsed_sec
        data.pop("cancel_requested", None)
        return data

    def to_disk_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        data["stem_mode"] = self.stem_mode.value
        data["output_format"] = self.output_format.value
        return data

    @classmethod
    def from_disk_dict(cls, data: Dict[str, Any]) -> "JobRecord":
        payload = dict(data)
        payload["status"] = JobStatus(payload.get("status", JobStatus.QUEUED.value))
        payload["stem_mode"] = StemMode(payload.get("stem_mode", StemMode.VOCALS.value))
        payload["output_format"] = OutputFormat(payload.get("output_format", OutputFormat.WAV.value))
        outputs = [OutputFile(**item) for item in payload.pop("outputs", [])]
        payload.pop("elapsed_sec", None)
        record = cls(**payload)
        record.outputs = outputs
        return record


class JobStore:
    """线程安全的任务存储，按 job_id 分目录持久化到 data/jobs/<id>/。"""

    def __init__(self, root: Path, keep_jobs: int) -> None:
        if keep_jobs <= 0:
            raise ValueError("keep_jobs 必须为正整数")
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)
        self._keep_jobs = keep_jobs
        self._lock = threading.RLock()
        self._jobs: Dict[str, JobRecord] = {}
        self._load_existing()

    def _load_existing(self) -> None:
        for directory in sorted(self._root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if not directory.is_dir():
                continue
            meta = directory / "job.json"
            if not meta.is_file():
                continue
            try:
                payload = json.loads(meta.read_text(encoding="utf-8"))
                record = JobRecord.from_disk_dict(payload)
            except (OSError, ValueError, TypeError, KeyError) as exc:
                print(f"[jobs] 跳过损坏的任务记录 {meta}: {exc}")
                continue
            # 服务重启时未完成的任务标记为失败，避免客户端永远等待
            if record.status in (JobStatus.QUEUED, JobStatus.RUNNING):
                record.status = JobStatus.FAILED
                record.stage = "已中断"
                record.message = "服务重启导致任务中断，请重新上传。"
                record.finished_at = record.finished_at or time.time()
                self._persist(record)
            self._jobs[record.job_id] = record
        self.prune()

    def prune(self) -> None:
        """按数量清理已完成任务；运行期间也应由调用方触发。"""
        with self._lock:
            done = [
                job
                for job in self._jobs.values()
                if job.status in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELED)
            ]
            if len(done) <= self._keep_jobs:
                return
            done.sort(key=lambda job: job.created_at)
            stale = done[: len(done) - self._keep_jobs]
            for job in stale:
                self._jobs.pop(job.job_id, None)
        for job in stale:
            self._remove_dir(job.job_id)

    def drop_intermediates(self, job_id: str, drop_outputs: bool = False) -> None:
        """删除任务目录里不再需要的中间文件。

        默认保留最终的 outputs/；任务失败或取消时可传 drop_outputs=True
        清掉可能写了一半的成品。
        """
        directory = self.job_dir(job_id)
        if not directory.is_dir():
            return
        targets = list(directory.glob("source.*"))
        targets.append(directory / "working.wav")
        targets.extend(directory.glob("*.tmp.wav"))
        if drop_outputs:
            outputs = directory / "outputs"
            if outputs.is_dir():
                targets.extend(child for child in outputs.iterdir() if child.is_file())
        for child in targets:
            try:
                child.unlink(missing_ok=True)
            except OSError as exc:
                print(f"[jobs] 无法删除中间文件 {child}: {exc}")

    def _remove_dir(self, job_id: str) -> None:
        directory = self._root / job_id
        if not directory.is_dir():
            return
        for child in directory.iterdir():
            try:
                child.unlink()
            except OSError as exc:
                print(f"[jobs] 无法删除 {child}: {exc}")
        try:
            directory.rmdir()
        except OSError as exc:
            print(f"[jobs] 无法删除目录 {directory}: {exc}")

    def create(
        self,
        source_name: str,
        stem_mode: StemMode,
        output_format: OutputFormat,
        model: str,
        device: str,
        owner: str = "",
    ) -> JobRecord:
        job_id = uuid.uuid4().hex[:16]
        record = JobRecord(
            job_id=job_id,
            source_name=source_name,
            stem_mode=stem_mode,
            output_format=output_format,
            model=model,
            device=device,
            owner=owner,
        )
        with self._lock:
            self._jobs[job_id] = record
        self.job_dir(job_id).mkdir(parents=True, exist_ok=True)
        self._persist(record)
        return record

    def get(self, job_id: str) -> Optional[JobRecord]:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self, limit: int = 50) -> List[JobRecord]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda job: job.created_at, reverse=True)
        return jobs[: max(1, limit)]

    def update(self, record: JobRecord) -> None:
        with self._lock:
            self._jobs[record.job_id] = record
        self._persist(record)

    def delete(self, job_id: str) -> bool:
        with self._lock:
            existed = self._jobs.pop(job_id, None) is not None
        if existed:
            self._remove_dir(job_id)
        return existed

    def job_dir(self, job_id: str) -> Path:
        return self._root / job_id

    def _persist(self, record: JobRecord) -> None:
        directory = self.job_dir(record.job_id)
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "job.json"
        temp = directory / "job.json.tmp"
        try:
            temp.write_text(json.dumps(record.to_disk_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(target)
        except OSError as exc:
            print(f"[jobs] 写入 {target} 失败: {exc}")