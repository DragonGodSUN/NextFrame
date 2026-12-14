"""挂载运行 (attach) worker — global hotkey listener and trigger pipeline.

One module owns the whole lifecycle:

  ``start`` / ``reload_config`` / ``stop``
      Install, re-install (hotkey changed) or remove the global hotkey.
  ``note_web_trigger``
      Called by a middleware for every in-app hint/generate request, so the
      pipeline can yield: when the user presses F2 while the web UI is
      focused, the app already shows a hint card and the global hook must
      stay out of the way (站内让位).
  ``trigger_now``
      Programmatic trigger — the /api/attach/trigger endpoint and tests.

The pipeline thread never blocks the listener: the hotkey callback only
flips a busy flag and spawns a daemon thread.
"""

import asyncio
import logging
import sys
import threading
import time

from models.config import ConfigData
from services.config_service import load_config, save_config
from services.llm_client import LLMClient, LLMError
from services.prompt_service import get_prompt
from services.settings_service import build_settings_prefix, load_settings

from .capture import CAPTURE_MODES, capture_for_mode
from .overlay import OverlayController

logger = logging.getLogger(__name__)

# How long after an in-app hint/generate request the global hook stands down.
WEB_TRIGGER_WINDOW = 2.0
# Small pause before the yield check, so a web request fired by the very same
# F2 press has time to reach the middleware first.
PRE_CAPTURE_PAUSE = 0.15

_DEFAULT_HOTKEY = "f2"


class _State:
    """All mutable module state, guarded by ``lock`` where it matters."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        # "enabled" = the global hotkey (挂载运行); "icon_enabled" = the
        # floating launcher icon. They are independent features sharing the
        # overlay thread, so the icon can stay on while the hook is off.
        self.enabled = False
        self.icon_enabled = False
        self.hotkey: str | None = None
        self.hotkey_handle = None
        self.busy = False
        # Set by a dismiss/cancel request (card closed, ball clicked while
        # busy, feature turned off). The streaming loop checks it after every
        # chunk so a cancelled run stops spending tokens instead of only
        # hiding the card.
        self.cancel = threading.Event()
        self.last_web_trigger = 0.0
        # In-app (web) predictions currently streaming. They share the icon's
        # busy animation with the mount-run pipeline.
        self.web_predictions = 0
        self._ball_state = "idle"
        self.overlay = OverlayController()


_state = _State()


# ── Web-trigger bookkeeping (called from the middleware) ────────────────────

def note_web_trigger() -> None:
    """Record that the web UI just asked for a hint/generation."""
    with _state.lock:
        _state.last_web_trigger = time.monotonic()


# ── Yield heuristics ─────────────────────────────────────────────────────────

def _foreground_title() -> str:
    """Title of the foreground window ("" outside Windows or on failure)."""
    if sys.platform != "win32":
        return ""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value or ""
    except Exception:  # noqa: BLE001 — a heuristic must never raise
        return ""


# Titles that mean "the user is looking at NextFrame itself" — the in-app F2
# handler has (or will) fire, so the global hook must not add a second card.
# "frontend" covers tabs opened before the page title was renamed.
_WEB_TITLE_MARKERS = ("nextframe", "下一帧", "frontend")


def _foreground_is_web() -> bool:
    title = _foreground_title().lower()
    return any(marker in title for marker in _WEB_TITLE_MARKERS)


def should_yield(now: float | None = None) -> bool:
    """True when an in-app prediction is already (or was just) happening."""
    if now is None:
        now = time.monotonic()
    with _state.lock:
        recent_web = now - _state.last_web_trigger < WEB_TRIGGER_WINDOW
    return recent_web or _foreground_is_web()


# ── Hotkey management ────────────────────────────────────────────────────────

def _make_hook_handler(hotkey_name: str):
    """Per-keypress decision for single-key hotkeys: swallow the key and run
    the capture, or pass it through to the NextFrame web UI (站内让位 at the
    key level — the app under the caret never sees F2, which matters because
    e.g. Obsidian maps F2 to 「重命名」 and would hijack the capture)."""
    import keyboard as _kb

    def handler(event) -> bool:
        if event.event_type != _kb.KEY_DOWN or event.name != hotkey_name:
            return True
        if _foreground_is_web():
            return True
        _on_hotkey()
        return False

    return handler


def _register_hotkey(hotkey: str) -> bool:
    """(Re)install the global hotkey. Returns True on success.

    Single-key hotkeys go through a suppressing low-level hook: the key is
    swallowed for every app except the NextFrame web UI. Combos keep the
    library's own suppressed hotkey (suppression there is unconditional —
    an Alt-combo never means anything to the web app anyway).
    """
    remove = None
    try:
        import keyboard

        if "+" not in hotkey:
            remove = keyboard.hook(_make_hook_handler(hotkey.lower()), suppress=True)
        else:
            handle = keyboard.add_hotkey(hotkey, _on_hotkey, trigger_on_release=False)

            def remove(handle=handle):  # noqa: E731 — uniform teardown below
                keyboard.remove_hotkey(handle)
    except Exception as exc:  # noqa: BLE001 — no lib, no permission, bad combo
        logger.warning("挂载运行热键 %s 注册失败: %s", hotkey, exc)
        return False
    with _state.lock:
        if _state.hotkey_handle is not None:
            _remove_hotkey_locked()
        _state.hotkey = hotkey
        _state.hotkey_handle = remove
    logger.info("挂载运行热键已注册: %s", hotkey)
    return True


def _remove_hotkey_locked() -> None:
    """Remove the current hotkey. Caller holds ``_state.lock``."""
    handle, _state.hotkey_handle, _state.hotkey = _state.hotkey_handle, None, None
    if handle is None:
        return
    try:
        handle()
    except Exception:  # noqa: BLE001 — hook may already be gone
        pass


def _on_hotkey() -> None:
    """Runs inside the keyboard library's listener thread — keep it tiny."""
    cfg = load_config()
    if not cfg.attach_enabled:
        return
    _request_trigger(cfg, context=None)


