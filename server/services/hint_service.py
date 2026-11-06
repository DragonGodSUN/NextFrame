"""Short hint generation service — lightweight, fast, no file save.

Uses the unified LLMClient so payload construction, thinking-mode injection,
and cache-token parsing live in exactly one place (services.llm_client).
"""

from models.config import ConfigData
from services.llm_client import LLMClient, LLMError
from services.prompt_service import get_prompt

TIMEOUT_SECONDS = 30


async def generate_hint(
    context: str,
    temperature: float = 1.2,
    hint_word_count: int = 100,
    llm_api_url: str = "https://api.deepseek.com/v1/chat/completions",
    llm_api_key: str = "",
    llm_model: str = "deepseek-chat",
    thinking_enabled: bool = False,
    reasoning_effort: str = "high",
    llm_max_tokens: int = 2048,
    lang: str = "zh-CN",
    prompt_key: str | None = None,
    prompt_kwargs: dict | None = None,
) -> dict:
    # Build a ConfigData from the router-supplied fields so the LLMClient
    # has everything it needs without changing the router contract.
    cfg = ConfigData(
        llm_api_url=llm_api_url or ConfigData().llm_api_url,
        llm_api_key=llm_api_key,
        llm_model=llm_model,
        thinking_enabled=thinking_enabled,
        reasoning_effort=reasoning_effort,
    )
    client = LLMClient(cfg, timeout=TIMEOUT_SECONDS)
    return await _generate_hint_with_client(
        client, cfg,
        context=context,
        temperature=temperature,
        hint_word_count=hint_word_count,
        llm_max_tokens=llm_max_tokens,
        lang=lang,
        prompt_key=prompt_key,
        prompt_kwargs=prompt_kwargs,
    )


async def generate_hint_with_client(
    client: LLMClient,
    cfg: ConfigData,
    *,
    context: str,
    temperature: float = 1.2,
    hint_word_count: int = 100,
    llm_max_tokens: int = 2048,
    lang: str = "zh-CN",
    prompt_key: str | None = None,
    prompt_kwargs: dict | None = None,
) -> dict:
    """Hint generation using an already-constructed LLMClient.

    Routers that hold a ConfigData should build one LLMClient and pass it
    here (avoids re-reading config inside the service). The legacy
    `generate_hint` above wraps this for backward compatibility.
    """
    return await _generate_hint_with_client(
        client, cfg,
        context=context,
        temperature=temperature,
        hint_word_count=hint_word_count,
        llm_max_tokens=llm_max_tokens,
        lang=lang,
        prompt_key=prompt_key,
        prompt_kwargs=prompt_kwargs,
    )


async def _generate_hint_with_client(
    client: LLMClient,
    cfg: ConfigData,
    *,
    context: str,
    temperature: float,
    hint_word_count: int,
    llm_max_tokens: int,
    lang: str,
    prompt_key: str | None,
    prompt_kwargs: dict | None,
) -> dict:
    if not cfg.llm_api_key:
        raise RuntimeError("LLM API key is not configured.")
    if len(context.strip()) < 2:
        empty_msg = get_prompt(lang, "empty_hint")
        return {
            "hint_text": empty_msg,
            "reasoning_text": "",
            "tokens_used": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }

    # The context is sent as-is: the frontend owns the preceding-text cap
    # (hintContextLimit) and truncates at a sentence/paragraph boundary
    # before calling, keeping the prefix stable for prompt-cache hits.
    effective_tokens = llm_max_tokens * 5 if cfg.thinking_enabled else llm_max_tokens
    key = prompt_key or ("hint_thinking" if cfg.thinking_enabled else "hint")
    pk = prompt_kwargs or {}
    system_content = get_prompt(lang, key, words=hint_word_count, **pk)

    print(f"[HINT] Request: model={cfg.llm_model}, word_count={hint_word_count}, "
          f"max_tokens={effective_tokens}, context_len={len(context)}, "
          f"temp={temperature}, thinking={cfg.thinking_enabled}")

    try:
        resp = await client.complete(
            system=system_content,
            user=context,
            max_tokens=effective_tokens,
            temperature=temperature,
        )
    except LLMError as e:
        # Preserve the historical message shape routers expect.
        raise RuntimeError(str(e)) from e

    hint_text = resp.content.strip()
    reasoning_text = ""
    if cfg.thinking_enabled:
        reasoning_text = resp.reasoning.strip()
        # Historical behaviour: if the model returned only reasoning, surface
        # it as the hint so the user sees *something* rather than an empty card.
        if not hint_text and reasoning_text:
            hint_text = reasoning_text
            reasoning_text = ""

    print(f"[HINT] Response: finish={resp.finish_reason}, "
          f"content_len={len(hint_text)}, reasoning_len={len(reasoning_text)}, "
          f"tokens_used={resp.tokens_used}")

    if resp.cache_hit_tokens or resp.cache_miss_tokens:
        total_prompt = resp.cache_hit_tokens + resp.cache_miss_tokens
        rate = resp.cache_hit_tokens / total_prompt * 100 if total_prompt > 0 else 0
        print(f"[HINT] Cache: hit={resp.cache_hit_tokens}, miss={resp.cache_miss_tokens}, rate={rate:.0f}%")

    if not hint_text:
        print(f"[HINT] EMPTY! finish_reason={resp.finish_reason}")

    return {
        "hint_text": hint_text or "（模型未返回内容，请检查 LLM 配置或后端日志）",
        "reasoning_text": reasoning_text,
        "tokens_used": resp.tokens_used,
        "prompt_tokens": resp.prompt_tokens,
        "completion_tokens": resp.completion_tokens,
        "cache_hit_tokens": resp.cache_hit_tokens,
        "cache_miss_tokens": resp.cache_miss_tokens,
    }
