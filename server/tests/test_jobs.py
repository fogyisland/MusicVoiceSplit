"""JobStore 的持久化、清理与中间文件行为。"""

from __future__ import annotations

import json

from musicsplit_server.jobs import (
    JobRecord,
    JobStatus,
    JobStore,
    OutputFile,
    OutputFormat,
    StemMode,
)


def make_store(tmp_path, keep_jobs: int = 1) -> JobStore:
    return JobStore(tmp_path / "jobs", keep_jobs)


def create_job(store: JobStore, name: str, created_at: float | None = None) -> JobRecord:
    record = store.create(name, StemMode.VOCALS, OutputFormat.WAV, "htdemucs", "cpu")
    if created_at is not None:
        record.created_at = created_at
        store.update(record)
    return record


def mark(store: JobStore, record: JobRecord, status: JobStatus) -> None:
    record.status = status
    record.finished_at = record.created_at + 1.0
    store.update(record)


def test_prune_keeps_newest_finished_job(tmp_path):
    store = make_store(tmp_path, keep_jobs=1)
    old = create_job(store, "old.wav", created_at=1.0)
    new = create_job(store, "new.wav", created_at=2.0)
    mark(store, old, JobStatus.DONE)
    mark(store, new, JobStatus.DONE)

    store.prune()

    assert [job.source_name for job in store.list()] == ["new.wav"]
    assert not store.job_dir(old.job_id).exists()


def test_prune_never_removes_active_jobs(tmp_path):
    store = make_store(tmp_path, keep_jobs=1)
    old = create_job(store, "old.wav", created_at=1.0)
    queued = create_job(store, "queued.wav", created_at=2.0)
    new = create_job(store, "new.wav", created_at=3.0)
    mark(store, old, JobStatus.DONE)
    mark(store, new, JobStatus.DONE)

    store.prune()

    names = {job.source_name for job in store.list()}
    assert queued.source_name in names
    assert new.source_name in names
    assert old.source_name not in names


def test_drop_intermediates_keeps_outputs_by_default(tmp_path):
    store = make_store(tmp_path)
    job = create_job(store, "song.wav")
    directory = store.job_dir(job.job_id)
    (directory / "source.wav").write_bytes(b"source")
    (directory / "working.wav").write_bytes(b"working")
    (directory / "vocals.tmp.wav").write_bytes(b"temp")
    outputs = directory / "outputs"
    outputs.mkdir()
    (outputs / "vocals.wav").write_bytes(b"output")

    store.drop_intermediates(job.job_id)

    assert not (directory / "source.wav").exists()
    assert not (directory / "working.wav").exists()
    assert not (directory / "vocals.tmp.wav").exists()
    assert (outputs / "vocals.wav").exists()


def test_drop_intermediates_can_remove_partial_outputs(tmp_path):
    store = make_store(tmp_path)
    job = create_job(store, "song.wav")
    outputs = store.job_dir(job.job_id) / "outputs"
    outputs.mkdir()
    (outputs / "vocals.wav").write_bytes(b"partial")

    store.drop_intermediates(job.job_id, drop_outputs=True)

    assert not (outputs / "vocals.wav").exists()


def test_record_roundtrip_keeps_outputs_and_enums(tmp_path):
    store = make_store(tmp_path)
    job = store.create("song.flac", StemMode.FOUR, OutputFormat.MP3, "htdemucs", "cuda")
    job.status = JobStatus.DONE
    job.outputs = [
        OutputFile(
            stem="vocals",
            label="人声",
            file_name="vocals.mp3",
            size_bytes=1024,
            duration_sec=12.5,
            format="mp3",
        )
    ]
    store.update(job)

    payload = json.loads((store.job_dir(job.job_id) / "job.json").read_text(encoding="utf-8"))
    restored = JobRecord.from_disk_dict(payload)

    assert restored.status is JobStatus.DONE
    assert restored.stem_mode is StemMode.FOUR
    assert restored.output_format is OutputFormat.MP3
    assert restored.outputs[0].stem == "vocals"
    assert restored.outputs[0].size_bytes == 1024
