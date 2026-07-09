"""Project-level writing settings — the `.nextframe/设定.md` store.

Each project may carry a free-form "设定" (setup) document that describes
characters, world-building, style, taboos, etc. It is injected into the
LLM context (draft + memory-bank modes) as a stable prefix so the model
knows the story's constraints. Because it sits before the chapter text
and rarely changes, it benefits from DeepSeek's disk cache.

File layout (YAML front matter + Markdown body)::

    ---
    title: 我的小说
    genre: 玄幻
    ---
    # 角色
    林晚：外冷内热……
    # 文风
    古典白话，短句为主

The front matter is parsed into a structured ``ProjectSettings.meta``
dict so the UI can render fields; the body is kept verbatim as
``ProjectSettings.body`` and is what actually gets injected. This keeps
the human-facing document rich (arbitrary Markdown) while still exposing
a few labelled fields.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

SETTINGS_DIR = ".nextframe"
SETTINGS_FILENAME = "设定.md"
SETTINGS_HEADER_ZH = (
    "# 本项目写作设定\n"
    "# 在下方填写角色、世界观、文风、禁忌词等。该内容会作为上下文前缀注入草稿/记忆库模式。\n"
    "# ---\n\n"
)
SETTINGS_HEADER_EN = (
    "# Project writing setup\n"
    "# Describe characters, world-building, style, taboos below. This is injected as a\n"
    "# context prefix for draft / memory-bank mode.\n"
    "# ---\n\n"
)


@dataclass
class ProjectSettings:
    """Parsed project setup document."""

    raw: str = ""  # full file text, exactly as stored
    meta: dict = field(default_factory=dict)  # front-matter fields (title, genre, …)
    body: str = ""  # Markdown body below the front matter

    @property
    def exists(self) -> bool:
        return bool(self.body.strip())


def _settings_path(folder_path: str) -> Path:
    return Path(folder_path).resolve() / SETTINGS_DIR / SETTINGS_FILENAME


def _parse(raw: str) -> ProjectSettings:
    """Split a raw document into front matter + body.

    Front matter is optional; a document without a leading ``---`` block
    is treated as pure body. YAML parse errors are logged and swallowed —
    the body is still usable, only structured fields are lost.
    """
    # Match a leading ---\n ... --- block (front matter may be empty).
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", raw, re.DOTALL)
    if not m:
        return ProjectSettings(raw=raw, meta={}, body=raw)

    fm_text, body = m.group(1), m.group(2)
    try:
        meta = yaml.safe_load(fm_text) or {}
        if not isinstance(meta, dict):
            # A non-mapping front matter (e.g. a bare string) — keep as-is
            # but don't expose structured fields.
            meta = {}
    except yaml.YAMLError as e:
        logger.warning("设定.md front matter parse failed: %s", e)
        meta = {}
    return ProjectSettings(raw=raw, meta=meta, body=body)


def load_settings(folder_path: str) -> ProjectSettings:
    """Load a project's setup document. Returns an empty (non-existent)
    result when the file is missing rather than raising — callers inject
    only when content is present."""
    path = _settings_path(folder_path)
    if not path.exists():
        return ProjectSettings()
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as e:
        logger.warning("Failed to read %s: %s", path, e)
        return ProjectSettings()
    return _parse(raw)


def save_settings(folder_path: str, raw: str, lang: str = "zh-CN") -> ProjectSettings:
    """Persist the setup document and return the parsed result.

    ``raw`` is stored verbatim (the editor owns the formatting). An empty
    body deletes the file so it doesn't leave a stale stub.
    """
    path = _settings_path(folder_path)
    if not raw.strip():
        # Empty save → remove the file entirely.
        if path.exists():
            path.unlink()
        return ProjectSettings()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw, encoding="utf-8")
    return _parse(raw)


def default_template(lang: str = "zh-CN") -> str:
    """A starter document for the UI to seed an empty editor."""
    if lang.startswith("en"):
        return SETTINGS_HEADER_EN
    return SETTINGS_HEADER_ZH


def build_settings_prefix(settings: ProjectSettings) -> str:
    """Render the setup document into the context prefix actually
    prepended to chapter text.

    We use the body (the human-edited Markdown) rather than re-serialising
    the front matter, so authors control exactly what the model sees.
    Returns an empty string when there is nothing to inject.
    """
    if not settings.exists:
        return ""
    return f"# 写作设定\n\n{settings.body.strip()}\n\n---\n\n"
