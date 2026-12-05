/**
 * Tests for the 🌳 事件树 panel.
 *
 * Contract points: the panel loads per open; the weave button posts the
 * incremental "new" mode; node edits PATCH only text; speculation posts
 * origin + count + attach mode; only fictional nodes offer deletion;
 * stale chapters surface a rebuild affordance.
 */

import { describe, it, expect, beforeEach, vi } from 'vitest';
import { useEffect } from 'react';
import { render, fireEvent, waitFor, act, screen } from '@testing-library/react';

import '../i18n';
import { EventTreePanel } from './EventTreePanel';
import { AppProvider, useDispatch } from '../context/AppContext';
import type { EventTreeFrame } from '../api/eventTree';
import type { EventTreeResponse } from '@nextframe/shared';

const FOLDER = '/proj';

function written(
  id: string,
  parentId: string | null,
  chapter: number,
  title: string,
  anchor?: { text: string; start: number; end: number },
) {
  return {
    id, parent_id: parentId, kind: 'written' as const, title,
    summary: `${title}的摘要`, chapter_index: chapter,
    ...(anchor ? { anchor_text: anchor.text, anchor_start: anchor.start, anchor_end: anchor.end } : {}),
    created_at: '2026-01-01T00:00:00', updated_at: '2026-01-01T00:00:00',
  };
}
function fictional(id: string, parentId: string, title: string, label?: string) {
  return {
    id, parent_id: parentId, kind: 'fictional' as const, title,
    summary: `${title}的摘要`, branch_label: label ?? null,
    origin_chapter_index: 1,
    created_at: '2026-01-01T00:00:00', updated_at: '2026-01-01T00:00:00',
  };
}

const TREE: {
  version: number;
  counter: number;
  chapters: Record<string, { hash: string; name: string; summary?: string }>;
  nodes: Array<ReturnType<typeof written> | ReturnType<typeof fictional>>;
} = {
  version: 1,
  counter: 4,
  chapters: { 1: { hash: 'h1', name: '00001_开端.md', summary: '旧简述' } },
  nodes: [
    written('n1', null, 1, '事件甲', { text: '锚点原句', start: 3, end: 7 }),
    written('n2', 'n1', 1, '事件乙'),
    fictional('n3', 'n2', '推演一', '分支1'),
    fictional('n4', 'n3', '推演二'),
  ],
};

function treeResponse(
  overrides: Partial<typeof TREE> = {},
  chapterStatus: Record<string, unknown> = { 1: { name: '00001_开端.md', woven: true, stale: false } },
): EventTreeResponse {
  return {
    status: 'ok',
    folder_path: FOLDER,
    tree: { ...TREE, ...overrides },
    chapter_status: chapterStatus,
  } as unknown as EventTreeResponse;
}

/** Fake SSE Response: body.getReader() yields one chunk per frame. */
function sseResponse(frames: EventTreeFrame[]): unknown {
  const chunks = frames.map((f) => `data: ${JSON.stringify(f)}\n\n`);
  let i = 0;
  return {
    ok: true,
    body: {
      getReader: () => ({
        read: async () =>
          i < chunks.length
            ? { done: false, value: new TextEncoder().encode(chunks[i++]) }
            : { done: true, value: undefined },
      }),
    },
  } as unknown as Response;
}

const WEAVE_FRAMES: EventTreeFrame[] = [
  { type: 'chapter_start', chapter_index: 1, name: '00001_开端.md', position: 1, total: 1 },
  { type: 'token', chapter_index: 1, text: '[{"title": ' },
  { type: 'token', chapter_index: 1, text: '"事件甲"}]' },
  { type: 'chapter_done', chapter_index: 1, events: 1, tokens: 10 },
  { type: 'done', woven: [1], stale: [], tokens_used: 10, tree: TREE },
];

const SPEC_FRAMES: EventTreeFrame[] = [
  { type: 'token', text: '[{"title": "推演甲"}]' },
  { type: 'done', created_ids: ['n9'], tokens_used: 10, tree: TREE },
];

const SPEC_DRAFT_FRAMES: EventTreeFrame[] = [
  { type: 'token', text: '[{"title": "推演甲"}]' },
  { type: 'draft_token', text: '夜色渐深，' },
  { type: 'draft_token', text: '主角出发了。' },
  { type: 'done', created_ids: ['n9'], tokens_used: 10, tree: TREE },
];

const CREATED_NODE = {
  ...fictional('n9', 'n2', '手动事件'),
};

