"""Tests for the event tree store (JSON document handling)."""

import pytest

from services import event_tree_store as store


class TestLoadAndSave:
    def test_missing_file_degrades_to_empty(self, tmp_project):
        tree = store.load_tree(str(tmp_project))
        assert tree["version"] == store.TREE_VERSION
        assert tree["nodes"] == []
        assert tree["chapters"] == {}
        assert tree["counter"] == 0

    def test_round_trip(self, tmp_project):
        store.save_tree(str(tmp_project), store.empty_tree())
        tree = store.load_tree(str(tmp_project))
        assert tree["version"] == store.TREE_VERSION

    def test_corrupt_json_degrades_to_empty(self, tmp_project):
        f = store.tree_file(str(tmp_project))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{not json", encoding="utf-8")
        tree = store.load_tree(str(tmp_project))
        assert tree["nodes"] == []

    def test_wrong_shape_degrades_to_empty(self, tmp_project):
        f = store.tree_file(str(tmp_project))
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('{"version": 1, "counter": 0}', encoding="utf-8")  # no nodes list
        tree = store.load_tree(str(tmp_project))
        assert tree["nodes"] == []

    def test_save_is_atomic_and_creates_dir(self, tmp_project):
        # .nextframe does not exist yet — save_tree must create it.
        store.save_tree(str(tmp_project), store.empty_tree())
        assert store.tree_file(str(tmp_project)).is_file()
        assert not list(store.tree_file(str(tmp_project)).parent.glob("*.tmp"))


class TestNodes:
    def _tree_with_axis(self) -> dict:
        tree = store.empty_tree()
        e1 = store.add_node(tree, kind="written", title="开端", summary="启程", parent_id=None, chapter_index=1)
        e2 = store.add_node(tree, kind="written", title="冲突", summary="遇袭", parent_id=e1["id"], chapter_index=1)
        return tree, e1, e2

    def test_add_node_assigns_ids_and_counter(self):
        tree, e1, e2 = self._tree_with_axis()
        assert e1["id"] == "n1" and e2["id"] == "n2"
        assert tree["counter"] == 2
        assert e1["chapter_index"] == 1
        assert "chapter_index" not in store.add_node(store.empty_tree(), kind="fictional", title="t", summary="s", parent_id="n1")

    def test_add_node_truncates_overlong_text(self):
        tree = store.empty_tree()
        node = store.add_node(tree, kind="written", title="字" * 100, summary="字" * 1000, parent_id=None, chapter_index=1)
        assert len(node["title"]) == store.MAX_TITLE
        assert len(node["summary"]) == store.MAX_SUMMARY

    def test_update_node_fields_text(self):
        tree, e1, _ = self._tree_with_axis()
        updated = store.update_node_fields(tree, e1["id"], title="新标题", summary="新摘要")
        assert updated["title"] == "新标题"
        assert updated["summary"] == "新摘要"
        assert updated["updated_at"] >= e1["created_at"]
        assert store.update_node_fields(tree, "n999", title="x", summary="y") is None

    def test_update_node_fields_partial_keeps_omitted(self):
        tree, e1, _ = self._tree_with_axis()
        updated = store.update_node_fields(tree, e1["id"], title="只改标题")
        assert updated["title"] == "只改标题"
        assert updated["summary"] == "启程"  # 未提供 → 原样保留

    def test_add_fictional_node_under_written_starts_branch(self):
        tree, e1, _ = self._tree_with_axis()
        node = store.add_fictional_node(tree, e1["id"], "手写事件", "手写摘要")
        assert node["kind"] == "fictional"
        assert node["branch_label"] == "分支1"
        assert node["origin_chapter_index"] == e1["chapter_index"]
        store.add_fictional_node(tree, e1["id"], "第二条", "")
        assert store.next_branch_label(tree, e1["id"]) == "分支3"

    def test_add_fictional_node_under_fictional_extends_chain(self):
        tree, e1, _ = self._tree_with_axis()
        f1 = store.add_fictional_node(tree, e1["id"], "分支根", "")
        child = store.add_fictional_node(tree, f1["id"], "续写", "续")
        assert child["parent_id"] == f1["id"]
        assert child["branch_label"] is None
        assert child["origin_chapter_index"] is None  # 链上节点跟随分支根，不自带

    def test_add_fictional_node_rejects_missing_parent_and_empty_title(self):
        tree, _, _ = self._tree_with_axis()
        with pytest.raises(ValueError):
            store.add_fictional_node(tree, "n999", "x", "")
        with pytest.raises(ValueError):
            store.add_fictional_node(tree, "n1", "   ", "")

    def test_update_node_fields_branch_label(self):
        tree, _, _ = self._tree_with_axis()
        f1 = store.add_node(tree, kind="fictional", title="F", summary="", parent_id="n1", branch_label="分支1")
        updated = store.update_node_fields(tree, f1["id"], branch_label="黑化线")
        assert updated["branch_label"] == "黑化线"
        updated = store.update_node_fields(tree, f1["id"], branch_label="  ")  # 空串清空
        assert updated["branch_label"] is None
        long = store.update_node_fields(tree, f1["id"], branch_label="字" * 40)
        assert len(long["branch_label"]) == store.MAX_BRANCH_LABEL

    def test_update_node_fields_color(self):
        tree, _, _ = self._tree_with_axis()
        f1 = store.add_node(tree, kind="fictional", title="F", summary="", parent_id="n1")
        updated = store.update_node_fields(tree, f1["id"], color="rose")
        assert updated["color"] == "rose"
        updated = store.update_node_fields(tree, f1["id"], color="")  # 清空
        assert "color" not in updated
        with pytest.raises(ValueError):
            store.update_node_fields(tree, f1["id"], color="chartreuse")

    def test_update_node_fields_branch_only_fields_refused_on_written(self):
        tree, e1, _ = self._tree_with_axis()
        with pytest.raises(ValueError):
            store.update_node_fields(tree, e1["id"], branch_label="x")
        with pytest.raises(ValueError):
            store.update_node_fields(tree, e1["id"], color="rose")

    def test_descendant_ids_walks_all_branches(self):
        tree, e1, _ = self._tree_with_axis()
        f1 = store.add_node(tree, kind="fictional", title="F1", summary="", parent_id=e1["id"], branch_label="分支1")
        f2 = store.add_node(tree, kind="fictional", title="F2", summary="", parent_id=f1["id"])
        f3 = store.add_node(tree, kind="fictional", title="F3", summary="", parent_id=f1["id"])
        ids = store.descendant_ids(tree, f1["id"])
        assert set(ids) == {f1["id"], f2["id"], f3["id"]}

    def test_remove_nodes_only_reports_existing(self):
        tree, e1, e2 = self._tree_with_axis()
        removed = store.remove_nodes(tree, [e1["id"], "n999"])
        assert removed == [e1["id"]]
        assert [n["id"] for n in tree["nodes"]] == [e2["id"]]

    def test_next_branch_label_counts_siblings_only(self):
        tree, e1, e2 = self._tree_with_axis()
        assert store.next_branch_label(tree, e1["id"]) == "分支1"
        store.add_node(tree, kind="fictional", title="F1", summary="", parent_id=e1["id"], branch_label="分支1")
        store.add_node(tree, kind="fictional", title="F2", summary="", parent_id=e2["id"], branch_label="分支1")
        assert store.next_branch_label(tree, e1["id"]) == "分支2"

    def test_update_chapter_summary(self):
        tree = store.empty_tree()
        tree["chapters"]["1"] = {"hash": "h", "name": "00001_开端.md"}
        assert store.update_chapter_summary(tree, 1, "新简述") is True
        assert tree["chapters"]["1"]["summary"] == "新简述"
        assert store.update_chapter_summary(tree, 9, "不存在") is False

    def test_main_axis_tail(self):
        tree, e1, e2 = self._tree_with_axis()
        store.add_node(tree, kind="fictional", title="F", summary="", parent_id=e2["id"])
        assert store.main_axis_tail(tree)["id"] == e2["id"]

    def test_chapter_events_in_chain_order(self):
        tree = store.empty_tree()
        e1 = store.add_node(tree, kind="written", title="a", summary="", parent_id=None, chapter_index=2)
        e2 = store.add_node(tree, kind="written", title="b", summary="", parent_id=e1["id"], chapter_index=2)
        store.add_node(tree, kind="written", title="c", summary="", parent_id=e2["id"], chapter_index=1)
        events = store.chapter_events(tree, 2)
        assert [n["id"] for n in events] == [e1["id"], e2["id"]]
