"""File I/O service — list, read, write, create markdown files."""

from pathlib import Path
from datetime import datetime

from models.scan import ChapterInfo
from services.scan_service import _parse_chapter_index

DRAFT_DIR_NAME = "_续写草稿"


def list_files(folder_path: str) -> list[dict]:
    """List all .md files in folder, sorted by numeric prefix."""
    root = Path(folder_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Folder not found: {folder_path}")
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {folder_path}")

    md_files: list[Path] = []
    for f in root.glob("*.md"):
        if any(d in f.parts for d in (DRAFT_DIR_NAME, "_提示记录")):
            continue
        md_files.append(f)

    md_files.sort(key=lambda p: (_parse_chapter_index(p.stem), p.stem))

    result = []
    for f in md_files:
        stat = f.stat()
        text = f.read_text(encoding="utf-8")
        char_count = len(text.replace("\n", "").replace(" ", ""))
        result.append({
            "name": f.name,
            "stem": f.stem,
            "path": str(f),
            "index": _parse_chapter_index(f.stem),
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
    """Create a new empty .md file. Auto-appends .md if missing."""
    root = Path(folder_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Folder not found: {folder_path}")

    if not filename.endswith(".md"):
        filename += ".md"

    # Generate next index: find max index + 1
    existing = [f.stem for f in root.glob("*.md")]
    max_idx = max((_parse_chapter_index(s) for s in existing), default=0)
    new_idx = max_idx + 1

    # Filename with index prefix
    stem = filename[:-3]  # remove .md
    # If stem doesn't start with digits, prepend index
    if not stem[0].isdigit():
        stem = f"{new_idx:02d}_{stem}"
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
    return {
        "name": new_path.name,
        "stem": new_path.stem,
        "path": str(new_path),
        "char_count": 0,
        "size_bytes": stat.st_size,
        "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
    }
