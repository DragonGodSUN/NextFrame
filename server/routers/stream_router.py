"""Streaming generation endpoints — SSE proxy for LLM output.

All three streaming paths (draft / hint / memory) now route through the
unified :class:`services.llm_client.LLMClient`, so payload construction,
thinking-mode injection and cache-token parsing live in one place. This
module is responsible only for:

  - building the context (delegating to generate_service / hint_router),
  - converting ``LLMChunk`` events into the SSE wire format the frontend
    ``stream.ts`` expects,
  - persisting the finished draft to ``_续写草稿/``.
"""

import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from models.generate import GenerateRequest, HintRequest, MemoryHintRequest
from services.config_service import load_config
from services.llm_client import LLMClient, LLMError
from services.prompt_service import get_prompt
from services.scan_service import scan_folder
from services.generate_service import (
    _build_context,
    _generate_filename,
    _resolve_filepath,
    MAX_CONTEXT_TOKENS,
)
from routers.hint_router import _build_memory_context, _err
from services.settings_service import build_settings_prefix, load_settings

router = APIRouter(prefix="/api", tags=["stream"])


def _sse(data: dict) -> str:
    """Serialize one SSE data frame."""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _forward_chunks(client: LLMClient, *, system: str, user: str,
                    max_tokens: int, temperature: float, timeout=None):
    """Async generator: drive ``LLMClient.stream`` and emit SSE frames.

    Maintains running ``accumulated`` / ``reasoning_accumulated`` strings so
    each delta frame is self-contained (the frontend prefers the server's
    accumulated value over its own rejoin when present).
    """
    accumulated = ""
    reasoning_accumulated = ""

    async def _gen():
        nonlocal accumulated, reasoning_accumulated
        try:
            async for chunk in client.stream(
                system=system, user=user,
                max_tokens=max_tokens, temperature=temperature, timeout=timeout,
            ):
                if chunk.done:
                    yield _sse({
                        "done": True,
                        "full_text": chunk.full_text,
                        **({"reasoning_text": chunk.full_reasoning}
                           if chunk.full_reasoning else {}),
                        **({"prompt_tokens": chunk.prompt_tokens}
                           if chunk.prompt_tokens else {}),
                        **({"completion_tokens": chunk.completion_tokens}
                           if chunk.completion_tokens else {}),
                        **({"tokens_used": chunk.total_tokens}
                           if chunk.total_tokens else {}),
                        **({"cache_hit_tokens": chunk.cache_hit_tokens}
                           if chunk.cache_hit_tokens else {}),
                        **({"cache_miss_tokens": chunk.cache_miss_tokens}
                           if chunk.cache_miss_tokens else {}),
                    })
                    return

                event: dict = {}
                if chunk.text:
                    accumulated += chunk.text
                    event["text"] = chunk.text
                    event["accumulated"] = accumulated
                if chunk.reasoning:
                    reasoning_accumulated += chunk.reasoning
                    event["reasoning"] = chunk.reasoning
                    event["reasoning_accumulated"] = reasoning_accumulated
                if event:
                    yield _sse(event)
        except LLMError as e:
            yield _sse({"error": str(e)})
        except Exception as e:  # noqa: BLE001 — surface any failure to the client
            yield _sse({"error": str(e)})

    return _gen()


@router.post("/generate/stream")
async def generate_stream(request: GenerateRequest):
    cfg = load_config()
    if not cfg.llm_api_key:
        raise HTTPException(status_code=500, detail="LLM API key not configured")

    chapters, _tw, total_tokens = scan_folder(request.folder_path)
    if total_tokens > MAX_CONTEXT_TOKENS:
        raise HTTPException(status_code=400, detail=f"Context too large: {total_tokens} tokens")

    prefix = build_settings_prefix(load_settings(request.folder_path)) if request.use_setup_prefix else ""
    context = _build_context(chapters, prefix=prefix)
    client = LLMClient(cfg)
    max_out = cfg.llm_draft_max_tokens * 3 if cfg.thinking_enabled else cfg.llm_draft_max_tokens
    system_prompt = get_prompt(request.lang, "draft", words=request.draft_word_count)

    full_text_holder = {"text": ""}

    async def event_stream():
        # Drive the forwarder, capturing the final text so we can save after.
        async for frame in _forward_chunks(
            client, system=system_prompt, user=context,
            max_tokens=max_out, temperature=request.temperature,
        ):
            # Peek at terminal frames to capture the assembled draft.
            if frame.startswith("data: "):
                try:
                    data = json.loads(frame[6:].strip())
                    if data.get("done"):
                        full_text_holder["text"] = data.get("full_text", "")
                except Exception:  # noqa: BLE001
                    pass
            yield frame

        # Persist to _续写草稿/ after the stream completes.
        text = full_text_holder["text"]
        if text:
            filename = _generate_filename(chapters)
            filepath = _resolve_filepath(request.folder_path, filename)
            filepath.write_text(text, encoding="utf-8")
            yield _sse({"saved": str(filepath), "filename": filepath.name})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/hint/stream")
