"""废纸篓 (scrap bin) API — browse the attach predictions that were never
saved to a project. Global scope: the bin is not tied to any project folder.
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException

from models.config import ConfigData
from services import scrap_store
from services.config_service import load_config

router = APIRouter(prefix="/api/scrap", tags=["scrap"])


@router.get("")
async def list_scrap():
    scraps = scrap_store.list_scraps()
    cfg: ConfigData = load_config()
    return {
        "status": "ok",
        "scraps": scraps,
        "count": len(scraps),
        "capacity": cfg.attach_scrap_capacity,
        "enabled": cfg.attach_scrap_enabled,
    }


@router.get("/read")
async def read_scrap(file_path: str):
    p = Path(file_path).resolve()
    if not p.exists():
        raise HTTPException(status_code=404, detail="Not found")
    # Only files inside the bin may be read through this endpoint.
    if p.parent != scrap_dir_resolved():
        raise HTTPException(status_code=400, detail="Not a scrap file")
    return {"status": "ok", "path": str(p), "content": p.read_text(encoding="utf-8")}


def scrap_dir_resolved() -> Path:
    return scrap_store.scrap_dir().resolve()


@router.delete("/clear")
async def clear_scrap():
    scrap_store.clear_scraps()
    return {"status": "ok"}
