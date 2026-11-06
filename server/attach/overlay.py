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
import math
import queue
import threading
import time
from pathlib import Path

from .colors import TRANSPARENT_KEY as _TRANSPARENT_KEY, blend as _blend
from .layered import LayeredBallWindow, layered_size, layered_windows_supported, margin_px
from .packs import DEFAULT_PACK_ID, PackContext, available as available_packs, get_pack
from .render import get_rgba_renderer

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

# Context-source wording, shared by the ball tooltip and the right-click menu.
_CONTEXT_LABELS = {
    "selection": "选中文字",
    "cursor": "光标前文字",
    "document": "全文",
}
# Compact variants for the card chip (single small-font line).
_CARD_CONTEXT_LABELS = {
    "selection": "选中",
    "cursor": "光标前",
    "document": "全文",
}

# Card geometry persistence: where the user put the card and how big they
# dragged it survives restarts, so every prediction opens in the same spot.
_CARD_STATE_FILE = "attach_card.json"
_CARD_MIN_W, _CARD_MIN_H = 340, 180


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
        # Called when the card is dismissed (Esc / ✕ / notice timeout). The
        # worker uses it to abort an in-flight generation, so closing the card
        # actually stops the token spend instead of only hiding the window.
        self.on_close = None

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
        pack: str | None = None, attach_enabled: bool | None = None,
        intensity: float | None = None, glitch: bool | None = None,
        renderer: str | None = None, glow: float | None = None,
    ) -> None:
        event = {"type": "ball_show" if visible else "ball_hide", "theme": theme}
        if size is not None:
            event["size"] = size
        if mode is not None:
            event["mode"] = mode
        if context is not None:
            event["context"] = context
        if pack is not None:
            event["pack"] = pack
        if attach_enabled is not None:
            event["attach_enabled"] = attach_enabled
        if intensity is not None:
            event["intensity"] = intensity
        if glitch is not None:
            event["glitch"] = glitch
        if renderer is not None:
            event["renderer"] = renderer
        if glow is not None:
            event["glow"] = glow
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
        def _fire_card_close() -> None:
            if self.on_close is None:
                return
            try:
                self.on_close()
            except Exception:  # noqa: BLE001 — a close hint must never crash the UI
                logger.exception("挂载运行关闭回调失败")

        card = _Card(root, enqueue=self._queue.put, on_close=_fire_card_close)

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

    def __init__(self, root, enqueue, on_close=None) -> None:
        import tkinter as tk
        from tkinter import font as tkfont

        self._root = root
        self._enqueue = enqueue  # thread-safe: puts into the controller queue
        self._on_close = on_close
        self._visible = False
        self._esc_handle = None
        self._after_ids: list = []
        self._spinner_i = 0
        self._streaming = False
        self._body_streamed = False
        self._theme_name = "dark"
        self._blink_on = True
        # Remembered geometry (pixels). Pinned on every show so the window
        # does not resize itself when the reasoning block appears mid-stream.
        state = _load_card_state()
        self._state = state
        self._w = state["w"] if state else None
        self._h = state["h"] if state else None
        self._drag_offset = (0, 0)
        self._drag_moved = False
        self._resize_origin = None
        self._resize_limit = None
        self._resized = False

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
        footer_row = tk.Frame(outer, bg=outer["bg"])
        footer_row.pack(fill="x", padx=10, pady=(4, 7))
        self._footer_row = footer_row
        self._footer = tk.Label(
            footer_row, text="", bg=outer["bg"], fg=THEMES["dark"]["faint"],
            font=(ui_font.actual("family"), 8), anchor="w",
        )
        self._footer.pack(side="left", fill="x", expand=True)
        # Bottom-right grip: the only resize affordance. A tiny ◢ in the
        # footer keeps it discoverable without adding chrome.
        self._grip = tk.Label(
            footer_row, text="◢", bg=outer["bg"], fg=THEMES["dark"]["faint"],
            font=(ui_font.actual("family"), 8), cursor="size_nw_se", padx=2,
        )
        self._grip.pack(side="right")

        # Dragging: grab anywhere on the title bar; the grip resizes.
        for widget in (titlebar, self._title, self._status):
            widget.bind("<Button-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_move)
            widget.bind("<ButtonRelease-1>", self._drag_end)
        self._grip.bind("<Button-1>", self._resize_start)
        self._grip.bind("<B1-Motion>", self._resize_move)
        self._grip.bind("<ButtonRelease-1>", self._resize_end)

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
        self._drag_moved = False

    def _drag_move(self, event) -> None:
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self._drag_moved = True
        self._place(x, y)

    def _drag_end(self, _event) -> None:
        """Persist the drop position — the next prediction opens here."""
        if getattr(self, "_drag_moved", False):
            self._save_geometry()

    # ── Resizing (bottom-right grip) ─────────────────────────────────────

    def _resize_start(self, event) -> None:
        vx, vy, vw, vh = _virtual_screen_bounds(self.card)
        x, y = self.card.winfo_x(), self.card.winfo_y()
        self._resize_origin = (event.x_root, event.y_root, self._w, self._h)
        self._resized = False
        # The window may grow until it touches the screen edge, never beyond.
        self._resize_limit = (max(_CARD_MIN_W, vx + vw - x), max(_CARD_MIN_H, vy + vh - y))

    def _resize_move(self, event) -> None:
        if self._resize_origin is None:
            return
        ox, oy, ow, oh = self._resize_origin
        max_w, max_h = self._resize_limit or (self._w, self._h)
        w = max(_CARD_MIN_W, min(ow + event.x_root - ox, max_w))
        h = max(_CARD_MIN_H, min(oh + event.y_root - oy, max_h))
        self._resized = (int(w), int(h)) != (self._w, self._h)
        self._w, self._h = int(w), int(h)
        self.card.geometry(f"{self._w}x{self._h}")

    def _resize_end(self, _event) -> None:
        self._resize_origin = None
        if getattr(self, "_resized", False):
            self._save_geometry()

    def _save_geometry(self) -> None:
        # _w/_h are pinned on show; fall back to the live values defensively.
        w = self._w or self.card.winfo_width()
        h = self._h or self.card.winfo_height()
        _save_card_state(self.card.winfo_x(), self.card.winfo_y(), w, h)
        self._state = {
            "x": self.card.winfo_x(), "y": self.card.winfo_y(),
            "w": w, "h": h,
        }

    def _place(self, x: int, y: int) -> None:
        """Position the card, clamped to the *virtual* screen (all monitors)."""
        w = self._w or max(self.card.winfo_width(), 420)
        h = self._h or max(self.card.winfo_height(), 240)
        vx, vy, vw, vh = _virtual_screen_bounds(self.card)
        px, py = _clamp_rect(x, y, w, h, vx, vy, vw, vh)
        self.card.geometry(f"+{px}+{py}")

    # ── Event handling ───────────────────────────────────────────────────

    def handle(self, event: dict) -> None:
        kind = event.get("type", "")
        if kind == "close":
            self._hide()
            # A notice's own timeout is not a user dismissal — do not let it
            # abort a generation that is still streaming.
            if not event.get("silent"):
                self._notify_close()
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
            self._show_usage(event.get("usage"))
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

    def _show_usage(self, usage: dict | None) -> None:
        """Append the token-usage summary to the footer. The save note
        usually landed just before (saved → done), so join with a separator
        and keep the footer's existing colour; on an empty footer the
        summary stands alone in faint."""
        if not usage:
            return
        prompt = usage.get("prompt_tokens", 0)
        completion = usage.get("completion_tokens", 0)
        hit = usage.get("cache_hit_tokens", 0)
        miss = usage.get("cache_miss_tokens", 0)
        parts = []
        if prompt:
            parts.append(f"↑{prompt}")
        if completion:
            parts.append(f"↓{completion}")
        total_prompt = hit + miss
        if total_prompt:
            parts.append(f"⚡{round(hit / total_prompt * 100)}%")
        if not parts:
            return
        current = self._footer.cget("text")
        sep = " · " if current else ""
        fg = self._footer.cget("fg") if current else THEMES[self._theme_name]["faint"]
        self._footer.configure(text=f"{current}{sep}{' '.join(parts)}", fg=fg)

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

        mode_label = _MODE_LABELS.get(event.get("mode", "hint"), _MODE_LABELS["hint"])
        ctx_label = _CARD_CONTEXT_LABELS.get(event.get("context", ""), "")
        self._chip.configure(text=f"{mode_label} · {ctx_label}" if ctx_label else mode_label)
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
        self._footer_row.configure(bg=c["surface"])
        self._footer.configure(bg=c["surface"])
        self._grip.configure(bg=c["surface"], fg=c["faint"])

    def _notify_close(self) -> None:
        """Tell the worker the card was dismissed, so a running stream can be
        aborted (closing the card must stop the token spend, not just hide)."""
        if self._on_close is None:
            return
        try:
            self._on_close()
        except Exception:  # noqa: BLE001 — the worker guards itself again
            logger.exception("挂载运行关闭通知失败")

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
            self._root.after(3000, lambda: self.handle({"type": "close", "silent": True}))
        )

    def _show(self, x: int | None = None, y: int | None = None) -> None:
        was_visible = self._visible
        if not was_visible:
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
        # Pin the size explicitly. Otherwise the window grows on its own the
        # moment the reasoning block packs, which yanks the card around while
        # the user is reading.
        if self._w is None or self._h is None:
            self._w = max(_CARD_MIN_W, self.card.winfo_reqwidth())
            self._h = max(_CARD_MIN_H, self.card.winfo_reqheight())
        self.card.geometry(f"{self._w}x{self._h}")

        if x is not None and y is not None:
            px, py = x, y
        elif was_visible:
            # Re-triggered while open: stay where the user put it.
            px, py = self.card.winfo_x(), self.card.winfo_y()
        elif self._state is not None:
            # Remembered spot from the last session.
            px, py = self._state["x"], self._state["y"]
        else:
            px, py = self.card.winfo_pointerx() + 16, self.card.winfo_pointery() + 16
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


