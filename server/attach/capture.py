"""Capture the foreground selection through a clipboard round-trip.

The one way that works in every editor — Word, Notepad, Typora, a browser
form, anything — is to ask the application to copy: park a sentinel value on
the clipboard, simulate Ctrl+C, and read back whatever replaced it. The
original clipboard text is restored afterwards (retried briefly in case
another app holds the clipboard open for a moment right after the copy).

Only text is captured and only text is restored; clipboard images or file
lists are lost for the duration of the round-trip.
"""

import sys
import time


# ── Windows extended-key injection ──────────────────────────────────────────
# The `keyboard` library injects extended keys (Home/End/arrows) WITHOUT the
# KEYEVENTF_EXTENDEDKEY flag, so Shift+Home arrives as a bare caret move —
# no selection ever forms and the cursor-mode capture comes back empty
# (reproduced and verified: shift+letter works, shift+extended never does).
# keybd_event with wVk + scan code + the extended flag is what actually
# produces the selection.
_KEYEVENTF_EXTENDEDKEY = 0x0001
_KEYEVENTF_KEYUP = 0x0002
_VK_SHIFT, _VK_CONTROL = 0x10, 0x11
_VK_HOME, _VK_RIGHT, _VK_LEFT = 0x24, 0x27, 0x25
_SCAN_HOME, _SCAN_RIGHT, _SCAN_LEFT = 0x47, 0x4D, 0x4B
_SCAN_SHIFT, _SCAN_CONTROL = 0x2A, 0x1D
_EXT_KEY_NAMES = {_VK_HOME: "home", _VK_RIGHT: "right", _VK_LEFT: "left"}


def _extended_combo(vk: int, scan: int, *, ctrl: bool = False, shift: bool = False) -> None:
    """Hold (Ctrl+)(Shift)+<extended key>, with the extended flag set."""
    if sys.platform != "win32":
        import keyboard

        combo = ("ctrl+" if ctrl else "") + ("shift+" if shift else "") + _EXT_KEY_NAMES[vk]
        keyboard.send(combo)
        return
    import ctypes
    import time as _time

    user32 = ctypes.windll.user32

    def _key(vk_: int, scan_: int, flags_: int = 0) -> None:
        user32.keybd_event(vk_, scan_, flags_, 0)

    if ctrl:
        _key(_VK_CONTROL, _SCAN_CONTROL)
    if shift:
        _key(_VK_SHIFT, _SCAN_SHIFT)
    _time.sleep(0.03)
    _key(vk, scan, _KEYEVENTF_EXTENDEDKEY)
    _time.sleep(0.03)
    _key(vk, scan, _KEYEVENTF_EXTENDEDKEY | _KEYEVENTF_KEYUP)
    _time.sleep(0.03)
    if shift:
        _key(_VK_SHIFT, _SCAN_SHIFT, _KEYEVENTF_KEYUP)
    if ctrl:
        _key(_VK_CONTROL, _SCAN_CONTROL, _KEYEVENTF_KEYUP)
    _time.sleep(0.05)


class CaptureBackend:
    """The platform operations capture_selection needs.

    Tests substitute a fake; production builds one over pyperclip + keyboard.
    """

    def read(self) -> str:  # pragma: no cover - real backend exercised manually
        raise NotImplementedError

    def write(self, text: str) -> None:  # pragma: no cover
        raise NotImplementedError

    def send_copy(self) -> None:  # pragma: no cover
        raise NotImplementedError

    def send_select_all(self) -> None:  # pragma: no cover
        raise NotImplementedError

    def send_select_to_cursor(self) -> None:  # pragma: no cover
        raise NotImplementedError

    def send_collapse_selection(self) -> None:  # pragma: no cover
        raise NotImplementedError

    def send_collapse_left(self) -> None:  # pragma: no cover
        raise NotImplementedError


class PyperclipBackend(CaptureBackend):
    """Real backend. Imports stay lazy so `import attach` never pulls them."""

    def read(self) -> str:
        import pyperclip

        return pyperclip.paste() or ""

    def write(self, text: str) -> None:
        import pyperclip

        pyperclip.copy(text)

    def send_copy(self) -> None:
        import keyboard

        keyboard.send("ctrl+c")

    def send_select_all(self) -> None:
        import keyboard

        keyboard.send("ctrl+a")

    def send_select_to_cursor(self) -> None:
        # Ctrl+Shift+Home: select from the caret to the document start.
        # Must inject the extended flag — see _extended_combo above.
        _extended_combo(_VK_HOME, _SCAN_HOME, ctrl=True, shift=True)

    def send_collapse_selection(self) -> None:
        # Right arrow collapses an active selection to its right end:
        #   cursor mode   → the original caret position (the selection ran
        #                   from the caret to the document start, so its
        #                   right end IS the caret);
        #   document mode → the end of the text (where the author continues).
        # Without a selection it nudges the caret one char right — the
        # capture flow undoes that with send_collapse_left when its
        # collapse-diff check concludes there was no real selection.
        _extended_combo(_VK_RIGHT, _SCAN_RIGHT)

    def send_collapse_left(self) -> None:
        _extended_combo(_VK_LEFT, _SCAN_LEFT)


