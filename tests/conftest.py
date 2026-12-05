"""Shared test fixtures for the pronunciation validation service."""
from __future__ import annotations

import os

# Disable rate limiting in tests BEFORE any app modules import settings
# (Phase 01). DEBUG=true so tests don't need a 32-char API key.
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ.setdefault("DEBUG", "true")
os.environ.setdefault("API_KEY", "")

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient

# ── Test audio data ──────────────────────────────────────────────────────────


@pytest.fixture
def sample_waveform() -> np.ndarray:
    """1-second 16 kHz sine-wave audio."""
    sr = 16000
    t = np.linspace(0, 1.0, sr, dtype=np.float32)
    return np.sin(2 * np.pi * 440 * t)


@pytest.fixture
def sample_audio_bytes(sample_waveform) -> bytes:
    """WAV bytes from the sample waveform."""
    import io

    import soundfile as sf

    buf = io.BytesIO()
    sf.write(buf, sample_waveform, 16000, format="WAV")
    return buf.getvalue()


# ── FastAPI test client ──────────────────────────────────────────────────────


@pytest.fixture
def app():
    """Create the FastAPI app (ML models loaded from singletons)."""
    from app.application import create_app

    return create_app()


@pytest.fixture
async def client(app):
    """Async HTTP client for integration tests."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
