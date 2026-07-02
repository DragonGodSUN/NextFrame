"""Short hint generation service — lightweight, fast, no file save."""

import httpx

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
    skip_trim: bool = False,
    prompt_key: str | None = None,
    prompt_kwargs: dict | None = None,
) -> dict:
    if not llm_api_key:
        raise RuntimeError("LLM API key is not configured.")
    if len(context.strip()) < 2:
        empty_msg = get_prompt(lang, "empty_hint")
        return {"hint_text": empty_msg, "reasoning_text": "", "tokens_used": 0}

    context_trimmed = context if skip_trim else (context[-4000:] if len(context) > 4000 else context)

    # Fixed max_tokens from config. In thinking mode, reasoning consumes
    # a large portion — multiply to leave room for actual content.
    effective_tokens = llm_max_tokens * 5 if thinking_enabled else llm_max_tokens
    if prompt_key:
        key = prompt_key
    else:
        key = "hint_thinking" if thinking_enabled else "hint"
    pk = prompt_kwargs or {}
    system_content = get_prompt(lang, key, words=hint_word_count, **pk)

    payload: dict = {
        "model": llm_model,
        "messages": [
            {"role": "system", "content": system_content},
            {"role": "user", "content": context_trimmed},
        ],
        "max_tokens": effective_tokens,
        "temperature": temperature,
    }

    # DeepSeek thinking mode
    if thinking_enabled:
        payload["thinking"] = {"type": "enabled"}
        payload["reasoning_effort"] = reasoning_effort

    print(f"[HINT] Request: model={llm_model}, word_count={hint_word_count}, max_tokens={effective_tokens}, "
          f"context_len={len(context_trimmed)}, temp={temperature}, thinking={thinking_enabled}")

    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        resp = await client.post(
            llm_api_url,
            headers={
                "Authorization": f"Bearer {llm_api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
        )

    if resp.status_code != 200:
        raise RuntimeError(f"LLM API error (HTTP {resp.status_code}): {resp.text[:300]}")

    data = resp.json()
    choice = data["choices"][0]
    msg = choice.get("message", {})
    hint_text = (msg.get("content") or "").strip()
    # Only capture reasoning when thinking mode is explicitly enabled.
    # Some models (e.g., DeepSeek-V3.2) may return reasoning_content
    # even without the thinking flag — ignore it in that case.
    reasoning_text = ""
    if thinking_enabled:
        reasoning_text = (msg.get("reasoning_content") or "").strip()
        if not hint_text and reasoning_text:
            hint_text = reasoning_text
            reasoning_text = ""

    print(f"[HINT] Response: finish={choice.get('finish_reason')}, "
          f"content_len={len(hint_text)}, reasoning_len={len(reasoning_text)}, "
          f"usage={data.get('usage', {})}")

    if not hint_text:
        print(f"[HINT] EMPTY! finish_reason={choice.get('finish_reason')}, msg_keys={list(msg.keys())}")
        print(f"[HINT] Raw: {resp.text[:500]}")

    usage = data.get("usage", {})
    cache_hit = usage.get("prompt_cache_hit_tokens", 0)
    cache_miss = usage.get("prompt_cache_miss_tokens", 0)
    if cache_hit or cache_miss:
        total_prompt = cache_hit + cache_miss
        rate = cache_hit / total_prompt * 100 if total_prompt > 0 else 0
        print(f"[HINT] Cache: hit={cache_hit}, miss={cache_miss}, rate={rate:.0f}%")

    return {
        "hint_text": hint_text or "（模型未返回内容，请检查 LLM 配置或后端日志）",
        "reasoning_text": reasoning_text,
        "tokens_used": usage.get("total_tokens", 0),
        "cache_hit_tokens": cache_hit,
        "cache_miss_tokens": cache_miss,
    }
