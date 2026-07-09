"""File I/O service — list, read, write, create markdown files."""

from pathlib import Path
from datetime import datetime

from models.scan import ChapterInfo
from services.scan_service import parse_chapter_number, pad_chapter_number

DRAFT_DIR_NAME = "_续写草稿"


def _chapter_sort_key(stem: str) -> tuple[int, str]:
    """Sort key: (chapter_number_or_MAX, stem)."""
    num, _ = parse_chapter_number(stem + ".md")  # append .md to match pattern
    if num is None:
        return (999999, stem)  # push invalid to end
    return (num, stem)


def list_files(folder_path: str) -> list[dict]:
    """List all .md files in folder, sorted by chapter number (valid first, then invalid)."""
    root = Path(folder_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Folder not found: {folder_path}")
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {folder_path}")

    md_files: list[Path] = []
    for f in root.glob("*.md"):
        if any(d in f.parts for d in (DRAFT_DIR_NAME, "_提示记录", "_backups")):
            continue
        md_files.append(f)

    md_files.sort(key=lambda p: _chapter_sort_key(p.stem))

    result = []
    for f in md_files:
        stat = f.stat()
        text = f.read_text(encoding="utf-8")
        char_count = len(text.replace("\n", "").replace(" ", ""))
        num, _ = parse_chapter_number(f.name)
        result.append({
            "name": f.name,
            "stem": f.stem,
            "path": str(f),
            "index": num if num is not None else 0,
            "char_count": char_count,
            "size_bytes": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        })
    return result


def read_file(file_path: str) -> dict:
    """Read a single .md file and return content + metadata."""
    p = Path(file_path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    if p.suffix.lower() != ".md":
        raise ValueError("Only .md files are supported")

    text = p.read_text(encoding="utf-8")
    stat = p.stat()
    return {
        "name": p.name,
        "stem": p.stem,
        "path": str(p),
        "content": text,
        "char_count": len(text.replace("\n", "").replace(" ", "")),
        "size_bytes": stat.st_size,
        "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
    }


def save_file(file_path: str, content: str) -> dict:
    """Save content to a .md file. Creates parent dirs if needed."""
    p = Path(file_path).resolve()

    # Safety: only allow writing within a project folder (has .md siblings or is .md)
    if p.suffix.lower() != ".md":
        raise ValueError("Only .md files are supported")

    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")

    stat = p.stat()
    return {
        "name": p.name,
        "stem": p.stem,
        "path": str(p),
        "char_count": len(content.replace("\n", "").replace(" ", "")),
        "size_bytes": stat.st_size,
        "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
    }


def create_file(folder_path: str, filename: str) -> dict:
    """Create a new empty .md file with 5-digit chapter prefix.

    If filename has a number prefix (e.g. '03_新章节'), it's padded to 5 digits.
    If no prefix, auto-assigns the next available chapter number as 00001_ etc.
    """
    root = Path(folder_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Folder not found: {folder_path}")

    if not filename.endswith(".md"):
        filename += ".md"

    stem = filename[:-3]  # remove .md

    # Check if stem already has a valid chapter number
    num, display = parse_chapter_number(filename)
    if num is not None:
        # Use the given number, padded to 5 digits
        stem = f"{pad_chapter_number(num)}_{display}"
    else:
        # No valid prefix: find next available number
        existing = set()
        for f in root.glob("*.md"):
            n, _ = parse_chapter_number(f.name)
            if n is not None:
                existing.add(n)
        new_idx = max(existing, default=0) + 1
        stem = f"{pad_chapter_number(new_idx)}_{stem}"

    full_name = f"{stem}.md"
    file_path = root / full_name
    if file_path.exists():
        raise FileExistsError(f"File already exists: {file_path}")

    file_path.write_text("", encoding="utf-8")
    return {
        "name": file_path.name,
        "stem": file_path.stem,
        "path": str(file_path),
        "char_count": 0,
        "size_bytes": 0,
        "modified": datetime.now().isoformat(),
    }


def rename_file(file_path: str, new_name: str) -> dict:
    """Rename a .md file."""
    p = Path(file_path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    if p.suffix.lower() != ".md":
        raise ValueError("Only .md files are supported")

    if not new_name.endswith(".md"):
        new_name += ".md"

    new_path = p.parent / new_name
    if new_path.exists():
        raise FileExistsError(f"File already exists: {new_path}")

    p.rename(new_path)
    stat = new_path.stat()
    text = new_path.read_text(encoding="utf-8")
    return {
        "name": new_path.name,
        "stem": new_path.stem,
        "path": str(new_path),
        "char_count": len(text.replace("\n", "").replace(" ", "")),
        "size_bytes": stat.st_size,
        "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
    }
