"""Draft generation service — calls LLM API and saves the result.

Uses the unified LLMClient so the non-streaming path here stays in lock-step
with the streaming path in stream_router (single payload builder, single
cache/reasoning parser).
"""

import logging
from datetime import datetime
from pathlib import Path

from models.config import ConfigData
from models.scan import ChapterInfo
from services.llm_client import LLMClient, LLMError
from services.scan_service import scan_folder
from services.settings_service import build_settings_prefix, load_settings
from services.prompt_service import get_prompt

# Kept as module-level constants because stream_router imports them.
TIMEOUT_SECONDS = 30
MAX_CONTEXT_TOKENS = 1_000_000
DRAFT_DIR_NAME = "_续写草稿"

logger = logging.getLogger(__name__)


def _build_context(chapters: list[ChapterInfo], prefix: str = "") -> str:
    parts: list[str] = []
    for ch in chapters:
        text = Path(ch.path).read_text(encoding="utf-8")
        parts.append(f"# {ch.name}\n\n{text}")
    body = "\n\n---\n\n".join(parts)
    # Prepend the project setup (characters/style/world) as a stable prefix.
    # Keeping it first maximises DeepSeek disk-cache hits since the setup
    # rarely changes between generations.
    if prefix:
        return prefix + body
    return body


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
    use_setup_prefix: bool = True,
) -> dict:
    if not llm_api_key:
        raise RuntimeError("LLM API key is not configured.")

    cfg = ConfigData(
        llm_api_url=llm_api_url or ConfigData().llm_api_url,
        llm_api_key=llm_api_key,
        llm_model=llm_model,
        thinking_enabled=thinking_enabled,
        reasoning_effort=reasoning_effort,
    )
    client = LLMClient(cfg, timeout=TIMEOUT_SECONDS)

    chapters, _total_words, total_tokens = scan_folder(folder_path)
    if total_tokens > MAX_CONTEXT_TOKENS:
        raise ValueError(f"Total tokens ({total_tokens}) exceed limit ({MAX_CONTEXT_TOKENS})")

    prefix = build_settings_prefix(load_settings(folder_path)) if use_setup_prefix else ""
    context = _build_context(chapters, prefix=prefix)

    # Fixed max_tokens per call (configured in .env).
    # In thinking mode, reasoning tokens eat the budget — triple it.
    max_out = llm_max_tokens * 3 if thinking_enabled else llm_max_tokens

    system_prompt = get_prompt(lang, "draft", words=draft_word_count)

    try:
        resp = await client.complete(
            system=system_prompt,
            user=context,
            max_tokens=max_out,
            temperature=temperature,
        )
    except LLMError as e:
        raise RuntimeError(str(e)) from e
    draft = resp.content

    # If short, continue until target word count is reached.
    # Max 5 continuation passes; each subsequent pass uses the cumulative
    # draft as context so the model knows how much has been written.
    target_chars = draft_word_count
    for i in range(5):
        chars = len(draft.replace("\n", "").replace(" ", ""))
        if chars >= target_chars:
            break
        remaining = max(target_chars - chars, 0)
        logger.info("Draft continuation pass %d/5: %d/%d chars, %d remaining",
                    i + 1, chars, target_chars, remaining)
        try:
            more = await client.complete(
                system=get_prompt(lang, "draft_continue", remaining=remaining),
                user=f"{context}\n\n{draft}\n\n---\n继续：",
                max_tokens=max_out,
                temperature=temperature,
            )
        except LLMError as e:
            raise RuntimeError(str(e)) from e
        draft = draft + "\n\n" + more.content

    filename = _generate_filename(chapters)
    file_path = _resolve_filepath(folder_path, filename)
    file_path.write_text(draft, encoding="utf-8")

    return {
        "file_path": str(file_path),
        "file_name": file_path.name,
        "draft_content": draft,
        "tokens_used": 0,
    }
