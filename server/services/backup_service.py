"""Backup service — atomic zip backups, safe listing, and restore.

Project layout::

    <project>/
       00001_开端.md
       ...
       _backups/backup_20261214_211748_123456.zip   <- backups live here
       _续写草稿/  _提示记录/                        <- never backed up

Safety rules enforced here (the router maps ``ValueError`` -> HTTP 400 and
``FileNotFoundError`` -> HTTP 404):

* ``create_backup`` writes the zip to a temp file inside ``_backups`` first and
  then swaps it in with ``os.replace``; names embed microseconds (plus a
  numeric suffix on the rare collision) so rapid calls never overwrite each
  other. Temp files never match ``backup_*.zip`` and are removed on failure.
* ``list_backups`` only reports regular ``backup_*.zip`` files.
* ``restore_backup`` validates the backup name, archive integrity, every zip
  member path, and target conflicts *before* creating a safety backup or
  touching the project folder. Unsafe member paths (absolute paths, drive
  letters, ``..``, reserved top-level dirs, symlinks) raise ``ValueError``.
  Files present in the archive overwrite their project copies; files absent
  from the archive are left alone.
"""

import os
import shutil
import stat
import tempfile
import zipfile
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any

BACKUP_DIR = "_backups"
EXCLUDE_DIRS = {"_续写草稿", "_提示记录", "_backups"}
BACKUP_PREFIX = "backup_"
BACKUP_SUFFIX = ".zip"

_EXCLUDE_DIRS_FOLDED = {name.casefold() for name in EXCLUDE_DIRS}
_RESERVED_DEVICE_NAMES = {"con", "prn", "aux", "nul"} | {
    f"{prefix}{i}" for prefix in ("com", "lpt") for i in range(1, 10)
}
_INVALID_WINDOWS_CHARS = set('<>:"|?*')
_TEMP_PREFIX = ".tmp_backup_"
_RESTORE_TEMP_PREFIX = ".restore_"

# Archive read failures that should surface as a bad backup (HTTP 400) rather
# than a server error. Our own validation errors are ValueError and pass
# through untouched.
_ARCHIVE_ERRORS = (
    zipfile.BadZipFile,
    EOFError,
    RuntimeError,  # encrypted members / bad decompressor state
    NotImplementedError,  # unsupported compression method
    zlib.error,
)


# ── Path / name helpers ──────────────────────────────────────────────────────


def _resolve_project_root(folder_path: str) -> Path:
    """Resolve and validate a project folder path."""
    if not isinstance(folder_path, (str, os.PathLike)) or not str(folder_path).strip():
        raise ValueError("folder_path must be a non-empty path")
    root = Path(folder_path).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Project folder not found: {folder_path}")
    return root


def _resolve_backup_dir(root: Path) -> Path:
    """Return ``<root>/_backups``, refusing a symlinked backup directory.

    A symlinked ``_backups`` could point outside the project, so both listing
    and restoring treat it as invalid instead of following it.
    """
    backup_dir = root / BACKUP_DIR
    if backup_dir.resolve() != backup_dir:
        raise ValueError("Backup directory must be inside the project folder")
    return backup_dir


def _is_excluded(rel_path: Path) -> bool:
    """True when any path component is a reserved (never-backed-up) dir."""
    return any(part.casefold() in _EXCLUDE_DIRS_FOLDED for part in rel_path.parts)


def _is_backup_file_name(name: str) -> bool:
    """True for ``backup_<something>.zip`` (plain file name, not a path)."""
    return (
        name.startswith(BACKUP_PREFIX)
        and name.endswith(BACKUP_SUFFIX)
        and len(name) >= len(BACKUP_PREFIX) + len(BACKUP_SUFFIX)
    )