# Default diameter and the presets the ball's own wheel/menu cycle through.
# The web panels expose the whole range as a slider; these are the quick picks.
# The artwork fills the window, so the icon reads noticeably larger than the
# diameter suggests.
_BALL_SIZE = 72
_BALL_PRESETS = (40, 56, 72, 96, 128, 160, 192, 256)
# Ball diameter bounds — the config field validates the same range.
_BALL_MIN_SIZE = 32
_BALL_MAX_SIZE = 256
_BALL_DRAG_THRESHOLD = 4
# A1 hybrid (upgrade M2): in "auto" the ball paints through a Win32 layered
# window (true alpha) while this Tk window stays the input layer. The visual
# window is larger than the hit window — ``pad`` stage units (of the 160-unit
# stage) of transparent margin per side host the halo field / pulse overflow.
_BALL_PAD = 40.0
# Opaque hit-disc colour for the input layer in RGBA mode. The art covers it
# entirely, so only the silhouette matters — the lash navy blends in.
_BALL_HIT_COLOR = "#2b3388"
# Hover this long before the usage tooltip pops up.
_BALL_TIP_DELAY_MS = 600
# The quit double-confirmation popup dismisses itself after this long.
_BALL_QUIT_TIMEOUT_MS = 8000
# The usage line under the status line in the hover tooltip. The first line
# (mode / context / size / animation pack) is rebuilt at show time.
_BALL_TIP_HOWTO = "单击 预测 · 滚轮 调大小 · 拖动 换位 · 右键 菜单"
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


