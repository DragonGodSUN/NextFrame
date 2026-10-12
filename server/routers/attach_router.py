"""挂载运行 (attach) API — status and programmatic triggering.

The global hotkey itself never goes through HTTP; these endpoints exist so
the settings panel can show live state and offer a 「试一下」 button without
requiring the user to leave the app and select text somewhere else.
"""

from fastapi import APIRouter
from pydantic import BaseModel

import attach

router = APIRouter(prefix="/api/attach", tags=["attach"])


class TriggerRequest(BaseModel):
    # Explicit context skips the clipboard round-trip entirely — that is how
    # tests and the 「试一下」 button run the pipeline deterministically.
    context: str | None = None


@router.get("/status")
async def attach_status():
    return {"status": "ok", **attach.status()}


@router.post("/trigger")
async def attach_trigger(req: TriggerRequest):
    return attach.trigger_now(context=req.context)
