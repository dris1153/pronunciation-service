"""Phone similarity and similarity-weighted phone alignment (shared by the v2 pipeline)."""
from __future__ import annotations

from app.services.phoneme_align import _align_phonemes, _phoneme_similarity

# ── _phoneme_similarity ─────────────────────────────────────────────────────


class TestPhonemeSimilarity:
    """Test phonetic similarity scoring."""

    def test_exact_match(self):
        assert _phoneme_similarity("ɛ", "ɛ") == 1.0

    def test_same_group_front_vowels(self):
        # i and ɪ are both front vowels → 0.3
        assert _phoneme_similarity("i", "ɪ") == 0.3

    def test_same_group_plosives(self):
        assert _phoneme_similarity("p", "t") == 0.3

    def test_different_groups(self):
        # p (voiceless plosive) vs m (nasal) → 0.0
        assert _phoneme_similarity("p", "m") == 0.0

    def test_unknown_phoneme(self):
        # Phoneme not in any group
        assert _phoneme_similarity("x", "y") == 0.0

    def test_one_known_one_unknown(self):
        assert _phoneme_similarity("ɛ", "x") == 0.0

    def test_nasals_same_group(self):
        assert _phoneme_similarity("m", "n") == 0.3
        assert _phoneme_similarity("n", "ŋ") == 0.3

    def test_approximants(self):
        assert _phoneme_similarity("l", "ɹ") == 0.3



# ── _align_phonemes ──────────────────────────────────────────────────────────


class TestAlignPhonemes:
    """Test phoneme-level alignment with phonetic similarity costs."""

    def test_identical_sequences(self):
        ref = ["h", "ɛ", "l", "oʊ"]
        act = ["h", "ɛ", "l", "oʊ"]
        ops = _align_phonemes(ref, act)
        assert all(op[0] == "match" for op in ops)
        assert len(ops) == 4

    def test_single_substitution(self):
        ref = ["k", "æ", "t"]
        act = ["k", "ɛ", "t"]  # æ → ɛ (same phonetic group)
        ops = _align_phonemes(ref, act)
        subs = [o for o in ops if o[0] == "substitute"]
        assert len(subs) == 1
        assert subs[0][1] == "æ"
        assert subs[0][2] == "ɛ"

    def test_same_group_preferred_over_delete_insert(self):
        """When two phonemes share a group (cost 0.7), DP should prefer
        substitute over delete+insert (cost 2)."""
        ref = ["ɛ"]
        act = ["æ"]
        ops = _align_phonemes(ref, act)
        assert len(ops) == 1
        assert ops[0][0] == "substitute"

    def test_deletion(self):
        ref = ["k", "æ", "t"]
        act = ["k", "t"]
        ops = _align_phonemes(ref, act)
        deletes = [o for o in ops if o[0] == "delete"]
        assert len(deletes) == 1

    def test_insertion(self):
        ref = ["k", "t"]
        act = ["k", "æ", "t"]
        ops = _align_phonemes(ref, act)
        inserts = [o for o in ops if o[0] == "insert"]
        assert len(inserts) == 1

    def test_empty_ref(self):
        ops = _align_phonemes([], ["h", "ɛ"])
        assert all(o[0] == "insert" for o in ops)

    def test_empty_act(self):
        ops = _align_phonemes(["h", "ɛ"], [])
        assert all(o[0] == "delete" for o in ops)

    def test_both_empty(self):
        assert _align_phonemes([], []) == []
