"""Configuration API router."""

from fastapi import APIRouter

from models.config import ConfigData, ConfigResponse
from services.config_service import load_config, save_config

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("", response_model=ConfigResponse)
async def get_config():
    cfg = load_config()
    # Auto-fill API key from env if not yet set
    if not cfg.llm_api_key:
        import os
        env_key = os.getenv("DEEPSEEK_API_KEY", "")
        if env_key:
            cfg.llm_api_key = env_key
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
