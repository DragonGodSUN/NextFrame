"""Hint file storage — saves hints as .md files in _提示记录/."""

import json
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

router = APIRouter(prefix="/api/hints", tags=["hints"])

HINT_DIR = "_提示记录"


class SaveHintRequest(BaseModel):
    folder_path: str
    context: str
    hint_text: str
    mode: str  # 'hint' | 'draft'
    temperature: float


@router.post("/save")
async def save_hint(req: SaveHintRequest):
    """Save a hint as a markdown file."""
    root = Path(req.folder_path).resolve()
    hint_dir = root / HINT_DIR
    hint_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now()
    filename = ts.strftime("%Y%m%d_%H%M%S") + ".md"
    filepath = hint_dir / filename

    content = f"""# 提示记录 · {ts.strftime('%Y-%m-%d %H:%M:%S')}
- 模式: {req.mode}
- 温度: {req.temperature}

## 上下文
{req.context}

## 续写
{req.hint_text}
"""
    filepath.write_text(content, encoding="utf-8")
    return {"status": "ok", "path": str(filepath), "name": filename}


@router.get("")
async def list_hints(folder_path: str = Query(...)):
    """List all hint files, newest first."""
    root = Path(folder_path).resolve()
    hint_dir = root / HINT_DIR
    if not hint_dir.exists():
        return {"status": "ok", "hints": [], "count": 0}

    files = sorted(hint_dir.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
    hints = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        hints.append({
            "path": str(f),
            "name": f.name,
            "content": text,
            "preview": text[:200],
            "modified": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
        })
    return {"status": "ok", "hints": hints, "count": len(hints)}


@router.get("/read")
async def read_hint(file_path: str = Query(...)):
    """Read a single hint file."""
    p = Path(file_path).resolve()
    if not p.exists():
        raise HTTPException(status_code=404, detail="Not found")
    if HINT_DIR not in p.parts:
        raise HTTPException(status_code=400, detail="Not a hint file")
    text = p.read_text(encoding="utf-8")
    return {"status": "ok", "path": str(p), "content": text}


@router.delete("/clear")
async def clear_hints(folder_path: str = Query(...)):
    """Delete all hint files."""
    root = Path(folder_path).resolve()
    hint_dir = root / HINT_DIR
    if hint_dir.exists():
        import shutil
        shutil.rmtree(hint_dir)
    return {"status": "ok"}
