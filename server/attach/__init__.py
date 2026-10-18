"""挂载运行 (attach) — system-wide prediction for any document tool.

While NextFrame is running, a global hotkey (default F2) captures the text
selected in whatever editor the user is in — Word, Notepad, Typora, Obsidian,
anything — via a clipboard round-trip, and streams the AI prediction into a
topmost, read-only floating card. The web app's own hint requests make the
hook stand aside (站内让位), so F2 keeps a single meaning everywhere.

The prediction is look-only: 主权归作者, every character that enters the
manuscript is still typed by the author.
"""

from . import packs
from .worker import (
    cancel_current,
    note_web_prediction_end,
    note_web_prediction_start,
    note_web_trigger,
    reload_config,
    should_yield,
    start,
    status,
    stop,
    trigger_from_ball,
    trigger_now,
)

__all__ = [
    "cancel_current",
    "note_web_prediction_end",
    "note_web_prediction_start",
    "note_web_trigger",
    "packs",
    "reload_config",
    "should_yield",
    "start",
    "status",
    "stop",
    "trigger_from_ball",
    "trigger_now",
]
