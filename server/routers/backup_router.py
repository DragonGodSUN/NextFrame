"""Backup API router.

Endpoints:
* ``POST /api/backup/create``  — create a timestamped zip backup (unchanged).
* ``GET  /api/backup/list``    — list ``backup_*.zip`` files, newest first.
* ``POST /api/backup/restore`` — restore files from one backup zip.

Error mapping (shared by all routes): ``ValueError`` -> HTTP 400 (invalid
name/archive/unsafe path), ``FileNotFoundError`` -> HTTP 404 (missing project
folder or backup file).
"""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from services.backup_service import create_backup, list_backups, restore_backup

router = APIRouter(prefix="/api/backup", tags=["backup"])


class BackupRequest(BaseModel):
    folder_path: str = Field(..., min_length=1)
    keep_count: int = Field(default=10, ge=1, le=100)


class RestoreRequest(BaseModel):
    folder_path: str = Field(..., min_length=1)
    backup_name: str = Field(..., min_length=1)
    # Optional extension: the frontend contract only sends folder_path and
    # backup_name, which keeps the default (always create a safety backup).
    create_safety_backup: bool = Field(default=True)


@router.post("/create")
async def backup_project(req: BackupRequest):
    """Create a timestamped zip backup of the project folder."""
    try:
        result = create_backup(req.folder_path, req.keep_count)
        return result
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/list")
async def list_backup_files(folder_path: str = Query(..., min_length=1)):
    """List backups for a project, newest first.

    Response: ``{"status": "ok", "backups": [{name, size_bytes, created}],
    "count": N}``. A missing ``_backups`` directory yields an empty list.
    """
    try:
        backups = list_backups(folder_path)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"status": "ok", "backups": backups, "count": len(backups)}


@router.post("/restore")
async def restore_backup_endpoint(req: RestoreRequest):
    """Restore files from a backup into the project folder.

    Response: ``{"status": "ok", "backup_name": ..., "restored": <file count>,
    "safety_backup": <name or null>}``. Files in the archive overwrite the
    project copies; files not in the archive are left untouched.
    """
    try:
        return restore_backup(
            req.folder_path,
            req.backup_name,
            create_safety_backup=req.create_safety_backup,
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
