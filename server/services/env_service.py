"""Environment-file service — reads/writes LLM config to the project .env file.

The .env file at the project root is the primary store for LLM-related
settings. Non-LLM settings (draft params, UI prefs) stay in config.json.
"""

import os
import shutil
from pathlib import Path
from typing import Optional

import runtime

# In a dev checkout this is the repository root; in a portable bundle it is the
# folder holding NextFrame.exe, so the API key travels with the app folder.
PROJECT_ROOT = runtime.writable_root()
ENV_FILE = runtime.env_file()
ENV_EXAMPLE = runtime.env_example_file()

# Canonical + legacy env var names
ENV_MAP = {
    "llm_api_key":       ("LLM_API_KEY",       "DEEPSEEK_API_KEY"),
    "llm_api_url":       ("LLM_API_URL",       "NEXTFRAME_API_URL"),
    "llm_model":         ("LLM_MODEL",         "NEXTFRAME_MODEL"),
    "token_ratio":       ("LLM_TOKEN_RATIO",   None),
    "auto_complete_url": ("LLM_AUTO_COMPLETE_URL", None),
    "thinking_enabled":  ("LLM_THINKING_ENABLED",  None),
    "reasoning_effort":  ("LLM_REASONING_EFFORT",  None),
    "llm_max_tokens":       ("LLM_MAX_TOKENS",         None),
    "llm_draft_max_tokens": ("LLM_DRAFT_MAX_TOKENS",   None),
}


def ensure_env() -> None:
    """Create .env from .env.example if it doesn't exist."""
    if not ENV_FILE.exists() and ENV_EXAMPLE.exists():
        shutil.copy(ENV_EXAMPLE, ENV_FILE)


def _parse_env() -> dict[str, str]:
    """Parse .env into {KEY: value} dict (no shell expansion)."""
    result: dict[str, str] = {}
    if not ENV_FILE.exists():
        return result
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, _, value = line.partition("=")
            result[key.strip()] = value.strip()
    return result


def read_llm_from_env() -> dict:
    """Read LLM config dict from .env, falling back to legacy var names."""
    env = _parse_env()
    result: dict = {}
    for config_key, (canonical, legacy) in ENV_MAP.items():
        val = env.get(canonical)
        if val is None and legacy:
            val = env.get(legacy)
        if val is not None:
            # Parse typed values
            if config_key == "token_ratio":
                try:
                    result[config_key] = float(val)
                except ValueError:
                    pass
            elif config_key in ("llm_max_tokens", "llm_draft_max_tokens"):
                try:
                    result[config_key] = int(val)
                except ValueError:
                    pass
            elif config_key in ("auto_complete_url", "thinking_enabled"):
                result[config_key] = val.lower() in ("true", "1", "yes")
            else:
                result[config_key] = val
    return result


def write_llm_to_env(config: dict, api_key: Optional[str] = None) -> None:
    """Write LLM config to .env, preserving non-LLM lines and comments.

    Pass api_key explicitly when you have the real key (not masked).
    If api_key is None, the existing key in .env is preserved.
    """
    ensure_env()

    if not ENV_FILE.exists():
        # Create minimal .env from scratch
        lines = [
            "# 下一帧 · 环境配置",
            "# LLM 相关配置由此文件管理，前端设置自动同步",
            "",
        ]
    else:
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()

    # Values to write (use canonical var name → value)
    write_map: dict[str, str] = {}
    for config_key, (canonical, legacy) in ENV_MAP.items():
        val = config.get(config_key)
        if val is not None:
            if isinstance(val, bool):
                val = "true" if val else "false"
            elif isinstance(val, float):
                val = str(val)
            write_map[canonical] = str(val)

    # If API key not provided, retain existing from current env
    if api_key is not None:
        write_map["LLM_API_KEY"] = api_key
    elif "LLM_API_KEY" not in write_map:
        existing = _parse_env()
        if "LLM_API_KEY" in existing:
            write_map["LLM_API_KEY"] = existing["LLM_API_KEY"]
        elif "DEEPSEEK_API_KEY" in existing:
            write_map["LLM_API_KEY"] = existing["DEEPSEEK_API_KEY"]

    # Build output lines
    canonical_set = set(write_map.keys())
    legacy_to_update: dict[str, str] = {}
    for config_key, (canonical, legacy) in ENV_MAP.items():
        if canonical in write_map and legacy:
            legacy_to_update[legacy] = write_map[canonical]
    # Also push to os.environ so running process sees changes immediately
    for k, v in write_map.items():
        os.environ[k] = v
    for k, v in legacy_to_update.items():
        os.environ[k] = v

    new_lines: list[str] = []
    canonical_written: set[str] = set()
    legacy_written: set[str] = set()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#") or "=" not in stripped:
            new_lines.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in canonical_set:
            new_lines.append(f"{key}={write_map[key]}")
            canonical_written.add(key)
        elif key in legacy_to_update:
            new_lines.append(f"{key}={legacy_to_update[key]}")
            legacy_written.add(key)
        else:
            new_lines.append(line)

    # Append any new canonical keys not yet written
    for key in canonical_set - canonical_written:
        new_lines.append(f"{key}={write_map[key]}")

    # Append any new legacy keys not yet written
    for key in set(legacy_to_update.keys()) - legacy_written:
        new_lines.append(f"{key}={legacy_to_update[key]}")

    ENV_FILE.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