async def hint_stream(request: HintRequest):
    cfg = load_config()
    if not cfg.llm_api_key:
        raise HTTPException(status_code=500, detail="LLM API key not configured")

    if not request.context.strip():
        raise HTTPException(status_code=400, detail="No context provided")

    # Same order as the non-stream /hint endpoint: settings prefix first,
    # full context as-is (the frontend owns the preceding-text cap).
    context = request.context
    if request.use_setup_prefix and request.folder_path:
        prefix = build_settings_prefix(load_settings(request.folder_path))
        if prefix:
            context = prefix + context
    client = LLMClient(cfg)
    wc = request.hint_word_count
    hint_prompt = get_prompt(request.lang, "hint_thinking" if cfg.thinking_enabled else "hint", words=wc)
    max_out = cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens

    async def event_stream():
        async for frame in _forward_chunks(
            client, system=hint_prompt, user=context,
            max_tokens=max_out, temperature=request.temperature, timeout=None,
        ):
            yield frame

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
            request.use_setup_prefix,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not context.strip():
        raise HTTPException(status_code=400, detail=_err(request.lang, "empty_context"))

    key = "memory_thinking" if cfg.thinking_enabled else "memory"
    hint_prompt = get_prompt(request.lang, key, words=request.hint_word_count, chapters=chapters_used)
    client = LLMClient(cfg)
    max_out = cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens

    async def event_stream():
        async for frame in _forward_chunks(
            client, system=hint_prompt, user=context,
            max_tokens=max_out, temperature=request.temperature, timeout=None,
        ):
            yield frame

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/hint/guidance/stream")
async def guidance_stream(request: HintRequest):
    cfg = load_config()
    if not cfg.llm_api_key:
        raise HTTPException(status_code=500, detail="LLM API key not configured")

    if not request.context.strip():
        raise HTTPException(status_code=400, detail="No context provided")

    # Same order as the non-stream /guidance endpoint: settings prefix
    # first, full context as-is (the frontend owns the preceding-text cap).
    context = request.context
    if request.use_setup_prefix and request.folder_path:
        prefix = build_settings_prefix(load_settings(request.folder_path))
        if prefix:
            context = prefix + context
    client = LLMClient(cfg)
    wc = request.hint_word_count
    key = "guidance_thinking" if cfg.thinking_enabled else "guidance"
    guide_prompt = get_prompt(request.lang, key, words=wc)
    max_out = cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens

    async def event_stream():
        async for frame in _forward_chunks(
            client, system=guide_prompt, user=context,
            max_tokens=max_out, temperature=request.temperature, timeout=None,
        ):
            yield frame

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/hint/guidance/memory/stream")
async def guidance_memory_stream(request: MemoryHintRequest):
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
            request.use_setup_prefix,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if not context.strip():
        raise HTTPException(status_code=400, detail=_err(request.lang, "empty_guide"))

    key = "guidance_memory_thinking" if cfg.thinking_enabled else "guidance_memory"
    guide_prompt = get_prompt(request.lang, key, words=request.hint_word_count, chapters=chapters_used)
    client = LLMClient(cfg)
    max_out = cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens

    async def event_stream():
        async for frame in _forward_chunks(
            client, system=guide_prompt, user=context,
            max_tokens=max_out, temperature=request.temperature, timeout=None,
        ):
            yield frame

    return StreamingResponse(event_stream(), media_type="text/event-stream")
