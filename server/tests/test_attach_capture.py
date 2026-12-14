"""Tests for the clipboard round-trip capture."""

import pytest

from attach.capture import CaptureBackend, capture_for_mode, capture_selection


class FakeBackend(CaptureBackend):
    """Scriptable clipboard + copy-sender.

    ``copied`` simulates what the foreground app puts on the clipboard in
    response to the simulated Ctrl+C; an empty string means "nothing was
    selected". After the selection is collapsed, real apps copy nothing
    (``after_collapse=""``) while Obsidian puts the note NAME there —
    pass ``after_collapse="未命名"`` to simulate that junk.

    ``copied_when_selected`` is what a copy returns once a select combo
    (Ctrl+A / Ctrl+Shift+Home) has formed a selection — the prefix, say —
    while ``copied`` keeps describing the bare probe copy. Line-copy apps
    (Obsidian) use ``copied`` for the line at the caret and
    ``copied_when_selected`` for the doc-start selection.

    ``restore_failures`` simulates a clipboard another app keeps locked for a
    moment: the first N attempts to write the original text back (after a
    copy) raise, then the restore succeeds. ``collapse_failures`` makes the
    first N collapse keystrokes raise.
    """

    def __init__(
        self,
        original: str = "old clipboard",
        copied: str = "选中的文字",
        fail_send: bool = False,
        fail_select_all: bool = False,
        fail_read: bool = False,
        fail_restore: bool = False,
        read_script: list[str] | None = None,
        after_collapse: str = "",
        copied_when_selected: str | None = None,
        restore_failures: int = 0,
        collapse_failures: int = 0,
    ) -> None:
        self.original = original
        self.copied = copied
        self.fail_send = fail_send
        self.fail_select_all = fail_select_all
        self.fail_read = fail_read
        self.fail_restore = fail_restore
        self.read_script = list(read_script) if read_script else None
        self.after_collapse = after_collapse
        self.copied_when_selected = copied_when_selected
        self.restore_failures = restore_failures
        self.collapse_failures = collapse_failures
        self.clipboard = original
        self._copied = False
        self._collapsed = False
        self._selected = False
        self.events: list[str] = []

    def read(self) -> str:
        if self.fail_read:
            raise OSError("clipboard locked")
        self.events.append("read")
        if self.read_script:
            return self.read_script.pop(0)
        return self.clipboard

    def write(self, text: str) -> None:
        # The final restore is the only write allowed to fail in fail_restore
        # mode (the sentinel write must succeed for the round-trip to run).
        # restore_failures fails only the first N restore writes, simulating
        # a clipboard that is briefly held by another app.
        if self._copied:
            if self.fail_restore:
                raise OSError("clipboard locked")
            if text == self.original and self.restore_failures > 0:
                self.restore_failures -= 1
                raise OSError("clipboard locked")
        self.events.append(f"write:{text!r}")
        self.clipboard = text

    def send_copy(self) -> None:
        if self.fail_send:
            raise OSError("simulated keys rejected")
        self.events.append("send")
        self._copied = True
        if self._collapsed:
            self.clipboard = self.after_collapse
        elif self._selected and self.copied_when_selected is not None:
            self.clipboard = self.copied_when_selected
        else:
            self.clipboard = self.copied

    def send_select_all(self) -> None:
        if self.fail_select_all:
            raise OSError("simulated keys rejected")
        self.events.append("select_all")
        self._selected = True

    def send_select_to_cursor(self) -> None:
        if self.fail_select_all:
            raise OSError("simulated keys rejected")
        self.events.append("select_to_cursor")
        self._selected = True

    def send_collapse_selection(self) -> None:
        if self.collapse_failures > 0:
            self.collapse_failures -= 1
            raise OSError("simulated keys rejected")
        self.events.append("collapse")
        self._collapsed = True

    def send_collapse_left(self) -> None:
        self.events.append("collapse_left")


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


