"""Hint record persistence — one markdown file per hint in ``_提示记录/``.

Extracted from hints_router so both the web app and 挂载运行 (attach) write
byte-identical records: the history panel parses these files with regexes
(``- 模式:`` / ``## 上下文`` …), so the template must stay in one place.
"""

from datetime import datetime
from pathlib import Path

HINT_DIR = "_提示记录"


def render_hint_markdown(
    *,
    ts: datetime,
    mode: str,
    temperature: float,
    context: str,
    hint_text: str,
    reasoning_text: str = "",
) -> str:
    """The single source of the record template (hint files and the scrap
    bin share it; the history panel regex-parses this shape)."""
    content = f"""# 提示记录 · {ts.strftime('%Y-%m-%d %H:%M:%S')}
- 模式: {mode}
- 温度: {temperature}

## 上下文
{context}
"""
    # Guidance records hold suggestions, not prose — label the section accordingly.
    body_header = "## 建议" if mode == "guide" else "## 续写"
    if reasoning_text:
        # Blockquote for reasoning — visually distinct from content
        quoted = "\n".join(f"> {line}" for line in reasoning_text.split("\n"))
        content += f"""
## 推理过程
{quoted}
"""
    content += f"""
{body_header}
{hint_text}
"""
    return content


def write_hint_record(
    *,
    folder_path: str,
    context: str,
    hint_text: str,
    mode: str,
    temperature: float,
    reasoning_text: str = "",
) -> Path:
    """Write one hint record and return its path."""
    root = Path(folder_path).resolve()
    hint_dir = root / HINT_DIR
    hint_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now()
    filepath = hint_dir / (ts.strftime("%Y%m%d_%H%M%S") + ".md")
    filepath.write_text(
        render_hint_markdown(
            ts=ts, mode=mode, temperature=temperature,
            context=context, hint_text=hint_text, reasoning_text=reasoning_text,
        ),
        encoding="utf-8",
    )
    return filepath
