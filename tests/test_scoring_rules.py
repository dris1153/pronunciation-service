"""Level, feedback and break-detection rules (shared by the v2 pipeline)."""
from __future__ import annotations

from app.models.schemas import GOPResult, PronunciationLevel, WordGOP
from app.services.scoring_rules import (
    _HOP_SIZE,
    _MISSING_BREAK_SEC,
    _UNEXPECTED_BREAK_SEC,
    _build_feedback,
    _detect_missing_breaks,
    _detect_unexpected_breaks,
    _find_expected_break_positions,
    _level_from_score,
)

# ── _level_from_score ────────────────────────────────────────────────────────


class TestLevelFromScore:
    """Test score → level mapping."""

    def test_excellent(self):
        assert _level_from_score(85.0) == PronunciationLevel.EXCELLENT

    def test_good(self):
        assert _level_from_score(65.0) == PronunciationLevel.GOOD

    def test_fair(self):
        assert _level_from_score(45.0) == PronunciationLevel.FAIR

    def test_poor(self):
        assert _level_from_score(30.0) == PronunciationLevel.POOR

    def test_boundary_80(self):
        assert _level_from_score(80.0) == PronunciationLevel.EXCELLENT

    def test_boundary_60(self):
        assert _level_from_score(60.0) == PronunciationLevel.GOOD

    def test_boundary_40(self):
        assert _level_from_score(40.0) == PronunciationLevel.FAIR

    def test_zero(self):
        assert _level_from_score(0.0) == PronunciationLevel.POOR

    def test_hundred(self):
        assert _level_from_score(100.0) == PronunciationLevel.EXCELLENT


# ── _build_feedback ──────────────────────────────────────────────────────────


class TestBuildFeedback:
    """Test feedback string generation."""

    def test_excellent_feedback(self):
        fb = _build_feedback(PronunciationLevel.EXCELLENT, 90.0)
        assert "Excellent" in fb
        assert "90.0" in fb

    def test_good_feedback(self):
        fb = _build_feedback(PronunciationLevel.GOOD, 65.0)
        assert "Good" in fb

    def test_fair_feedback(self):
        fb = _build_feedback(PronunciationLevel.FAIR, 45.0)
        assert "Fair" in fb

    def test_poor_feedback(self):
        fb = _build_feedback(PronunciationLevel.POOR, 20.0)
        assert "needs significant improvement" in fb

    def test_score_in_feedback(self):
        fb = _build_feedback(PronunciationLevel.GOOD, 72.5)
        assert "72.5" in fb



def _make_gop_result(
    word_timings: list[tuple[str, int, int]],
    sample_rate: int = 16000,
    total_frames: int = 100,
) -> GOPResult:
    """Helper: build a GOPResult with word-level timing data."""
    return GOPResult(
        word_scores=[
            WordGOP(
                word=w,
                phoneme_scores=[],
                word_gop_score=80.0,
                quality=PronunciationLevel.EXCELLENT,
                start_frame=s,
                end_frame=e,
            )
            for w, s, e in word_timings
        ],
        overall_gop_score=80.0,
        overall_quality=PronunciationLevel.EXCELLENT,
        sample_rate=sample_rate,
        total_frames=total_frames,
    )


# ── _detect_unexpected_breaks ────────────────────────────────────────────────


class TestDetectUnexpectedBreaks:
    """Test break detection from word timing."""

    def test_no_break_with_close_words(self):
        gop = _make_gop_result(
            [("hello", 0, 25), ("world", 26, 50)],
            total_frames=50,
        )
        breaks = _detect_unexpected_breaks(gop)
        assert len(breaks) == 0

    def test_break_detected_with_long_gap(self):
        # Gap of 100 frames = 2 seconds → well above 0.8s threshold
        gop = _make_gop_result(
            [("hello", 0, 25), ("world", 125, 150)],
            total_frames=150,
        )
        breaks = _detect_unexpected_breaks(gop)
        assert 1 in breaks  # word index 1 has a break before it

    def test_single_word_no_break(self):
        gop = _make_gop_result([("hello", 0, 50)], total_frames=50)
        breaks = _detect_unexpected_breaks(gop)
        assert len(breaks) == 0

    def test_multiple_breaks(self):
        # Gaps: word0→word1 = 100 frames (break), word1→word2 = 100 frames (break)
        gop = _make_gop_result(
            [("a", 0, 10), ("b", 110, 120), ("c", 220, 230)],
            total_frames=230,
        )
        breaks = _detect_unexpected_breaks(gop)
        assert 1 in breaks
        assert 2 in breaks

    def test_gap_exactly_at_threshold_no_break(self):
        """Gap at exactly the threshold should NOT be flagged."""
        # _UNEXPECTED_BREAK_SEC = 0.8 → 0.8 * 16000 / 320 = 40 frames
        threshold_frames = int(_UNEXPECTED_BREAK_SEC * 16000 / _HOP_SIZE)
        gop = _make_gop_result(
            [("hello", 0, 10), ("world", 10 + threshold_frames, 10 + threshold_frames + 20)],
            total_frames=10 + threshold_frames + 20,
        )
        breaks = _detect_unexpected_breaks(gop)
        assert len(breaks) == 0

    def test_gap_just_above_threshold_is_break(self):
        """Gap just above the threshold SHOULD be flagged."""
        threshold_frames = int(_UNEXPECTED_BREAK_SEC * 16000 / _HOP_SIZE) + 1
        gop = _make_gop_result(
            [("hello", 0, 10), ("world", 10 + threshold_frames, 10 + threshold_frames + 20)],
            total_frames=10 + threshold_frames + 20,
        )
        breaks = _detect_unexpected_breaks(gop)
        assert 1 in breaks



