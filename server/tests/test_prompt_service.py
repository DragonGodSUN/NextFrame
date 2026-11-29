"""Tests for prompt_service — language-aware prompt templates.

Locks down template rendering, variable substitution, language fallback,
and the exact set of keys each language provides (so a future customizable
prompt feature can't silently drop a template).
"""

import pytest

from services.prompt_service import PROMPTS, get_prompt


# ── Template structure (guards against accidental key removal) ──


EXPECTED_KEYS = {
    "hint", "hint_thinking", "memory", "memory_thinking",
    "draft", "draft_continue",
    "guidance", "guidance_thinking", "guidance_memory", "guidance_memory_thinking",
    "empty_hint",
    "event_weave", "event_speculate", "event_speculate_draft",
}


class TestPromptStructure:
    def test_all_languages_have_same_keys(self):
        """Both zh-CN and en must expose the identical template key set."""
        zh_keys = set(PROMPTS["zh-CN"].keys())
        en_keys = set(PROMPTS["en"].keys())
        assert zh_keys == en_keys == EXPECTED_KEYS

    def test_expected_languages_present(self):
        assert "zh-CN" in PROMPTS
        assert "en" in PROMPTS


# ── Variable substitution ──


class TestVariableSubstitution:
    def test_hint_substitutes_words(self):
        result = get_prompt("zh-CN", "hint", words=100)
        assert "100" in result
        assert "{words}" not in result  # placeholder fully replaced

    def test_memory_substitutes_chapters_and_words(self):
        result = get_prompt("en", "memory", chapters=5, words=120)
        assert "5" in result
        assert "120" in result

    def test_draft_continue_substitutes_remaining(self):
        result = get_prompt("zh-CN", "draft_continue", remaining=800)
        assert "800" in result

    def test_no_variables_needed(self):
        # empty_hint has no placeholders — must render unchanged
        result = get_prompt("zh-CN", "empty_hint")
        assert result == PROMPTS["zh-CN"]["empty_hint"]

    def test_leftover_placeholder_raises(self):
        # If a template references a variable the caller doesn't supply,
        # str.format raises KeyError — this is the current contract.
        with pytest.raises(KeyError):
            get_prompt("zh-CN", "hint")  # missing words=


# ── Language fallback ──


class TestLanguageFallback:
    def test_unknown_lang_falls_back_to_zh(self):
        # "ja-JP" is not registered → must return the zh-CN template
        result = get_prompt("ja-JP", "hint", words=50)
        assert result == PROMPTS["zh-CN"]["hint"].format(words=50)

    def test_known_lang_known_key_returns_that_lang(self):
        # en has empty_hint, so it returns the English version directly
        # (the key-fallback branch is only hit when a lang omits a key,
        # which the structure test guarantees doesn't happen).
        result = get_prompt("en", "empty_hint")
        assert result == PROMPTS["en"]["empty_hint"]
        assert result != PROMPTS["zh-CN"]["empty_hint"]

    def test_empty_lang_falls_back(self):
        result = get_prompt("", "hint", words=10)
        assert result == PROMPTS["zh-CN"]["hint"].format(words=10)


# ── Content semantics ──


class TestPromptContent:
    def test_thinking_variant_distinct_from_plain(self):
        # The thinking variant should differ (it references "context")
        assert PROMPTS["zh-CN"]["hint"] != PROMPTS["zh-CN"]["hint_thinking"]
        assert PROMPTS["zh-CN"]["memory"] != PROMPTS["zh-CN"]["memory_thinking"]

    def test_draft_keys_render_without_error(self):
        # Sanity: both draft templates render with their declared vars
        assert get_prompt("en", "draft", words=3000)
        assert get_prompt("en", "draft_continue", remaining=500)

    def test_guidance_keys_render_without_error(self):
        # Sanity: guidance templates render with their declared vars
        assert get_prompt("zh-CN", "guidance", words=100)
        assert get_prompt("zh-CN", "guidance_thinking", words=100)
        assert get_prompt("en", "guidance_memory", chapters=3, words=100)
        assert get_prompt("en", "guidance_memory_thinking", chapters=3, words=100)

    def test_guidance_thinking_variant_distinct_from_plain(self):
        assert PROMPTS["zh-CN"]["guidance"] != PROMPTS["zh-CN"]["guidance_thinking"]
        assert PROMPTS["zh-CN"]["guidance_memory"] != PROMPTS["zh-CN"]["guidance_memory_thinking"]

    def test_guidance_forbids_prose_continuation(self):
        # The guidance prompts must instruct the model NOT to continue the story.
        for key in ("guidance", "guidance_thinking", "guidance_memory", "guidance_memory_thinking"):
            assert "不要续写正文" in PROMPTS["zh-CN"][key]
            assert "do not continue the story" in PROMPTS["en"][key]

    def test_zh_and_en_differ(self):
        # Translations must actually differ (catch copy-paste mistakes)
        assert PROMPTS["zh-CN"]["hint"] != PROMPTS["en"]["hint"]
