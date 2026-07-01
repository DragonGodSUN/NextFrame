"""Configuration persistence service.

Reads/writes ~/.nextframe/config.json.
"""

import json
import os
from pathlib import Path

from models.config import ConfigData

CONFIG_DIR = Path.home() / ".nextframe"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_CONFIG = ConfigData()


def _ensure_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> ConfigData:
    """Load config from disk, falling back to defaults."""
    _ensure_dir()
    if not CONFIG_FILE.exists():
        return DEFAULT_CONFIG
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        return ConfigData(**data)
    except (json.JSONDecodeError, TypeError):
        return DEFAULT_CONFIG


def save_config(config: ConfigData) -> None:
    """Persist config to disk."""
    _ensure_dir()
    CONFIG_FILE.write_text(
        config.model_dump_json(indent=2), encoding="utf-8"
    )
