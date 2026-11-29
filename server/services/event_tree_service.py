"""Event tree service — weave written chapters into the main axis and
speculate fictional future branches.

Incremental contract (the module's core promise):
- A chapter whose current content hash matches the stored one is never
  re-decomposed — 「先前的文章未修改，则之前的事件线保持不变」.
- Chapters that changed on disk are reported stale and left untouched;
  re-weaving them is an explicit act (full or per-chapter rebuild).
- Speculation only ever appends ``fictional`` nodes; written nodes are
  produced exclusively by weaving.

Mutation safety: every LLM decomposition happens *before* the tree is
mutated, so a failed call leaves the previous event line intact.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from datetime import datetime
from pathlib import Path

from models.config import ConfigData
from services import event_tree_records, event_tree_store, file_service, generate_service
from services.llm_client import LLMClient
from services.prompt_service import get_prompt
from services.settings_service import build_settings_prefix, load_settings

logger = logging.getLogger(__name__)

MIN_EVENTS_PER_RUN = 1
MAX_EVENTS_PER_RUN = 10
# Continuation rounds on top of the first draft call (generate-service
# parity: 首次 1 次 + 续写 ≤ 5 次).
MAX_DRAFT_ROUNDS = 5


class LLMOutputError(ValueError):
    """The LLM reply could not be parsed into the expected event JSON."""


def chapter_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_events_payload(text: str) -> tuple[list[dict], str]:
    """Extract ``(events, chapter_summary)`` from an LLM reply.

    Expected shape: ``{"summary": "本章简述", "events": [{"title", "summary"}]}``.
    A bare array (models ignoring the wrapper) is accepted with an empty
    summary. Tolerates code fences and prose around the payload; raises
    :class:`LLMOutputError` when nothing parsable remains.
    """
    candidate = text.strip()
    # Strip a wrapping code fence if the model added one anyway.
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.lower().startswith("json"):
            candidate = candidate[4:]
    candidate = candidate.strip()

    parsed = None
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        opens = [i for i in (candidate.find("["), candidate.find("{")) if i != -1]
        closes = [i for i in (candidate.rfind("]"), candidate.rfind("}")) if i != -1]
        if opens and closes:
            start, end = min(opens), max(closes)
            try:
                parsed = json.loads(candidate[start : end + 1])
            except json.JSONDecodeError:
                parsed = None

    summary = ""
    if isinstance(parsed, dict):
        summary = str(parsed.get("summary") or "").strip()
        parsed = next((v for v in parsed.values() if isinstance(v, list)), None)
    if not isinstance(parsed, list):
        raise LLMOutputError(f"LLM 输出无法解析为事件 JSON：{text[:200]}")

    events: list[dict] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        events.append({
            "title": title,
            "summary": str(item.get("summary") or "").strip(),
            "anchor": str(item.get("anchor") or "").strip(),
        })
    if not events:
        raise LLMOutputError(f"LLM 输出中没有有效事件：{text[:200]}")
    return events, summary


def parse_events_json(text: str) -> list[dict]:
    """Events only (chapter summary discarded) — compatibility wrapper."""
    return parse_events_payload(text)[0]


def _resolve_anchors(events: list[dict], chapter_text: str) -> list[dict]:
    """Pin each event to its place in the chapter: the LLM's verbatim quote
    ("anchor") is located in the text and turned into char offsets. Quotes
    are searched monotonically forward first (events are chronological),
    falling back to a global search. Unfound quotes keep the text but no
    offsets (anchor misalignment is impossible by construction: the text
    hash is what decides staleness)."""
    resolved: list[dict] = []
    search_from = 0
    for e in events:
        quote = (e.get("anchor") or "").strip()
        start = end = None
        if quote:
            pos = chapter_text.find(quote, search_from)
            if pos == -1:
                pos = chapter_text.find(quote)
            if pos != -1:
                start, end = pos, pos + len(quote)
                search_from = end
        resolved.append({
            "title": e["title"],
            "summary": e["summary"],
            "anchor_text": quote or None,
            "anchor_start": start,
            "anchor_end": end,
        })
    return resolved


# ── Chapter enumeration ──


def _list_chapters(folder_path: str) -> list[dict]:
    """Chapter files in disk order (list_files sorts by chapter number);
    files without a parseable chapter number cannot be ordered, so the
    axis ignores them."""
    return [c for c in file_service.list_files(folder_path) if c["index"] > 0]


def _chapter_texts(chapters: list[dict]) -> dict[int, str]:
    return {c["index"]: Path(c["path"]).read_text(encoding="utf-8") for c in chapters}


def chapter_status(tree: dict, folder_path: str) -> dict[str, dict]:
    """Per-chapter woven/stale flags against the files on disk right now."""
    status: dict[str, dict] = {}
    try:
        chapters = _list_chapters(folder_path)
    except (FileNotFoundError, NotADirectoryError):
        return status
    for c in chapters:
        stored = tree.get("chapters", {}).get(str(c["index"]))
        entry = {"name": c["name"], "woven": False, "stale": False}
        if stored:
            entry["woven"] = True
            text = Path(c["path"]).read_text(encoding="utf-8")
            entry["stale"] = stored.get("hash") != chapter_hash(text)
        status[str(c["index"])] = entry
    return status


# ── Axis helpers ──


def _node_number(node: dict) -> int:
    try:
        return int(str(node.get("id", "")).lstrip("n"))
    except ValueError:
        return 0


def _chapter_events(tree: dict, chapter_index: int) -> list[dict]:
    events = [
        n
        for n in tree["nodes"]
        if n.get("kind") == "written" and n.get("chapter_index") == chapter_index
    ]
    events.sort(key=_node_number)
    return events


def _axis_anchor_before(tree: dict, chapters: list[dict], chapter_index: int) -> str | None:
    """Id of the last written event of the nearest preceding woven chapter
    (the head-tail link between chapters)."""
    for c in sorted((c for c in chapters if c["index"] < chapter_index), key=lambda c: c["index"], reverse=True):
        events = _chapter_events(tree, c["index"])
        if events:
            return events[-1]["id"]
    return None


def _next_chapter_first(tree: dict, chapters: list[dict], chapter_index: int) -> dict | None:
    """First written event of the nearest following woven chapter."""
    for c in sorted((c for c in chapters if c["index"] > chapter_index), key=lambda c: c["index"]):
        events = _chapter_events(tree, c["index"])
        if events:
            return events[0]
    return None


def _append_event_chain(
    tree: dict, events: list[dict], chapter_index: int, anchor_id: str | None
) -> list[dict]:
    created = []
    parent = anchor_id
    for e in events:
        node = event_tree_store.add_node(
            tree,
            kind="written",
            title=e["title"],
            summary=e["summary"],
            parent_id=parent,
            chapter_index=chapter_index,
            anchor_text=e.get("anchor_text"),
            anchor_start=e.get("anchor_start"),
            anchor_end=e.get("anchor_end"),
        )
        created.append(node)
        parent = node["id"]
    return created


def _first_event_id(tree: dict, chapter_index: int) -> str | None:
    events = _chapter_events(tree, chapter_index)
    return events[0]["id"] if events else None


# ── LLM decomposition ──

_LINE_EVENT_RE = re.compile(r"^\s*(?:\d+\s*[.、)）]|[-*•])\s*(.+)$")


def parse_events_lines(text: str) -> list[dict]:
    """Last-resort extraction for models that ignore the JSON format:
    ``1. 标题：摘要`` / ``- 标题：摘要`` style lines become events."""
    events: list[dict] = []
    for raw in (text or "").splitlines():
        m = _LINE_EVENT_RE.match(raw)
        if not m:
            continue
        body = m.group(1).strip()
        if not body:
            continue
        parts = re.split(r"[:：]", body, maxsplit=1)
        if len(parts) == 2 and parts[0].strip():
            events.append({"title": parts[0].strip(), "summary": parts[1].strip()})
        else:
            events.append({"title": body[:30], "summary": ""})
    return events


async def _complete_events(
    client: LLMClient,
    system: str,
    user: str,
    cfg: ConfigData,
    *,
    temperature: float,
) -> tuple[list[dict], str, int]:
    """complete() + robust parsing: one corrective retry when the model
    replies with an empty array / unparseable prose, then a line-format
    fallback before giving up. Every failure logs the raw output.
    Returns ``(events, chapter_summary, tokens)``."""
    max_out = cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens
    tokens = 0
    resp = await client.complete(
        system=system, user=user, max_tokens=max_out, temperature=temperature
    )
    tokens += resp.tokens_used
    try:
        events, summary = parse_events_payload(resp.content)
        return events, summary, tokens
    except LLMOutputError:
        logger.warning("Event JSON parse failed (attempt 1): %.800s", resp.content)

    retry_user = (
        f"{user}\n\n【重试】你上一次的回复是：{resp.content[:300]}\n"
        "它无法解析为事件 JSON 数组，或是空数组。请严格只输出一个**非空**的 JSON 数组，"
        '形如 [{"title": "事件标题", "summary": "事件摘要"}]，'
        "其中至少包含 1 个事件对象，不要输出任何其他文字、解释或代码围栏。"
    )
    resp2 = await client.complete(
        system=system, user=retry_user, max_tokens=max_out, temperature=temperature
    )
    tokens += resp2.tokens_used
    try:
        events, summary = parse_events_payload(resp2.content)
        return events, summary, tokens
    except LLMOutputError:
        logger.warning("Event JSON parse failed (attempt 2): %.800s", resp2.content)

    # Models that ignore JSON often still answer numbered lines.
    events = parse_events_lines(resp.content) or parse_events_lines(resp2.content)
    if not events:
        raise LLMOutputError(
            f"LLM 输出中没有有效事件（已重试一次），最后原始输出：{(resp2.content or resp.content)[:200]}"
        ) from None
    return events, "", tokens


async def _complete_events_stream(
    client: LLMClient,
    system: str,
    user: str,
    cfg: ConfigData,
    *,
    temperature: float,
    on_delta=None,
    on_frame=None,
) -> tuple[list[dict], str, int]:
    """Streaming twin of :func:`_complete_events`: raw LLM deltas go to
    ``on_delta`` (the monitor console), parse-retry/fallback milestones to
    ``on_frame``. Same corrective-retry + line-fallback contract.
    Returns ``(events, chapter_summary, tokens)``."""
    max_out = cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens

    async def _attempt(prompt: str) -> tuple[str, int]:
        text = ""
        tokens = 0
        async for chunk in client.stream(
            system=system, user=prompt, max_tokens=max_out,
            temperature=temperature, timeout=None,
        ):
            if chunk.done:
                text = chunk.full_text or text
                tokens = chunk.total_tokens or tokens
            elif chunk.text and on_delta is not None:
                await on_delta(chunk.text)
        return text, tokens

    text, tokens = await _attempt(user)
    try:
        events, summary = parse_events_payload(text)
        return events, summary, tokens
    except LLMOutputError:
        logger.warning("Event JSON parse failed (attempt 1): %.800s", text)

    if on_frame is not None:
        await on_frame({"type": "retry", "excerpt": text[:160]})
    retry_user = (
        f"{user}\n\n【重试】你上一次的回复是：{text[:300]}\n"
        "它无法解析为事件 JSON 数组，或是空数组。请严格只输出一个**非空**的 JSON 数组，"
        '形如 [{"title": "事件标题", "summary": "事件摘要"}]，'
        "其中至少包含 1 个事件对象，不要输出任何其他文字、解释或代码围栏。"
    )
    text2, tokens2 = await _attempt(retry_user)
    tokens += tokens2
    try:
        events, summary = parse_events_payload(text2)
        return events, summary, tokens
    except LLMOutputError:
        logger.warning("Event JSON parse failed (attempt 2): %.800s", text2)

    events = parse_events_lines(text) or parse_events_lines(text2)
    if events and on_frame is not None:
        await on_frame({"type": "fallback"})
    if not events:
        raise LLMOutputError(
            f"LLM 输出中没有有效事件（已重试一次），最后原始输出：{(text2 or text)[:200]}"
        ) from None
    return events, "", tokens


async def _decompose_chapter(
    chapter_name: str, text: str, cfg: ConfigData, lang: str,
    on_delta=None, on_frame=None,
) -> tuple[list[dict], str, int]:
    client = LLMClient(cfg)
    system = get_prompt(lang, "event_weave")
    user = f"# {chapter_name}\n\n{text}"
    # Decomposition is an extraction task: low temperature beats the global
    # creative temperature for reliable, non-empty JSON.
    if on_delta is None:
        return await _complete_events(client, system, user, cfg, temperature=0.2)
    return await _complete_events_stream(
        client, system, user, cfg, temperature=0.2, on_delta=on_delta, on_frame=on_frame
    )


def _register_chapter(tree: dict, index: int, name: str, text: str, summary: str = "") -> None:
    tree["chapters"][str(index)] = {
        "hash": chapter_hash(text),
        "name": name,
        "summary": (summary or "").strip()[:200],
    }


def _stream_callbacks(emit, chapter_index: int | None) -> tuple[object, object]:
    """on_delta/on_frame pair forwarding monitor frames for one chapter;
    (None, None) when there is no monitor (plain non-streaming weave)."""
    if emit is None:
        return None, None

    async def on_delta(text: str) -> None:
        await emit({"type": "token", "chapter_index": chapter_index, "text": text})

    async def on_frame(frame: dict) -> None:
        await emit({"chapter_index": chapter_index, **frame})

    return on_delta, on_frame


# ── Weave (编织 / 重构) ──


async def weave(
    folder_path: str,
    mode: str,
    cfg: ConfigData,
    lang: str = "zh-CN",
    chapter_index: int | None = None,
) -> dict:
    folder = Path(folder_path)
    if not folder.is_dir():
        raise FileNotFoundError(f"Project folder not found: {folder_path}")

    chapters = _list_chapters(folder_path)
    texts = _chapter_texts(chapters)
    # 空章节（占位文件）没有可拆解的正文——模型只会回个空数组，直接跳过。
    chapters = [c for c in chapters if texts[c["index"]].strip()]
    tree = event_tree_store.load_tree(folder_path)

    if mode == "full":
        result = await _weave_full(tree, chapters, texts, cfg, lang)
    elif mode == "chapter":
        if chapter_index is None or chapter_index not in texts:
            raise ValueError(f"章节不存在：chapter_index={chapter_index}")
        result = await _weave_chapter(tree, chapters, texts, cfg, lang, chapter_index)
    elif mode == "new":
        result = await _weave_new(tree, chapters, texts, cfg, lang)
    else:
        raise ValueError(f"未知的编织模式：{mode}")

    event_tree_store.save_tree(folder_path, tree)
    _write_weave_record(folder_path, mode, result)
    return {
        "woven": result["woven"],
        "stale": result["stale"],
        "tokens_used": result["tokens"],
    }


def _write_weave_record(folder_path: str, mode: str, result: dict) -> None:
    """One markdown record per weave run (恢复用载荷在围栏 JSON 里)。"""
    chapters_data = result.get("chapters_data", [])
    event_tree_records.write_record(
        folder_path,
        "weave",
        {"mode": mode, "chapters": chapters_data},
        [
            f"模式: {mode}",
            f"章节: {', '.join(str(d['index']) for d in chapters_data) or '（无）'}",
            f"tokens: {result.get('tokens', 0)}",
        ],
    )


async def _weave_new(
    tree: dict, chapters: list[dict], texts: dict[int, str], cfg: ConfigData, lang: str,
    emit=None,
) -> dict:
    """Weave only chapters that have never been decomposed. Unchanged
    chapters cost zero LLM calls; changed chapters are reported stale."""
    woven: list[int] = []
    stale: list[int] = []
    tokens = 0
    chapters_data: list[dict] = []
    pending = [c["index"] for c in chapters if not tree["chapters"].get(str(c["index"]))]
    for c in chapters:
        idx = c["index"]
        stored = tree["chapters"].get(str(idx))
        if stored:
            if stored.get("hash") == chapter_hash(texts[idx]):
                if emit is not None:
                    await emit({"type": "skip", "chapter_index": idx, "reason": "unchanged"})
                continue  # 未修改 → 事件线保持不变
            if emit is not None:
                await emit({"type": "skip", "chapter_index": idx, "reason": "stale"})
            stale.append(idx)
            continue
        on_delta, on_frame = _stream_callbacks(emit, idx)
        if emit is not None:
            await emit({
                "type": "chapter_start", "chapter_index": idx, "name": c["name"],
                "position": len(woven) + 1, "total": len(pending),
            })
        events, summary, used = await _decompose_chapter(
            c["name"], texts[idx], cfg, lang, on_delta=on_delta, on_frame=on_frame
        )
        tokens += used
        events = _resolve_anchors(events, texts[idx])
        anchor = _axis_anchor_before(tree, chapters, idx)
        created = _append_event_chain(tree, events, idx, anchor)
        _register_chapter(tree, idx, c["name"], texts[idx], summary)
        woven.append(idx)
        chapters_data.append({
            "index": idx, "name": c["name"],
            "hash": chapter_hash(texts[idx]), "summary": summary, "events": events,
        })
        # New chapter slotted between woven ones: re-link the following
        # chapter's head so the axis stays one continuous chain.
        nxt = _next_chapter_first(tree, chapters, idx)
        if nxt is not None and created:
            nxt["parent_id"] = created[-1]["id"]
        if emit is not None:
            await emit({
                "type": "chapter_done", "chapter_index": idx,
                "events": len(events), "tokens": used,
            })
    return {"woven": woven, "stale": stale, "tokens": tokens, "chapters_data": chapters_data}


async def _weave_full(
    tree: dict, chapters: list[dict], texts: dict[int, str], cfg: ConfigData, lang: str,
    emit=None,
) -> dict:
    """Rebuild the whole main axis. All chapters decompose first; only a
    fully successful run swaps the document, so failures keep the old line."""
    results: dict[int, tuple[list[dict], str, int]] = {}
    tokens = 0
    total = len(chapters)
    for position, c in enumerate(chapters, start=1):
        idx = c["index"]
        on_delta, on_frame = _stream_callbacks(emit, idx)
        if emit is not None:
            await emit({
                "type": "chapter_start", "chapter_index": idx, "name": c["name"],
                "position": position, "total": total,
            })
        events, summary, used = await _decompose_chapter(
            c["name"], texts[idx], cfg, lang, on_delta=on_delta, on_frame=on_frame
        )
        results[idx] = (_resolve_anchors(events, texts[idx]), summary, used)
        tokens += used
        if emit is not None:
            await emit({
                "type": "chapter_done", "chapter_index": idx,
                "events": len(results[idx][0]), "tokens": used,
            })

    removed_ids = [n["id"] for n in tree["nodes"] if n.get("kind") == "written"]
    removed = set(removed_ids)
    tree["nodes"] = [n for n in tree["nodes"] if n.get("kind") != "written"]
    tree["chapters"] = {}

    anchor: str | None = None
    first_of: dict[int, str] = {}
    chapters_data: list[dict] = []
    for idx in sorted(results):
        events_r, summary_r, _used = results[idx]
        created = _append_event_chain(tree, events_r, idx, anchor)
        if created:
            first_of[idx] = created[0]["id"]
            anchor = created[-1]["id"]
        name = next(c["name"] for c in chapters if c["index"] == idx)
        _register_chapter(tree, idx, name, texts[idx], summary_r)
        chapters_data.append({
            "index": idx, "name": name,
            "hash": chapter_hash(texts[idx]), "summary": summary_r, "events": events_r,
        })

    # Fictional branches re-attach to the head of their origin chapter so a
    # rebuild doesn't orphan the speculation work (chapter gone → axis tail).
    tail_id = anchor
    for n in tree["nodes"]:
        if n.get("kind") != "fictional":
            continue
        if n.get("parent_id") is None or n.get("parent_id") in removed:
            origin_idx = n.get("origin_chapter_index")
            n["parent_id"] = first_of.get(origin_idx) or tail_id
    return {
        "woven": sorted(results),
        "stale": [],
        "tokens": tokens,
        "chapters_data": chapters_data,
    }


async def _weave_chapter(
    tree: dict,
    chapters: list[dict],
    texts: dict[int, str],
    cfg: ConfigData,
    lang: str,
    chapter_index: int,
    emit=None,
) -> dict:
    """Rebuild one chapter in place: old events swap for new ones and the
    chain (prev tail → new events → next head) plus any fictional branches
    that hung off the old events are re-anchored."""
    idx = chapter_index
    c = next(c for c in chapters if c["index"] == idx)
    on_delta, on_frame = _stream_callbacks(emit, idx)
    if emit is not None:
        await emit({
            "type": "chapter_start", "chapter_index": idx, "name": c["name"],
            "position": 1, "total": 1,
        })
    events, summary, tokens = await _decompose_chapter(
        c["name"], texts[idx], cfg, lang, on_delta=on_delta, on_frame=on_frame
    )
    events = _resolve_anchors(events, texts[idx])

    anchor = _axis_anchor_before(tree, chapters, idx)
    nxt = _next_chapter_first(tree, chapters, idx)
    removed_ids = [n["id"] for n in _chapter_events(tree, idx)]
    removed = set(removed_ids)
    event_tree_store.remove_nodes(tree, removed_ids)

    created = _append_event_chain(tree, events, idx, anchor)
    _register_chapter(tree, idx, c["name"], texts[idx], summary)
    if nxt is not None and created:
        nxt["parent_id"] = created[-1]["id"]

    head = created[0]["id"] if created else None
    if created:
        tail_id = created[-1]["id"]
    else:
        axis_tail = event_tree_store.main_axis_tail(tree)
        tail_id = axis_tail["id"] if axis_tail else None
    for n in tree["nodes"]:
        if n.get("kind") == "fictional" and n.get("parent_id") in removed:
            n["parent_id"] = head or tail_id
    if emit is not None:
        await emit({
            "type": "chapter_done", "chapter_index": idx,
            "events": len(events), "tokens": tokens,
        })
    return {
        "woven": [idx],
        "stale": [],
        "tokens": tokens,
        "chapters_data": [{
            "index": idx, "name": c["name"],
            "hash": chapter_hash(texts[idx]), "summary": summary, "events": events,
        }],
    }


# ── Speculate (虚构推演) ──


def _origin_anchor(tree: dict, origin: dict) -> tuple[int | None, int | None]:
    """The written chapter + char offset the speculation hangs off: the
    origin's own anchor for written nodes, else the nearest written
    ancestor's anchor (fictional branches inherit their root's anchor)."""
    node: dict | None = origin
    while node is not None:
        if node.get("kind") == "written":
            return node.get("chapter_index"), node.get("anchor_start")
        parent_id = node.get("parent_id")
        node = event_tree_store.get_node(tree, parent_id) if parent_id else None
    return None, None


def _preceding_text(
    chapters: list[dict], texts: dict[int, str], origin_chapter: int | None, anchor: int | None,
) -> tuple[str, list[tuple[int, int, int]]]:
    """Raw chapter text strictly BEFORE the origin's anchor: earlier chapters
    in full plus the origin chapter up to ``anchor`` (no anchor → chapter end).
    Returns (text, [(chapter_index, seg_start, seg_end)]) for cap bookkeeping."""
    if origin_chapter is None:
        return "", []
    segments: list[tuple[int, int, int]] = []
    buf = ""
    for c in chapters:
        idx = c["index"]
        if idx > origin_chapter:
            break
        if idx < origin_chapter:
            body_text = texts[idx]
        else:
            body_text = texts[idx][:anchor] if anchor is not None else texts[idx]
        if not body_text.strip():
            continue
        seg = f"# {c['name']}\n\n{body_text}"
        segments.append((idx, len(buf), len(buf) + len(seg)))
        buf += seg
    return buf, segments


def _tail_cap(text: str, cap: int, segments: list[tuple[int, int, int]]) -> tuple[str, list[int]]:
    """Keep the text tail nearest the anchor; whole leading chapters that
    fall outside the cap are reported for digest fallback."""
    if cap <= 0 or len(text) <= cap:
        return text, []
    kept_start = len(text) - cap
    nl = text.find("\n", kept_start)
    if nl != -1:
        kept_start = nl + 1
    omitted = [idx for (idx, _s, e) in segments if e <= kept_start]
    return text[kept_start:], omitted


def _speculate_parts(
    tree: dict, folder_path: str, origin: dict, count: int, cap: int,
    direction: str = "",
) -> list[str]:
    """User-content blocks for a speculation run.

    Per the module contract the model speculates from the ORIGINAL TEXT
    preceding the origin's anchor (not the event line): earlier chapters in
    full, the origin chapter up to the anchor, tail-capped. Chapters pushed
    out of the window degrade to their chapter digests (章节级简述); a
    fictional origin additionally carries its branch's fictional path
    (those events have no source text). A non-empty ``direction`` is the
    author's steering hint and is injected as its own block."""
    settings_prefix = build_settings_prefix(load_settings(folder_path))
    chapters = _list_chapters(folder_path)
    texts = _chapter_texts(chapters)

    origin_chapter, anchor = _origin_anchor(tree, origin)
    raw, segments = _preceding_text(chapters, texts, origin_chapter, anchor)
    body, omitted = _tail_cap(raw, cap, segments)

    parts: list[str] = []
    if settings_prefix:
        parts.append(settings_prefix)
    digest_lines = []
    for idx in omitted:
        digest = (tree.get("chapters", {}).get(str(idx), {}).get("summary") or "").strip()
        if digest:
            digest_lines.append(f"第{idx}章：{digest}")
    if digest_lines:
        parts.append("……（更早章节原文已略，仅存章节简述）\n" + "\n".join(digest_lines))
    parts.append("# 推演锚点之前的原文（作者已写）\n\n" + (body or "（暂无原文）"))
    if origin.get("kind") == "fictional":
        branch_lines = _branch_path(tree, origin)
        if branch_lines:
            parts.append("# 既有虚构推演（作者未写，本分支目前走向）\n\n" + "\n".join(branch_lines))
    direction = (direction or "").strip()
    if direction:
        parts.append(f"# 推演方向（作者要求，事件走向必须遵循）\n\n{direction}")
    parts.append(
        f"推演起点：〈{origin['title']}〉——{origin['summary']}\n"
        f"请据此推演其后 {count} 个虚构的未来事件。"
    )
    return parts


