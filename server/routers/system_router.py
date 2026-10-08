"""System-level operations — reveal a folder, and pick one natively.

Why the picker lives in the backend
-----------------------------------
A browser cannot choose a local folder for this app. An
``<input type="file" webkitdirectory>`` is a file-*upload* control, so the
browser labels its confirm button 「上传」 — wrong wording for "open a project"
— and, more importantly, it never exposes the absolute path the backend needs
in order to read and write chapters. Only a process running on the user's own
machine can open a real folder dialog and return a real path.

The dialog blocks while the user browses, so the endpoint hands the wait to a
worker thread; otherwise it would stall the event loop and freeze the whole API.
"""

import asyncio
import os
import platform
import subprocess
import tempfile
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/system", tags=["system"])

#: How long a dialog may stay open before we treat it as abandoned.
PICK_TIMEOUT_SECONDS = 180

#: One dialog at a time — a double-click would otherwise stack two modals.
_picker_lock = threading.Lock()

DEFAULT_PICK_TITLE = "选择 NextFrame 项目文件夹"

#: Where Windows keeps powershell.exe. Resolving it absolutely matters for a
#: packaged build: the app does not inherit a login shell's PATH, and some
#: locked-down machines trim it, so a bare "powershell.exe" lookup can fail even
#: though the interpreter is present.
_WINDOWS_POWERSHELL = (
    Path(os.environ.get("SystemRoot", r"C:\Windows"))
    / "System32"
    / "WindowsPowerShell"
    / "v1.0"
    / "powershell.exe"
)


def _powershell_path() -> str:
    """Absolute path to powershell.exe, falling back to a PATH lookup."""
    if _WINDOWS_POWERSHELL.is_file():
        return str(_WINDOWS_POWERSHELL)
    return "powershell.exe"


class OpenFolderRequest(BaseModel):
    path: str


class PickFolderRequest(BaseModel):
    title: str | None = None
    initial_dir: str | None = None


@router.post("/open-folder")
async def open_folder(req: OpenFolderRequest):
    """Open the containing folder in the system file explorer."""
    p = Path(req.path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Path not found")

    folder = str(p.parent if p.is_file() else p)

    try:
        sys = platform.system()
        if sys == "Windows":
            if p.is_file():
                subprocess.Popen(["explorer", "/select,", str(p)])
            else:
                subprocess.Popen(["explorer", folder])
        elif sys == "Darwin":
            subprocess.Popen(["open", "-R", str(p)] if p.is_file() else ["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
        return {"status": "ok", "folder": folder}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Windows folder chooser. WinForms' FolderBrowserDialog needs an STA thread,
# hence `-STA`. The result is written to a UTF-8 *file* rather than stdout so
# non-ASCII paths survive the console codepage; the arguments arrive through the
# environment, which avoids quoting a Chinese title into the script text.
_WINDOWS_PICK_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms | Out-Null
Add-Type -AssemblyName System.Drawing | Out-Null

$dlg = New-Object System.Windows.Forms.FolderBrowserDialog
$dlg.Description = $env:NEXTFRAME_PICK_TITLE
$dlg.ShowNewFolderButton = $true
$initial = $env:NEXTFRAME_PICK_INITIAL
if ($initial -and (Test-Path -LiteralPath $initial)) { $dlg.SelectedPath = $initial }

# This dialog is created by a background helper process, and Windows will not
# let a background process raise a window above the foreground application — so
# an ownerless picker opens *behind* the browser and looks like nothing
# happened. Give it a 1x1 topmost owner parked off-screen instead: an owned
# window always sits above its owner, and a topmost owner sits above ordinary
# windows such as the browser.
$owner = New-Object System.Windows.Forms.Form
$owner.FormBorderStyle = [System.Windows.Forms.FormBorderStyle]::None
$owner.ShowInTaskbar = $false
$owner.StartPosition = [System.Windows.Forms.FormStartPosition]::Manual
$owner.Location = New-Object System.Drawing.Point(-4000, -4000)
$owner.Size = New-Object System.Drawing.Size(1, 1)
$owner.TopMost = $true
$owner.Show()
[void]$owner.Activate()

$result = $dlg.ShowDialog($owner)
$owner.Close()

if ($result -eq [System.Windows.Forms.DialogResult]::OK) {
    $utf8 = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($env:NEXTFRAME_PICK_OUT, $dlg.SelectedPath, $utf8)
}
"""


def _pick_folder_windows(title: str, initial_dir: str | None) -> str | None:
    """Show the native folder dialog. Returns the chosen path, or None."""
    with tempfile.TemporaryDirectory(prefix="nextframe-pick-") as tmp:
        out = Path(tmp) / "picked.txt"
        env = {
            **os.environ,
            "NEXTFRAME_PICK_TITLE": title,
            "NEXTFRAME_PICK_INITIAL": initial_dir or "",
            "NEXTFRAME_PICK_OUT": str(out),
        }
        subprocess.run(
            [_powershell_path(), "-NoProfile", "-STA", "-Command", _WINDOWS_PICK_SCRIPT],
            env=env,
            capture_output=True,
            timeout=PICK_TIMEOUT_SECONDS,
            # No console flash behind the dialog in a windowed build.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if not out.exists():
            return None
        return out.read_text(encoding="utf-8").strip() or None


@router.post("/pick-folder")
async def pick_folder(req: PickFolderRequest):
    """Open the OS folder chooser and return the absolute path it produced.

    ``status`` is one of:

    * ``ok``          — ``path`` holds the chosen absolute path
    * ``cancelled``   — the user dismissed the dialog, or it timed out
    * ``busy``        — a dialog is already open
    * ``unsupported`` — no native picker here; the UI should fall back to
                        letting the user type a path
    """
    # Only Windows is implemented. Other platforms get a clean "unsupported"
    # rather than a dialog that half-works, and the UI falls back gracefully.
    if platform.system() != "Windows":
        return {"status": "unsupported", "path": None}

    if not _picker_lock.acquire(blocking=False):
        return {"status": "busy", "path": None}

    try:
        picked = await asyncio.to_thread(
            _pick_folder_windows,
            req.title or DEFAULT_PICK_TITLE,
            req.initial_dir,
        )
    except subprocess.TimeoutExpired:
        return {"status": "cancelled", "path": None}
    except OSError:
        # powershell.exe missing or unrunnable — offer manual entry instead.
        return {"status": "unsupported", "path": None}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _picker_lock.release()

    if not picked or not Path(picked).is_dir():
        return {"status": "cancelled", "path": None}

    return {"status": "ok", "path": picked}

