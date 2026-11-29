"""Tests for the event tree streaming entries (监控台): frame sequences
over the SSE weave/speculate streams.

The LLM is mocked with respx returning SSE wire text (LLMClient.stream
parses ``data: `` lines), so tests can assert raw token frames, retry
milestones and the terminal done frame.
"""

import json
from pathlib import Path

import httpx
import pytest
import respx

from fastapi.responses import StreamingResponse

from models.config import ConfigData
from routers import event_tree_router
from services import event_tree_service as svc, event_tree_store as store
from tests.conftest import write_chapter
from tests.test_event_tree_service import (
    LLM_URL,
    _completion,
    _events_json,
    _make_project,
    _mock_llm,
)


def _cfg(**overrides) -> ConfigData:
    base = dict(
        llm_api_url=LLM_URL,
        llm_api_key="sk-test",
        llm_model="mock-model",
        thinking_enabled=False,
        reasoning_effort="high",
        event_tree_context_chars=0,
    )
    base.update(overrides)
    return ConfigData(**base)


def _sse_body(*deltas: str, tokens: int = 7) -> str:
    """LLM streaming wire format: content delta lines + usage + [DONE]."""
    lines = []
    for d in deltas:
        lines.append("data: " + json.dumps({"choices": [{"delta": {"content": d}}]}, ensure_ascii=False))
    lines.append("data: " + json.dumps({"choices": [{"delta": {}}], "usage": {"total_tokens": tokens}}))
    lines.append("data: [DONE]")
    return "\n".join(lines)


def _mock_llm_stream(*deltas: str):
    return respx.post(LLM_URL).mock(return_value=httpx.Response(200, text=_sse_body(*deltas)))


def _mock_stream_two_leg(events_sse: str, draft_sse: str):
    """Speculate-with-draft: leg 1 (events JSON) and leg 2 (prose, marked by
    the ``本次推演的事件`` header in its user content) both stream SSE.
    Continuation rounds (trailing ``继续：``) stream nothing — short-prose
    tests exhaust the round cap without appending."""
    def _respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        user = body["messages"][-1]["content"]
        if "本次推演的事件" not in user:
            return httpx.Response(200, text=events_sse)
        if "继续：" in user:
            return httpx.Response(200, text=_sse_body())
        return httpx.Response(200, text=draft_sse)

    return respx.post(LLM_URL).mock(side_effect=_respond)


async def _collect(agen) -> list[dict]:
    return [frame async for frame in agen]


