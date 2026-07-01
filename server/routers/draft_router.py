"""Draft listing — browse generated drafts in _续写草稿/."""

from pathlib import Path
from datetime import datetime
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/drafts", tags=["drafts"])

DRAFT_DIR = "_续写草稿"


@router.get("")
async def list_drafts(folder_path: str = Query(..., description="Project folder path")):
    """List all draft files in _续写草稿/, newest first."""
    root = Path(folder_path).resolve()
    draft_dir = root / DRAFT_DIR
    if not draft_dir.exists():
        return {"status": "ok", "drafts": [], "count": 0}

    files = sorted(draft_dir.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
    drafts = []
    for f in files:
        stat = f.stat()
        text = f.read_text(encoding="utf-8")
        drafts.append({
            "name": f.name,
            "path": str(f),
            "preview": text[:200],
            "char_count": len(text.replace("\n", "").replace(" ", "")),
            "size_bytes": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        })
    return {"status": "ok", "drafts": drafts, "count": len(drafts)}


@router.get("/read")
async def read_draft(file_path: str = Query(..., description="Full path to draft file")):
    """Read a single draft file."""
    p = Path(file_path).resolve()
    if not p.exists():
        raise HTTPException(status_code=404, detail="Draft not found")
    if DRAFT_DIR not in p.parts:
        raise HTTPException(status_code=400, detail="Not a draft file")
    text = p.read_text(encoding="utf-8")
    return {
        "status": "ok",
        "name": p.name,
        "path": str(p),
        "content": text,
        "char_count": len(text.replace("\n", "").replace(" ", "")),
    }