def test_transient_restore_failure_is_retried(monkeypatch: pytest.MonkeyPatch):
    """Another app can hold the clipboard briefly right after our copy; the
    restore must retry instead of silently leaving the sentinel behind."""
    import attach.capture as cap

    monkeypatch.setattr(cap, "RESTORE_RETRY_DELAY", 0)
    backend = FakeBackend(
        original="old clipboard", copied="选中的文字", restore_failures=2
    )

    result = capture_selection(backend=backend)

    assert result == "选中的文字"
    assert backend.restore_failures == 0  # both failures were retried away
    assert backend.clipboard == "old clipboard"


def test_plain_copy_restore_is_retried_too(monkeypatch: pytest.MonkeyPatch):
    """Cursor mode's probe copy has its own round-trip; its restore gets the
    same transient-failure retry."""
    import attach.capture as cap

    monkeypatch.setattr(cap, "RESTORE_RETRY_DELAY", 0)
    backend = FakeBackend(original="old clipboard", copied="当前行", restore_failures=2)

    assert cap._plain_copy(copy_delay=0.01, backend=backend) == "当前行"
    assert backend.restore_failures == 0
    assert backend.clipboard == "old clipboard"


def test_slow_editor_gets_a_retry_read():
    """A big document can still be mid-copy when the first read happens —
    the capture must look once more before reporting failure."""
    backend = FakeBackend(read_script=["old clipboard", "", "迟到的复制内容"])

    result = capture_selection(backend=backend)

    assert result == "迟到的复制内容"
    # original + empty + retry + one collapse-diff copy
    assert backend.events.count("read") == 4
    assert backend.clipboard == "old clipboard"  # restored after the round-trip


def test_still_fails_when_retry_is_also_empty():
    backend = FakeBackend(read_script=["old", "", ""])

    assert capture_selection(backend=backend) is None
    assert backend.clipboard == "old"


class TestCollapseDiff:
    """Obsidian puts the note NAME on the clipboard for a no-selection
    Ctrl+C — the collapse-diff must reject that junk."""

    def test_obsidian_note_name_junk_rejected(self):
        backend = FakeBackend(
            original="old", copied="未命名", after_collapse="未命名"
        )

        result = capture_selection(backend=backend)

        assert result is None  # junk — not user content
        assert "collapse" in backend.events
        assert "collapse_left" in backend.events  # caret nudge undone
        assert backend.clipboard == "old"

    def test_real_selection_survives_obsidian_junk(self):
        backend = FakeBackend(
            original="old", copied="真正的选区内容", after_collapse="未命名 1"
        )

        result = capture_selection(backend=backend)

        assert result == "真正的选区内容"
        assert backend.clipboard == "old"

    def test_normal_apps_collapse_to_empty_and_pass(self):
        """Real apps copy nothing after the selection is collapsed — the
        diff sees a change and keeps the captured selection."""
        backend = FakeBackend(copied="选中的文字", after_collapse="")

        result = capture_selection(backend=backend)

        assert result == "选中的文字"


