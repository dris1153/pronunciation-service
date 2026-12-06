"""Bounded decode of uploads: WAV/FLAC header precheck, capped ffmpeg decode (Finding 11)."""
from __future__ import annotations

import io
from unittest.mock import MagicMock

import numpy as np
import pytest
import soundfile as sf
from httpx import AsyncClient

from app.utils.audio import (
    _DEMUXER_BY_MIME,
    _check_ffmpeg_available,
    _duration_from_soundfile_bytes,
    check_compressed_decode,
    load_audio_from_bytes,
    precheck_audio_duration,
)

needs_ffmpeg = pytest.mark.skipif(not _check_ffmpeg_available(), reason="ffmpeg not installed")


def _make_wav(duration_sec: float, sr: int = 16000) -> bytes:
    n = int(duration_sec * sr)
    waveform = np.zeros(n, dtype=np.float32)
    buf = io.BytesIO()
    sf.write(buf, waveform, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def _make_ogg(duration_sec: float, sr: int = 16000) -> bytes:
    t = np.arange(int(duration_sec * sr)) / sr
    waveform = (0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    buf = io.BytesIO()
    # One big write overflows the stack in libsndfile's Vorbis encoder (Windows): write 1 s blocks.
    with sf.SoundFile(buf, "w", sr, 1, format="OGG", subtype="VORBIS") as f:
        for i in range(0, len(waveform), sr):
            f.write(waveform[i:i + sr])
    return buf.getvalue()


def test_demuxer_map_covers_all_supported_mimes():
    expected = {
        "audio/wav", "audio/x-wav", "audio/wave",
        "audio/flac", "audio/mpeg", "audio/mp3",
        "audio/ogg", "audio/webm",
    }
    assert expected.issubset(_DEMUXER_BY_MIME.keys())


def test_inmemory_duration_for_wav():
    wav = _make_wav(2.5)
    assert _duration_from_soundfile_bytes(wav) == pytest.approx(2.5, rel=0.01)


def test_precheck_passes_short_wav():
    duration = precheck_audio_duration(_make_wav(2.0), max_duration_sec=30.0)
    assert duration == pytest.approx(2.0, rel=0.01)


def test_precheck_rejects_long_wav():
    with pytest.raises(ValueError, match="exceeds maximum"):
        precheck_audio_duration(_make_wav(35.0), max_duration_sec=30.0)


def test_precheck_rejects_low_rate_wav_by_header():
    # 1 kHz would be upsampled 16x by a full decode: the header must stop it first.
    with pytest.raises(ValueError, match="exceeds maximum"):
        precheck_audio_duration(_make_wav(60.0, sr=1000), max_duration_sec=30.0)


def test_precheck_skips_compressed_formats():
    assert precheck_audio_duration(_make_ogg(1.0), max_duration_sec=30.0) is None


def test_precheck_rejects_unreadable_wav_header():
    with pytest.raises(ValueError, match="Could not determine audio duration"):
        precheck_audio_duration(b"RIFF" + b"\x00" * 100, max_duration_sec=30.0)


def test_unknown_container_is_rejected_before_ffmpeg():
    with pytest.raises(ValueError, match="Unsupported or unrecognised"):
        load_audio_from_bytes(b"#EXTM3U\nhttp://example.com/a.mp3\n")


@needs_ffmpeg
def test_startup_self_check_passes_with_ffmpeg():
    assert check_compressed_decode() is None


def test_startup_self_check_reports_missing_ffmpeg(monkeypatch):
    import app.utils.audio as audio

    monkeypatch.setattr(audio, "_resolve_ffmpeg_path", lambda: None)
    assert "ffmpeg is not installed" in check_compressed_decode()


@needs_ffmpeg
def test_compressed_decode_stops_one_second_past_the_limit():
    waveform, sr = load_audio_from_bytes(_make_ogg(40.0))
    assert len(waveform) / sr == pytest.approx(31.0, abs=0.1)


# ── Through the route: compressed uploads are bounded and fail with 400 ────────


def _real_decode_service():
    from app.services.v2.pronunciation_v2_service import PronunciationV2Service

    return PronunciationV2Service(analyser=MagicMock(), scorer=MagicMock(), ipa=MagicMock())


async def _post(app, client: AsyncClient, audio: bytes, mime: str):
    from app.api.dependencies import get_pronunciation_v2_svc, verify_api_key

    app.dependency_overrides[get_pronunciation_v2_svc] = _real_decode_service
    app.dependency_overrides[verify_api_key] = lambda: None
    return await client.post(
        "/api/v2/evaluate",
        data={"reference_text": "hello"},
        files={"audio": ("clip", io.BytesIO(audio), mime)},
    )


@needs_ffmpeg
@pytest.mark.asyncio
async def test_over_long_ogg_returns_400(app, client: AsyncClient):
    resp = await _post(app, client, _make_ogg(40.0), "audio/ogg")
    assert resp.status_code == 400
    assert "exceeds maximum" in resp.json()["detail"]


@needs_ffmpeg
@pytest.mark.asyncio
async def test_malformed_ogg_returns_400(app, client: AsyncClient):
    resp = await _post(app, client, b"OggS" + b"\x00" * 200, "audio/ogg")
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_unrecognised_bytes_with_audio_mime_return_400(app, client: AsyncClient):
    resp = await _post(app, client, b"#EXTM3U\nhttp://example.com/a.mp3\n", "audio/mpeg")
    assert resp.status_code == 400
