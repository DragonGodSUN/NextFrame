"""Tests for the event tree service — the incremental weave contract,
rebuild semantics, and LLM output parsing.

The LLM is mocked with respx: the route answers each decomposition request
with a JSON event array whose titles embed the chapter number, so tests can
verify which chapters were actually re-decomposed.
"""

import json
import re
from pathlib import Path

import httpx
import pytest
import respx

from models.config import ConfigData
from services import event_tree_service as svc, event_tree_store as store
from tests.conftest import write_chapter

LLM_URL = "https://mock.llm/v1/chat/completions"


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


def _completion(content: str) -> dict:
    return {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {"total_tokens": 10, "prompt_tokens": 5, "completion_tokens": 5},
    }


def _events_json(n: int, count: int = 2) -> str:
    return json.dumps(
        [{"title": f"事件{n}-{i}", "summary": f"第{n}章事件{i}摘要"} for i in range(1, count + 1)],
        ensure_ascii=False,
    )


def _events_object(n: int, summary: str | None = None) -> str:
    """New weave contract: chapter digest + events array in one object."""
    return json.dumps(
        {
            "summary": summary or f"第{n}章整体走向简述",
            "events": [
                {"title": f"事件{n}-{i}", "summary": f"第{n}章事件{i}摘要"}
                for i in range(1, 3)
            ],
        },
        ensure_ascii=False,
    )


def _mock_llm(counts: dict[int, int] | None = None):
    """Answer each weave request with events tagged by the chapter number
    found in the user content (``# 0000N_…`` header)."""

    def _respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        user = body["messages"][-1]["content"]
        match = re.search(r"# (\d{5})_", user)
        n = int(match.group(1)) if match else 0
        return httpx.Response(200, json=_completion(_events_json(n, (counts or {}).get(n, 2))))

    return respx.post(LLM_URL).mock(side_effect=_respond)


def _mock_two_leg(events_content: str, draft_content: str):
    """Speculate with a draft: leg 1 returns the events JSON, leg 2 (marked
    by the ``本次推演的事件`` header in its user content) returns prose.
    Continuation rounds (marked by the trailing ``继续：``) return empty —
    short-prose tests therefore exhaust the round cap without appending."""
    def _respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        user = body["messages"][-1]["content"]
        if "本次推演的事件" not in user:
            return httpx.Response(200, json=_completion(events_content))
        if "继续：" in user:
            return httpx.Response(200, json=_completion(""))
        return httpx.Response(200, json=_completion(draft_content))

    return respx.post(LLM_URL).mock(side_effect=_respond)


def _make_project(tmp_path, chapters: dict[int, str]):
    for num, name in chapters.items():
        write_chapter(tmp_path, num, name, f"# {name}\n\n第{num}章正文内容。")
    return str(tmp_path)


# ── parse_events_json ──


class TestParseEventsJson:
    def test_plain_array(self):
        events = svc.parse_events_json(_events_json(1))
        assert events[0]["title"] == "事件1-1"

    def test_code_fence(self):
        text = f"```json\n{_events_json(1)}\n```"
        assert len(svc.parse_events_json(text)) == 2

    def test_prose_around_array(self):
        text = f"好的，以下是事件：\n{_events_json(1)}\n希望有帮助"
        assert len(svc.parse_events_json(text)) == 2

    def test_dict_wrapper(self):
        text = json.dumps({"events": json.loads(_events_json(1))}, ensure_ascii=False)
        assert len(svc.parse_events_json(text)) == 2

    def test_garbage_raises(self):
        with pytest.raises(svc.LLMOutputError):
            svc.parse_events_json("这不是JSON输出")

    def test_items_without_title_are_dropped(self):
        text = json.dumps(
            [{"title": "", "summary": "x"}, {"summary": "y"}, {"title": "有效", "summary": ""}],
            ensure_ascii=False,
        )
        events = svc.parse_events_json(text)
        assert [e["title"] for e in events] == ["有效"]


# ── line fallback (models that ignore the JSON format) ──


class TestParseEventsLines:
    def test_numbered_lines_with_summary(self):
        text = "1. 夜探兵营：林殊夜探军营发现异动\n2. 密信被截：谢玉截获密信起疑\n"
        events = svc.parse_events_lines(text)
        assert len(events) == 2
        assert events[0] == {"title": "夜探兵营", "summary": "林殊夜探军营发现异动"}

    def test_dashes_and_summaryless_lines(self):
        text = "- 遇袭\n* 突围：冲出重围"
        events = svc.parse_events_lines(text)
        assert events[0] == {"title": "遇袭", "summary": ""}
        assert events[1]["title"] == "突围"

    def test_plain_prose_yields_nothing(self):
        assert svc.parse_events_lines("一段完全没格式的文字。") == []


# ── chapter digest (章节级简述) ──