# ── Lifecycle ────────────────────────────────────────────────────────────────

def start(cfg: ConfigData) -> None:
    """Start/refresh whatever is enabled: the icon and/or the global hotkey.

    The two features are independent — the overlay thread (card + icon) is
    started whenever the icon is enabled, even with 挂载运行 off, and the
    hotkey is installed and removed on its own. Idempotent.
    """
    _state.overlay.on_ball_trigger = trigger_from_ball
    _state.overlay.on_ball_config = apply_ball_config
    _state.overlay.on_quit = quit_from_ball
    _state.overlay.on_close = _cancel_from_card
    _state.overlay.ensure_started()

    if cfg.attach_enabled:
        with _state.lock:
            already = _state.hotkey == cfg.attach_hotkey and _state.hotkey_handle is not None
        if not already:
            _register_hotkey(cfg.attach_hotkey)
    else:
        # Turning the hook off must not take the icon with it.
        with _state.lock:
            _remove_hotkey_locked()

    _state.overlay.set_ball(
        cfg.attach_ball_enabled, cfg.attach_theme, cfg.attach_ball_size,
        cfg.attach_mode, cfg.attach_context, cfg.attach_ball_pack,
        cfg.attach_enabled, cfg.attach_ball_intensity, cfg.attach_ball_glitch,
        renderer=cfg.attach_ball_renderer, glow=cfg.attach_ball_glow,
    )
    with _state.lock:
        _state.enabled = cfg.attach_enabled
        _state.icon_enabled = cfg.attach_ball_enabled


def reload_config(cfg: ConfigData) -> None:
    """Apply a config save: each feature starts/stops on its own."""
    if cfg.attach_enabled or cfg.attach_ball_enabled:
        start(cfg)
    else:
        stop()


def stop() -> None:
    """Remove the hotkey, hide the icon and any open card. The overlay
    thread is a daemon — it dies with the process, so no explicit shutdown
    here."""
    with _state.lock:
        _remove_hotkey_locked()
        _state.enabled = False
        _state.icon_enabled = False
        # Turning the feature off mid-generation must stop the stream too,
        # or the tokens keep burning with no card in sight.
        _state.cancel.set()
    _state.overlay.set_ball(False)
    _state.overlay.close()


def status() -> dict:
    with _state.lock:
        return {
            "enabled": _state.enabled,
            "icon": _state.icon_enabled,
            "hotkey": _state.hotkey,
            "busy": _state.busy or _state.web_predictions > 0,
            "overlay": _state.overlay.available,
        }


# ── Triggering ───────────────────────────────────────────────────────────────

def _ball_state(state: str) -> None:
    try:
        _state.overlay.ball_state(state)
    except Exception:  # noqa: BLE001 — the ball is a best-effort indicator
        pass


