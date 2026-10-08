"""Tests for the system router — the native folder picker.

The picker exists because a browser cannot supply an absolute path: a
`webkitdirectory` file input is an upload control (its button reads 「上传」)
and only reveals the folder's name. These tests pin the contract the UI relies
on: `ok` / `cancelled` / `busy` / `unsupported`, plus the fact that a blocked
dialog never stalls the caller.
"""

import os
import subprocess
from pathlib import Path

import pytest

from routers import system_router
from routers.system_router import PickFolderRequest, pick_folder


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pretend we are on Windows so the picker path is exercised."""
    monkeypatch.setattr(system_router.platform, "system", lambda: "Windows")
    # A leftover lock from another test would turn every call into "busy".
    monkeypatch.setattr(system_router, "_picker_lock", __import__("threading").Lock())


def _fake_powershell(monkeypatch: pytest.MonkeyPatch, chosen: str | None) -> dict:
    """Stand in for powershell.exe, recording how it was invoked.

    ``chosen`` is what the dialog "returned": the path is written to the output
    file exactly as the real script does, or the file is left absent to mean
    the user cancelled.
    """
    seen: dict = {}

    def fake_run(cmd, env=None, **kwargs):
        seen["cmd"] = cmd
        seen["env"] = env or {}
        seen["kwargs"] = kwargs
        if chosen is not None:
            Path(env["NEXTFRAME_PICK_OUT"]).write_text(chosen, encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(system_router.subprocess, "run", fake_run)
    return seen


class TestPickFolderUnsupported:
    async def test_non_windows_reports_unsupported(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # The UI falls back to a manual path box on this signal, so it must be
        # reported rather than raising.
        monkeypatch.setattr(system_router.platform, "system", lambda: "Linux")
        result = await pick_folder(PickFolderRequest())
        assert result == {"status": "unsupported", "path": None}

    async def test_missing_powershell_reports_unsupported(
        self, windows: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*args, **kwargs):
            raise FileNotFoundError("powershell.exe")

        monkeypatch.setattr(system_router.subprocess, "run", boom)
        result = await pick_folder(PickFolderRequest())
        assert result["status"] == "unsupported"


class TestPickFolderWindows:
    async def test_returns_the_chosen_directory(
        self, windows: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        chosen = tmp_path / "我的小说"
        chosen.mkdir()
        _fake_powershell(monkeypatch, str(chosen))

        result = await pick_folder(PickFolderRequest())

        assert result == {"status": "ok", "path": str(chosen)}

    async def test_non_ascii_path_round_trips(
        self, windows: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Chinese folder names are the normal case for this app."""
        chosen = tmp_path / "奇异魔匣·卷一"
        chosen.mkdir()
        _fake_powershell(monkeypatch, str(chosen))

        result = await pick_folder(PickFolderRequest())

        assert result["path"] == str(chosen)
        assert "奇异魔匣" in result["path"]

    async def test_cancel_returns_cancelled(
        self, windows: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_powershell(monkeypatch, None)
        result = await pick_folder(PickFolderRequest())
        assert result == {"status": "cancelled", "path": None}

    async def test_blank_output_returns_cancelled(
        self, windows: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_powershell(monkeypatch, "   \n")
        result = await pick_folder(PickFolderRequest())
        assert result == {"status": "cancelled", "path": None}

    async def test_vanished_directory_returns_cancelled(
        self, windows: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Guard against a path that was deleted between dialog and response."""
        _fake_powershell(monkeypatch, str(tmp_path / "gone"))
        result = await pick_folder(PickFolderRequest())
        assert result["status"] == "cancelled"

    async def test_timeout_returns_cancelled(
        self, windows: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*args, **kwargs):
            raise subprocess.TimeoutExpired("powershell.exe", system_router.PICK_TIMEOUT_SECONDS)

        monkeypatch.setattr(system_router.subprocess, "run", boom)
        result = await pick_folder(PickFolderRequest())
        assert result == {"status": "cancelled", "path": None}


class TestPickFolderInvocation:
    async def test_uses_sta_and_no_console(
        self, windows: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """WinForms needs an STA thread; a console window must not flash."""
        chosen = tmp_path / "p"
        chosen.mkdir()
        seen = _fake_powershell(monkeypatch, str(chosen))

        await pick_folder(PickFolderRequest())

        assert "-STA" in seen["cmd"]
        assert seen["cmd"][0].lower().endswith("powershell.exe")
        assert seen["kwargs"]["creationflags"] == getattr(subprocess, "CREATE_NO_WINDOW", 0)

    async def test_passes_title_and_initial_dir_through_env(
        self, windows: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Titles are Chinese and may contain quotes — env vars avoid quoting."""
        chosen = tmp_path / "p"
        chosen.mkdir()
        seen = _fake_powershell(monkeypatch, str(chosen))

        await pick_folder(PickFolderRequest(title='带"引号"的标题', initial_dir=str(tmp_path)))

        assert seen["env"]["NEXTFRAME_PICK_TITLE"] == '带"引号"的标题'
        assert seen["env"]["NEXTFRAME_PICK_INITIAL"] == str(tmp_path)
        # The title must not be interpolated into the script text itself.
        assert '带"引号"的标题' not in seen["cmd"][-1]

    async def test_default_title_used_when_absent(
        self, windows: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        chosen = tmp_path / "p"
        chosen.mkdir()
        seen = _fake_powershell(monkeypatch, str(chosen))

        await pick_folder(PickFolderRequest())

        assert seen["env"]["NEXTFRAME_PICK_TITLE"] == system_router.DEFAULT_PICK_TITLE


class TestPowershellResolution:
    def test_prefers_the_absolute_standard_location(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A packaged app has no login-shell PATH, so don't rely on lookup."""
        expected = system_router._WINDOWS_POWERSHELL
        monkeypatch.setattr(Path, "is_file", lambda self: self == expected)
        assert system_router._powershell_path() == str(expected)

    def test_falls_back_to_path_lookup(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(Path, "is_file", lambda self: False)
        assert system_router._powershell_path() == "powershell.exe"

    def test_standard_location_is_under_systemroot(self) -> None:
        root = os.environ.get("SystemRoot", r"C:\Windows")
        assert str(system_router._WINDOWS_POWERSHELL).startswith(root)
        assert str(system_router._WINDOWS_POWERSHELL).endswith("powershell.exe")


class TestPickFolderConcurrency:
    async def test_second_call_reports_busy(
        self, windows: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A double-click must not stack two modal dialogs."""
        _fake_powershell(monkeypatch, None)
        # Hold the lock as an in-flight dialog would.
        assert system_router._picker_lock.acquire(blocking=False)
        try:
            result = await pick_folder(PickFolderRequest())
        finally:
            system_router._picker_lock.release()

        assert result == {"status": "busy", "path": None}

    async def test_lock_released_after_success(
        self, windows: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        chosen = tmp_path / "p"
        chosen.mkdir()
        _fake_powershell(monkeypatch, str(chosen))

        await pick_folder(PickFolderRequest())

        # A leaked lock would make every later pick report "busy".
        assert system_router._picker_lock.acquire(blocking=False)
        system_router._picker_lock.release()

    async def test_lock_released_after_cancel(
        self, windows: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _fake_powershell(monkeypatch, None)

        await pick_folder(PickFolderRequest())

        assert system_router._picker_lock.acquire(blocking=False)
        system_router._picker_lock.release()

    async def test_lock_released_after_timeout(
        self, windows: None, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def boom(*args, **kwargs):
            raise subprocess.TimeoutExpired("powershell.exe", 1)

        monkeypatch.setattr(system_router.subprocess, "run", boom)

        await pick_folder(PickFolderRequest())

        assert system_router._picker_lock.acquire(blocking=False)
        system_router._picker_lock.release()
