"""Short hint generation API router."""

import hashlib
from pathlib import Path

from fastapi import APIRouter, HTTPException

from models.generate import HintRequest, HintResponse, MemoryHintRequest
from services.hint_service import generate_hint
from services.config_service import load_config
from services.scan_service import scan_folder
from services.settings_service import build_settings_prefix, load_settings

router = APIRouter(prefix="/api/hint", tags=["hint"])

# Error messages keyed by language
_ERRORS = {
    "zh-CN": {
        "no_chapters": "项目文件夹中没有章节文件（文件需以 00001_ 格式命名）",
        "file_not_in_project": "当前文件不在项目文件夹中",
        "invalid_chapter_prefix": "当前文件缺少合法章节编号，请将文件重命名为 00001_名称.md 格式",
        "empty_context": "上下文为空，无法生成续写",
        "empty_guide": "上下文为空，无法生成写作指导",
    },
    "en": {
        "no_chapters": "No chapter files found in project folder (files must be named like 00001_)",
        "file_not_in_project": "Current file is not in the project folder",
        "invalid_chapter_prefix": "Current file lacks a valid chapter number prefix — rename to 00001_name.md format",
        "empty_context": "Context is empty, cannot generate continuation",
        "empty_guide": "Context is empty, cannot generate writing guidance",
    },
}


def _err(lang: str, key: str) -> str:
    """Get error message in the given language, falling back to zh-CN."""
    msgs = _ERRORS.get(lang, _ERRORS["zh-CN"])
    return msgs.get(key, _ERRORS["zh-CN"][key])


def _build_memory_context(
    folder_path: str,
    current_file_path: str | None,
    cursor_char_position: int | None,
    start_chapter: int,
    lang: str = "zh-CN",
    use_setup_prefix: bool = True,
) -> tuple[str, int]:
    """Build context from preceding chapters for memory-bank mode.

    Reads chapters from start_chapter (1-based) up to and including the current file.
    start_chapter=1 means from the very first chapter — best for cache hit rate.

    Returns (context, chapter_count_used).
    """
    chapters, _tw, _tt = scan_folder(folder_path)
    if not chapters:
        raise ValueError(_err(lang, "no_chapters"))

    # Determine current file index
    if current_file_path:
        current_path = Path(current_file_path).resolve()
        idx = None
        for i, ch in enumerate(chapters):
            if Path(ch.path).resolve() == current_path:
                idx = i
                break
        if idx is None:
            # Check if the file exists on disk — if so, it lacks a valid prefix
            if current_path.exists():
                raise ValueError(_err(lang, "invalid_chapter_prefix"))
            raise ValueError(_err(lang, "file_not_in_project"))
    else:
        idx = len(chapters) - 1  # last chapter

    # start_chapter is 1-based: 1 = from the very beginning (all chapters).
    start = max(0, min(start_chapter - 1, idx))
    selected = chapters[start:idx + 1]
    actual_count = len(selected)

    parts = []
    last = len(selected) - 1
    for i, ch in enumerate(selected):
        text = Path(ch.path).read_text(encoding="utf-8")
        # Truncate the current chapter's own text at the cursor BEFORE
        # joining. Never guess the chapter boundary with rfind on the
        # joined string — an in-chapter '---' scene break would be taken
        # for the separator, dropping the front of the current chapter
        # and cutting the tail at the wrong offset.
        if i == last and cursor_char_position is not None and cursor_char_position > 0:
            text = text[:cursor_char_position]
        parts.append(f"# {ch.name}\n\n{text}")

    context = "\n\n---\n\n".join(parts)

    # Prepend the project setup (characters/style/world) as a stable prefix.
    # Done after cursor truncation so the setup is never partially cut, and
    # kept first so it benefits from the LLM prompt cache.
    if use_setup_prefix:
        settings = load_settings(folder_path)
        prefix = build_settings_prefix(settings)
        if prefix:
            context = prefix + context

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
            request.lang,
            request.use_setup_prefix,
        )
        if not context.strip():
            raise ValueError(_err(request.lang, "empty_context"))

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
            prompt_key=key,
            prompt_kwargs={"chapters": chapters_used},
        )
        return HintResponse(
            status="ok",
            hint_text=result["hint_text"],
            reasoning_text=result.get("reasoning_text", ""),
            tokens_used=result["tokens_used"],
            prompt_tokens=result.get("prompt_tokens", 0),
            completion_tokens=result.get("completion_tokens", 0),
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


# ── Guidance mode: writing suggestions instead of prose continuation ──


@router.post("/guidance", response_model=HintResponse)
async def guidance(request: HintRequest):
    cfg = load_config()
    try:
        context = request.context
        if request.use_setup_prefix and request.folder_path:
            prefix = build_settings_prefix(load_settings(request.folder_path))
            if prefix:
                context = prefix + context
        key = "guidance_thinking" if cfg.thinking_enabled else "guidance"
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
            prompt_key=key,
        )
        return HintResponse(
            status="ok",
            hint_text=result["hint_text"],
            reasoning_text=result.get("reasoning_text", ""),
            tokens_used=result["tokens_used"],
            prompt_tokens=result.get("prompt_tokens", 0),
            completion_tokens=result.get("completion_tokens", 0),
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


@router.post("/guidance/memory", response_model=HintResponse)
async def guidance_memory(request: MemoryHintRequest):
    cfg = load_config()
    try:
        context, chapters_used = _build_memory_context(
            request.folder_path,
            request.current_file_path,
            request.cursor_char_position,
            request.start_chapter,
            request.lang,
            request.use_setup_prefix,
        )
        if not context.strip():
            raise ValueError(_err(request.lang, "empty_guide"))

        key = "guidance_memory_thinking" if cfg.thinking_enabled else "guidance_memory"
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
            prompt_key=key,
            prompt_kwargs={"chapters": chapters_used},
        )
        return HintResponse(
            status="ok",
            hint_text=result["hint_text"],
            reasoning_text=result.get("reasoning_text", ""),
            tokens_used=result["tokens_used"],
            prompt_tokens=result.get("prompt_tokens", 0),
            completion_tokens=result.get("completion_tokens", 0),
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
        context = request.context
        if request.use_setup_prefix and request.folder_path:
            prefix = build_settings_prefix(load_settings(request.folder_path))
            if prefix:
                context = prefix + context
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
        )
        return HintResponse(
            status="ok",
            hint_text=result["hint_text"],
            reasoning_text=result.get("reasoning_text", ""),
            tokens_used=result["tokens_used"],
            prompt_tokens=result.get("prompt_tokens", 0),
            completion_tokens=result.get("completion_tokens", 0),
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
