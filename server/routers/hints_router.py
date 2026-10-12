"""Hint file storage — saves hints as .md files in _提示记录/."""

import io
import json
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from services.hint_store import HINT_DIR, write_hint_record

router = APIRouter(prefix="/api/hints", tags=["hints"])


class SaveHintRequest(BaseModel):
    folder_path: str
    context: str
    hint_text: str
    mode: str  # 'hint' | 'memory' | 'draft' | 'guide' | 'attach'
    temperature: float
    reasoning_text: str = ""


@router.post("/save")
async def save_hint(req: SaveHintRequest):
    """Save a hint as a markdown file."""
    filepath = write_hint_record(
        folder_path=req.folder_path,
        context=req.context,
        hint_text=req.hint_text,
        mode=req.mode,
        temperature=req.temperature,
        reasoning_text=req.reasoning_text,
    )
    return {"status": "ok", "path": str(filepath), "name": filepath.name}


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


@router.get("/export")
async def export_hints(folder_path: str = Query(...)):
    """Export all hint files as a zip archive (survives clearing)."""
    root = Path(folder_path).resolve()
    hint_dir = root / HINT_DIR
    if not hint_dir.exists() or not any(hint_dir.iterdir()):
        raise HTTPException(status_code=404, detail="No hints to export")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(hint_dir.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True):
            zf.write(f, arcname=f.name)

    buf.seek(0)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    ascii_name = f"hints_backup_{ts}.zip"
    utf8_name = quote(f"提示记录_备份_{ts}.zip")

    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_name}"; '
                f"filename*=UTF-8''{utf8_name}"
            ),
        },
    )
