"""Tests for scan_service — chapter numbering, sorting, gaps, duplicates.

These cover the pure-logic functions that are the highest ROI to lock down
before refactoring: parse_chapter_number, chapter_filename, scan_folder,
scan_folder_full, resolve_duplicates, fill_gaps.
"""

from pathlib import Path

import pytest

from services.scan_service import (
    count_tokens,
    chapter_filename,
    fill_gaps,
    parse_chapter_number,
    pad_chapter_number,
    resolve_duplicates,
    scan_folder,
    scan_folder_full,
)
from tests.conftest import write_chapter


# ── parse_chapter_number ──


class TestParseChapterNumber:
    def test_standard_5_digit(self):
        num, name = parse_chapter_number("00001_开端.md")
        assert num == 1
        assert name == "开端"

    def test_short_digit(self):
        num, name = parse_chapter_number("3_相遇.md")
        assert num == 3
        assert name == "相遇"

    def test_dash_separator(self):
        num, name = parse_chapter_number("12-高潮.md")
        assert num == 12
        assert name == "高潮"

    def test_5_digit_upper_bound(self):
        num, name = parse_chapter_number("99999_终章.md")
        assert num == 99999

    def test_no_extension_rejected(self):
        num, name = parse_chapter_number("00001_开端")
        assert num is None
        assert name == "00001_开端"

    def test_no_prefix_rejected(self):
        num, name = parse_chapter_number("开端.md")
        assert num is None
        assert name == "开端.md"

    def test_leading_text_rejected(self):
        num, name = parse_chapter_number("第1章_开端.md")
        assert num is None

    def test_six_digits_rejected(self):
        # Pattern is {1,5} digits — 6 must not match
        num, name = parse_chapter_number("123456_x.md")
        assert num is None

    def test_empty_name_part_rejected(self):
        # "00001_.md" — name part after separator is empty; the pattern
        # requires .+ (at least one char), so this is rejected.
        num, name = parse_chapter_number("00001_.md")
        assert num is None


# ── chapter_filename / pad_chapter_number ──


class TestChapterFilename:
    def test_pad_5_digit(self):
        assert pad_chapter_number(1) == "00001"
        assert pad_chapter_number(42) == "00042"
        assert pad_chapter_number(99999) == "99999"
        assert pad_chapter_number(0) == "00000"

    def test_filename_format(self):
        assert chapter_filename(1, "开端") == "00001_开端.md"
        assert chapter_filename(100, "转折") == "00100_转折.md"


# ── count_tokens ──


class TestCountTokens:
    def test_empty(self):
        assert count_tokens("") == 0

    def test_ascii(self):
        # "hello" is a single cl100k_base token
        assert count_tokens("hello") >= 1

    def test_chinese_positive(self):
        # Chinese characters always consume tokens
        assert count_tokens("你好世界") > 0

    def test_monotonic(self):
        # Longer text → at least as many tokens
        assert count_tokens("a") <= count_tokens("a" * 100)


# ── scan_folder ──


