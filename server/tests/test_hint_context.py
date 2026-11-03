"""Regression tests for _build_memory_context (memory-bank context builder).

Focus: cursor truncation of the CURRENT chapter must slice the chapter's
own text before joining — an in-chapter '---' scene break must never be
taken for the chapter separator (the old rfind-based logic dropped the
front of the current chapter and cut the tail at the wrong offset).
"""

from pathlib import Path

from routers.hint_router import _build_memory_context


def _make_project(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    return tmp_path


def test_cursor_truncation_with_in_chapter_scene_break(tmp_path):
    ch1 = "第一章的第一句。第一章的第二句。"
    ch2 = "第二章前半场景第一句。前半场景第二句。\n\n---\n\n后半场景只有这里。"
    _make_project(tmp_path, {"00001_一.md": ch1, "00002_二.md": ch2})
    ch2_path = str(tmp_path / "00002_二.md")

    # Cursor sits inside the front scene, before the in-chapter '---'
    # ("第二章前半场景第一句。前半场景第二句。" = 19 chars).
    context, count = _build_memory_context(
        str(tmp_path), ch2_path, cursor_char_position=19,
        start_chapter=1, use_setup_prefix=False,
    )

    assert count == 2
    # Preceding chapter is kept in full.
    assert ch1 in context
    # The front of the current chapter is NOT dropped (old bug).
    assert "前半场景第一句" in context
    assert "前半场景第二句" in context
    # Text after the cursor is excluded.
    assert "后半场景" not in context
    assert context.endswith(ch2[:19])


def test_cursor_truncation_single_chapter(tmp_path):
    ch1 = "单章节的前半句。后半句在光标之后。"
    _make_project(tmp_path, {"00001_一.md": ch1})
    ch1_path = str(tmp_path / "00001_一.md")

    # No chapter separator exists in the joined context — the old logic
    # silently skipped truncation; the new one must still cut at cursor.
    context, count = _build_memory_context(
        str(tmp_path), ch1_path, cursor_char_position=8,
        start_chapter=1, use_setup_prefix=False,
    )

    assert count == 1
    assert context.endswith(ch1[:8])
    assert "后半句" not in context


def test_no_cursor_keeps_full_text(tmp_path):
    ch1 = "第一章全文。"
    ch2 = "第二章全文。"
    _make_project(tmp_path, {"00001_一.md": ch1, "00002_二.md": ch2})
    ch2_path = str(tmp_path / "00002_二.md")

    context, count = _build_memory_context(
        str(tmp_path), ch2_path, cursor_char_position=None,
        start_chapter=1, use_setup_prefix=False,
    )

    assert count == 2
    assert ch1 in context
    assert ch2 in context


def test_truncation_applies_only_to_current_chapter(tmp_path):
    ch1 = "第一章完整保留，不应被光标截断。"
    ch2 = "第二章只保留到光标处为止。"
    _make_project(tmp_path, {"00001_一.md": ch1, "00002_二.md": ch2})
    ch2_path = str(tmp_path / "00002_二.md")

    cursor = 5
    context, _count = _build_memory_context(
        str(tmp_path), ch2_path, cursor_char_position=cursor,
        start_chapter=1, use_setup_prefix=False,
    )

    assert ch1 in context  # preceding chapter untouched
    assert ch2[:cursor] in context
    assert "光标处为止" not in context
