"""Streaming generation endpoints — SSE proxy for LLM output."""

import json
import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from models.generate import GenerateRequest, HintRequest, MemoryHintRequest
from services.config_service import load_config
from services.prompt_service import get_prompt
from services.scan_service import scan_folder
from services.generate_service import (
    _build_context,
    _generate_filename,
    _resolve_filepath,
    MAX_CONTEXT_TOKENS,
    TIMEOUT_SECONDS,
)
from routers.hint_router import _build_memory_context, _err

router = APIRouter(prefix="/api", tags=["stream"])


async def _stream_llm(
    llm_api_url: str,
    llm_api_key: str,
    llm_model: str,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int,
    temperature: float,
    timeout: int = TIMEOUT_SECONDS,
    thinking_enabled: bool = False,
    reasoning_effort: str = "high",
):
    """Generator that yields SSE events from LLM streaming response."""
    payload: dict = {
        "model": llm_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": True,
    }
    if thinking_enabled:
        payload["thinking"] = {"type": "enabled"}
        payload["reasoning_effort"] = reasoning_effort

    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0)) as client:
        async with client.stream(
            "POST",
            llm_api_url,
            headers={
                "Authorization": f"Bearer {llm_api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
        ) as resp:
            if resp.status_code != 200:
                body = await resp.aread()
                raise RuntimeError(f"LLM API error (HTTP {resp.status_code}): {body[:500]}")
            
            full_text = ""
            full_reasoning = ""
            cache_hit = 0
            cache_miss = 0
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                        delta = chunk["choices"][0].get("delta", {})
                        text = delta.get("content", "")
                        event_data: dict = {}
                        if text:
                            full_text += text
                            event_data["text"] = text
                            event_data["accumulated"] = full_text
                        # Only capture reasoning when explicitly in thinking mode
                        if thinking_enabled:
                            reasoning = delta.get("reasoning_content", "")
                            if reasoning:
                                full_reasoning += reasoning
                                event_data["reasoning"] = reasoning
                                event_data["reasoning_accumulated"] = full_reasoning
                        # Capture cache usage from any chunk that has it
                        usage = chunk.get("usage")
                        if usage:
                            cache_hit = usage.get("prompt_cache_hit_tokens", cache_hit)
                            cache_miss = usage.get("prompt_cache_miss_tokens", cache_miss)
                        if event_data:
                            yield f"data: {json.dumps(event_data)}\n\n"
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue
            
            # Final event with full text + reasoning + cache
            final: dict = {"done": True, "full_text": full_text}
            if full_reasoning:
                final["reasoning_text"] = full_reasoning
            if cache_hit or cache_miss:
                final["cache_hit_tokens"] = cache_hit
                final["cache_miss_tokens"] = cache_miss
            yield f"data: {json.dumps(final)}\n\n"


@router.post("/generate/stream")
async def generate_stream(request: GenerateRequest):
    cfg = load_config()
    if not cfg.llm_api_key:
        raise HTTPException(status_code=500, detail="LLM API key not configured")

    chapters, _tw, total_tokens = scan_folder(request.folder_path)
    if total_tokens > MAX_CONTEXT_TOKENS:
        raise HTTPException(status_code=400, detail=f"Context too large: {total_tokens} tokens")

    context = _build_context(chapters)
    accumulated = []

    async def event_stream():
        try:
            async for event in _stream_llm(
                llm_api_url=cfg.llm_api_url,
                llm_api_key=cfg.llm_api_key,
                llm_model=cfg.llm_model,
                system_prompt=get_prompt(request.lang, "draft", words=request.draft_word_count),
                user_prompt=context,
                max_tokens=cfg.llm_draft_max_tokens * 3 if cfg.thinking_enabled else cfg.llm_draft_max_tokens,
                temperature=request.temperature,
                thinking_enabled=cfg.thinking_enabled,
                reasoning_effort=cfg.reasoning_effort,
            ):
                if event.startswith("data: "):
                    try:
                        data = json.loads(event[6:].strip())
                        if data.get("done"):
                            accumulated.append(data.get("full_text", ""))
                    except Exception:
                        pass
                yield event
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

        # Save to file after streaming completes
        text = accumulated[0] if accumulated else ""
        if text:
            filename = _generate_filename(chapters)
            filepath = _resolve_filepath(request.folder_path, filename)
            filepath.write_text(text, encoding="utf-8")
            yield f"data: {json.dumps({'saved': str(filepath), 'filename': filepath.name})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/hint/stream")
async def hint_stream(request: HintRequest):
    cfg = load_config()
    if not cfg.llm_api_key:
        raise HTTPException(status_code=500, detail="LLM API key not configured")

    if not request.context.strip():
        raise HTTPException(status_code=400, detail="No context provided")

    context_trimmed = request.context[-4000:] if len(request.context) > 4000 else request.context

    async def event_stream():
        try:
            # Convert word count → token budget. In thinking mode double it.
            wc = request.hint_word_count
            wc = request.hint_word_count
            hint_prompt = get_prompt(request.lang, "hint_thinking" if cfg.thinking_enabled else "hint", words=wc)
            async for event in _stream_llm(
                llm_api_url=cfg.llm_api_url,
                llm_api_key=cfg.llm_api_key,
                llm_model=cfg.llm_model,
                system_prompt=hint_prompt,
                user_prompt=context_trimmed,
                max_tokens=cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens,
                temperature=request.temperature,
                timeout=None,
                thinking_enabled=cfg.thinking_enabled,
                reasoning_effort=cfg.reasoning_effort,
            ):
                yield event
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/hint/memory/stream")
async def memory_hint_stream(request: MemoryHintRequest):
    cfg = load_config()
    if not cfg.llm_api_key:
        raise HTTPException(status_code=500, detail="LLM API key not configured")

    try:
        context, chapters_used = _build_memory_context(
            request.folder_path,
            request.current_file_path,
            request.cursor_char_position,
            request.start_chapter,
            request.lang,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not context.strip():
        raise HTTPException(status_code=400, detail=_err(request.lang, "empty_context"))

    key = "memory_thinking" if cfg.thinking_enabled else "memory"
    hint_prompt = get_prompt(request.lang, key, words=request.hint_word_count, chapters=chapters_used)

    async def event_stream():
        try:
            async for event in _stream_llm(
                llm_api_url=cfg.llm_api_url,
                llm_api_key=cfg.llm_api_key,
                llm_model=cfg.llm_model,
                system_prompt=hint_prompt,
                user_prompt=context,
                max_tokens=cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens,
                temperature=request.temperature,
                timeout=None,
                thinking_enabled=cfg.thinking_enabled,
                reasoning_effort=cfg.reasoning_effort,
            ):
                yield event
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
