"""Topmost floating prediction card for 挂载运行 (attach).

A borderless always-on-top card, rendered by tkinter in its own thread, that
streams the prediction in. Design constraints:

  - It must never steal keyboard focus from the editor the user is writing
    in, so on Windows the HWND gets ``WS_EX_NOACTIVATE`` — showing or clicking
    the card does not activate it. Esc-to-close therefore cannot come from
    the card's own key bindings (it never has focus); while visible, a
    temporary global Esc hotkey registered through ``keyboard`` closes it.
  - 「主权归作者」: the text is read-only. The Text widgets are disabled and
    selection/copy bindings are broken — the prediction can only be looked
    at, never extracted mechanically.

Communication with the worker thread goes through a ``queue.Queue``; only
the overlay thread itself touches tkinter.
"""

import json
import logging
import queue
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

_SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
_CURSOR_CHAR = "▍"

# How often the overlay thread drains the event queue. The Tk mainloop runs
# in this thread; events from worker/hotkey threads arrive via the queue.
_QUEUE_POLL_MS = 40

# Catppuccin palettes, matching the app's two themes. ``chip_bg`` backs the
# mode badge and the scrollbar, ``divider`` draws the hairline above the
# footer.
THEMES = {
    "dark": {
        "bg": "#181825", "surface": "#1e1e2e", "border": "#313244",
        "chip_bg": "#313244", "divider": "#313244",
        "text": "#cdd6f4", "dim": "#9399b2", "faint": "#6c7086",
        "accent": "#89b4fa", "error": "#f38ba8", "ok": "#a6e3a1",
    },
    "light": {
        "bg": "#e6e9ef", "surface": "#eff1f5", "border": "#bcc0cc",
        "chip_bg": "#ccd0da", "divider": "#bcc0cc",
        "text": "#4c4f69", "dim": "#7c7f93", "faint": "#9ca0b0",
        "accent": "#1e66f5", "error": "#d20f39", "ok": "#40a02b",
    },
}

_MODE_LABELS = {"hint": "💡 续写", "guide": "🧭 建议"}


def _prevent_focus(hwnd: int) -> None:
    """Mark the window WS_EX_NOACTIVATE (+toolwindow) so showing or clicking
    it never pulls keyboard focus away from the user's editor."""
    if not hwnd:
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_NOACTIVATE = 0x0800_0000
        WS_EX_TOOLWINDOW = 0x0000_0080
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(
            hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        )
    except Exception:  # noqa: BLE001 — cosmetic only; the card still works
        pass


def _round_corners(hwnd: int) -> None:
    """Ask DWM for rounded window corners (Windows 11; silently ignored on
    older systems). A borderless topmost window would otherwise keep its
    sharp square corners."""
    if not hwnd:
        return
    try:
        import ctypes

        dwmapi = ctypes.windll.dwmapi
        DWMWA_WINDOW_CORNER_PREFERENCE = 33
        DWMWCP_ROUND = 2
        pref = ctypes.c_int(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), 4
        )
    except Exception:  # noqa: BLE001 — cosmetic only
        pass


