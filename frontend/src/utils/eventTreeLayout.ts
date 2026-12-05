/**
 * Event tree layout — computes node positions and edges for the canvas.
 *
 * Model: chapter collection cards flow down column 0 (章节列) and the
 * written main axis down column 1 — chapters and events live in SEPARATE
 * columns, and the axis chain reads as one continuous line (cards never
 * consume axis space). Fictional speculation fans out HORIZONTALLY: every
 * fictional child sits one column right of its parent ON THE PARENT'S ROW,
 * so a speculation chain reads left-to-right and the plane space is used.
 * Sibling branches (same origin, forks) share the column and are pushed to
 * the next free row by the per-column high-water mark. Chains of different
 * siblings thus occupy different rows — no overlap, wide usage of space.
 *
 * Collapsing: hidden chapter events (chapter folded) and node descendants
 * (node folded) are not placed at all — folded chapters keep their card and
 * the axis heals with a synthetic edge across the hidden span.
 */

import type { EventTreeNode } from '@nextframe/shared';

export const NODE_W = 224;
export const NODE_H = 72;
export const GAP_X = 272;
export const GAP_Y = 104;
/** Chapter collection card: lives in column 0 (章节列), beside the axis
 * column, aligned with the chapter's first visible event. */
export const CHAPTER_H = 92;
export const CHAPTER_GAP = 18;

export interface LayoutPoint {
  x: number;
  y: number;
}

export interface LayoutEdge {
  from: string;
  to: string;
  fictional: boolean;
  /** Healing edge across a folded chapter span (prev visible → next visible). */
  synthetic?: boolean;
}

export interface ChapterCardLayout {
  chapterIndex: number;
  x: number;
  y: number;
}

export interface EventTreeLayoutOptions {
  /** Chapters whose events are folded away (cards stay visible). */
  hiddenChapters?: Set<number>;
  /** Nodes whose descendants are folded away (the node stays visible). */
  collapsedNodes?: Set<string>;
}

export interface EventTreeLayout {
  positions: Record<string, LayoutPoint>;
  /** Chapter collection cards, in axis order (章节列, column 0). */
  chapterCards: ChapterCardLayout[];
  edges: LayoutEdge[];
  width: number;
  height: number;
}

function nodeNumber(node: EventTreeNode): number {
  const n = parseInt(String(node.id).replace(/^n/, ''), 10);
  return Number.isFinite(n) ? n : 0;
}

/**
 * Compute a collision-free layout for the event tree.
 */
