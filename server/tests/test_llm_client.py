"""Tests for the unified LLMClient.

Uses ``respx`` to mock the OpenAI-compatible endpoint so we can assert the
client builds the right payload, handles thinking mode, parses cache usage,
maps errors, and streams deltas correctly — without touching a real LLM.

These tests are the contract that lets us safely refactor the three former
call sites (generate_service / hint_service / stream_router) onto LLMClient.
"""

import json

import httpx
import pytest
import respx

from models.config import ConfigData
from services.llm_client import DEFAULT_TIMEOUT, LLMChunk, LLMClient, LLMError, LLMResponse

LLM_URL = "https://mock.llm/v1/chat/completions"


def _cfg(**overrides) -> ConfigData:
    base = dict(
        llm_api_url=LLM_URL,
        llm_api_key="sk-test",
        llm_model="mock-model",
        thinking_enabled=False,
        reasoning_effort="high",
    )
    base.update(overrides)
    return ConfigData(**base)


def _completion(content="hello", reasoning=None, finish="stop",
                cache_hit=0, cache_miss=0, total=10, prompt=0, completion=0):
    """Build a non-streaming chat-completion JSON body."""
    msg = {"content": content}
    if reasoning is not None:
        msg["reasoning_content"] = reasoning
    usage = {"total_tokens": total}
    if cache_hit:
        usage["prompt_cache_hit_tokens"] = cache_hit
    if cache_miss:
        usage["prompt_cache_miss_tokens"] = cache_miss
    if prompt:
        usage["prompt_tokens"] = prompt
    if completion:
        usage["completion_tokens"] = completion
    return {
        "choices": [{"message": msg, "finish_reason": finish}],
        "usage": usage,
    }


def _sse_lines(*chunks):
    """Serialize streaming chunks into SSE wire format (one 'data: ' line each)."""
    out = []
    for c in chunks:
        out.append("data: " + json.dumps(c, ensure_ascii=False))
    out.append("data: [DONE]")
    return "\n".join(out)


# ── Non-streaming: payload & response parsing ──