class OverlayController:
    """Thread-safe facade. ``show()``/``close()`` only enqueue dicts; the
    overlay thread applies them. Safe to call from any thread."""

    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._ready: queue.Queue = queue.Queue()
        self._started = False
        self._available = False
        # Set by the worker: called (on the overlay thread) when the ball is
        # clicked. Checked at fire time, so late assignment is fine.
        self.on_ball_trigger = None

    @property
    def available(self) -> bool:
        return self._available

    def ensure_started(self) -> bool:
        """Start the overlay thread once. Returns False when tkinter is
        unusable (headless box, missing tcl) — the worker then runs without
        a card and only logs."""
        if self._started:
            return self._available
        self._started = True
        threading.Thread(target=self._run, name="attach-overlay", daemon=True).start()
        try:
            self._available = self._ready.get(timeout=5.0)
        except Exception:  # noqa: BLE001
            self._available = False
        return self._available

    # ── Public API (any thread) ──────────────────────────────────────────

    def show(self, event: dict) -> None:
        self._queue.put(dict(event))

    def close(self) -> None:
        self._queue.put({"type": "close"})

    def set_ball(self, visible: bool, theme: str = "dark") -> None:
        self._queue.put({"type": "ball_show" if visible else "ball_hide", "theme": theme})

    def ball_state(self, state: str) -> None:
        self._queue.put({"type": "ball_state", "state": state})

    # ── Overlay thread ───────────────────────────────────────────────────

    def _run(self) -> None:
        try:
            import tkinter as tk

            root = tk.Tk()
            root.withdraw()
        except Exception as exc:  # noqa: BLE001 — no display / no tkinter
            logger.warning("挂载运行悬浮卡不可用: %s", exc)
            self._ready.put(False)
            return

        self._ready.put(True)
        # The card and ball get the enqueue callable so callbacks living on
        # foreign threads (the global Esc hotkey, ball clicks) can only
        # *enqueue* — tkinter must never be touched from outside this thread.
        card = _Card(root, enqueue=self._queue.put)

        def _fire_ball_click() -> None:
            if self.on_ball_trigger is None:
                return
            try:
                self.on_ball_trigger()
            except Exception:  # noqa: BLE001 — the ball is a best-effort launcher
                logger.exception("悬浮球触发预测失败")

        ball = _Ball(root, enqueue=self._queue.put, on_click=_fire_ball_click)

        def _drain() -> None:
            while True:
                try:
                    event = self._queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    kind = event.get("type", "")
                    if kind.startswith("ball_"):
                        ball.handle(event)
                    else:
                        card.handle(event)
                except Exception:  # noqa: BLE001 — one bad event must not kill the UI
                    logger.exception(
                        "attach overlay failed to handle %s", event.get("type")
                    )
            root.after(_QUEUE_POLL_MS, _drain)

        root.after(_QUEUE_POLL_MS, _drain)
        # mainloop is what keeps the windows processing messages; without it
        # they paint black and Windows marks them "not responding".
        try:
            root.mainloop()
        except Exception:  # noqa: BLE001 — interpreter is shutting down
            pass


