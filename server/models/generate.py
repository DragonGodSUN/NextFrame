"""Pydantic models for draft generation."""

from pydantic import BaseModel, Field


class GenerateRequest(BaseModel):
    folder_path: str
    draft_word_count: int = Field(default=3000, ge=500, le=10000)
    temperature: float = Field(default=1.2, ge=0.0, le=2.0)


class GenerateResponse(BaseModel):
    status: str  # "ok" | "error"
    file_path: str = ""
    file_name: str = ""
    draft_content: str = ""
    tokens_used: int = 0
    # error fields
    error_code: str = ""
    error_message: str = ""


class HintRequest(BaseModel):
    context: str  # text to continue from
    temperature: float = Field(default=1.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=50, ge=10, le=200)


class HintResponse(BaseModel):
    status: str  # "ok" | "error"
    hint_text: str = ""
    tokens_used: int = 0
