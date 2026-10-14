"""Tests for the 站内让位 yield heuristic.

When the user presses the hotkey while NextFrame's own web UI is focused,
the in-app handler fires a hint request of its own and the global hook must
stand aside — otherwise one F2 opens two prediction cards.
"""

import time

import pytest

import attach.worker as worker


@pytest.fixture(autouse=True)
def _fresh_state():
    """Each test starts with no web trigger recorded and no window title."""
    with worker._state.lock:
        worker._state.last_web_trigger = 0.0
    yield
    with worker._state.lock:
        worker._state.last_web_trigger = 0.0


def _note(monkeypatch: pytest.MonkeyPatch, seconds_ago: float = 0.0) -> None:
    worker.note_web_trigger()
    with worker._state.lock:
        worker._state.last_web_trigger -= seconds_ago


class TestWebTriggerWindow:
    def test_recent_trigger_yields(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _note(monkeypatch, seconds_ago=0.5)
        monkeypatch.setattr(worker, "_foreground_title", lambda: "")

        assert worker.should_yield() is True

    def test_old_trigger_does_not_yield(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _note(monkeypatch, seconds_ago=worker.WEB_TRIGGER_WINDOW + 0.5)
        monkeypatch.setattr(worker, "_foreground_title", lambda: "")

        assert worker.should_yield() is False

    def test_no_trigger_at_all(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "_foreground_title", lambda: "")

        assert worker.should_yield() is False


class TestForegroundTitle:
    def test_nextframe_tab_title_yields(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "_foreground_title", lambda: "下一帧 · NextFrame")

        assert worker.should_yield() is True

    def test_plain_editor_title_does_not_yield(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "_foreground_title", lambda: "第01章 - 记事本")

        assert worker.should_yield() is False

    def test_marker_matching_is_case_insensitive(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker, "_foreground_title", lambda: "NEXTFRAME")

        assert worker.should_yield() is True

    def test_old_frontend_tab_title_yields(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Tabs opened before the page was renamed still show "frontend" —
        they are NextFrame too and must not double-trigger."""
        monkeypatch.setattr(
            worker, "_foreground_title", lambda: "frontend - Google Chrome"
        )

        assert worker.should_yield() is True


class TestNoteWebTrigger:
    def test_note_sets_monotonic_timestamp(self) -> None:
        before = time.monotonic()
        worker.note_web_trigger()

        with worker._state.lock:
            stamp = worker._state.last_web_trigger
        assert before <= stamp <= time.monotonic()


class TestForegroundTitlePlatform:
    def test_empty_off_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(worker.sys, "platform", "linux")

        assert worker._foreground_title() == ""
