/**
 * Tests for the event tree layout — the drawing contract:
 *   - the written main axis flows down column 0 as one unbroken line;
 *   - fictional speculation fans out HORIZONTALLY (chain steps share the
 *     parent's row, one column right);
 *   - sibling branches / forks share the column and stack into free rows;
 *   - folded chapters keep their card, hide their events and heal the axis
 *     with a synthetic edge; folded nodes hide their descendants.
 */

import { describe, it, expect } from 'vitest';
import {
  layoutEventTree, applyDragOverrides, NODE_W, NODE_H, GAP_X, GAP_Y, CHAPTER_H, CHAPTER_GAP,
} from './eventTreeLayout';
import type { EventTreeNode } from '@nextframe/shared';

let seq = 0;
function node(
  parent: string | null,
  kind: 'written' | 'fictional',
  chapterIndex?: number,
): EventTreeNode {
  seq += 1;
  return {
    id: `n${seq}`,
    parent_id: parent,
    kind,
    title: `事件${seq}`,
    summary: '',
    ...(chapterIndex != null ? { chapter_index: chapterIndex } : {}),
    created_at: '',
    updated_at: '',
  };
}

function axisChain(chapters: number[]): EventTreeNode[] {
  const nodes: EventTreeNode[] = [];
  let parent: string | null = null;
  for (const ch of chapters) {
    for (let i = 0; i < 2; i++) {
      const n = node(parent, 'written', ch);
      nodes.push(n);
      parent = n.id;
    }
  }
  return nodes;
}

