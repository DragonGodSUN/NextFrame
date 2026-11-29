"""事件树 (event tree) store — one JSON document per project.

The tree lives at ``<project>/.nextframe/事件树.json``. The ``.nextframe``
directory is app-owned per-project data (same home as 设定.md), so chapter
scans never see it. The document holds every node with a single parent
pointer; the written main axis is the chain that threads all ``written``
nodes, and fictional branches hang off any node.

Missing or corrupted files degrade to an empty tree with a warning — the
panel then simply offers to weave from scratch (settings_service style).
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

TREE_DIR = ".nextframe"
TREE_FILENAME = "事件树.json"
TREE_VERSION = 1

# LLM-ish caps that keep a hand-edited document from ballooning.
MAX_TITLE = 60
MAX_SUMMARY = 400
MAX_BRANCH_LABEL = 24
# The node stores only a short preview of a speculation draft — the full
# prose lives in the project's draft box (`_续写草稿/`), linked via
# ``draft_file``.
DRAFT_EXCERPT_MAX = 400

# Fixed palette keys a fictional node's ``color`` may hold (the panel maps
# them to theme-aware hexes; the backend only whitelists the keys).
NODE_COLORS = ("rose", "peach", "yellow", "green", "teal", "blue", "mauve", "pink")


def tree_file(folder_path: str) -> Path:
    """Absolute path of the event tree document for a project folder."""
    return Path(folder_path).resolve() / TREE_DIR / TREE_FILENAME


def empty_tree() -> dict:
    """Fresh document: no nodes, no chapter registry."""
    return {"version": TREE_VERSION, "counter": 0, "chapters": {}, "nodes": []}


def load_tree(folder_path: str) -> dict:
    """Load the tree, degrading to an empty one on absence or corruption."""
    path = tree_file(folder_path)
    if not path.is_file():
        return empty_tree()
    try:
        tree = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Event tree unreadable, starting fresh: %s (%s)", path, e)
        return empty_tree()
    if not isinstance(tree, dict) or not isinstance(tree.get("nodes"), list):
        logger.warning("Event tree has unexpected shape, starting fresh: %s", path)
        return empty_tree()
    tree.setdefault("version", TREE_VERSION)
    tree.setdefault("counter", 0)
    tree.setdefault("chapters", {})
    return tree


def save_tree(folder_path: str, tree: dict) -> None:
    """Persist the tree atomically (temp file + os.replace)."""
    path = tree_file(folder_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(tree, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(tmp, path)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _next_counter(tree: dict) -> int:
    tree["counter"] = int(tree.get("counter", 0)) + 1
    return tree["counter"]


def add_node(
    tree: dict,
    *,
    kind: str,
    title: str,
    summary: str,
    parent_id: str | None,
    chapter_index: int | None = None,
    branch_label: str | None = None,
    origin_chapter_index: int | None = None,
    anchor_text: str | None = None,
    anchor_start: int | None = None,
    anchor_end: int | None = None,
) -> dict:
    """Append one node with a fresh id and return it.

    Anchors (verbatim quote + char offsets into the chapter text) are
    written-node only — they pin the event to its place in the source.
    """
    node = {
        "id": f"n{_next_counter(tree)}",
        "parent_id": parent_id,
        "kind": kind,
        "title": (title or "").strip()[:MAX_TITLE],
        "summary": (summary or "").strip()[:MAX_SUMMARY],
        "branch_label": branch_label,
        "origin_chapter_index": origin_chapter_index,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    if chapter_index is not None:
        node["chapter_index"] = chapter_index
    if kind == "written" and anchor_text:
        node["anchor_text"] = anchor_text[:120]
        # Offsets stay null when the quote wasn't found in the text — the
        # field is always present so consumers don't special-case keys.
        node["anchor_start"] = anchor_start
        node["anchor_end"] = anchor_end
    tree["nodes"].append(node)
    return node


def get_node(tree: dict, node_id: str) -> dict | None:
    return next((n for n in tree["nodes"] if n.get("id") == node_id), None)


def add_fictional_node(
    tree: dict, parent_id: str, title: str, summary: str
) -> dict:
    """Hand-add one fictional event under ``parent_id``.

    A written parent starts a NEW branch: the node becomes a branch root
    with the next sequential label and records the origin chapter so
    rebuilds re-attach it. A fictional parent simply extends that chain
    (same semantics as speculate's ``append``)."""
    parent = get_node(tree, parent_id)
    if parent is None:
        raise ValueError(f"父节点不存在：{parent_id}")
    title = (title or "").strip()
    if not title:
        raise ValueError("事件标题不能为空")
    if parent.get("kind") == "written":
        return add_node(
            tree,
            kind="fictional",
            title=title,
            summary=summary,
            parent_id=parent_id,
            branch_label=next_branch_label(tree, parent_id),
            origin_chapter_index=parent.get("chapter_index"),
        )
    return add_node(tree, kind="fictional", title=title, summary=summary, parent_id=parent_id)


def update_node_fields(
    tree: dict,
    node_id: str,
    *,
    title: str | None = None,
    summary: str | None = None,
    branch_label: str | None = None,
    color: str | None = None,
) -> dict | None:
    """Partial hand-edit of one node: omitted fields (``None``) stay
    unchanged; ``""`` clears branch_label/color. ``branch_label`` and
    ``color`` are fictional-only — applying them to a written node raises."""
    node = get_node(tree, node_id)
    if node is None:
        return None
    if title is not None:
        node["title"] = (title or "").strip()[:MAX_TITLE]
    if summary is not None:
        node["summary"] = (summary or "").strip()[:MAX_SUMMARY]
    if branch_label is not None:
        if node.get("kind") != "fictional":
            raise ValueError("分支标签仅用于虚构节点")
        cleaned = branch_label.strip()[:MAX_BRANCH_LABEL]
        node["branch_label"] = cleaned or None
    if color is not None:
        if node.get("kind") != "fictional":
            raise ValueError("颜色仅用于虚构节点")
        if color == "":
            node.pop("color", None)
        elif color in NODE_COLORS:
            node["color"] = color
        else:
            raise ValueError(f"未知颜色：{color}")
    node["updated_at"] = now_iso()
    return node


def descendant_ids(tree: dict, node_id: str) -> list[str]:
    """The node itself plus everything hanging below it (single-parent walk)."""
    ids = [node_id]
    by_parent: dict[str, list[str]] = {}
    for n in tree["nodes"]:
        pid = n.get("parent_id")
        if pid is not None:
            by_parent.setdefault(pid, []).append(n["id"])
    frontier = [node_id]
    while frontier:
        current = frontier.pop()
        for child in by_parent.get(current, []):
            ids.append(child)
            frontier.append(child)
    return ids


def remove_nodes(tree: dict, node_ids: list[str]) -> list[str]:
    """Drop the given nodes from the document; returns the ids actually removed."""
    existing = {n.get("id") for n in tree["nodes"]}
    doomed = [nid for nid in node_ids if nid in existing]
    tree["nodes"] = [n for n in tree["nodes"] if n.get("id") not in set(doomed)]
    return doomed


def next_branch_label(tree: dict, parent_id: str | None) -> str:
    """Sequential label for a new branch root under one origin (分支①②…)."""
    siblings = [
        n
        for n in tree["nodes"]
        if n.get("parent_id") == parent_id and n.get("kind") == "fictional"
    ]
    return f"分支{len(siblings) + 1}"


def update_chapter_summary(tree: dict, chapter_index: int, summary: str) -> bool:
    """Edit the chapter-level digest of a woven chapter; False when the
    chapter has never been woven (nothing to attach the summary to)."""
    rec = tree.get("chapters", {}).get(str(chapter_index))
    if rec is None:
        return False
    rec["summary"] = (summary or "").strip()[:200]
    return True


def main_axis_tail(tree: dict) -> dict | None:
    """Last written node on the main axis (disk order is implicit in ids:
    chapters are woven in order, so the highest-written-chain node wins)."""
    written = [n for n in tree["nodes"] if n.get("kind") == "written"]
    if not written:
        return None
    by_id = {n["id"]: n for n in written}
    # The tail is the written node no other written node descends from.
    parents = {n.get("parent_id") for n in written}
    tails = [n for n in written if n["id"] not in parents]
    # Exactly one tail exists in a healthy axis; fall back to insertion order.
    return tails[-1] if tails else written[-1]


def chapter_events(tree: dict, chapter_index: int) -> list[dict]:
    """Written events of one chapter, in chain order (id order == chain order
    because weaving appends per chapter in sequence)."""
    return [
        n
        for n in tree["nodes"]
        if n.get("kind") == "written" and n.get("chapter_index") == chapter_index
    ]