# ── _find_expected_break_positions ───────────────────────────────────────────


class TestFindExpectedBreakPositions:
    """Test punctuation-based break position detection."""

    def test_no_punctuation(self):
        assert _find_expected_break_positions("hello world") == set()

    def test_period_at_end(self):
        # "Hello world." — punctuation after last word → break_after includes
        # word 1.  _detect_missing_breaks later skips it because there is no
        # following word, but _find_expected_break_positions itself reports it.
        assert _find_expected_break_positions("Hello world.") == {1}

    def test_comma_mid_sentence(self):
        # "Hello, world" → break expected after word 0 ("Hello")
        result = _find_expected_break_positions("Hello, world")
        assert result == {0}

    def test_multiple_punctuation(self):
        # "First, second. Third? Fourth"
        # word indices: First=0, second=1, Third=2, Fourth=3
        # Breaks expected after: word 0 (comma), word 1 (period), word 2 (question)
        result = _find_expected_break_positions("First, second. Third? Fourth")
        assert result == {0, 1, 2}

    def test_semicolon_and_colon(self):
        # "One; two: three four"
        result = _find_expected_break_positions("One; two: three four")
        assert result == {0, 1}

    def test_exclamation_mark(self):
        result = _find_expected_break_positions("Stop! Go now")
        assert result == {0}

    def test_multiple_punctuation_marks_same_position(self):
        # "Really?! Yes" — both ? and ! after word 0
        result = _find_expected_break_positions("Really?! Yes")
        assert result == {0}

    def test_empty_string(self):
        assert _find_expected_break_positions("") == set()

    def test_only_punctuation(self):
        # Edge case: string with only punctuation, no words
        assert _find_expected_break_positions("...") == set()

    def test_trailing_comma(self):
        # "Hello," — comma at end → break_after includes word 0.
        # _detect_missing_breaks later skips it (no following word).
        assert _find_expected_break_positions("Hello,") == {0}


# ── _detect_missing_breaks ───────────────────────────────────────────────────


class TestDetectMissingBreaks:
    """Test detection of missing pauses at punctuation boundaries."""

    def test_no_punctuation_no_missing(self):
        gop = _make_gop_result(
            [("hello", 0, 25), ("world", 26, 50)],
            total_frames=50,
        )
        result = _detect_missing_breaks(gop, "hello world")
        assert result == set()

    def test_pause_present_at_comma(self):
        """User paused at the comma → no missing break."""
        # Gap between word 0 and word 1 is 100 frames = 2s — well above 0.15s
        gop = _make_gop_result(
            [("hello", 0, 25), ("world", 125, 150)],
            total_frames=150,
        )
        result = _detect_missing_breaks(gop, "Hello, world")
        assert result == set()

    def test_no_pause_at_comma(self):
        """User did NOT pause at the comma → missing break detected."""
        # Gap between word 0 and word 1 is 1 frame → essentially no pause
        gop = _make_gop_result(
            [("hello", 0, 25), ("world", 26, 50)],
            total_frames=50,
        )
        result = _detect_missing_breaks(gop, "Hello, world")
        assert 1 in result  # word after expected break

    def test_multiple_missing_breaks(self):
        """Multiple punctuation marks with no pauses."""
        gop = _make_gop_result(
            [("a", 0, 10), ("b", 11, 20), ("c", 21, 30)],
            total_frames=30,
        )
        # "A, B. C" — expect breaks after word 0 and word 1
        result = _detect_missing_breaks(gop, "A, B. C")
        assert result == {1, 2}

    def test_word_count_mismatch_returns_empty(self):
        """GOP and reference word count mismatch → return empty set safely."""
        gop = _make_gop_result(
            [("hello", 0, 25)],
            total_frames=25,
        )
        result = _detect_missing_breaks(gop, "Hello, world")
        assert result == set()

    def test_no_words_returns_empty(self):
        gop = GOPResult(
            word_scores=[],
            overall_gop_score=0.0,
            overall_quality=PronunciationLevel.POOR,
            sample_rate=16000,
            total_frames=50,
        )
        result = _detect_missing_breaks(gop, "")
        assert result == set()

    def test_gap_exactly_at_threshold_is_missing(self):
        """Gap at exactly the threshold should be flagged as missing break."""
        # _MISSING_BREAK_SEC = 0.15 → 0.15 * 16000 / 320 = 7.5 → 7 frames
        threshold_frames = int(_MISSING_BREAK_SEC * 16000 / _HOP_SIZE)
        gop = _make_gop_result(
            [("hello", 0, 10), ("world", 10 + threshold_frames, 10 + threshold_frames + 20)],
            total_frames=10 + threshold_frames + 20,
        )
        # Gap == threshold → still missing (we want strictly MORE than threshold)
        result = _detect_missing_breaks(gop, "Hello, world")
        assert 1 in result

    def test_gap_just_above_threshold_not_missing(self):
        """Gap above the threshold → user paused enough → not a missing break."""
        threshold_frames = int(_MISSING_BREAK_SEC * 16000 / _HOP_SIZE) + 2
        gop = _make_gop_result(
            [("hello", 0, 10), ("world", 10 + threshold_frames, 10 + threshold_frames + 20)],
            total_frames=10 + threshold_frames + 20,
        )
        result = _detect_missing_breaks(gop, "Hello, world")
        assert result == set()