class TestScanFolder:
    def test_orders_by_chapter_number(self, tmp_project: Path):
        # Deliberately write out of order
        write_chapter(tmp_project, 3, "三")
        write_chapter(tmp_project, 1, "一")
        write_chapter(tmp_project, 2, "二")

        chapters, _tw, _tt = scan_folder(str(tmp_project))
        assert [c.index for c in chapters] == [1, 2, 3]

    def test_skips_internal_dirs(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一")
        # Files under reserved dirs must be ignored
        draft_dir = tmp_project / "_续写草稿"
        draft_dir.mkdir()
        (draft_dir / "00099_草稿.md").write_text("x", encoding="utf-8")

        chapters, _tw, _tt = scan_folder(str(tmp_project))
        assert [c.index for c in chapters] == [1]

    def test_excludes_unprefixed_files(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一")
        (tmp_project / "笔记.md").write_text("note", encoding="utf-8")

        chapters, _tw, _tt = scan_folder(str(tmp_project))
        assert len(chapters) == 1
        assert chapters[0].index == 1

    def test_duplicate_number_deduped(self, tmp_project: Path):
        # Two files sharing chapter number 1.
        # scan_folder dedupes to one; which one survives is not guaranteed
        # (glob order is implementation-defined). Only assert the count.
        write_chapter(tmp_project, 1, "甲")
        write_chapter(tmp_project, 1, "乙")

        chapters, _tw, _tt = scan_folder(str(tmp_project))
        assert len(chapters) == 1
        assert chapters[0].index == 1

    def test_missing_folder_raises(self, tmp_path: Path):
        with pytest.raises(FileNotFoundError):
            scan_folder(str(tmp_path / "nonexistent"))

    def test_no_valid_chapters_raises(self, tmp_project: Path):
        (tmp_project / "笔记.md").write_text("x", encoding="utf-8")
        with pytest.raises(ValueError, match="No valid chapter"):
            scan_folder(str(tmp_project))

    def test_word_count_excludes_whitespace(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一", "a b c d e")  # 5 non-space chars
        chapters, tw, _tt = scan_folder(str(tmp_project))
        assert chapters[0].word_count == 5
        assert tw == 5

    def test_returns_token_counts(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一", "测试文本内容")
        chapters, _tw, tt = scan_folder(str(tmp_project))
        assert chapters[0].token_count > 0
        assert tt == chapters[0].token_count


# ── scan_folder_full ──


class TestScanFolderFull:
    def test_detects_gaps(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一")
        write_chapter(tmp_project, 3, "三")
        # gap at 2

        result = scan_folder_full(str(tmp_project))
        assert result["gaps"] == [2]
        assert result["max_chapter"] == 3
        assert result["has_issues"] is True

    def test_detects_duplicates(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "甲")
        write_chapter(tmp_project, 1, "乙")

        result = scan_folder_full(str(tmp_project))
        assert len(result["duplicates"]) == 1
        assert len(result["duplicates"][0]) == 2

    def test_detects_invalid_files(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一")
        (tmp_project / "随笔.md").write_text("x", encoding="utf-8")

        result = scan_folder_full(str(tmp_project))
        assert "随笔.md" in result["invalid_files"]

    def test_clean_project_no_issues(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一")
        write_chapter(tmp_project, 2, "二")

        result = scan_folder_full(str(tmp_project))
        assert result["gaps"] == []
        assert result["duplicates"] == []
        assert result["invalid_files"] == []
        assert result["has_issues"] is False

    def test_no_gaps_when_continuous(self, tmp_project: Path):
        for i in range(1, 6):
            write_chapter(tmp_project, i, f"ch{i}")
        result = scan_folder_full(str(tmp_project))
        assert result["gaps"] == []


# ── resolve_duplicates ──


class TestResolveDuplicates:
    def test_renames_later_created_to_new_number(self, tmp_project: Path):
        first = write_chapter(tmp_project, 1, "甲")
        # Create second file slightly later
        import time
        time.sleep(0.05)
        dup = write_chapter(tmp_project, 1, "乙")

        suggestions = resolve_duplicates(str(tmp_project))
        assert len(suggestions) == 1
        s = suggestions[0]
        assert s["old_chapter"] == 1
        assert s["new_chapter"] == 2  # bumped past existing max (1)
        assert str(dup) == s["old_path"]
        # Keeper (earliest ctime) is not in suggestions
        assert str(first) != s["old_path"]

    def test_no_duplicates_returns_empty(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一")
        write_chapter(tmp_project, 2, "二")
        assert resolve_duplicates(str(tmp_project)) == []


# ── fill_gaps ──


class TestFillGaps:
    def test_creates_placeholder_for_missing(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一")
        write_chapter(tmp_project, 3, "三")
        # gap at 2

        created = fill_gaps(str(tmp_project))
        assert len(created) == 1
        placeholder = Path(created[0])
        assert placeholder.exists()
        assert placeholder.name == "00002_第2章.md"
        assert "第2章" in placeholder.read_text(encoding="utf-8")

    def test_no_gaps_creates_nothing(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一")
        write_chapter(tmp_project, 2, "二")
        assert fill_gaps(str(tmp_project)) == []

    def test_multiple_gaps_all_filled(self, tmp_project: Path):
        write_chapter(tmp_project, 1, "一")
        write_chapter(tmp_project, 5, "五")
        # gaps at 2, 3, 4

        created = fill_gaps(str(tmp_project))
        created_names = sorted(Path(c).name for c in created)
        assert created_names == ["00002_第2章.md", "00003_第3章.md", "00004_第4章.md"]
