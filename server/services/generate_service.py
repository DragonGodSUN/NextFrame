"""Draft generation service — calls LLM API and saves the result."""

from datetime import datetime
from pathlib import Path

import httpx

from models.scan import ChapterInfo
from services.scan_service import scan_folder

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
) -> str:
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        resp = await client.post(
            llm_api_url,
            headers={
                "Authorization": f"Bearer {llm_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": llm_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "max_tokens": max_tokens,
                "temperature": temperature,
                "stream": False,
                "stop": [],
            },
        )
    if resp.status_code != 200:
        raise RuntimeError(f"LLM API error (HTTP {resp.status_code}): {resp.text[:500]}")
    data = resp.json()
    choice = data["choices"][0]
    msg = choice["message"]
    content = msg.get("content") or ""
    finish = choice.get("finish_reason", "unknown")
    if finish == "stop":
        import logging
        logging.warning(f"LLM stopped early (finish_reason=stop), output ~{len(content)} chars")
    return content


async def generate_draft(
    folder_path: str,
    draft_word_count: int = 3000,
    temperature: float = 1.2,
    llm_api_url: str = "",
    llm_api_key: str = "",
    llm_model: str = "deepseek-chat",
) -> dict:
    if not llm_api_key:
        raise RuntimeError("LLM API key is not configured.")

    chapters, _total_words, total_tokens = scan_folder(folder_path)
    if total_tokens > MAX_CONTEXT_TOKENS:
        raise ValueError(f"Total tokens ({total_tokens}) exceed limit ({MAX_CONTEXT_TOKENS})")

    context = _build_context(chapters)

    # DeepSeek: 1 Chinese char ≈ 0.6 token
    max_out = max(int(draft_word_count * 0.6), 500)

    draft = await _call_llm(
        llm_api_url, llm_api_key, llm_model,
        system_prompt=f"续写{draft_word_count}字。直接输出正文。",
        user_prompt=context,
        max_tokens=max_out,
        temperature=temperature,
    )

    # If too short, try up to 2 more continuation passes
    for _ in range(2):
        chars = len(draft.replace("\n", "").replace(" ", ""))
        if chars >= draft_word_count * 0.6:
            break
        more = await _call_llm(
            llm_api_url, llm_api_key, llm_model,
            system_prompt="继续写，不要停，写到自然结束为止。",
            user_prompt=f"{context}\n\n{draft}\n\n---\n继续：",
            max_tokens=max_out,
            temperature=temperature,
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
