"""Pydantic models for project-level writing settings (`.nextframe/设定.md`)."""

from pydantic import BaseModel, Field


class ProjectSettingsRequest(BaseModel):
    """Body for PUT /api/projects/settings — the raw setup document text.

    The server stores this verbatim; front-matter parsing happens at read
    time. An empty string deletes the file.
    """
    folder_path: str
    raw: str = ""
    lang: str = Field(default="zh-CN")


class ProjectSettingsResponse(BaseModel):
    """Response for GET /api/projects/settings."""
    status: str = "ok"
    folder_path: str
    raw: str = ""           # full document text, empty when no setup exists
    exists: bool = False    # whether a setup document is present
    meta: dict = Field(default_factory=dict)  # parsed front-matter fields
    body: str = ""          # Markdown body (what gets injected into context)