# Capture modes. "selection" grabs the live selection; "document" grabs the
# whole text; "cursor" grabs everything before the caret — the exact point
# the prediction should continue from.
CAPTURE_MODES = ("selection", "document", "cursor")


# Restoring the user's clipboard can fail transiently: right after our copy,
# another app may still hold the clipboard open and pyperclip raises
# (PyperclipWindowsException). A few short retries put the original text back
# instead of silently leaving our sentinel or the captured text behind.
RESTORE_ATTEMPTS = 3
RESTORE_RETRY_DELAY = 0.05


def _restore_clipboard(backend: CaptureBackend, original: str) -> None:
    """Best-effort restore of the original clipboard, with a bounded retry.

    Never raises: a clipboard that stays locked must not fail the run.
    """
    for attempt in range(RESTORE_ATTEMPTS):
        try:
            backend.write(original)
            return
        except Exception:  # noqa: BLE001 — restoring is best-effort
            if attempt + 1 < RESTORE_ATTEMPTS:
                time.sleep(RESTORE_RETRY_DELAY)


def capture_selection(
    copy_delay: float = 0.25,
    backend: CaptureBackend | None = None,
    mode: str = "selection",
) -> str | None:
    """Return the text to use as context, or None.

    None means either the round-trip failed (clipboard inaccessible) or the
    app had nothing to capture — the sentinel never got replaced. Callers
    show the same brief notice for both.

    Every non-empty result goes through a **collapse-diff check**: collapse
    the (possible) selection and copy again. A real selection disappears on
    collapse so the two copies differ; position-independent junk does not.
    The junk case is real: Obsidian puts the note NAME (「未命名 1」) on the
    clipboard for a Ctrl+C with no selection, which would otherwise be
    captured as if it were context.

    Whenever a select-combo (Ctrl+A / Ctrl+Shift+Home) was sent and the
    capture then failed, or the collapse-diff itself cannot run, the selection
    is still folded so the user's next keystroke can never replace a swath of
    text.
    """
    backend = backend or PyperclipBackend()

    original = ""
    try:
        original = backend.read()
    except Exception:  # noqa: BLE001 — unreadable clipboard must not kill the run
        original = ""

    select_combo_sent = False
    selected = ""
    try:
        # Empty sentinel: only a genuine copy from the app can fill it, so
        # whatever we read back afterwards is the live selection/document.
        backend.write("")
        if mode == "document":
            backend.send_select_all()
            select_combo_sent = True
        elif mode == "cursor":
            backend.send_select_to_cursor()
            select_combo_sent = True
        if select_combo_sent:
            # Give the editor a beat to finish the selection before the copy
            # lands, or fast keystrokes can overtake it.
            time.sleep(0.08)
        backend.send_copy()
        time.sleep(copy_delay)
        selected = backend.read()
        if not selected:
            # Slow editors (huge documents, IME lag) may still be mid-copy —
            # grant one extra window before declaring failure.
            time.sleep(max(copy_delay, 0.3))
            selected = backend.read()
    except Exception:  # noqa: BLE001
        selected = ""
    finally:
        _restore_clipboard(backend, original)
        # Failure paths skip the collapse-diff below — fold the combo's
        # selection here so a stray keystroke cannot wipe text.
        if select_combo_sent and not selected.strip():
            try:
                backend.send_collapse_selection()
            except Exception:  # noqa: BLE001
                pass

    if not (selected and selected.strip()):
        return None

    # ── Collapse-diff: a real selection, or position-independent junk? ──
    # Chromium-based editors (Obsidian) apply the collapse keystroke
    # asynchronously, so the diff runs up to two rounds with a full wait:
    # a real selection disappears on the first collapse, while junk (the
    # note name) repeats forever. Each fruitless round nudges the caret —
    # undone immediately with the Left key.
    again: str | None = ""
    junk = False
    collapsed = False
    try:
        for _ in range(2):
            backend.write("")
            backend.send_collapse_selection()
            collapsed = True
            time.sleep(max(copy_delay, 0.3))
            backend.send_copy()
            time.sleep(min(copy_delay, 0.2))
            again = backend.read()
            if again != selected:
                break
            try:
                backend.send_collapse_left()
            except Exception:  # noqa: BLE001
                pass
        junk = again == selected
    except Exception:  # noqa: BLE001 — verification is best-effort
        junk = False
        if not collapsed:
            # The loop aborted before the fold went out (the sentinel write or
            # the collapse itself failed): the selection may still be live, so
            # fold it now — otherwise the next keystroke replaces it.
            try:
                backend.send_collapse_selection()
            except Exception:  # noqa: BLE001
                pass
    finally:
        _restore_clipboard(backend, original)

    if junk:
        return None

    return selected