class TestWeaveStream:
    @respx.mock
    async def test_frame_sequence_and_tree_saved(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端", 2: "转折"})
        deltas = ['[{"title": "事', '件甲", "summary": "摘', '要"}]']
        route = _mock_llm_stream(*deltas)

        agen = await svc.weave_stream(folder, "new", _cfg())
        frames = await _collect(agen)

        types = [f["type"] for f in frames]
        assert types.count("chapter_start") == 2
        assert types.count("chapter_done") == 2
        token_frames = [f for f in frames if f["type"] == "token"]
        assert sum(len(f["text"]) for f in token_frames) > 0
        # 每个 token 帧带章节号；done 收尾并携带已保存的树
        assert all(f.get("chapter_index") in (1, 2) for f in token_frames)
        done = frames[-1]
        assert done["type"] == "done"
        assert sorted(done["woven"]) == [1, 2]
        tree = store.load_tree(folder)
        # 每章拆出 1 个事件（mock 增量拼出的是单事件数组），两章共 2 节点
        assert len(tree["nodes"]) == 2
        assert all(f["events"] == 1 for f in frames if f["type"] == "chapter_done")
        assert route.call_count == 2

    @respx.mock
    async def test_unchanged_chapters_skip_frames_zero_llm(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        route = _mock_llm_stream("[]")  # 同一 URL → 同一 route，call_count 含首次编织
        before = route.call_count

        agen = await svc.weave_stream(folder, "new", _cfg())
        frames = await _collect(agen)

        skips = [f for f in frames if f["type"] == "skip"]
        assert [f["reason"] for f in skips] == ["unchanged"]
        assert frames[-1]["type"] == "done" and frames[-1]["woven"] == []
        assert route.call_count == before  # 未修改 → 零新增 LLM 调用

    @respx.mock
    async def test_retry_frame_on_empty_array(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        state = {"n": 0}

        def _respond(request: httpx.Request) -> httpx.Response:
            state["n"] += 1
            body = "[]" if state["n"] == 1 else _events_json(1)
            return httpx.Response(200, text=_sse_body(body))

        route = respx.post(LLM_URL).mock(side_effect=_respond)

        agen = await svc.weave_stream(folder, "new", _cfg())
        frames = await _collect(agen)

        retries = [f for f in frames if f["type"] == "retry"]
        assert len(retries) == 1 and retries[0]["excerpt"].startswith("[]")
        assert frames[-1]["type"] == "done" and frames[-1]["woven"] == [1]
        assert route.call_count == 2

    @respx.mock
    async def test_llm_failure_yields_error_frame_and_disk_untouched(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        respx.post(LLM_URL).mock(return_value=httpx.Response(500, text="boom"))

        agen = await svc.weave_stream(folder, "new", _cfg())
        frames = await _collect(agen)

        assert frames[-1]["type"] == "error"
        assert "500" in frames[-1]["message"]
        assert store.load_tree(folder)["nodes"] == []  # 先拆后换：磁盘未动

    @respx.mock
    async def test_stale_chapter_reports_skip_frame(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        write_chapter(tmp_project, 1, "开端", "# 开端\n\n改过了。")
        route = _mock_llm_stream("[]")
        before = route.call_count

        agen = await svc.weave_stream(folder, "new", _cfg())
        frames = await _collect(agen)

        skips = [f for f in frames if f["type"] == "skip"]
        assert skips[0]["reason"] == "stale"
        assert route.call_count == before

    def test_invalid_mode_raises_eagerly(self, tmp_project):
        with pytest.raises(ValueError):
            # weave_stream must validate before any frame is produced.
            import asyncio
            asyncio.run(svc.weave_stream(str(tmp_project), "bogus", _cfg()))

    def test_missing_folder_raises_eagerly(self, tmp_project):
        import asyncio
        with pytest.raises(FileNotFoundError):
            asyncio.run(svc.weave_stream(str(tmp_project / "nope"), "new", _cfg()))


class TestSpeculateStream:
    @respx.mock
    async def test_token_frames_then_done_with_tree(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        tree = store.load_tree(folder)
        tail = [n for n in tree["nodes"] if n["kind"] == "written"][-1]
        _mock_llm_stream('[{"title": "推演", "summary": "虚"}]')

        agen = await svc.speculate_stream(folder, tail["id"], 1, "new_branch", _cfg())
        frames = await _collect(agen)

        token_frames = [f for f in frames if f["type"] == "token"]
        assert len(token_frames) >= 1
        assert frames[-1]["type"] == "done"
        assert len(frames[-1]["created_ids"]) == 1
        saved = store.load_tree(folder)
        root = next(n for n in saved["nodes"] if n.get("kind") == "fictional")
        assert root["parent_id"] == tail["id"]
        assert root["branch_label"] == "分支1"

    @respx.mock
    async def test_missing_origin_raises_eagerly(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        import asyncio
        with pytest.raises(ValueError):
            await svc.speculate_stream(folder, "n999", 3, "new_branch", _cfg())

    @respx.mock
    async def test_draft_token_frames_then_done(self, tmp_project):
        """开启草稿：事件 token 帧之后是 draft_token 帧，草稿落草稿箱并链接首节点。"""
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        tree = store.load_tree(folder)
        tail = [n for n in tree["nodes"] if n["kind"] == "written"][-1]
        _mock_stream_two_leg(
            _sse_body('[{"title": "推演", "summary": "虚"}]'),
            _sse_body("夜色", "渐深，主角出发了。"),
        )

        agen = await svc.speculate_stream(
            folder, tail["id"], 1, "new_branch", _cfg(),
            direction="节奏放缓", draft=True, draft_chars=500,
        )
        frames = await _collect(agen)

        draft_tokens = [f for f in frames if f["type"] == "draft_token"]
        assert [f["text"] for f in draft_tokens] == ["夜色", "渐深，主角出发了。"]
        assert frames[-1]["type"] == "done"
        from pathlib import Path as _Path
        draft_path = _Path(frames[-1]["draft_file"])
        assert draft_path.parent == (_Path(folder) / "_续写草稿").resolve()
        assert draft_path.read_text(encoding="utf-8") == "夜色渐深，主角出发了。"
        saved = store.load_tree(folder)
        first = next(n for n in saved["nodes"] if n["id"] == frames[-1]["created_ids"][0])
        assert first["draft"] == "夜色渐深，主角出发了。"
        assert first["draft_file"] == frames[-1]["draft_file"]

        records = svc.event_tree_records.list_records(folder, "speculate")
        payload = svc.event_tree_records.extract_payload(
            svc.event_tree_records.read_record(folder, "speculate", records[0]["name"])
        )
        assert payload["draft"] == "夜色渐深，主角出发了。"
        assert payload["direction"] == "节奏放缓"

    @respx.mock
    async def test_draft_continuation_rounds_stream_frames(self, tmp_project):
        """一次产出不足 → 续写轮的 draft_token 帧继续追加（含 \n\n 分隔帧）。"""
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        tree = store.load_tree(folder)
        tail = [n for n in tree["nodes"] if n["kind"] == "written"][-1]

        def _respond(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            user = body["messages"][-1]["content"]
            if "本次推演的事件" not in user:
                return httpx.Response(200, text=_sse_body('[{"title": "推演", "summary": "虚"}]'))
            if "继续：" in user:
                return httpx.Response(200, text=_sse_body("续" * 500))
            return httpx.Response(200, text=_sse_body("起" * 100))

        respx.post(LLM_URL).mock(side_effect=_respond)

        agen = await svc.speculate_stream(
            folder, tail["id"], 1, "new_branch", _cfg(), draft=True, draft_chars=500,
        )
        frames = await _collect(agen)

        draft_tokens = [f for f in frames if f["type"] == "draft_token"]
        joined = "".join(f["text"] for f in draft_tokens)
        assert "\n\n" in joined  # 轮间分隔帧
        assert svc._draft_chars(joined) >= 500
        assert frames[-1]["type"] == "done"
        assert svc._draft_chars(frames[-1]["draft_file"] and Path(frames[-1]["draft_file"]).read_text(encoding="utf-8") or "") >= 500

    @respx.mock
    async def test_draft_error_frame_keeps_events(self, tmp_project):
        """草稿失败：draft_error 帧后仍 done，事件照常保存。"""
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        tree = store.load_tree(folder)
        tail = [n for n in tree["nodes"] if n["kind"] == "written"][-1]

        def _respond(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            user = body["messages"][-1]["content"]
            if "本次推演的事件" in user:
                return httpx.Response(500, text="draft boom")
            return httpx.Response(200, text=_sse_body('[{"title": "推演", "summary": "虚"}]'))

        respx.post(LLM_URL).mock(side_effect=_respond)

        agen = await svc.speculate_stream(folder, tail["id"], 1, "new_branch", _cfg(), draft=True)
        frames = await _collect(agen)

        errors = [f for f in frames if f["type"] == "draft_error"]
        assert len(errors) == 1
        assert "draft boom" in errors[0]["message"]
        assert frames[-1]["type"] == "done"
        assert len(frames[-1]["created_ids"]) == 1
        saved = store.load_tree(folder)
        first = next(n for n in saved["nodes"] if n["id"] == frames[-1]["created_ids"][0])
        assert "draft" not in first


class TestRouterStreamEndpoints:
    @respx.mock
    async def test_weave_stream_endpoint_returns_sse_response(self, tmp_project, monkeypatch):
        folder = _make_project(tmp_project, {1: "开端"})
        monkeypatch.setattr(event_tree_router, "load_config", lambda: _cfg())
        _mock_llm_stream(_events_json(1))

        resp = await event_tree_router.weave_events_stream(
            event_tree_router.WeaveRequest(folder_path=folder, mode="new")
        )
        assert isinstance(resp, StreamingResponse)
        assert resp.media_type == "text/event-stream"

    @respx.mock
    async def test_speculate_stream_endpoint_returns_sse_response(self, tmp_project, monkeypatch):
        folder = _make_project(tmp_project, {1: "开端"})
        monkeypatch.setattr(event_tree_router, "load_config", lambda: _cfg())
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        tree = store.load_tree(folder)
        tail = [n for n in tree["nodes"] if n["kind"] == "written"][-1]
        _mock_llm_stream(_events_json(9, 2))

        resp = await event_tree_router.speculate_events_stream(
            event_tree_router.SpeculateRequest(
                folder_path=folder, origin_node_id=tail["id"], count=2, attach="new_branch"
            )
        )
        assert isinstance(resp, StreamingResponse)

    async def test_stream_endpoints_map_errors_to_http(self, tmp_project):
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as err:
            await event_tree_router.weave_events_stream(
                event_tree_router.WeaveRequest(folder_path=str(tmp_project / "nope"), mode="new")
            )
        assert err.value.status_code == 404

        with pytest.raises(HTTPException) as err2:
            await event_tree_router.weave_events_stream(
                event_tree_router.WeaveRequest(folder_path=str(tmp_project), mode="bogus")
            )
        assert err2.value.status_code == 400
