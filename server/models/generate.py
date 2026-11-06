"""Pydantic models for draft generation."""

from pydantic import BaseModel, Field


class GenerateRequest(BaseModel):
    folder_path: str
    draft_word_count: int = Field(default=3000, ge=500, le=10000)
    temperature: float = Field(default=1.2, ge=0.0, le=2.0)
    lang: str = Field(default="zh-CN")
    use_setup_prefix: bool = Field(default=True)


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
    hint_mode: str = Field(default="cursor")  # "cursor" | "memory"
    folder_path: str | None = None
    use_setup_prefix: bool = Field(default=False)


class MemoryHintRequest(BaseModel):
    """Memory-bank hint: reads preceding chapters from project folder."""
    folder_path: str
    current_file_path: str | None = None
    cursor_char_position: int | None = None  # None = full file (end mode)
    start_chapter: int = Field(default=1, ge=1, le=50)  # 1-based: which chapter to start context from (1 = from beginning)
    temperature: float = Field(default=1.2, ge=0.0, le=2.0)
    hint_word_count: int = Field(default=100, ge=20, le=500)
    lang: str = Field(default="zh-CN")
    use_setup_prefix: bool = Field(default=True)


class HintResponse(BaseModel):
    status: str  # "ok" | "error"
    hint_text: str = ""
    reasoning_text: str = ""  # DeepSeek chain-of-thought
    tokens_used: int = 0
    prompt_tokens: int = 0      # context fed to the model
    completion_tokens: int = 0  # tokens the model generated
    cache_hit_tokens: int = 0   # DeepSeek disk cache hit tokens
    cache_miss_tokens: int = 0  # DeepSeek disk cache miss tokens
