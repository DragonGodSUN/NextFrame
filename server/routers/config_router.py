"""Configuration API router."""

import os
from fastapi import APIRouter, HTTPException, Query
from pydantic import ValidationError

from models.config import ConfigData, ConfigResponse
from services.config_service import load_config, save_config, get_real_api_key

import attach

router = APIRouter(prefix="/api/config", tags=["config"])


@router.get("", response_model=ConfigResponse)
async def get_config(reveal_key: bool = Query(False)):
    cfg = load_config()
    updated = False

    # Auto-fill API key from env vars (if .env didn't provide one)
    if not cfg.llm_api_key:
        for var in ("LLM_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY"):
            env_key = os.getenv(var, "")
            if env_key:
                cfg.llm_api_key = env_key
                updated = True
                break

    # Override model / URL from env vars
    if os.getenv("LLM_MODEL") or os.getenv("NEXTFRAME_MODEL"):
        cfg.llm_model = os.getenv("LLM_MODEL") or os.getenv("NEXTFRAME_MODEL") or cfg.llm_model
        updated = True
    if os.getenv("LLM_API_URL") or os.getenv("NEXTFRAME_API_URL"):
        cfg.llm_api_url = os.getenv("LLM_API_URL") or os.getenv("NEXTFRAME_API_URL") or cfg.llm_api_url
        updated = True

    if updated:
        save_config(cfg)

    if reveal_key:
        # Return unmasked key for frontend reveal
        return ConfigResponse(config=cfg, status="ok")

    return ConfigResponse.from_config(cfg)


@router.put("", response_model=ConfigResponse)
async def update_config(config: ConfigData):
    # Determine real API key
    real_key = None
    if config.llm_api_key and "****" not in config.llm_api_key:
        # User sent an actual (unmasked) key — use it
        real_key = config.llm_api_key
    elif config.llm_api_key and "****" in config.llm_api_key:
        # Masked key — preserve existing from .env
        existing = load_config()
        real_key = existing.llm_api_key
        config.llm_api_key = real_key

    save_config(config, real_api_key=real_key)

    # 挂载运行 reacts live: a changed hotkey re-registers, a toggle starts
    # or stops the listener — no restart needed.
    try:
        attach.reload_config(config)
    except Exception:  # noqa: BLE001 — config save must not fail over the hook
        pass

    return ConfigResponse.from_config(config)


@router.patch("", response_model=ConfigResponse)
async def patch_config(patch: dict):
    """Apply a partial config update — one changed field, nothing else.

    The quick panel used to PUT a whole ``ConfigData`` snapshot. Any change
    made elsewhere while that snapshot was open (most importantly 「🔒 关闭挂载
    运行」 from the floating ball) was silently reverted by the next click —
    which could re-enable 挂载运行 and its global hotkey without the user
    asking. Merging the patch server-side makes the last writer win only for
    the field it actually touched.
    """
    current = load_config()
    merged = current.model_dump()
    unknown = sorted(set(patch) - set(merged))
    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"unknown config fields: {', '.join(unknown)}",
        )
    merged.update(patch)
    try:
        updated = ConfigData(**merged)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return await update_config(updated)