def _branch_path(tree: dict, origin: dict) -> list[str]:
    """Fictional ancestors of the origin (oldest first) + the origin itself."""
    chain: list[dict] = []
    current: dict | None = origin
    while current is not None and current.get("kind") == "fictional":
        chain.append(current)
        parent_id = current.get("parent_id")
        current = event_tree_store.get_node(tree, parent_id) if parent_id else None
    chain.reverse()
    return [
        f"（{n.get('branch_label') or '虚构'}）{n['title']}：{n['summary']}" for n in chain
    ]


def _branch_origin_chapter(origin: dict) -> int | None:
    """Chapter a new branch grew from: the origin's own chapter for written
    origins, else the branch root's recorded origin (inherited down the chain)."""
    if origin.get("kind") == "written":
        return origin.get("chapter_index")
    return origin.get("origin_chapter_index")


def _build_speculation_nodes(
    tree: dict, origin: dict, events: list[dict], attach: str
) -> list[str]:
    """Attach the speculated events at the origin; returns created ids in
    chain order. Mutates the tree (caller saves)."""
    created_ids: list[str] = []
    parent = origin["id"]
    if attach == "new_branch":
        root = event_tree_store.add_node(
            tree,
            kind="fictional",
            title=events[0]["title"],
            summary=events[0]["summary"],
            parent_id=origin["id"],
            branch_label=event_tree_store.next_branch_label(tree, origin["id"]),
            origin_chapter_index=_branch_origin_chapter(origin),
        )
        created_ids.append(root["id"])
        parent = root["id"]
        events = events[1:]
    elif attach != "append":
        raise ValueError(f"未知的挂接方式：{attach}")

    for e in events:
        node = event_tree_store.add_node(
            tree,
            kind="fictional",
            title=e["title"],
            summary=e["summary"],
            parent_id=parent,
        )
        created_ids.append(node["id"])
        parent = node["id"]
    return created_ids


