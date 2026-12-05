import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { useApp, useDispatch } from '../context/AppContext';
import {
  loadEventTree, streamEventTree, createEventNode,
  updateEventNode, updateEventChapter, deleteEventNodes, resetEventTree,
  listEventRecords, restoreEventRecord,
  type EventTreeFrame,
} from '../api/eventTree';
import { readDraft } from '../api/drafts';
import {
  layoutEventTree, applyDragOverrides, NODE_W, NODE_H, CHAPTER_H,
  type EventTreeLayout, type LayoutPoint,
} from '../utils/eventTreeLayout';
import type {
  ChapterStatus, EventTreeData, EventTreeResponse, EventTreeNode,
  EventTreeRecordItem, EventTreeRecordKind, FileInfo,
} from '@nextframe/shared';
import './EventTreePanel.css';

interface Props {
  open: boolean;
  onClose: () => void;
  /** Open a file in the main editor (跳转到草稿文件) — closes the panel. */
  onOpenFile?: (file: FileInfo) => void;
}

type Busy = 'weave' | 'rebuild' | 'reset' | 'speculate' | 'save' | null;
type BottomPane = 'monitor' | 'records' | null;
interface View { x: number; y: number; scale: number }
/** Enlarged-viewer content: a canvas node's details or a draft's full text. */
type ZoomView =
  | { type: 'node'; node: EventTreeNode }
  | { type: 'draft'; title: string; content: string }
  | null;

interface MonitorEntry {
  key: number;
  kind: 'meta' | 'chapter' | 'skip' | 'token' | 'draft' | 'retry' | 'done' | 'error';
  chapter?: number;
  /** Sticky entry heading (e.g. the 📜 草稿 label of a merged draft run). */
  label?: string;
  text: string;
}

const DEFAULT_VIEW: View = { x: 48, y: 32, scale: 1 };
const MIN_SCALE = 0.4;
const MAX_SCALE = 2;
/** Navigator minimap box (bottom-left of the canvas). */
const MM_W = 176;
const MM_H = 120;
/** Branch color palette keys — must mirror the backend's NODE_COLORS tuple;
 * hex values live in EventTreePanel.css (theme-aware). */
const NODE_COLORS = ['rose', 'peach', 'yellow', 'green', 'teal', 'blue', 'mauve', 'pink'] as const;

