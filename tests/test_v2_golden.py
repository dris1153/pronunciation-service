"""v2 responses must not change unless the scoring is changed on purpose.

Regenerate after an intended change: python -m tests.test_v2_golden
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.test_scoring_sanity import DATASET, _v2_model_available

GOLDEN = Path(__file__).parent / "fixtures" / "v2_golden.json"
# Loose enough for INT8 kernels on another CPU, tight enough to catch a logic change.
FLOAT_TOL = 0.5

# (clip, reference text): each clip with its own text, plus one wrong word and one unrelated text.
CASES = [
    (d.name, (d / "reference.txt").read_text(encoding="utf-8").strip())
    for d in sorted(DATASET.iterdir()) if d.is_dir()
] + [
    ("good_002_sentence", "the quick brown cat jumps over the lazy dog"),
    ("good_001_phrase", "today is a beautiful day let us go for a walk in the park"),
]


def _evaluate(clip: str, text: str) -> dict:
    from app.services.v2.pronunciation_v2_service import get_pronunciation_v2_service

    audio = (DATASET / clip / "audio.wav").read_bytes()
    return get_pronunciation_v2_service()._evaluate_sync(audio, text).model_dump(mode="json")


def _assert_close(got, want, path: str = "") -> None:
    if isinstance(want, dict):
        assert set(got) == set(want), f"{path}: keys {sorted(got)} != {sorted(want)}"
        for k in want:
            _assert_close(got[k], want[k], f"{path}.{k}")
    elif isinstance(want, list):
        assert len(got) == len(want), f"{path}: length {len(got)} != {len(want)}"
        for i, (g, w) in enumerate(zip(got, want)):
            _assert_close(g, w, f"{path}[{i}]")
    elif path.endswith(".confidence_ipa"):  # discrete 0 / 0.3 / 1: tolerance would hide a change
        assert got == want, f"{path}: {got} != {want}"
    elif isinstance(want, float) and not isinstance(want, bool):
        assert abs(got - want) <= FLOAT_TOL, f"{path}: {got} != {want}"
    else:
        assert got == want, f"{path}: {got!r} != {want!r}"


@pytest.mark.skipif(
    not GOLDEN.exists() or not _v2_model_available(), reason="v2 model files not available."
)
@pytest.mark.parametrize(("clip", "text"), CASES, ids=[f"{c}:{t[:20]}" for c, t in CASES])
def test_v2_response_matches_golden(clip: str, text: str):
    want = json.loads(GOLDEN.read_text(encoding="utf-8"))[f"{clip}|{text}"]
    _assert_close(_evaluate(clip, text), want)


if __name__ == "__main__":
    GOLDEN.parent.mkdir(exist_ok=True)
    data = {f"{c}|{t}": _evaluate(c, t) for c, t in CASES}
    GOLDEN.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(data)} cases to {GOLDEN}")
