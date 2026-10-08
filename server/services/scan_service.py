"""Folder scanning and token counting service.

Chapter numbering convention:
  - Files MUST start with a 1-5 digit number followed by _ or - (e.g. 00001_开端.md).
  - Numbers are 0-padded to 5 digits internally for consistent sorting.
  - Files without a valid numeric prefix are excluded from context building.
  - Duplicate chapter numbers are detected; gaps can be filled with placeholders.
"""

import re
from pathlib import Path

# Imported before tiktoken is used: it pins TIKTOKEN_CACHE_DIR so a frozen
# build reads the bundled vocabulary instead of trying to download it.
import runtime  # noqa: F401  (import for side effect)
import tiktoken

from models.scan import ChapterInfo

# DeepSeek uses a tokenizer compatible with cl100k_base (GPT-4/3.5-turbo).
ENCODING = tiktoken.get_encoding("cl100k_base")

# Valid filename: starts with 1-5 digits, then _ or -, then name, then .md
_CHAPTER_PATTERN = re.compile(r"^(\d{1,5})[_-](.+)\.md$")


def parse_chapter_number(filename: str) -> tuple[int | None, str]:
    """Extract chapter number from a filename like '00001_开端.md'.

    Returns (chapter_number, display_name) or (None, full_filename).
    The number is returned as an int (no padding).
    """
    m = _CHAPTER_PATTERN.match(filename)
    if m:
        return int(m.group(1)), m.group(2)
    return None, filename


def pad_chapter_number(n: int) -> str:
    """Format chapter number as 5-digit zero-padded string."""
    return f"{n:05d}"


def chapter_filename(n: int, name: str) -> str:
    """Build a canonical chapter filename: 00001_开端.md"""
    return f"{pad_chapter_number(n)}_{name}.md"


def count_tokens(text: str) -> int:
    """Count tokens in text using tiktoken."""
    return len(ENCODING.encode(text))