describe('layoutEventTree', () => {
  it('lays the main axis in column 1 (chapter cards own column 0)', () => {
    const nodes = axisChain([1, 2]);
    const { positions } = layoutEventTree(nodes);

    const [w1, w2, w3, w4] = nodes;
    expect(positions[w1.id].x).toBe(GAP_X);
    expect(positions[w2.id].x).toBe(GAP_X);
    expect(positions[w3.id].x).toBe(GAP_X);
    expect(positions[w4.id].x).toBe(GAP_X);
    expect(positions[w2.id].y).toBe(positions[w1.id].y + NODE_H + GAP_Y);
    // 跨章连续：章卡不再占轴空间
    expect(positions[w3.id].y).toBe(positions[w2.id].y + NODE_H + GAP_Y);
    expect(positions[w4.id].y).toBe(positions[w3.id].y + NODE_H + GAP_Y);
  });

  it('emits a chapter card in column 0 beside its first event', () => {
    const nodes = axisChain([1, 2]);
    const { positions, chapterCards } = layoutEventTree(nodes);

    expect(chapterCards.map((c) => c.chapterIndex)).toEqual([1, 2]);
    expect(chapterCards[0].x).toBe(0);
    // 卡与该章第一个事件同行（章节列对齐事件列）
    expect(chapterCards[0].y).toBe(positions[nodes[0].id].y);
    expect(chapterCards[1].y).toBe(positions[nodes[2].id].y);
  });

  it('fans a fictional branch right of its origin at the same row', () => {
    const nodes = axisChain([1]);
    const root = node(nodes[1].id, 'fictional');
    nodes.push(root);
    const { positions } = layoutEventTree(nodes);

    expect(positions[root.id].x).toBe(2 * GAP_X);
    expect(positions[root.id].y).toBe(positions[nodes[1].id].y);
  });

  it('extends a speculation chain HORIZONTALLY along its row', () => {
    const nodes = axisChain([1]);
    const f1 = node(nodes[1].id, 'fictional');
    const f2 = node(f1.id, 'fictional');
    const f3 = node(f2.id, 'fictional');
    nodes.push(f1, f2, f3);
    const { positions } = layoutEventTree(nodes);

    expect(positions[f1.id].x).toBe(2 * GAP_X);
    expect(positions[f2.id].x).toBe(3 * GAP_X);
    expect(positions[f3.id].x).toBe(4 * GAP_X);
    expect(positions[f2.id].y).toBe(positions[f1.id].y);
    expect(positions[f3.id].y).toBe(positions[f1.id].y);
  });

  it('stacks sibling branches into free rows below (no overlap)', () => {
    const nodes = axisChain([1]);
    const b1 = node(nodes[1].id, 'fictional');
    const b1child = node(b1.id, 'fictional');
    const b2 = node(nodes[1].id, 'fictional');
    nodes.push(b1, b1child, b2);
    const { positions } = layoutEventTree(nodes);

    // b1 的链横向占 (col2, col3) 同一行；b2 被高水位推到下一行
    expect(positions[b1.id].x).toBe(2 * GAP_X);
    expect(positions[b1child.id].x).toBe(3 * GAP_X);
    expect(positions[b1child.id].y).toBe(positions[b1.id].y);
    expect(positions[b2.id].x).toBe(2 * GAP_X);
    expect(positions[b2.id].y).toBe(positions[b1.id].y + NODE_H + GAP_Y);
  });

  it('drops a fork to the next row and lets it run right', () => {
    const nodes = axisChain([1]);
    const f1 = node(nodes[1].id, 'fictional');      // 链延续
    const f2 = node(f1.id, 'fictional');
    const fork = node(f1.id, 'fictional');          // 从 f1 再分叉
    const forkChild = node(fork.id, 'fictional');
    nodes.push(f1, f2, fork, forkChild);
    const { positions } = layoutEventTree(nodes);

    // 链在 f1 的行上横向；分叉被推到下一行、自己的链再横向
    expect(positions[f2.id].y).toBe(positions[f1.id].y);
    expect(positions[fork.id].y).toBe(positions[f1.id].y + NODE_H + GAP_Y);
    expect(positions[fork.id].x).toBe(3 * GAP_X);
    expect(positions[forkChild.id].x).toBe(4 * GAP_X);
    expect(positions[forkChild.id].y).toBe(positions[fork.id].y);
  });

  it('keeps branches from different origins sharing a column apart', () => {
    const nodes = axisChain([1, 2]); // w1 w2 | w3 w4
    const longChain = node(nodes[1].id, 'fictional'); // 分支从 w2 横向展开
    const c1 = node(longChain.id, 'fictional');
    const c2 = node(c1.id, 'fictional');
    const shortBranch = node(nodes[3].id, 'fictional'); // 从 w4 再开分支
    nodes.push(longChain, c1, c2, shortBranch);
    const { positions } = layoutEventTree(nodes);

    expect(positions[longChain.id].x).toBe(2 * GAP_X);
    expect(positions[shortBranch.id].x).toBe(2 * GAP_X);
    // 同列不同行：w4 在更低的行，shortBranch 自然错开 longChain 的行
    expect(positions[shortBranch.id].y).toBeGreaterThan(positions[c2.id].y);
  });

  it('emits parent-child edges with the fictional flag', () => {
    const nodes = axisChain([1]);
    const f1 = node(nodes[1].id, 'fictional');
    nodes.push(f1);
    const { edges } = layoutEventTree(nodes);

    const axisEdge = edges.find((e) => e.from === nodes[0].id);
    const branchEdge = edges.find((e) => e.from === nodes[1].id);
    expect(axisEdge).toMatchObject({ to: nodes[1].id, fictional: false });
    expect(branchEdge).toMatchObject({ to: f1.id, fictional: true });
  });

  it('reports bounds covering every node and chapter card', () => {
    const nodes = axisChain([1, 2, 3]); // six axis nodes, three cards
    const { width, height } = layoutEventTree(nodes);
    // 宽度：轴列 + 起点右移后的卡列
    expect(width).toBeGreaterThanOrEqual(GAP_X + NODE_W);
    // 高度：轴连续，只有事件行距（无章头空档）
    expect(height).toBeGreaterThanOrEqual(5 * (NODE_H + GAP_Y) + NODE_H);
  });

  it('places orphaned nodes instead of dropping them', () => {
    const nodes = axisChain([1]);
    const orphan = node('n999', 'written', 2);
    nodes.push(orphan);
    const { positions } = layoutEventTree(nodes);
    expect(positions[orphan.id]).toBeDefined();
    expect(positions[orphan.id].y).toBeGreaterThan(0);
  });

  // ── folding (折叠) ──

  it('folded chapter keeps its card, hides events and heals the axis', () => {
    const nodes = axisChain([1, 2, 3]); // w1 w2 | w3 w4（折叠） | w5 w6
    const [, w2, w3, w4, w5] = nodes;
    const { positions, chapterCards, edges } = layoutEventTree(nodes, {
      hiddenChapters: new Set([2]),
    });

    // 第 2 章事件全部消失，三张卡片都在
    expect(positions[w3.id]).toBeUndefined();
    expect(positions[w4.id]).toBeUndefined();
    expect(positions[w5.id]).toBeDefined();
    expect(chapterCards.map((c) => c.chapterIndex)).toEqual([1, 2, 3]);
    // 折叠章的事件推不动轴 → 第 3 章卡靠 cardBottom 紧跟第 2 章卡
    expect(chapterCards[2].y).toBe(chapterCards[1].y + CHAPTER_H + CHAPTER_GAP);
    // 跨折叠段的愈合边（虚线合成边）：第 1 章尾 → 第 3 章头
    const healed = edges.find((e) => e.synthetic);
    expect(healed).toMatchObject({ from: w2.id, to: w5.id, fictional: false });
    // 折叠章之后，事件与自己的章卡对齐（不重置到顶端）
    expect(positions[w5.id].y).toBe(chapterCards[2].y);
  });

  it('aligns the next chapter events with their card after a fold', () => {
    // 回归：折叠第 1 章后，第 2 章事件曾重置到 y=0 而卡在下方
    const nodes = axisChain([1, 2]);
    const [, , w3] = nodes;
    const { positions, chapterCards } = layoutEventTree(nodes, {
      hiddenChapters: new Set([1]),
    });
    expect(chapterCards[1].y).toBe(CHAPTER_H + CHAPTER_GAP);
    expect(positions[w3.id].y).toBe(chapterCards[1].y); // 事件与章卡同行
  });

  it('stacks cards of consecutive folded chapters without overlap', () => {
    const nodes = axisChain([1, 2, 3]); // 全部折叠：三张卡纵向堆叠
    const [w5] = nodes.slice(4);
    const { positions, chapterCards } = layoutEventTree(nodes, {
      hiddenChapters: new Set([1, 2]),
    });

    // 三张卡依次排；第 3 章的事件与自己的卡对齐（轴随卡下移）
    expect(chapterCards[0].y).toBe(0);
    expect(chapterCards[1].y).toBe(CHAPTER_H + CHAPTER_GAP);
    expect(chapterCards[2].y).toBe(2 * (CHAPTER_H + CHAPTER_GAP));
    expect(positions[w5.id]).toEqual({ x: GAP_X, y: 2 * (CHAPTER_H + CHAPTER_GAP) });
  });

  it('folding the first chapter emits no healing edge (nothing to heal from)', () => {
    const nodes = axisChain([1, 2]);
    const { edges } = layoutEventTree(nodes, { hiddenChapters: new Set([1]) });
    expect(edges.find((e) => e.synthetic)).toBeUndefined();
  });

  it('folded chapter also hides branches hanging off its events', () => {
    const nodes = axisChain([1, 2]);
    const branch = node(nodes[1].id, 'fictional'); // 挂在被折叠的第 1 章事件上
    const branchChild = node(branch.id, 'fictional');
    nodes.push(branch, branchChild);
    const { positions } = layoutEventTree(nodes, { hiddenChapters: new Set([1]) });

    expect(positions[branch.id]).toBeUndefined();
    expect(positions[branchChild.id]).toBeUndefined();
  });

  it('folded node hides its descendants but stays visible', () => {
    const nodes = axisChain([1]);
    const f1 = node(nodes[1].id, 'fictional');
    const f2 = node(f1.id, 'fictional');
    const f3 = node(f2.id, 'fictional');
    nodes.push(f1, f2, f3);
    const { positions } = layoutEventTree(nodes, { collapsedNodes: new Set([f1.id]) });

    expect(positions[f1.id]).toBeDefined();
    expect(positions[f2.id]).toBeUndefined();
    expect(positions[f3.id]).toBeUndefined();
  });

  it('folded chapter keeps branches of other chapters intact', () => {
    const nodes = axisChain([1, 2]);
    const b1 = node(nodes[1].id, 'fictional'); // 第 1 章（被折叠）
    const b2 = node(nodes[3].id, 'fictional'); // 第 2 章（保留）
    nodes.push(b1, b2);
    const { positions } = layoutEventTree(nodes, { hiddenChapters: new Set([1]) });

    expect(positions[b1.id]).toBeUndefined();
    expect(positions[b2.id]).toBeDefined();
    expect(positions[b2.id].x).toBe(2 * GAP_X);
  });
});

