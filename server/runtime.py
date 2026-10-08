"""Runtime path resolution and portable-bundle bootstrap.

A NextFrame process runs in one of two shapes, and every path below depends on
which one it is:

* **dev checkout** — ``python -m uvicorn main:app`` from ``server/``. Read-only
  assets and user data both live in the repository root.
* **frozen portable bundle** — ``NextFrame.exe`` produced by PyInstaller. The
  executable sits in a folder the user owns, and everything bundled *inside*
  the executable is read-only. So the two roles are split:

  - :func:`writable_root` — the folder holding ``NextFrame.exe``. Holds ``.env``,
    ``projects/`` and ``logs/``. Keeping these beside the exe is what makes the
    bundle portable: move or zip the folder and the user's work moves with it.
  - :func:`resource_root` — PyInstaller's extraction dir (``sys._MEIPASS``),
    holding the prebuilt frontend, ``.env.example``, the tiktoken cache and the
    seed project.

Set ``NEXTFRAME_HOME`` to override the writable root (useful for tests and for
keeping data outside the program folder).

Importing this module also pins tiktoken's cache directory, so it must be
imported *before* anything pulls in :mod:`services.scan_service` — that module
resolves ``cl100k_base`` at import time and a frozen build has no network.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

IS_FROZEN = bool(getattr(sys, "frozen", False))

#: Name of the sample project seeded into ``projects/`` on first frozen run.
SAMPLE_PROJECT_NAME = "示例项目"

#: Directories created inside the writable root.
DATA_DIRS = ("projects", "logs")


def _dev_root() -> Path:
    """Repository root, as seen from ``server/runtime.py``."""
    return Path(__file__).resolve().parent.parent


def writable_root() -> Path:
    """Directory the process may write user data into."""
    override = os.environ.get("NEXTFRAME_HOME")
    if override:
        return Path(override).expanduser().resolve()
    if IS_FROZEN:
        return Path(sys.executable).resolve().parent
    return _dev_root()


def resource_root() -> Path:
    """Directory holding read-only bundled assets."""
    if IS_FROZEN:
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    return _dev_root()


def frontend_dist() -> Path:
    """Prebuilt frontend bundle, if one was shipped."""
    return resource_root() / "frontend" / "dist"


def env_file() -> Path:
    return writable_root() / ".env"


def env_example_file() -> Path:
    """``.env.example`` — prefer the bundled copy, fall back to a sibling one."""
    bundled = resource_root() / ".env.example"
    if bundled.exists():
        return bundled
    return writable_root() / ".env.example"


def projects_dir() -> Path:
    return writable_root() / "projects"


def log_file() -> Path:
    return writable_root() / "logs" / "nextframe.log"


def tiktoken_cache_dir() -> Path:
    """Where tiktoken should look for its ``.tiktoken`` vocabulary files.

    A frozen bundle ships a warmed cache so the very first import works
    offline; a dev checkout reuses tiktoken's own temp cache.
    """
    override = os.environ.get("TIKTOKEN_CACHE_DIR")
    if override:
        return Path(override)
    bundled = resource_root() / "tiktoken_cache"
    if bundled.is_dir() and any(bundled.iterdir()):
        return bundled
    return Path(tempfile.gettempdir()) / "data-gym-cache"


# Pin the cache before services.scan_service imports tiktoken.
os.environ["TIKTOKEN_CACHE_DIR"] = str(tiktoken_cache_dir())


def _seed_sample_project() -> None:
    """Copy the bundled sample project into ``projects/`` on first run.

    Only runs when the projects directory is absent, so deleting the sample
    afterwards actually deletes it instead of resurrecting it next launch.
    """
    source = resource_root() / "sample_project"
    if not source.is_dir():
        return
    target = projects_dir() / SAMPLE_PROJECT_NAME
    try:
        shutil.copytree(source, target)
    except OSError:
        pass  # read-only or already there — the app still works without it


def ensure_writable_layout() -> None:
    """Create the writable layout, seeding a sample project on first run."""
    root = writable_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError:
        return

    first_run = not projects_dir().exists()

    for name in DATA_DIRS:
        try:
            (root / name).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

    if first_run:
        _seed_sample_project()


def setup_file_logging() -> Path | None:
    """Mirror stdout/stderr into ``logs/nextframe.log`` for windowed builds.

    A ``console=False`` PyInstaller build has ``sys.stdout is None``, so every
    ``print`` and traceback would be discarded. Redirecting them to a file
    keeps the app debuggable without showing a console window.

    Returns the log path, or ``None`` when nothing was redirected.
    """
    if not IS_FROZEN:
        return None

    path = log_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stream = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        return None

    sys.stdout = stream
    sys.stderr = stream
    return path


def attach_console() -> bool:
    """Give a windowed build a real console window (``--console``).

    A ``console=False`` build has no console and therefore no window to close,
    which leaves Task Manager as the only way out for anyone who does not notice
    the in-app ⏻ button. Launching with ``--console`` attaches to the console of
    the shell that started us (so a .bat wrapper reuses its own window) and falls
    back to allocating a fresh one when started straight from Explorer.

    Closing that window terminates the process, as users expect.

    Returns True when a console is available.
    """
    if sys.platform != "win32":
        return False

    import ctypes

    kernel32 = ctypes.windll.kernel32
    ATTACH_PARENT_PROCESS = -1

    # AttachConsole fails when there is no parent console, which is the
    # double-click-from-Explorer case.
    if not kernel32.AttachConsole(ATTACH_PARENT_PROCESS):
        if not kernel32.AllocConsole():
            return False

    try:
        # Rebind the std streams onto the console device. A GUI-subsystem
        # process starts with them set to None even after attaching.
        sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
        sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
    except OSError:
        return False

    # A distinctive title beats the default "C:\WINDOWS\system32\cmd.exe" in the
    # taskbar, and makes the window identifiable.
    try:
        kernel32.SetConsoleTitleW.argtypes = [ctypes.c_wchar_p]
        kernel32.SetConsoleTitleW("下一帧 · NextFrame")
    except Exception:  # noqa: BLE001 — cosmetic only
        pass

    return True


def console_mode_requested(argv: list[str] | None = None) -> bool:
    """True when the process was started with ``--console``."""
    args = sys.argv[1:] if argv is None else argv
    return any(a in ("--console", "-c") for a in args)
