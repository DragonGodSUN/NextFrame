"""Folder scanning and token counting service."""

import re
from pathlib import Path

import tiktoken

from models.scan import ChapterInfo

# DeepSeek uses a tokenizer compatible with cl100k_base (GPT-4/3.5-turbo).
# We default to cl100k_base as a close approximation.
ENCODING = tiktoken.get_encoding("cl100k_base")

# Filename pattern: leading digits (optional separator like _ or -)
_CHAPTER_PATTERN = re.compile(r"^(\d+)")


def _parse_chapter_index(filename: str) -> int:
    """Extract leading numeric index from filename, fall back to 0."""
    m = _CHAPTER_PATTERN.match(filename)
    return int(m.group(1)) if m else 0


def count_tokens(text: str) -> int:
    """Count tokens in text using tiktoken."""
    return len(ENCODING.encode(text))


def scan_folder(folder_path: str) -> tuple[list[ChapterInfo], int, int]:
    """Recursively scan folder for .md files, sorted by numeric prefix.

    Returns (chapters, total_words, total_tokens).
    """
    root = Path(folder_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Folder not found: {folder_path}")
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {folder_path}")

    md_files: list[Path] = []
    for f in root.glob("*.md"):
        # Skip files inside _续写草稿 or _提示记录
        if any(d in f.parts for d in ("_续写草稿", "_提示记录", "_backups")):
            continue
        md_files.append(f)

    if not md_files:
        raise ValueError(f"No .md files found in {folder_path}")

    # Sort by numeric prefix, then by name
    md_files.sort(key=lambda p: (_parse_chapter_index(p.stem), p.stem))

    chapters: list[ChapterInfo] = []
    total_words = 0
    total_tokens = 0

    for f in md_files:
        text = f.read_text(encoding="utf-8")
        token_count = count_tokens(text)
        # Rough Chinese word count (characters minus whitespace)
        word_count = len(text.replace("\n", "").replace(" ", ""))
        total_words += word_count
        total_tokens += token_count
        chapters.append(ChapterInfo(
            index=_parse_chapter_index(f.stem),
            name=f.stem,
            path=str(f),
            word_count=word_count,
            token_count=token_count,
        ))

    return chapters, total_words, total_tokens