def _draft_leg_user(parts: list[str], events: list[dict]) -> str:
    """User content for the draft leg: the speculation context plus the
    events as ordered plot beats."""
    beats = "\n".join(
        f"{i}. {e['title']}：{e['summary']}" for i, e in enumerate(events, 1)
    )
    return "\n\n".join([
        *parts,
        "# 本次推演的事件（按顺序作为情节节拍）\n\n" + beats,
    ])


def _draft_chars(text: str) -> int:
    """Char count the draft box uses (newlines/spaces excluded) — the same
    yardstick as draft_router's char_count and generate_service's stop rule."""
    return len(text.replace("\n", "").replace(" ", ""))


def _continue_draft_user(draft_user: str, draft: str) -> str:
    """Per-round user content for a continuation: full context + everything
    written so far + the 继续 marker (generate-service idiom)."""
    return f"{draft_user}\n\n{draft}\n\n---\n继续："


async def _complete_draft(
    client: LLMClient, system: str, user: str, cfg: ConfigData,
    lang: str, target_chars: int,
) -> tuple[str, int]:
    """Plain-prose draft leg with the generate-service continuation loop:
    keep calling ``draft_continue`` until the target char count is met or
    ``MAX_DRAFT_ROUNDS`` continuation rounds are spent. A failing
    continuation round keeps the accumulated prose (first-call failures
    propagate — the caller degrades to ``draft_error``)."""
    max_out = cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens
    resp = await client.complete(
        system=system, user=user, max_tokens=max_out, temperature=cfg.temperature
    )
    draft = (resp.content or "").strip()
    tokens = resp.tokens_used
    for _ in range(MAX_DRAFT_ROUNDS):
        if _draft_chars(draft) >= target_chars:
            break
        remaining = max(target_chars - _draft_chars(draft), 0)
        try:
            more = await client.complete(
                system=get_prompt(lang, "draft_continue", remaining=remaining),
                user=_continue_draft_user(user, draft),
                max_tokens=max_out, temperature=cfg.temperature,
            )
        except Exception as e:  # noqa: BLE001 — keep what we already have
            logger.warning("Draft continuation round failed: %s", e)
            break
        more_text = (more.content or "").strip()
        if more_text:
            draft = draft + "\n\n" + more_text
        tokens += more.tokens_used
    return draft, tokens


