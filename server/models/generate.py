"""Pydantic models for draft generation."""

from pydantic import BaseModel, Field


class GenerateRequest(BaseModel):
    folder_path: str
    draft_word_count: int = Field(default=3000, ge=500, le=10000)
    temperature: float = Field(default=1.2, ge=0.0, le=2.0)
    lang: str = Field(default="zh-CN")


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
    hint_word_count: int = Field(default=100, ge=20, le=500)
    lang: str = Field(default="zh-CN")


class HintResponse(BaseModel):
    status: str  # "ok" | "error"
    hint_text: str = ""
    reasoning_text: str = ""  # DeepSeek chain-of-thought
    tokens_used: int = 0