function mockFetch(
  treeResp: EventTreeResponse = treeResponse(),
  streams: { weave?: EventTreeFrame[]; speculate?: EventTreeFrame[] } = {},
) {
  const calls: Array<{ url: string; method: string; body: any }> = [];
  (globalThis as any).fetch = vi.fn(async (url: unknown, init?: RequestInit) => {
    const href = String(url);
    const method = (init?.method ?? 'GET').toUpperCase();
    let body: any = undefined;
    if (typeof init?.body === 'string') {
      try { body = JSON.parse(init.body); } catch { body = init.body; }
    }
    calls.push({ url: href, method, body });

    if (href.includes('/api/event-tree/weave/stream')) {
      return sseResponse(streams.weave ?? WEAVE_FRAMES) as Response;
    }
    if (href.includes('/api/event-tree/speculate/stream')) {
      return sseResponse(streams.speculate ?? SPEC_FRAMES) as Response;
    }

    let payload: unknown = {};
    if (href.includes('/api/event-tree/records/restore')) {
      payload = {
        status: 'ok', tree: treeResp.tree, kind: body?.kind ?? 'weave',
        restored: [1], summary: '已恢复 1 章的事件拆解',
      };
    } else if (href.includes('/api/drafts/read')) {
      payload = { status: 'ok', content: '草稿箱里的完整正文。', char_count: 10 };
    } else if (href.includes('/api/event-tree/records')) {
      payload = {
        status: 'ok',
        records: [{
          name: '20260101_120000.md', modified: '2026-01-01T12:00:00',
          size: 10, preview: '模式: new',
        }],
      };
    } else if (href.includes('/api/event-tree/weave')) {
      payload = { status: 'ok', tree: treeResp.tree, woven: [1], stale: [], tokens_used: 10 };
    } else if (href.includes('/api/event-tree/speculate')) {
      payload = { status: 'ok', tree: treeResp.tree, created_ids: ['n9'], tokens_used: 10 };
    } else if (href.includes('/api/event-tree/chapter') && method === 'PATCH') {
      payload = { status: 'ok', tree: treeResp.tree };
    } else if (href.includes('/api/event-tree/node') && method === 'POST') {
      payload = { status: 'ok', tree: treeResp.tree, node: CREATED_NODE };
    } else if (href.includes('/api/event-tree/node') && method === 'PATCH') {
      payload = { status: 'ok', tree: treeResp.tree };
    } else if (href.includes('/api/event-tree/node') && method === 'DELETE') {
      payload = { status: 'ok', tree: treeResp.tree, removed_ids: ['n3'] };
    } else if (href.includes('/api/event-tree')) {
      payload = treeResp;
    }
    return { ok: true, json: async () => payload } as unknown as Response;
  });
  return calls;
}

/** Patch folderPath into app settings after mount (AppProvider idiom). */
function FolderSetter() {
  const dispatch = useDispatch();
  useEffect(() => {
    dispatch({
      type: 'SETTINGS_UPDATE',
      payload: { folderPath: FOLDER, backendUrl: 'http://test' },
    });
  }, []);
  return null;
}

async function renderPanel(props: {
  open?: boolean;
  onClose?: () => void;
  onOpenFile?: (file: unknown) => void;
} = {}) {
  const onClose = vi.fn();
  let utils!: ReturnType<typeof render>;
  await act(async () => {
    utils = render(
      <AppProvider>
        <FolderSetter />
        <EventTreePanel
          open={props.open ?? true}
          onClose={onClose}
          onOpenFile={props.onOpenFile}
        />
      </AppProvider>,
    );
  });
  return { ...utils, onClose };
}

beforeEach(() => {
  (globalThis as any).fetch = vi.fn();
  localStorage.clear();
});