async def _stream_draft(
    client: LLMClient, system: str, user: str, cfg: ConfigData,
    lang: str, target_chars: int, emit,
) -> tuple[str, int]:
    """Streaming twin of :func:`_complete_draft`; deltas go out as
    ``draft_token`` frames (a ``\\n\\n`` separator frame opens each
    continuation round) so the monitor console shows the prose live."""
    max_out = cfg.llm_max_tokens * 5 if cfg.thinking_enabled else cfg.llm_max_tokens
    text = ""
    tokens = 0
    for round_no in range(MAX_DRAFT_ROUNDS + 1):
        if round_no == 0:
            round_system, round_user = system, user
        else:
            remaining = max(target_chars - _draft_chars(text), 0)
            round_system = get_prompt(lang, "draft_continue", remaining=remaining)
            round_user = _continue_draft_user(user, text)
        round_text = ""
        round_open = False
        try:
            async for chunk in client.stream(
                system=round_system, user=round_user, max_tokens=max_out,
                temperature=cfg.temperature, timeout=None,
            ):
                if chunk.done:
                    round_text = chunk.full_text or round_text
                    tokens += chunk.total_tokens or 0
                elif chunk.text:
                    if round_no > 0 and not round_open:
                        # Open the continuation segment lazily — an empty
                        # round emits no separator at all.
                        await emit({"type": "draft_token", "text": "\n\n"})
                        round_open = True
                    round_text += chunk.text
                    await emit({"type": "draft_token", "text": chunk.text})
        except Exception as e:  # noqa: BLE001
            if round_no == 0:
                raise  # first call fails the whole leg (caller degrades)
            logger.warning("Draft continuation round failed: %s", e)
            break
        stripped = round_text.strip()
        if round_no == 0:
            text = stripped
        elif stripped:
            text = f"{text}\n\n{stripped}"
        if _draft_chars(text) >= target_chars:
            break
    return text, tokens


