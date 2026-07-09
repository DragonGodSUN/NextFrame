"""Project writing-settings API — read/write `.nextframe/设定.md`.

Exposes the setup document that draft / memory-bank modes inject as a
stable context prefix. The document is stored verbatim; the response also
returns the parsed front matter so the UI can render labelled fields.
"""

from fastapi import APIRouter, HTTPException, Query

from models.settings import ProjectSettingsRequest, ProjectSettingsResponse
from services.settings_service import (
    SETTINGS_FILENAME,
    default_template,
    load_settings,
    save_settings,
)

router = APIRouter(prefix="/api/projects/settings", tags=["project-settings"])


@router.get("", response_model=ProjectSettingsResponse)
async def get_settings(folder_path: str = Query(..., description="Project folder path"),
                       lang: str = Query("zh-CN")):
    """Return the project's setup document, or an empty response when none exists."""
    settings = load_settings(folder_path)
    # Seed an empty doc with the template so the editor has a starting point.
    raw = settings.raw if settings.exists else default_template(lang)
    return ProjectSettingsResponse(
        folder_path=folder_path,
        raw=raw,
        exists=settings.exists,
        meta=settings.meta,
        body=settings.body,
    )


@router.put("", response_model=ProjectSettingsResponse)
async def update_settings(request: ProjectSettingsRequest):
    """Persist the setup document. An empty body removes the file."""
    try:
        settings = save_settings(request.folder_path, request.raw, lang=request.lang)
    except OSError as e:
        raise HTTPException(status_code=500, detail=f"Failed to write {SETTINGS_FILENAME}: {e}")
    return ProjectSettingsResponse(
        folder_path=request.folder_path,
        raw=settings.raw,
        exists=settings.exists,
        meta=settings.meta,
        body=settings.body,
    )
