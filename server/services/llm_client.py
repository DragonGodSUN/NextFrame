"""Unified LLM client — single source of truth for calling OpenAI-compatible APIs.

Consolidates the three previously-duplicated call sites:
  - services.generate_service._call_llm      (non-streaming draft)
  - routers.stream_router._stream_llm         (streaming draft/hint/memory)
  - services.hint_service inline httpx        (non-streaming hint/memory)

Responsibilities:
  - Build the request payload (messages, max_tokens, temperature, stream).
  - Inject DeepSeek thinking-mode fields (thinking / reasoning_effort) in one place.
  - Parse DeepSeek disk-cache usage (prompt_cache_hit/miss_tokens).
  - Parse reasoning_content (DeepSeek thinking mode) in one place.
  - Raise a uniform LLMError on non-200 responses.

Provider differences (Ollama lacking cache fields, OpenAI using "reasoning"
instead of "reasoning_content") are isolated here so callers stay simple.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import AsyncIterator

import httpx

from models.config import ConfigData
from services.ssl_context import build_ssl_context

logger = logging.getLogger(__name__)

# Shared defaults — kept here so all three callers agree.
DEFAULT_TIMEOUT = 30
STREAM_CONNECT_TIMEOUT = 10.0


class LLMError(RuntimeError):
    """Raised when the LLM API returns a non-200 response or a malformed body.

    The message embeds the HTTP status and a trimmed body excerpt so routers
    can surface it directly to the frontend without re-formatting.
    """

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass
class LLMResponse:
    """Result of a non-streaming completion."""

    content: str = ""
    reasoning: str = ""               # DeepSeek thinking-mode chain-of-thought
    finish_reason: str = "unknown"
    tokens_used: int = 0
    prompt_tokens: int = 0            # context fed to the model
    completion_tokens: int = 0        # tokens the model generated
    cache_hit_tokens: int = 0         # DeepSeek disk cache hit
    cache_miss_tokens: int = 0        # DeepSeek disk cache miss


@dataclass
class LLMChunk:
    """One incremental event from a streaming completion.

    `text` / `reasoning` are deltas (the new piece). `usage`, when present,
    carries the token-usage snapshot from the final chunk of the stream.
    """

    text: str = ""
    reasoning: str = ""
    done: bool = False
    cache_hit_tokens: int = 0
    cache_miss_tokens: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    # Final assembled text/reasoning, populated only on the terminal chunk.
    full_text: str = ""
    full_reasoning: str = ""


def _build_payload(
    *,
    model: str,
    system: str,
    user: str,
    max_tokens: int,
    temperature: float,
    stream: bool,
    thinking_enabled: bool,
    reasoning_effort: str,
) -> dict:
    """Assemble the OpenAI-compatible chat-completions request body."""
    payload: dict = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": stream,
    }
    # DeepSeek thinking mode (v4-flash/pro, reasoner).
    # Applies only when explicitly enabled; some providers reject unknown keys.
    if thinking_enabled:
        payload["thinking"] = {"type": "enabled"}
        payload["reasoning_effort"] = reasoning_effort
    if stream:
        # OpenAI-standard switch for usage on the final chunk. DeepSeek
        # reports usage regardless, Ollama/Groq accept the field; without
        # it OpenAI-style providers stream no usage at all.
        payload["stream_options"] = {"include_usage": True}
    return payload


def _headers(api_key: str) -> dict:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }


def _extract_usage(usage: dict | None) -> tuple[int, int, int, int, int]:
    """Pull (total, cache_hit, cache_miss, prompt, completion) from a usage
    block, tolerating providers that omit fields (e.g. OpenAI, Ollama).

    Cache fields are normalized across providers: DeepSeek reports
    ``prompt_cache_hit_tokens`` / ``prompt_cache_miss_tokens`` explicitly,
    while OpenAI-style providers put ``cached_tokens`` inside
    ``prompt_tokens_details`` — the miss side is then derived as
    ``prompt - hit`` so the cache-rate display works for both.
    """
    if not usage:
        return 0, 0, 0, 0, 0
    prompt = usage.get("prompt_tokens", 0)
    completion = usage.get("completion_tokens", 0)
    hit = usage.get("prompt_cache_hit_tokens", 0) or (
        (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    )
    miss = usage.get("prompt_cache_miss_tokens", 0) or (
        max(prompt - hit, 0) if prompt else 0
    )
    total = usage.get("total_tokens", 0) or (prompt + completion)
    return total, hit, miss, prompt, completion


class LLMClient:
    """OpenAI-compatible chat completions client.

    Construct once from a ConfigData and reuse across a request. Both
    `complete` and `stream` share the same payload-building logic so
    behaviour cannot drift between the streaming and non-streaming paths.
    """

    def __init__(self, cfg: ConfigData, timeout: int | float | None = DEFAULT_TIMEOUT):
        self.cfg = cfg
        self.timeout = timeout

    # ── Non-streaming ──

    async def complete(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int,
        temperature: float,
        thinking_enabled: bool | None = None,
        reasoning_effort: str | None = None,
    ) -> LLMResponse:
        thinking = self.cfg.thinking_enabled if thinking_enabled is None else thinking_enabled
        effort = self.cfg.reasoning_effort if reasoning_effort is None else reasoning_effort
        payload = _build_payload(
            model=self.cfg.llm_model,
            system=system,
            user=user,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=False,
            thinking_enabled=thinking,
            reasoning_effort=effort,
        )

        timeout = httpx.Timeout(self.timeout) if self.timeout is not None else None
        async with httpx.AsyncClient(timeout=timeout, verify=build_ssl_context()) as client:
            resp = await client.post(
                self.cfg.llm_api_url,
                headers=_headers(self.cfg.llm_api_key),
                json=payload,
            )

        if resp.status_code != 200:
            raise LLMError(
                f"LLM API error (HTTP {resp.status_code}): {resp.text[:500]}",
                status_code=resp.status_code,
            )

        data = resp.json()
        choice = data["choices"][0]
        msg = choice.get("message", {})
        content = msg.get("content") or ""
        reasoning = ""
        # Only surface reasoning when thinking mode is on; some models emit
        # reasoning_content unprompted and callers must not treat it as content.
        if thinking:
            reasoning = msg.get("reasoning_content") or ""

        finish = choice.get("finish_reason", "unknown")
        if finish == "length":
            logger.warning("LLM hit max_tokens limit (finish_reason=length), output ~%d chars", len(content))

        total, cache_hit, cache_miss, prompt, completion = _extract_usage(data.get("usage"))
        return LLMResponse(
            content=content,
            reasoning=reasoning,
            finish_reason=finish,
            tokens_used=total,
            prompt_tokens=prompt,
            completion_tokens=completion,
            cache_hit_tokens=cache_hit,
            cache_miss_tokens=cache_miss,
        )

    # ── Streaming ──

    async def stream(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int,
        temperature: float,
        thinking_enabled: bool | None = None,
        reasoning_effort: str | None = None,
        timeout: int | float | None = ...,
    ) -> AsyncIterator[LLMChunk]:
        """Yield incremental chunks. The final chunk has `done=True` and
        carries the assembled text/reasoning plus any cache usage.

        `timeout=...` (sentinel) means "use the client default". Pass an
        explicit int/float or None (no timeout) to override — e.g. the
        streaming endpoints disable the read timeout.
        """
        thinking = self.cfg.thinking_enabled if thinking_enabled is None else thinking_enabled
        effort = self.cfg.reasoning_effort if reasoning_effort is None else reasoning_effort
        payload = _build_payload(
            model=self.cfg.llm_model,
            system=system,
            user=user,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=True,
            thinking_enabled=thinking,
            reasoning_effort=effort,
        )

        # Resolve timeout sentinel → client default
        effective_timeout = self.timeout if timeout is ... else timeout
        if effective_timeout is None:
            client_timeout = None
        else:
            client_timeout = httpx.Timeout(effective_timeout, connect=STREAM_CONNECT_TIMEOUT)

        full_text = ""
        full_reasoning = ""
        cache_hit = 0
        cache_miss = 0
        prompt = 0
        completion = 0
        total = 0

        async with httpx.AsyncClient(timeout=client_timeout, verify=build_ssl_context()) as client:
            async with client.stream(
                "POST",
                self.cfg.llm_api_url,
                headers=_headers(self.cfg.llm_api_key),
                json=payload,
            ) as resp:
                if resp.status_code != 200:
                    body = await resp.aread()
                    raise LLMError(
                        f"LLM API error (HTTP {resp.status_code}): {body[:500]}",
                        status_code=resp.status_code,
                    )

                async for line in resp.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    try:
                        delta = chunk["choices"][0].get("delta", {})
                    except (KeyError, IndexError):
                        continue

                    text = delta.get("content", "")
                    if text:
                        full_text += text

                    if thinking:
                        r = delta.get("reasoning_content", "")
                        if r:
                            full_reasoning += r

                    u_total, hit, miss, ptoks, ctoks = _extract_usage(chunk.get("usage"))
                    if hit:
                        cache_hit = hit
                    if miss:
                        cache_miss = miss
                    if ptoks:
                        prompt = ptoks
                    if ctoks:
                        completion = ctoks
                    if u_total:
                        total = u_total

                    # Only yield when there's a delta to show; the final
                    # usage-bearing chunk often has empty deltas and is
                    # folded into the terminal event below.
                    if text or (thinking and delta.get("reasoning_content")):
                        yield LLMChunk(
                            text=text,
                            reasoning=delta.get("reasoning_content", "") if thinking else "",
                        )

        # Terminal event — always emitted once, with full assembly + usage.
        yield LLMChunk(
            done=True,
            full_text=full_text,
            full_reasoning=full_reasoning,
            cache_hit_tokens=cache_hit,
            cache_miss_tokens=cache_miss,
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=total,
        )
