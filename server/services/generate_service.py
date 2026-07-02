"""Draft generation service — calls LLM API and saves the result."""

from datetime import datetime
from pathlib import Path

import httpx

from models.scan import ChapterInfo
from services.scan_service import scan_folder
from services.prompt_service import get_prompt

TIMEOUT_SECONDS = 30
MAX_CONTEXT_TOKENS = 1_000_000
DRAFT_DIR_NAME = "_续写草稿"


def _build_context(chapters: list[ChapterInfo]) -> str:
    parts: list[str] = []
    for ch in chapters:
        text = Path(ch.path).read_text(encoding="utf-8")
        parts.append(f"# {ch.name}\n\n{text}")
    return "\n\n---\n\n".join(parts)


def _generate_filename(chapters: list[ChapterInfo]) -> str:
    import re
    last = chapters[-1] if chapters else None
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    if last:
        clean_name = re.sub(r"^\d+[_\-\s]*", "", last.name)
        idx = f"{last.index:02d}_" if last.index > 0 else ""
        return f"{idx}{clean_name}_续写_{ts}.md"
    return f"续写_{ts}.md"


def _resolve_filepath(folder_path: str, filename: str) -> Path:
    draft_dir = Path(folder_path) / DRAFT_DIR_NAME
    draft_dir.mkdir(parents=True, exist_ok=True)
    candidate = draft_dir / filename
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    counter = 1
    while True:
        candidate = draft_dir / f"{stem}_{counter}{candidate.suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


async def _call_llm(
    llm_api_url: str,
    llm_api_key: str,
    llm_model: str,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int,
    temperature: float,
    thinking_enabled: bool = False,
    reasoning_effort: str = "high",
) -> str:
    payload: dict = {
        "model": llm_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": False,
    }
    # DeepSeek thinking mode (v4-flash/pro, reasoner)
    if thinking_enabled:
        payload["thinking"] = {"type": "enabled"}
        payload["reasoning_effort"] = reasoning_effort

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
        raise RuntimeError(f"LLM API error (HTTP {resp.status_code}): {resp.text[:500]}")
    data = resp.json()
    choice = data["choices"][0]
    msg = choice["message"]
    content = msg.get("content") or ""
    # Only log reasoning when thinking mode is explicitly enabled
    if thinking_enabled:
        reasoning = msg.get("reasoning_content") or ""
        if reasoning:
            import logging
            logging.info(f"LLM reasoning: {len(reasoning)} chars")
    finish = choice.get("finish_reason", "unknown")
    if finish == "length":
        import logging
        logging.warning(f"LLM hit max_tokens limit (finish_reason=length), output ~{len(content)} chars")
    return content


async def generate_draft(
    folder_path: str,
    draft_word_count: int = 3000,
    temperature: float = 1.2,
    llm_api_url: str = "",
    llm_api_key: str = "",
    llm_model: str = "deepseek-chat",
    thinking_enabled: bool = False,
    reasoning_effort: str = "high",
    llm_max_tokens: int = 2048,
    lang: str = "zh-CN",
) -> dict:
    if not llm_api_key:
        raise RuntimeError("LLM API key is not configured.")

    chapters, _total_words, total_tokens = scan_folder(folder_path)
    if total_tokens > MAX_CONTEXT_TOKENS:
        raise ValueError(f"Total tokens ({total_tokens}) exceed limit ({MAX_CONTEXT_TOKENS})")

    context = _build_context(chapters)

    # Fixed max_tokens per call (configured in .env).
    # In thinking mode, reasoning tokens eat the budget — triple it.
    max_out = llm_max_tokens * 3 if thinking_enabled else llm_max_tokens

    system_prompt = get_prompt(lang, "draft", words=draft_word_count)

    draft = await _call_llm(
        llm_api_url, llm_api_key, llm_model,
        system_prompt=system_prompt,
        user_prompt=context,
        max_tokens=max_out,
        temperature=temperature,
        thinking_enabled=thinking_enabled,
        reasoning_effort=reasoning_effort,
    )

    # If short, continue until target word count is reached.
    # Max 5 continuation passes; each subsequent pass uses the cumulative
    # draft as context so the model knows how much has been written.
    target_chars = draft_word_count
    for i in range(5):
        chars = len(draft.replace("\n", "").replace(" ", ""))
        if chars >= target_chars:
            break
        remaining = max(target_chars - chars, 0)
        import logging
        logging.info(f"Draft continuation pass {i+1}/5: {chars}/{target_chars} chars, {remaining} remaining")
        more = await _call_llm(
            llm_api_url, llm_api_key, llm_model,
            system_prompt=get_prompt(lang, "draft_continue", remaining=remaining),
            user_prompt=f"{context}\n\n{draft}\n\n---\n继续：",
            max_tokens=max_out,
            temperature=temperature,
            thinking_enabled=thinking_enabled,
            reasoning_effort=reasoning_effort,
        )
        draft = draft + "\n\n" + more

    filename = _generate_filename(chapters)
    file_path = _resolve_filepath(folder_path, filename)
    file_path.write_text(draft, encoding="utf-8")

    return {
        "file_path": str(file_path),
        "file_name": file_path.name,
        "draft_content": draft,
        "tokens_used": 0,
    }