class TestParseEventsPayload:
    def test_object_shape_returns_summary(self):
        events, summary = svc.parse_events_payload(_events_object(1))
        assert summary == "第1章整体走向简述"
        assert [e["title"] for e in events] == ["事件1-1", "事件1-2"]

    def test_bare_array_returns_empty_summary(self):
        events, summary = svc.parse_events_payload(_events_json(1))
        assert summary == ""
        assert len(events) == 2

    def test_garbage_raises(self):
        with pytest.raises(svc.LLMOutputError):
            svc.parse_events_payload("完全不是 JSON")


class TestChapterDigest:
    @respx.mock
    async def test_weave_stores_chapter_summary(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(_events_object(1, "开端章简述")))
        )

        await svc.weave(folder, "new", _cfg())

        tree = store.load_tree(folder)
        assert tree["chapters"]["1"]["summary"] == "开端章简述"
        assert len(store.chapter_events(tree, 1)) == 2  # 事件链不受影响

    def test_speculate_context_uses_raw_text_before_anchor(self, tmp_project):
        """推演上下文 = 锚点之前的原文：前章全文 + 本章锚点前半；锚后绝不出现。"""
        write_chapter(tmp_project, 1, "一章", "第一章开头。第一章结尾。")
        ch2 = "第二章前半部分。第二章锚后内容。"
        write_chapter(tmp_project, 2, "二章", ch2)
        folder = str(tmp_project)
        tree = store.empty_tree()
        e1 = store.add_node(tree, kind="written", title="前章事件", summary="", parent_id=None, chapter_index=1)
        e2 = store.add_node(tree, kind="written", title="本章事件", summary="", parent_id=e1["id"], chapter_index=2)
        tree["chapters"]["1"] = {"hash": "h", "name": "00001_一章.md"}
        tree["chapters"]["2"] = {"hash": "h", "name": "00002_二章.md"}
        mid = ch2.find("前半部分")
        e2["anchor_start"] = mid
        e2["anchor_end"] = mid + 4
        store.save_tree(folder, tree)

        parts = svc._speculate_parts(tree, folder, e2, 3, 0)
        raw_block = next(p for p in parts if p.startswith("# 推演锚点之前的原文"))
        assert "第一章开头" in raw_block          # 前章全文
        assert "第一章结尾" in raw_block
        assert "锚后内容" not in raw_block        # 锚点之后的原文绝不进上下文
        assert "前半部分" not in raw_block        # 锚点本身（事件发生处）起的内容在锚点之后

    def test_speculate_far_chapters_degrade_to_digests(self, tmp_project):
        """上下文截断后，被挤出的早期章节退化为章节级简述行。"""
        write_chapter(tmp_project, 1, "一章", "第一章正文。" * 50)
        write_chapter(tmp_project, 2, "二章", "第二章正文。" * 50)
        folder = str(tmp_project)
        tree = store.empty_tree()
        e1 = store.add_node(tree, kind="written", title="事件一", summary="", parent_id=None, chapter_index=1)
        e2 = store.add_node(tree, kind="written", title="事件二", summary="", parent_id=e1["id"], chapter_index=2)
        tree["chapters"]["1"] = {"hash": "h", "name": "00001_一章.md", "summary": "第一章简述"}
        tree["chapters"]["2"] = {"hash": "h", "name": "00002_二章.md", "summary": "第二章简述"}
        store.save_tree(folder, tree)

        parts = svc._speculate_parts(tree, folder, e2, 3, 100)
        digest_block = next(p for p in parts if p.startswith("……"))
        assert "第1章：第一章简述" in digest_block
        raw_block = next(p for p in parts if p.startswith("# 推演锚点之前的原文"))
        assert "第一章正文" not in raw_block      # 已被截掉
        assert "第二章正文" in raw_block          # 锚点附近的原文保留

    def test_speculate_fictional_origin_keeps_branch_path(self, tmp_project):
        """虚构起点：锚定回溯到所属章锚点，并保留分支既有虚构路径。"""
        write_chapter(tmp_project, 1, "一章", "第一章正文内容。")
        folder = str(tmp_project)
        tree = store.empty_tree()
        e1 = store.add_node(tree, kind="written", title="事件一", summary="", parent_id=None, chapter_index=1)
        f1 = store.add_node(tree, kind="fictional", title="推演一", summary="虚一", parent_id=e1["id"], branch_label="分支1")
        f2 = store.add_node(tree, kind="fictional", title="推演二", summary="虚二", parent_id=f1["id"])
        tree["chapters"]["1"] = {"hash": "h", "name": "00001_一章.md"}
        e1["anchor_start"] = 5  # 「第一章正文」之后 → 前文含正文前半
        e1["anchor_end"] = 9
        store.save_tree(folder, tree)

        parts = svc._speculate_parts(tree, folder, f2, 3, 0)
        raw_block = next(p for p in parts if p.startswith("# 推演锚点之前的原文"))
        assert "第一章正文" in raw_block
        branch_block = next(p for p in parts if p.startswith("# 既有虚构推演"))
        assert "（分支1）推演一" in branch_block
        assert "推演二" in branch_block

    def test_speculate_direction_enters_context(self, tmp_project):
        """推演方向：作者的方向提示作为独立块进入 user 上下文；为空时不出现。"""
        write_chapter(tmp_project, 1, "一章", "第一章正文内容。")
        folder = str(tmp_project)
        tree = store.empty_tree()
        e1 = store.add_node(tree, kind="written", title="事件一", summary="", parent_id=None, chapter_index=1)
        tree["chapters"]["1"] = {"hash": "h", "name": "00001_一章.md"}
        store.save_tree(folder, tree)

        parts = svc._speculate_parts(tree, folder, e1, 3, 0, direction="主角逐步黑化")
        direction_block = next(p for p in parts if p.startswith("# 推演方向"))
        assert "主角逐步黑化" in direction_block
        assert "必须遵循" in direction_block

        plain = svc._speculate_parts(tree, folder, e1, 3, 0)
        assert not any(p.startswith("# 推演方向") for p in plain)

    @respx.mock
    async def test_full_rebuild_regenerates_summary(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(_events_object(1, "重构后的简述")))
        )
        await svc.weave(folder, "new", _cfg())
        # 模拟旧简述
        tree = store.load_tree(folder)
        tree["chapters"]["1"]["summary"] = "旧简述"
        store.save_tree(folder, tree)

        await svc.weave(folder, "full", _cfg())

        tree = store.load_tree(folder)
        assert tree["chapters"]["1"]["summary"] == "重构后的简述"


