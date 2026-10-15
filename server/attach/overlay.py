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
        # Same deal for the ball's right-click quick-config menu: called with
        # a {"field": value} patch that the worker persists and hot-reloads.
        self.on_ball_config = None
        # Called after the ball's quit double-confirmation — the worker points
        # this at the real process exit.
        self.on_quit = None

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

    def set_ball(
        self, visible: bool, theme: str = "dark", size: int | None = None,
        mode: str | None = None, context: str | None = None,
    ) -> None:
        event = {"type": "ball_show" if visible else "ball_hide", "theme": theme}
        if size is not None:
            event["size"] = size
        if mode is not None:
            event["mode"] = mode
        if context is not None:
            event["context"] = context
        self._queue.put(event)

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

        def _fire_ball_config(patch: dict) -> None:
            if self.on_ball_config is None:
                return
            try:
                self.on_ball_config(patch)
            except Exception:  # noqa: BLE001 — a bad menu choice must not kill the UI
                logger.exception("悬浮球快捷配置失败")

        def _fire_ball_quit() -> None:
            if self.on_quit is None:
                return
            try:
                self.on_quit()
            except Exception:  # noqa: BLE001 — the exit path logs its own failures
                logger.exception("悬浮球退出失败")

        ball = _Ball(
            root, enqueue=self._queue.put,
            on_click=_fire_ball_click, on_config=_fire_ball_config,
            on_quit=_fire_ball_quit,
        )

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
# Ball diameter bounds — the config field validates the same range.
_BALL_MIN_SIZE = 28
_BALL_MAX_SIZE = 88
# Magic colour turned fully transparent (Windows only): the ball window is a
# square, the visible circle is drawn on a Canvas on top of it.
_TRANSPARENT_KEY = "#010203"
_BALL_DRAG_THRESHOLD = 4
# Hover this long before the usage tooltip pops up.
_BALL_TIP_DELAY_MS = 600
# The quit double-confirmation popup dismisses itself after this long.
_BALL_QUIT_TIMEOUT_MS = 8000
_BALL_TIP_TEXT = "单击 预测 · 拖动 换位 · 右键 菜单"
# Hover tint strength (surface → accent) and how much the disc darkens
# while pressed (the "sink" feel).
_BALL_HOVER_TINT = 0.16
_BALL_PRESSED_DARKEN = 0.10
# Hover tween: steps × interval ms between hover fill frames.
_BALL_TWEEN_STEPS = 3
_BALL_TWEEN_MS = 28

# Win32 metrics for the bounding box of every monitor.
_SM_XVIRTUALSCREEN, _SM_YVIRTUALSCREEN = 76, 77
_SM_CXVIRTUALSCREEN, _SM_CYVIRTUALSCREEN = 78, 79


def _virtual_screen_bounds(win) -> tuple[int, int, int, int]:
    """Bounding box of all monitors as (x, y, w, h).

    Clamping against the virtual screen keeps the ball on a secondary
    monitor where the old primary-screen-only clamp would drag it back.
    Falls back to the primary screen outside Windows or on failure — on a
    single-monitor setup both are identical.
    """
    try:
        import ctypes

        sm = ctypes.windll.user32.GetSystemMetrics
        vx, vy = sm(_SM_XVIRTUALSCREEN), sm(_SM_YVIRTUALSCREEN)
        vw, vh = sm(_SM_CXVIRTUALSCREEN), sm(_SM_CYVIRTUALSCREEN)
        if vw > 0 and vh > 0:
            return vx, vy, vw, vh
    except Exception:  # noqa: BLE001 — non-Windows: primary screen is fine
        pass
    return 0, 0, win.winfo_screenwidth(), win.winfo_screenheight()


def _clamp_into_bounds(
    x: int, y: int, size: int, vx: int, vy: int, vw: int, vh: int
) -> tuple[int, int]:
    """Keep a ``size``-square window fully inside the screen rectangle. A
    screen smaller than the window pins it to the screen origin."""
    right = vx + max(0, vw - size)
    bottom = vy + max(0, vh - size)
    return max(vx, min(x, right)), max(vy, min(y, bottom))