class _Card:
    """The actual tkinter widgets plus their per-show state. Created and only
    ever touched from the overlay thread.

    Layout (top → bottom): accent strip · title bar (drag) · mode chip ·
    reasoning block (only when the model thinks) · streaming body with a
    blinking ▍ cursor and a slim scrollbar · hairline · footer.
    """

    def __init__(self, root, enqueue) -> None:
        import tkinter as tk
        from tkinter import font as tkfont

        self._root = root
        self._enqueue = enqueue  # thread-safe: puts into the controller queue
        self._visible = False
        self._esc_handle = None
        self._after_ids: list = []
        self._spinner_i = 0
        self._streaming = False
        self._body_streamed = False
        self._theme_name = "dark"
        self._blink_on = True

        ui_font = tkfont.nametofont("TkDefaultFont").copy()
        ui_font.configure(family="Microsoft YaHei UI")
        body_font = ui_font.copy()
        body_font.configure(size=11)

        self.card = tk.Toplevel(root)
        self.card.withdraw()
        self.card.overrideredirect(True)
        self.card.attributes("-topmost", True)
        self.card.configure(bg=THEMES["dark"]["border"])

        # ── Accent strip: a thin brand line across the very top ──
        self._strip = tk.Frame(self.card, height=3, bg=THEMES["dark"]["accent"])
        self._strip.pack(fill="x")

        outer = tk.Frame(self.card, bg=THEMES["dark"]["surface"])
        outer.pack(fill="both", expand=True)

        # ── Title bar: drag handle + spinner + close ──
        titlebar = tk.Frame(outer, bg=outer["bg"])
        titlebar.pack(fill="x", padx=10, pady=(6, 0))
        self._title = tk.Label(
            titlebar, text="🪝 挂载运行", bg=titlebar["bg"],
            fg=THEMES["dark"]["dim"], font=(ui_font.actual("family"), 9),
        )
        self._title.pack(side="left")
        self._status = tk.Label(
            titlebar, text="", bg=titlebar["bg"],
            fg=THEMES["dark"]["accent"], font=(ui_font.actual("family"), 9),
        )
        self._status.pack(side="right", padx=(0, 8))
        self._close = tk.Label(
            titlebar, text="✕", bg=titlebar["bg"],
            fg=THEMES["dark"]["faint"], font=(ui_font.actual("family"), 10),
            cursor="hand2",
        )
        self._close.pack(side="right")
        self._close.bind("<Button-1>", lambda e: self.handle({"type": "close"}))
        self._close.bind(
            "<Enter>",
            lambda e: self._close.configure(fg=THEMES[self._theme_name]["text"]),
        )
        self._close.bind(
            "<Leave>",
            lambda e: self._close.configure(fg=THEMES[self._theme_name]["faint"]),
        )

        # ── Mode chip ──
        self._chip = tk.Label(
            outer, text="", bg=THEMES["dark"]["chip_bg"], fg=THEMES["dark"]["accent"],
            font=(ui_font.actual("family"), 9, "bold"), padx=8, pady=2,
        )
        self._chip.pack(anchor="w", padx=10, pady=(4, 2))

        # ── Reasoning block (dimmed, only packed when the model thinks) ──
        self._reasoning_header = tk.Label(
            outer, text="🧠 思考", bg=outer["bg"], fg=THEMES["dark"]["faint"],
            font=(ui_font.actual("family"), 8), anchor="w",
        )
        self._reasoning = tk.Text(
            outer, wrap="char", state="disabled", relief="flat",
            bg=outer["bg"], fg=THEMES["dark"]["faint"],
            font=(ui_font.actual("family"), 9), padx=2, pady=2, height=3,
        )
        self._apply_text_guards(self._reasoning)

        # ── Main prediction text + slim scrollbar ──
        body_wrap = tk.Frame(outer, bg=outer["bg"])
        body_wrap.pack(fill="both", expand=True, padx=10, pady=(2, 4))
        self._scroll = tk.Scrollbar(
            body_wrap, width=8, troughcolor=THEMES["dark"]["surface"],
            bg=THEMES["dark"]["chip_bg"], activerelief="flat",
        )
        self._body = tk.Text(
            body_wrap, width=40, height=9, wrap="char", state="disabled",
            relief="flat", bg=outer["bg"], fg=THEMES["dark"]["text"],
            font=body_font, padx=2, pady=4,
            spacing1=2, spacing2=2, spacing3=2,
            selectbackground=outer["bg"], selectforeground=THEMES["dark"]["text"],
            insertwidth=0,
            yscrollcommand=self._scroll.set,
        )
        self._scroll.configure(command=self._body.yview)
        self._apply_text_guards(self._body)
        self._scroll.pack(side="right", fill="y")
        self._body.pack(side="left", fill="both", expand=True)
        self._body.tag_configure("cursor_tag", foreground=THEMES["dark"]["accent"])

        # ── Hairline + footer ──
        self._footer_div = tk.Frame(outer, height=1, bg=THEMES["dark"]["divider"])
        self._footer_div.pack(fill="x", padx=10)
        self._footer = tk.Label(
            outer, text="", bg=outer["bg"], fg=THEMES["dark"]["faint"],
            font=(ui_font.actual("family"), 8), anchor="w",
        )
        self._footer.pack(fill="x", padx=10, pady=(4, 7))

        # Dragging: grab anywhere on the title bar.
        for widget in (titlebar, self._title, self._status):
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
        self._drag_offset = (0, 0)

    # ── Guards: the card is look-only ────────────────────────────────────

    def _apply_text_guards(self, widget) -> None:
        """A disabled Text can still be selected with the mouse; break every
        gesture that could start a selection or a copy."""
        widget.bind("<Button-1>", lambda e: "break")
        widget.bind("<B1-Motion>", lambda e: "break")
        widget.bind("<Double-Button-1>", lambda e: "break")
        widget.bind("<Triple-Button-1>", lambda e: "break")
        widget.bind("<Key>", lambda e: "break")
        widget.bind("<Control-c>", lambda e: "break")
        widget.bind("<Control-a>", lambda e: "break")

    # ── Dragging ─────────────────────────────────────────────────────────

    def _drag_start(self, event) -> None:
        self._drag_offset = (
            event.x_root - self.card.winfo_x(),
            event.y_root - self.card.winfo_y(),
        )

    def _drag_move(self, event) -> None:
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self._place(x, y)

    def _place(self, x: int, y: int) -> None:
        """Position the card, clamped to the visible screen."""
        sw = self.card.winfo_screenwidth()
        sh = self.card.winfo_screenheight()
        w = max(self.card.winfo_width(), 420)
        h = max(self.card.winfo_height(), 240)
        self.card.geometry(f"+{max(0, min(x, sw - w))}+{max(0, min(y, sh - 80))}")

    # ── Event handling ───────────────────────────────────────────────────

    def handle(self, event: dict) -> None:
        kind = event.get("type", "")
        if kind == "close":
            self._hide()
        elif kind == "start":
            self._start_card(event)
        elif kind == "notice":
            self._start_notice(event)
        elif kind == "text":
            self._append(self._body, event.get("text", ""))
        elif kind == "reasoning":
            self._show_reasoning()
            self._append(self._reasoning, event.get("text", ""))
        elif kind == "done":
            self._set_streaming(False)
            if not self._body_streamed:
                self._append(self._body, event.get("message") or "（模型没有返回内容）")
        elif kind == "error":
            self._set_streaming(False)
            self._body.configure(fg=THEMES[self._theme_name]["error"])
            self._append(self._body, event.get("message", "出错了"))
            self._footer.configure(
                text="按 Esc 或点 ✕ 关闭", fg=THEMES[self._theme_name]["faint"]
            )
        elif kind == "saved":
            if event.get("scrap"):
                # No project configured — the prediction fell into the scrap
                # bin. Dimmer than a real save; it is a courtesy copy.
                self._footer.configure(
                    text=f"已丢入废纸篓 · {event.get('name', '')}",
                    fg=THEMES[self._theme_name]["faint"],
                )
            else:
                self._footer.configure(
                    text=f"已存入 _提示记录/{event.get('name', '')}",
                    fg=THEMES[self._theme_name]["ok"],
                )

    # ── Card lifecycle ───────────────────────────────────────────────────

    def _reset_after_jobs(self) -> None:
        for after_id in self._after_ids:
            try:
                self._root.after_cancel(after_id)
            except Exception:  # noqa: BLE001 — already fired
                pass
        self._after_ids = []

    def _start_card(self, event: dict) -> None:
        theme_name = event.get("theme") if event.get("theme") in THEMES else "dark"
        c = THEMES[theme_name]
        self._theme_name = theme_name
        self._reset_after_jobs()

        self._recolor(c)
        self._body.configure(state="normal")
        self._body.delete("1.0", "end")
        self._body.configure(state="disabled")
        self._reasoning.configure(state="normal")
        self._reasoning.delete("1.0", "end")
        self._reasoning.configure(state="disabled")
        self._hide_reasoning()

        self._chip.configure(
            text=_MODE_LABELS.get(event.get("mode", "hint"), _MODE_LABELS["hint"])
        )
        self._body_streamed = False
        self._set_streaming(True)
        self._show(event.get("x"), event.get("y"))

    def _recolor(self, c: dict) -> None:
        """Apply the palette to every widget. Explicit list instead of a tree
        walk, so special surfaces (accent strip, chip, scrollbar) keep their
        own colours."""
        self.card.configure(bg=c["border"])
        self._strip.configure(bg=c["accent"])
        for widget in (self._title, self._status, self._close):
            widget.configure(bg=c["surface"])
        self._title.configure(fg=c["dim"])
        self._close.configure(fg=c["faint"])
        self._chip.configure(bg=c["chip_bg"], fg=c["accent"])
        self._reasoning_header.configure(bg=c["surface"], fg=c["faint"])
        self._reasoning.configure(bg=c["surface"], fg=c["faint"])
        self._body.configure(
            bg=c["surface"], fg=c["text"],
            selectbackground=c["surface"], selectforeground=c["text"],
        )
        self._body.tag_configure("cursor_tag", foreground=c["accent"])
        self._scroll.configure(
            bg=c["chip_bg"], troughcolor=c["surface"], activebackground=c["accent"]
        )
        self._footer_div.configure(bg=c["divider"])
        self._footer.configure(bg=c["surface"])

    def _start_notice(self, event: dict) -> None:
        """Small transient message (e.g. 「未检测到选中文本」), auto-closes."""
        theme_name = event.get("theme") if event.get("theme") in THEMES else "dark"
        c = THEMES[theme_name]
        self._theme_name = theme_name
        self._reset_after_jobs()

        self._recolor(c)
        self._chip.configure(text="ℹ️ 提示")
        self._body.configure(state="normal")
        self._body.delete("1.0", "end")
        self._body.insert("1.0", event.get("message", ""))
        self._body.configure(state="disabled")
        self._hide_reasoning()
        self._body_streamed = False
        self._set_streaming(False)
        self._footer.configure(text="")

        self._show(event.get("x"), event.get("y"))
        # Long enough to actually read the guidance; short enough to stay a
        # transient nudge rather than something that must be dismissed.
        self._after_ids.append(
            self._root.after(3000, lambda: self.handle({"type": "close"}))
        )

    def _show(self, x: int | None = None, y: int | None = None) -> None:
        if not self._visible:
            self.card.deiconify()
            self._visible = True
            # An overrideredirect Toplevel's real HWND is the parent of the
            # inner Tk window id.
            hwnd = 0
            try:
                import ctypes

                hwnd = ctypes.windll.user32.GetParent(self.card.winfo_id())
            except Exception:  # noqa: BLE001 — non-Windows has no ctypes windll
                pass
            hwnd = hwnd or self.card.winfo_id()
            _prevent_focus(hwnd)
            _round_corners(hwnd)
            self._register_esc()

        self.card.update_idletasks()
        px = x if x is not None else self.card.winfo_pointerx() + 16
        py = y if y is not None else self.card.winfo_pointery() + 16
        self._place(px, py)
        self.card.lift()

    def _hide(self) -> None:
        self._set_streaming(False)
        self._reset_after_jobs()
        if self._visible:
            self.card.withdraw()
            self._visible = False
            self._unregister_esc()

    # ── Streaming bits ───────────────────────────────────────────────────

    def _show_reasoning(self) -> None:
        if not self._reasoning.winfo_ismapped():
            self._reasoning_header.pack(
                fill="x", padx=10, pady=(4, 0), before=self._footer_div
            )
            self._reasoning.pack(fill="x", padx=10, pady=(0, 2), before=self._footer_div)

    def _hide_reasoning(self) -> None:
        self._reasoning_header.pack_forget()
        self._reasoning.pack_forget()

    def _append(self, widget, text: str) -> None:
        if not text:
            return
        if widget is self._body:
            self._body_streamed = True
        widget.configure(state="normal")
        if widget is self._body:
            self._remove_cursor_char(widget)
        widget.insert("end", text)
        if widget is self._body:
            widget.insert("end", _CURSOR_CHAR, "cursor_tag")
        widget.see("end")
        widget.configure(state="disabled")

    @staticmethod
    def _remove_cursor_char(widget) -> None:
        """Drop the previous ▍. Tag-addressed on purpose: a mark placed at
        ``end-1c`` actually lands on Tk's auto-inserted trailing newline —
        *after* the cursor char — so mark-based deletion silently kept every
        old ▍ and one appeared after every streamed chunk."""
        try:
            widget.delete("cursor_tag.first", "cursor_tag.last")
        except Exception:  # noqa: BLE001 — tag empty/not created yet
            pass

    def _set_streaming(self, on: bool) -> None:
        was = self._streaming
        self._streaming = on
        if on and not was:
            self._blink_on = True
            self._spin()
            self._blink()
        elif not on:
            self._remove_cursor_char(self._body)
            if was or self._body_streamed:
                self._body.see("end")
            self._status.configure(text="✓" if self._body_streamed else "")

    def _spin(self) -> None:
        if not self._streaming:
            return
        self._status.configure(
            text=_SPINNER_FRAMES[self._spinner_i % len(_SPINNER_FRAMES)]
        )
        self._spinner_i += 1
        self._after_ids.append(self._root.after(90, self._spin))

    def _blink(self) -> None:
        """Blink the streaming cursor between accent and surface colour."""
        if not self._streaming:
            return
        self._blink_on = not self._blink_on
        c = THEMES[self._theme_name]
        self._body.tag_configure(
            "cursor_tag", foreground=c["accent"] if self._blink_on else c["surface"]
        )
        self._after_ids.append(self._root.after(450, self._blink))

    # ── Global Esc while visible ─────────────────────────────────────────

    def _register_esc(self) -> None:
        if self._esc_handle is not None:
            return
        try:
            import keyboard

            # The callback fires on the keyboard library's thread — it must
            # only enqueue; touching tkinter from there would corrupt it.
            self._esc_handle = keyboard.add_hotkey(
                "esc", lambda: self._enqueue({"type": "close"})
            )
        except Exception:  # noqa: BLE001 — no keyboard lib; the ✕ button still closes
            self._esc_handle = None

    def _unregister_esc(self) -> None:
        if self._esc_handle is None:
            return
        try:
            import keyboard

            keyboard.remove_hotkey(self._esc_handle)
        except Exception:  # noqa: BLE001
            pass
        self._esc_handle = None


