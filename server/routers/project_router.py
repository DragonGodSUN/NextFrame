"""Project management — create and open projects."""

from pathlib import Path
from datetime import datetime
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/projects", tags=["projects"])

# Default projects directory — next to the server directory
DEFAULT_PROJECTS_DIR = Path(__file__).resolve().parent.parent.parent / "projects"


class CreateProjectRequest(BaseModel):
    parent_folder: str
    project_name: str
    direct_path: bool = False  # if True, parent_folder IS the project path


@router.get("/default-path")
async def default_path():
    """Return the recommended default path for new projects."""
    DEFAULT_PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    return {"status": "ok", "path": str(DEFAULT_PROJECTS_DIR)}


@router.get("/list")
async def list_projects():
    """List all project directories in the default projects folder."""
    DEFAULT_PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    dirs = []
    for d in sorted(DEFAULT_PROJECTS_DIR.iterdir()):
        if d.is_dir() and not d.name.startswith('.') and not d.name.startswith('_'):
            # Check if it has .md files
            has_md = any(d.glob('*.md'))
            dirs.append({
                "name": d.name,
                "path": str(d),
                "has_content": has_md,
            })
    return {"status": "ok", "projects": dirs, "count": len(dirs)}


@router.post("/create")
async def create_project(req: CreateProjectRequest):
    """Create a new project folder with an initial chapter file."""
    if req.direct_path:
        project_path = Path(req.parent_folder).resolve()
        if project_path.exists():
            raise HTTPException(status_code=409, detail="Path already exists")
    else:
        parent = Path(req.parent_folder).resolve()
        if not parent.exists():
            raise HTTPException(status_code=404, detail="Parent folder not found")
        if not parent.is_dir():
            raise HTTPException(status_code=400, detail="Parent path is not a directory")
        project_path = parent / req.project_name
        if project_path.exists():
            raise HTTPException(status_code=409, detail="Project folder already exists")

    project_path.mkdir(parents=True)

    # Create initial chapter
    first_chapter = project_path / "01_新章节.md"
    first_chapter.write_text("# 第一章\n\n", encoding="utf-8")

    return {
        "status": "ok",
        "project_path": str(project_path),
        "project_name": req.project_name,
    }