def _safe_draft_stem(title: str) -> str:
    """Filesystem-safe name fragment from the origin's title."""
    return re.sub(r'[\\/:*?"<>|\r\n\t ]+', "", title or "")[:24]


def _save_draft_file(folder_path: str, title: str, draft: str) -> str:
    """Write the speculation draft into the project's draft box
    (``_续写草稿/``, bare prose like every other draft there) and return
    its absolute path. Name: ``推演_{title}_{ts}.md`` with ``_1/_2``
    collision suffixes (generate-service idiom)."""
    box = Path(folder_path) / generate_service.DRAFT_DIR_NAME
    box.mkdir(parents=True, exist_ok=True)
    stem = _safe_draft_stem(title)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"推演_{stem}_{ts}" if stem else f"推演_{ts}"
    path = box / f"{base}.md"
    counter = 1
    while path.exists():
        path = box / f"{base}_{counter}.md"
        counter += 1
    path.write_text(draft, encoding="utf-8")
    return str(path.resolve())


def _store_draft(
    tree: dict, created_ids: list[str], draft: str, draft_file: str | None = None
) -> None:
    """Attach the draft preview + file link to the run's first created node."""
    if not created_ids:
        return
    node = event_tree_store.get_node(tree, created_ids[0])
    if node is not None:
        node["draft"] = draft[:event_tree_store.DRAFT_EXCERPT_MAX]
        node["draft_file"] = draft_file


