"""Pydantic models for configuration."""

import os
from pydantic import BaseModel, Field


class ConfigData(BaseModel):
    """Persistent configuration stored in ~/.nextframe/config.json."""

    # ── Draft settings ──
    draft_word_count: int = Field(default=3000, ge=500, le=10000)
    temperature: float = Field(default=1.2, ge=0.0, le=2.0)
    show_confirm: bool = Field(default=True)
    backend_port: int = Field(default=8001, ge=1024, le=65535)

    # ── LLM settings ──
    llm_api_url: str = Field(
        default="https://api.deepseek.com/v1/chat/completions"
    )
    llm_api_key: str = Field(default="")
    llm_model: str = Field(default="deepseek-chat")

    @classmethod
    def with_env_key(cls) -> "ConfigData":
        """Create with API key from environment if not set."""
        cfg = cls()
        if not cfg.llm_api_key:
            env_key = os.getenv("DEEPSEEK_API_KEY", "")
            if env_key:
                cfg.llm_api_key = env_key
        return cfg


class ConfigResponse(BaseModel):
    config: ConfigData
    status: str = "ok"

    @classmethod
    def from_config(cls, data: ConfigData) -> "ConfigResponse":
        """Create response with API key masked."""
        masked = data.model_copy()
        if masked.llm_api_key:
            # Show only first 4 and last 4 chars
            key = masked.llm_api_key
            if len(key) > 8:
                masked.llm_api_key = key[:4] + "****" + key[-4:]
            else:
                masked.llm_api_key = "****"
        return cls(config=masked, status="ok")
