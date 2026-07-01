"""Folder scanning API router."""

from fastapi import APIRouter, HTTPException

from models.scan import ScanRequest, ScanResponse
from services.scan_service import scan_folder

router = APIRouter(prefix="/api/scan", tags=["scan"])

CONTEXT_LIMIT = 1_000_000


@router.post("", response_model=ScanResponse)
async def scan(request: ScanRequest):
    try:
        chapters, total_words, total_tokens = scan_folder(request.folder_path)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except NotADirectoryError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if total_tokens > CONTEXT_LIMIT:
        return ScanResponse(
            status="exceeded",
            chapters=chapters,
            total_words=total_words,
            total_tokens=total_tokens,
            chapter_count=len(chapters),
            exceeded=True,
            limit=CONTEXT_LIMIT,
        )

    return ScanResponse(
        status="ok",
        chapters=chapters,
        total_words=total_words,
        total_tokens=total_tokens,
        chapter_count=len(chapters),
    )