def _sync_ball_state() -> None:
    """Drive the icon's busy animation from *any* prediction.

    A mount-run pipeline and in-app (web) hint/draft requests both count; the
    icon only receives a state change when the combined busy flag flips.
    """
    with _state.lock:
        active = _state.busy or _state.web_predictions > 0
        state = "busy" if active else "idle"
        if state == _state._ball_state:
            return
        _state._ball_state = state
    _ball_state(state)


def note_web_prediction_start() -> None:
    """An in-app hint/draft request just started streaming."""
    with _state.lock:
        _state.web_predictions += 1
    _sync_ball_state()


def note_web_prediction_end() -> None:
    """That request finished (or failed); release one busy slot."""
    with _state.lock:
        _state.web_predictions = max(0, _state.web_predictions - 1)
    _sync_ball_state()


def _request_trigger(cfg: ConfigData, *, context: str | None, force: bool = False) -> bool:
    """Accept a trigger if one is not already running. Returns acceptance.

    ``force`` skips the 站内让位 yield checks — used by the ball and the API,
    where the user acted on this feature explicitly rather than pressing the
    global hotkey while the web UI happens to be focused.
    """
    with _state.lock:
        if _state.busy:
            return False
        _state.busy = True
        _state.cancel.clear()
    _sync_ball_state()
    threading.Thread(
        target=_run_pipeline, args=(cfg, context, force), daemon=True, name="attach-run"
    ).start()
    return True


def cancel_current() -> bool:
    """Abort the running generation, if any. Returns whether one was running.

    The streaming loop polls ``_state.cancel`` after every chunk; the request
    body is closed with the generator, so the provider stops generating and
    the tokens are not spent. Nothing is written to the project or the scrap
    bin for a cancelled run.
    """
    with _state.lock:
        if not _state.busy:
            return False
        _state.cancel.set()
        return True


def _cancel_from_card() -> None:
    """The card was dismissed (Esc / ✕) — stop the stream behind it."""
    cancel_current()


def trigger_now(context: str | None = None) -> dict:
    """API entry point (设置面板「试一下」): fire the pipeline immediately,
    bypassing the yield guard — an explicit click is unambiguous intent."""
    cfg = load_config()
    if not cfg.attach_enabled:
        return {"status": "disabled"}
    accepted = _request_trigger(cfg, context=context, force=True)
    return {"status": "accepted" if accepted else "busy"}


def trigger_from_ball() -> dict:
    """Floating-icon click: start a prediction, or stop the running one.

    The icon is independent of 挂载运行: with the hook off there is nothing to
    capture the foreground text with, so the click explains how to enable it
    instead of silently doing nothing. While a prediction streams, clicking
    the icon cancels it (the natural "stop that" gesture)."""
    cfg = load_config()
    if not cfg.attach_enabled:
        _notify_overlay({
            "type": "notice",
            "message": "挂载运行未启用 · 开启后图标才能抓取前台文字\n设置 → 🪝 挂载运行，或点击状态栏 🐟",
            "theme": cfg.attach_theme,
        })
        return {"status": "disabled"}
    if cancel_current():
        _state.overlay.close()
        return {"status": "cancelled"}
    accepted = _request_trigger(cfg, context=None, force=True)
    return {"status": "accepted" if accepted else "busy"}


def apply_ball_config(patch: dict) -> None:
    """悬浮球右键菜单的快捷配置：persist the patch, then hot-reload — the
    exact path a settings-panel save takes, so hotkey/theme/ball refresh for
    free. Validation errors (config bounds) are swallowed into the log."""
    try:
        current = load_config()
        data = current.model_dump()
        data.update(patch)
        updated = ConfigData(**data)
        if updated == current:
            return
        save_config(updated)
        reload_config(updated)
        logger.info("悬浮球菜单更新配置: %s", patch)
    except Exception:  # noqa: BLE001 — a menu choice must never crash anything
        logger.exception("悬浮球菜单配置失败: %s", patch)


def _schedule_app_exit() -> None:
    """The real process exit, imported lazily: main already imports this
    package, so a top-level import would be circular."""
    from main import _schedule_exit

    _schedule_exit(0.6)


def quit_from_ball() -> None:
    """悬浮球「⏻ 退出」二次确认后的最终动作：shut the whole process down —
    same path as the status bar ⏻ button and /api/quit."""
    logger.info("悬浮球菜单触发退出")
    _schedule_app_exit()


