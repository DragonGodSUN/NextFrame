"""Capture the foreground selection through a clipboard round-trip.

The one way that works in every editor — Word, Notepad, Typora, a browser
form, anything — is to ask the application to copy: park a sentinel value on
the clipboard, simulate Ctrl+C, and read back whatever replaced it. The
original clipboard text is restored afterwards.

Only text is captured and only text is restored; clipboard images or file
lists are lost for the duration of the round-trip.
"""

import time


class CaptureBackend:
    """The three platform operations capture_selection needs.

    Tests substitute a fake; production builds one over pyperclip + keyboard.
    """

    def read(self) -> str:  # pragma: no cover - real backend exercised manually
        raise NotImplementedError

    def write(self, text: str) -> None:  # pragma: no cover
        raise NotImplementedError

    def send_copy(self) -> None:  # pragma: no cover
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


def capture_selection(
    copy_delay: float = 0.25,
    backend: CaptureBackend | None = None,
) -> str | None:
    """Return the selected text in the foreground app, or None.

    None means either the round-trip failed (clipboard inaccessible) or the
    app had nothing selected — the sentinel never got replaced. Callers show
    the same brief notice for both.
    """
    backend = backend or PyperclipBackend()

    original = ""
    try:
        original = backend.read()
    except Exception:  # noqa: BLE001 — unreadable clipboard must not kill the run
        original = ""

    try:
        # Empty sentinel: only a genuine copy from the app can fill it, so
        # whatever we read back afterwards is the live selection.
        backend.write("")
        backend.send_copy()
        time.sleep(copy_delay)
        selected = backend.read()
    except Exception:  # noqa: BLE001
        selected = ""
    finally:
        try:
            backend.write(original)
        except Exception:  # noqa: BLE001 — restoring is best-effort
            pass

    if selected and selected.strip():
        return selected
    return None
