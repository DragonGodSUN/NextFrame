"""Short hint generation API router."""

from fastapi import APIRouter, HTTPException

from models.generate import HintRequest, HintResponse
from services.hint_service import generate_hint
from services.config_service import load_config

router = APIRouter(prefix="/api/hint", tags=["hint"])


@router.post("", response_model=HintResponse)
async def hint(request: HintRequest):
    cfg = load_config()
    try:
        result = await generate_hint(
            context=request.context,
            temperature=request.temperature,
            hint_word_count=request.hint_word_count,
            llm_api_url=cfg.llm_api_url,
            llm_api_key=cfg.llm_api_key,
            llm_model=cfg.llm_model,
            thinking_enabled=cfg.thinking_enabled,
            reasoning_effort=cfg.reasoning_effort,
            llm_max_tokens=cfg.llm_max_tokens,
            lang=request.lang,
        )
        return HintResponse(
            status="ok",
            hint_text=result["hint_text"],
            reasoning_text=result.get("reasoning_text", ""),
            tokens_used=result["tokens_used"],
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        msg = str(e)
        if "API error" in msg:
            raise HTTPException(status_code=502, detail=msg)
        raise HTTPException(status_code=500, detail=msg)
