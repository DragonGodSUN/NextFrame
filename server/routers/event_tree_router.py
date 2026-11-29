"""事件树 (event tree) API — weave chapters into the main axis, speculate
fictional future branches, hand-edit nodes.

Per-project scope: every endpoint addresses one project via ``folder_path``
(the folder IS the project, same as the file/hint routers). The ``/stream``
siblings stream monitor frames (raw LLM deltas, retry milestones, done) as
SSE for the panel's 监控台 console.
"""

import json
import logging

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from services import event_tree_records, event_tree_service, event_tree_store
from services.config_service import load_config
from services.llm_client import LLMError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/event-tree", tags=["event-tree"])


class WeaveRequest(BaseModel):
    folder_path: str
    mode: str  # "new" | "full" | "chapter"
    chapter_index: int | None = None
    lang: str = "zh-CN"


class SpeculateRequest(BaseModel):
    folder_path: str
    origin_node_id: str
    count: int = Field(default=5, ge=1, le=10)
    attach: str  # "new_branch" | "append"
    # Author steering hint ("" = free speculation).
    direction: str = Field(default="", max_length=200)
    # Optional second LLM leg: turn the speculated events into a prose draft.
    draft: bool = False
    draft_chars: int = Field(default=500, ge=100, le=20000)
    lang: str = "zh-CN"


class NodeCreateRequest(BaseModel):
    folder_path: str
    parent_id: str
    title: str
    summary: str = ""


class NodeUpdateRequest(BaseModel):
    folder_path: str
    node_id: str
    # Partial edit: omitted fields stay unchanged; "" clears branch_label/color.
    title: str | None = None
    summary: str | None = None
    branch_label: str | None = None
    color: str | None = None


class ChapterUpdateRequest(BaseModel):
    folder_path: str
    chapter_index: int
    summary: str


class RecordRestoreRequest(BaseModel):
    folder_path: str
    kind: str  # "weave" | "speculate"
    name: str


def _translate(exc: Exception) -> HTTPException:
    """Map service-level failures onto API status codes."""
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, (LLMError, event_tree_service.LLMOutputError)):
        return HTTPException(status_code=502, detail=str(exc))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    logger.exception("Event tree request failed")
    return HTTPException(status_code=500, detail="Internal error")


@router.get("")
async def get_event_tree(folder_path: str = Query(..., description="Project folder path")):
    if not event_tree_store.tree_file(folder_path).parent.parent.is_dir():
        raise HTTPException(status_code=404, detail=f"Project folder not found: {folder_path}")
    tree = event_tree_store.load_tree(folder_path)
    return {
        "status": "ok",
        "folder_path": folder_path,
        "tree": tree,
        "chapter_status": event_tree_service.chapter_status(tree, folder_path),
    }


@router.post("/weave")
async def weave_events(req: WeaveRequest):
    try:
        result = await event_tree_service.weave(
            req.folder_path,
            req.mode,
            load_config(),
            lang=req.lang,
            chapter_index=req.chapter_index,
        )
    except Exception as e:
        raise _translate(e) from e
    tree = event_tree_store.load_tree(req.folder_path)
    return {"status": "ok", "tree": tree, **result}


def _frames_sse(agen):
    """Serialize monitor frames into the SSE wire format."""
    async def sse():
        async for frame in agen:
            yield f"data: {json.dumps(frame, ensure_ascii=False)}\n\n"
    return sse()


@router.post("/weave/stream")
async def weave_events_stream(req: WeaveRequest):
    try:
        agen = await event_tree_service.weave_stream(
            req.folder_path,
            req.mode,
            load_config(),
            lang=req.lang,
            chapter_index=req.chapter_index,
        )
    except Exception as e:
        raise _translate(e) from e
    return StreamingResponse(_frames_sse(agen), media_type="text/event-stream")


@router.post("/speculate")
async def speculate_events(req: SpeculateRequest):
    try:
        result = await event_tree_service.speculate(
            req.folder_path,
            req.origin_node_id,
            req.count,
            req.attach,
            load_config(),
            lang=req.lang,
            direction=req.direction,
            draft=req.draft,
            draft_chars=req.draft_chars,
        )
    except Exception as e:
        raise _translate(e) from e
    tree = event_tree_store.load_tree(req.folder_path)
    return {"status": "ok", "tree": tree, **result}


@router.post("/speculate/stream")
async def speculate_events_stream(req: SpeculateRequest):
    try:
        agen = await event_tree_service.speculate_stream(
            req.folder_path,
            req.origin_node_id,
            req.count,
            req.attach,
            load_config(),
            lang=req.lang,
            direction=req.direction,
            draft=req.draft,
            draft_chars=req.draft_chars,
        )
    except Exception as e:
        raise _translate(e) from e
    return StreamingResponse(_frames_sse(agen), media_type="text/event-stream")