async def speculate(
    folder_path: str,
    origin_node_id: str,
    count: int,
    attach: str,
    cfg: ConfigData,
    lang: str = "zh-CN",
    direction: str = "",
    draft: bool = False,
    draft_chars: int = 500,
) -> dict:
    folder = Path(folder_path)
    if not folder.is_dir():
        raise FileNotFoundError(f"Project folder not found: {folder_path}")
    tree = event_tree_store.load_tree(folder_path)
    origin = event_tree_store.get_node(tree, origin_node_id)
    if origin is None:
        raise ValueError(f"节点不存在：{origin_node_id}")

    count = max(MIN_EVENTS_PER_RUN, min(MAX_EVENTS_PER_RUN, count))
    parts = _speculate_parts(
        tree, folder_path, origin, count, cfg.event_tree_context_chars, direction
    )

    client = LLMClient(cfg)
    system = get_prompt(lang, "event_speculate", origin=origin["title"], count=count)
    events, _digest, tokens_used = await _complete_events(
        client, system, "\n\n".join(parts), cfg, temperature=cfg.temperature
    )
    events = events[:count]

    created_ids = _build_speculation_nodes(tree, origin, events, attach)

    draft_text: str | None = None
    draft_file: str | None = None
    draft_error: str | None = None
    if draft and events:
        draft_system = get_prompt(
            lang, "event_speculate_draft", origin=origin["title"], chars=draft_chars
        )
        try:
            draft_text, used = await _complete_draft(
                client, draft_system, _draft_leg_user(parts, events), cfg,
                lang, draft_chars,
            )
            tokens_used += used
            draft_file = _save_draft_file(folder_path, origin["title"], draft_text)
        except Exception as e:  # noqa: BLE001 — events must survive a draft failure
            logger.warning("Speculate draft leg failed: %s", e)
            draft_error = str(e)
            draft_text = None
        else:
            _store_draft(tree, created_ids, draft_text, draft_file)

    event_tree_store.save_tree(folder_path, tree)
    _write_speculate_record(
        folder_path, origin, events, attach, created_ids,
        direction=direction, draft=draft_text,
    )
    return {
        "created_ids": created_ids,
        "tokens_used": tokens_used,
        "draft": draft_text,
        "draft_file": draft_file,
        "draft_error": draft_error,
    }


