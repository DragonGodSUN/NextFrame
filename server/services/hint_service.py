"""Short hint generation service — lightweight, fast, no file save."""

import httpx

TIMEOUT_SECONDS = 30


async def generate_hint(
    context: str,
    temperature: float = 1.2,
    max_tokens: int = 100,
    llm_api_url: str = "https://api.deepseek.com/v1/chat/completions",
    llm_api_key: str = "",
    llm_model: str = "deepseek-chat",
) -> dict:
    if not llm_api_key:
        raise RuntimeError("LLM API key is not configured.")
    if len(context.strip()) < 2:
        return {"hint_text": "（请先写一些内容，再按 F2 获取续写提示）", "tokens_used": 0}

    context_trimmed = context[-4000:] if len(context) > 4000 else context

    payload = {
        "model": llm_model,
        "messages": [
            {"role": "system", "content": "续写一个自然段落。直接输出正文。"},
            {"role": "user", "content": context_trimmed},
        ],
        "max_tokens": 1024,
        "temperature": temperature,
    }

    print(f"[HINT] Request: model={llm_model}, max_tokens={payload['max_tokens']}, context_len={len(context_trimmed)}, temp={temperature}")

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
    if not hint_text:
        hint_text = (msg.get("reasoning_content") or "").strip()
    print(f"[HINT] Response: finish={choice.get('finish_reason')}, usage={data.get('usage', {})}, content_len={len(hint_text)}")

    if not hint_text:
        print(f"[HINT] EMPTY! finish_reason={choice.get('finish_reason')}, msg_keys={list(msg.keys())}")
        print(f"[HINT] Raw: {resp.text[:500]}")

    return {
        "hint_text": hint_text or "（模型未返回内容，请检查 LLM 配置或后端日志）",
        "tokens_used": data.get("usage", {}).get("total_tokens", 0),
    }
