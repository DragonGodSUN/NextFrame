"""Event tree run records (编织/推演记录) — one markdown file per LLM run.

Every weave and speculate run writes a timestamped record so the author can
re-read what the model produced and **restore** it onto the tree later.
Weave and speculate records live in separate subfolders:

    <project>/.nextframe/事件编织/  (kind="weave")
    <project>/.nextframe/事件推演/  (kind="speculate")

The record is human-readable markdown with a single ```json fenced block
holding the machine payload the restore endpoint re-applies.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

TREE_DIR = ".nextframe"
RECORD_KINDS = {"weave": "事件编织", "speculate": "事件推演"}
_FENCE_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL)


def records_dir(folder_path: str, kind: str) -> Path:
    if kind not in RECORD_KINDS:
        raise ValueError(f"未知的记录类型：{kind}")
    return Path(folder_path).resolve() / TREE_DIR / RECORD_KINDS[kind]


def write_record(folder_path: str, kind: str, payload: dict, lines: list[str]) -> str:
    """Write one timestamped record; returns the file name.

    Payload is stored verbatim in the fenced JSON block (anchors, events,
    chapter hash — everything restore needs). Same-second collisions get a
    ``-2``/``-3`` suffix (scrap_store pattern)."""
    folder = records_dir(folder_path, kind)
    folder.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"{ts}.md"
    n = 2
    while (folder / name).exists():
        name = f"{ts}-{n}.md"
        n += 1

    meta = "\n".join(f"- {line}" for line in lines)
    body = (
        f"# {RECORD_KINDS[kind]}记录 {ts}\n\n"
        f"{meta}\n\n"
        "## 数据\n\n"
        f"```json\n{json.dumps(payload, ensure_ascii=False, indent=2)}\n```\n"
    )
    (folder / name).write_text(body, encoding="utf-8")
    return name


def list_records(folder_path: str, kind: str) -> list[dict]:
    """Newest-first record index (name / modified / size / preview)."""
    folder = records_dir(folder_path, kind)
    if not folder.is_dir():
        return []
    items = []
    for f in sorted(folder.glob("*.md"), key=lambda p: p.name, reverse=True):
        try:
            head = f.read_text(encoding="utf-8")[:400]
        except OSError:
            continue
        # First meta line after the title becomes the preview.
        preview = ""
        for line in head.splitlines():
            if line.startswith("- "):
                preview = line[2:].strip()
                break
        stat = f.stat()
        items.append({
            "name": f.name,
            "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            "size": stat.st_size,
            "preview": preview,
        })
    return items


def read_record(folder_path: str, kind: str, name: str) -> str:
    """Read one record; the name is checked to stay inside the folder."""
    if kind not in RECORD_KINDS:
        raise ValueError(f"未知的记录类型：{kind}")
    if not name or "/" in name or "\\" in name or ".." in name or not name.endswith(".md"):
        raise ValueError(f"非法记录名：{name}")
    path = records_dir(folder_path, kind) / name
    if not path.is_file():
        raise FileNotFoundError(f"记录不存在：{name}")
    return path.read_text(encoding="utf-8")


def extract_payload(content: str) -> dict | None:
    """Pull the fenced JSON payload out of a record (None when damaged)."""
    m = _FENCE_RE.search(content)
    if not m:
        return None
    try:
        payload = json.loads(m.group(1))
    except json.JSONDecodeError:
        logger.warning("Event record payload is not valid JSON")
        return None
    return payload if isinstance(payload, dict) else None