# ── weave: incremental new-mode contract ──


class TestWeaveNew:
    @respx.mock
    async def test_weave_two_chapters_and_chain(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端", 2: "转折"})
        route = _mock_llm()

        result = await svc.weave(folder, "new", _cfg())

        assert sorted(result["woven"]) == [1, 2]
        assert route.call_count == 2
        tree = store.load_tree(folder)
        ev1 = store.chapter_events(tree, 1)
        ev2 = store.chapter_events(tree, 2)
        assert ev1[0]["parent_id"] is None
        assert ev1[1]["parent_id"] == ev1[0]["id"]
        assert ev2[0]["parent_id"] == ev1[1]["id"]  # 章首尾连接
        assert result["stale"] == []

    @respx.mock
    async def test_unchanged_chapters_cost_zero_llm_calls(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端", 2: "转折"})
        route = _mock_llm()
        await svc.weave(folder, "new", _cfg())
        assert route.call_count == 2

        # 先前的文章未修改 → 事件线保持不变，只字不拆
        result = await svc.weave(folder, "new", _cfg())
        assert result["woven"] == []
        assert route.call_count == 2  # no new calls
        tree = store.load_tree(folder)
        assert len(tree["nodes"]) == 4

    @respx.mock
    async def test_empty_array_triggers_corrective_retry(self, tmp_project):
        """模型回字面 []：第一次解析失败 → 带纠正信息重试一次 → 成功。"""
        folder = _make_project(tmp_project, {1: "开端"})
        state = {"n": 0}

        def _respond(request: httpx.Request) -> httpx.Response:
            state["n"] += 1
            content = "[]" if state["n"] == 1 else _events_json(1)
            return httpx.Response(200, json=_completion(content))

        route = respx.post(LLM_URL).mock(side_effect=_respond)

        result = await svc.weave(folder, "new", _cfg())

        assert result["woven"] == [1]
        assert route.call_count == 2
        tree = store.load_tree(folder)
        assert len(store.chapter_events(tree, 1)) == 2

    @respx.mock
    async def test_line_fallback_when_json_never_comes(self, tmp_project):
        """重试仍不是 JSON，但输出是「1. 标题：摘要」行 → 行级兜底解析。"""
        folder = _make_project(tmp_project, {1: "开端"})
        state = {"n": 0}

        def _respond(request: httpx.Request) -> httpx.Response:
            state["n"] += 1
            content = "[]" if state["n"] == 1 else "1. 夜探兵营：发现异动\n2. 密信被截：谢玉起疑"
            return httpx.Response(200, json=_completion(content))

        route = respx.post(LLM_URL).mock(side_effect=_respond)

        await svc.weave(folder, "new", _cfg())

        assert route.call_count == 2
        tree = store.load_tree(folder)
        events = store.chapter_events(tree, 1)
        assert [e["title"] for e in events] == ["夜探兵营", "密信被截"]

    @respx.mock
    async def test_both_attempts_garbage_raises(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        route = respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion("[]")))
        with pytest.raises(svc.LLMOutputError):
            await svc.weave(folder, "new", _cfg())
        assert route.call_count == 2  # 已重试一次才放弃

    @respx.mock
    async def test_empty_chapter_is_skipped(self, tmp_project):
        """空章节文件没有可拆正文，跳过且不烧 LLM 调用。"""
        (tmp_project / "00001_空章.md").write_text("", encoding="utf-8")  # conftest 帮手会把空 body 换成默认正文
        write_chapter(tmp_project, 2, "有货", "# 有货\n\n正文。")
        folder = str(tmp_project)
        route = _mock_llm()

        result = await svc.weave(folder, "new", _cfg())

        assert result["woven"] == [2]
        assert route.call_count == 1

    @respx.mock
    async def test_modified_chapter_reports_stale_and_stays(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端", 2: "转折"})
        route = _mock_llm()
        await svc.weave(folder, "new", _cfg())

        write_chapter(tmp_project, 2, "转折", "# 转折\n\n改写后的第二章。")
        result = await svc.weave(folder, "new", _cfg())

        assert result["stale"] == [2]
        assert result["woven"] == []
        assert route.call_count == 2
        tree = store.load_tree(folder)
        assert len(store.chapter_events(tree, 2)) == 2  # untouched old events

    @respx.mock
    async def test_new_chapter_between_woven_ones_relinks(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        # 作者在 1、2 之间插入了新章（重编号场景：新章号 3 也在后面）
        write_chapter(tmp_project, 2, "插入", "# 插入\n\n中间章。")

        result = await svc.weave(folder, "new", _cfg())
        assert result["woven"] == [2]
        tree = store.load_tree(folder)
        ev1 = store.chapter_events(tree, 1)
        ev2 = store.chapter_events(tree, 2)
        assert ev2[0]["parent_id"] == ev1[-1]["id"]  # 挂到前章尾

    async def test_missing_folder_raises(self, tmp_project):
        with pytest.raises(FileNotFoundError):
            await svc.weave(str(tmp_project / "nope"), "new", _cfg())


# ── weave: rebuild semantics ──


class TestWeaveRebuild:
    async def _build_with_branch(self, tmp_project):
        """Weave two chapters, then speculate one branch off chapter 1's
        first event; returns (folder, tree, branch_root_id)."""
        folder = _make_project(tmp_project, {1: "开端", 2: "转折"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        tree = store.load_tree(folder)
        origin = store.chapter_events(tree, 1)[0]
        with respx.mock:
            respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion(_events_json(99))))
            await svc.speculate(folder, origin["id"], 2, "new_branch", _cfg())
        tree = store.load_tree(folder)
        root = next(n for n in tree["nodes"] if n.get("kind") == "fictional")
        return folder, tree, root

    @respx.mock
    async def test_full_rebuild_regenerates_axis_and_keeps_branch(self, tmp_project):
        folder, _, root = await self._build_with_branch(tmp_project)
        route = _mock_llm()

        result = await svc.weave(folder, "full", _cfg())

        assert sorted(result["woven"]) == [1, 2]
        assert route.call_count == 2
        tree = store.load_tree(folder)
        assert all(n["id"] != root["parent_id"] for n in tree["nodes"] if n.get("kind") == "fictional")
        # 分支根重挂到 origin 章的新首事件
        reattached = next(n for n in tree["nodes"] if n["id"] == root["id"])
        new_head = store.chapter_events(tree, 1)[0]
        assert reattached["parent_id"] == new_head["id"]
        assert reattached["origin_chapter_index"] == 1
        assert len(store.chapter_events(tree, 1)) == 2

    @respx.mock
    async def test_chapter_rebuild_replaces_only_that_chapter(self, tmp_project):
        folder, tree_before, root = await self._build_with_branch(tmp_project)
        ch1_ids = [n["id"] for n in store.chapter_events(tree_before, 1)]
        ch2_ids = [n["id"] for n in store.chapter_events(tree_before, 2)]
        route = _mock_llm()

        await svc.weave(folder, "chapter", _cfg(), chapter_index=1)

        assert route.call_count == 1
        tree = store.load_tree(folder)
        new_ch1 = [n["id"] for n in store.chapter_events(tree, 1)]
        assert not set(new_ch1) & set(ch1_ids)  # 第一章全部换新
        assert [n["id"] for n in store.chapter_events(tree, 2)] == ch2_ids  # 第二章不动
        ev1 = store.chapter_events(tree, 1)
        ev2 = store.chapter_events(tree, 2)
        assert ev1[0]["parent_id"] is None
        assert ev2[0]["parent_id"] == ev1[-1]["id"]  # 链重新接好
        # 分支根（原挂第一章首事件）重挂到第一章新首事件
        reattached = next(n for n in tree["nodes"] if n["id"] == root["id"])
        assert reattached["parent_id"] == ev1[0]["id"]

    async def test_chapter_rebuild_requires_existing_chapter(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        with pytest.raises(ValueError):
            await svc.weave(folder, "chapter", _cfg(), chapter_index=9)

    @respx.mock
    async def test_failed_llm_leaves_old_axis_intact(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        route = _mock_llm()
        await svc.weave(folder, "new", _cfg())
        before = store.load_tree(folder)

        route.mock(return_value=httpx.Response(500, text="boom"))
        with pytest.raises(Exception):
            await svc.weave(folder, "full", _cfg())

        after = store.load_tree(folder)
        assert [n["id"] for n in after["nodes"]] == [n["id"] for n in before["nodes"]]


# ── speculate ──


class TestSpeculate:
    async def _weave_one_chapter(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        tree = store.load_tree(folder)
        return folder, tree, store.chapter_events(tree, 1)[-1]

    @respx.mock
    async def test_new_branch_then_second_branch_labels(self, tmp_project):
        folder, tree, tail = await self._weave_one_chapter(tmp_project)
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion(_events_json(9, 3))))

        r1 = await svc.speculate(folder, tail["id"], 3, "new_branch", _cfg())
        r2 = await svc.speculate(folder, tail["id"], 2, "new_branch", _cfg())

        tree = store.load_tree(folder)
        roots = [n for n in tree["nodes"] if n.get("kind") == "fictional" and n.get("branch_label")]
        assert [n["branch_label"] for n in roots] == ["分支1", "分支2"]
        assert len(r1["created_ids"]) == 3
        assert len(r2["created_ids"]) == 2
        # 分支根挂在起点上，后续事件首尾相连
        assert next(n for n in tree["nodes"] if n["id"] == r1["created_ids"][0])["parent_id"] == tail["id"]
        assert next(n for n in tree["nodes"] if n["id"] == r1["created_ids"][1])["parent_id"] == r1["created_ids"][0]
        # 同一起点两条虚构分支 → 分支事件树
        assert all(n["parent_id"] == tail["id"] for n in roots)

    @respx.mock
    async def test_append_extends_branch_tail(self, tmp_project):
        folder, tree, tail = await self._weave_one_chapter(tmp_project)
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion(_events_json(9, 2))))
        r1 = await svc.speculate(folder, tail["id"], 2, "new_branch", _cfg())
        branch_tail = r1["created_ids"][-1]

        r2 = await svc.speculate(folder, branch_tail, 2, "append", _cfg())

        tree = store.load_tree(folder)
        first = next(n for n in tree["nodes"] if n["id"] == r2["created_ids"][0])
        assert first["parent_id"] == branch_tail
        assert first.get("branch_label") is None  # 延长不新建分支根
        assert len(r2["created_ids"]) == 2

    @respx.mock
    async def test_count_is_clamped(self, tmp_project):
        folder, tree, tail = await self._weave_one_chapter(tmp_project)
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion(_events_json(9, 20))))
        result = await svc.speculate(folder, tail["id"], 10, "new_branch", _cfg())
        assert len(result["created_ids"]) == 10

    async def test_missing_node_raises(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        with pytest.raises(ValueError):
            await svc.speculate(folder, "n999", 3, "new_branch", _cfg())

    @respx.mock
    async def test_branch_origin_chapter_inherited_for_rebuild(self, tmp_project):
        folder, tree, tail = await self._weave_one_chapter(tmp_project)
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion(_events_json(9, 2))))
        await svc.speculate(folder, tail["id"], 2, "new_branch", _cfg())
        tree = store.load_tree(folder)
        root = next(n for n in tree["nodes"] if n.get("kind") == "fictional")
        assert root["origin_chapter_index"] == 1

    @respx.mock
    async def test_draft_leg_writes_prose_on_first_node(self, tmp_project):
        """开启草稿：第二段 LLM 调用产出正文，落草稿箱文件并链接首节点。"""
        folder, tree, tail = await self._weave_one_chapter(tmp_project)
        prose = "夜色渐深，主角推门而出，心中已有了决断。"
        _mock_two_leg(_events_json(9, 2), prose)

        result = await svc.speculate(
            folder, tail["id"], 2, "new_branch", _cfg(),
            direction="节奏放缓", draft=True, draft_chars=500,
        )

        assert result["draft"] == prose
        assert result["draft_error"] is None
        # 草稿箱落盘 + 节点链接（路径在 _续写草稿/ 下，内容=全文）
        draft_path = Path(result["draft_file"])
        assert draft_path.parent == (Path(folder) / "_续写草稿").resolve()
        assert draft_path.read_text(encoding="utf-8") == prose
        assert draft_path.name.startswith("推演_事件1-2_")  # 用起点标题命名
        tree = store.load_tree(folder)
        first = next(n for n in tree["nodes"] if n["id"] == result["created_ids"][0])
        assert first["draft"] == prose  # 短文全文即预览
        assert first["draft_file"] == result["draft_file"]
        chain = next(n for n in tree["nodes"] if n["id"] == result["created_ids"][1])
        assert "draft" not in chain  # 只有首节点带草稿

        records = svc.event_tree_records.list_records(folder, "speculate")
        payload = svc.event_tree_records.extract_payload(
            svc.event_tree_records.read_record(folder, "speculate", records[0]["name"])
        )
        assert payload["draft"] == prose
        assert payload["direction"] == "节奏放缓"

    @respx.mock
    async def test_draft_long_prose_is_previewed_and_stored_full(self, tmp_project):
        """长草稿：节点只存 ≤400 字预览，全文在草稿箱文件里。"""
        folder, tree, tail = await self._weave_one_chapter(tmp_project)
        prose = "长" * 900
        _mock_two_leg(_events_json(9, 2), prose)

        result = await svc.speculate(folder, tail["id"], 2, "new_branch", _cfg(), draft=True)

        tree = store.load_tree(folder)
        first = next(n for n in tree["nodes"] if n["id"] == result["created_ids"][0])
        assert len(first["draft"]) == store.DRAFT_EXCERPT_MAX
        assert Path(first["draft_file"]).read_text(encoding="utf-8") == prose

    @respx.mock
    async def test_draft_continuation_loop_reaches_target(self, tmp_project):
        """一次产出不足 → draft_continue 续写至达标（去空格口径）。"""
        folder, tree, tail = await self._weave_one_chapter(tmp_project)

        def _respond(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            user = body["messages"][-1]["content"]
            if "本次推演的事件" not in user:
                return httpx.Response(200, json=_completion(_events_json(9, 2)))
            if "继续：" in user:
                # 续写轮：一口气补足 500 字
                return httpx.Response(200, json=_completion("续" * 500))
            return httpx.Response(200, json=_completion("起" * 100))

        respx.post(LLM_URL).mock(side_effect=_respond)

        result = await svc.speculate(
            folder, tail["id"], 2, "new_branch", _cfg(), draft=True, draft_chars=500,
        )

        assert svc._draft_chars(result["draft"]) >= 500
        draft_path = Path(result["draft_file"])
        assert svc._draft_chars(draft_path.read_text(encoding="utf-8")) >= 500

    @respx.mock
    async def test_draft_failure_keeps_events(self, tmp_project):
        """草稿失败不毁事件：draft_error 带回原因，事件照常保存。"""
        folder, tree, tail = await self._weave_one_chapter(tmp_project)

        def _respond(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content)
            user = body["messages"][-1]["content"]
            if "本次推演的事件" in user:
                return httpx.Response(500, text="boom")
            return httpx.Response(200, json=_completion(_events_json(9, 2)))

        respx.post(LLM_URL).mock(side_effect=_respond)

        result = await svc.speculate(folder, tail["id"], 2, "new_branch", _cfg(), draft=True)

        assert result["draft"] is None
        assert "boom" in result["draft_error"]
        assert len(result["created_ids"]) == 2
        saved = store.load_tree(folder)
        first = next(n for n in saved["nodes"] if n["id"] == result["created_ids"][0])
        assert "draft" not in first

    @respx.mock
    async def test_no_draft_leg_by_default(self, tmp_project):
        # 手工起树（不经过 weave），整测只发一次 LLM 调用
        folder = _make_project(tmp_project, {1: "开端"})
        tree = store.empty_tree()
        e1 = store.add_node(tree, kind="written", title="事件一", summary="", parent_id=None, chapter_index=1)
        store.save_tree(folder, tree)
        route = respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(_events_json(9, 2)))
        )
        result = await svc.speculate(folder, e1["id"], 2, "new_branch", _cfg())
        assert route.call_count == 1  # 只有事件一段
        assert result["draft"] is None