def _clamp_rect(
    x: int, y: int, w: int, h: int, vx: int, vy: int, vw: int, vh: int
) -> tuple[int, int]:
    """Keep a ``w``×``h`` window fully inside the screen rectangle. A screen
    smaller than the window pins it to the screen origin."""
    right = vx + max(0, vw - w)
    bottom = vy + max(0, vh - h)
    return max(vx, min(x, right)), max(vy, min(y, bottom))


def _clamp_into_bounds(
    x: int, y: int, size: int, vx: int, vy: int, vw: int, vh: int
) -> tuple[int, int]:
    """Square-window convenience wrapper around :func:`_clamp_rect`."""
    return _clamp_rect(x, y, size, size, vx, vy, vw, vh)


# ── Launcher animation timing ──────────────────────────────────────────────
# Blinking, retuned to the reference (upgrade M3): the eye-flicker runs
# 155–255 ms at random (3–4 frames at 60 ms) every 1.75–3.6 s (29–60 frames).
_BALL_BLINK_CLOSED_FRAMES = 3
_BALL_BLINK_CLOSED_MAX = 4
_BALL_BLINK_OPEN_FRAMES = (29, 60)
# Animation cadence — one frame per tick, only while the ball is visible.
_BALL_ANIM_MS = 60


def _state_file(name: str) -> Path | None:
    """A writable-root file used to persist the overlays' own geometry."""
    try:
        import runtime

        return Path(runtime.writable_root()) / name
    except Exception:  # noqa: BLE001 — persistence is optional
        return None


