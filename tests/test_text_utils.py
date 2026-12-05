"""Tests for text utility functions."""
from __future__ import annotations

from app.utils.text import normalise_text, text_to_words

# ── normalise_text ───────────────────────────────────────────────────────────


class TestNormaliseText:
    """Cover lowercase, punctuation stripping, whitespace, unicode, edge cases."""

    def test_lowercase(self):
        assert normalise_text("Hello World") == "hello world"

    def test_all_caps(self):
        assert normalise_text("HELLO WORLD") == "hello world"

    def test_mixed_case(self):
        assert normalise_text("hElLo WoRlD") == "hello world"

    def test_strip_punctuation(self):
        assert normalise_text("Hello, World!") == "hello world"

    def test_strip_special_chars(self):
        assert normalise_text("Hello@World#123") == "helloworld123"

    def test_collapse_whitespace(self):
        assert normalise_text("  hello   world  ") == "hello world"

    def test_tabs_and_newlines(self):
        assert normalise_text("hello\t\nworld") == "hello world"

    def test_keeps_apostrophes(self):
        assert normalise_text("don't") == "don't"

    def test_keeps_contractions(self):
        assert normalise_text("I'm can't won't") == "i'm can't won't"

    def test_typographic_apostrophes_become_straight(self):
        # Phone keyboards and generated text use U+2019; "I’m" must not become "im".
        assert normalise_text("I’m don‘t weʼll") == "i'm don't we'll"
        assert normalise_text("‘go’ now") == "go now"

    def test_empty_string(self):
        assert normalise_text("") == ""

    def test_only_whitespace(self):
        assert normalise_text("   ") == ""

    def test_only_punctuation(self):
        assert normalise_text("!!!...???") == ""

    def test_numbers_preserved(self):
        assert normalise_text("test 123") == "test 123"

    def test_unicode_accents_stripped(self):
        result = normalise_text("cafe\u0301")
        assert result == "cafe"

    def test_leading_trailing_spaces(self):
        assert normalise_text("  hello  ") == "hello"

    def test_single_char(self):
        assert normalise_text("a") == "a"

    def test_hyphenated_words(self):
        result = normalise_text("well-known")
        assert result == "wellknown"

    def test_parentheses_removed(self):
        assert normalise_text("hello (world)") == "hello world"


# ── text_to_words ────────────────────────────────────────────────────────────


class TestTextToWords:
    """Cover splitting, normalisation integration, edge cases."""

    def test_simple(self):
        assert text_to_words("hello world") == ["hello", "world"]

    def test_with_punctuation(self):
        assert text_to_words("Hello, World!") == ["hello", "world"]

    def test_single_word(self):
        assert text_to_words("hello") == ["hello"]

    def test_multiple_spaces(self):
        assert text_to_words("hello    world") == ["hello", "world"]

    def test_empty_string(self):
        assert text_to_words("") == []

    def test_only_punctuation(self):
        assert text_to_words("!!!") == []

    def test_preserves_apostrophes(self):
        assert text_to_words("don't stop") == ["don't", "stop"]

    def test_upper_case(self):
        assert text_to_words("HELLO WORLD") == ["hello", "world"]

    def test_numbers_in_words(self):
        result = text_to_words("test 123 abc")
        assert result == ["test", "123", "abc"]

    def test_many_words(self):
        words = text_to_words("the quick brown fox jumps over the lazy dog")
        assert len(words) == 9
        assert words[0] == "the"
        assert words[-1] == "dog"