describe('EventTreePanel', () => {
  it('renders through a portal and loads the tree per open', async () => {
    const calls = mockFetch();
    const { container } = await renderPanel();

    expect(container.querySelector('.nf-et')).toBeNull();
    await waitFor(() => expect(document.body.querySelector('.nf-et')).not.toBeNull());
    await waitFor(() => {
      const get = calls.find((c) => c.url.includes('/api/event-tree') && c.method === 'GET');
      expect(get).toBeTruthy();
      expect(get!.url).toContain('folder_path=');
    });
    expect(await screen.findByText('事件甲')).not.toBeNull();
  });

  it('empty tree shows the empty state and weave posts mode "new"', async () => {
    const calls = mockFetch(treeResponse({ nodes: [], counter: 0, chapters: {} }));
    await renderPanel();

    const weaveBtns = await screen.findAllByText('编织新章节');
    await act(async () => { fireEvent.click(weaveBtns[0]); });

    await waitFor(() => {
      const weave = calls.find((c) => c.url.includes('/event-tree/weave/stream'));
      expect(weave).toBeTruthy();
      expect(weave!.body).toMatchObject({ folder_path: FOLDER, mode: 'new' });
    });
  });

  it('monitor console auto-opens and streams raw LLM output during weave', async () => {
    mockFetch();
    await renderPanel();

    const weaveBtns = await screen.findAllByText('编织新章节');
    await act(async () => { fireEvent.click(weaveBtns[0]); });

    // 监控台随操作自动打开，帧逐条落进控制台
    expect(await screen.findByText('▶ 开始编织事件线…')).not.toBeNull();
    expect(await screen.findByText('▶ 第 1 章 · 00001_开端.md（1/1）')).not.toBeNull();
    // 两个 token 帧合并为一条原始输出
    expect(await screen.findByText('[{"title": "事件甲"}]')).not.toBeNull();
    expect(await screen.findByText('✓ 第 1 章 → 1 个事件（10 tokens）')).not.toBeNull();
    expect(await screen.findByText('✅ 编织完成：1 章（0 章待重构）')).not.toBeNull();

    // 🖥 可手动收起
    fireEvent.click(screen.getByTitle('监控台'));
    expect(screen.queryByText('✅ 编织完成：1 章（0 章待重构）')).toBeNull();
  });

  it('clicking a node opens the drawer and saving PATCHes only text', async () => {
    const calls = mockFetch();
    await renderPanel();

    fireEvent.click(await screen.findByText('事件乙'));

    const input = await screen.findByDisplayValue('事件乙');
    fireEvent.change(input, { target: { value: '改过的标题' } });
    const save = screen.getByText('保存');
    await act(async () => { fireEvent.click(save); });

    await waitFor(() => {
      const patch = calls.find((c) => c.url.includes('/api/event-tree/node') && c.method === 'PATCH');
      expect(patch).toBeTruthy();
      expect(patch!.body).toEqual({
        folder_path: FOLDER, node_id: 'n2', title: '改过的标题', summary: '事件乙的摘要',
      });
    });
  });

  it('speculates a new branch from the selected node with the chosen count', async () => {
    const calls = mockFetch();
    await renderPanel();

    fireEvent.click(await screen.findByText('事件甲'));
    await screen.findByText('🔮 从此节点推演新分支');

    const slider = screen.getByRole('slider') as HTMLInputElement;
    fireEvent.change(slider, { target: { value: '3' } });

    await act(async () => { fireEvent.click(screen.getByText('🔮 从此节点推演新分支')); });

    await waitFor(() => {
      const spec = calls.find((c) => c.url.includes('/event-tree/speculate/stream'));
      expect(spec).toBeTruthy();
      expect(spec!.body).toMatchObject({
        folder_path: FOLDER, origin_node_id: 'n1', count: 3, attach: 'new_branch',
      });
    });
  });

  it('offers extend only on fictional branch tails', async () => {
    mockFetch();
    await renderPanel();

    // Written node → no extend, no delete.
    fireEvent.click(await screen.findByText('事件甲'));
    await screen.findByText('🔮 从此节点推演新分支');
    expect(screen.queryByText('⏭ 延长该分支')).toBeNull();
    expect(screen.queryByText(/删除/)).toBeNull();

    // Fictional tail (n4) → extend + delete.
    fireEvent.click(screen.getByText('推演二'));
    expect(await screen.findByText('⏭ 延长该分支')).not.toBeNull();
    expect(screen.getByText(/🗑 删除/)).not.toBeNull();
  });

  it('deletes a fictional node with a two-step confirm', async () => {
    const calls = mockFetch();
    await renderPanel();

    fireEvent.click(await screen.findByText('推演二'));
    const del = await screen.findByText(/🗑 删除/);
    await act(async () => { fireEvent.click(del); });
    const armed = screen.getByText('确认删除 1 个节点？');
    await act(async () => { fireEvent.click(armed); });

    await waitFor(() => {
      const delCall = calls.find((c) => c.url.includes('/api/event-tree/node') && c.method === 'DELETE');
      expect(delCall).toBeTruthy();
      expect(delCall!.url).toContain('node_ids=n4');
    });
  });

  it('multi-selects with ctrl+click and batch-deletes fictional nodes', async () => {
    const calls = mockFetch();
    await renderPanel();

    fireEvent.click(await screen.findByText('推演一'), { ctrlKey: true });
    fireEvent.click(screen.getByText('推演二'), { ctrlKey: true });

    // 批量抽屉 + 二次确认
    expect(await screen.findByText(/已选 2 个节点/)).not.toBeNull();
    await act(async () => { fireEvent.click(screen.getByText(/删除选中/)); });
    await act(async () => { fireEvent.click(screen.getByText('确认删除 2 个节点？')); });

    await waitFor(() => {
      const delCall = calls.find((c) => c.url.includes('/api/event-tree/node') && c.method === 'DELETE');
      expect(delCall).toBeTruthy();
      expect(delCall!.url).toContain('node_ids=n3');
      expect(delCall!.url).toContain('node_ids=n4');
    });
  });

  it('labels branch-root delete as deleting the whole line', async () => {
    mockFetch();
    await renderPanel();

    // 分支根 → 整条分支
    fireEvent.click(await screen.findByText('推演一'));
    expect(await screen.findByText(/删除整条分支/)).not.toBeNull();
    // 分支中段节点 → 含下游
    fireEvent.click(screen.getByText('推演二'));
    expect(await screen.findByText(/删除（含下游 1 个节点）/)).not.toBeNull();
  });

  it('shows the event anchor in the node drawer', async () => {
    mockFetch();
    await renderPanel();

    fireEvent.click(await screen.findByText('事件甲'));
    expect(await screen.findByText('锚点原句')).not.toBeNull();
    expect(screen.getByText(/第 3–7 字/)).not.toBeNull();
  });

  it('shows a stale-chapter banner with one-click rebuild', async () => {
    const calls = mockFetch(
      treeResponse({}, { 1: { name: '00001_开端.md', woven: true, stale: true } }),
    );
    await renderPanel();

    expect(await screen.findByText(/锚点未对齐/)).not.toBeNull();
    await act(async () => { fireEvent.click(screen.getByText(/重构本章 1/)); });
    await waitFor(() => {
      const weave = calls.find((c) => c.url.includes('/event-tree/weave/stream'));
      expect(weave).toBeTruthy();
      expect(weave!.body).toMatchObject({ mode: 'chapter', chapter_index: 1 });
    });
  });

  it('records pane lists run records and restores them', async () => {
    const calls = mockFetch();
    await renderPanel();

    fireEvent.click(await screen.findByTitle('运行记录'));
    expect(await screen.findByText(/20260101_120000/)).not.toBeNull();

    await act(async () => { fireEvent.click(screen.getByText('恢复')); });
    await waitFor(() => {
      const restore = calls.find((c) => c.url.includes('/records/restore'));
      expect(restore).toBeTruthy();
      expect(restore!.body).toMatchObject({
        folder_path: FOLDER, kind: 'weave', name: '20260101_120000.md',
      });
    });
  });

  it('surfaces stale chapters with a per-chapter rebuild button', async () => {
    const calls = mockFetch(
      treeResponse({}, { 1: { name: '00001_开端.md', woven: true, stale: true } }),
    );

    await renderPanel();
    const staleBadge = await screen.findByText(/章节已修改/);
    expect(staleBadge).not.toBeNull();

    await act(async () => { fireEvent.click(screen.getByTitle('重构本章')); });
    await waitFor(() => {
      const weave = calls.find((c) => c.url.includes('/event-tree/weave/stream'));
      expect(weave).toBeTruthy();
      expect(weave!.body).toMatchObject({ mode: 'chapter', chapter_index: 1 });
    });
  });

  it('chapter collection card opens the chapter drawer and PATCHes the digest', async () => {
    const calls = mockFetch();
    await renderPanel();

    // 章节卡：第N章标题 + 章节级简述 + 事件数
    expect(await screen.findByText(/第 1 章/)).not.toBeNull();
    expect(await screen.findByText('旧简述')).not.toBeNull();
    expect(screen.getByText('2 个事件')).not.toBeNull();

    fireEvent.click(screen.getByText('旧简述'));
    const textarea = await screen.findByDisplayValue('旧简述');
    fireEvent.change(textarea, { target: { value: '新简述' } });
    await act(async () => { fireEvent.click(screen.getByText('保存')); });

    await waitFor(() => {
      const patch = calls.find((c) => c.url.includes('/api/event-tree/chapter') && c.method === 'PATCH');
      expect(patch).toBeTruthy();
      expect(patch!.body).toEqual({ folder_path: FOLDER, chapter_index: 1, summary: '新简述' });
    });
  });

  it('folds a chapter to hide its events and unfolds back', async () => {
    mockFetch();
    await renderPanel();
    await screen.findByText('事件甲');

    // 章节卡上第一个 chip-btn 是折叠钮（第二个是 ♻️ 重构）；面板走 portal → 查 document.body
    const foldBtn = () =>
      document.body.querySelector('.nf-et-chapter-card .nf-et-chip-btn') as HTMLElement;
    await act(async () => { fireEvent.click(foldBtn()); });

    // 事件与分支消失，卡片保留并显示已折叠
    await waitFor(() => expect(screen.queryByText('事件甲')).toBeNull());
    expect(screen.queryByText('推演一')).toBeNull();
    expect(screen.getByText('旧简述')).not.toBeNull();
    expect(screen.getByText(/已折叠/)).not.toBeNull();

    // 再点展开
    await act(async () => { fireEvent.click(foldBtn()); });
    await waitFor(() => expect(screen.getByText('事件甲')).not.toBeNull());
  });

  it('folds a node to hide its descendants and shows the hidden count', async () => {
    mockFetch();
    await renderPanel();
    await screen.findByText('推演一');

    // 推演一（n3）有子节点 → 虚构卡上的折叠 chip
    const chip = document.body.querySelector(
      '.nf-et-node-fictional .nf-et-collapse-chip',
    ) as HTMLElement;
    await act(async () => { fireEvent.click(chip); });

    await waitFor(() => expect(screen.queryByText('推演二')).toBeNull());
    expect(screen.getByText('▸ +1')).not.toBeNull();
  });

  it('renders the navigator minimap with node dots and viewport rect', async () => {
    mockFetch();
    await renderPanel();
    await screen.findByText('事件甲');

    const minimap = document.body.querySelector('.nf-et-minimap');
    expect(minimap).not.toBeNull();
    // 2 个写节点点 + 2 个虚构点 + 1 张章节卡 + 1 个视口框
    expect(document.body.querySelectorAll('.nf-et-mm-node').length).toBe(2);
    expect(document.body.querySelectorAll('.nf-et-mm-fictional').length).toBe(2);
    expect(document.body.querySelectorAll('.nf-et-mm-chapter').length).toBe(1);
    expect(document.body.querySelector('.nf-et-mm-viewport')).not.toBeNull();
  });

  it('Esc closes the panel', async () => {
    mockFetch();
    const { onClose } = await renderPanel();
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onClose).toHaveBeenCalled();
  });

  // ── 手动添加节点 ──

  it('adds a fictional node via the drawer form (POST + toast)', async () => {
    const calls = mockFetch();
    await renderPanel();
    fireEvent.click(await screen.findByText('事件甲'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).not.toBeNull());

    const titleInput = screen.getByPlaceholderText('想接下来发生什么？') as HTMLInputElement;
    expect(titleInput).not.toBeNull();
    await act(async () => { fireEvent.change(titleInput, { target: { value: '手动事件' } }); });
    await act(async () => { fireEvent.click(screen.getByText('➕ 添加事件')); });

    await waitFor(() => {
      const post = calls.find((c) => c.url.includes('/api/event-tree/node') && c.method === 'POST');
      expect(post).toBeTruthy();
      expect(post!.body).toMatchObject({ parent_id: 'n1', title: '手动事件', summary: '' });
    });
    // 创建后面板切换选中到新节点；mock 树里没有 n9 → 抽屉随之收起
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).toBeNull());
  });

  it('disables the add button until a title is typed', async () => {
    mockFetch();
    await renderPanel();
    fireEvent.click(await screen.findByText('事件甲'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).not.toBeNull());

    const addBtn = screen.getByText('➕ 添加事件') as HTMLButtonElement;
    expect(addBtn.disabled).toBe(true);
    fireEvent.change(screen.getByPlaceholderText('想接下来发生什么？'), { target: { value: 'x' } });
    await waitFor(() => expect(addBtn.disabled).toBe(false));
  });

  // ── 分支重命名换色 ──

  it('renames the branch label through the drawer save', async () => {
    const calls = mockFetch();
    await renderPanel();
    fireEvent.click(await screen.findByText('推演一'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).not.toBeNull());

    const inputs = Array.from(
      document.body.querySelectorAll('.nf-et-drawer input'),
    ) as HTMLInputElement[];
    const branchInput = inputs.find((i) => i.value === '分支1');
    expect(branchInput).toBeTruthy();
    await act(async () => { fireEvent.change(branchInput!, { target: { value: '黑化线' } }); });
    await act(async () => { fireEvent.click(screen.getByText('保存')); });

    await waitFor(() => {
      const patch = calls.find((c) => c.url.includes('/api/event-tree/node') && c.method === 'PATCH');
      expect(patch!.body).toMatchObject({ node_id: 'n3', branch_label: '黑化线' });
    });
  });

  it('patches the branch color from the swatch row (immediate, color-only)', async () => {
    const calls = mockFetch();
    await renderPanel();
    fireEvent.click(await screen.findByText('推演一'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).not.toBeNull());

    const swatch = document.body.querySelector('.nf-et-swatches .nf-et-sw-rose') as HTMLElement;
    expect(swatch).not.toBeNull();
    await act(async () => { fireEvent.click(swatch); });

    await waitFor(() => {
      const patch = calls.find((c) => c.url.includes('/api/event-tree/node') && c.method === 'PATCH');
      expect(patch!.body).toEqual({
        folder_path: FOLDER, node_id: 'n3', color: 'rose',
      });
    });
  });

  it('tints nodes and fictional edges via the effective branch color', async () => {
    const resp = treeResponse();
    resp.tree = {
      ...resp.tree,
      nodes: resp.tree.nodes.map((n) =>
        n.id === 'n3' ? { ...n, color: 'rose' } : n,
      ),
    } as typeof resp.tree;
    mockFetch(resp);
    await renderPanel();
    await screen.findByText('推演一');

    // n3 自身 rose；后代 n4 无色 → 继承祖先；written 节点不着色
    const nodes = Array.from(document.body.querySelectorAll('.nf-et-node')) as HTMLElement[];
    const n3 = nodes.find((el) => el.textContent?.includes('推演一'))!;
    const n4 = nodes.find((el) => el.textContent?.includes('推演二'))!;
    const n1 = nodes.find((el) => el.textContent?.includes('事件甲'))!;
    expect(n3.getAttribute('data-color')).toBe('rose');
    expect(n4.getAttribute('data-color')).toBe('rose');
    expect(n1.getAttribute('data-color')).toBeNull();
    // 指向染色分支的虚构边也染色
    expect(document.body.querySelector('.nf-et-edge-fictional[data-color="rose"]')).not.toBeNull();
  });

  // ── 节点拖拽 ──

  it('drags a node with its subtree following and suppresses the click', async () => {
    mockFetch();
    await renderPanel();
    await screen.findByText('事件甲');
    const nodes = Array.from(document.body.querySelectorAll('.nf-et-node')) as HTMLElement[];
    const n3 = nodes.find((el) => el.textContent?.includes('推演一'))!;
    const n4 = nodes.find((el) => el.textContent?.includes('推演二'))!;
    const base3 = { x: parseFloat(n3.style.left), y: parseFloat(n3.style.top) };
    const base4 = { x: parseFloat(n4.style.left), y: parseFloat(n4.style.top) };

    await act(async () => { fireEvent.pointerDown(n3, { button: 0, clientX: 100, clientY: 100 }); });
    await act(async () => { fireEvent.pointerMove(n3, { clientX: 150, clientY: 130 }); });
    await act(async () => { fireEvent.pointerUp(n3); });

    expect(parseFloat(n3.style.left)).toBe(base3.x + 50);
    expect(parseFloat(n3.style.top)).toBe(base3.y + 30);
    // 后代刚性跟随
    expect(parseFloat(n4.style.left)).toBe(base4.x + 50);
    expect(parseFloat(n4.style.top)).toBe(base4.y + 30);

    // 拖拽后的 click 不应打开抽屉（防止误选中）
    fireEvent.click(n3);
    expect(document.body.querySelector('.nf-et-drawer')).toBeNull();
    // 冲掉抑制计时器后，普通 click 仍正常选中（真实浏览器里 suppress 只
    // 生存到 pointerup 紧随的那次 click）
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
    fireEvent.click(n3);
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).not.toBeNull());
  });

  it('a sub-4px wiggle stays a plain click (no drag)', async () => {
    mockFetch();
    await renderPanel();
    await screen.findByText('事件甲');
    const nodes = Array.from(document.body.querySelectorAll('.nf-et-node')) as HTMLElement[];
    const n3 = nodes.find((el) => el.textContent?.includes('推演一'))!;
    const baseLeft = n3.style.left;

    await act(async () => { fireEvent.pointerDown(n3, { button: 0, clientX: 0, clientY: 0 }); });
    await act(async () => { fireEvent.pointerMove(n3, { clientX: 2, clientY: 1 }); });
    await act(async () => { fireEvent.pointerUp(n3); });

    expect(n3.style.left).toBe(baseLeft); // 未进入拖拽态
    fireEvent.click(n3);
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).not.toBeNull());
  });

  it('resets manual drags with the ⤾ button', async () => {
    mockFetch();
    await renderPanel();
    await screen.findByText('事件甲');
    const nodes = Array.from(document.body.querySelectorAll('.nf-et-node')) as HTMLElement[];
    const n3 = nodes.find((el) => el.textContent?.includes('推演一'))!;
    const baseLeft = n3.style.left;

    await act(async () => { fireEvent.pointerDown(n3, { button: 0, clientX: 0, clientY: 0 }); });
    await act(async () => { fireEvent.pointerMove(n3, { clientX: 80, clientY: 0 }); });
    await act(async () => { fireEvent.pointerUp(n3); });
    expect(n3.style.left).not.toBe(baseLeft);

    const reset = Array.from(document.body.querySelectorAll('.nf-et-zoomctl button'))
      .find((b) => b.getAttribute('title')?.includes('重置布局'))! as HTMLElement;
    await act(async () => { fireEvent.click(reset); });
    await waitFor(() => expect(n3.style.left).toBe(baseLeft));
  });

  // ── 推演方向 + 草稿 ──

  it('sends direction and draft options with the speculate request', async () => {
    const calls = mockFetch(undefined, { speculate: SPEC_FRAMES });
    await renderPanel();
    fireEvent.click(await screen.findByText('事件甲'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).not.toBeNull());

    await act(async () => {
      fireEvent.change(screen.getByPlaceholderText(/例如/), { target: { value: '主角黑化' } });
    });
    await act(async () => { fireEvent.click(screen.getByText(/同时生成草稿正文/)); });
    // 草稿字数滑杆出现（默认 500）→ 调到 800
    const ranges = Array.from(
      document.body.querySelectorAll('.nf-et-drawer input[type="range"]'),
    ) as HTMLInputElement[];
    const chars = ranges.find((r) => r.value === '500')!;
    expect(chars).toBeTruthy();
    await act(async () => { fireEvent.change(chars, { target: { value: '800' } }); });

    await act(async () => { fireEvent.click(screen.getByText(/从此节点推演新分支/)); });
    await waitFor(() => {
      const spec = calls.find((c) => c.url.includes('/speculate/stream'));
      expect(spec!.body).toMatchObject({
        direction: '主角黑化', draft: true, draft_chars: 800,
        count: 5, attach: 'new_branch',
      });
    });
  });

  it('merges draft tokens into one 📜 monitor entry', async () => {
    mockFetch(undefined, { speculate: SPEC_DRAFT_FRAMES });
    await renderPanel();
    fireEvent.click(await screen.findByText('推演一'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).not.toBeNull());

    await act(async () => { fireEvent.click(screen.getByText(/从此节点推演新分支/)); });
    await waitFor(() => {
      const entry = document.body.querySelector('.nf-et-mon-draft');
      expect(entry).not.toBeNull();
      expect(entry!.textContent).toContain('📜 草稿');
      expect(entry!.textContent).toContain('夜色渐深，主角出发了。');
    });
  });

  it('renders a draft error frame without killing the done flow', async () => {
    mockFetch(undefined, {
      speculate: [
        { type: 'token', text: '[{"title": "推演甲"}]' },
        { type: 'draft_error', message: 'boom' },
        { type: 'done', created_ids: ['n9'], tokens_used: 10, tree: TREE },
      ],
    });
    await renderPanel();
    fireEvent.click(await screen.findByText('推演一'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-drawer')).not.toBeNull());

    await act(async () => { fireEvent.click(screen.getByText(/从此节点推演新分支/)); });
    expect(await screen.findByText(/草稿生成失败（事件已保存）：boom/)).not.toBeNull();
    expect(await screen.findByText('✅ 推演完成：1 个虚构事件')).not.toBeNull();
  });

  it('shows the stored speculation draft with copy', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText }, configurable: true,
    });
    const resp = treeResponse();
    resp.tree = {
      ...resp.tree,
      nodes: resp.tree.nodes.map((n) =>
        n.id === 'n4' ? { ...n, draft: '这是推演草稿正文。' } : n,
      ),
    } as typeof resp.tree;
    mockFetch(resp);
    await renderPanel();
    fireEvent.click(await screen.findByText('推演二'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-draft')).not.toBeNull());

    expect(screen.getByText('这是推演草稿正文。')).not.toBeNull();
    await act(async () => { fireEvent.click(screen.getByText('复制')); });
    await waitFor(() => expect(writeText).toHaveBeenCalledWith('这是推演草稿正文。'));
  });

  // ── 草稿箱落盘：查看全文 / 跳转 / 字数上限 ──

  function treeWithDraftFile(resp: EventTreeResponse): EventTreeResponse {
    resp.tree = {
      ...resp.tree,
      nodes: resp.tree.nodes.map((n) =>
        n.id === 'n4'
          ? {
              ...n,
              draft: '这是推演草稿预览。',
              draft_file: 'F:/proj/_续写草稿/推演_推演二_20261129_120000.md',
            }
          : n,
      ),
    } as typeof resp.tree;
    return resp;
  }

  async function openDrawerWithDraftFile() {
    mockFetch(treeWithDraftFile(treeResponse()));
    const utils = await renderPanel();
    fireEvent.click(await screen.findByText('推演二'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-draft')).not.toBeNull());
    return utils;
  }

  it('shows the draft box file meta and raises the chars slider cap to 20000', async () => {
    await openDrawerWithDraftFile();

    // 文件 meta 行
    expect(screen.getByText(/已存入草稿箱 · 推演_推演二_20261129_120000\.md/)).not.toBeNull();

    // 字数滑杆上限 20000
    fireEvent.click(screen.getByText(/同时生成草稿正文/));
    const ranges = Array.from(
      document.body.querySelectorAll('.nf-et-drawer input[type="range"]'),
    ) as HTMLInputElement[];
    const chars = ranges.find((r) => r.value === '500')!;
    expect(chars.max).toBe('20000');
  });

  it('views the full draft from the draft box in the zoom layer (Esc layers)', async () => {
    const calls = mockFetch(treeWithDraftFile(treeResponse()));
    const { onClose } = await renderPanel();
    fireEvent.click(await screen.findByText('推演二'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-draft')).not.toBeNull());

    await act(async () => { fireEvent.click(screen.getByText('查看全文')); });
    await waitFor(() => expect(document.body.querySelector('.nf-et-zoom')).not.toBeNull());
    expect(document.body.querySelector('.nf-et-zoom')!.textContent).toContain('草稿箱里的完整正文。');
    const read = calls.find((c) => c.url.includes('/api/drafts/read'));
    expect(read!.url).toContain(encodeURIComponent('F:/proj/_续写草稿/推演_推演二_20261129_120000.md'));

    // 第一个 Esc 只关放大层，面板保持
    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(document.body.querySelector('.nf-et-zoom')).toBeNull());
    expect(onClose).not.toHaveBeenCalled();
    // 第二个 Esc 关面板
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('jumps to the draft file in the editor (FileInfo adapted, panel closes)', async () => {
    const onOpenFile = vi.fn();
    mockFetch(treeWithDraftFile(treeResponse()));
    await renderPanel({ onOpenFile });
    fireEvent.click(await screen.findByText('推演二'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-draft')).not.toBeNull());

    await act(async () => { fireEvent.click(screen.getByText('跳转到文件')); });

    expect(onOpenFile).toHaveBeenCalledTimes(1);
    const file = onOpenFile.mock.calls[0][0] as Record<string, unknown>;
    expect(file).toMatchObject({
      path: 'F:/proj/_续写草稿/推演_推演二_20261129_120000.md',
      name: '推演_推演二_20261129_120000.md',
      stem: '推演_推演二_20261129_120000',
      index: 0,
    });
  });

  it('copies the full draft from the draft box', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText }, configurable: true,
    });
    const calls = mockFetch(treeWithDraftFile(treeResponse()));
    await renderPanel();
    fireEvent.click(await screen.findByText('推演二'));
    await waitFor(() => expect(document.body.querySelector('.nf-et-draft')).not.toBeNull());

    await act(async () => { fireEvent.click(screen.getByText('复制')); });

    await waitFor(() => expect(writeText).toHaveBeenCalledWith('草稿箱里的完整正文。'));
    expect(calls.find((c) => c.url.includes('/api/drafts/read'))).toBeTruthy();
  });

  // ── 节点放大查看 ──

  it('zooms a node via double-click and closes by overlay or Esc', async () => {
    mockFetch();
    const { onClose } = await renderPanel();
    const node = await screen.findByText('事件甲');
    await act(async () => { fireEvent.doubleClick(node); });
    expect(document.body.querySelector('.nf-et-zoom')).not.toBeNull();
    expect(document.body.querySelector('.nf-et-zoom')!.textContent).toContain('事件甲');
    expect(document.body.querySelector('.nf-et-zoom')!.textContent).toContain('锚点原句');

    // 遮罩点击关闭
    fireEvent.click(document.body.querySelector('.nf-et-zoom-overlay')!);
    await waitFor(() => expect(document.body.querySelector('.nf-et-zoom')).toBeNull());
    expect(onClose).not.toHaveBeenCalled();

    // ⛶ chip 打开 → Esc 只关放大层
    await act(async () => { fireEvent.click(document.body.querySelector('.nf-et-zoom-chip')!); });
    expect(document.body.querySelector('.nf-et-zoom')).not.toBeNull();
    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(document.body.querySelector('.nf-et-zoom')).toBeNull());
    expect(onClose).not.toHaveBeenCalled();
  });

  // ── 左侧文字导航 ──

  it('puts the primary actions in the header-left group', async () => {
    mockFetch();
    await renderPanel();
    await screen.findByText('事件甲');

    const left = document.body.querySelector('.nf-et-header-left');
    expect(left).not.toBeNull();
    // 编织/重构/清空都在左侧组里
    expect(left!.textContent).toContain('编织新章节');
    expect(left!.textContent).toContain('♻️ 全部重构');
    expect(left!.textContent).toContain('🗑 清空');
    // 视图开关（☰/🖥/🗂）留在右侧 actions
    const actions = document.body.querySelector('.nf-et-actions')!;
    expect(actions.textContent).toContain('🖥');
    expect(actions.textContent).not.toContain('编织');
  });

  it('toggles the chapter navigator and lists chapters', async () => {
    mockFetch();
    await renderPanel();
    await screen.findByText('事件甲');
    expect(document.body.querySelector('.nf-et-nav')).toBeNull();

    // ☰ 打开导航
    await act(async () => {
      fireEvent.click(document.body.querySelector('button[title="章节导航"]')!);
    });
    const nav = document.body.querySelector('.nf-et-nav');
    expect(nav).not.toBeNull();
    expect(nav!.textContent).toContain('第 1 章');
    expect(nav!.textContent).toContain('00001_开端.md');
    expect(nav!.textContent).toContain('2 个事件');

    // 再点关闭
    await act(async () => {
      fireEvent.click(document.body.querySelector('button[title="章节导航"]')!);
    });
    expect(document.body.querySelector('.nf-et-nav')).toBeNull();
  });

  it('jumps to a chapter from the navigator and unfolds it if folded', async () => {
    mockFetch();
    await renderPanel();
    await screen.findByText('事件甲');

    // 先折叠第 1 章（章节卡的折叠 chip）
    const foldBtn = () =>
      document.body.querySelector('.nf-et-chapter-card .nf-et-chip-btn') as HTMLElement;
    await act(async () => { fireEvent.click(foldBtn()); });
    await waitFor(() => expect(screen.queryByText('事件甲')).toBeNull());

    const worldBefore = (document.body.querySelector('.nf-et-world') as HTMLElement).style.transform;

    // 开导航 → 点第 1 章（带 ▸ 折叠徽标）→ 自动展开 + 视口变化
    await act(async () => {
      fireEvent.click(document.body.querySelector('button[title="章节导航"]')!);
    });
    const navItem = document.body.querySelector('.nf-et-nav-item') as HTMLElement;
    expect(navItem.textContent).toContain('▸');
    await act(async () => { fireEvent.click(navItem); });

    await waitFor(() => expect(screen.getByText('事件甲')).not.toBeNull()); // 已展开
    const worldAfter = (document.body.querySelector('.nf-et-world') as HTMLElement).style.transform;
    expect(worldAfter).not.toBe(worldBefore);
  });

  // ── 口令锁（全部重构 / 清空）──

  it('opens the passphrase lock for rebuild and executes only on exact phrase', async () => {
    const calls = mockFetch(undefined, { weave: WEAVE_FRAMES });
    await renderPanel();
    await screen.findByText('事件甲');

    await act(async () => { fireEvent.click(screen.getByText('♻️ 全部重构')); });
    expect(document.body.querySelector('.nf-et-lock')).not.toBeNull();

    // 确认按钮初始禁用；错误口令不解锁
    const confirm = () => screen.getByText('确认执行') as HTMLButtonElement;
    expect(confirm().disabled).toBe(true);
    await act(async () => {
      fireEvent.change(screen.getByPlaceholderText('全部重构'), { target: { value: '全部重购' } });
    });
    expect(confirm().disabled).toBe(true);

    // 正确口令（首尾空格容忍）→ 解锁执行
    await act(async () => {
      fireEvent.change(screen.getByPlaceholderText('全部重构'), { target: { value: ' 全部重构 ' } });
    });
    expect(confirm().disabled).toBe(false);
    await act(async () => { fireEvent.click(confirm()); });

    await waitFor(() => {
      const weave = calls.find((c) => c.url.includes('/weave/stream'));
      expect(weave!.body).toMatchObject({ mode: 'full' });
    });
    expect(document.body.querySelector('.nf-et-lock')).toBeNull();
  });

  it('locks reset behind its own phrase and supports Enter to confirm', async () => {
    const calls = mockFetch();
    await renderPanel();
    await screen.findByText('事件甲');

    await act(async () => { fireEvent.click(screen.getByText('🗑 清空')); });
    expect(document.body.querySelector('.nf-et-lock')).not.toBeNull();
    expect(document.body.querySelector('.nf-et-lock')!.textContent).toContain('不可恢复');

    const input = screen.getByPlaceholderText('清空事件树') as HTMLInputElement;
    await act(async () => { fireEvent.change(input, { target: { value: '清空事件树' } }); });
    await act(async () => { fireEvent.keyDown(input, { key: 'Enter' }); });

    await waitFor(() => {
      const reset = calls.find((c) => c.url.includes('/api/event-tree') && c.method === 'DELETE');
      expect(reset).toBeTruthy();
    });
    expect(document.body.querySelector('.nf-et-lock')).toBeNull();
  });

  it('Esc and overlay click close the lock without closing the panel', async () => {
    mockFetch();
    const { onClose } = await renderPanel();
    await screen.findByText('事件甲');

    await act(async () => { fireEvent.click(screen.getByText('♻️ 全部重构')); });
    expect(document.body.querySelector('.nf-et-lock')).not.toBeNull();
    fireEvent.keyDown(document, { key: 'Escape' });
    await waitFor(() => expect(document.body.querySelector('.nf-et-lock')).toBeNull());
    expect(onClose).not.toHaveBeenCalled();

    await act(async () => { fireEvent.click(screen.getByText('🗑 清空')); });
    await act(async () => { fireEvent.click(document.body.querySelector('.nf-et-lock-overlay')!); });
    await waitFor(() => expect(document.body.querySelector('.nf-et-lock')).toBeNull());
    expect(onClose).not.toHaveBeenCalled();
  });
});