def _write_speculate_record(
    folder_path: str,
    origin: dict,
    events: list[dict],
    attach: str,
    created_ids: list[str],
    direction: str = "",
    draft: str | None = None,
) -> None:
    """One markdown record per speculate run (恢复用载荷在围栏 JSON 里)。"""
    direction = (direction or "").strip()
    event_tree_records.write_record(
        folder_path,
        "speculate",
        {
            "origin_id": origin["id"],
            "origin_title": origin["title"],
            "attach": attach,
            "direction": direction,
            "events": events,
            "draft": draft,
        },
        [
            f"起点: 〈{origin['title']}〉({origin['id']})",
            f"挂接: {attach}",
            f"事件数: {len(events)}",
            f"方向: {direction or '无'}",
            f"草稿: {len(draft)}字" if draft else "草稿: 无",
        ],
    )


# ── Streaming entries (监控台) ──


def _queue_frames(run):
    """Turn ``async run(emit)`` into a live frame stream: the work runs in a
    task that pushes frames through an unbounded queue while the generator
    drains them as they land. Any exception becomes an ``error`` frame; the
    caller's tree mutations are NOT saved unless ``run`` saves them itself
    (先拆后换 holds even mid-stream)."""
    async def gen():
        q: asyncio.Queue = asyncio.Queue()
        sentinel = object()

        async def emit(frame: dict) -> None:
            await q.put(frame)

        async def runner():
            try:
                await run(emit)
            except Exception as e:  # noqa: BLE001 — surfaced as an error frame
                logger.exception("Event tree stream failed")
                await q.put({"type": "error", "message": str(e)})
            finally:
                await q.put(sentinel)

        task = asyncio.create_task(runner())
        try:
            while True:
                frame = await q.get()
                if frame is sentinel:
                    break
                yield frame
        finally:
            if not task.done():
                task.cancel()

    return gen()


async def weave_stream(
    folder_path: str,
    mode: str,
    cfg: ConfigData,
    lang: str = "zh-CN",
    chapter_index: int | None = None,
):
    """Streaming weave: validates eagerly (404/400 semantics preserved),
    then returns an async generator of monitor frames ending in a ``done``
    frame that carries the saved tree."""
    folder = Path(folder_path)
    if not folder.is_dir():
        raise FileNotFoundError(f"Project folder not found: {folder_path}")
    if mode not in ("new", "full", "chapter"):
        raise ValueError(f"未知的编织模式：{mode}")

    chapters = _list_chapters(folder_path)
    texts = _chapter_texts(chapters)
    chapters = [c for c in chapters if texts[c["index"]].strip()]
    if mode == "chapter" and (chapter_index is None or chapter_index not in texts):
        raise ValueError(f"章节不存在：chapter_index={chapter_index}")
    tree = event_tree_store.load_tree(folder_path)

    async def run(emit):
        if mode == "full":
            result = await _weave_full(tree, chapters, texts, cfg, lang, emit=emit)
        elif mode == "chapter":
            result = await _weave_chapter(
                tree, chapters, texts, cfg, lang, chapter_index, emit=emit
            )
        else:
            result = await _weave_new(tree, chapters, texts, cfg, lang, emit=emit)
        event_tree_store.save_tree(folder_path, tree)
        _write_weave_record(folder_path, mode, result)
        await emit({
            "type": "done", "woven": result["woven"], "stale": result["stale"],
            "tokens_used": result["tokens"], "tree": tree,
        })

    return _queue_frames(run)