def _iter_backup_files(backup_dir: Path) -> list[Path]:
    """Regular ``backup_*.zip`` files directly inside ``backup_dir``."""
    if not backup_dir.is_dir():
        return []
    files: list[Path] = []
    try:
        entries = list(backup_dir.iterdir())
    except OSError:
        return []
    for p in entries:
        if p.is_symlink():
            continue
        try:
            if not p.is_file():
                continue
        except OSError:
            continue
        if _is_backup_file_name(p.name):
            files.append(p)
    return files


def _backup_sort_key(p: Path) -> tuple[float, str]:
    """Newest first; the timestamped name breaks mtime ties deterministically."""
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0.0
    return (mtime, p.name)


def _sorted_backup_files(backup_dir: Path) -> list[Path]:
    return sorted(_iter_backup_files(backup_dir), key=_backup_sort_key, reverse=True)


def _created_iso(mtime: float) -> str:
    return datetime.fromtimestamp(mtime).isoformat(timespec="seconds")


def _unique_backup_path(backup_dir: Path) -> tuple[Path, str]:
    """Pick a not-yet-used ``backup_<timestamp>_<micros>[_N].zip`` name."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    base = f"{BACKUP_PREFIX}{stamp}"
    name = f"{base}{BACKUP_SUFFIX}"
    n = 1
    while (backup_dir / name).exists():
        name = f"{base}_{n}{BACKUP_SUFFIX}"
        n += 1
    return backup_dir / name, name


def _validate_backup_name(backup_name: str) -> str:
    """Validate a caller-supplied backup name; returns it unchanged.

    Only plain basenames that look like ``backup_*.zip`` are accepted. Path
    separators, drive/ADS colons, control characters and ``..`` (anywhere)
    are rejected before any filesystem lookup.
    """
    if not isinstance(backup_name, str) or not backup_name:
        raise ValueError("Invalid backup name: must not be empty")
    if any(ord(ch) < 32 for ch in backup_name):
        raise ValueError(f"Invalid backup name: {backup_name!r}")
    if "/" in backup_name or "\\" in backup_name or ":" in backup_name:
        raise ValueError(f"Invalid backup name: {backup_name!r}")
    if backup_name in (".", "..") or ".." in backup_name:
        raise ValueError(f"Invalid backup name: {backup_name!r}")
    if Path(backup_name).name != backup_name:
        raise ValueError(f"Invalid backup name: {backup_name!r}")
    if not _is_backup_file_name(backup_name):
        raise ValueError("Invalid backup name: must match backup_*.zip")
    return backup_name


def _validate_zip_member(name: str) -> list[str]:
    """Validate one zip member path; returns its normalized components.

    Raises ``ValueError`` for absolute paths, drive letters / colons, ``..``
    or ``.`` components, reserved top-level directories, Windows alias names
    and reserved device names. Backslashes are treated as separators too.
    """
    if not name or "\x00" in name:
        raise ValueError(f"Unsafe path in backup: {name!r}")
    normalized = name.replace("\\", "/")
    if normalized.startswith("/"):
        raise ValueError(f"Unsafe path in backup: {name!r}")
    parts = normalized.split("/")
    if parts and parts[-1] == "":
        # Directory entry such as "sub/" — drop the trailing empty part.
        parts = parts[:-1]
    if not parts:
        raise ValueError(f"Unsafe path in backup: {name!r}")
    for part in parts:
        if part in ("", ".", ".."):
            raise ValueError(f"Unsafe path in backup: {name!r}")
        if any(ord(ch) < 32 for ch in part):
            raise ValueError(f"Unsafe path in backup: {name!r}")
        if any(ch in _INVALID_WINDOWS_CHARS for ch in part):
            raise ValueError(f"Unsafe path in backup: {name!r}")
        if part != part.rstrip(" ."):
            # Windows strips trailing dots/spaces, which can alias another name.
            raise ValueError(f"Unsafe path in backup: {name!r}")
        if part.split(".")[0].casefold() in _RESERVED_DEVICE_NAMES:
            raise ValueError(f"Unsafe path in backup: {name!r}")
    if parts[0].casefold() in _EXCLUDE_DIRS_FOLDED:
        raise ValueError(f"Refusing to restore reserved directory in backup: {name!r}")
    return parts


# ── Public API ───────────────────────────────────────────────────────────────


def create_backup(folder_path: str, keep_count: int = 10) -> dict[str, Any]:
    """Create a timestamped zip backup of the project folder.

    Returns ``{status, backup_name, path, kept_count, removed_count}``.
    The zip is written atomically (temp file + ``os.replace``), excludes the
    reserved dirs, and retention never removes the backup just created.
    """
    if not isinstance(keep_count, int) or isinstance(keep_count, bool) or keep_count < 1:
        raise ValueError("keep_count must be an integer >= 1")

    root = _resolve_project_root(folder_path)

    backup_dir = _resolve_backup_dir(root)
    if backup_dir.exists() and not backup_dir.is_dir():
        raise ValueError(f"Backup path is not a directory: {backup_dir}")
    backup_dir.mkdir(parents=True, exist_ok=True)

    backup_path, backup_name = _unique_backup_path(backup_dir)

    # Write the archive into a temp file inside _backups. The temp name does
    # not match backup_*.zip and _backups is excluded from the archive, so it
    # can never end up inside the backup itself.
    fd, tmp_name = tempfile.mkstemp(
        dir=str(backup_dir), prefix=_TEMP_PREFIX, suffix=".tmp"
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(root.glob("**/*"), key=lambda x: str(x)):
                if f.is_dir():
                    continue
                rel = f.relative_to(root)
                if _is_excluded(rel):
                    continue
                zf.write(f, arcname=rel.as_posix())
        os.replace(tmp_path, backup_path)
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

    # Retention: the new backup always survives; keep at most keep_count - 1
    # older backups, dropping the oldest by (mtime, name).
    all_backups = _sorted_backup_files(backup_dir)
    others = [p for p in all_backups if p.name != backup_name]
    keep_others = max(keep_count - 1, 0)
    removed = 0
    for old in others[keep_others:]:
        try:
            old.unlink()
        except FileNotFoundError:
            continue
        removed += 1

    return {
        "status": "ok",
        "backup_name": backup_name,
        "path": str(backup_path),
        "kept_count": len(all_backups) - removed,
        "removed_count": removed,
    }


def list_backups(folder_path: str) -> list[dict[str, Any]]:
    """List ``backup_*.zip`` files in ``<project>/_backups``, newest first.

    Each entry is ``{name, size_bytes, created}`` where ``created`` is a
    local ISO-8601 timestamp (seconds precision) derived from the file mtime.
    A missing project folder raises ``FileNotFoundError``; a missing
    ``_backups`` directory yields ``[]``.
    """
    root = _resolve_project_root(folder_path)
    backup_dir = _resolve_backup_dir(root)
    if not backup_dir.is_dir():
        return []

    entries: list[dict[str, Any]] = []
    for p in _sorted_backup_files(backup_dir):
        try:
            st = p.stat()
        except OSError:
            continue
        entries.append(
            {
                "name": p.name,
                "size_bytes": st.st_size,
                "created": _created_iso(st.st_mtime),
            }
        )
    return entries


def restore_backup(
    folder_path: str, backup_name: str, create_safety_backup: bool = True
) -> dict[str, Any]:
    """Restore a backup zip into the project folder.

    All validation happens before the project is modified: the folder, the
    backup name, the resolved zip location, archive integrity, every member
    path, and target conflicts (a file blocking a needed directory, or a
    directory where a file should go). A rejected restore therefore leaves the
    project untouched and creates no safety backup.

    Files in the archive overwrite existing project files and recreate deleted
    ones; files absent from the archive are not deleted. When
    ``create_safety_backup`` is true the current project is backed up first
    and its name is returned as ``safety_backup``.

    Returns ``{status, backup_name, restored, safety_backup}``.
    """
    root = _resolve_project_root(folder_path)
    name = _validate_backup_name(backup_name)
    backup_dir = _resolve_backup_dir(root)
    if backup_dir.exists() and not backup_dir.is_dir():
        raise ValueError(f"Backup path is not a directory: {backup_dir}")

    zip_path = backup_dir / name
    if zip_path.is_symlink():
        raise ValueError(f"Backup must be a regular file: {name}")
    if zip_path.resolve().parent != backup_dir:
        raise ValueError(f"Backup path escapes the backup directory: {name}")
    if not zip_path.is_file():
        raise FileNotFoundError(f"Backup not found: {name}")

    # ── Validate the archive completely before touching the project. ──────
    file_members: dict[tuple[str, ...], zipfile.ZipInfo] = {}
    try:
        if not zipfile.is_zipfile(zip_path):
            raise ValueError(f"Invalid backup archive: {name}")
        with zipfile.ZipFile(zip_path, "r") as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                raise ValueError(
                    f"Corrupt backup archive: {name} (bad member: {bad_member})"
                )
            for info in zf.infolist():
                parts = _validate_zip_member(info.filename)
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError(f"Unsafe path in backup: {info.filename!r}")
                if info.is_dir():
                    continue
                file_members[tuple(parts)] = info
    except _ARCHIVE_ERRORS as exc:
        raise ValueError(f"Invalid backup archive: {name}") from exc

    # Pre-flight target checks (no filesystem writes yet).
    rel_paths = list(file_members)
    member_set = set(rel_paths)
    for parts in rel_paths:
        for i in range(1, len(parts)):
            if tuple(parts[:i]) in member_set:
                raise ValueError(
                    f"Conflicting paths in backup: {'/'.join(parts)!r}"
                )
    targets: list[Path] = []
    for parts in rel_paths:
        rel = "/".join(parts)
        target = root.joinpath(*parts)
        if not target.parent.resolve().is_relative_to(root):
            raise ValueError(f"Unsafe path in backup: {rel!r}")
        for i in range(1, len(parts)):
            ancestor = root.joinpath(*parts[:i])
            if (ancestor.exists() or ancestor.is_symlink()) and not ancestor.is_dir():
                raise ValueError(
                    f"Cannot restore {rel!r}: {'/'.join(parts[:i])!r} is not a directory"
                )
        if target.is_dir():
            raise ValueError(f"Cannot restore {rel!r}: target is a directory")
        targets.append(target)

    # Extract into a temp dir first: a failure here still leaves the project
    # untouched.
    with tempfile.TemporaryDirectory(prefix="nextframe_restore_") as tmp_dir:
        tmp_root = Path(tmp_dir)
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for parts, info in file_members.items():
                    dest = tmp_root.joinpath(*parts)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out)
        except _ARCHIVE_ERRORS as exc:
            raise ValueError(f"Corrupt backup archive: {name}") from exc
        except OSError as exc:
            raise ValueError(f"Unreadable backup archive: {name}") from exc

        # Safety backup reflects the pre-restore project state. It is created
        # after extraction so retention can never delete the archive we are
        # restoring before we have copied it out.
        safety_name: str | None = None
        if create_safety_backup:
            safety = create_backup(str(root))
            safety_name = safety["backup_name"]

        restored = 0
        for parts, target in zip(rel_paths, targets):
            src = tmp_root.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            # Per-file atomic swap so a reader never sees a half-written file.
            fd, tmp_name = tempfile.mkstemp(
                dir=str(target.parent), prefix=_RESTORE_TEMP_PREFIX, suffix=".tmp"
            )
            os.close(fd)
            tmp_target = Path(tmp_name)
            try:
                shutil.copyfile(src, tmp_target)
                os.replace(tmp_target, target)
            finally:
                if tmp_target.exists():
                    try:
                        tmp_target.unlink()
                    except OSError:
                        pass
            restored += 1

    return {
        "status": "ok",
        "backup_name": name,
        "restored": restored,
        "safety_backup": safety_name,
    }
