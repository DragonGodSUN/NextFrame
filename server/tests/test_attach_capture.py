"""Tests for the clipboard round-trip capture."""

import pytest

from attach.capture import CaptureBackend, capture_selection


class FakeBackend(CaptureBackend):
    """Scriptable clipboard + copy-sender.

    ``copied`` simulates what the foreground app puts on the clipboard in
    response to the simulated Ctrl+C; an empty string means "nothing was
    selected".
    """

    def __init__(
        self,
        original: str = "old clipboard",
        copied: str = "选中的文字",
        fail_send: bool = False,
        fail_read: bool = False,
        fail_restore: bool = False,
    ) -> None:
        self.original = original
        self.copied = copied
        self.fail_send = fail_send
        self.fail_read = fail_read
        self.fail_restore = fail_restore
        self.clipboard = original
        self.events: list[str] = []

    def read(self) -> str:
        if self.fail_read:
            raise OSError("clipboard locked")
        self.events.append("read")
        return self.clipboard

    def write(self, text: str) -> None:
        if self.fail_restore and self.events.count("read") >= 2:
            # Only the final restore fails — the sentinel write must succeed.
            raise OSError("clipboard locked")
        self.events.append(f"write:{text!r}")
        self.clipboard = text

    def send_copy(self) -> None:
        if self.fail_send:
            raise OSError("simulated keys rejected")
        self.events.append("send")
        self.clipboard = self.copied


def test_selection_is_captured_and_clipboard_restored():
    backend = FakeBackend(original="old clipboard", copied="她推开了那扇门")

    result = capture_selection(backend=backend)

    assert result == "她推开了那扇门"
    # The original clipboard text must come back after the round-trip.
    assert backend.clipboard == "old clipboard"
    assert backend.events[0] == "read"
    assert "write:''" in backend.events  # sentinel parked before the copy
    assert "send" in backend.events


def test_no_selection_returns_none():
    """Nothing selected: the sentinel is never replaced, so the copy reads
    back empty and capture reports None — but the clipboard still gets
    restored."""
    backend = FakeBackend(original="unchanged", copied="")

    result = capture_selection(backend=backend)

    assert result is None
    assert backend.clipboard == "unchanged"


def test_whitespace_only_selection_returns_none():
    backend = FakeBackend(copied="   \n  ")

    assert capture_selection(backend=backend) is None


def test_send_failure_returns_none_and_restores():
    backend = FakeBackend(fail_send=True)

    result = capture_selection(backend=backend)

    assert result is None
    assert backend.clipboard == backend.original


def test_unreadable_clipboard_still_captures():
    """A locked clipboard before the copy must not abort the run: the saved
    original is simply empty."""
    backend = FakeBackend(fail_read=True)

    # With every read failing, the copy result is unreadable too → None,
    # but the round-trip swallows the OSError instead of raising.
    assert capture_selection(backend=backend) is None


def test_failed_restore_does_not_raise():
    backend = FakeBackend(fail_restore=True, copied="text")

    assert capture_selection(backend=backend) == "text"


def test_default_backend_is_pyperclip():
    from attach.capture import PyperclipBackend

    backend = PyperclipBackend()
    assert isinstance(backend, CaptureBackend)


@pytest.mark.parametrize("delay", [0.05, 0.25])
def test_copy_delay_is_honoured(delay: float):
    """The sleep between the simulated copy and the read is what slow apps
    need; a tiny smoke check that the parameter flows through."""
    import time

    backend = FakeBackend()
    start = time.monotonic()
    capture_selection(copy_delay=delay, backend=backend)
    assert time.monotonic() - start >= delay * 0.9
