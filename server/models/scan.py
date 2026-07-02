"""Pydantic models for folder scanning."""

from pydantic import BaseModel, Field


class ScanRequest(BaseModel):
    folder_path: str


class ChapterInfo(BaseModel):
    index: int
    name: str
    path: str
    word_count: int
    token_count: int


class ScanResponse(BaseModel):
    status: str  # "ok" | "exceeded"
    chapters: list[ChapterInfo] = []
    total_words: int = 0
    total_tokens: int = 0
    chapter_count: int = 0
    # Exceeded fields
    exceeded: bool = False
    limit: int = 1_000_000
    # Validation warnings
    invalid_files: list[str] = []
    has_invalid_files: bool = False

    class Config:
        # Avoid serialising exceeded fields when not relevant
        pass
