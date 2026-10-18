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


@router.get("/packs")
async def attach_packs():
    """List the installed animation packs for the launcher.

    The registry is the single source of truth: dropping a new pack into
    ``attach.packs`` makes it appear here, in the ball's right-click menu and
    in the web quick panel without any further wiring.
    """
    return {
        "packs": [
            {"id": info.id, "label": info.label, "label_en": info.label_en}
            for info in attach.packs.available()
        ],
        "default": attach.packs.DEFAULT_PACK_ID,
    }


@router.post("/cancel")
async def attach_cancel():
    """Abort the running prediction, if any.

    The card's Esc/✕ and a second click on the floating ball use the same
    in-process path; this endpoint makes it available to the web UI as well.
    """
    return {"status": "cancelled" if attach.cancel_current() else "idle"}