def _plain_copy(copy_delay: float, backend: CaptureBackend) -> str | None:
    """One sentinel + plain Ctrl+C round-trip — nothing else.

    Unlike capture_selection this sends no select combo and no collapse
    keystrokes: the foreground selection and the caret must survive
    untouched, because the cursor-mode flow still needs both for the
    Ctrl+Shift+Home capture that follows. Returns None when nothing was
    copied (or only whitespace).
    """
    original = ""
    try:
        original = backend.read()
    except Exception:  # noqa: BLE001 — unreadable clipboard must not kill the run
        original = ""
    found = ""
    try:
        backend.write("")
        backend.send_copy()
        time.sleep(copy_delay)
        found = backend.read()
        if not found:
            # Slow editors may still be mid-copy — same retry window as
            # capture_selection before declaring "nothing was copied".
            time.sleep(max(copy_delay, 0.3))
            found = backend.read()
    except Exception:  # noqa: BLE001
        found = ""
    finally:
        _restore_clipboard(backend, original)
    return found if found.strip() else None


def _capture_cursor_mode(copy_delay: float, backend: CaptureBackend) -> tuple[str | None, str]:
    """Cursor mode (光标前): the prefix wins, a real 划线 still wins over it.

    Obsidian and VS Code put the whole CURRENT LINE on the clipboard for a
    Ctrl+C with no selection, and the collapse-diff cannot unmask that junk
    when the caret sits at end-of-line: the nudge crosses into the next
    line, so the two copies differ and the line is mistaken for a real
    selection ( Reported as: 续写只对上当前段落 ). So both signals are
    taken while the caret is still where the author left it —

      probe  = plain Ctrl+C copy (no keystroke moves anything);
      prefix = Ctrl+Shift+Home copy — everything before the caret; a live
               selection is *extended* by the combo, so its right end still
               bounds the prefix and the fold lands back on the caret;

    and the probe is only believed when it is NOT the line at the caret:
    the line up to the caret is the prefix's text after its last newline,
    and a full-line copy starts with exactly that (mid-line caret: proper
    prefix of the probe; caret at EOL: equal). Misfires — a real selection
    that happens to start at that line's start — end at the same caret, so
    returning the prefix keeps the continuation point identical.
    """
    probe = _plain_copy(copy_delay=copy_delay, backend=backend)
    prefix = capture_selection(copy_delay=copy_delay, backend=backend, mode="cursor")
    if probe is None:
        # Nothing on a plain copy: no selection (or a non-copying app) —
        # the prefix is the context.
        return prefix, "cursor"
    if prefix is None:
        # Could not take the prefix (caret at the document start, clipboard
        # trouble): keep the old behaviour and trust the probe. Position-
        # independent junk (the Obsidian note name) is masked downstream by
        # the window-title check in worker._pipeline.
        return probe, "selection"
    tail = prefix.rpartition("\n")[2]
    if probe.startswith(tail):
        # The plain copy is just the line at the caret — Obsidian / VS Code
        # line-copy junk. The full prefix is the context.
        return prefix, "cursor"
    return probe, "selection"


def capture_for_mode(
    copy_delay: float = 0.25,
    backend: CaptureBackend | None = None,
    mode: str = "selection",
) -> tuple[str | None, str]:
    """Capture context for a configured attach mode; returns (text, mode).

    Selection always wins when one exists — a mouse 划线 is the user's
    strongest signal of intent, so "cursor" probes with a plain copy first
    and only keeps the caret-to-doc-start prefix when the probe is empty or
    exposed as line-copy junk. Consequences worth knowing:

      - "selection" keeps the old behaviour (plain copy + collapse-diff).
      - "document" ignores selections entirely (explicit full-doc intent).
      - in editors whose Ctrl+C copies the current line when nothing is
        selected (Obsidian, VS Code), cursor mode sees through that junk
        and still delivers the full document prefix — see
        _capture_cursor_mode.
    """
    backend = backend or PyperclipBackend()

    if mode == "document":
        text = capture_selection(copy_delay=copy_delay, backend=backend, mode="document")
        return text, "document"

    if mode == "cursor":
        return _capture_cursor_mode(copy_delay, backend)

    text = capture_selection(copy_delay=copy_delay, backend=backend, mode="selection")
    if text is not None:
        return text, "selection"

    return None, mode
