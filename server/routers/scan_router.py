"""Folder scanning API router."""

from fastapi import APIRouter, HTTPException

from models.scan import ScanRequest, ScanResponse
from services.scan_service import scan_folder, scan_folder_full

router = APIRouter(prefix="/api/scan", tags=["scan"])

CONTEXT_LIMIT = 1_000_000


@router.post("", response_model=ScanResponse)
async def scan(request: ScanRequest):
    # Use full scan to get validation info, but fall back to basic scan for chapters
    try:
        full = scan_folder_full(request.folder_path)
        chapters = full["chapters"]
        total_words = full["total_words"]
        total_tokens = full["total_tokens"]
        invalid_files = full["invalid_files"]
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except NotADirectoryError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    has_invalid = len(invalid_files) > 0
    if has_invalid:
        print(f"[SCAN] {len(invalid_files)} file(s) without valid chapter prefix")

    if total_tokens > CONTEXT_LIMIT:
        return ScanResponse(
            status="exceeded",
            chapters=chapters,
            total_words=total_words,
            total_tokens=total_tokens,
            chapter_count=len(chapters),
            exceeded=True,
            limit=CONTEXT_LIMIT,
            invalid_files=invalid_files,
            has_invalid_files=has_invalid,
        )

    return ScanResponse(
        status="ok",
        chapters=chapters,
        total_words=total_words,
        total_tokens=total_tokens,
        chapter_count=len(chapters),
        invalid_files=invalid_files,
        has_invalid_files=has_invalid,
    )