def _blend(a: str, b: str, t: float) -> str:
    """Mix two ``#rrggbb`` colours (t=0 → a, t=1 → b, values clamped).

    Canvas items have no alpha channel, so every soft shade the ball needs
    (halo ring, gloss, inner shade, comet tail) is pre-blended here.
    """
    def chan(i: int) -> int:
        lo, hi = int(a[i:i + 2], 16), int(b[i:i + 2], 16)
        return max(0, min(255, round(lo + (hi - lo) * t)))

    out = f"#{chan(1):02x}{chan(3):02x}{chan(5):02x}"
    if out == _TRANSPARENT_KEY:  # would punch a hole in the ball
        out = "#010204"
    return out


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
    focus from the editor. Hovering tints the ball and, after a short
    pause, pops a usage tooltip; while a prediction runs a spinner arc
    circles the ⏳ glyph.

    Right-click opens a cascading quick-config menu (模式 / 上下文 / 球大小 /
    配色 / 关闭挂载 / 退出): choices go through ``on_config`` — the worker
    persists and hot-reloads them, the same path the settings panel uses.
    「退出 NextFrame」 asks for a second confirmation in a small popup before
    calling ``on_quit``. While the menu is posted the editor keeps keyboard
    focus; menu interaction is mouse-only, like a tray icon's menu.
    """

    def __init__(self, root, enqueue, on_click, on_config, on_quit) -> None:
        import tkinter as tk
        from tkinter import font as tkfont

        self._root = root
        self._enqueue = enqueue
        self._on_click = on_click
        self._on_config = on_config
        self._on_quit = on_quit
        self._size = _BALL_SIZE
        self._visible = False
        self._busy = False
        self._hovered = False
        self._hover_t = 0.0  # animated 0→1 while hovered (fill tween)
        self._hover_tween: str | None = None
        self._pressed = False
        self._theme_name = "dark"
        self._mode = "hint"
        self._context = "selection"
        self._tip = None
        self._tip_label = None
        self._tip_after: str | None = None
        self._quit_win = None
        self._quit_after: str | None = None
        self._spin_after: str | None = None
        self._spin_angle = 0

        ui_font = tkfont.nametofont("TkDefaultFont").copy()
        ui_font.configure(family="Microsoft YaHei UI")
        self._font_family = ui_font.actual("family")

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
            cursor="hand2",
        )
        self.canvas.pack()

        self.canvas.bind("<Enter>", self._enter)
        self.canvas.bind("<Leave>", self._leave)
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.win.bind("<Button-3>", lambda e: self._enqueue({"type": "ball_menu"}))

        self._menu = tk.Menu(
            self.win, tearoff=0,
            font=(self._font_family, 10), bd=1,
        )
        # Radiobutton checkmarks are driven by these; _rebuild_menu re-syncs
        # them from live state every time the menu opens.
        self._menu_vars = {
            "attach_mode": tk.StringVar(self.win, self._mode),
            "attach_context": tk.StringVar(self.win, self._context),
            "attach_ball_size": tk.StringVar(self.win, str(self._size)),
            "attach_theme": tk.StringVar(self.win, self._theme_name),
        }

        pos = self._load_position()
        if pos is None:
            pos = self._default_position()
        vx, vy, vw, vh = _virtual_screen_bounds(self.win)
        self._place(*_clamp_into_bounds(*pos, self._size, vx, vy, vw, vh))
        self._draw()

    # ── Appearance ───────────────────────────────────────────────────────

    def _apply_size(self, size: int) -> None:
        """Resize the ball to the configured diameter and redraw."""
        try:
            size = int(size)
        except (TypeError, ValueError):
            return
        size = max(_BALL_MIN_SIZE, min(_BALL_MAX_SIZE, size))
        if size == self._size:
            return
        self._size = size
        self.canvas.configure(width=size, height=size)
        self._place_clamped()
        self._draw()

    def _hover_fill(self) -> str:
        """Disc fill: surface tinted toward accent while hovered (animated),
        darkened a touch while pressed."""
        c = THEMES[self._theme_name]
        fill = _blend(c["surface"], c["accent"], _BALL_HOVER_TINT * self._hover_t)
        if self._pressed:
            fill = _blend(fill, "#000000", _BALL_PRESSED_DARKEN)
        return fill

    def _draw(self) -> None:
        """The bead: soft halo ring · accent-rimmed disc · inner shade on the
        lower rim · gloss highlight on the upper-left · glyph · comet spinner
        while busy. Layered back to front; corners stay transparent."""
        c = THEMES[self._theme_name]
        s = self._size
        self.canvas.delete("all")

        # 1px halo just outside the rim: visually softens the hard-edged
        # canvas silhouette (real alpha is not available under
        # -transparentcolor, so softness is painted, not blended).
        self.canvas.create_oval(
            1, 1, s - 2, s - 2, fill="",
            outline=_blend(c["accent"], c["surface"], 0.45), width=1,
        )

        inset = 3 if self._pressed else 2
        self.canvas.create_oval(
            inset, inset, s - 1 - inset, s - 1 - inset,
            fill=self._hover_fill(), outline=c["accent"], width=2,
        )
        # Inner shade along the bottom-right rim + gloss on the upper-left:
        # together they give the disc its bead-like depth.
        self.canvas.create_arc(
            6, 6, s - 7, s - 7, start=-40, extent=100, style="arc",
            outline=_blend(c["surface"], "#000000", 0.16), width=2,
        )
        self.canvas.create_oval(
            s * 0.22, s * 0.14, s * 0.52, s * 0.34,
            fill=_blend(c["surface"], "#ffffff", 0.22), outline="",
        )

        self.canvas.create_text(
            s // 2, s // 2,
            text="⏳" if self._busy else "🪝",
            font=("Segoe UI Emoji", max(11, s * 17 // 44)),
        )

        if self._busy:
            # Comet: a bright head arc with a shorter, dimmer tail trailing
            # behind, both riding the rim.
            self.canvas.create_arc(
                2, 2, s - 3, s - 3, start=self._spin_angle, extent=70,
                style="arc", outline=c["accent"], width=3,
                tags=("busy_arc_main",),
            )
            self.canvas.create_arc(
                2, 2, s - 3, s - 3, start=(self._spin_angle - 65) % 360,
                extent=30, style="arc",
                outline=_blend(c["accent"], c["surface"], 0.5), width=3,
                tags=("busy_arc_tail",),
            )
            self._kick_spin()

    def _kick_spin(self) -> None:
        if self._spin_after is None:
            self._spin_after = self._root.after(70, self._spin_ball)

    def _spin_ball(self) -> None:
        """Rotate the comet one notch; stops itself once idle."""
        self._spin_after = None
        if not self._busy:
            return
        self._spin_angle = (self._spin_angle + 30) % 360
        try:
            self.canvas.itemconfigure("busy_arc_main", start=self._spin_angle)
            self.canvas.itemconfigure(
                "busy_arc_tail", start=(self._spin_angle - 65) % 360
            )
        except Exception:  # noqa: BLE001 — widget gone during shutdown
            return
        self._spin_after = self._root.after(70, self._spin_ball)

    # ── Hover feedback + usage tooltip ───────────────────────────────────

    def _set_hover(self, on: bool) -> None:
        """Tween the hover tint instead of snapping — a few frames is all it
        takes to feel polished. Re-entering mid-tween resumes from the
        current value, so rapid enter/leave never jumps."""
        if self._hover_tween is not None:
            try:
                self._root.after_cancel(self._hover_tween)
            except Exception:  # noqa: BLE001 — already fired
                pass
            self._hover_tween = None

        start_t, target = self._hover_t, 1.0 if on else 0.0

        def _step(i: int) -> None:
            self._hover_tween = None
            self._hover_t = start_t + (target - start_t) * (i / _BALL_TWEEN_STEPS)
            self._draw()
            if i < _BALL_TWEEN_STEPS:
                self._hover_tween = self._root.after(
                    _BALL_TWEEN_MS, lambda: _step(i + 1)
                )

        _step(1)

    def _enter(self, _event) -> None:
        if self._hovered:
            return
        self._hovered = True
        self._set_hover(True)
        self._tip_after = self._root.after(_BALL_TIP_DELAY_MS, self._show_tip)

    def _leave(self, _event) -> None:
        if not self._hovered:
            return
        self._hovered = False
        self._set_hover(False)
        self._cancel_tip()

    def _show_tip(self) -> None:
        self._tip_after = None
        import tkinter as tk

        if self._tip is None:
            self._tip = tk.Toplevel(self._root)
            self._tip.overrideredirect(True)
            try:
                self._tip.attributes("-topmost", True)
            except Exception:  # noqa: BLE001 — cosmetic only
                pass
            self._tip_label = tk.Label(
                self._tip, justify="left",
                font=(self._font_family, 9), padx=8, pady=3,
            )
            self._tip_label.pack()
        c = THEMES[self._theme_name]
        self._tip_label.configure(text=_BALL_TIP_TEXT, bg=c["surface"], fg=c["dim"])

        self._tip.update_idletasks()
        tw, th = self._tip.winfo_reqwidth(), self._tip.winfo_reqheight()
        vx, vy, vw, vh = _virtual_screen_bounds(self.win)
        bx, by = self.win.winfo_x(), self.win.winfo_y()
        # Prefer the side with room; the tip must never overlap the ball or
        # it would steal the pointer and fire a spurious <Leave>.
        x = bx + self._size + 6
        if x + tw > vx + vw:
            x = bx - tw - 6
        y = by + (self._size - th) // 2
        x = max(vx, min(x, vx + vw - tw))
        y = max(vy, min(y, vy + vh - th))
        self._tip.geometry(f"+{x}+{y}")
        self._tip.deiconify()
        try:
            import ctypes

            hwnd = ctypes.windll.user32.GetParent(self._tip.winfo_id())
            _prevent_focus(hwnd or self._tip.winfo_id())
        except Exception:  # noqa: BLE001 — non-Windows: nothing to fix
            pass
        self._tip.lift()

    def _cancel_tip(self) -> None:
        if self._tip_after is not None:
            try:
                self._root.after_cancel(self._tip_after)
            except Exception:  # noqa: BLE001 — already fired
                pass
            self._tip_after = None
        if self._tip is not None and self._tip.winfo_ismapped():
            self._tip.withdraw()

    # ── Quit double-confirmation popup ───────────────────────────────────

    def _show_quit_confirm(self) -> None:
        """Second confirmation for 「⏻ 退出 NextFrame」: a tiny themed popup
        by the ball with 退出 / 取消. Self-dismisses after a timeout, so a
        stray click can never leave a live quit prompt behind."""
        import tkinter as tk

        self._cancel_quit_confirm()
        c = THEMES[self._theme_name]

        win = tk.Toplevel(self._root)
        win.overrideredirect(True)
        try:
            win.attributes("-topmost", True)
        except Exception:  # noqa: BLE001 — cosmetic only
            pass
        win.configure(bg=c["border"])
        body = tk.Frame(win, bg=c["surface"])
        body.pack(fill="both", expand=True, padx=1, pady=1)

        tk.Label(
            body, text="⏻ 退出 NextFrame？", bg=c["surface"], fg=c["text"],
            font=(self._font_family, 11, "bold"),
        ).pack(padx=14, pady=(10, 2))
        tk.Label(
            body, text="后端、悬浮球与全局热键将一并关闭",
            bg=c["surface"], fg=c["dim"], font=(self._font_family, 9),
        ).pack(padx=14, pady=(0, 8))

        row = tk.Frame(body, bg=c["surface"])
        row.pack(pady=(0, 10))
        tk.Label(
            row, text="取消", bg=c["chip_bg"], fg=c["text"], cursor="hand2",
            font=(self._font_family, 10), padx=12, pady=3,
        ).pack(side="left", padx=4)
        tk.Label(
            row, text="退出", bg=c["error"], fg="#ffffff", cursor="hand2",
            font=(self._font_family, 10, "bold"), padx=12, pady=3,
        ).pack(side="left", padx=4)
        # Labels pack left-to-right: [0] 取消, [1] 退出. Bind by position —
        # the commands only enqueue, keeping every mutation on this thread.
        children = row.winfo_children()
        children[0].bind(
            "<Button-1>", lambda e: self._enqueue({"type": "ball_quit_cancel"})
        )
        children[1].bind(
            "<Button-1>", lambda e: self._enqueue({"type": "ball_quit_confirm"})
        )

        self._quit_win = win
        self._place_popup(win, width=210)
        win.deiconify()
        try:
            import ctypes

            hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
            _prevent_focus(hwnd or win.winfo_id())
        except Exception:  # noqa: BLE001 — non-Windows: nothing to fix
            pass
        win.lift()
        self._quit_after = self._root.after(
            _BALL_QUIT_TIMEOUT_MS,
            lambda: self._enqueue({"type": "ball_quit_cancel"}),
        )

    def _cancel_quit_confirm(self) -> None:
        if self._quit_after is not None:
            try:
                self._root.after_cancel(self._quit_after)
            except Exception:  # noqa: BLE001 — already fired
                pass
            self._quit_after = None
        if self._quit_win is not None:
            try:
                self._quit_win.destroy()
            except Exception:  # noqa: BLE001 — already gone
                pass
            self._quit_win = None

    def _place_popup(self, win, width: int) -> None:
        """Put a small popup beside the ball, flipped/clamped inside the
        virtual screen — shared geometry for tooltip-like windows."""
        vx, vy, vw, vh = _virtual_screen_bounds(self.win)
        bx, by = self.win.winfo_x(), self.win.winfo_y()
        x = bx + self._size + 6
        if x + width > vx + vw:  # right edge: flip to the left of the ball
            x = max(vx, bx - width - 6)
        y = max(vy, min(by, vy + vh - 120))
        win.geometry(f"+{x}+{y}")

    # ── Visibility / placement ───────────────────────────────────────────

    def handle(self, event: dict) -> None:
        kind = event.get("type", "")
        if kind == "ball_show":
            if event.get("theme") in THEMES:
                self._theme_name = event["theme"]
            if event.get("size") is not None:
                self._apply_size(event["size"])
            if event.get("mode") in _MODE_LABELS:
                self._mode = event["mode"]
            if event.get("context") in self._CONTEXT_LABELS:
                self._context = event["context"]
            self._draw()
            self._show()
        elif kind == "ball_menu":
            self._open_menu()
        elif kind == "ball_hide":
            self._hide()
        elif kind == "ball_quit_request":
            # First confirmation was choosing the menu item; this popup is
            # the second one before anything fatal happens.
            self._show_quit_confirm()
        elif kind == "ball_quit_cancel":
            self._cancel_quit_confirm()
        elif kind == "ball_quit_confirm":
            self._cancel_quit_confirm()
            if self._on_quit is not None:
                self._on_quit()
        elif kind == "ball_state":
            self._busy = event.get("state") == "busy"
            if self._busy:
                self._cancel_tip()
            self._draw()
        elif kind == "ball_click":
            self._on_click()

    # ── Right-click quick-config menu ────────────────────────────────────

    _CONTEXT_LABELS = {
        "selection": "选中的文字",
        "cursor": "光标前文字",
        "document": "当前文档全文",
    }
    _BALL_SIZE_LABELS = {32: "小", 44: "中", 56: "大"}
    _THEME_LABELS = {"dark": "暗色", "light": "亮色"}

    def _menu_style(self) -> dict:
        c = THEMES[self._theme_name]
        # Long option names on purpose: the -bg abbreviation is ambiguous
        # for menu *entries* (-background vs -bitmap).
        return {
            "background": c["surface"], "foreground": c["text"],
            "activebackground": c["chip_bg"], "activeforeground": c["text"],
            "font": (self._font_family, 10),
        }

    def _rebuild_menu(self) -> None:
        """Fresh menu each open: the checkmarks always mirror live config,
        whether the last change came from here or the settings panel."""
        import tkinter as tk

        menu, style = self._menu, self._menu_style()
        menu.delete(0, "end")
        menu.configure(**style)

        menu.add_command(
            label="⚡ 立即预测", **style,
            command=lambda: self._enqueue({"type": "ball_click"}),
        )
        menu.add_separator()

        groups = (
            ("模式", "attach_mode", _MODE_LABELS),
            ("上下文", "attach_context", self._CONTEXT_LABELS),
            ("球大小", "attach_ball_size", self._BALL_SIZE_LABELS),
            ("配色", "attach_theme", self._THEME_LABELS),
        )
        current = {
            "attach_mode": self._mode,
            "attach_context": self._context,
            "attach_ball_size": str(self._size),
            "attach_theme": self._theme_name,
        }
        for label, field, choices in groups:
            var = self._menu_vars[field]
            var.set(current[field])
            sub = tk.Menu(menu, tearoff=0, **style)
            for value, text in choices.items():
                sub.add_radiobutton(
                    label=text, **style, variable=var, value=str(value),
                    command=lambda f=field, v=value: self._choose(f, v),
                )
            menu.add_cascade(label=label, menu=sub)

        menu.add_separator()
        menu.add_command(
            label="🔒 关闭挂载运行", **style, command=self._disable_attach,
        )
        menu.add_command(
            label="⏻ 退出 NextFrame…", **style,
            command=lambda: self._enqueue({"type": "ball_quit_request"}),
        )

    def _disable_attach(self) -> None:
        """Turn the whole feature off: patch → save → hot-reload stops the
        hotkey and hides the ball; a notice points the way back."""
        if self._on_config is not None:
            self._on_config({"attach_enabled": False})
        self._enqueue({
            "type": "notice",
            "message": "挂载运行已关闭 · 设置 → 🪝 挂载运行 可重新开启",
            "theme": self._theme_name,
        })

    def _choose(self, field: str, value) -> None:
        if self._on_config is None:
            return
        if field == "attach_ball_size":
            value = int(value)
        self._on_config({field: value})

    def _open_menu(self) -> None:
        """Post the cascade menu next to the ball. Runs on the overlay
        thread; tk_popup blocks in its own modal loop until dismissed, which
        the drain loop tolerates (queued events render right after)."""
        self._rebuild_menu()
        vx, vy, vw, vh = _virtual_screen_bounds(self.win)
        bx, by = self.win.winfo_x(), self.win.winfo_y()
        x = bx + self._size + 6
        if x + 200 > vx + vw:  # right edge: flip to the left of the ball
            x = max(vx, bx - 200 - 6)
        y = max(vy, min(by, vy + vh - 260))
        try:
            self._menu.tk_popup(x, y)
        finally:
            try:
                self._menu.grab_release()
            except Exception:  # noqa: BLE001 — already released
                pass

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
        self._cancel_tip()
        self._cancel_quit_confirm()
        if self._visible:
            self.win.withdraw()
            self._visible = False

    def _default_position(self) -> tuple[int, int]:
        vx, vy, vw, vh = _virtual_screen_bounds(self.win)
        return vx + vw - self._size - 24, vy + vh // 2 - self._size // 2

    def _place(self, x: int, y: int) -> None:
        self.win.geometry(f"+{x}+{y}")

    def _place_clamped(self) -> None:
        """Keep the ball on the (virtual) screen after a resolution change etc."""
        self.win.update_idletasks()
        vx, vy, vw, vh = _virtual_screen_bounds(self.win)
        x, y = _clamp_into_bounds(
            self.win.winfo_x(), self.win.winfo_y(), self._size, vx, vy, vw, vh
        )
        self._place(x, y)

    # ── Drag vs click ────────────────────────────────────────────────────

    def _press(self, event) -> None:
        self._cancel_tip()
        self._pressed = True
        self._draw()  # the disc sinks one pixel while held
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
            # Clamp during the drag too: a wild fling can no longer park the
            # ball off-screen where only deleting the json file finds it.
            vx, vy, vw, vh = _virtual_screen_bounds(self.win)
            self._place(*_clamp_into_bounds(x, y, self._size, vx, vy, vw, vh))

    def _release(self, event) -> None:
        self._pressed = False
        self._draw()  # back flush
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