_BALL_SIZE = 44
# Magic colour turned fully transparent (Windows only): the ball window is a
# square, the visible circle is drawn on a Canvas on top of it.
_TRANSPARENT_KEY = "#010203"
_BALL_DRAG_THRESHOLD = 4


def _ball_position_file() -> Path | None:
    try:
        import runtime

        return Path(runtime.writable_root()) / "attach_ball.json"
    except Exception:  # noqa: BLE001 — persistence is optional
        return None


class _Ball:
    """Small always-on-top launcher ball.

    Click (no drag) fires the prediction pipeline; dragging moves the ball
    and persists its position to ``<writable_root>/attach_ball.json``. The
    window is non-activating like the card, so clicking it never steals
    focus from the editor. Right-click hides it for the session — the
    settings toggle is the durable source of truth.
    """

    def __init__(self, root, enqueue, on_click) -> None:
        import tkinter as tk

        self._root = root
        self._enqueue = enqueue
        self._on_click = on_click
        self._size = _BALL_SIZE
        self._visible = False
        self._busy = False
        self._theme_name = "dark"

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=_TRANSPARENT_KEY)
        try:
            self.win.attributes("-transparentcolor", _TRANSPARENT_KEY)
        except Exception:  # noqa: BLE001 — non-Windows: square ball, still works
            pass

        self.canvas = tk.Canvas(
            self.win,
            width=self._size,
            height=self._size,
            bg=_TRANSPARENT_KEY,
            highlightthickness=0,
        )
        self.canvas.pack()
        self._circle = None
        self._glyph = None

        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.win.bind("<Button-3>", lambda e: self._enqueue({"type": "ball_hide"}))

        pos = self._load_position()
        if pos is None:
            pos = self._default_position()
        self._place(*pos)
        self._draw()

    # ── Appearance ───────────────────────────────────────────────────────

    def _draw(self) -> None:
        c = THEMES[self._theme_name]
        if self._circle is None:
            self._circle = self.canvas.create_oval(
                2, 2, self._size - 2, self._size - 2,
                fill=c["surface"], outline=c["accent"], width=2,
            )
            self._glyph = self.canvas.create_text(
                self._size // 2, self._size // 2,
                text="🪝", font=("Segoe UI Emoji", 17),
            )
        else:
            self.canvas.itemconfigure(
                self._circle, fill=c["surface"], outline=c["accent"]
            )
        self.canvas.itemconfigure(self._glyph, text="⏳" if self._busy else "🪝")

    # ── Visibility / placement ───────────────────────────────────────────

    def handle(self, event: dict) -> None:
        kind = event.get("type", "")
        if kind == "ball_show":
            if event.get("theme") in THEMES:
                self._theme_name = event["theme"]
            self._draw()
            self._show()
        elif kind == "ball_hide":
            self._hide()
        elif kind == "ball_state":
            self._busy = event.get("state") == "busy"
            self._draw()
        elif kind == "ball_click":
            self._on_click()

    def _show(self) -> None:
        if self._visible:
            self._place_clamped()
            self.win.lift()
            return
        self.win.deiconify()
        self._visible = True
        hwnd = 0
        try:
            import ctypes

            hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id())
        except Exception:  # noqa: BLE001 — non-Windows
            pass
        _prevent_focus(hwnd or self.win.winfo_id())
        self._place_clamped()
        self.win.lift()

    def _hide(self) -> None:
        if self._visible:
            self.win.withdraw()
            self._visible = False

    def _default_position(self) -> tuple[int, int]:
        sw = self.win.winfo_screenwidth()
        sh = self.win.winfo_screenheight()
        return sw - self._size - 24, sh // 2 - self._size // 2

    def _place(self, x: int, y: int) -> None:
        self.win.geometry(f"+{x}+{y}")

    def _place_clamped(self) -> None:
        """Keep the ball on screen after a resolution change etc."""
        self.win.update_idletasks()
        sw = self.win.winfo_screenwidth()
        sh = self.win.winfo_screenheight()
        x = min(max(0, self.win.winfo_x()), sw - self._size)
        y = min(max(0, self.win.winfo_y()), sh - self._size)
        self._place(x, y)

    # ── Drag vs click ────────────────────────────────────────────────────

    def _press(self, event) -> None:
        self._grab = (
            event.x_root - self.win.winfo_x(),
            event.y_root - self.win.winfo_y(),
        )
        self._origin = (self.win.winfo_x(), self.win.winfo_y())
        self._moved = False

    def _motion(self, event) -> None:
        x = event.x_root - self._grab[0]
        y = event.y_root - self._grab[1]
        if (
            abs(x - self._origin[0]) > _BALL_DRAG_THRESHOLD
            or abs(y - self._origin[1]) > _BALL_DRAG_THRESHOLD
        ):
            self._moved = True
        if self._moved:
            self._place(x, y)

    def _release(self, event) -> None:
        if self._moved:
            self._save_position()
        else:
            self._enqueue({"type": "ball_click"})

    # ── Position persistence ─────────────────────────────────────────────

    def _load_position(self) -> tuple[int, int] | None:
        f = _ball_position_file()
        if f is None or not f.exists():
            return None
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            return int(data["x"]), int(data["y"])
        except Exception:  # noqa: BLE001 — corrupt file → default spot
            return None

    def _save_position(self) -> None:
        f = _ball_position_file()
        if f is None:
            return
        try:
            f.write_text(
                json.dumps({"x": self.win.winfo_x(), "y": self.win.winfo_y()}),
                encoding="utf-8",
            )
        except Exception:  # noqa: BLE001
            pass
