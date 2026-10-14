"""废纸篓 (scrap bin) — where unsaved attach predictions land.

When 挂载运行 has no project folder configured (``attach_save_folder`` empty)
the prediction would otherwise vanish with the card. Instead it is written
here, as the same markdown shape the history panel already parses. The bin
holds a bounded number of records (``attach_scrap_capacity``, default 100);
each write prunes the oldest files beyond the limit.
"""

import shutil
from datetime import datetime
from pathlib import Path

from services.hint_store import render_hint_markdown

SCRAP_DIR_NAME = "废纸篓"


def scrap_dir() -> Path:
    """The bin lives next to .env / projects / logs (writable root)."""
    import runtime

    return Path(runtime.writable_root()) / SCRAP_DIR_NAME


def enforce_capacity(limit: int, directory: Path | None = None) -> list[Path]:
    """Delete the oldest records beyond ``limit``. Returns the removed paths."""
    directory = directory or scrap_dir()
    if not directory.is_dir() or limit < 1:
        return []
    files = sorted(directory.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
    removed: list[Path] = []
    for old in files[limit:]:
        try:
            old.unlink()
            removed.append(old)
        except OSError:  # noqa: BLE001 — locked file: try again next write
            pass
    return removed


def write_scrap(
    *,
    context: str,
    hint_text: str,
    mode: str,
    temperature: float,
    reasoning_text: str = "",
    capacity: int = 100,
) -> Path:
    """Write one scrap record, then prune beyond capacity."""
    directory = scrap_dir()
    directory.mkdir(parents=True, exist_ok=True)

    ts = datetime.now()
    base = ts.strftime("%Y%m%d_%H%M%S")
    # Ball clicks can fire several predictions within one second — keep the
    # filename unique instead of overwriting like the hint store does.
    filepath = directory / (base + ".md")
    n = 1
    while filepath.exists():
        n += 1
        filepath = directory / f"{base}-{n}.md"
    filepath.write_text(
        render_hint_markdown(
            ts=ts, mode=mode, temperature=temperature,
            context=context, hint_text=hint_text, reasoning_text=reasoning_text,
        ),
        encoding="utf-8",
    )
    enforce_capacity(capacity, directory)
    return filepath


def list_scraps(directory: Path | None = None) -> list[dict]:
    """All scrap records, newest first (same shape as the hints list)."""
    directory = directory or scrap_dir()
    if not directory.is_dir():
        return []
    files = sorted(directory.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
    scraps = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        scraps.append({
            "path": str(f),
            "name": f.name,
            "content": text,
            "preview": text[:200],
            "modified": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
        })
    return scraps


def clear_scraps(directory: Path | None = None) -> None:
    directory = directory or scrap_dir()
    if directory.is_dir():
        shutil.rmtree(directory)
