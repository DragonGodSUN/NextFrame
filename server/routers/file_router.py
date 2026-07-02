"""File CRUD API router."""

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from services import file_service

router = APIRouter(prefix="/api/files", tags=["files"])


class SaveRequest(BaseModel):
    file_path: str
    content: str


class CreateRequest(BaseModel):
    folder_path: str
    filename: str


class RenameRequest(BaseModel):
    file_path: str
    new_name: str


@router.get("")
async def list_files(folder_path: str = Query(..., description="Project folder path")):
    """List all .md files in the project folder."""
    try:
        files = file_service.list_files(folder_path)
        return {"status": "ok", "files": files, "count": len(files)}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except NotADirectoryError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/read")
async def read_file(file_path: str = Query(..., description="Full path to .md file")):
    """Read a single .md file."""
    try:
        return {"status": "ok", **file_service.read_file(file_path)}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/save")
async def save_file(req: SaveRequest):
    """Save content to a .md file (creates or overwrites)."""
    try:
        return {"status": "ok", **file_service.save_file(req.file_path, req.content)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except OSError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/create")
async def create_file(req: CreateRequest):
    """Create a new empty .md file in the project folder."""
    try:
        return {"status": "ok", **file_service.create_file(req.folder_path, req.filename)}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except OSError as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/rename")
async def rename_file(req: RenameRequest):
    """Rename a .md file."""
    try:
        return {"status": "ok", **file_service.rename_file(req.file_path, req.new_name)}
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
