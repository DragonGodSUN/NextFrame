"""Draft generation API router."""

from fastapi import APIRouter, HTTPException

from models.generate import GenerateRequest, GenerateResponse
from services.generate_service import generate_draft
from services.config_service import load_config

router = APIRouter(prefix="/api/generate", tags=["generate"])


@router.post("", response_model=GenerateResponse)
async def generate(request: GenerateRequest):
    # Read LLM config from stored settings
    cfg = load_config()
    try:
        result = await generate_draft(
            folder_path=request.folder_path,
            draft_word_count=request.draft_word_count,
            temperature=request.temperature,
            llm_api_url=cfg.llm_api_url,
            llm_api_key=cfg.llm_api_key,
            llm_model=cfg.llm_model,
            thinking_enabled=cfg.thinking_enabled,
            reasoning_effort=cfg.reasoning_effort,
            llm_max_tokens=cfg.llm_draft_max_tokens,
            lang=request.lang,
            use_setup_prefix=request.use_setup_prefix,
        )
        return GenerateResponse(
            status="ok",
            file_path=result["file_path"],
            file_name=result["file_name"],
            draft_content=result["draft_content"],
            tokens_used=result["tokens_used"],
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        msg = str(e)
        if "API error" in msg:
            raise HTTPException(status_code=502, detail=msg)
        raise HTTPException(status_code=500, detail=msg)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
