"""Project management — create and open projects."""

from pathlib import Path
from datetime import datetime
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from services.scan_service import scan_folder_full, resolve_duplicates, fill_gaps, chapter_filename
import runtime

router = APIRouter(prefix="/api/projects", tags=["projects"])

# Default projects directory — lives beside the exe in a portable bundle, and
# at the repository root in a dev checkout.
DEFAULT_PROJECTS_DIR = runtime.projects_dir()


class CreateProjectRequest(BaseModel):
    parent_folder: str
    project_name: str
    direct_path: bool = False


class ValidateRequest(BaseModel):
    folder_path: str


class RepairRequest(BaseModel):
    folder_path: str
    fill_gaps: bool = False
    resolve_duplicates: bool = False
    confirm_renames: list[dict] = []  # [{old_path, new_path}]


class RepairResponse(BaseModel):
    status: str
    gaps_filled: list[str] = []
    duplicates_resolved: list[dict] = []
    messages: list[str] = []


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

    # Create initial chapter with 5-digit padded number
    first_chapter = project_path / chapter_filename(1, "新章节")
    first_chapter.write_text("# 第一章\n\n", encoding="utf-8")

    return {
        "status": "ok",
        "project_path": str(project_path),
        "project_name": req.project_name,
    }


@router.post("/validate")
async def validate_project(req: ValidateRequest):
    """Validate project chapter numbering.

    Returns gaps, duplicates, and invalid files found in the project folder.
    """
    try:
        result = scan_folder_full(req.folder_path)
        return {
            "status": "ok",
            "chapters": [{"index": c.index, "name": c.name, "path": c.path}
                         for c in result["chapters"]],
            "total_chapters": len(result["chapters"]),
            "max_chapter": result["max_chapter"],
            "invalid_files": result["invalid_files"],
            "duplicates": result["duplicates"],
            "gaps": result["gaps"],
            "has_issues": bool(result["invalid_files"] or result["duplicates"] or result["gaps"]),
        }
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/repair", response_model=RepairResponse)
async def repair_project(req: RepairRequest):
    """Repair chapter numbering issues.

    - fill_gaps: create placeholder .md files for missing chapter numbers
    - resolve_duplicates: accepts confirmed rename list from client
    """
    messages: list[str] = []
    gaps_filled: list[str] = []
    duplicates_resolved: list[dict] = []

    if req.fill_gaps:
        try:
            gaps_filled = fill_gaps(req.folder_path)
            messages.append(f"Created {len(gaps_filled)} placeholder files for missing chapters")
        except Exception as e:
            messages.append(f"Gap fill failed: {e}")

    if req.resolve_duplicates and req.confirm_renames:
        for item in req.confirm_renames:
            old = Path(item["old_path"])
            new = Path(item["new_path"])
            try:
                if old.exists() and not new.exists():
                    old.rename(new)
                    duplicates_resolved.append(item)
                    messages.append(f"Renamed {old.name} → {new.name}")
                else:
                    messages.append(f"Skip rename {old.name}: target exists or source missing")
            except Exception as e:
                messages.append(f"Rename failed {old.name}: {e}")

    return RepairResponse(
        status="ok",
        gaps_filled=gaps_filled,
        duplicates_resolved=duplicates_resolved,
        messages=messages,
    )


@router.get("/suggest-renames")
async def suggest_renames(folder_path: str):
    """Return rename suggestions for duplicate chapter numbers."""
    try:
        suggestions = resolve_duplicates(folder_path)
        return {"status": "ok", "renames": suggestions, "count": len(suggestions)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
