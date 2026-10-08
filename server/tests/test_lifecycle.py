"""Tests for the shutdown/quit endpoints and the --console helper.

Both endpoints end the process, so the exit itself is stubbed: `_schedule_exit`
is replaced wholesale. Letting a real thread reach `os._exit` would take the
test runner down with it.
"""

import pytest

import main
from main import _schedule_exit, quit_server, shutdown
from routers.system_router import PickFolderRequest  # noqa: F401  (keeps import graph honest)

import runtime


@pytest.fixture
def exits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Capture scheduled exits instead of performing them."""
    calls: list[float] = []
    monkeypatch.setattr(main, "_schedule_exit", lambda delay=0.6: calls.append(delay))
    return calls


class TestQuitEndpoint:
    async def test_reports_quitting_and_schedules_exit(self, exits: list[float]) -> None:
        result = await quit_server()
        assert result == {"status": "quitting"}
        assert exits == [0.6]

    async def test_delay_lets_the_response_flush(self, exits: list[float]) -> None:
        """Exiting immediately would cut the HTTP response off mid-flight."""
        await quit_server()
        assert exits[0] > 0

    async def test_is_distinct_from_shutdown(
        self, exits: list[float], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """shutdown restarts; quit must not relaunch anything."""
        relaunched: list[int] = []
        monkeypatch.setattr(main.runtime, "IS_FROZEN", True)
        monkeypatch.setattr(
            main.subprocess if hasattr(main, "subprocess") else __import__("subprocess"),
            "Popen",
            lambda *a, **k: relaunched.append(1),
        )
        result = await quit_server()
        assert result["status"] == "quitting"
        assert relaunched == []


class TestShutdownEndpoint:
    async def test_schedules_a_slower_exit_than_quit(self, exits: list[float]) -> None:
        """shutdown waits a little longer so the replacement can bind the port."""
        await shutdown()
        assert exits == [0.8]


class TestScheduleExit:
    def test_thread_is_daemon_so_it_never_blocks_shutdown(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        created: list[dict] = []

        class FakeThread:
            def __init__(self, **kwargs):
                created.append(kwargs)

            def start(self):
                created[-1]["started"] = True

        import threading

        monkeypatch.setattr(threading, "Thread", FakeThread)
        monkeypatch.setattr("os._exit", lambda code: None)

        _schedule_exit(0.1)

        assert created and created[0]["daemon"] is True
        assert created[0]["started"] is True


class TestConsoleMode:
    def test_flag_detected(self) -> None:
        assert runtime.console_mode_requested(["--console"]) is True
        assert runtime.console_mode_requested(["-c"]) is True

    def test_absent_by_default(self) -> None:
        assert runtime.console_mode_requested([]) is False
        assert runtime.console_mode_requested(["--no-browser"]) is False

    def test_ignores_unrelated_arguments(self) -> None:
        assert runtime.console_mode_requested(["-c", "--console", "x"]) is True


class _FakeKernel32:
    """Stand-in for kernel32 whose members tolerate attribute assignment.

    ctypes callers do `fn.argtypes = [...]` on the function object, so the fakes
    are plain functions held as *instance* attributes (a bound method would
    reject the assignment and the call would be skipped by the try/except).
    """

    def __init__(self, calls: list[str], attach_result: int = 1) -> None:
        def attach(pid: int) -> int:
            calls.append("attach")
            return attach_result

        def alloc() -> int:
            calls.append("alloc")
            return 1

        def set_title(text: str) -> int:
            calls.append(f"title:{text}")
            return 1

        self.AttachConsole = attach
        self.AllocConsole = alloc
        self.SetConsoleTitleW = set_title


def _install_fake_kernel32(monkeypatch: pytest.MonkeyPatch, calls: list[str], attach_result: int = 1) -> None:
    import ctypes

    monkeypatch.setattr(runtime.sys, "platform", "win32")
    fake = _FakeKernel32(calls, attach_result)
    monkeypatch.setattr(ctypes, "windll", type("W", (), {"kernel32": fake})())
    monkeypatch.setattr("builtins.open", lambda *a, **k: __import__("io").StringIO())


class TestAttachConsole:
    def test_returns_false_off_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(runtime.sys, "platform", "linux")
        assert runtime.attach_console() is False

    def test_falls_back_to_allocating_when_no_parent_console(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Double-clicking from Explorer gives no parent console to attach to."""
        calls: list[str] = []
        _install_fake_kernel32(monkeypatch, calls, attach_result=0)

        assert runtime.attach_console() is True
        assert calls[:2] == ["attach", "alloc"]

    def test_reuses_the_parent_console_when_launched_from_a_shell(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """控制台启动.bat relies on this: the batch window becomes the console."""
        calls: list[str] = []
        _install_fake_kernel32(monkeypatch, calls, attach_result=1)

        assert runtime.attach_console() is True
        assert "alloc" not in calls  # must not open a second window

    def test_sets_a_recognisable_title(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The default title is the cmd.exe path, which is indistinguishable."""
        calls: list[str] = []
        _install_fake_kernel32(monkeypatch, calls)

        runtime.attach_console()

        titles = [c for c in calls if c.startswith("title:")]
        assert titles and "NextFrame" in titles[0]

    def test_write_failure_is_not_fatal(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """No console device (e.g. redirected) must not take the server down."""
        calls: list[str] = []
        _install_fake_kernel32(monkeypatch, calls)

        def boom(*a, **k):
            raise OSError("no CONOUT$")

        monkeypatch.setattr("builtins.open", boom)
        assert runtime.attach_console() is False
