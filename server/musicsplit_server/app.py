"""FastAPI 应用：暴露分离任务的完整 REST 接口。"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import socket
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator, Optional
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .auth import TokenRegistry
from .config import ServerConfig
from .jobs import JobStatus, JobStore, OutputFormat, StemMode
from .media import MediaError, decode_to_wav, probe_audio, which_ffmpeg
from .worker_manager import WorkerManager

logger = logging.getLogger("musicsplit.api")

ALLOWED_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".flac",
    ".m4a",
    ".aac",
    ".ogg",
    ".opus",
    ".wma",
    ".aiff",
    ".aif",
    ".mp4",
    ".mkv",
    ".mov",
    ".webm",
    ".amr",
}

STEM_FILE_NAME = {
    "vocals": "人声",
    "no_vocals": "伴奏",
    "drums": "鼓",
    "bass": "贝斯",
    "other": "其他",
    "guitar": "吉他",
    "piano": "钢琴",
}


class DiscoveryBeacon:
    """通过 UDP 广播让局域网客户端自动发现服务。"""

    def __init__(self, config: ServerConfig) -> None:
        self._config = config
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="musicsplit-discovery", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)

    def _loop(self) -> None:
        payload = json.dumps(
            {
                "service": self._config.service_name,
                "kind": "engine",
                "version": __version__,
                "port": self._config.port,
                "path": "/api",
            },
            ensure_ascii=False,
        ).encode("utf-8")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            while not self._stop.is_set():
                try:
                    sock.sendto(payload, ("255.255.255.255", self._config.discovery_port))
                except OSError as exc:
                    print(f"[discovery] 广播失败: {exc}")
                self._stop.wait(3.0)
        finally:
            sock.close()


def _build_lifespan(settings: ServerConfig, manager: WorkerManager):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        manager.start()
        beacon = DiscoveryBeacon(settings)
        beacon.start()
        app.state.discovery = beacon
        try:
            yield
        finally:
            beacon.stop()
            manager.shutdown()

    return lifespan


def create_app(config: Optional[ServerConfig] = None) -> FastAPI:
    settings = config or ServerConfig.from_env()
    store = JobStore(settings.jobs_dir, settings.keep_jobs)
    manager = WorkerManager(settings, store)
    ffmpeg = which_ffmpeg(settings.ffmpeg)

    app = FastAPI(
        title="MusicSplit 分离服务",
        description="基于 Demucs 的人声 / 伴奏分离服务，供 Web、WPF 桌面端与安卓端调用。",
        version=__version__,
        lifespan=_build_lifespan(settings, manager),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.config = settings
    app.state.store = store
    app.state.manager = manager
    auth = TokenRegistry(settings.auth_file)
    app.state.auth = auth

    def _require_user(request: Request) -> str:
        """鉴权开启时校验 token 并返回用户名；关闭时返回空串（完全开放）。"""
        token = auth.extract_token(request)
        user = auth.authenticate(token)
        if user is None:
            raise HTTPException(
                status_code=401,
                detail="需要有效的访问令牌：Authorization: Bearer <token>",
            )
        return user

    def _ensure_visible(record, user: str) -> None:
        """任务按用户隔离：鉴权开启时只能看到自己的任务（旧匿名任务仅开放模式可见）。"""
        if auth.enabled and record.owner != user:
            raise HTTPException(status_code=404, detail="任务不存在。")

    # ---------------- 基础信息 ----------------

    @app.get("/api/health")
    async def health() -> dict:
        engine = manager.status()
        return {
            "service": settings.service_name,
            "kind": "engine",
            "version": __version__,
            "status": "ok",
            "time": time.time(),
            "engine": engine,
            "auth_required": auth.enabled,
            "limits": {
                "max_upload_mb": settings.max_upload_mb,
                "formats": [item.value for item in OutputFormat],
                "stem_modes": [item.value for item in StemMode],
            },
        }

    @app.get("/api/engine")
    async def engine_status() -> dict:
        return manager.status()

    # ---------------- 任务 ----------------

    @app.post("/api/jobs", status_code=201)
    async def create_job(
        request: Request,
        file: UploadFile = File(..., description="待分离的音频或视频文件"),
        stem_mode: str = Form("vocals"),
        output_format: str = Form("wav"),
    ) -> JSONResponse:
        user = _require_user(request)
        try:
            mode = StemMode(stem_mode)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"不支持的分离模式: {stem_mode}") from exc
        try:
            fmt = OutputFormat(output_format)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"不支持的输出格式: {output_format}") from exc

        original_name = file.filename or "audio"
        suffix = Path(original_name).suffix.lower()
        if suffix not in ALLOWED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"不支持的文件类型 {suffix or '(无扩展名)'}，可用类型: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
            )

        record = store.create(
            source_name=original_name,
            stem_mode=mode,
            output_format=fmt,
            model=settings.model,
            device=manager.status().get("device", settings.device),
            owner=user,
        )
        job_dir = store.job_dir(record.job_id)
        upload_path = job_dir / f"source{suffix}"

        try:
            written = await _save_upload(file, upload_path, settings.max_upload_bytes)
        except BaseException:
            # 超限、磁盘错误或客户端断连时不要留下永远不会被调度的“幽灵任务”
            store.delete(record.job_id)
            raise
        finally:
            await file.close()

        if written == 0:
            store.delete(record.job_id)
            raise HTTPException(status_code=400, detail="上传的文件为空。")

        try:
            info = await asyncio.to_thread(probe_audio, ffmpeg, upload_path)
            record.duration_sec = round(info.duration_sec, 2)
            record.sample_rate = info.sample_rate
            record.channels = info.channels
            record.stage = "解码中"
            record.progress = 0.01
            store.update(record)
            working = job_dir / "working.wav"
            decoded = await asyncio.to_thread(decode_to_wav, ffmpeg, upload_path, working)
            record.duration_sec = round(decoded.duration_sec, 2)
            record.sample_rate = decoded.sample_rate
            record.channels = decoded.channels
            store.update(record)
        except MediaError as exc:
            record.status = JobStatus.FAILED
            record.stage = "失败"
            record.message = str(exc)
            record.finished_at = time.time()
            store.update(record)
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        manager.submit(record, job_dir / "working.wav", job_dir / "outputs")
        current = store.get(record.job_id)
        assert current is not None
        return JSONResponse(status_code=201, content={"job": current.to_public_dict()})

    @app.get("/api/jobs")
    async def list_jobs(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict:
        user = _require_user(request)
        jobs = [job.to_public_dict() for job in store.list(limit) if not auth.enabled or job.owner == user]
        return {"jobs": jobs, "count": len(jobs)}

    @app.get("/api/jobs/{job_id}")
    async def get_job(job_id: str, request: Request) -> dict:
        user = _require_user(request)
        record = store.get(job_id)
        if record is None:
            raise HTTPException(status_code=404, detail="任务不存在。")
        _ensure_visible(record, user)
        return {"job": record.to_public_dict()}

    @app.post("/api/jobs/{job_id}/cancel")
    async def cancel_job(job_id: str, request: Request) -> dict:
        user = _require_user(request)
        record = store.get(job_id)
        if record is None:
            raise HTTPException(status_code=404, detail="任务不存在。")
        _ensure_visible(record, user)
        if record.status in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELED):
            return {"job": record.to_public_dict(), "canceled": False}
        accepted = manager.cancel(job_id)
        current = store.get(job_id) or record
        return {"job": current.to_public_dict(), "canceled": accepted}

    @app.delete("/api/jobs/{job_id}")
    async def delete_job(job_id: str, request: Request) -> dict:
        user = _require_user(request)
        record = store.get(job_id)
        if record is None:
            raise HTTPException(status_code=404, detail="任务不存在。")
        _ensure_visible(record, user)
        if record.status == JobStatus.RUNNING:
            raise HTTPException(status_code=409, detail="任务正在运行，请先取消。")
        shutil.rmtree(store.job_dir(job_id), ignore_errors=True)
        removed = store.delete(job_id)
        return {"deleted": removed}

    @app.get("/api/jobs/{job_id}/events")
    async def job_events(job_id: str, request: Request, timeout: int = Query(default=1800, ge=30, le=7200)):
        user = _require_user(request)
        record = store.get(job_id)
        if record is None:
            raise HTTPException(status_code=404, detail="任务不存在。")
        _ensure_visible(record, user)

        async def stream() -> AsyncIterator[bytes]:
            deadline = time.time() + timeout
            last_payload = ""
            idle_ticks = 0
            while True:
                if await request.is_disconnected():
                    return
                current = store.get(job_id)
                if current is None:
                    yield _sse({"event": "deleted"})
                    return
                payload = json.dumps(current.to_public_dict(), ensure_ascii=False, default=str)
                if payload != last_payload:
                    last_payload = payload
                    idle_ticks = 0
                    yield _sse({"event": "update", "job": json.loads(payload)})
                else:
                    idle_ticks += 1
                    if idle_ticks % 15 == 0:
                        yield b": keep-alive\n\n"
                if current.status in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELED):
                    yield _sse({"event": "end", "job": json.loads(payload)})
                    return
                if time.time() > deadline:
                    yield _sse({"event": "timeout"})
                    return
                await asyncio.sleep(0.6)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
        )

    @app.get("/api/jobs/{job_id}/audio/{stem}")
    async def stream_stem(job_id: str, stem: str, request: Request):
        """内联播放（不触发下载）。"""
        user = _require_user(request)
        record, path, target = _resolve_stem(store, job_id, stem)
        _ensure_visible(record, user)
        return FileResponse(path, media_type=_media_type(target.format))

    @app.get("/api/jobs/{job_id}/files/{stem}")
    async def download_stem(job_id: str, stem: str, request: Request):
        user = _require_user(request)
        record, path, target = _resolve_stem(store, job_id, stem)
        _ensure_visible(record, user)
        base_name = Path(record.source_name).stem or "track"
        filename = f"{base_name}-{STEM_FILE_NAME.get(stem, stem)}.{target.format}"
        return FileResponse(
            path,
            media_type=_media_type(target.format),
            filename=filename,
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"},
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理异常: %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "服务器内部错误，请查看引擎日志。"})

    static_dir = Path(__file__).resolve().parent / "static"
    if static_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

    return app


def _resolve_stem(store: JobStore, job_id: str, stem: str):
    record = store.get(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="任务不存在。")
    if record.status != JobStatus.DONE:
        raise HTTPException(status_code=409, detail="任务尚未完成。")
    target = next((item for item in record.outputs if item.stem == stem), None)
    if target is None:
        raise HTTPException(status_code=404, detail=f"没有名为 {stem} 的音轨。")
    path = store.job_dir(job_id) / "outputs" / target.file_name
    if not path.is_file():
        raise HTTPException(status_code=410, detail="输出文件已被清理，请重新分离。")
    return record, path, target


def _media_type(fmt: str) -> str:
    return {
        "wav": "audio/wav",
        "flac": "audio/flac",
        "mp3": "audio/mpeg",
    }.get(fmt, "application/octet-stream")


def _sse(payload: dict) -> bytes:
    return f"data: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n".encode("utf-8")


async def _save_upload(upload: UploadFile, target: Path, max_bytes: int) -> int:
    """分块落盘，避免大文件占满内存，同时强制大小上限。"""
    target.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    chunk_size = 1024 * 1024
    handle = None
    try:
        handle = target.open("wb")
        while True:
            chunk = await upload.read(chunk_size)
            if not chunk:
                break
            written += len(chunk)
            if written > max_bytes:
                handle.close()
                handle = None
                target.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"文件超过 {max_bytes // (1024 * 1024)} MB 限制。",
                )
            handle.write(chunk)
    except HTTPException:
        raise
    except OSError as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"保存上传文件失败: {exc}") from exc
    finally:
        if handle is not None:
            handle.close()
    return written