class TestDraftBox:
    """草稿箱落盘：命名安全化、冲突后缀、恢复重建。"""

    def test_safe_draft_stem_strips_unsafe_chars(self):
        # Windows 文件名非法字符（ASCII）；全角标点合法、保留
        assert svc._safe_draft_stem('夜探:军营*上?"<>|空') == "夜探军营上空"
        assert svc._safe_draft_stem("字" * 40) == "字" * 24
        assert svc._safe_draft_stem("   ") == ""

    def test_save_draft_file_collision_suffix(self, tmp_project, monkeypatch):
        """同名（同秒同标题）→ _1 后缀，不覆盖。"""
        from datetime import datetime as real_datetime

        fixed = real_datetime(2026, 11, 29, 12, 0, 0)

        class FakeDatetime:
            @staticmethod
            def now():
                return fixed

        monkeypatch.setattr(svc, "datetime", FakeDatetime)
        folder = str(tmp_project)
        p1 = svc._save_draft_file(folder, "夜探军营", "第一份")
        p2 = svc._save_draft_file(folder, "夜探军营", "第二份")
        assert Path(p1).name == "推演_夜探军营_20261129_120000.md"
        assert Path(p2).name == "推演_夜探军营_20261129_120000_1.md"
        assert Path(p1).read_text(encoding="utf-8") == "第一份"
        assert Path(p2).read_text(encoding="utf-8") == "第二份"

    @respx.mock
    async def test_restore_rematerializes_draft_file(self, tmp_project):
        """恢复记录：draft 重建为草稿箱新文件并链接到首节点。"""
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        _mock_two_leg(_events_json(9, 2), "恢复用的草稿正文。")
        tree = store.load_tree(folder)
        tail = [n for n in tree["nodes"] if n["kind"] == "written"][-1]
        await svc.speculate(folder, tail["id"], 2, "new_branch", _cfg(), draft=True)

        records = svc.event_tree_records.list_records(folder, "speculate")
        tree = store.load_tree(folder)
        fictional_ids = [n["id"] for n in tree["nodes"] if n.get("kind") == "fictional"]
        store.remove_nodes(tree, fictional_ids)
        store.save_tree(folder, tree)

        await svc.restore_record(folder, "speculate", records[0]["name"])
        tree = store.load_tree(folder)
        roots = [n for n in tree["nodes"] if n.get("kind") == "fictional"]
        assert roots[0]["draft"] == "恢复用的草稿正文。"
        restored_path = Path(roots[0]["draft_file"])
        assert restored_path.parent == (Path(folder) / "_续写草稿").resolve()
        assert restored_path.read_text(encoding="utf-8") == "恢复用的草稿正文。"