export function EventTreePanel({ open, onClose, onOpenFile }: Props) {
  const { settings } = useApp();
  const dispatch = useDispatch();
  const { t, i18n } = useTranslation();

  const [data, setData] = useState<EventTreeResponse | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [selectedChapter, setSelectedChapter] = useState<number | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editSummary, setEditSummary] = useState('');
  const [editBranchLabel, setEditBranchLabel] = useState('');
  const [editChapterSummary, setEditChapterSummary] = useState('');
  const [newTitle, setNewTitle] = useState('');
  const [newSummary, setNewSummary] = useState('');
  const [specCount, setSpecCount] = useState(5);
  const [specDirection, setSpecDirection] = useState('');
  const [specDraft, setSpecDraft] = useState(false);
  const [specDraftChars, setSpecDraftChars] = useState(500);
  /** Enlarged viewer: a canvas node's full details, or a draft's full text. */
  const [zoom, setZoom] = useState<ZoomView>(null);
  const [busy, setBusy] = useState<Busy>(null);
  /** Passphrase lock for 全部重构/清空: which destructive op awaits the
   * typed challenge phrase, plus the current input. */
  const [lockModal, setLockModal] = useState<'rebuild' | 'reset' | null>(null);
  const [lockInput, setLockInput] = useState('');
  const [deleteStep, setDeleteStep] = useState(0);
  const [view, setView] = useState<View>(DEFAULT_VIEW);
  const [bottomPane, setBottomPane] = useState<BottomPane>(null);
  /** Left-hand text navigator (章节列表 → 画布跳转), toggled by ☰. */
  const [navOpen, setNavOpen] = useState(false);
  const [monitor, setMonitor] = useState<MonitorEntry[]>([]);
  const [records, setRecords] = useState<EventTreeRecordItem[]>([]);
  const [recordsKind, setRecordsKind] = useState<EventTreeRecordKind>('weave');
  const [collapsedChapters, setCollapsedChapters] = useState<Set<number>>(new Set());
  const [collapsedNodes, setCollapsedNodes] = useState<Set<string>>(new Set());
  const [dragPos, setDragPos] = useState<Record<string, LayoutPoint>>({});
  const [viewportSize, setViewportSize] = useState({ w: 0, h: 0 });

  const viewportRef = useRef<HTMLDivElement>(null);
  const panRef = useRef<{ px: number; py: number; vx: number; vy: number } | null>(null);
  const dragRef = useRef<{
    id: string; startX: number; startY: number;
    baseX: number; baseY: number; moved: boolean;
  } | null>(null);
  const suppressClickRef = useRef(false);
  const monitorKey = useRef(0);
  const monitorRef = useRef<HTMLDivElement>(null);

  const tree: EventTreeData | null = data?.tree ?? null;
  const chapterStatus: Record<string, ChapterStatus> = data?.chapter_status ?? {};

  const reload = useCallback(async () => {
    if (!settings.folderPath) return;
    try {
      const resp = await loadEventTree(settings.backendUrl, settings.folderPath);
      setData(resp);
      setDragPos({}); // tree changed → back to the algorithmic layout
    } catch { setData(null); }
  }, [settings.backendUrl, settings.folderPath]);

  useEffect(() => {
    if (!open) return;
    setSelectedIds([]);
    setSelectedChapter(null);
    setDeleteStep(0);
    setLockModal(null); setLockInput('');
    setView(DEFAULT_VIEW);
    setData(null);
    setCollapsedChapters(new Set());
    setCollapsedNodes(new Set());
    setDragPos({});
    setZoom(null);
    setNavOpen(false);
    setNewTitle(''); setNewSummary('');
    setSpecDirection(''); setSpecDraft(false); setSpecDraftChars(500);
    if (settings.folderPath) reload();
  }, [open, settings.folderPath, reload]);

  // Capture phase: Esc closes the panel before the app's own Esc handler
  // (focus mode) reacts behind it. Topmost layer eats the first Esc —
  // order: passphrase lock > enlarged viewer > the panel itself.
  const zoomRef = useRef<ZoomView>(null);
  useEffect(() => { zoomRef.current = zoom; }, [zoom]);
  const lockRef = useRef<'rebuild' | 'reset' | null>(null);
  useEffect(() => { lockRef.current = lockModal; }, [lockModal]);
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      e.stopPropagation();
      if (lockRef.current) {
        setLockModal(null); // first Esc: close the lock only
        return;
      }
      if (zoomRef.current) {
        setZoom(null); // then: close the viewer only
        return;
      }
      onClose();
    };
    document.addEventListener('keydown', onKeyDown, true);
    return () => document.removeEventListener('keydown', onKeyDown, true);
  }, [open, onClose]);

  const layout: EventTreeLayout = useMemo(
    () => applyDragOverrides(
      layoutEventTree(tree?.nodes ?? [], {
        hiddenChapters: collapsedChapters,
        collapsedNodes,
      }),
      tree?.nodes ?? [],
      dragPos,
    ),
    [tree, collapsedChapters, collapsedNodes, dragPos],
  );

  const byId = useMemo(() => {
    const map = new Map<string, EventTreeNode>();
    for (const n of tree?.nodes ?? []) map.set(n.id, n);
    return map;
  }, [tree]);

  // Effective branch color per node: own color, else nearest colored
  // ancestor (written pass-through nodes inherit for their fictional
  // subtrees). Memoized walk — each node resolves once.
  const effectiveColor = useMemo(() => {
    const resolved = new Map<string, string | null>();
    const colorOf = (id: string, depth = 0): string | null => {
      const cached = resolved.get(id);
      if (cached !== undefined) return cached;
      if (depth > 64) return null; // defensive: hand-edited cyclic chain
      const node = byId.get(id);
      let result: string | null = null;
      if (node) {
        if (node.kind === 'fictional' && node.color) result = node.color;
        else if (node.parent_id) result = colorOf(node.parent_id, depth + 1);
      }
      resolved.set(id, result);
      return result;
    };
    for (const id of byId.keys()) colorOf(id);
    return resolved;
  }, [byId]);

  const childrenOf = useMemo(() => {
    const map = new Map<string, EventTreeNode[]>();
    for (const n of tree?.nodes ?? []) {
      if (n.parent_id && byId.has(n.parent_id)) {
        const list = map.get(n.parent_id) ?? [];
        list.push(n);
        map.set(n.parent_id, list);
      }
    }
    return map;
  }, [tree, byId]);

  // Chapter member count for the collection card / drawer.
  const chapterEventCounts = useMemo(() => {
    const counts = new Map<number, number>();
    for (const n of tree?.nodes ?? []) {
      if (n.kind === 'written' && n.chapter_index != null) {
        counts.set(n.chapter_index, (counts.get(n.chapter_index) ?? 0) + 1);
      }
    }
    return counts;
  }, [tree]);

  const singleNode = selectedIds.length === 1 ? byId.get(selectedIds[0]) ?? null : null;
  const multiIds = selectedIds.filter((id) => byId.has(id));
  const multiFictionalIds = multiIds.filter((id) => byId.get(id)?.kind === 'fictional');
  const isFictionalTail = !!singleNode
    && singleNode.kind === 'fictional'
    && (childrenOf.get(singleNode.id) ?? []).length === 0;
  const chapterRecord = selectedChapter != null
    ? tree?.chapters[String(selectedChapter)] ?? null
    : null;
  const staleChapters = useMemo(
    () => Object.entries(chapterStatus)
      .filter(([, s]) => s.stale)
      .map(([k]) => Number(k)),
    [chapterStatus],
  );

  // Node count a delete would take (the node + its fictional descendants).
  const descendantCount = (id: string): number => {
    let n = 1;
    for (const c of childrenOf.get(id) ?? []) n += descendantCount(c.id);
    return n;
  };

  // ── folding (章节 / 节点折叠) ──

  const toggleChapterCollapse = (ci: number) => {
    setSelectedIds([]);
    setSelectedChapter(null);
    setCollapsedChapters((prev) => {
      const next = new Set(prev);
      if (next.has(ci)) next.delete(ci); else next.add(ci);
      return next;
    });
  };
  const toggleNodeCollapse = (id: string) => {
    setSelectedIds([]);
    setSelectedChapter(null);
    setCollapsedNodes((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  // ── navigator minimap ──

  const hasNodes = (tree?.nodes.length ?? 0) > 0;
  useEffect(() => {
    const el = viewportRef.current;
    if (!el || !open || !hasNodes) return;
    const update = () => setViewportSize({ w: el.clientWidth, h: el.clientHeight });
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, [open, hasNodes]);

  const mm = useMemo(() => {
    const scale = Math.min(
      MM_W / Math.max(layout.width, 1),
      MM_H / Math.max(layout.height, 1),
      0.5,
    );
    return {
      scale,
      ox: (MM_W - layout.width * scale) / 2,
      oy: (MM_H - layout.height * scale) / 2,
    };
  }, [layout]);

  const minimapJump = (e: React.PointerEvent) => {
    const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
    const cx = (e.clientX - rect.left - mm.ox) / mm.scale;
    const cy = (e.clientY - rect.top - mm.oy) / mm.scale;
    setView((v) => ({
      ...v,
      x: viewportSize.w / 2 - cx * v.scale,
      y: viewportSize.h / 2 - cy * v.scale,
    }));
  };

  // ── 文字导航（左侧章节列表 → 画布跳转）──

  /** Center the viewport on a chapter's card. Unfolds the chapter first if
   * folded — the card's y is stable across unfolding its OWN chapter (the
   * preceding flow is untouched), so the current layout position works. */
  const jumpToChapter = (chapterIndex: number) => {
    if (collapsedChapters.has(chapterIndex)) {
      setCollapsedChapters((prev) => {
        const next = new Set(prev);
        next.delete(chapterIndex);
        return next;
      });
    }
    const card = layout.chapterCards.find((c) => c.chapterIndex === chapterIndex);
    if (!card) return;
    const cx = card.x + NODE_W / 2;
    const cy = card.y + CHAPTER_H / 2;
    setView((v) => ({
      ...v,
      x: viewportSize.w / 2 - cx * v.scale,
      y: viewportSize.h / 2 - cy * v.scale,
    }));
  };

  const toast = (key: string, values?: Record<string, string | number>) =>
    dispatch({ type: 'SET_TOAST', payload: { key, values } });

  // ── 运行记录 records ──

  const loadRecords = useCallback(async (kind: EventTreeRecordKind) => {
    if (!settings.folderPath) return;
    try {
      const resp = await listEventRecords(settings.backendUrl, settings.folderPath, kind);
      setRecords(resp.records);
    } catch { setRecords([]); }
  }, [settings.backendUrl, settings.folderPath]);

  useEffect(() => {
    if (bottomPane === 'records') loadRecords(recordsKind);
  }, [bottomPane, recordsKind, loadRecords]);

  // ── 监控台 monitor console ──

  const pushMonitor = (kind: MonitorEntry['kind'], text: string, chapter?: number) => {
    const key = ++monitorKey.current;
    setMonitor((prev) => [...prev, { key, kind, chapter, text }]);
  };
  const appendToken = (chapter: number | undefined, text: string) => {
    setMonitor((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.kind === 'token' && last.chapter === chapter) {
        return [...prev.slice(0, -1), { ...last, text: last.text + text }];
      }
      const key = ++monitorKey.current;
      return [...prev, { key, kind: 'token', chapter, text }];
    });
  };
  // Draft deltas merge into one sticky 📜 entry, separate from the events
  // JSON token run above it.
  const appendDraftToken = (text: string) => {
    setMonitor((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.kind === 'draft') {
        return [...prev.slice(0, -1), { ...last, text: last.text + text }];
      }
      const key = ++monitorKey.current;
      return [...prev, { key, kind: 'draft', label: t('eventTree.mon.draft'), text }];
    });
  };
  const resetMonitor = () => setMonitor([]);

  // Auto-scroll the console as frames land.
  useEffect(() => {
    const el = monitorRef.current;
    if (el && bottomPane === 'monitor') el.scrollTop = el.scrollHeight;
  }, [monitor, bottomPane]);

  const handleFrame = (frame: EventTreeFrame, mode: 'new' | 'full' | 'chapter' | 'speculate') => {
    switch (frame.type) {
      case 'chapter_start':
        pushMonitor('chapter',
          t('eventTree.mon.chapter', {
            index: frame.chapter_index, name: frame.name,
            position: frame.position, total: frame.total,
          }), frame.chapter_index);
        break;
      case 'skip':
        pushMonitor('skip',
          frame.reason === 'stale'
            ? t('eventTree.mon.skipStale', { index: frame.chapter_index })
            : t('eventTree.mon.skipUnchanged', { index: frame.chapter_index }),
          frame.chapter_index);
        break;
      case 'token':
        appendToken(frame.chapter_index, frame.text ?? '');
        break;
      case 'draft_token':
        appendDraftToken(frame.text ?? '');
        break;
      case 'draft_error':
        pushMonitor('error',
          t('eventTree.mon.draftError', { reason: frame.message ?? '' }));
        break;
      case 'retry':
        pushMonitor('retry',
          t('eventTree.mon.retry', { excerpt: frame.excerpt ?? '' }), frame.chapter_index);
        break;
      case 'fallback':
        pushMonitor('retry', t('eventTree.mon.fallback'), frame.chapter_index);
        break;
      case 'chapter_done':
        pushMonitor('done',
          t('eventTree.mon.chapterDone', {
            index: frame.chapter_index, events: frame.events, tokens: frame.tokens,
          }), frame.chapter_index);
        break;
      case 'done': {
        reload().catch(() => { /* panel will re-fetch on next open */ });
        if (bottomPane === 'records') loadRecords(recordsKind);
        if (frame.created_ids) {
          toast('eventTree.speculateDone', { count: frame.created_ids.length });
          pushMonitor('done', t('eventTree.mon.doneSpeculate', { count: frame.created_ids.length }));
        } else {
          const woven = frame.woven ?? [];
          const stale = frame.stale?.length ?? 0;
          if (mode === 'new' && woven.length === 0) {
            toast('eventTree.weaveNone');
            pushMonitor('done', t('eventTree.weaveNone'));
          } else if (mode === 'new') {
            toast('eventTree.weaveDone', { count: woven.length, stale });
            pushMonitor('done', t('eventTree.mon.doneWeave', { count: woven.length, stale }));
          } else {
            toast('eventTree.rebuildDone', { count: woven.length });
            pushMonitor('done', t('eventTree.mon.doneRebuild', { count: woven.length }));
          }
        }
        setBusy(null);
        break;
      }
      case 'error':
        pushMonitor('error', frame.message ?? '');
        toast('eventTree.opFailed', { reason: frame.message ?? '' });
        setBusy(null);
        break;
    }
  };

  // ── mutations (streaming, monitored) ──

  const runWeave = async (
    mode: 'new' | 'full' | 'chapter',
    chapterIndex?: number,
    busyKind: Busy = 'weave',
  ) => {
    if (!settings.folderPath || busy) return;
    setBusy(busyKind);
    resetMonitor();
    setBottomPane('monitor');
    pushMonitor('meta', t('eventTree.mon.startWeave'));
    try {
      await streamEventTree(settings.backendUrl, '/api/event-tree/weave/stream',
        { folder_path: settings.folderPath, mode, chapter_index: chapterIndex, lang: i18n.language },
        (frame) => handleFrame(frame, mode));
    } catch (e) {
      pushMonitor('error', String((e as Error).message || e));
      toast('eventTree.opFailed', { reason: String((e as Error).message || e) });
    }
    setBusy(null);
  };

  const runSpeculate = async (attach: 'new_branch' | 'append') => {
    if (!settings.folderPath || !singleNode || busy) return;
    setBusy('speculate');
    resetMonitor();
    setBottomPane('monitor');
    const direction = specDirection.trim();
    pushMonitor('meta', t('eventTree.mon.startSpeculate', { title: singleNode.title, count: specCount }));
    if (direction) pushMonitor('meta', t('eventTree.mon.direction', { direction }));
    try {
      await streamEventTree(settings.backendUrl, '/api/event-tree/speculate/stream',
        {
          folder_path: settings.folderPath, origin_node_id: singleNode.id,
          count: specCount, attach, lang: i18n.language,
          direction,
          draft: specDraft,
          draft_chars: specDraftChars,
        },
        (frame) => handleFrame(frame, 'speculate'));
    } catch (e) {
      pushMonitor('error', String((e as Error).message || e));
      toast('eventTree.opFailed', { reason: String((e as Error).message || e) });
    }
    setBusy(null);
  };

  const handleWeave = () => { void runWeave('new'); };

  // 全部重构 / 清空 are destructive enough to demand a passphrase lock:
  // the buttons only open the lock modal; execution happens after the
  // displayed challenge phrase is typed exactly (type-to-confirm).
  const openLock = (kind: 'rebuild' | 'reset') => {
    if (!settings.folderPath || busy) return;
    setLockModal(kind);
    setLockInput('');
  };

  const confirmLock = () => {
    if (!lockModal || busy) return;
    const kind = lockModal;
    setLockModal(null);
    if (kind === 'rebuild') {
      void runWeave('full', undefined, 'rebuild');
    } else {
      void (async () => {
        setBusy('reset');
        try {
          const resp = await resetEventTree(settings.backendUrl, settings.folderPath!);
          setData((prev) => (prev ? { ...prev, tree: resp.tree } : prev));
          setSelectedIds([]);
          setSelectedChapter(null);
        } catch (e) {
          toast('eventTree.opFailed', { reason: String((e as Error).message || e) });
        }
        setBusy(null);
      })();
    }
  };

  const handleRebuildChapter = (chapterIndex: number) => {
    if (!settings.folderPath || busy) return;
    void runWeave('chapter', chapterIndex, 'rebuild');
  };

  const handleSpeculate = (attach: 'new_branch' | 'append') => {
    void runSpeculate(attach);
  };

  const handleSave = async () => {
    if (!settings.folderPath || !singleNode || busy) return;
    setBusy('save');
    try {
      const resp = await updateEventNode(settings.backendUrl, {
        folder_path: settings.folderPath, node_id: singleNode.id,
        title: editTitle, summary: editSummary,
        // Branch roots save their (renamed) label in the same PATCH.
        ...(singleNode.branch_label != null ? { branch_label: editBranchLabel } : {}),
      });
      setData((prev) => (prev ? { ...prev, tree: resp.tree } : prev));
      toast('eventTree.saved');
    } catch (e) {
      toast('eventTree.opFailed', { reason: String((e as Error).message || e) });
    }
    setBusy(null);
  };

  const handleCreateNode = async () => {
    if (!settings.folderPath || !singleNode || busy || !newTitle.trim()) return;
    setBusy('save');
    try {
      const resp = await createEventNode(settings.backendUrl, {
        folder_path: settings.folderPath, parent_id: singleNode.id,
        title: newTitle, summary: newSummary,
      });
      setData((prev) => (prev ? { ...prev, tree: resp.tree } : prev));
      setSelectedIds([resp.node.id]);
      setEditTitle(resp.node.title);
      setEditSummary(resp.node.summary);
      setEditBranchLabel(resp.node.branch_label ?? '');
      setNewTitle(''); setNewSummary('');
      toast('eventTree.nodeCreated');
    } catch (e) {
      toast('eventTree.opFailed', { reason: String((e as Error).message || e) });
    }
    setBusy(null);
  };

  const handleSetColor = async (color: string) => {
    if (!settings.folderPath || !singleNode || busy) return;
    setBusy('save');
    try {
      const resp = await updateEventNode(settings.backendUrl, {
        folder_path: settings.folderPath, node_id: singleNode.id, color,
      });
      setData((prev) => (prev ? { ...prev, tree: resp.tree } : prev));
    } catch (e) {
      toast('eventTree.opFailed', { reason: String((e as Error).message || e) });
    }
    setBusy(null);
  };

  const draftFileName = singleNode?.draft_file
    ? singleNode.draft_file.split(/[\\/]/).pop() ?? ''
    : '';

  /** 查看全文：草稿箱文件取全文（无文件则内联预览），在放大层展示。 */
  const handleViewDraft = async () => {
    if (!singleNode?.draft) return;
    if (singleNode.draft_file) {
      try {
        const resp = await readDraft(settings.backendUrl, singleNode.draft_file);
        setZoom({ type: 'draft', title: draftFileName, content: resp.content });
      } catch (e) {
        toast('eventTree.opFailed', { reason: String((e as Error).message || e) });
      }
    } else {
      setZoom({ type: 'draft', title: t('eventTree.draftSection'), content: singleNode.draft });
    }
  };

  /** 跳转：草稿文件加载进主编辑器（关闭面板，复用文件打开链路）。 */
  const handleJumpDraft = () => {
    if (!singleNode?.draft_file || !onOpenFile) return;
    onOpenFile({
      name: draftFileName,
      stem: draftFileName.replace(/\.md$/, ''),
      path: singleNode.draft_file,
      index: 0,
      char_count: 0,
      size_bytes: 0,
      modified: '',
    });
    onClose();
  };

  const handleCopyDraft = async () => {
    if (!singleNode?.draft) return;
    try {
      const full = singleNode.draft_file
        ? (await readDraft(settings.backendUrl, singleNode.draft_file)).content
        : singleNode.draft;
      await navigator.clipboard.writeText(full);
      toast('eventTree.draftCopied');
    } catch {
      toast('eventTree.opFailed', { reason: 'clipboard' });
    }
  };

  const handleSaveChapter = async () => {
    if (!settings.folderPath || selectedChapter == null || busy) return;
    setBusy('save');
    try {
      const resp = await updateEventChapter(settings.backendUrl, {
        folder_path: settings.folderPath,
        chapter_index: selectedChapter,
        summary: editChapterSummary,
      });
      setData((prev) => (prev ? { ...prev, tree: resp.tree } : prev));
      toast('eventTree.saved');
    } catch (e) {
      toast('eventTree.opFailed', { reason: String((e as Error).message || e) });
    }
    setBusy(null);
  };

  // ── selection / batch ops ──

  const clearSelection = () => {
    setSelectedIds([]);
    setDeleteStep(0);
  };

  const selectNode = (node: EventTreeNode, additive: boolean) => {
    setSelectedChapter(null);
    setDeleteStep(0);
    setEditTitle(node.title);
    setEditSummary(node.summary);
    setEditBranchLabel(node.branch_label ?? '');
    setNewTitle(''); setNewSummary('');
    setSelectedIds((prev) => {
      if (additive) {
        return prev.includes(node.id) ? prev.filter((id) => id !== node.id) : [...prev, node.id];
      }
      return [node.id];
    });
  };

  const selectChapter = (chapterIndex: number) => {
    setSelectedIds([]);
    setSelectedChapter(chapterIndex);
    setEditChapterSummary(tree?.chapters[String(chapterIndex)]?.summary ?? '');
  };

  const handleDeleteSelection = async () => {
    // Single selection deletes the node + its descendants (a branch root
    // takes the whole fictional line); multi selection deletes every
    // fictional node in the batch (written ones are filtered out).
    const doomed = singleNode ? [singleNode.id] : multiFictionalIds;
    if (!settings.folderPath || doomed.length === 0 || busy) return;
    if (deleteStep === 0) {
      setDeleteStep(1);
      setTimeout(() => setDeleteStep(0), 3000);
      return;
    }
    setDeleteStep(0);
    setBusy('save');
    try {
      const resp = await deleteEventNodes(settings.backendUrl, settings.folderPath, doomed);
      setData((prev) => (prev ? { ...prev, tree: resp.tree } : prev));
      setSelectedIds([]);
      toast('eventTree.deleteDone', { count: resp.removed_ids.length });
    } catch (e) {
      toast('eventTree.opFailed', { reason: String((e as Error).message || e) });
    }
    setBusy(null);
  };

  const handleRestore = async (name: string) => {
    if (!settings.folderPath || busy) return;
    setBusy('save');
    try {
      const resp = await restoreEventRecord(settings.backendUrl, {
        folder_path: settings.folderPath, kind: recordsKind, name,
      });
      setData((prev) => (prev ? { ...prev, tree: resp.tree } : prev));
      setSelectedIds([]);
      setSelectedChapter(null);
      toast('eventTree.restoreDone', { what: resp.summary });
    } catch (e) {
      toast('eventTree.restoreFailed', { reason: String((e as Error).message || e) });
    }
    setBusy(null);
  };

  // ── canvas interactions ──

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    panRef.current = { px: e.clientX, py: e.clientY, vx: view.x, vy: view.y };
    (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const pan = panRef.current;
    if (!pan) return;
    setView((v) => ({
      ...v,
      x: pan.vx + (e.clientX - pan.px),
      y: pan.vy + (e.clientY - pan.py),
    }));
  };
  const onPointerUp = () => { panRef.current = null; };

  const onWheel = (e: React.WheelEvent) => {
    e.preventDefault();
    const rect = viewportRef.current?.getBoundingClientRect();
    if (!rect) return;
    const factor = e.deltaY < 0 ? 1.1 : 1 / 1.1;
    setView((v) => {
      const scale = Math.min(MAX_SCALE, Math.max(MIN_SCALE, v.scale * factor));
      const realFactor = scale / v.scale;
      // Zoom towards the cursor position.
      const cx = e.clientX - rect.left;
      const cy = e.clientY - rect.top;
      return {
        scale,
        x: cx - (cx - v.x) * realFactor,
        y: cy - (cy - v.y) * realFactor,
      };
    });
  };

  // ── node dragging (session-state layout overrides) ──

  const startDrag = (e: React.PointerEvent, node: EventTreeNode) => {
    if (e.button !== 0) return;
    e.stopPropagation(); // don't pan the canvas
    const pos = layout.positions[node.id];
    if (!pos) return;
    dragRef.current = {
      id: node.id, startX: e.clientX, startY: e.clientY,
      baseX: pos.x, baseY: pos.y, moved: false,
    };
    try { (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId); } catch { /* jsdom */ }
  };
  const moveDrag = (e: React.PointerEvent, node: EventTreeNode) => {
    const d = dragRef.current;
    if (!d || d.id !== node.id) return;
    const dx = (e.clientX - d.startX) / view.scale;
    const dy = (e.clientY - d.startY) / view.scale;
    if (!d.moved && Math.abs(dx) < 4 && Math.abs(dy) < 4) return;
    d.moved = true;
    setDragPos((prev) => ({ ...prev, [node.id]: { x: d.baseX + dx, y: d.baseY + dy } }));
  };
  const endDrag = () => {
    const d = dragRef.current;
    dragRef.current = null;
    if (d?.moved) {
      // The pointerup is followed by a click — swallow it so a drag doesn't
      // open the drawer / flip the selection.
      suppressClickRef.current = true;
      setTimeout(() => { suppressClickRef.current = false; }, 0);
    }
  };

  if (!open) return null;

  const nodes = tree?.nodes ?? [];
  const isEmpty = nodes.length === 0;
  const worldStyle: React.CSSProperties = {
    transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})`,
    width: layout.width,
    height: layout.height,
  };

  // ── 口令锁（全部重构 / 清空）──
  const lockPhrase = lockModal === 'rebuild'
    ? t('eventTree.lockPhraseRebuild')
    : t('eventTree.lockPhraseReset');
  const lockUnlocked = lockModal !== null && lockInput.trim() === lockPhrase;
  const lockTitle = lockModal === 'rebuild'
    ? t('eventTree.rebuildAll')
    : t('eventTree.reset');
  const lockWarning = lockModal === 'rebuild'
    ? t('eventTree.lockWarnRebuild')
    : t('eventTree.lockWarnReset');

  const panel = (
    <div className="nf-et-overlay" onClick={onClose}>
      <div className="nf-et" onClick={(e) => e.stopPropagation()}>
        <div className="nf-et-header">
          {/* 主操作在左（编织/重构/清空），视图开关与关闭在右 */}
          <div className="nf-et-header-left">
            <span className="nf-et-title">🌳 {t('eventTree.title')}</span>
            <button className="nf-et-btn" disabled={busy !== null || !settings.folderPath}
              onClick={handleWeave}>
              {busy === 'weave' ? t('eventTree.weaving') : t('eventTree.weave')}
            </button>
            {nodes.length > 0 && (
              <>
                <button className="nf-et-btn"
                  disabled={busy !== null}
                  onClick={() => openLock('rebuild')}>
                  {t('eventTree.rebuildAll')}
                </button>
                <button className="nf-et-btn"
                  disabled={busy !== null}
                  onClick={() => openLock('reset')}>
                  {t('eventTree.reset')}
                </button>
              </>
            )}
          </div>
          <div className="nf-et-actions">
            <button className={`nf-et-btn ${navOpen ? 'nf-et-btn-primary' : ''}`}
              onClick={() => setNavOpen((v) => !v)}
              title={t('eventTree.nav')}>☰</button>
            <button className={`nf-et-btn ${bottomPane === 'monitor' ? 'nf-et-btn-primary' : ''}`}
              onClick={() => setBottomPane((v) => (v === 'monitor' ? null : 'monitor'))}
              title={t('eventTree.monitor')}>🖥</button>
            <button className={`nf-et-btn ${bottomPane === 'records' ? 'nf-et-btn-primary' : ''}`}
              onClick={() => setBottomPane((v) => (v === 'records' ? null : 'records'))}
              title={t('eventTree.records')}>🗂</button>
            <button className="nf-et-close" onClick={onClose}>✕</button>
          </div>
        </div>

        {staleChapters.length > 0 && !isEmpty && (
          <div className="nf-et-banner">
            <span className="nf-et-banner-text">
              ⚠ {t('eventTree.staleBanner', { chapters: staleChapters.join('、') })}
            </span>
            {staleChapters.map((ci) => (
              <button key={ci} className="nf-et-btn" disabled={busy !== null}
                onClick={() => handleRebuildChapter(ci)}>
                ♻️ {t('eventTree.rebuildChapter')} {ci}
              </button>
            ))}
          </div>
        )}

        {isEmpty ? (
          <div className="nf-et-empty">
            <div className="nf-et-empty-icon">🌳</div>
            <div className="nf-et-empty-text">{t('eventTree.empty')}</div>
            <div className="nf-et-empty-hint">{t('eventTree.emptyHint')}</div>
            <button className="nf-et-btn nf-et-btn-primary" disabled={busy !== null || !settings.folderPath}
              onClick={handleWeave}>
              {busy === 'weave' ? t('eventTree.weaving') : t('eventTree.weave')}
            </button>
          </div>
        ) : (
          <div className="nf-et-main">
            {/* 文字导航：章节列表，点击居中跳转（目标章折叠则先展开） */}
            {navOpen && (
              <aside className="nf-et-nav">
                {layout.chapterCards.length === 0 ? (
                  <div className="nf-et-nav-empty">{t('eventTree.navEmpty')}</div>
                ) : layout.chapterCards.map((card) => {
                  const status = chapterStatus[String(card.chapterIndex)];
                  const folded = collapsedChapters.has(card.chapterIndex);
                  const count = chapterEventCounts.get(card.chapterIndex) ?? 0;
                  return (
                    <button key={card.chapterIndex} className="nf-et-nav-item"
                      onClick={() => jumpToChapter(card.chapterIndex)}
                      title={t('eventTree.navJumpHint')}>
                      <span className="nf-et-nav-title">
                        📖 {t('eventTree.chapter', { index: card.chapterIndex })}
                        {status?.stale && <span className="nf-et-stale-badge"> ⚠</span>}
                        {folded && <span className="nf-et-nav-folded"> ▸</span>}
                      </span>
                      <span className="nf-et-nav-name">{status?.name ?? ''}</span>
                      <span className="nf-et-nav-meta">{t('eventTree.eventCount', { count })}</span>
                    </button>
                  );
                })}
              </aside>
            )}
            <div className="nf-et-canvas" ref={viewportRef}
              onPointerDown={onPointerDown} onPointerMove={onPointerMove}
              onPointerUp={onPointerUp} onPointerLeave={onPointerUp}
              onWheel={onWheel}>
              <div className="nf-et-world" style={worldStyle}>
                <svg className="nf-et-svg" width={layout.width} height={layout.height}>
                  {layout.edges.map((e) => {
                    const a = layout.positions[e.from];
                    const b = layout.positions[e.to];
                    if (!a || !b) return null;
                    if (!e.fictional) {
                      // Axis continuation: same column, straight down.
                      const x = a.x + NODE_W / 2;
                      return (
                        <line key={e.from + '>' + e.to} x1={x} y1={a.y + NODE_H}
                          x2={x} y2={b.y}
                          className={`nf-et-edge ${e.synthetic ? 'nf-et-edge-synthetic' : ''}`} />
                      );
                    }
                    const x1 = a.x + NODE_W, y1 = a.y + NODE_H / 2;
                    const x2 = b.x, y2 = b.y + NODE_H / 2;
                    const mx = (x1 + x2) / 2;
                    return (
                      <path key={e.from + '>' + e.to}
                        d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
                        className="nf-et-edge nf-et-edge-fictional"
                        data-color={effectiveColor.get(e.to) ?? undefined} />
                    );
                  })}
                </svg>
                {layout.chapterCards.map((card) => {
                  const rec = tree?.chapters[String(card.chapterIndex)];
                  const status = chapterStatus[String(card.chapterIndex)];
                  const count = chapterEventCounts.get(card.chapterIndex) ?? 0;
                  const summary = (rec?.summary ?? '').trim();
                  const folded = collapsedChapters.has(card.chapterIndex);
                  return (
                    <div key={`ch${card.chapterIndex}`}
                      className={[
                        'nf-et-chapter-card',
                        folded ? 'nf-et-cc-collapsed' : '',
                        selectedChapter === card.chapterIndex ? 'nf-et-node-selected' : '',
                        status?.stale ? 'nf-et-node-stale' : '',
                      ].join(' ')}
                      style={{ left: card.x, top: card.y, width: NODE_W }}
                      onClick={(e) => { e.stopPropagation(); selectChapter(card.chapterIndex); }}
                      onPointerDown={(e) => e.stopPropagation()}>
                      <div className="nf-et-cc-title">
                        <span className="nf-et-cc-label">
                          📖 {t('eventTree.chapter', { index: card.chapterIndex })}
                          {status?.stale && <span className="nf-et-stale-badge"> ⚠ {t('eventTree.stale')}</span>}
                        </span>
                        <span className="nf-et-cc-btns">
                          <button className="nf-et-chip-btn"
                            onClick={(e) => { e.stopPropagation(); toggleChapterCollapse(card.chapterIndex); }}
                            title={folded ? t('eventTree.expand') : t('eventTree.collapse')}>
                            {folded ? '▸' : '▾'}
                          </button>
                          <button className="nf-et-chip-btn"
                            disabled={busy !== null}
                            onClick={(e) => { e.stopPropagation(); handleRebuildChapter(card.chapterIndex); }}
                            title={t('eventTree.rebuildChapter')}>♻️</button>
                        </span>
                      </div>
                      <div className={`nf-et-cc-summary ${summary ? '' : 'nf-et-cc-nosum'}`}>
                        {summary || t('eventTree.noSummary')}
                      </div>
                      <div className="nf-et-cc-meta">
                        {folded && <span className="nf-et-stale-badge">{t('eventTree.collapsedBadge')} · </span>}
                        {t('eventTree.eventCount', { count })}
                      </div>
                    </div>
                  );
                })}
                {nodes.map((n) => {
                  const pos = layout.positions[n.id];
                  if (!pos) return null;
                  const status = n.chapter_index != null ? chapterStatus[String(n.chapter_index)] : undefined;
                  const colorKey = n.kind === 'fictional' ? effectiveColor.get(n.id) : null;
                  return (
                    <div key={n.id}
                      className={[
                        'nf-et-node',
                        n.kind === 'fictional' ? 'nf-et-node-fictional' : 'nf-et-node-written',
                        selectedIds.includes(n.id) ? 'nf-et-node-selected' : '',
                        status?.stale ? 'nf-et-node-stale' : '',
                      ].join(' ')}
                      style={{ left: pos.x, top: pos.y, width: NODE_W }}
                      data-color={colorKey ?? undefined}
                      onClick={(e) => {
                        e.stopPropagation();
                        if (suppressClickRef.current) return; // just finished a drag
                        selectNode(n, e.ctrlKey || e.metaKey);
                      }}
                      onDoubleClick={(e) => {
                        e.stopPropagation();
                        setZoom({ type: 'node', node: n });
                      }}
                      onPointerDown={(e) => startDrag(e, n)}
                      onPointerMove={(e) => moveDrag(e, n)}
                      onPointerUp={endDrag}
                      onPointerCancel={endDrag}
                      title={n.summary}>
                      {n.kind === 'fictional' && n.branch_label && (
                        <div className="nf-et-branch-chip">◇ {n.branch_label}</div>
                      )}
                      <button className="nf-et-zoom-chip"
                        onClick={(e) => { e.stopPropagation(); setZoom({ type: 'node', node: n }); }}
                        onPointerDown={(e) => e.stopPropagation()}
                        title={t('eventTree.nodeZoom')}>⛶</button>
                      {(childrenOf.get(n.id)?.length ?? 0) > 0 && (
                        <button className={`nf-et-collapse-chip ${collapsedNodes.has(n.id) ? 'folded' : ''}`}
                          onClick={(e) => { e.stopPropagation(); toggleNodeCollapse(n.id); }}
                          onPointerDown={(e) => e.stopPropagation()}
                          title={collapsedNodes.has(n.id) ? t('eventTree.expand') : t('eventTree.collapse')}>
                          {collapsedNodes.has(n.id) ? `▸ +${descendantCount(n.id) - 1}` : '▾'}
                        </button>
                      )}
                      <div className="nf-et-node-title">{n.title}</div>
                      <div className="nf-et-node-summary">{n.summary}</div>
                    </div>
                  );
                })}
              </div>
              <div className="nf-et-zoomctl">
                <button onClick={() => setView((v) => ({ ...v, scale: Math.min(MAX_SCALE, v.scale * 1.2) }))}>＋</button>
                <button onClick={() => setView((v) => ({ ...v, scale: Math.max(MIN_SCALE, v.scale / 1.2) }))}>－</button>
                <button onClick={() => setView(DEFAULT_VIEW)} title="1:1">⺬</button>
                <button onClick={() => setDragPos({})} disabled={busy !== null}
                  title={t('eventTree.resetLayout')}>⤾</button>
                <span className="nf-et-zoom-label">{Math.round(view.scale * 100)}%</span>
              </div>
              <div className="nf-et-minimap" title={t('eventTree.minimap')}
                onPointerDown={minimapJump}
                onPointerMove={(e) => { if (e.buttons & 1) minimapJump(e); }}>
                <svg width={MM_W} height={MM_H}>
                  {layout.chapterCards.map((card) => (
                    <rect key={`m-ch${card.chapterIndex}`}
                      x={mm.ox + card.x * mm.scale} y={mm.oy + card.y * mm.scale}
                      width={Math.max(3, NODE_W * mm.scale)}
                      height={Math.max(2, CHAPTER_H * mm.scale)}
                      className="nf-et-mm-chapter" />
                  ))}
                  {nodes.map((n) => {
                    const p = layout.positions[n.id];
                    if (!p) return null;
                    return (
                      <rect key={`m-${n.id}`}
                        x={mm.ox + p.x * mm.scale} y={mm.oy + p.y * mm.scale}
                        width={Math.max(2, NODE_W * mm.scale)}
                        height={Math.max(1.5, NODE_H * mm.scale)}
                        className={n.kind === 'fictional' ? 'nf-et-mm-fictional' : 'nf-et-mm-node'} />
                    );
                  })}
                  {(() => {
                    // Default 800×600 until the ResizeObserver reports the
                    // real canvas size (first frame only in the browser).
                    const vpW = viewportSize.w || 800;
                    const vpH = viewportSize.h || 600;
                    return (
                      <rect className="nf-et-mm-viewport"
                        x={mm.ox + (-view.x / view.scale) * mm.scale}
                        y={mm.oy + (-view.y / view.scale) * mm.scale}
                        width={Math.max(2, (vpW / view.scale) * mm.scale)}
                        height={Math.max(2, (vpH / view.scale) * mm.scale)} />
                    );
                  })()}
                </svg>
              </div>
            </div>

            {singleNode ? (
              <aside className="nf-et-drawer" onClick={(e) => e.stopPropagation()}>
                <div className="nf-et-drawer-head">
                  <span className={`nf-et-kind ${singleNode.kind === 'fictional' ? 'nf-et-kind-fictional' : ''}`}>
                    {singleNode.kind === 'fictional' ? `◇ ${t('eventTree.fictional')}` : `📖 ${t('eventTree.written')}`}
                  </span>
                  {singleNode.kind === 'written' && singleNode.chapter_index != null && chapterStatus[String(singleNode.chapter_index)]?.stale && (
                    <span className="nf-et-stale-badge">⚠ {t('eventTree.stale')}</span>
                  )}
                  <button className="nf-et-close" onClick={clearSelection}>←</button>
                </div>
                {singleNode.anchor_text && (
                  <div className="nf-et-anchor">
                    <span className="nf-et-anchor-label">⚓ {t('eventTree.anchorLabel')}</span>
                    <span className="nf-et-anchor-text">{singleNode.anchor_text}</span>
                    {singleNode.anchor_start != null && (
                      <span className="nf-et-anchor-offset">
                        {t('eventTree.anchorOffset', {
                          start: singleNode.anchor_start, end: singleNode.anchor_end,
                        })}
                      </span>
                    )}
                  </div>
                )}
                <label className="nf-et-field">{t('eventTree.editTitle')}
                  <input value={editTitle} onChange={(e) => setEditTitle(e.target.value)} />
                </label>
                {singleNode.kind === 'fictional' && singleNode.branch_label != null && (
                  <label className="nf-et-field">{t('eventTree.branchLabel')}
                    <input value={editBranchLabel} maxLength={24}
                      onChange={(e) => setEditBranchLabel(e.target.value)} />
                  </label>
                )}
                <label className="nf-et-field">{t('eventTree.editSummary')}
                  <textarea value={editSummary} rows={4}
                    onChange={(e) => setEditSummary(e.target.value)} />
                </label>
                <button className="nf-et-btn nf-et-btn-primary"
                  disabled={busy !== null
                    || (editTitle === singleNode.title
                      && editSummary === singleNode.summary
                      && (singleNode.branch_label == null
                        || editBranchLabel === (singleNode.branch_label ?? '')))}
                  onClick={handleSave}>
                  {busy === 'save' ? t('eventTree.saving') : t('eventTree.save')}
                </button>

                {singleNode.kind === 'fictional' && (
                  <div className="nf-et-field">
                    <span className="nf-et-color-label">{t('eventTree.colorLabel')}</span>
                    <div className="nf-et-swatches">
                      {NODE_COLORS.map((c) => (
                        <button key={c}
                          className={`nf-et-swatch nf-et-sw-${c} ${singleNode.color === c ? 'active' : ''}`}
                          disabled={busy !== null} title={t(`eventTree.color_${c}`)}
                          onClick={() => handleSetColor(c)} />
                      ))}
                      <button className={`nf-et-swatch nf-et-swatch-none ${!singleNode.color ? 'active' : ''}`}
                        disabled={busy !== null} title={t('eventTree.colorNone')}
                        onClick={() => handleSetColor('')}>✕</button>
                    </div>
                  </div>
                )}

                {singleNode.kind === 'fictional' && singleNode.draft && (
                  <div className="nf-et-draft">
                    <div className="nf-et-draft-head">
                      <span>📜 {t('eventTree.draftSection')}</span>
                      <span className="nf-et-draft-btns">
                        <button className="nf-et-btn" onClick={handleViewDraft}>
                          {t('eventTree.draftView')}
                        </button>
                        {singleNode.draft_file && onOpenFile && (
                          <button className="nf-et-btn" onClick={handleJumpDraft}>
                            {t('eventTree.draftJump')}
                          </button>
                        )}
                        <button className="nf-et-btn" onClick={handleCopyDraft}>
                          {t('eventTree.draftCopy')}
                        </button>
                      </span>
                    </div>
                    <div className="nf-et-draft-body">{singleNode.draft}</div>
                    {singleNode.draft_file && (
                      <div className="nf-et-draft-file" title={singleNode.draft_file}>
                        🗂 {t('eventTree.draftFileLabel')} · {draftFileName}
                      </div>
                    )}
                  </div>
                )}

                <div className="nf-et-spec">
                  <label className="nf-et-field">
                    {t('eventTree.countLabel')}：<span className="nf-et-count">{specCount}</span>
                    <input type="range" min={1} max={10} step={1} value={specCount}
                      onChange={(e) => setSpecCount(Number(e.target.value))} />
                  </label>
                  <label className="nf-et-field">
                    {t('eventTree.directionLabel')}
                    <input value={specDirection} maxLength={200}
                      placeholder={t('eventTree.directionPlaceholder')}
                      onChange={(e) => setSpecDirection(e.target.value)} />
                  </label>
                  <label className="nf-et-check">
                    <input type="checkbox" checked={specDraft}
                      onChange={(e) => setSpecDraft(e.target.checked)} />
                    📜 {t('eventTree.draftToggle')}
                  </label>
                  {specDraft && (
                    <label className="nf-et-field">
                      {t('eventTree.draftChars')}：<span className="nf-et-count">{specDraftChars}</span>
                      <input type="range" min={100} max={20000} step={100} value={specDraftChars}
                        onChange={(e) => setSpecDraftChars(Number(e.target.value))} />
                    </label>
                  )}
                  <button className="nf-et-btn" disabled={busy !== null}
                    onClick={() => handleSpeculate('new_branch')}>
                    {busy === 'speculate' ? t('eventTree.speculating') : `🔮 ${t('eventTree.specFrom')}`}
                  </button>
                  {isFictionalTail && (
                    <button className="nf-et-btn" disabled={busy !== null}
                      onClick={() => handleSpeculate('append')}>
                      {busy === 'speculate' ? t('eventTree.speculating') : `⏭ ${t('eventTree.specExtend')}`}
                    </button>
                  )}
                </div>

                <div className="nf-et-spec">
                  <div className="nf-et-spec-title">➕ {t('eventTree.addNode')}</div>
                  <label className="nf-et-field">{t('eventTree.addNodeTitle')}
                    <input value={newTitle} maxLength={60}
                      placeholder={t('eventTree.addNodeHint')}
                      onChange={(e) => setNewTitle(e.target.value)} />
                  </label>
                  <label className="nf-et-field">{t('eventTree.editSummary')}
                    <textarea value={newSummary} rows={2} maxLength={400}
                      onChange={(e) => setNewSummary(e.target.value)} />
                  </label>
                  <button className="nf-et-btn" disabled={busy !== null || !newTitle.trim()}
                    onClick={handleCreateNode}>
                    {busy === 'save' ? t('eventTree.saving') : t('eventTree.addNodeBtn')}
                  </button>
                  <div className="nf-et-drawer-note">{t('eventTree.addNodeNote')}</div>
                </div>

                {singleNode.kind === 'fictional' && (
                  <button className={`nf-et-btn nf-et-btn-danger ${deleteStep === 1 ? 'nf-et-btn-danger-solid' : ''}`}
                    disabled={busy !== null} onClick={handleDeleteSelection}>
                    {deleteStep === 0
                      ? (singleNode.branch_label
                          ? `🗑 ${t('eventTree.branchDelete', { count: descendantCount(singleNode.id) })}`
                          : `🗑 ${t('eventTree.nodeDeleteDesc', { count: descendantCount(singleNode.id) })}`)
                      : t('eventTree.deleteConfirmCount', { count: descendantCount(singleNode.id) })}
                  </button>
                )}
                <div className="nf-et-drawer-note">{t('eventTree.fictionNote')}</div>
              </aside>
            ) : multiIds.length > 1 ? (
              <aside className="nf-et-drawer" onClick={(e) => e.stopPropagation()}>
                <div className="nf-et-drawer-head">
                  <span className="nf-et-kind">☑ {t('eventTree.batchSelected', { count: multiIds.length })}</span>
                  <button className="nf-et-close" onClick={clearSelection}>←</button>
                </div>
                {multiFictionalIds.length > 0 ? (
                  <button className={`nf-et-btn nf-et-btn-danger ${deleteStep === 1 ? 'nf-et-btn-danger-solid' : ''}`}
                    disabled={busy !== null} onClick={handleDeleteSelection}>
                    {deleteStep === 0
                      ? `🗑 ${t('eventTree.batchDelete', { count: multiFictionalIds.length })}`
                      : t('eventTree.deleteConfirmCount', { count: multiFictionalIds.length })}
                  </button>
                ) : (
                  <div className="nf-et-drawer-note">{t('eventTree.batchNoFictional')}</div>
                )}
                <button className="nf-et-btn" onClick={clearSelection}>
                  {t('eventTree.batchClear')}
                </button>
                <div className="nf-et-drawer-note">{t('eventTree.batchNote')}</div>
              </aside>
            ) : selectedChapter != null && (
              <aside className="nf-et-drawer" onClick={(e) => e.stopPropagation()}>
                <div className="nf-et-drawer-head">
                  <span className="nf-et-kind">
                    📖 {t('eventTree.chapter', { index: selectedChapter })}
                  </span>
                  {chapterStatus[String(selectedChapter)]?.stale && (
                    <span className="nf-et-stale-badge">⚠ {t('eventTree.stale')}</span>
                  )}
                  <button className="nf-et-close" onClick={() => setSelectedChapter(null)}>←</button>
                </div>
                <div className="nf-et-cc-filename">
                  {chapterRecord?.name ?? chapterStatus[String(selectedChapter)]?.name ?? ''}
                </div>
                <label className="nf-et-field">{t('eventTree.chapterSummary')}
                  <textarea value={editChapterSummary} rows={5}
                    onChange={(e) => setEditChapterSummary(e.target.value)} />
                </label>
                <button className="nf-et-btn nf-et-btn-primary"
                  disabled={busy !== null || editChapterSummary === (chapterRecord?.summary ?? '')}
                  onClick={handleSaveChapter}>
                  {busy === 'save' ? t('eventTree.saving') : t('eventTree.save')}
                </button>
                <button className="nf-et-btn" disabled={busy !== null}
                  onClick={() => handleRebuildChapter(selectedChapter)}>
                  ♻️ {t('eventTree.rebuildChapter')}
                </button>
                <div className="nf-et-drawer-note">
                  {t('eventTree.eventCount', { count: chapterEventCounts.get(selectedChapter) ?? 0 })}
                </div>
                <div className="nf-et-drawer-note">{t('eventTree.chapterNote')}</div>
              </aside>
            )}
          </div>
        )}

        {bottomPane && (
          <div className="nf-et-monitor">
            <div className="nf-et-monitor-head">
              <button className={`nf-et-pane-tab ${bottomPane === 'monitor' ? 'active' : ''}`}
                onClick={() => setBottomPane('monitor')}>🖥 {t('eventTree.monitor')}</button>
              <button className={`nf-et-pane-tab ${bottomPane === 'records' ? 'active' : ''}`}
                onClick={() => setBottomPane('records')}>🗂 {t('eventTree.records')}</button>
              {bottomPane === 'monitor' && (
                <button className="nf-et-mon-clear" onClick={() => setMonitor([])}>
                  {t('eventTree.monClear')}
                </button>
              )}
              <button className="nf-et-close" onClick={() => setBottomPane(null)}>✕</button>
            </div>
            {bottomPane === 'monitor' ? (
              <div className="nf-et-monitor-body" ref={monitorRef}>
                {monitor.length === 0 && (
                  <div className="nf-et-mon-line nf-et-mon-empty">{t('eventTree.monEmpty')}</div>
                )}
                {monitor.map((entry) => (
                  <div key={entry.key} className={`nf-et-mon-line nf-et-mon-${entry.kind}`}>
                    {entry.label && <span className="nf-et-mon-label">{entry.label} </span>}
                    {entry.text}
                  </div>
                ))}
              </div>
            ) : (
              <div className="nf-et-records-body">
                <div className="nf-et-records-tabs">
                  <button className={`nf-et-pane-tab ${recordsKind === 'weave' ? 'active' : ''}`}
                    onClick={() => setRecordsKind('weave')}>{t('eventTree.recordsWeave')}</button>
                  <button className={`nf-et-pane-tab ${recordsKind === 'speculate' ? 'active' : ''}`}
                    onClick={() => setRecordsKind('speculate')}>{t('eventTree.recordsSpeculate')}</button>
                </div>
                {records.length === 0 ? (
                  <div className="nf-et-mon-line nf-et-mon-empty">{t('eventTree.recordsEmpty')}</div>
                ) : records.map((r) => (
                  <div key={r.name} className="nf-et-record-item">
                    <div className="nf-et-record-info">
                      <div className="nf-et-record-name">{r.name.replace(/\.md$/, '')}</div>
                      {r.preview && <div className="nf-et-record-preview">{r.preview}</div>}
                    </div>
                    <button className="nf-et-btn" disabled={busy !== null}
                      onClick={() => handleRestore(r.name)}>
                      {t('eventTree.restore')}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Enlarged viewer (节点放大 / 草稿全文) — above everything in the
            panel; the capture-phase Esc closes it before the panel itself. */}
        {zoom && (
          <div className="nf-et-zoom-overlay" onClick={() => setZoom(null)}>
            <div className="nf-et-zoom" onClick={(e) => e.stopPropagation()}>
              <div className="nf-et-zoom-head">
                <span className="nf-et-zoom-label">
                  {zoom.type === 'node'
                    ? (zoom.node.kind === 'fictional'
                        ? `◇ ${t('eventTree.fictional')}`
                        : `📖 ${t('eventTree.written')}`)
                    : `📜 ${t('eventTree.draftSection')}`}
                  {zoom.type === 'node' && zoom.node.branch_label && ` · ◇ ${zoom.node.branch_label}`}
                </span>
                <span className="nf-et-zoom-title">
                  {zoom.type === 'node' ? zoom.node.title : zoom.title}
                </span>
                <button className="nf-et-close" onClick={() => setZoom(null)}>✕</button>
              </div>
              <div className="nf-et-zoom-body">
                {zoom.type === 'node' && zoom.node.anchor_text && (
                  <div className="nf-et-zoom-anchor">⚓ {t('eventTree.anchorLabel')}：{zoom.node.anchor_text}</div>
                )}
                <div className="nf-et-zoom-text">
                  {zoom.type === 'node' ? (zoom.node.summary || t('eventTree.noSummary')) : zoom.content}
                </div>
                {zoom.type === 'node' && zoom.node.draft && (
                  <div className="nf-et-zoom-draft">
                    <div className="nf-et-zoom-draft-head">📜 {t('eventTree.draftSection')}</div>
                    <div className="nf-et-zoom-text">{zoom.node.draft}</div>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* 口令锁（全部重构 / 清空）：逐字输入口令才解锁执行 */}
        {lockModal && (
          <div className="nf-et-lock-overlay" onClick={() => setLockModal(null)}>
            <div className="nf-et-lock" onClick={(e) => e.stopPropagation()}>
              <div className="nf-et-lock-head">🔒 {lockTitle}</div>
              <p className="nf-et-lock-warn">{lockWarning}</p>
              <p className="nf-et-lock-hint">
                {t('eventTree.lockPrompt', { phrase: lockPhrase })}
              </p>
              <input className="nf-et-lock-input" value={lockInput} autoFocus
                placeholder={lockPhrase} spellCheck={false}
                onChange={(e) => setLockInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && lockUnlocked) confirmLock();
                }} />
              <div className="nf-et-lock-btns">
                <button className="nf-et-btn" onClick={() => setLockModal(null)}>
                  {t('eventTree.lockCancel')}
                </button>
                <button className="nf-et-btn nf-et-btn-danger-solid"
                  disabled={!lockUnlocked || busy !== null}
                  onClick={confirmLock}>
                  {t('eventTree.lockConfirm')}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );

  return createPortal(panel, document.body);
}
