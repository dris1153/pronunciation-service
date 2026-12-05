"""Tests asserting consistency across the phoneme mapping tables.

Both mappings must cover exactly the same set of 41 IPA symbols:
  - _ARPABET_TO_IPA  (ipa_service.py)   : ARPAbet → IPA values
  - _PHONEME_GROUPS  (phoneme_align.py) : union of all group sets
"""
from __future__ import annotations

from app.services.ipa_service import _ARPABET_TO_IPA
from app.services.phoneme_align import _PHONEME_GROUPS

# Expected canonical count per architecture documentation
_EXPECTED_SYMBOL_COUNT = 41


def _arpabet_ipa_values() -> set[str]:
    """All IPA symbols produced by the ARPAbet→IPA mapping."""
    return set(_ARPABET_TO_IPA.values())


def _phoneme_groups_union() -> set[str]:
    """Union of all phoneme groups used for similarity scoring."""
    result: set[str] = set()
    for group in _PHONEME_GROUPS:
        result |= group
    return result


class TestPhonemeMappingSync:
    """Both phoneme tables must reference exactly the same IPA symbols."""

    def test_arpabet_values_match_phoneme_groups(self):
        """_ARPABET_TO_IPA values must equal the union of _PHONEME_GROUPS."""
        arpabet_ipa = _arpabet_ipa_values()
        groups_ipa = _phoneme_groups_union()
        only_in_arpabet = arpabet_ipa - groups_ipa
        only_in_groups = groups_ipa - arpabet_ipa
        assert not only_in_arpabet, (
            f"IPA symbols in _ARPABET_TO_IPA but missing from _PHONEME_GROUPS: "
            f"{sorted(only_in_arpabet)}"
        )
        assert not only_in_groups, (
            f"IPA symbols in _PHONEME_GROUPS but missing from _ARPABET_TO_IPA: "
            f"{sorted(only_in_groups)}"
        )

    def test_both_mappings_cover_41_symbols(self):
        """Both mappings must cover exactly 41 IPA symbols."""
        arpabet_ipa = _arpabet_ipa_values()
        groups_ipa = _phoneme_groups_union()
        assert len(arpabet_ipa) == _EXPECTED_SYMBOL_COUNT, (
            f"_ARPABET_TO_IPA has {len(arpabet_ipa)} unique IPA values, "
            f"expected {_EXPECTED_SYMBOL_COUNT}"
        )
        assert len(groups_ipa) == _EXPECTED_SYMBOL_COUNT, (
            f"_PHONEME_GROUPS union has {len(groups_ipa)} symbols, "
            f"expected {_EXPECTED_SYMBOL_COUNT}"
        )

    def test_phoneme_groups_no_duplicates(self):
        """No IPA symbol should appear in more than one phoneme group."""
        seen: set[str] = set()
        duplicates: list[str] = []
        for group in _PHONEME_GROUPS:
            for ph in group:
                if ph in seen:
                    duplicates.append(ph)
                seen.add(ph)
        assert not duplicates, (
            f"Phonemes appear in multiple groups: {sorted(duplicates)}"
        )