def _ball_position_file() -> Path | None:
    return _state_file("attach_ball.json")


def _card_state_file() -> Path | None:
    return _state_file(_CARD_STATE_FILE)


def _load_card_state() -> dict | None:
    """Last card geometry ``{x, y, w, h}``, or None when never dragged."""
    f = _card_state_file()
    if f is None or not f.exists():
        return None
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        x, y, w, h = (int(data[k]) for k in ("x", "y", "w", "h"))
    except Exception:  # noqa: BLE001 — corrupt file → natural size at cursor
        return None
    return {
        "x": x,
        "y": y,
        # A stale file from an older layout must not shrink the card into
        # unusable territory.
        "w": max(_CARD_MIN_W, w),
        "h": max(_CARD_MIN_H, h),
    }


def _save_card_state(x: int, y: int, w: int, h: int) -> None:
    f = _card_state_file()
    if f is None:
        return
    try:
        f.write_text(
            json.dumps({"x": int(x), "y": int(y), "w": int(w), "h": int(h)}),
            encoding="utf-8",
        )
    except Exception:  # noqa: BLE001 — geometry memory is a convenience
        pass


def _normalize_renderer(value) -> str:
    """Config value → renderer mode; anything unknown reads as "auto"."""
    mode = str(value or "").strip().lower()
    return mode if mode in ("auto", "tk") else "auto"