def scan_folder(folder_path: str) -> tuple[list[ChapterInfo], int, int]:
    """Recursively scan folder for valid .md chapter files.

    Only files matching the 00001_name.md pattern are included.
    Returns (chapters, total_words, total_tokens).
    Raises FileNotFoundError if folder doesn't exist,
    ValueError if no valid chapter files found.
    """
    root = Path(folder_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Folder not found: {folder_path}")
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {folder_path}")

    # Collect all .md files (also flag invalid ones)
    valid_files: list[tuple[Path, int, str]] = []  # (path, number, display_name)
    invalid_files: list[Path] = []

    for f in root.glob("*.md"):
        if any(d in f.parts for d in ("_续写草稿", "_提示记录", "_backups")):
            continue
        num, display = parse_chapter_number(f.name)
        if num is not None and 0 <= num <= 99999:
            valid_files.append((f, num, display))
        else:
            invalid_files.append(f)

    # Warn about invalid files
    for f in invalid_files:
        print(f"[SCAN] WARNING: Skipping file without valid chapter number prefix: {f.name}")
        print(f"[SCAN]   Files must start with 1-5 digits + _ or -, e.g. '00001_开端.md'")

    if not valid_files:
        raise ValueError(f"No valid chapter files found in {folder_path}. "
                         f"Files must be named like '00001_开端.md' (1-5 digit number + _ + name).")

    # Sort by chapter number
    valid_files.sort(key=lambda t: t[1])

    # Detect and warn about duplicates
    seen_nums: set[int] = set()
    deduped: list[tuple[Path, int, str]] = []
    for f, num, display in valid_files:
        if num in seen_nums:
            print(f"[SCAN] WARNING: Duplicate chapter number {pad_chapter_number(num)} — "
                  f"skipping {f.name} (kept earlier file)")
            continue
        seen_nums.add(num)
        deduped.append((f, num, display))
    valid_files = deduped

    chapters: list[ChapterInfo] = []
    total_words = 0
    total_tokens = 0

    for f, num, display in valid_files:
        text = f.read_text(encoding="utf-8")
        token_count = count_tokens(text)
        word_count = len(text.replace("\n", "").replace(" ", ""))
        total_words += word_count
        total_tokens += token_count
        chapters.append(ChapterInfo(
            index=num,
            name=f.stem,
            path=str(f),
            word_count=word_count,
            token_count=token_count,
        ))

    return chapters, total_words, total_tokens


def scan_folder_full(folder_path: str) -> dict:
    """Extended scan returning chapters, warnings, and gap/duplicate info.

    Returns:
        {
            "chapters": list[ChapterInfo],
            "total_words": int, "total_tokens": int,
            "invalid_files": list[str],      # filenames without valid prefix
            "duplicates": list[list[str]],   # groups of paths sharing a chapter number
            "gaps": list[int],               # missing chapter numbers in sequence
            "max_chapter": int,              # highest chapter number found
        }
    """
    root = Path(folder_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Folder not found: {folder_path}")

    valid: list[tuple[Path, int, str]] = []
    invalid: list[str] = []
    duplicates: dict[int, list[Path]] = {}

    for f in root.glob("*.md"):
        if any(d in f.parts for d in ("_续写草稿", "_提示记录", "_backups")):
            continue
        num, display = parse_chapter_number(f.name)
        if num is not None and 0 <= num <= 99999:
            valid.append((f, num, display))
            duplicates.setdefault(num, []).append(f)
        else:
            invalid.append(f.name)

    # Sort by number
    valid.sort(key=lambda t: t[1])

    # Find duplicate groups
    dup_groups = [[str(p) for p in paths] for paths in duplicates.values() if len(paths) > 1]

    # Find gaps in sequence
    max_chapter = valid[-1][1] if valid else 0
    existing = {t[1] for t in valid}
    gaps = sorted([n for n in range(1, max_chapter + 1) if n not in existing])

    # Build chapter list (for duplicates, take the first one found)
    seen = set()
    chapters: list[ChapterInfo] = []
    total_words = 0
    total_tokens = 0
    for f, num, display in valid:
        if num in seen:
            # Duplicate — use creation time to pick which one, but for now skip extra
            continue
        seen.add(num)
        text = f.read_text(encoding="utf-8")
        token_count = count_tokens(text)
        word_count = len(text.replace("\n", "").replace(" ", ""))
        total_words += word_count
        total_tokens += token_count
        chapters.append(ChapterInfo(
            index=num,
            name=f.stem,
            path=str(f),
            word_count=word_count,
            token_count=token_count,
        ))

    return {
        "chapters": chapters,
        "total_words": total_words,
        "total_tokens": total_tokens,
        "invalid_files": invalid,
        "duplicates": dup_groups,
        "gaps": gaps,
        "max_chapter": max_chapter,
        "has_issues": bool(invalid or dup_groups or gaps),
    }


def resolve_duplicates(folder_path: str) -> list[dict]:
    """Detect duplicate chapter numbers and resolve by creation time.

    For each duplicate group, keeps the earliest-created file and returns
    rename suggestions for the others. New numbers are chosen to avoid
    existing chapter numbers, not just filename collisions.
    """
    root = Path(folder_path).resolve()
    duplicates: dict[int, list[Path]] = {}

    for f in root.glob("*.md"):
        if any(d in f.parts for d in ("_续写草稿", "_提示记录", "_backups")):
            continue
        num, _ = parse_chapter_number(f.name)
        if num is not None:
            duplicates.setdefault(num, []).append(f)

    # Collect all existing chapter numbers
    existing_nums = set(duplicates.keys())

    rename_suggestions: list[dict] = []
    for num, paths in duplicates.items():
        if len(paths) <= 1:
            continue
        paths.sort(key=lambda p: p.stat().st_ctime)
        keeper = paths[0]
        for dup in paths[1:]:
            # Extract the display name (part after the number prefix)
            _, display = parse_chapter_number(dup.name)
            if not display:
                display = f"ch{num}"
            # Remove .md extension from display if present
            if display.endswith(".md"):
                display = display[:-3]
            # Find an unused chapter number
            new_num = max(existing_nums, default=0) + 1
            while new_num in existing_nums:
                new_num += 1
            existing_nums.add(new_num)
            new_name = chapter_filename(new_num, display)
            new_path = root / new_name
            rename_suggestions.append({
                "old_path": str(dup),
                "new_path": str(new_path),
                "new_name": new_name,
                "old_chapter": num,
                "new_chapter": new_num,
            })

    return rename_suggestions


def fill_gaps(folder_path: str) -> list[str]:
    """Create placeholder .md files for missing chapter numbers.

    Returns list of created file paths.
    """
    valid = scan_folder_full(folder_path)
    gaps = valid["gaps"]
    root = Path(folder_path).resolve()
    created = []
    for n in gaps:
        filename = chapter_filename(n, f"第{n}章")
        filepath = root / filename
        filepath.write_text(f"# 第{n}章\n\n", encoding="utf-8")
        created.append(str(filepath))
    return created
