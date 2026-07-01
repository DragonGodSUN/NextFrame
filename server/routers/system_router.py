"""System-level operations — open folder, etc."""

import subprocess
import platform
from pathlib import Path
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/system", tags=["system"])


class OpenFolderRequest(BaseModel):
    path: str


@router.post("/open-folder")
async def open_folder(req: OpenFolderRequest):
    """Open the containing folder in the system file explorer."""
    p = Path(req.path)
    if not p.exists():
        raise HTTPException(status_code=404, detail="Path not found")

    folder = str(p.parent if p.is_file() else p)

    try:
        sys = platform.system()
        if sys == "Windows":
            if p.is_file():
                subprocess.Popen(["explorer", "/select,", str(p)])
            else:
                subprocess.Popen(["explorer", folder])
        elif sys == "Darwin":
            subprocess.Popen(["open", "-R", str(p)] if p.is_file() else ["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
        return {"status": "ok", "folder": folder}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
