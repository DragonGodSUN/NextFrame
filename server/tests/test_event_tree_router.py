"""Tests for the event tree router — handlers called directly (house style:
no ASGI transport), with config and LLM monkeypatched/mocked."""

import httpx
import pytest
import respx

from models.config import ConfigData
from routers import event_tree_router
from services import event_tree_store as store
from tests.conftest import write_chapter
from tests.test_event_tree_service import (
    LLM_URL,
    _completion,
    _events_json,
    _mock_llm,
)


def _cfg() -> ConfigData:
    return ConfigData(
        llm_api_url=LLM_URL,
        llm_api_key="sk-test",
        llm_model="mock-model",
        thinking_enabled=False,
        reasoning_effort="high",
    )


def _make_project(tmp_path) -> str:
    write_chapter(tmp_path, 1, "开端", "# 开端\n\n正文一。")
    write_chapter(tmp_path, 2, "转折", "# 转折\n\n正文二。")
    return str(tmp_path)


@pytest.fixture
def patched_cfg(monkeypatch):
    monkeypatch.setattr(event_tree_router, "load_config", lambda: _cfg())


class TestGetTree:
    async def test_empty_project_tree(self, tmp_project, patched_cfg):
        folder = _make_project(tmp_project)
        resp = await event_tree_router.get_event_tree(folder_path=folder)
        assert resp["status"] == "ok"
        assert resp["tree"]["nodes"] == []
        assert resp["chapter_status"]["1"]["woven"] is False

    async def test_missing_folder_404(self, tmp_project):
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as err:
            await event_tree_router.get_event_tree(folder_path=str(tmp_project / "nope"))
        assert err.value.status_code == 404


class TestWeaveAndSpeculate:
    @respx.mock
    async def test_weave_endpoint_returns_tree(self, tmp_project, patched_cfg):
        folder = _make_project(tmp_project)
        _mock_llm()
        resp = await event_tree_router.weave_events(
            event_tree_router.WeaveRequest(folder_path=folder, mode="new")
        )
        assert resp["status"] == "ok"
        assert sorted(resp["woven"]) == [1, 2]
        assert len(resp["tree"]["nodes"]) == 4

    @respx.mock
    async def test_weave_bad_mode_maps_400(self, tmp_project, patched_cfg):
        from fastapi import HTTPException

        folder = _make_project(tmp_project)
        with pytest.raises(HTTPException) as err:
            await event_tree_router.weave_events(
                event_tree_router.WeaveRequest(folder_path=folder, mode="bogus")
            )
        assert err.value.status_code == 400

    @respx.mock
    async def test_speculate_endpoint(self, tmp_project, patched_cfg):
        folder = _make_project(tmp_project)
        _mock_llm()
        woven = await event_tree_router.weave_events(
            event_tree_router.WeaveRequest(folder_path=folder, mode="new")
        )
        tail = woven["tree"]["nodes"][-1]["id"]
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(_events_json(9, 2)))
        )
        resp = await event_tree_router.speculate_events(
            event_tree_router.SpeculateRequest(
                folder_path=folder, origin_node_id=tail, count=2, attach="new_branch"
            )
        )
        assert len(resp["created_ids"]) == 2
        root = next(n for n in resp["tree"]["nodes"] if n["id"] == resp["created_ids"][0])
        assert root["branch_label"] == "分支1"
        assert root["parent_id"] == tail


    def test_speculate_draft_chars_bounds(self):
        """draft_chars 上限放开到 20000：15000 接受、25000 拒绝。"""
        from pydantic import ValidationError

        req = event_tree_router.SpeculateRequest(
            folder_path="x", origin_node_id="n1", count=1, attach="new_branch",
            draft=True, draft_chars=15000,
        )
        assert req.draft_chars == 15000
        with pytest.raises(ValidationError):
            event_tree_router.SpeculateRequest(
                folder_path="x", origin_node_id="n1", count=1, attach="new_branch",
                draft_chars=25000,
            )


