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

import logging
import queue
import threading

logger = logging.getLogger(__name__)

_SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

# How often the overlay thread drains the event queue. The Tk mainloop runs
# in this thread; events from worker/hotkey threads arrive via the queue.
_QUEUE_POLL_MS = 40

# Catppuccin palettes, matching the app's two themes.
THEMES = {
    "dark": {
        "bg": "#181825", "surface": "#1e1e2e", "border": "#313244",
        "text": "#cdd6f4", "dim": "#9399b2", "faint": "#6c7086",
        "accent": "#89b4fa", "error": "#f38ba8", "ok": "#a6e3a1",
    },
    "light": {
        "bg": "#e6e9ef", "surface": "#eff1f5", "border": "#bcc0cc",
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


class OverlayController:
    """Thread-safe facade. ``show()``/``close()`` only enqueue dicts; the
    overlay thread applies them. Safe to call from any thread."""

    def __init__(self) -> None:
        self._queue: queue.Queue = queue.Queue()
        self._ready: queue.Queue = queue.Queue()
        self._started = False
        self._available = False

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
        # The card gets the enqueue callable so callbacks living on foreign
        # threads (the global Esc hotkey) can only *enqueue* — tkinter must
        # never be touched from outside this thread.
        card = _Card(root, enqueue=self._queue.put)

        def _drain() -> None:
            while True:
                try:
                    event = self._queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    card.handle(event)
                except Exception:  # noqa: BLE001 — one bad event must not kill the UI
                    logger.exception(
                        "attach overlay failed to handle %s", event.get("type")
                    )
            root.after(_QUEUE_POLL_MS, _drain)

        root.after(_QUEUE_POLL_MS, _drain)
        # mainloop is what keeps the window processing messages; without it
        # the card paints black and Windows marks it "not responding".
        try:
            root.mainloop()
        except Exception:  # noqa: BLE001 — interpreter is shutting down
            pass


class _Card:
    """The actual tkinter widgets plus their per-show state. Created and only
    ever touched from the overlay thread."""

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

        body_font = tkfont.nametofont("TkDefaultFont").copy()
        body_font.configure(size=10, family="Microsoft YaHei UI")

        self.card = tk.Toplevel(root)
        self.card.withdraw()
        self.card.overrideredirect(True)
        self.card.attributes("-topmost", True)
        self.card.configure(bg=THEMES["dark"]["border"])

        outer = tk.Frame(self.card, bg=THEMES["dark"]["surface"], padx=1, pady=1)
        outer.pack(fill="both", expand=True)

        # ── Title bar: drag handle + spinner + close ──
        titlebar = tk.Frame(outer, bg=THEMES["dark"]["surface"])
        titlebar.pack(fill="x", padx=6, pady=(4, 0))
        self._title = tk.Label(
            titlebar, text="🪝 挂载运行", bg=titlebar["bg"],
            fg=THEMES["dark"]["dim"], font=("Microsoft YaHei UI", 9),
        )
        self._title.pack(side="left")
        self._status = tk.Label(
            titlebar, text="", bg=titlebar["bg"],
            fg=THEMES["dark"]["accent"], font=("Microsoft YaHei UI", 9),
        )
        self._status.pack(side="left", padx=6)
        close = tk.Label(
            titlebar, text="✕", bg=titlebar["bg"],
            fg=THEMES["dark"]["faint"], font=("Microsoft YaHei UI", 10),
            cursor="hand2",
        )
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: self.handle({"type": "close"}))

        # ── Mode row ──
        self._mode = tk.Label(
            outer, text="", bg=outer["bg"], fg=THEMES["dark"]["accent"],
            font=("Microsoft YaHei UI", 10, "bold"), anchor="w",
        )
        self._mode.pack(fill="x", padx=8, pady=(4, 2))

        # ── Reasoning area (dimmed, only packed when the model thinks) ──
        self._reasoning = tk.Text(
            outer, wrap="char", state="disabled", relief="flat",
            bg=outer["bg"], fg=THEMES["dark"]["faint"],
            font=("Microsoft YaHei UI", 8), padx=6, pady=2, height=3,
        )
        self._apply_text_guards(self._reasoning)

        # ── Main prediction text ──
        self._body = tk.Text(
            outer, width=36, height=8, wrap="char", state="disabled",
            relief="flat", bg=outer["bg"], fg=THEMES["dark"]["text"],
            font=body_font, padx=8, pady=4, spacing1=2, spacing3=2,
        )
        self._apply_text_guards(self._body)
        self._body.pack(fill="both", expand=True, padx=2)

        # ── Footer ──
        self._footer = tk.Label(
            outer, text="", bg=outer["bg"], fg=THEMES["dark"]["faint"],
            font=("Microsoft YaHei UI", 8), anchor="w",
        )
        self._footer.pack(fill="x", padx=8, pady=(2, 5))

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
        w = max(self.card.winfo_width(), 380)
        h = max(self.card.winfo_height(), 220)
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

        self.card.configure(bg=c["border"])
        # Title/mode/footer live on frames whose bg must follow the theme too.
        for child in self.card.winfo_children():
            self._recolor_tree(child, c)
        self._title.configure(fg=c["dim"])
        self._status.configure(fg=c["accent"])
        self._mode.configure(fg=c["accent"])
        self._footer.configure(fg=c["faint"], text="生成中…  Esc 关闭")
        self._body.configure(bg=c["surface"], fg=c["text"])
        self._reasoning.configure(bg=c["surface"], fg=c["faint"])

        self._body.configure(state="normal")
        self._body.delete("1.0", "end")
        self._body.configure(state="disabled")
        self._reasoning.configure(state="normal")
        self._reasoning.delete("1.0", "end")
        self._reasoning.configure(state="disabled")
        self._reasoning.pack_forget()

        self._mode.configure(
            text=_MODE_LABELS.get(event.get("mode", "hint"), _MODE_LABELS["hint"])
        )
        self._body_streamed = False
        self._set_streaming(True)
        self._show(event.get("x"), event.get("y"))

    def _recolor_tree(self, widget, c: dict) -> None:
        try:
            widget.configure(bg=c["surface"])
        except Exception:  # noqa: BLE001 — Text widgets are recoloured explicitly
            pass
        for child in widget.winfo_children():
            self._recolor_tree(child, c)

    def _start_notice(self, event: dict) -> None:
        """Small transient message (e.g. 「未检测到选中文字」), auto-closes."""
        theme_name = event.get("theme") if event.get("theme") in THEMES else "dark"
        c = THEMES[theme_name]
        self._theme_name = theme_name
        self._reset_after_jobs()

        self.card.configure(bg=c["border"])
        for child in self.card.winfo_children():
            self._recolor_tree(child, c)
        self._title.configure(fg=c["dim"])
        self._status.configure(text="")
        self._mode.configure(text=event.get("message", ""), fg=c["text"])
        self._footer.configure(text="")
        self._reasoning.pack_forget()
        self._body.configure(state="normal", fg=c["text"])
        self._body.delete("1.0", "end")
        self._body.configure(state="disabled")
        self._body_streamed = False
        self._set_streaming(False)
        self._status.configure(text="")
        self._show(event.get("x"), event.get("y"))
        self._after_ids.append(
            self._root.after(1500, lambda: self.handle({"type": "close"}))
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
            _prevent_focus(hwnd or self.card.winfo_id())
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
            self._reasoning.pack(fill="x", padx=2, before=self._body)

    def _append(self, widget, text: str) -> None:
        if not text:
            return
        if widget is self._body:
            self._body_streamed = True
        widget.configure(state="normal")
        widget.insert("end", text)
        widget.see("end")
        widget.configure(state="disabled")

    def _set_streaming(self, on: bool) -> None:
        self._streaming = on
        if on:
            self._spin()
        elif self._body_streamed:
            self._status.configure(text="✓")

    def _spin(self) -> None:
        if not self._streaming:
            return
        self._status.configure(
            text=_SPINNER_FRAMES[self._spinner_i % len(_SPINNER_FRAMES)]
        )
        self._spinner_i += 1
        self._after_ids.append(self._root.after(90, self._spin))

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