# ── chapter_status ──


class TestChapterStatus:
    @respx.mock
    async def test_status_flags(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端", 2: "转折"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())

        status = svc.chapter_status(store.load_tree(folder), folder)
        assert status["1"]["woven"] and not status["1"]["stale"]
        assert status["2"]["woven"] and not status["2"]["stale"]

        write_chapter(tmp_project, 2, "转折", "# 转折\n\n改动。")
        status = svc.chapter_status(store.load_tree(folder), folder)
        assert status["2"]["stale"]

    def test_unwoven_chapter(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        status = svc.chapter_status(store.empty_tree(), folder)
        assert status["1"]["woven"] is False


# ── anchors (事件在原文中的锚点) ──


class TestAnchors:
    def test_resolve_anchors_maps_offsets(self):
        text = "林殊夜探军营，发现粮草异动。随后密信被截。"
        events = [
            {"title": "夜探", "summary": "发现异动", "anchor": "林殊夜探军营"},
            {"title": "截信", "summary": "密信被截", "anchor": "密信被截"},
        ]
        resolved = svc._resolve_anchors(events, text)
        assert resolved[0]["anchor_start"] == 0
        assert resolved[0]["anchor_end"] == len("林殊夜探军营")
        # 单调前进：第二个锚点从第一个之后找
        assert resolved[1]["anchor_start"] == text.find("密信被截")

    def test_resolve_anchors_unfound_keeps_text_no_offsets(self):
        resolved = svc._resolve_anchors(
            [{"title": "x", "summary": "", "anchor": "不在原文里"}], "正文")
        assert resolved[0]["anchor_text"] == "不在原文里"
        assert resolved[0]["anchor_start"] is None
        assert resolved[0]["anchor_end"] is None

    def test_resolve_anchors_empty_quote(self):
        resolved = svc._resolve_anchors([{"title": "x", "summary": "", "anchor": ""}], "正文")
        assert resolved[0]["anchor_text"] is None

    @respx.mock
    async def test_weave_stores_anchors(self, tmp_project):
        body = "林殊夜探军营，发现粮草异动。随后密信被截。"
        (tmp_project / "00001_开端.md").write_text(body, encoding="utf-8")
        folder = str(tmp_project)
        quote = "林殊夜探军营"
        payload = json.dumps({
            "summary": "简述",
            "events": [
                {"title": "夜探", "summary": "发现异动", "anchor": quote},
                {"title": "截信", "summary": "密信被截", "anchor": "这句不在原文里"},
            ],
        }, ensure_ascii=False)
        respx.post(LLM_URL).mock(return_value=httpx.Response(200, json=_completion(payload)))

        await svc.weave(folder, "new", _cfg())

        tree = store.load_tree(folder)
        events = store.chapter_events(tree, 1)
        assert events[0]["anchor_text"] == quote
        assert events[0]["anchor_start"] == body.find(quote)
        assert events[0]["anchor_end"] == body.find(quote) + len(quote)
        assert events[1]["anchor_start"] is None

    @respx.mock
    async def test_stale_hash_means_anchors_misaligned_notification(self, tmp_project):
        """原文修改 → hash 失配 → stale（前端据此刻发重构通知）。"""
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        write_chapter(tmp_project, 1, "开端", "# 开端\n\n改得面目全非。")
        status = svc.chapter_status(store.load_tree(folder), folder)
        assert status["1"]["stale"] is True


# ── run records (编织/推演记录 → 恢复) ──


class TestRunRecords:
    @respx.mock
    async def test_weave_writes_record_and_restores(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端", 2: "转折"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())

        records = svc.event_tree_records.list_records(folder, "weave")
        assert len(records) == 1
        content = svc.event_tree_records.read_record(folder, "weave", records[0]["name"])
        payload = svc.event_tree_records.extract_payload(content)
        assert payload["mode"] == "new"
        assert [c["index"] for c in payload["chapters"]] == [1, 2]
        assert all("events" in c for c in payload["chapters"])

        # 清空后从记录恢复：事件回填 + 链重接 + 章节记录还原
        store.save_tree(folder, store.empty_tree())
        result = await svc.restore_record(folder, "weave", records[0]["name"])
        assert sorted(result["restored"]) == [1, 2]
        tree = store.load_tree(folder)
        ev1 = store.chapter_events(tree, 1)
        ev2 = store.chapter_events(tree, 2)
        assert len(ev1) == 2 and len(ev2) == 2
        assert ev2[0]["parent_id"] == ev1[-1]["id"]
        assert tree["chapters"]["1"]["name"] == "00001_开端.md"

    @respx.mock
    async def test_speculate_writes_record_and_restores(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(_events_json(9, 2)))
        )
        tree = store.load_tree(folder)
        tail = [n for n in tree["nodes"] if n["kind"] == "written"][-1]
        await svc.speculate(folder, tail["id"], 2, "new_branch", _cfg())

        records = svc.event_tree_records.list_records(folder, "speculate")
        assert len(records) == 1

        # 删掉当时生成的分支（模拟推演丢失），再从记录恢复
        tree = store.load_tree(folder)
        fictional_ids = [n["id"] for n in tree["nodes"] if n.get("kind") == "fictional"]
        store.remove_nodes(tree, fictional_ids)
        store.save_tree(folder, tree)

        result = await svc.restore_record(folder, "speculate", records[0]["name"])
        assert len(result["restored"]) == 2
        tree = store.load_tree(folder)
        roots = [n for n in tree["nodes"] if n.get("kind") == "fictional"]
        assert roots and roots[0]["branch_label"] == "分支1"

    @respx.mock
    async def test_restore_speculate_restores_draft(self, tmp_project):
        """恢复推演记录：草稿随载荷回填到首个重建节点。"""
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        _mock_two_leg(_events_json(9, 2), "恢复用的草稿正文。")
        tree = store.load_tree(folder)
        tail = [n for n in tree["nodes"] if n["kind"] == "written"][-1]
        await svc.speculate(folder, tail["id"], 2, "new_branch", _cfg(), draft=True)

        records = svc.event_tree_records.list_records(folder, "speculate")
        tree = store.load_tree(folder)
        fictional_ids = [n["id"] for n in tree["nodes"] if n.get("kind") == "fictional"]
        store.remove_nodes(tree, fictional_ids)
        store.save_tree(folder, tree)

        await svc.restore_record(folder, "speculate", records[0]["name"])
        tree = store.load_tree(folder)
        roots = [n for n in tree["nodes"] if n.get("kind") == "fictional"]
        assert roots and roots[0]["draft"] == "恢复用的草稿正文。"

    @respx.mock
    async def test_restore_speculate_missing_origin_raises(self, tmp_project):
        folder = _make_project(tmp_project, {1: "开端"})
        _mock_llm()
        await svc.weave(folder, "new", _cfg())
        respx.post(LLM_URL).mock(
            return_value=httpx.Response(200, json=_completion(_events_json(9, 2)))
        )
        tree = store.load_tree(folder)
        tail = [n for n in tree["nodes"] if n["kind"] == "written"][-1]
        await svc.speculate(folder, tail["id"], 2, "new_branch", _cfg())
        records = svc.event_tree_records.list_records(folder, "speculate")

        store.save_tree(folder, store.empty_tree())  # 起点节点随树清空
        with pytest.raises(ValueError, match="起点节点已不存在"):
            await svc.restore_record(folder, "speculate", records[0]["name"])

    def test_records_in_separate_subfolders(self, tmp_project):
        weave_dir = svc.event_tree_records.records_dir(str(tmp_project), "weave")
        spec_dir = svc.event_tree_records.records_dir(str(tmp_project), "speculate")
        assert weave_dir != spec_dir
        assert "事件编织" in str(weave_dir)
        assert "事件推演" in str(spec_dir)

    def test_read_record_rejects_path_tricks(self, tmp_project):
        with pytest.raises(ValueError):
            svc.event_tree_records.read_record(str(tmp_project), "weave", "../x.md")
        with pytest.raises(ValueError):
            svc.event_tree_records.read_record(str(tmp_project), "weave", "")
        with pytest.raises(FileNotFoundError):
            svc.event_tree_records.read_record(str(tmp_project), "weave", "nope.md")
