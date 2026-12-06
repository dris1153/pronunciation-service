"""Pytest regression suite over the 5-recording sanity dataset (Phase 06).

Skipped automatically until ``scripts/generate_sanity_audio.py`` has been run
and the dataset directories exist. The baseline JSON is compared by
``scripts/sanity_eval.py``; this test only enforces the band defined in
each recording's ``expected.json`` for the v2 pipeline.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

DATASET = Path(__file__).parent / "sanity_dataset"


def _recording_dirs() -> list[Path]:
    if not DATASET.exists():
        return []
    return [p for p in sorted(DATASET.iterdir()) if p.is_dir()]


_RECORDING_DIRS = _recording_dirs()


def _v2_model_available() -> bool:
    from app.core.config import get_settings

    s = get_settings()
    onnx = "model.int8.onnx" if s.phone_model_int8 else "model.onnx"
    return all((Path(s.phone_model_dir) / f).exists() for f in (onnx, "vocab.json", "scorer.json"))


@pytest.mark.skipif(
    not _RECORDING_DIRS or not _v2_model_available(),
    reason="Sanity dataset or v2 model files not available.",
)
@pytest.mark.parametrize("recording_dir", _RECORDING_DIRS, ids=lambda p: p.name)
def test_recording_within_band_v2(recording_dir: Path):
    from app.services.v2.pronunciation_v2_service import get_pronunciation_v2_service

    audio = (recording_dir / "audio.wav").read_bytes()
    ref = (recording_dir / "reference.txt").read_text(encoding="utf-8").strip()
    expected = json.loads((recording_dir / "expected.json").read_text(encoding="utf-8"))

    score = get_pronunciation_v2_service()._evaluate_sync(audio, ref).overall_score
    lo, hi = expected["min_score"], expected["max_score"]
    assert lo <= score <= hi, f"{recording_dir.name}: v2 score={score:.1f}, expected [{lo}, {hi}]"


@pytest.mark.skipif(not _v2_model_available(), reason="v2 model files not available.")
def test_warm_up_runs_every_stage_on_noise():
    from app.services.v2.pronunciation_v2_service import get_pronunciation_v2_service

    get_pronunciation_v2_service().warm_up()


@pytest.mark.skipif(not _v2_model_available(), reason="v2 model files not available.")
@pytest.mark.parametrize("seconds", [0.5, 3.0])
def test_noise_gets_zero_score_v2(seconds: float):
    import io

    import numpy as np
    import soundfile as sf

    from app.services.v2.pronunciation_v2_service import get_pronunciation_v2_service

    noise = np.random.default_rng(0).normal(0, 0.1, int(16000 * seconds)).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, noise, 16000, format="WAV")
    resp = get_pronunciation_v2_service()._evaluate_sync(buf.getvalue(), "hello world")
    assert resp.overall_score == 0.0 and resp.completeness_score == 0.0