export function layoutEventTree(
  nodes: EventTreeNode[],
  options: EventTreeLayoutOptions = {},
): EventTreeLayout {
  const positions: Record<string, LayoutPoint> = {};
  const chapterCards: ChapterCardLayout[] = [];
  const edges: LayoutEdge[] = [];

  const hiddenChapters = options.hiddenChapters ?? new Set<number>();
  const collapsedNodes = options.collapsedNodes ?? new Set<string>();

  const byId = new Map(nodes.map((n) => [n.id, n]));
  const childrenOf = new Map<string, EventTreeNode[]>();
  for (const n of nodes) {
    if (n.parent_id && byId.has(n.parent_id)) {
      edges.push({ from: n.parent_id, to: n.id, fictional: n.kind === 'fictional' });
      const siblings = childrenOf.get(n.parent_id) ?? [];
      siblings.push(n);
      childrenOf.set(n.parent_id, siblings);
    }
  }

  // ── visibility: folded chapters take their events (and everything
  // hanging below them) away; folded nodes take their descendants away.
  // Propagation stops at chapter boundaries — a written event of another
  // chapter chains THROUGH a hidden span but is not part of it.
  const hidden = new Set<string>();
  const propagateHide = (id: string) => {
    for (const c of childrenOf.get(id) ?? []) {
      if (hidden.has(c.id)) continue;
      const crossesChapter = c.kind === 'written'
        && c.chapter_index != null
        && !hiddenChapters.has(c.chapter_index);
      if (crossesChapter) continue;
      hidden.add(c.id);
      propagateHide(c.id);
    }
  };
  for (const n of nodes) {
    if (n.kind === 'written' && n.chapter_index != null && hiddenChapters.has(n.chapter_index)) {
      hidden.add(n.id);
      propagateHide(n.id);
    }
  }
  for (const id of collapsedNodes) {
    if (byId.has(id)) propagateHide(id);
  }

  // Column high-water marks: the lowest y already consumed in each column.
  const columnBottom = new Map<number, number>();

  function placeSubtree(node: EventTreeNode, col: number, yRequest: number): void {
    if (hidden.has(node.id)) return;
    const y = Math.max(yRequest, columnBottom.get(col) ?? 0);
    positions[node.id] = { x: col * GAP_X, y };
    columnBottom.set(col, y + NODE_H + GAP_Y);

    for (const child of childrenOf.get(node.id) ?? []) {
      if (hidden.has(child.id)) continue;
      if (child.kind === 'written') {
        // Axis continuation: same column, below the parent.
        placeSubtree(child, col, y + NODE_H + GAP_Y);
      } else {
        // Speculation flows HORIZONTALLY: one column right, same row.
        // Siblings/forks sharing the column get pushed to the next free
        // row by the column high-water mark.
        placeSubtree(child, col + 1, y);
      }
    }
  }

  // Pass 1 — chapter cards flow down column 0 (章节列), the written main
  // axis down column 1: chapters and events live in SEPARATE columns and
  // the axis reads as one continuous line (cards no longer consume axis
  // space). Each card aligns with its chapter's first visible event; a
  // separate cardBottom high-water mark stacks the cards of consecutive
  // folded chapters (whose events cannot advance the axis). A healing edge
  // bridges the gap left by folded events.
  const roots = nodes
    .filter((n) => !n.parent_id && n.kind === 'written')
    .sort((a, b) => nodeNumber(a) - nodeNumber(b));
  let axisY = 0;
  let cardBottom = 0;
  let lastChapter: number | null | undefined = undefined; // undefined = before any node
  let lastPlacedWritten: EventTreeNode | null = null;
  for (const root of roots) {
    let current: EventTreeNode | undefined = root;
    while (current) {
      const ci = current.chapter_index ?? null;
      if (ci !== null && ci !== lastChapter) {
        const cardY = Math.max(axisY, cardBottom);
        chapterCards.push({ chapterIndex: ci, x: 0, y: cardY });
        cardBottom = cardY + CHAPTER_H + CHAPTER_GAP;
        // The chapter's first event aligns with its card: folded
        // predecessors push the card down via cardBottom, so the axis must
        // follow — otherwise events reset to the top above their chapter.
        axisY = Math.max(axisY, cardY);
        lastChapter = ci;
      }
      if (!hidden.has(current.id)) {
        if (lastPlacedWritten && lastPlacedWritten.id !== current.parent_id) {
          edges.push({
            from: lastPlacedWritten.id, to: current.id,
            fictional: false, synthetic: true,
          });
        }
        positions[current.id] = { x: GAP_X, y: axisY };
        columnBottom.set(1, axisY + NODE_H + GAP_Y);
        lastPlacedWritten = current;
        axisY += NODE_H + GAP_Y;
      }
      current = (childrenOf.get(current.id) ?? []).find((c) => c.kind === 'written');
    }
  }

  // Pass 2 — fictional subtrees hang off their (now placed) origin nodes.
  // Parents always have smaller ids than children, so id order places every
  // subtree before anything that would recurse into it again; the
  // already-placed skip guards against double placement.
  const queue = [...nodes]
    .filter((n) => n.kind === 'fictional'
      && !hidden.has(n.id)
      && (!n.parent_id || positions[n.parent_id]))
    .sort((a, b) => nodeNumber(a) - nodeNumber(b));
  for (const root of queue) {
    if (positions[root.id]) continue;
    const originPos = root.parent_id ? positions[root.parent_id] : undefined;
    const col = originPos ? Math.round(originPos.x / GAP_X) + 1 : 1;
    const yRequest = originPos ? originPos.y : (columnBottom.get(1) ?? axisY);
    placeSubtree(root, col, yRequest);
  }

  // Pass 3 — defensive sweep: anything still unplaced (a broken written
  // chain, a hand-edited document) becomes visible below everything else
  // in the axis column.
  for (const n of [...nodes].sort((a, b) => nodeNumber(a) - nodeNumber(b))) {
    if (!hidden.has(n.id) && !positions[n.id]) {
      placeSubtree(n, 1, columnBottom.get(1) ?? axisY);
    }
  }

  let width = 0;
  let height = 0;
  for (const p of Object.values(positions)) {
    width = Math.max(width, p.x + NODE_W);
    height = Math.max(height, p.y + NODE_H);
  }
  for (const card of chapterCards) {
    width = Math.max(width, card.x + NODE_W);
    height = Math.max(height, card.y + CHAPTER_H);
  }
  return {
    positions,
    chapterCards,
    edges,
    width: width + GAP_X / 2,
    height: height + GAP_Y / 2,
  };
}

/**
 * Manual drag overrides on top of the computed layout: each override pins
 * its node to an absolute canvas position and the node's visible
 * descendants follow rigidly — until a descendant carries its own override
 * (overrides are processed ancestor-first: ids of parents are always
 * smaller than those of their children, so id order works).
 */
export function applyDragOverrides(
  layout: EventTreeLayout,
  nodes: EventTreeNode[],
  overrides: Record<string, LayoutPoint>,
): EventTreeLayout {
  const overrideIds = Object.keys(overrides)
    .filter((id) => layout.positions[id] && overrides[id])
    .sort((a, b) => nodeNumber({ id: a } as EventTreeNode) - nodeNumber({ id: b } as EventTreeNode));
  if (overrideIds.length === 0) return layout;

  const positions: Record<string, LayoutPoint> = { ...layout.positions };
  const childrenOf = new Map<string, string[]>();
  for (const n of nodes) {
    if (n.parent_id && positions[n.parent_id]) {
      childrenOf.set(n.parent_id, [...(childrenOf.get(n.parent_id) ?? []), n.id]);
    }
  }

  for (const id of overrideIds) {
    const target = overrides[id];
    const current = positions[id];
    const dx = target.x - current.x;
    const dy = target.y - current.y;
    positions[id] = { x: target.x, y: target.y };
    const shiftDescendants = (pid: string) => {
      for (const cid of childrenOf.get(pid) ?? []) {
        if (!positions[cid] || overrides[cid]) continue; // hidden / own pass
        positions[cid] = { x: positions[cid].x + dx, y: positions[cid].y + dy };
        shiftDescendants(cid);
      }
    };
    shiftDescendants(id);
  }

  let width = 0;
  let height = 0;
  for (const p of Object.values(positions)) {
    width = Math.max(width, p.x + NODE_W);
    height = Math.max(height, p.y + NODE_H);
  }
  for (const card of layout.chapterCards) {
    width = Math.max(width, card.x + NODE_W);
    height = Math.max(height, card.y + CHAPTER_H);
  }
  return { ...layout, positions, width: width + GAP_X / 2, height: height + GAP_Y / 2 };
}
