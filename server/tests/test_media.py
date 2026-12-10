"""ffmpeg / ffprobe 元数据解析。"""

from __future__ import annotations

import shutil

import numpy as np
import pytest
import soundfile as sf

from musicsplit_server.media import (
    WORKING_CHANNELS,
    WORKING_SAMPLE_RATE,
    _extract_duration,
    _extract_stream,
    probe_audio,
)


def test_extract_duration_reads_ffmpeg_header():
    text = "  Duration: 00:01:02.34, start: 0.000000, bitrate: 320 kb/s"
    assert _extract_duration(text) == pytest.approx(62.34)


def test_extract_duration_returns_zero_for_garbage():
    assert _extract_duration("Input #0, wav, from 'broken.wav':") == 0.0


def test_extract_stream_prefers_stereo_and_rate():
    text = (
        "Stream #0:0: Audio: pcm_s16le ([1][0][0][0] / 0x0001), 44100 Hz, stereo, s16, 1411 kb/s"
    )
    sample_rate, channels, codec = _extract_stream(text)
    assert sample_rate == 44100
    assert channels == 2
    assert codec == "pcm_s16le"


def test_extract_stream_falls_back_when_missing():
    sample_rate, channels, codec = _extract_stream("no audio stream")
    assert sample_rate == WORKING_SAMPLE_RATE
    assert channels == WORKING_CHANNELS
    assert codec == "unknown"


def test_probe_audio_reads_generated_wav(tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("需要 ffmpeg")

    source = tmp_path / "one-second.wav"
    sf.write(str(source), np.zeros((44100, 2), dtype=np.float32), 44100)
    info = probe_audio(ffmpeg, source)

    assert info.duration_sec == pytest.approx(1.0, abs=0.02)
    assert info.sample_rate == 44100
    assert info.channels == 2
