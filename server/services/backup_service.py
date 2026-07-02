"""Backup service — zip project folder and manage retention."""

import io
import zipfile
from datetime import datetime
from pathlib import Path

BACKUP_DIR = "_backups"
EXCLUDE_DIRS = {"_续写草稿", "_提示记录", "_backups"}


def create_backup(folder_path: str, keep_count: int = 10) -> dict:
    """Create a timestamped zip backup of the project folder.

    Returns {status, backup_name, path, kept_count}.
    """
    root = Path(folder_path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Project folder not found: {folder_path}")

    backup_dir = root / BACKUP_DIR
    backup_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"backup_{ts}.zip"
    backup_path = backup_dir / backup_name

    # Create zip of project files (exclude backup/draft/hint dirs)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(root.glob("**/*"), key=lambda x: str(x)):
            if f.is_dir():
                continue
            # Skip excluded directories
            parts = set(f.relative_to(root).parts)
            if parts & EXCLUDE_DIRS:
                continue
            zf.write(f, arcname=str(f.relative_to(root)))

    buf.seek(0)
    backup_path.write_bytes(buf.getvalue())

    # Cleanup old backups
    backups = sorted(backup_dir.glob("backup_*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    removed = 0
    for old in backups[keep_count:]:
        old.unlink()
        removed += 1

    return {
        "status": "ok",
        "backup_name": backup_name,
        "path": str(backup_path),
        "kept_count": len(backups) - removed,
        "removed_count": removed,
    }
