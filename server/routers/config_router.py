"""Configuration API router."""

import os
from fastapi import APIRouter

from models.config import ConfigData, ConfigResponse
from services.config_service import load_config, save_config

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("", response_model=ConfigResponse)
async def get_config():
    cfg = load_config()
    updated = False
    # Auto-fill from env vars on first load
    if not cfg.llm_api_key:
        env_key = os.getenv("DEEPSEEK_API_KEY", "")
        if env_key:
            cfg.llm_api_key = env_key
            updated = True
    if os.getenv("NEXTFRAME_MODEL") and cfg.llm_model == "deepseek-chat":
        cfg.llm_model = os.getenv("NEXTFRAME_MODEL", "")
        updated = True
    if os.getenv("NEXTFRAME_API_URL") and cfg.llm_api_url == "https://api.deepseek.com/v1/chat/completions":
        cfg.llm_api_url = os.getenv("NEXTFRAME_API_URL", "")
        updated = True
    if updated:
        save_config(cfg)
    return ConfigResponse.from_config(cfg)


@router.put("", response_model=ConfigResponse)
async def update_config(config: ConfigData):
    # If API key is masked (contains ****), preserve the existing key
    existing = load_config()
    if config.llm_api_key and "****" in config.llm_api_key:
        config.llm_api_key = existing.llm_api_key
    save_config(config)
    return ConfigResponse.from_config(config)
