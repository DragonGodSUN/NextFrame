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
from services.config_service import load_config
from services.llm_client import LLMClient, LLMError
from services.prompt_service import get_prompt
from services.settings_service import build_settings_prefix, load_settings

from .capture import capture_selection
from .overlay import OverlayController

logger = logging.getLogger(__name__)

# How long after an in-app hint/generate request the global hook stands down.
WEB_TRIGGER_WINDOW = 2.0
# Small pause before the yield check, so a web request fired by the very same
# F2 press has time to reach the middleware first.
PRE_CAPTURE_PAUSE = 0.15
# Attach contexts are trimmed like the streaming endpoints do.
MAX_CONTEXT_CHARS = 4000

_DEFAULT_HOTKEY = "f2"


class _State:
    """All mutable module state, guarded by ``lock`` where it matters."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.enabled = False
        self.hotkey: str | None = None
        self.hotkey_handle = None
        self.busy = False
        self.last_web_trigger = 0.0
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
_WEB_TITLE_MARKERS = ("nextframe", "下一帧")


def should_yield(now: float | None = None) -> bool:
    """True when an in-app prediction is already (or was just) happening."""
    if now is None:
        now = time.monotonic()
    with _state.lock:
        recent_web = now - _state.last_web_trigger < WEB_TRIGGER_WINDOW
    if recent_web:
        return True
    title = _foreground_title().lower()
    return any(marker in title for marker in _WEB_TITLE_MARKERS)


# ── Hotkey management ────────────────────────────────────────────────────────

def _register_hotkey(hotkey: str) -> bool:
    """(Re)install the global hotkey. Returns True on success."""
    handle = None
    try:
        import keyboard

        handle = keyboard.add_hotkey(
            hotkey, _on_hotkey, trigger_on_release=False
        )
    except Exception as exc:  # noqa: BLE001 — no lib, no permission, bad combo
        logger.warning("挂载运行热键 %s 注册失败: %s", hotkey, exc)
        return False
    with _state.lock:
        if _state.hotkey_handle is not None:
            _remove_hotkey_locked()
        _state.hotkey = hotkey
        _state.hotkey_handle = handle
    logger.info("挂载运行热键已注册: %s", hotkey)
    return True


def _remove_hotkey_locked() -> None:
    """Remove the current hotkey. Caller holds ``_state.lock``."""
    handle, _state.hotkey_handle, _state.hotkey = _state.hotkey_handle, None, None
    if handle is None:
        return
    try:
        import keyboard

        keyboard.remove_hotkey(handle)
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
    """Start (or refresh) the listener. Safe to call repeatedly."""
    if not cfg.attach_enabled:
        return
    _state.overlay.ensure_started()
    with _state.lock:
        already = _state.hotkey == cfg.attach_hotkey and _state.hotkey_handle is not None
    if not already:
        _register_hotkey(cfg.attach_hotkey)
    with _state.lock:
        _state.enabled = True


def reload_config(cfg: ConfigData) -> None:
    """Apply a config save: re-register a changed hotkey, start or stop."""
    if cfg.attach_enabled:
        start(cfg)
    else:
        stop()


def stop() -> None:
    """Remove the hotkey and hide any open card. The overlay thread is a
    daemon — it dies with the process, so no explicit shutdown here."""
    with _state.lock:
        _remove_hotkey_locked()
        _state.enabled = False
    _state.overlay.close()


def status() -> dict:
    with _state.lock:
        return {
            "enabled": _state.enabled,
            "hotkey": _state.hotkey,
            "busy": _state.busy,
            "overlay": _state.overlay.available,
        }


# ── Triggering ───────────────────────────────────────────────────────────────

def _request_trigger(cfg: ConfigData, *, context: str | None) -> bool:
    """Accept a trigger if one is not already running. Returns acceptance."""
    with _state.lock:
        if _state.busy:
            return False
        _state.busy = True
    threading.Thread(
        target=_run_pipeline, args=(cfg, context), daemon=True, name="attach-run"
    ).start()
    return True


def trigger_now(context: str | None = None) -> dict:
    """API entry point: fire the pipeline once, bypassing the hotkey."""
    cfg = load_config()
    if not cfg.attach_enabled:
        return {"status": "disabled"}
    accepted = _request_trigger(cfg, context=context)
    return {"status": "accepted" if accepted else "busy"}


def _notify_overlay(event: dict) -> None:
    try:
        _state.overlay.show(event)
    except Exception:  # noqa: BLE001 — the card is a best-effort view
        pass


# ── The pipeline ─────────────────────────────────────────────────────────────

def _run_pipeline(cfg: ConfigData, context: str | None) -> None:
    try:
        _pipeline(cfg, context)
    except Exception:  # noqa: BLE001 — a mount run must never crash the server
        logger.exception("挂载运行管线异常")
    finally:
        with _state.lock:
            _state.busy = False


def _pipeline(cfg: ConfigData, context: str | None) -> None:
    theme = cfg.attach_theme

    # ── 1. Yield to the web UI when it is the one being talked to ──
    if context is None:
        time.sleep(PRE_CAPTURE_PAUSE)
        if should_yield():
            return

    # ── 2. Context: explicit, or captured from the foreground selection ──
    if context is None:
        selected = capture_selection(copy_delay=cfg.attach_copy_delay)
        # A web request may have landed while we were inside the capture.
        if selected is None or should_yield():
            if selected is None:
                _notify_overlay({
                    "type": "notice",
                    "message": "未检测到选中文本",
                    "theme": theme,
                })
            return
        context = selected

    context = context.strip()
    if not context:
        _notify_overlay({"type": "notice", "message": "上下文为空", "theme": theme})
        return
    context = context[-MAX_CONTEXT_CHARS:]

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
    _notify_overlay({"type": "start", "mode": cfg.attach_mode, "theme": theme})

    async def _stream() -> tuple[str, str]:
        full_text = ""
        reasoning_accum = ""
        client = LLMClient(cfg)
        async for chunk in client.stream(
            system=system_prompt, user=context,
            max_tokens=max_out, temperature=cfg.attach_temperature,
            timeout=None,
        ):
            if chunk.done:
                # Some providers carry the whole reasoning on the terminal
                # chunk instead of as deltas — push whatever was not shown.
                missing = chunk.full_reasoning[len(reasoning_accum):]
                if missing:
                    _notify_overlay({"type": "reasoning", "text": missing})
                return chunk.full_text, chunk.full_reasoning
            if chunk.text:
                full_text += chunk.text
                _notify_overlay({"type": "text", "text": chunk.text})
            if chunk.reasoning:
                reasoning_accum += chunk.reasoning
                _notify_overlay({"type": "reasoning", "text": chunk.reasoning})
        return full_text, reasoning_accum

    try:
        full_text, full_reasoning = asyncio.run(_stream())
    except LLMError as exc:
        _notify_overlay({"type": "error", "message": str(exc), "theme": theme})
        return
    except Exception as exc:  # noqa: BLE001
        _notify_overlay({"type": "error", "message": f"生成失败: {exc}", "theme": theme})
        return

    if not full_text.strip():
        _notify_overlay({"type": "done", "message": "（模型没有返回内容）", "theme": theme})
        return

    # ── 5. Optional record, same store the web app uses ──
    from services.hint_store import write_hint_record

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
    except Exception:  # noqa: BLE001 — saving must not break the display
        logger.exception("挂载运行保存提示记录失败")

    _notify_overlay({"type": "done", "theme": theme})
