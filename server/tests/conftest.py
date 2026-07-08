"""Shared pytest fixtures for NextFrame backend tests."""

from pathlib import Path

import pytest


@pytest.fixture
def tmp_project(tmp_path: Path) -> Path:
    """An empty project folder for chapter/scan tests.

    Tests create their own 00001_*.md files inside this directory so each
    case is hermetic — no dependency on the real `projects/` samples.
    """
    return tmp_path


def write_chapter(folder: Path, number: int, name: str, body: str = "") -> Path:
    """Helper: write a canonically-named chapter file and return its path."""
    p = folder / f"{number:05d}_{name}.md"
    p.write_text(body or f"# {name}\n\n{name}的内容。", encoding="utf-8")
    return p