describe('applyDragOverrides', () => {
  function branchChain(): { nodes: EventTreeNode[]; w1: EventTreeNode; w2: EventTreeNode; f1: EventTreeNode; f2: EventTreeNode } {
    const nodes = axisChain([1]);
    const [w1, w2] = nodes;
    const f1 = node(w2.id, 'fictional');
    const f2 = node(f1.id, 'fictional');
    nodes.push(f1, f2);
    return { nodes, w1, w2, f1, f2 };
  }

  it('no overrides returns the same layout object', () => {
    const { nodes } = branchChain();
    const layout = layoutEventTree(nodes);
    expect(applyDragOverrides(layout, nodes, {})).toBe(layout);
  });

  it('pins the dragged node and its visible descendants follow rigidly', () => {
    const { nodes, w1, f1, f2 } = branchChain();
    const layout = layoutEventTree(nodes);
    const target = {
      x: layout.positions[f1.id].x + 100,
      y: layout.positions[f1.id].y + 50,
    };

    const dragged = applyDragOverrides(layout, nodes, { [f1.id]: target });

    expect(dragged.positions[f1.id]).toEqual(target);
    // 后代随 delta 平移
    expect(dragged.positions[f2.id].x - layout.positions[f2.id].x).toBe(100);
    expect(dragged.positions[f2.id].y - layout.positions[f2.id].y).toBe(50);
    // 主轴不受影响
    expect(dragged.positions[w1.id]).toEqual(layout.positions[w1.id]);
  });

  it('a descendant override takes over its own subtree', () => {
    const { nodes, f1, f2 } = branchChain();
    const layout = layoutEventTree(nodes);
    const t1 = { x: layout.positions[f1.id].x + 100, y: layout.positions[f1.id].y };
    const t2 = { x: layout.positions[f2.id].x + 10, y: layout.positions[f2.id].y + 200 };

    const dragged = applyDragOverrides(layout, nodes, { [f1.id]: t1, [f2.id]: t2 });

    expect(dragged.positions[f1.id]).toEqual(t1);
    expect(dragged.positions[f2.id]).toEqual(t2); // 绝对值，不吃 f1 的 delta
  });

  it('ignores overrides for unplaced ids and recomputes bounds', () => {
    const { nodes, w1 } = branchChain();
    const layout = layoutEventTree(nodes);
    const nodeCount = Object.keys(layout.positions).length;

    const dragged = applyDragOverrides(layout, nodes, {
      n999: { x: 5, y: 5 },                       // 不存在的 id → 忽略
      [w1.id]: { x: layout.width, y: layout.height }, // 拖到远角 → bounds 扩大
    });

    expect(Object.keys(dragged.positions).length).toBe(nodeCount);
    expect(dragged.positions.n999).toBeUndefined();
    expect(dragged.width).toBeGreaterThan(layout.width);
    expect(dragged.height).toBeGreaterThan(layout.height);
  });
});