class TestComplete:
    @pytest.mark.asyncio
    @respx.mock
    async def test_basic_complete(self):
        route = respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion("你好")))
        client = LLMClient(_cfg())

        resp = await client.complete(system="sys", user="usr", max_tokens=100, temperature=0.7)

        assert isinstance(resp, LLMResponse)
        assert resp.content == "你好"
        assert resp.finish_reason == "stop"
        # Payload sanity: messages, max_tokens, temperature, stream=False
        sent = json.loads(route.calls[0].request.content)
        assert sent["model"] == "mock-model"
        assert sent["messages"] == [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "usr"},
        ]
        assert sent["max_tokens"] == 100
        assert sent["temperature"] == 0.7
        assert sent["stream"] is False
        assert "thinking" not in sent  # thinking off
        assert "stream_options" not in sent  # usage switch is streaming-only

    @pytest.mark.asyncio
    @respx.mock
    async def test_auth_header(self):
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion()))
        client = LLMClient(_cfg(llm_api_key="sk-secret"))
        await client.complete(system="s", user="u", max_tokens=10, temperature=1.0)
        assert route_or_die().request.headers["authorization"] == "Bearer sk-secret"

    @pytest.mark.asyncio
    @respx.mock
    async def test_thinking_mode_injects_payload_and_parses_reasoning(self):
        route = respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(content="正文", reasoning="推理"))
        )
        client = LLMClient(_cfg(thinking_enabled=True, reasoning_effort="max"))

        resp = await client.complete(system="s", user="u", max_tokens=10, temperature=1.0)

        sent = json.loads(route.calls[0].request.content)
        assert sent["thinking"] == {"type": "enabled"}
        assert sent["reasoning_effort"] == "max"
        assert resp.content == "正文"
        assert resp.reasoning == "推理"

    @pytest.mark.asyncio
    @respx.mock
    async def test_reasoning_ignored_when_thinking_off(self):
        # Model emits reasoning_content even without the flag — client must NOT surface it.
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(content="正文", reasoning="推理"))
        )
        client = LLMClient(_cfg(thinking_enabled=False))
        resp = await client.complete(system="s", user="u", max_tokens=10, temperature=1.0)
        assert resp.reasoning == ""

    @pytest.mark.asyncio
    @respx.mock
    async def test_cache_tokens_parsed(self):
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(
                cache_hit=800, cache_miss=200, total=1000, prompt=1000, completion=77,
            ))
        )
        client = LLMClient(_cfg())
        resp = await client.complete(system="s", user="u", max_tokens=10, temperature=1.0)
        assert resp.cache_hit_tokens == 800
        assert resp.cache_miss_tokens == 200
        assert resp.tokens_used == 1000
        assert resp.prompt_tokens == 1000
        assert resp.completion_tokens == 77

    @pytest.mark.asyncio
    @respx.mock
    async def test_openai_style_cached_tokens_normalized(self):
        """OpenAI-style providers hide the cache hit inside
        prompt_tokens_details and never report a miss — derive it."""
        usage = {
            "total_tokens": 1100,
            "prompt_tokens": 1000,
            "completion_tokens": 100,
            "prompt_tokens_details": {"cached_tokens": 800},
        }
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
            "usage": usage,
        }))
        client = LLMClient(_cfg())
        resp = await client.complete(system="s", user="u", max_tokens=10, temperature=1.0)
        assert resp.cache_hit_tokens == 800
        assert resp.cache_miss_tokens == 200  # prompt - hit
        assert resp.prompt_tokens == 1000
        assert resp.completion_tokens == 100
        assert resp.tokens_used == 1100

    @pytest.mark.asyncio
    @respx.mock
    async def test_cache_tokens_absent_defaults_zero(self):
        # Providers like Ollama don't return cache fields — must not crash.
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion()))
        client = LLMClient(_cfg())
        resp = await client.complete(system="s", user="u", max_tokens=10, temperature=1.0)
        assert resp.cache_hit_tokens == 0
        assert resp.cache_miss_tokens == 0

    @pytest.mark.asyncio
    @respx.mock
    async def test_non_200_raises_llm_error_with_status(self):
        respx.post(LLM_URL).mock(return_value=httpx.Response(429, text="rate limited"))
        client = LLMClient(_cfg())
        with pytest.raises(LLMError) as ei:
            await client.complete(system="s", user="u", max_tokens=10, temperature=1.0)
        assert ei.value.status_code == 429
        assert "429" in str(ei.value)

    @pytest.mark.asyncio
    @respx.mock
    async def test_empty_content_returns_empty_string(self):
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(content=""))
        )
        client = LLMClient(_cfg())
        resp = await client.complete(system="s", user="u", max_tokens=10, temperature=1.0)
        assert resp.content == ""


# ── Streaming ──