class _Ball:
    """Small always-on-top launcher: an animated icon.

    Click (no drag) fires the prediction pipeline; dragging moves the icon
    and persists its position to ``<writable_root>/attach_ball.json``. The
    window is non-activating like the card, so clicking it never steals
    focus from the editor. Hovering brightens/glows the icon and, after a
    short pause, pops a usage tooltip; while a prediction runs the pack
    animates its busy state (faster motion, particles).

    The artwork is a swappable animation pack (``attach.packs``): the ball owns
    the window, ticker and interaction state, the pack only paints frames.

    Right-click opens a cascading quick-config menu (模式 / 上下文 / 动画 /
    大小 / 配色 / 关闭挂载 / 退出): choices go through ``on_config`` — the worker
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
        self._hover_t = 0.0  # animated 0→1 while hovered (body tint tween)
        self._hover_tween: str | None = None
        self._pressed = False
        self._theme_name = "dark"
        self._mode = "hint"
        self._context = "selection"
        # Active animation pack id (resolved against the registry at draw time,
        # so an unknown/stale config value safely falls back to the default).
        self._pack_id = DEFAULT_PACK_ID
        # Animation intensity 0.4×–1.6× (clock multiplier) and the fault/glitch
        # switch. Both hot-reload from config; unknown values fall back.
        self._intensity = 1.0
        self._glitch = True
        # Whether 挂载运行 (global hook) is on; the icon itself is independent,
        # and the menu only offers "关闭挂载运行" when there is a hook to close.
        self._attach_enabled = False
        # Icon renderer: "auto" prefers the true-alpha layered window when the
        # pack ships an RGBA backend and Windows can host one; "tk" forces the
        # 0.3.7 colour-key renderer. ``_layered_failed`` latches any setup
        # failure so a broken path falls back for the session instead of
        # retrying (and logging) on every frame.
        self._renderer_mode = "auto"
        self._layered = None          # LayeredBallWindow | None
        self._rgba = None             # the pack's RGBA renderer instance
        self._layered_key = None      # (pack_id, size, glow) the pair was built for
        self._layered_failed = False
        # Halo glow strength 0–2× (config attach_ball_glow): scales the
        # RGBA renderer's background glow field and rim glow. The Tk path
        # ignores it — there is no alpha to glow with.
        self._glow = 1.0
        # Last known top-left of the hit window: geometry() applies lazily,
        # and the visual window must never lag a frame behind a drag.
        self._pos = (0, 0)
        # Whether the Tk canvas currently shows the flat hit disc (RGBA mode)
        # instead of the colour-key artwork — repaint it only on switches.
        self._hit_painted = False
        self._tip = None
        self._tip_label = None
        self._tip_after: str | None = None
        self._quit_win = None
        self._quit_after: str | None = None
        # Idle animation: a frame ticker drives the tail wag / bob / blink.
        self._anim_phase = 0.0
        # Monotonic seconds since the launcher appeared. ``phase`` wraps every
        # few seconds; packs with longer cycles (rotating lashes, pulse waves,
        # glitch schedulers) use this instead so they never jump on a wrap.
        self._anim_clock = 0.0
        self._anim_clock_at = time.monotonic()
        # When the busy state last flipped, so packs can play a short
        # transition glitch (the reference does this on every expression
        # change). Initialised in the past so startup draws no transition.
        self._busy_changed_at = time.monotonic() - 999.0
        self._anim_after: str | None = None
        self._blinking = 0
        self._blink_in = 90
        self._blink_seed = 0
        # Mouse-wheel resize persists through on_config; debounced so a rapid
        # scroll writes the config file once instead of once per notch.
        self._size_save_after: str | None = None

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
        # Wheel over the ball cycles S/M/L — the fastest way to size it without
        # opening a menu. Also bound on the toplevel: on some Windows Tk builds
        # the wheel event is delivered there rather than to the canvas.
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.win.bind("<MouseWheel>", self._wheel)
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
            "attach_ball_pack": tk.StringVar(self.win, self._pack_id),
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
        # Resizing a Tk canvas keeps its items: the hit disc would stay at the
        # old diameter (a stale navy blob through the art's transparent
        # margin) until something repainted it — force the repaint.
        self._hit_painted = False
        self._place_clamped()
        self._draw()
        # A visible tooltip shows the diameter; keep it truthful.
        if self._tip is not None and self._tip.winfo_ismapped():
            self._show_tip()

    def _draw(self) -> None:
        """Paint one frame.

        "auto" + an RGBA-capable pack + Windows: the true-alpha frame goes to
        the layered window and this Tk window keeps only the opaque hit disc.
        Anything else (mode "tk", non-Windows, no Pillow, a failed layered
        window, a Tk-only pack) falls back to the 0.3.7 colour-key renderer.
        """
        pack = get_pack(self._pack_id)
        ctx = PackContext(
            canvas=self.canvas,
            size=self._size,
            palette=THEMES[self._theme_name],
            theme=self._theme_name,
            phase=self._anim_phase,
            busy=self._busy,
            hover=self._hover_t,
            pressed=self._pressed,
            blinking=self._blinking > 0,
            clock=self._anim_clock,
            state_age=time.monotonic() - self._busy_changed_at,
            intensity=self._intensity,
            glitch=self._glitch,
        )
        if self._use_rgba(pack) and self._ensure_layered(pack):
            image = self._render_rgba_frame(pack, ctx)
            if image is not None:
                if not self._hit_painted:
                    self._draw_hit_shape()
                    self._hit_painted = True
                self._push_layered(image)
                return
            # The renderer balked (unexpected): latch the fallback instead of
            # logging a stack trace on every animation frame.
            self._layered_failed = True
            self._teardown_layered()
        self._teardown_layered()
        self._hit_painted = False
        self._draw_tk(ctx, pack)

    def _draw_tk(self, ctx: PackContext, pack) -> None:
        """The 0.3.7 colour-key path: the pack paints straight onto Tk."""
        self.canvas.delete("all")
        pack.draw(ctx)

    def _use_rgba(self, pack) -> bool:
        """True when this frame should go through the layered window."""
        return (
            self._renderer_mode == "auto"
            and not self._layered_failed
            and layered_windows_supported()
            and get_rgba_renderer(pack.id) is not None
        )

    def _ensure_layered(self, pack) -> bool:
        """Create (or re-create after a pack/size/glow change) the pair."""
        key = (pack.id, self._size, self._glow)
        if self._layered is not None and self._layered_key == key:
            return True
        self._teardown_layered()
        try:
            factory = get_rgba_renderer(pack.id)
            if factory is None:
                return False
            owner = self.win.winfo_id()
            try:
                import ctypes

                owner = ctypes.windll.user32.GetParent(owner) or owner
            except Exception:  # noqa: BLE001 — non-Windows never gets here
                pass
            # The renderer draws the stage with the same transparent pad the
            # visual window shows, so its output IS the window content (same
            # px-per-stage-unit as the Tk path — only the margin grows).
            visual = layered_size(self._size, _BALL_PAD)
            self._rgba = factory(
                visual, supersample=2, pad=_BALL_PAD, glow=self._glow,
            )
            self._layered = LayeredBallWindow(owner, visual, pad=_BALL_PAD)
            self._layered_key = key
            m = margin_px(self._size, _BALL_PAD)
            self._layered.move(self._pos[0] - m, self._pos[1] - m)
            return True
        except Exception:  # noqa: BLE001 — any Win32 hiccup → Tk fallback
            logger.exception("分层窗口创建失败，悬浮球回落 Tk 渲染")
            self._layered_failed = True
            self._teardown_layered()
            return False

    def _teardown_layered(self) -> None:
        """Drop the visual pair (no-op when already on the Tk path)."""
        if self._layered is not None:
            self._layered.close()
            self._layered = None
        self._rgba = None
        self._layered_key = None

    def _render_rgba_frame(self, pack, ctx: PackContext):
        """PackContext → RGBA image via the pack's bridge; None on failure."""
        try:
            return pack.render_rgba(ctx, self._rgba)
        except Exception:  # noqa: BLE001 — one bad frame must not kill the icon
            logger.exception("RGBA 渲染失败，悬浮球回落 Tk 渲染")
            self._layered_failed = True
            self._teardown_layered()
            return None

    def _push_layered(self, image) -> None:
        """Send the frame to the layered window, centred on the hit window."""
        m = margin_px(self._size, _BALL_PAD)
        self._layered.push(image, self._pos[0] - m, self._pos[1] - m)
        self._layered.show()

    def _draw_hit_shape(self) -> None:
        """The input layer's opaque silhouette for the RGBA path.

        The layered window is click-through, so this disc is what the mouse
        actually lands on. The artwork hides it completely — only its outline
        decides where clicks work, matching the colour-key window's behaviour
        (translucent halo / pulse pixels never captured clicks either). The
        radius keeps a 5 % margin under the art disc so the pressed zoom
        (0.965×) never lets the navy backing peek out at the rim.
        """
        self.canvas.delete("all")
        pack = get_pack(self._pack_id)
        radius = getattr(pack, "hit_radius", 0.5) * 0.95 * self._size
        self.canvas.create_oval(
            self._size / 2 - radius, self._size / 2 - radius,
            self._size / 2 + radius, self._size / 2 + radius,
            fill=_BALL_HIT_COLOR, outline="",
        )

    # ── Idle animation ───────────────────────────────────────────────────

    def _start_anim(self) -> None:
        """Start the frame ticker if it is not already running."""
        if self._anim_after is None:
            self._anim_after = self._root.after(_BALL_ANIM_MS, self._tick)

    def _stop_anim(self) -> None:
        if self._anim_after is not None:
            try:
                self._root.after_cancel(self._anim_after)
            except Exception:  # noqa: BLE001 — already fired
                pass
            self._anim_after = None

    def _tick(self) -> None:
        self._anim_after = None
        if not self._visible:
            return
        # Busy swims faster: the tail speed doubles and bubbles start. The
        # intensity setting scales both the fast phase and the slow clock, so
        # every cycle (breathing, lashes, pulse, fault scheduler) stays in sync.
        speed = self._intensity
        self._anim_phase = (
            self._anim_phase + (0.28 if self._busy else 0.13) * speed
        ) % (2 * math.pi)
        # Advance the monotonic clock by the real elapsed time (clamped so a
        # blocked mainloop or a long hide cannot teleport the animation).
        now = time.monotonic()
        self._anim_clock += min(0.25, max(0.0, now - self._anim_clock_at)) * speed
        self._anim_clock_at = now
        self._tick_blink()
        self._draw()
        self._anim_after = self._root.after(_BALL_ANIM_MS, self._tick)

    def _tick_blink(self) -> None:
        """Eye flicker: a 3–4 frame wash every 1.75–3.6 s (reference timing)."""
        if self._blinking > 0:
            self._blinking -= 1
            return
        self._blink_in -= 1
        if self._blink_in <= 0:
            self._blinking = (
                _BALL_BLINK_CLOSED_FRAMES + (self._blink_seed % 2)
            )
            low, high = _BALL_BLINK_OPEN_FRAMES
            self._blink_in = low + (self._blink_seed % (high - low))
            self._blink_seed += 17

    # ── Mouse-wheel resize ───────────────────────────────────────────────

    def _size_label(self) -> str:
        """Human label for the current diameter (preset name, else raw px)."""
        preset = self._BALL_SIZE_LABELS.get(self._size)
        return f"{preset} {self._size}" if preset else f"{self._size}px"

    def _tip_text(self) -> str:
        """Tooltip: live mode / context / size / pack above the usage hints,
        so the current configuration is readable without opening the menu."""
        mode = _MODE_LABELS.get(self._mode, _MODE_LABELS["hint"])
        ctx = _CONTEXT_LABELS.get(self._context, "")
        pack = get_pack(self._pack_id).label
        head = f"{mode} · {ctx} · {self._size_label()} · {pack}" if ctx else (
            f"{mode} · {self._size_label()} · {pack}"
        )
        return f"{head}\n{_BALL_TIP_HOWTO}"

    def _wheel(self, event) -> str:
        """Wheel up/down steps through the S/M/L presets (the menu's and the
        quick panel's three sizes, so the picked one is always shown active)."""
        delta = getattr(event, "delta", 0)
        if not delta:
            return "break"
        idx = min(
            range(len(_BALL_PRESETS)),
            key=lambda i: abs(_BALL_PRESETS[i] - self._size),
        )
        idx = max(0, min(len(_BALL_PRESETS) - 1, idx + (1 if delta > 0 else -1)))
        new_size = _BALL_PRESETS[idx]
        if new_size == self._size:
            return "break"
        self._apply_size(new_size)
        self._menu_vars["attach_ball_size"].set(str(new_size))
        if self._tip is not None and self._tip.winfo_ismapped():
            self._show_tip()  # refresh the label and re-anchor to the new size
        self._schedule_size_save()
        return "break"

    def _schedule_size_save(self) -> None:
        if self._size_save_after is not None:
            try:
                self._root.after_cancel(self._size_save_after)
            except Exception:  # noqa: BLE001 — already fired
                pass
        self._size_save_after = self._root.after(450, self._save_size)

    def _save_size(self) -> None:
        self._size_save_after = None
        if self._on_config is None:
            return
        try:
            self._on_config({"attach_ball_size": self._size})
        except Exception:  # noqa: BLE001 — a wheel tweak must never crash
            logger.exception("悬浮球滚轮调大小保存失败")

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
        self._tip_label.configure(text=self._tip_text(), bg=c["surface"], fg=c["dim"])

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
            if event.get("context") in self._MENU_CONTEXT_LABELS:
                self._context = event["context"]
            if event.get("pack"):
                resolved = get_pack(event["pack"]).id
                if resolved != self._pack_id:
                    self._pack_id = resolved
                    # A different pack can have a different click silhouette.
                    self._hit_painted = False
            if event.get("attach_enabled") is not None:
                self._attach_enabled = bool(event["attach_enabled"])
            if event.get("intensity") is not None:
                try:
                    self._intensity = max(0.4, min(1.6, float(event["intensity"])))
                except (TypeError, ValueError):
                    self._intensity = 1.0
            if event.get("glitch") is not None:
                self._glitch = bool(event["glitch"])
            if event.get("renderer"):
                normalized = _normalize_renderer(event["renderer"])
                if normalized != self._renderer_mode:
                    self._renderer_mode = normalized
                    # An explicit switch is also a retry for a path that
                    # failed earlier in this session.
                    self._layered_failed = False
                    self._teardown_layered()
            if event.get("glow") is not None:
                try:
                    self._glow = max(0.0, min(2.0, float(event["glow"])))
                except (TypeError, ValueError):
                    self._glow = 1.0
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
            new_busy = event.get("state") == "busy"
            if new_busy != self._busy:
                # Packs use this to play the reference's transition glitch.
                self._busy_changed_at = time.monotonic()
            self._busy = new_busy
            if self._busy:
                self._cancel_tip()
            self._draw()
        elif kind == "ball_click":
            self._on_click()

    # ── Right-click quick-config menu ────────────────────────────────────

    _MENU_CONTEXT_LABELS = {
        "selection": "选中的文字",
        "cursor": "光标前文字",
        "document": "当前文档全文",
    }
    _BALL_SIZE_LABELS = {
        40: "迷你", 56: "小", 72: "中", 96: "大",
        128: "特大", 160: "超大", 192: "巨大", 256: "最大",
    }
    _THEME_LABELS = {"dark": "暗色", "light": "亮色"}

    def _pack_labels(self) -> dict[str, str]:
        """id → menu label for the registered animation packs."""
        return {info.id: info.label for info in available_packs()}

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
            ("上下文", "attach_context", self._MENU_CONTEXT_LABELS),
            ("动画", "attach_ball_pack", self._pack_labels()),
            ("大小", "attach_ball_size", self._BALL_SIZE_LABELS),
            ("配色", "attach_theme", self._THEME_LABELS),
        )
        current = {
            "attach_mode": self._mode,
            "attach_context": self._context,
            "attach_ball_pack": self._pack_id,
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
            label="🫥 隐藏图标", **style, command=self._hide_icon,
        )
        if self._attach_enabled:
            # The icon is independent: this only stops the global hook, the
            # icon stays. With the hook already off there is nothing to close.
            menu.add_command(
                label="🔒 关闭挂载运行（图标保留）", **style,
                command=self._disable_attach,
            )
        menu.add_command(
            label="⏻ 退出 NextFrame…", **style,
            command=lambda: self._enqueue({"type": "ball_quit_request"}),
        )

    def _hide_icon(self) -> None:
        """Hide the launcher icon (config is the source of truth, so it stays
        hidden after a restart until re-enabled)."""
        if self._on_config is not None:
            self._on_config({"attach_ball_enabled": False})
        self._enqueue({
            "type": "notice",
            "message": "图标已隐藏 · 状态栏 🐟 / 设置面板「显示悬浮图标」可重新显示",
            "theme": self._theme_name,
        })

    def _disable_attach(self) -> None:
        """Turn the global hook off: patch → save → hot-reload removes the
        hotkey; the icon stays visible. A notice points the way back."""
        if self._on_config is not None:
            self._on_config({"attach_enabled": False})
        self._enqueue({
            "type": "notice",
            "message": "挂载运行已关闭 · 图标仍保留；设置 → 🪝 挂载运行 可重新开启",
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
        # A lingering tooltip would sit on top of the menu (topmost windows
        # keep their z-order), so drop it first.
        self._cancel_tip()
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
        if not self._visible:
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
        if self._layered is not None:
            self._layered.show()
        # The icon only animates while it is on screen.
        self._start_anim()

    def _hide(self) -> None:
        self._cancel_tip()
        self._cancel_quit_confirm()
        self._stop_anim()
        if self._layered is not None:
            self._layered.hide()
        if self._visible:
            self.win.withdraw()
            self._visible = False

    def _default_position(self) -> tuple[int, int]:
        vx, vy, vw, vh = _virtual_screen_bounds(self.win)
        return vx + vw - self._size - 24, vy + vh // 2 - self._size // 2

    def _place(self, x: int, y: int) -> None:
        self.win.geometry(f"+{x}+{y}")
        self._pos = (int(x), int(y))
        if self._layered is not None:
            m = margin_px(self._size, _BALL_PAD)
            self._layered.move(x - m, y - m)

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