async def speculate_stream(
    folder_path: str,
    origin_node_id: str,
    count: int,
    attach: str,
    cfg: ConfigData,
    lang: str = "zh-CN",
    direction: str = "",
    draft: bool = False,
    draft_chars: int = 500,
):
    """Streaming speculate: raw LLM deltas + retry/fallback frames, then a
    ``done`` frame with the created ids and the saved tree. With ``draft``
    the speculated events are followed by a second streaming leg whose
    deltas go out as ``draft_token`` frames — a draft failure degrades to a
    ``draft_error`` frame and the events still save."""
    folder = Path(folder_path)
    if not folder.is_dir():
        raise FileNotFoundError(f"Project folder not found: {folder_path}")
    if attach not in ("new_branch", "append"):
        raise ValueError(f"未知的挂接方式：{attach}")
    tree = event_tree_store.load_tree(folder_path)
    origin = event_tree_store.get_node(tree, origin_node_id)
    if origin is None:
        raise ValueError(f"节点不存在：{origin_node_id}")
    count = max(MIN_EVENTS_PER_RUN, min(MAX_EVENTS_PER_RUN, count))
    parts = _speculate_parts(
        tree, folder_path, origin, count, cfg.event_tree_context_chars, direction
    )
    system = get_prompt(lang, "event_speculate", origin=origin["title"], count=count)
    user = "\n\n".join(parts)

    async def run(emit):
        client = LLMClient(cfg)
        events, _digest, tokens = await _complete_events_stream(
            client, system, user, cfg, temperature=cfg.temperature,
            on_delta=lambda text: emit({"type": "token", "text": text}),
            on_frame=emit,
        )
        events = events[:count]
        created_ids = _build_speculation_nodes(tree, origin, events, attach)

        draft_text: str | None = None
        draft_file: str | None = None
        if draft and events:
            draft_system = get_prompt(
                lang, "event_speculate_draft", origin=origin["title"], chars=draft_chars
            )
            try:
                draft_text, used = await _stream_draft(
                    client, draft_system, _draft_leg_user(parts, events), cfg,
                    lang, draft_chars, emit,
                )
                tokens += used
                draft_file = _save_draft_file(folder_path, origin["title"], draft_text)
            except Exception as e:  # noqa: BLE001 — events must survive a draft failure
                logger.warning("Speculate draft leg failed: %s", e)
                draft_text = None
                await emit({"type": "draft_error", "message": str(e)})
            else:
                _store_draft(tree, created_ids, draft_text, draft_file)

        event_tree_store.save_tree(folder_path, tree)
        _write_speculate_record(
            folder_path, origin, events, attach, created_ids,
            direction=direction, draft=draft_text,
        )
        await emit({
            "type": "done", "created_ids": created_ids,
            "tokens_used": tokens, "tree": tree, "draft_file": draft_file,
        })

    return _queue_frames(run)


# ── Records restore (从运行记录恢复) ──


def _replace_chapter_events_from_record(
    tree: dict, rec: dict, fallback_anchor: str | None = None
) -> tuple[int, str | None]:
    """Re-apply one chapter's recorded decomposition (no LLM): swap the
    chapter's events for the recorded ones, keeping the surrounding chain
    and re-anchoring fictional branches that hung off the old events.

    ``fallback_anchor`` chains consecutive record chapters when the tree
    has no old events to inherit the link from (restore into an empty
    tree). Returns (chapter_index, new tail id)."""
    idx = int(rec["index"])
    events = [e for e in rec.get("events", []) if isinstance(e, dict) and e.get("title")]
    old = _chapter_events(tree, idx)
    if old:
        prev_anchor = old[0]["parent_id"]
    else:
        prev_anchor = fallback_anchor
    next_head = None
    if old:
        next_head = next(
            (n for n in tree["nodes"]
             if n.get("parent_id") == old[-1]["id"] and n.get("kind") == "written"),
            None,
        )
    removed = {n["id"] for n in old}
    event_tree_store.remove_nodes(tree, [n["id"] for n in old])
    created = _append_event_chain(tree, events, idx, prev_anchor)
    tree["chapters"][str(idx)] = {
        "hash": rec.get("hash") or "",
        "name": rec.get("name") or "",
        "summary": (rec.get("summary") or "")[:200],
    }
    if next_head is not None and created:
        next_head["parent_id"] = created[-1]["id"]
    head_id = created[0]["id"] if created else None
    for n in tree["nodes"]:
        if n.get("kind") == "fictional" and n.get("parent_id") in removed:
            n["parent_id"] = head_id
    tail = created[-1]["id"] if created else fallback_anchor
    return idx, tail


async def restore_record(folder_path: str, kind: str, name: str) -> dict:
    """Re-apply a run record onto the tree (编织记录 → 章节拆解回填；
    推演记录 → 分支重挂到起点)."""
    folder = Path(folder_path)
    if not folder.is_dir():
        raise FileNotFoundError(f"Project folder not found: {folder_path}")
    content = event_tree_records.read_record(folder_path, kind, name)
    payload = event_tree_records.extract_payload(content)
    if payload is None:
        raise ValueError("记录损坏：没有可恢复的数据载荷")
    tree = event_tree_store.load_tree(folder_path)

    if kind == "weave":
        restored: list[int] = []
        running_anchor: str | None = None
        for rec in payload.get("chapters", []):
            if not isinstance(rec, dict) or "index" not in rec:
                continue
            idx, running_anchor = _replace_chapter_events_from_record(tree, rec, running_anchor)
            restored.append(idx)
        summary = f"已恢复 {len(restored)} 章的事件拆解"
    elif kind == "speculate":
        origin = event_tree_store.get_node(tree, payload.get("origin_id") or "")
        if origin is None:
            raise ValueError("起点节点已不存在，无法恢复此推演记录")
        events = [
            e for e in payload.get("events", [])
            if isinstance(e, dict) and e.get("title")
        ]
        if not events:
            raise ValueError("记录中没有可恢复的推演事件")
        attach = payload.get("attach", "new_branch")
        created_ids = _build_speculation_nodes(tree, origin, events, attach)
        draft = payload.get("draft")
        if isinstance(draft, str) and draft.strip() and created_ids:
            draft = draft.strip()
            # The draft box is the real home: re-materialize the recorded
            # prose as a fresh draft file (old inline-only records too).
            try:
                draft_path = _save_draft_file(
                    folder_path, payload.get("origin_title") or "", draft
                )
            except Exception as e:  # noqa: BLE001 — restore must not die on the file leg
                logger.warning("Draft file restore failed, preview only: %s", e)
                draft_path = None
            _store_draft(tree, created_ids, draft, draft_path)
        restored = created_ids
        summary = f"已恢复 {len(created_ids)} 个虚构事件"
    else:
        raise ValueError(f"未知的记录类型：{kind}")

    event_tree_store.save_tree(folder_path, tree)
    return {"kind": kind, "restored": restored, "summary": summary}