class TestNodeEdit:
    async def _project_with_tree(self, tmp_path) -> str:
        write_chapter(tmp_path, 1, "开端", "# 开端\n\n正文。")
        folder = str(tmp_path)
        tree = store.empty_tree()
        e1 = store.add_node(tree, kind="written", title="旧题", summary="旧摘要", parent_id=None, chapter_index=1)
        store.add_node(tree, kind="fictional", title="F1", summary="虚", parent_id=e1["id"], branch_label="分支1")
        store.save_tree(folder, tree)
        return folder, e1

    async def test_update_node_persists(self, tmp_project):
        folder, e1 = await self._project_with_tree(tmp_project)
        resp = await event_tree_router.update_node(
            event_tree_router.NodeUpdateRequest(
                folder_path=folder, node_id=e1["id"], title="新题", summary="新摘要"
            )
        )
        assert resp["status"] == "ok"
        saved = store.load_tree(folder)
        assert saved["nodes"][0]["title"] == "新题"

    async def test_update_missing_node_404(self, tmp_project):
        from fastapi import HTTPException

        folder, _ = await self._project_with_tree(tmp_project)
        with pytest.raises(HTTPException) as err:
            await event_tree_router.update_node(
                event_tree_router.NodeUpdateRequest(
                    folder_path=folder, node_id="n999", title="x", summary="y"
                )
            )
        assert err.value.status_code == 404

    async def test_delete_fictional_subtree(self, tmp_project):
        from fastapi import HTTPException

        folder, e1 = await self._project_with_tree(tmp_project)
        tree = store.load_tree(folder)
        root = next(n for n in tree["nodes"] if n.get("kind") == "fictional")
        resp = await event_tree_router.delete_node(folder_path=folder, node_ids=[root["id"]])
        assert resp["removed_ids"] == [root["id"]]
        saved = store.load_tree(folder)
        assert [n["id"] for n in saved["nodes"]] == [e1["id"]]

    async def test_delete_written_node_refused(self, tmp_project):
        from fastapi import HTTPException

        folder, e1 = await self._project_with_tree(tmp_project)
        with pytest.raises(HTTPException) as err:
            await event_tree_router.delete_node(folder_path=folder, node_ids=[e1["id"]])
        assert err.value.status_code == 400

    async def test_delete_missing_node_404(self, tmp_project):
        from fastapi import HTTPException

        folder, _ = await self._project_with_tree(tmp_project)
        with pytest.raises(HTTPException) as err:
            await event_tree_router.delete_node(folder_path=folder, node_ids=["n999"])
        assert err.value.status_code == 404

    async def test_batch_delete_multiple_branches(self, tmp_project):
        """多选批量删除：删掉的分支消失，未选中的分支保留；已消失的 id 静默跳过。"""
        folder, e1 = await self._project_with_tree(tmp_project)
        tree = store.load_tree(folder)
        root = next(n for n in tree["nodes"] if n.get("kind") == "fictional")
        # 第二条虚构分支
        other = store.add_node(tree, kind="fictional", title="F2", summary="虚2", parent_id=e1["id"], branch_label="分支2")
        store.save_tree(folder, tree)

        resp = await event_tree_router.delete_node(
            folder_path=folder, node_ids=[root["id"], "n999"]
        )
        saved = store.load_tree(folder)
        assert [n["id"] for n in saved["nodes"]] == [e1["id"], other["id"]]
        assert resp["removed_ids"] == [root["id"]]

    async def test_batch_delete_all_missing_404(self, tmp_project):
        from fastapi import HTTPException

        folder, _ = await self._project_with_tree(tmp_project)
        with pytest.raises(HTTPException) as err:
            await event_tree_router.delete_node(folder_path=folder, node_ids=["n998", "n999"])
        assert err.value.status_code == 404

    async def test_reset_tree(self, tmp_project):
        folder, _ = await self._project_with_tree(tmp_project)
        resp = await event_tree_router.reset_tree(folder_path=folder)
        assert resp["status"] == "ok"
        assert store.load_tree(folder)["nodes"] == []

    # ── 手动添加节点（POST /node）──

    async def test_create_node_under_written_starts_branch(self, tmp_project):
        folder, e1 = await self._project_with_tree(tmp_project)
        resp = await event_tree_router.create_node(
            event_tree_router.NodeCreateRequest(
                folder_path=folder, parent_id=e1["id"], title="手动事件", summary="补一段"
            )
        )
        assert resp["status"] == "ok"
        node = resp["node"]
        assert node["kind"] == "fictional"
        assert node["branch_label"] == "分支2"  # 已有「分支1」占位
        assert node["origin_chapter_index"] == e1["chapter_index"]
        saved = store.load_tree(folder)
        assert next(n for n in saved["nodes"] if n["id"] == node["id"])["title"] == "手动事件"

    async def test_create_node_under_fictional_extends_chain(self, tmp_project):
        folder, _ = await self._project_with_tree(tmp_project)
        tree = store.load_tree(folder)
        root = next(n for n in tree["nodes"] if n.get("kind") == "fictional")
        resp = await event_tree_router.create_node(
            event_tree_router.NodeCreateRequest(folder_path=folder, parent_id=root["id"], title="续接")
        )
        node = resp["node"]
        assert node["parent_id"] == root["id"]
        assert node["branch_label"] is None

    async def test_create_node_missing_parent_404(self, tmp_project):
        from fastapi import HTTPException

        folder, _ = await self._project_with_tree(tmp_project)
        with pytest.raises(HTTPException) as err:
            await event_tree_router.create_node(
                event_tree_router.NodeCreateRequest(folder_path=folder, parent_id="n999", title="x")
            )
        assert err.value.status_code == 404

    async def test_create_node_blank_title_400(self, tmp_project):
        from fastapi import HTTPException

        folder, e1 = await self._project_with_tree(tmp_project)
        with pytest.raises(HTTPException) as err:
            await event_tree_router.create_node(
                event_tree_router.NodeCreateRequest(folder_path=folder, parent_id=e1["id"], title="  ")
            )
        assert err.value.status_code == 400

    # ── 部分编辑 / 换色 / 改名（PATCH /node）──

    async def test_update_node_color_only_keeps_text(self, tmp_project):
        folder, _ = await self._project_with_tree(tmp_project)
        tree = store.load_tree(folder)
        root = next(n for n in tree["nodes"] if n.get("kind") == "fictional")
        resp = await event_tree_router.update_node(
            event_tree_router.NodeUpdateRequest(folder_path=folder, node_id=root["id"], color="rose")
        )
        saved = next(n for n in resp["tree"]["nodes"] if n["id"] == root["id"])
        assert saved["color"] == "rose"
        assert saved["title"] == "F1"      # 未提供 → 原样保留
        assert saved["summary"] == "虚"

    async def test_update_node_branch_label_and_clear(self, tmp_project):
        folder, _ = await self._project_with_tree(tmp_project)
        tree = store.load_tree(folder)
        root = next(n for n in tree["nodes"] if n.get("branch_label"))
        resp = await event_tree_router.update_node(
            event_tree_router.NodeUpdateRequest(folder_path=folder, node_id=root["id"], branch_label="黑化线")
        )
        saved = next(n for n in resp["tree"]["nodes"] if n["id"] == root["id"])
        assert saved["branch_label"] == "黑化线"
        resp2 = await event_tree_router.update_node(
            event_tree_router.NodeUpdateRequest(folder_path=folder, node_id=root["id"], branch_label="")
        )
        saved2 = next(n for n in resp2["tree"]["nodes"] if n["id"] == root["id"])
        assert saved2["branch_label"] is None

    async def test_update_node_color_on_written_refused(self, tmp_project):
        from fastapi import HTTPException

        folder, e1 = await self._project_with_tree(tmp_project)
        with pytest.raises(HTTPException) as err:
            await event_tree_router.update_node(
                event_tree_router.NodeUpdateRequest(folder_path=folder, node_id=e1["id"], color="rose")
            )
        assert err.value.status_code == 400

    async def test_update_node_unknown_color_400(self, tmp_project):
        from fastapi import HTTPException

        folder, _ = await self._project_with_tree(tmp_project)
        tree = store.load_tree(folder)
        root = next(n for n in tree["nodes"] if n.get("kind") == "fictional")
        with pytest.raises(HTTPException) as err:
            await event_tree_router.update_node(
                event_tree_router.NodeUpdateRequest(folder_path=folder, node_id=root["id"], color="nope")
            )
        assert err.value.status_code == 400


class TestChapterSummaryEdit:
    async def test_update_chapter_summary_persists(self, tmp_project):
        write_chapter(tmp_project, 1, "开端", "# 开端\n\n正文。")
        folder = str(tmp_project)
        tree = store.empty_tree()
        store.add_node(tree, kind="written", title="事件甲", summary="摘要", parent_id=None, chapter_index=1)
        tree["chapters"]["1"] = {"hash": "h", "name": "00001_开端.md", "summary": "旧简述"}
        store.save_tree(folder, tree)

        resp = await event_tree_router.update_chapter(
            event_tree_router.ChapterUpdateRequest(
                folder_path=folder, chapter_index=1, summary="新简述"
            )
        )
        assert resp["status"] == "ok"
        saved = store.load_tree(folder)
        assert saved["chapters"]["1"]["summary"] == "新简述"

    async def test_update_unwoven_chapter_404(self, tmp_project):
        from fastapi import HTTPException

        folder = _make_project(tmp_project)
        with pytest.raises(HTTPException) as err:
            await event_tree_router.update_chapter(
                event_tree_router.ChapterUpdateRequest(
                    folder_path=folder, chapter_index=5, summary="x"
                )
            )
        assert err.value.status_code == 404
