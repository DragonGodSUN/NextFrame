"""Short hint generation API router."""

import hashlib
from pathlib import Path

from fastapi import APIRouter, HTTPException

from models.generate import HintRequest, HintResponse, MemoryHintRequest
from services.hint_service import generate_hint
from services.config_service import load_config
from services.scan_service import scan_folder

router = APIRouter(prefix="/api/hint", tags=["hint"])


def _build_memory_context(
    folder_path: str,
    current_file_path: str | None,
    cursor_char_position: int | None,
    start_chapter: int,
) -> tuple[str, int]:
    """Build context from preceding chapters for memory-bank mode.

    Reads chapters from start_chapter (1-based) up to and including the current file.
    start_chapter=1 means from the very first chapter — best for cache hit rate.

    Returns (context, chapter_count_used).
    """
    chapters, _tw, _tt = scan_folder(folder_path)
    if not chapters:
        raise ValueError("项目文件夹中没有章节文件")

    # Determine current file index
    if current_file_path:
        current_path = Path(current_file_path).resolve()
        idx = None
        for i, ch in enumerate(chapters):
            if Path(ch.path).resolve() == current_path:
                idx = i
                break
        if idx is None:
            raise ValueError(f"当前文件不在项目文件夹中: {current_file_path}")
    else:
        idx = len(chapters) - 1  # last chapter

    # start_chapter is 1-based: 1 = from the very beginning (all chapters).
    start = max(0, min(start_chapter - 1, idx))
    selected = chapters[start:idx + 1]
    actual_count = len(selected)

    parts = []
    for ch in selected:
        text = Path(ch.path).read_text(encoding="utf-8")
        parts.append(f"# {ch.name}\n\n{text}")

    context = "\n\n---\n\n".join(parts)

    # Truncate current (last) chapter at cursor position if specified
    if cursor_char_position is not None and cursor_char_position > 0:
        # Find the last chapter separator and truncate
        sep = "\n\n---\n\n"
        sep_idx = context.rfind(sep)
        if sep_idx >= 0:
            before = context[:sep_idx + len(sep)]
            last_chapter = context[sep_idx + len(sep):]
            last_chapter = last_chapter[:cursor_char_position]
            context = before + last_chapter

    # Print cache fingerprint
    fingerprint = hashlib.sha256(context[:512].encode()).hexdigest()[:12]
    print(f"[MEMORY] Context: {actual_count} chapters, {len(context)} chars, "
          f"fingerprint={fingerprint}")

    return context, actual_count


@router.post("/memory", response_model=HintResponse)
async def memory_hint(request: MemoryHintRequest):
    cfg = load_config()
    try:
        context, chapters_used = _build_memory_context(
            request.folder_path,
            request.current_file_path,
            request.cursor_char_position,
            request.start_chapter,
        )
        if not context.strip():
            raise ValueError("上下文为空，无法生成续写")

        key = "memory_thinking" if cfg.thinking_enabled else "memory"
        result = await generate_hint(
            context=context,
            temperature=request.temperature,
            hint_word_count=request.hint_word_count,
            llm_api_url=cfg.llm_api_url,
            llm_api_key=cfg.llm_api_key,
            llm_model=cfg.llm_model,
            thinking_enabled=cfg.thinking_enabled,
            reasoning_effort=cfg.reasoning_effort,
            llm_max_tokens=cfg.llm_max_tokens,
            lang=request.lang,
            skip_trim=True,
            prompt_key=key,
            prompt_kwargs={"chapters": chapters_used},
        )
        return HintResponse(
            status="ok",
            hint_text=result["hint_text"],
            reasoning_text=result.get("reasoning_text", ""),
            tokens_used=result["tokens_used"],
            cache_hit_tokens=result.get("cache_hit_tokens", 0),
            cache_miss_tokens=result.get("cache_miss_tokens", 0),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        msg = str(e)
        if "API error" in msg:
            raise HTTPException(status_code=502, detail=msg)
        raise HTTPException(status_code=500, detail=msg)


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
            cache_hit_tokens=result.get("cache_hit_tokens", 0),
            cache_miss_tokens=result.get("cache_miss_tokens", 0),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        msg = str(e)
        if "API error" in msg:
            raise HTTPException(status_code=502, detail=msg)
        raise HTTPException(status_code=500, detail=msg)