@router.post("/node")
async def create_node(req: NodeCreateRequest):
    """Hand-add one fictional event under an existing node (a written parent
    starts a new labeled branch root)."""
    tree = event_tree_store.load_tree(req.folder_path)
    if event_tree_store.get_node(tree, req.parent_id) is None:
        raise HTTPException(status_code=404, detail=f"Node not found: {req.parent_id}")
    try:
        node = event_tree_store.add_fictional_node(
            tree, req.parent_id, req.title, req.summary
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    event_tree_store.save_tree(req.folder_path, tree)
    return {"status": "ok", "tree": tree, "node": node}


@router.patch("/node")
async def update_node(req: NodeUpdateRequest):
    tree = event_tree_store.load_tree(req.folder_path)
    try:
        node = event_tree_store.update_node_fields(
            tree,
            req.node_id,
            title=req.title,
            summary=req.summary,
            branch_label=req.branch_label,
            color=req.color,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if node is None:
        raise HTTPException(status_code=404, detail=f"Node not found: {req.node_id}")
    event_tree_store.save_tree(req.folder_path, tree)
    return {"status": "ok", "tree": tree}


@router.patch("/chapter")
async def update_chapter(req: ChapterUpdateRequest):
    tree = event_tree_store.load_tree(req.folder_path)
    if not event_tree_store.update_chapter_summary(tree, req.chapter_index, req.summary):
        raise HTTPException(
            status_code=404, detail=f"Chapter not woven: {req.chapter_index}"
        )
    event_tree_store.save_tree(req.folder_path, tree)
    return {"status": "ok", "tree": tree}


@router.delete("/node")
async def delete_node(
    folder_path: str = Query(..., description="Project folder path"),
    node_ids: list[str] = Query(..., description="Node id(s) to delete (batch OK)"),
):
    """Delete one or many fictional nodes with their descendants. Selecting
    a branch root removes the whole fictional branch line. Missing ids are
    skipped (batch selections may overlap via descendants)."""
    tree = event_tree_store.load_tree(folder_path)
    doomed: set[str] = set()
    seen_any = False
    for nid in node_ids:
        node = event_tree_store.get_node(tree, nid)
        if node is None:
            continue  # batch tolerance: already gone (e.g. inside another selection)
        seen_any = True
        if node.get("kind") != "fictional":
            # Written events belong to chapters — manage them via weaving.
            raise HTTPException(status_code=400, detail="Only fictional nodes can be deleted")
        doomed.update(event_tree_store.descendant_ids(tree, nid))
    if not seen_any:
        raise HTTPException(status_code=404, detail=f"Nodes not found: {node_ids}")
    if any(
        n.get("kind") == "written"
        for n in tree["nodes"]
        if n.get("id") in doomed
    ):
        raise HTTPException(status_code=400, detail="Refusing to delete written events")
    removed = event_tree_store.remove_nodes(tree, sorted(doomed))
    event_tree_store.save_tree(folder_path, tree)
    return {"status": "ok", "tree": tree, "removed_ids": removed}


@router.get("/records")
async def list_event_records(
    folder_path: str = Query(..., description="Project folder path"),
    kind: str = Query(..., description="weave | speculate"),
):
    if kind not in event_tree_records.RECORD_KINDS:
        raise HTTPException(status_code=400, detail=f"未知的记录类型：{kind}")
    return {
        "status": "ok",
        "records": event_tree_records.list_records(folder_path, kind),
    }


@router.get("/records/read")
async def read_event_record(
    folder_path: str = Query(..., description="Project folder path"),
    kind: str = Query(..., description="weave | speculate"),
    name: str = Query(..., description="Record file name"),
):
    try:
        content = event_tree_records.read_record(folder_path, kind, name)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"status": "ok", "name": name, "content": content}


@router.post("/records/restore")
async def restore_event_record(req: RecordRestoreRequest):
    try:
        result = await event_tree_service.restore_record(req.folder_path, req.kind, req.name)
    except Exception as e:
        raise _translate(e) from e
    tree = event_tree_store.load_tree(req.folder_path)
    return {"status": "ok", "tree": tree, **result}


@router.delete("")
async def reset_tree(folder_path: str = Query(..., description="Project folder path")):
    tree = event_tree_store.empty_tree()
    event_tree_store.save_tree(folder_path, tree)
    return {"status": "ok", "tree": tree}