def _notify_overlay(event: dict) -> None:
    try:
        _state.overlay.show(event)
    except Exception:  # noqa: BLE001 — the card is a best-effort view
        pass


def _usage_from_chunk(chunk) -> dict | None:
    """Terminal-chunk token usage for the card footer, or None when the
    provider reported nothing (the footer simply stays without numbers)."""
    if not (chunk.prompt_tokens or chunk.completion_tokens
            or chunk.cache_hit_tokens or chunk.cache_miss_tokens):
        return None
    return {
        "prompt_tokens": chunk.prompt_tokens,
        "completion_tokens": chunk.completion_tokens,
        "cache_hit_tokens": chunk.cache_hit_tokens,
        "cache_miss_tokens": chunk.cache_miss_tokens,
    }


# ── The pipeline ─────────────────────────────────────────────────────────────

def _run_pipeline(cfg: ConfigData, context: str | None, force: bool = False) -> None:
    try:
        _pipeline(cfg, context, force)
    except Exception:  # noqa: BLE001 — a mount run must never crash the server
        logger.exception("挂载运行管线异常")
    finally:
        with _state.lock:
            _state.busy = False
        _sync_ball_state()


def _pipeline(cfg: ConfigData, context: str | None, force: bool = False) -> None:
    theme = cfg.attach_theme
    effective: str | None = None

    # Dismissed before it began (e.g. the ball was clicked twice): nothing to
    # capture, nothing to spend.
    if _state.cancel.is_set():
        return

    # ── 1. Yield to the web UI when it is the one being talked to ──
    if context is None and not force:
        time.sleep(PRE_CAPTURE_PAUSE)
        if should_yield():
            return

    # ── 2. Context: explicit, or captured from the foreground selection ──
    if context is None:
        # A cancel can land during the pre-capture pause (ball click, feature
        # turned off): never send capture keystrokes for a cancelled run.
        if _state.cancel.is_set():
            return
        mode = cfg.attach_context if cfg.attach_context in CAPTURE_MODES else "selection"
        context, effective = capture_for_mode(copy_delay=cfg.attach_copy_delay, mode=mode)
        # Dismissed while the clipboard round-trip was running: a cancelled
        # capture shows neither a failure notice nor a card.
        if _state.cancel.is_set():
            return
        if context is not None:
            # Obsidian puts the NOTE NAME on the clipboard for a no-selection
            # Ctrl+C — and that name is the first segment of the window
            # title. An exact match unmasks the junk.
            first_seg = _foreground_title().split(" - ")[0].strip()
            if first_seg and context.strip() == first_seg:
                logger.info("挂载运行忽略笔记名垃圾: %r", context.strip()[:20])
                context = None
        # A web request may have landed while we were inside the capture.
        if not force and context is not None and should_yield():
            return
        if context is None:
            logger.info(
                "挂载运行抓取为空 mode=%s effective=%s (前台: %s)",
                mode, effective, _foreground_title() or "未知",
            )
            notices = {
                "selection": "未检测到选中文本 · 请先选中一段文字再触发",
                "cursor": "光标前没有可用的文字 · 请确认光标不在文首，或换用其他上下文模式",
                "document": "未检测到可抓取的文字 · 请确认前台窗口中已打开文档",
            }
            _notify_overlay({
                "type": "notice",
                "message": notices.get(effective, notices["selection"]),
                "theme": theme,
            })
            return
        logger.debug(
            "挂载运行抓取成功 mode=%s effective=%s chars=%d", mode, effective, len(context)
        )

    context = context.strip()
    if not context:
        _notify_overlay({"type": "notice", "message": "上下文为空", "theme": theme})
        return
    # Optional tail cap (attach_context_chars, 0 = full prefix — the default,
    # matching the web side). The tail nearest the caret is what the
    # continuation hangs off, hence cutting from the head of the text.
    if cfg.attach_context_chars > 0:
        context = context[-cfg.attach_context_chars:]

    # ── 3. Prompt, same rules as the streaming endpoints ──
    if not cfg.llm_api_key:
        _notify_overlay({
            "type": "error", "message": "LLM API key 未配置（设置 → LLM 连接）",
            "theme": theme,
        })
        return
    if cfg.attach_save_folder:
        try:
            prefix = build_settings_prefix(load_settings(cfg.attach_save_folder))
            if prefix:
                context = prefix + context
        except Exception:  # noqa: BLE001 — a bad setup doc must not block the hint
            logger.exception("挂载运行读取写作设定失败")

    thinking = cfg.thinking_enabled
    if cfg.attach_mode == "guide":
        prompt_key = "guidance_thinking" if thinking else "guidance"
    else:
        prompt_key = "hint_thinking" if thinking else "hint"
    system_prompt = get_prompt("zh-CN", prompt_key, words=cfg.attach_word_count)
    max_out = cfg.llm_max_tokens * 5 if thinking else cfg.llm_max_tokens

    # ── 4. Open the card and stream ──
    if _state.cancel.is_set():
        return
    _notify_overlay({
        "type": "start", "mode": cfg.attach_mode, "theme": theme,
        "context": effective,
    })

    async def _stream() -> tuple[str, str, bool, dict | None]:
        full_text = ""
        reasoning_accum = ""
        cancelled = False
        client = LLMClient(cfg)
        stream = client.stream(
            system=system_prompt, user=context,
            max_tokens=max_out, temperature=cfg.attach_temperature,
            timeout=None,
        )
        try:
            async for chunk in stream:
                # Dismissed (Esc / ✕ / ball click / feature off): stop reading
                # and let the finally block close the response, so the provider
                # stops generating instead of the tokens being spent unseen.
                if _state.cancel.is_set():
                    cancelled = True
                    break
                if chunk.done:
                    # Some providers carry the whole reasoning on the terminal
                    # chunk instead of as deltas — push whatever was not shown.
                    missing = chunk.full_reasoning[len(reasoning_accum):]
                    if missing:
                        _notify_overlay({"type": "reasoning", "text": missing})
                    return (
                        chunk.full_text, chunk.full_reasoning, False,
                        _usage_from_chunk(chunk),
                    )
                if chunk.text:
                    full_text += chunk.text
                    _notify_overlay({"type": "text", "text": chunk.text})
                if chunk.reasoning:
                    reasoning_accum += chunk.reasoning
                    _notify_overlay({"type": "reasoning", "text": chunk.reasoning})
        finally:
            aclose = getattr(stream, "aclose", None)
            if aclose is not None:
                try:
                    await aclose()
                except Exception:  # noqa: BLE001 — already finished/closed
                    pass
        return full_text, reasoning_accum, cancelled, None

    try:
        full_text, full_reasoning, cancelled, usage = asyncio.run(_stream())
    except LLMError as exc:
        _notify_overlay({"type": "error", "message": str(exc), "theme": theme})
        return
    except Exception as exc:  # noqa: BLE001
        _notify_overlay({"type": "error", "message": f"生成失败: {exc}", "theme": theme})
        return

    if cancelled:
        # The card is already hidden and nothing is persisted — a cancelled
        # run must not leave a half-prediction in the scrap bin.
        logger.info("挂载运行已取消 mode=%s", cfg.attach_mode)
        return

    if not full_text.strip():
        _notify_overlay({
            "type": "done", "message": "（模型没有返回内容）", "theme": theme,
            "usage": usage,
        })
        return

    # ── 5. Where the record goes: project folder → scrap bin → discard ──
    from services.hint_store import write_hint_record
    from services import scrap_store

    try:
        if cfg.attach_save_folder:
            record = write_hint_record(
                folder_path=cfg.attach_save_folder,
                context=context[-200:],
                hint_text=full_text,
                mode="attach",
                temperature=cfg.attach_temperature,
                reasoning_text=full_reasoning,
            )
            _notify_overlay({"type": "saved", "name": record.name, "theme": theme})
        elif cfg.attach_scrap_enabled:
            # No project configured: the prediction still should not vanish
            # — park it in the scrap bin (capacity-pruned).
            scrap = scrap_store.write_scrap(
                context=context[-200:],
                hint_text=full_text,
                mode="attach",
                temperature=cfg.attach_temperature,
                reasoning_text=full_reasoning,
                capacity=cfg.attach_scrap_capacity,
            )
            _notify_overlay({
                "type": "saved", "name": scrap.name, "scrap": True, "theme": theme,
            })
    except Exception:  # noqa: BLE001 — saving must not break the display
        logger.exception("挂载运行保存提示记录失败")

    _notify_overlay({"type": "done", "theme": theme, "usage": usage})
