"""Configuration persistence service.

Non-LLM settings → ~/.nextframe/config.json
LLM settings        → project .env (via env_service)
"""

import json
import os
from pathlib import Path
from typing import Optional

from models.config import ConfigData
from services.env_service import read_llm_from_env, write_llm_to_env, ensure_env

CONFIG_DIR = Path.home() / ".nextframe"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULT_CONFIG = ConfigData()

# Fields stored in config.json (non-LLM)
NON_LLM_FIELDS = {
    "draft_word_count",
    "temperature",
    "show_confirm",
    "backend_port",
    # 挂载运行 (attach)
    "attach_enabled",
    "attach_hotkey",
    "attach_mode",
    "attach_word_count",
    "attach_temperature",
    "attach_copy_delay",
    "attach_save_folder",
    "attach_theme",
    "attach_ball_enabled",
    "attach_ball_size",
    "attach_ball_pack",
    "attach_ball_intensity",
    "attach_ball_glitch",
    "attach_ball_renderer",
    "attach_ball_glow",
    "attach_context",
    "attach_scrap_enabled",
    "attach_scrap_capacity",
    "attach_context_chars",
    # 事件树 (event tree)
    "event_tree_context_chars",
}


def normalize_llm_url(url: str) -> str:
    """Auto-complete the URL to a full /v1/chat/completions endpoint."""
    url = url.strip().rstrip("/")
    if not url:
        return url
    if url.endswith("/chat/completions"):
        return url
    if url.endswith("/v1"):
        return url + "/chat/completions"
    return url + "/v1/chat/completions"


def _ensure_dir() -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> ConfigData:
    """Load config, with LLM fields from .env taking priority over config.json."""
    _ensure_dir()
    ensure_env()

    # Start with defaults, overlay config.json (non-LLM fields only)
    cfg = DEFAULT_CONFIG.model_copy()
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            for field in NON_LLM_FIELDS:
                if field in data:
                    setattr(cfg, field, data[field])
        except (json.JSONDecodeError, TypeError):
            pass

    # Overlay LLM fields from .env (takes priority)
    llm_env = read_llm_from_env()
    for key, val in llm_env.items():
        if hasattr(cfg, key):
            setattr(cfg, key, val)

    # Also check os.environ (dotenv-loaded at startup or runtime set)
    # for backward compat with DEEPSEEK_API_KEY etc.
    if not cfg.llm_api_key:
        for var in ("LLM_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY"):
            env_key = os.getenv(var, "")
            if env_key:
                cfg.llm_api_key = env_key
                break
    if os.getenv("LLM_MODEL") or os.getenv("NEXTFRAME_MODEL"):
        cfg.llm_model = os.getenv("LLM_MODEL") or os.getenv("NEXTFRAME_MODEL") or cfg.llm_model
    if os.getenv("LLM_API_URL") or os.getenv("NEXTFRAME_API_URL"):
        cfg.llm_api_url = os.getenv("LLM_API_URL") or os.getenv("NEXTFRAME_API_URL") or cfg.llm_api_url

    if cfg.llm_api_url and cfg.auto_complete_url:
        cfg.llm_api_url = normalize_llm_url(cfg.llm_api_url)

    return cfg


def save_config(config: ConfigData, real_api_key: Optional[str] = None) -> None:
    """Persist: non-LLM → config.json, LLM → .env.

    Pass real_api_key when the caller has the unmasked key (e.g. from
    a frontend save where the user just entered/modified the key).
    """
    _ensure_dir()

    # ── Save non-LLM to config.json ──
    json_data = {}
    if CONFIG_FILE.exists():
        try:
            json_data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, TypeError):
            pass
    for field in NON_LLM_FIELDS:
        json_data[field] = getattr(config, field)
    CONFIG_FILE.write_text(json.dumps(json_data, indent=2, ensure_ascii=False), encoding="utf-8")

    # ── Save LLM to .env ──
    llm_dict = {
        "llm_api_url": config.llm_api_url,
        "llm_model": config.llm_model,
        "token_ratio": config.token_ratio,
        "auto_complete_url": config.auto_complete_url,
        "thinking_enabled": config.thinking_enabled,
        "reasoning_effort": config.reasoning_effort,
        "llm_max_tokens": config.llm_max_tokens,
        "llm_draft_max_tokens": config.llm_draft_max_tokens,
    }
    write_llm_to_env(llm_dict, api_key=real_api_key)


def get_real_api_key() -> str:
    """Return the unmasked API key from .env (or os.environ)."""
    cfg = load_config()
    return cfg.llm_api_key