class TestCollapseOnVerificationFailure:
    """The collapse-diff's sentinel write or collapse keystroke can fail while
    the clipboard is still locked. The captured selection must still be
    folded, or the user's next keystroke replaces it."""

    @pytest.fixture(autouse=True)
    def _no_retry_wait(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import attach.capture as cap

        monkeypatch.setattr(cap, "RESTORE_RETRY_DELAY", 0)

    @pytest.mark.parametrize("mode", ["selection", "document", "cursor"])
    def test_selection_still_collapsed_when_the_verification_cannot_run(
        self, mode: str
    ):
        """Ctrl+A / Ctrl+Shift+Home went out and the copy succeeded, but the
        clipboard stays locked into the collapse-diff: the sentinel write
        raises and the fold never runs in the loop."""
        backend = FakeBackend(original="old", copied="选中的文字", fail_restore=True)

        result = capture_selection(backend=backend, mode=mode)

        assert result == "选中的文字"
        assert backend.events.count("collapse") == 1
        assert backend.events[-1] == "collapse"

    def test_failed_collapse_in_the_verification_is_retried(self):
        backend = FakeBackend(
            original="old", copied="整篇文档的内容", collapse_failures=1
        )

        result = capture_selection(backend=backend, mode="document")

        assert result == "整篇文档的内容"
        assert backend.events.count("collapse") == 1


def test_default_backend_is_pyperclip():
    from attach.capture import PyperclipBackend

    backend = PyperclipBackend()
    assert isinstance(backend, CaptureBackend)


class TestCaptureForMode:
    """Selection always wins when one exists; cursor mode captures the
    caret-to-doc-start prefix and only keeps a probe copy that is not
    exposed as line-copy junk (see TestCursorModeJunk)."""

    @pytest.fixture
    def scripted(self, monkeypatch: pytest.MonkeyPatch) -> dict:
        import attach.capture as cap

        state = {"by_mode": {}, "calls": []}

        def fake(copy_delay=0.25, backend=None, mode="selection"):
            state["calls"].append(mode)
            return state["by_mode"].get(mode)

        monkeypatch.setattr(cap, "capture_selection", fake)
        return state

    def test_document_mode_skips_the_selection_probe(self, scripted) -> None:
        scripted["by_mode"] = {"document": "整篇"}

        text, eff = capture_for_mode(mode="document", backend=object())

        assert (text, eff) == ("整篇", "document")
        assert scripted["calls"] == ["document"]

    def test_cursor_mode_uses_the_prefix_when_the_probe_is_empty(self, scripted) -> None:
        scripted["by_mode"] = {"cursor": "光标前文字"}

        text, eff = capture_for_mode(mode="cursor", backend=object())

        # The plain probe is not part of capture_selection — with the probe
        # returning nothing, the prefix capture decides.
        assert (text, eff) == ("光标前文字", "cursor")
        assert scripted["calls"] == ["cursor"]

    def test_cursor_mode_empty_everywhere_reports_cursor(self, scripted) -> None:
        text, eff = capture_for_mode(mode="cursor", backend=object())

        assert text is None
        assert eff == "cursor"
        assert scripted["calls"] == ["cursor"]

    def test_selection_mode_never_falls_back(self, scripted) -> None:
        text, eff = capture_for_mode(mode="selection", backend=object())

        assert text is None
        assert eff == "selection"
        assert scripted["calls"] == ["selection"]

    def test_unknown_mode_behaves_like_selection(self, scripted) -> None:
        text, eff = capture_for_mode(mode="bogus", backend=object())

        assert eff == "bogus"
        assert scripted["calls"] == ["selection"]


class TestCursorModeJunk:
    """Obsidian / VS Code copy the whole CURRENT LINE for a Ctrl+C with no
    selection. The collapse-diff mistakes that junk for a real selection
    whenever the caret sits at end-of-line (the nudge crosses into the next
    line, so the two copies differ) — the reported bug: 续写只对上当前段落.
    Cursor mode must see through it and deliver the full caret-prefix."""

    PARAGRAPH = "她推开了那扇沉重的木门，"
    PREFIX_EOL = "第一章的开头。\n第二章的发展。\n" + PARAGRAPH  # caret at line end
    PREFIX_MID = "第一章的开头。\n第二章的发展。\n她推开了那扇"  # caret mid-line

    def test_eol_line_copy_junk_returns_full_prefix(self):
        backend = FakeBackend(
            original="old",
            copied=self.PARAGRAPH,  # bare probe: the line at the caret
            copied_when_selected=self.PREFIX_EOL,  # Ctrl+Shift+Home: the prefix
            after_collapse="",  # a collapsed real selection copies nothing
        )

        text, eff = capture_for_mode(mode="cursor", backend=backend)

        assert (text, eff) == (self.PREFIX_EOL, "cursor")
        assert "select_to_cursor" in backend.events
        assert backend.clipboard == "old"  # clipboard intact after the dance

    def test_midline_line_copy_junk_returns_full_prefix(self):
        backend = FakeBackend(
            original="old",
            copied=self.PARAGRAPH,
            copied_when_selected=self.PREFIX_MID,
            after_collapse="",
        )

        text, eff = capture_for_mode(mode="cursor", backend=backend)

        assert (text, eff) == (self.PREFIX_MID, "cursor")

    def test_real_selection_still_wins_over_the_prefix(self):
        backend = FakeBackend(
            original="old",
            copied="沉重的门",  # the live 划线
            copied_when_selected=self.PREFIX_EOL,  # prefix ends at its right end
            after_collapse="",
        )

        text, eff = capture_for_mode(mode="cursor", backend=backend)

        assert (text, eff) == ("沉重的门", "selection")
        assert backend.clipboard == "old"

    def test_nothing_copied_delivers_the_prefix(self):
        """Normal apps copy nothing without a selection: straight to the
        prefix, no probe text to doubt."""
        backend = FakeBackend(
            original="old",
            copied="",
            copied_when_selected=self.PREFIX_EOL,
            after_collapse="",
        )

        text, eff = capture_for_mode(mode="cursor", backend=backend)

        assert (text, eff) == (self.PREFIX_EOL, "cursor")

    def test_prefix_unavailable_keeps_the_probe(self):
        """Caret at the document start: the prefix capture comes back junk
        (nothing before the caret, and the line-copy is invariant under the
        collapse) — the probe is still delivered, as before the fix."""
        backend = FakeBackend(
            original="old",
            copied="第一行",
            copied_when_selected="第一行",
            after_collapse="第一行",
        )

        text, eff = capture_for_mode(mode="cursor", backend=backend)

        assert (text, eff) == ("第一行", "selection")
        assert backend.clipboard == "old"


class TestFullDocumentMode:
    def test_selects_all_copies_and_collapses(self):
        backend = FakeBackend(original="old", copied="整篇文档的内容")

        result = capture_selection(backend=backend, mode="document")

        assert result == "整篇文档的内容"
        # Ctrl+A goes out (after the sentinel write, before the copy); the
        # selection is folded by the collapse-diff, clipboard restored after.
        assert backend.events[1] == "write:''"
        assert backend.events[2] == "select_all"
        assert "collapse" in backend.events
        assert backend.clipboard == "old"

    def test_collapses_even_when_capture_fails(self):
        """Ctrl+A went out but the copy failed — collapsing must still happen,
        or the user's next keystroke replaces the entire document."""
        backend = FakeBackend(fail_send=True)

        assert capture_selection(backend=backend, mode="document") is None
        assert "select_all" in backend.events
        assert backend.events[-1] == "collapse"

    def test_selection_mode_never_sends_select_all(self):
        backend = FakeBackend()

        capture_selection(backend=backend)

        assert "select_all" not in backend.events
        assert "select_to_cursor" not in backend.events


class TestCursorMode:
    def test_selects_to_cursor_and_collapses_back(self):
        """Ctrl+Shift+Home selects from the caret to the document start; the
        selection's right end IS the caret, so the fold returns the cursor
        exactly where it was."""
        backend = FakeBackend(original="old", copied="从文首到光标的文字")

        result = capture_selection(backend=backend, mode="cursor")

        assert result == "从文首到光标的文字"
        assert backend.events[2] == "select_to_cursor"
        assert "collapse" in backend.events
        assert backend.clipboard == "old"

    def test_collapses_even_when_capture_fails(self):
        backend = FakeBackend(fail_send=True)

        assert capture_selection(backend=backend, mode="cursor") is None
        assert "select_to_cursor" in backend.events
        assert backend.events[-1] == "collapse"

    def test_unknown_mode_falls_back_to_plain_selection(self):
        backend = FakeBackend()

        result = capture_selection(backend=backend, mode="bogus")

        assert result == "选中的文字"
        assert "select_all" not in backend.events
        assert "select_to_cursor" not in backend.events


@pytest.mark.parametrize("delay", [0.05, 0.25])
def test_copy_delay_is_honoured(delay: float):
    """The sleep between the simulated copy and the read is what slow apps
    need; a tiny smoke check that the parameter flows through."""
    import time

    backend = FakeBackend()
    start = time.monotonic()
    capture_selection(copy_delay=delay, backend=backend)
    assert time.monotonic() - start >= delay * 0.9
