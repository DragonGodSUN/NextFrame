"""Backup API router."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from services.backup_service import create_backup

router = APIRouter(prefix="/api/backup", tags=["backup"])


class BackupRequest(BaseModel):
    folder_path: str = Field(..., min_length=1)
    keep_count: int = Field(default=10, ge=1, le=100)


@router.post("/create")
async def backup_project(req: BackupRequest):
    """Create a timestamped zip backup of the project folder."""
    try:
        result = create_backup(req.folder_path, req.keep_count)
        return result
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
