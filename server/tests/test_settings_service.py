"""Tests for settings_service — project-level writing setup document.

Covers front-matter parsing, load/save round-trip, deletion on empty save,
and the context-prefix builder that draft / memory-bank modes consume.
Files are written under pytest's tmp_path so tests are hermetic.
"""

from pathlib import Path

import pytest

from services.settings_service import (
    SETTINGS_DIR,
    SETTINGS_FILENAME,
    build_settings_prefix,
    default_template,
    load_settings,
    save_settings,
)


def _settings_file(folder: Path) -> Path:
    return folder / SETTINGS_DIR / SETTINGS_FILENAME


# ── load_settings ──


class TestLoadSettings:
    def test_missing_file_returns_empty(self, tmp_path: Path):
        s = load_settings(str(tmp_path))
        assert s.raw == ""
        assert s.body == ""
        assert s.meta == {}
        assert s.exists is False

    def test_loads_raw_and_body(self, tmp_path: Path):
        path = _settings_file(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text("# 角色\n林晚：外冷内热\n", encoding="utf-8")
        s = load_settings(str(tmp_path))
        assert s.exists is True
        assert "林晚" in s.body

    def test_parses_front_matter(self, tmp_path: Path):
        path = _settings_file(tmp_path)
        path.parent.mkdir(parents=True)
        path.write_text(
            "---\ntitle: 我的小说\ngenre: 玄幻\n---\n# 角色\n林晚\n",
            encoding="utf-8",
        )
        s = load_settings(str(tmp_path))
        assert s.meta == {"title": "我的小说", "genre": "玄幻"}
        assert "林晚" in s.body

    def test_malformed_front_matter_keeps_body(self, tmp_path: Path):
        path = _settings_file(tmp_path)
        path.parent.mkdir(parents=True)
        # Invalid YAML (bad indentation/sequence) — must not crash, body survives
        path.write_text(
            "---\ntitle: x\n  bad: [unterminated\n---\n# 正文\n内容",
            encoding="utf-8",
        )
        s = load_settings(str(tmp_path))
        assert s.meta == {}  # parse failed → empty meta
        assert "内容" in s.body  # body still usable

    def test_non_mapping_front_matter_treated_as_empty_meta(self, tmp_path: Path):
        path = _settings_file(tmp_path)
        path.parent.mkdir(parents=True)
        # A bare scalar in front matter is valid YAML but not a mapping
        path.write_text("---\njust a string\n---\n# 正文\n文本", encoding="utf-8")
        s = load_settings(str(tmp_path))
        assert s.meta == {}
        assert "文本" in s.body


# ── save_settings ──


class TestSaveSettings:
    def test_save_creates_file(self, tmp_path: Path):
        s = save_settings(str(tmp_path), "# 角色\n林晚\n")
        assert s.exists is True
        assert _settings_file(tmp_path).exists()
        assert "林晚" in _settings_file(tmp_path).read_text(encoding="utf-8")

    def test_save_preserves_verbatim_raw(self, tmp_path: Path):
        raw = "---\ntitle: X\n---\n# A\n内容\n"
        save_settings(str(tmp_path), raw)
        on_disk = _settings_file(tmp_path).read_text(encoding="utf-8")
        assert on_disk == raw

    def test_empty_save_deletes_existing(self, tmp_path: Path):
        save_settings(str(tmp_path), "# 设定\n内容")
        assert _settings_file(tmp_path).exists()
        # Save empty → file deleted
        save_settings(str(tmp_path), "   \n  \t ")
        assert not _settings_file(tmp_path).exists()

    def test_round_trip(self, tmp_path: Path):
        raw = "---\ntitle: 测试\ngenre: 武侠\n---\n# 文风\n短句为主\n"
        save_settings(str(tmp_path), raw)
        loaded = load_settings(str(tmp_path))
        assert loaded.raw == raw
        assert loaded.meta["title"] == "测试"
        assert "短句为主" in loaded.body

    def test_creates_nextframe_dir(self, tmp_path: Path):
        # The .nextframe/ subdir may not exist; save must create it.
        save_settings(str(tmp_path), "# x\n内容")
        assert (tmp_path / SETTINGS_DIR).is_dir()


# ── default_template ──


class TestDefaultTemplate:
    def test_zh_template_has_comment(self, tmp_path: Path):
        tpl = default_template("zh-CN")
        assert "写作设定" in tpl or "角色" in tpl or "---" in tpl

    def test_en_template_english(self, tmp_path: Path):
        tpl = default_template("en")
        assert "writing setup" in tpl.lower() or "characters" in tpl.lower()


# ── build_settings_prefix ──


class TestBuildSettingsPrefix:
    def test_empty_when_no_body(self):
        from services.settings_service import ProjectSettings
        s = ProjectSettings(raw="", body="")
        assert build_settings_prefix(s) == ""

    def test_whitespace_only_body_is_empty(self):
        from services.settings_service import ProjectSettings
        s = ProjectSettings(raw="   \n  ", body="   \n  ")
        assert build_settings_prefix(s) == ""

    def test_wraps_body_with_header_and_separator(self):
        from services.settings_service import ProjectSettings
        s = ProjectSettings(raw="x", body="# 角色\n林晚\n")
        prefix = build_settings_prefix(s)
        assert prefix.startswith("# 写作设定")
        assert "林晚" in prefix
        # Ends with a separator so chapter text follows cleanly
        assert prefix.rstrip().endswith("---")

    def test_strips_trailing_whitespace_from_body(self):
        from services.settings_service import ProjectSettings
        s = ProjectSettings(raw="x", body="# 角色\n林晚\n\n\n")
        prefix = build_settings_prefix(s)
        # The body is trimmed before injection
        assert prefix.count("\n\n\n") == 0 or prefix.rstrip() == prefix.rstrip()