class TestStream:
    @pytest.mark.asyncio
    @respx.mock
    async def test_stream_yields_text_deltas_then_terminal(self):
        chunks = [
            {"choices": [{"delta": {"content": "你好"}}]},
            {"choices": [{"delta": {"content": "世界"}}]},
        ]
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, text=_sse_lines(*chunks))
        )
        client = LLMClient(_cfg())

        collected = []
        async for c in client.stream(system="s", user="u", max_tokens=50, temperature=1.0):
            collected.append(c)

        # Two text deltas + one terminal
        assert len(collected) == 3
        assert collected[0].text == "你好"
        assert collected[1].text == "世界"
        assert collected[2].done is True
        assert collected[2].full_text == "你好世界"

    @pytest.mark.asyncio
    @respx.mock
    async def test_stream_reasoning_only_when_thinking_on(self):
        chunks = [
            {"choices": [{"delta": {"reasoning_content": "思考"}}]},
            {"choices": [{"delta": {"content": "结论"}}]},
        ]
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, text=_sse_lines(*chunks))
        )
        client_thinking = LLMClient(_cfg(thinking_enabled=True))
        collected = []
        async for c in client_thinking.stream(system="s", user="u", max_tokens=50, temperature=1.0):
            collected.append(c)

        # reasoning delta + text delta + terminal
        assert len(collected) == 3
        assert collected[0].reasoning == "思考"
        assert collected[1].text == "结论"
        assert collected[2].full_reasoning == "思考"

    @pytest.mark.asyncio
    @respx.mock
    async def test_stream_reasoning_dropped_when_thinking_off(self):
        chunks = [
            {"choices": [{"delta": {"reasoning_content": "思考"}}]},
            {"choices": [{"delta": {"content": "结论"}}]},
        ]
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, text=_sse_lines(*chunks))
        )
        client_off = LLMClient(_cfg(thinking_enabled=False))
        collected = []
        async for c in client_off.stream(system="s", user="u", max_tokens=50, temperature=1.0):
            collected.append(c)

        # Reasoning delta suppressed → only text delta + terminal
        assert len(collected) == 2
        assert collected[0].text == "结论"
        assert collected[1].full_reasoning == ""

    @pytest.mark.asyncio
    @respx.mock
    async def test_stream_captures_cache_from_usage(self):
        chunks = [
            {"choices": [{"delta": {"content": "x"}}]},
            {"choices": [{"delta": {}}],
             "usage": {"prompt_cache_hit_tokens": 500, "prompt_cache_miss_tokens": 100}},
        ]
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, text=_sse_lines(*chunks))
        )
        client = LLMClient(_cfg())
        collected = []
        async for c in client.stream(system="s", user="u", max_tokens=50, temperature=1.0):
            collected.append(c)

        terminal = collected[-1]
        assert terminal.done is True
        assert terminal.cache_hit_tokens == 500
        assert terminal.cache_miss_tokens == 100

    @pytest.mark.asyncio
    @respx.mock
    async def test_stream_captures_prompt_completion_split(self):
        """The terminal chunk must carry the input/output split (and the
        payload asks the provider for usage via stream_options)."""
        chunks = [
            {"choices": [{"delta": {"content": "x"}}]},
            {"choices": [{"delta": {}}],
             "usage": {"prompt_tokens": 1234, "completion_tokens": 56, "total_tokens": 1290}},
        ]
        route = respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, text=_sse_lines(*chunks))
        )
        client = LLMClient(_cfg())
        collected = []
        async for c in client.stream(system="s", user="u", max_tokens=50, temperature=1.0):
            collected.append(c)

        sent = json.loads(route.calls[0].request.content)
        assert sent["stream_options"] == {"include_usage": True}
        terminal = collected[-1]
        assert terminal.prompt_tokens == 1234
        assert terminal.completion_tokens == 56
        assert terminal.total_tokens == 1290

    @pytest.mark.asyncio
    @respx.mock
    async def test_stream_non_200_raises_llm_error(self):
        respx.post(LLM_URL).mock(return_value=httpx.Response(500, text="boom"))
        client = LLMClient(_cfg())
        with pytest.raises(LLMError) as ei:
            async for _ in client.stream(system="s", user="u", max_tokens=50, temperature=1.0):
                pass
        assert ei.value.status_code == 500

    @pytest.mark.asyncio
    @respx.mock
    async def test_stream_handles_malformed_lines_gracefully(self):
        # A garbage line mid-stream must not abort iteration.
        body = "data: {bad json}\n" + _sse_lines({"choices": [{"delta": {"content": "ok"}}]})
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, text=body))
        client = LLMClient(_cfg())
        collected = []
        async for c in client.stream(system="s", user="u", max_tokens=50, temperature=1.0):
            collected.append(c)
        assert collected[-1].full_text == "ok"

    @pytest.mark.asyncio
    @respx.mock
    async def test_stream_terminal_always_emitted(self):
        # Even an empty stream must produce one terminal chunk.
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, text="data: [DONE]"))
        client = LLMClient(_cfg())
        collected = []
        async for c in client.stream(system="s", user="u", max_tokens=50, temperature=1.0):
            collected.append(c)
        assert len(collected) == 1
        assert collected[0].done is True
        assert collected[0].full_text == ""


# ── Constructor / defaults ──


class TestConstructor:
    def test_default_timeout(self):
        client = LLMClient(_cfg())
        assert client.timeout == DEFAULT_TIMEOUT

    def test_custom_timeout(self):
        client = LLMClient(_cfg(), timeout=60)
        assert client.timeout == 60

    def test_none_timeout_allowed(self):
        client = LLMClient(_cfg(), timeout=None)
        assert client.timeout is None


def route_or_die():
    """Helper to fetch the recorded respx call (used by header assertions)."""
    # respx stores calls on the mocker; respx.calls gives access.
    assert len(respx.calls) >= 1, "no HTTP call was recorded"
    return respx.calls[0]
