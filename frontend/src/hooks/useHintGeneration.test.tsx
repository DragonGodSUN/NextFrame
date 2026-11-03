/**
 * Tests for useHintGeneration — the three-mode F2 dispatch logic.
 *
 * These focus on the *dispatch contract* (which mode calls which backend
 * path, the loading guard, and the empty-context early return) rather than
 * streaming internals, which are exercised by the backend LLMClient tests.
 */

import { describe, it, expect, beforeEach, vi, afterEach } from 'vitest';
import { renderHook, act, waitFor } from '@testing-library/react';
import { useEffect } from 'react';
import { useHintGeneration, type EditorMode } from './useHintGeneration';
import { AppProvider, useDispatch, DEFAULT_SETTINGS, type AppSettings } from '../context/AppContext';
import type { UseEditorResult } from './useEditor';
import type { FileInfo } from '@nextframe/shared';

// ── Helpers ──

function mockEditor(overrides: Partial<UseEditorResult> = {}): UseEditorResult {
  const text = overrides.editorText ?? '前文内容较长的一段';
  return {
    editorText: text,
    setEditorText: vi.fn(),
    // selectionEnd aligned to text length so the "no selection → slice(0, end)"
    // path yields the full context (matches a cursor at end of document).
    editorRef: { current: { selectionStart: text.length, selectionEnd: text.length } as any },
    currentFile: null,
    setCurrentFile: vi.fn(),
    dirty: false,
    setDirty: vi.fn(),
    fontSize: 16,
    setFontSize: vi.fn(),
    handleEditorChange: vi.fn(),
    charCount: 8,
    ...overrides,
  };
}

function makeWrapper(settingsOverrides: Partial<AppSettings> = {}) {
  const settings = { ...DEFAULT_SETTINGS, backendUrl: 'http://mock:8001', folderPath: 'C:\\novel', hintStreaming: false, ...settingsOverrides };
  // AppProvider doesn't accept initial settings, so we just render it and
  // patch dispatch payloads via the hook's own useApp. For tests that need
  // specific settings, we rely on the hook reading useApp inside AppProvider.
  // DEFAULT_SETTINGS already has backendUrl=loadBackendUrl(); we override
  // backend to a dummy by pre-setting localStorage before mount.
  localStorage.setItem('nextframe-settings', JSON.stringify({
    backendUrl: settings.backendUrl,
    projects: settings.folderPath ? {
      [settings.folderPath]: { draftWordCount: settings.draftWordCount, hintWordCount: settings.hintWordCount, temperature: settings.temperature, showConfirm: settings.showConfirm, lastOpened: 1 },
    } : {},
  }));
  return { wrapper: ({ children }: any) => <AppProvider>{children}</AppProvider>, settings };
}

/** Patch AppSettings after mount (AppProvider takes no initial-state props). */
function SettingsPatcher({ patch }: { patch: Partial<AppSettings> }) {
  const dispatch = useDispatch();
  useEffect(() => { dispatch({ type: 'SETTINGS_UPDATE', payload: patch }); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

function makeWrapperWithSettings(patch: Partial<AppSettings>) {
  return {
    wrapper: ({ children }: any) => (
      <AppProvider>
        <SettingsPatcher patch={patch} />
        {children}
      </AppProvider>
    ),
  };
}

function mockFetchResponse(body: any, ok = true) {
  const resp: any = {
    ok,
    status: ok ? 200 : 500,
    json: async () => body,
    text: async () => JSON.stringify(body),
    body: { getReader: () => ({ read: async () => ({ done: true, value: undefined }) }) },
  };
  return vi.fn().mockResolvedValue(resp as any);
}

const A_FILE: FileInfo = { name: '00001_一.md', stem: '00001_一', path: 'C:\\novel\\00001_一.md', index: 1, char_count: 5, size_bytes: 20, modified: 'x' };

beforeEach(() => {
  localStorage.clear();
  (globalThis as any).fetch = vi.fn();
});
afterEach(() => {
  vi.restoreAllMocks();
});

// ── Dispatch: hint mode ──

describe('useHintGeneration: hint mode', () => {
  it('returns early with empty hint when context too short', async () => {
    const editor = mockEditor({ editorText: 'a' }); // 1 char < 2 threshold
    const { result } = renderHook(
      ({ mode, saveFile }: any) => useHintGeneration(editor, saveFile ?? (() => Promise.resolve(true)), mode),
      {
        wrapper: makeWrapper().wrapper,
        initialProps: { mode: 'hint' as EditorMode, saveFile: () => Promise.resolve(true) },
      },
    );

    await act(async () => { await result.current.trigger(); });
    await waitFor(() => expect(result.current.hintLoading).toBe(false));

    expect(result.current.hintText).toBe('hintCard.empty');
    expect((globalThis as any).fetch).not.toHaveBeenCalled();
  });

  it('calls client.hint (non-streaming) for sufficient context', async () => {
    const editor = mockEditor({ editorText: '一段足够长的上下文文字' });
    (globalThis as any).fetch = mockFetchResponse({
      hint_text: '下一段剧情',
      reasoning_text: '',
      tokens_used: 10,
      cache_hit_tokens: 0,
      cache_miss_tokens: 0,
    });

    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      {
        wrapper: makeWrapper().wrapper,
        initialProps: { mode: 'hint' as EditorMode },
      },
    );

    await act(async () => { await result.current.trigger(); });
    await waitFor(() => expect(result.current.hintLoading).toBe(false));

    // Dispatch contract: non-empty hint context reaches the backend once.
    expect((globalThis as any).fetch).toHaveBeenCalledTimes(1);
  });
});

// ── Dispatch: memory mode guards ──

describe('useHintGeneration: memory mode guards', () => {
  it('toasts (noFolder) when folderPath missing', async () => {
    const editor = mockEditor();
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      {
        wrapper: makeWrapper({ folderPath: '' }).wrapper,
        initialProps: { mode: 'memory' as EditorMode },
      },
    );

    await act(async () => { await result.current.trigger(); });
    // No fetch should have happened — guard fired before any network call.
    expect((globalThis as any).fetch).not.toHaveBeenCalled();
  });

  it('toasts (noFile) when no currentFile', async () => {
    const editor = mockEditor({ currentFile: null });
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      {
        wrapper: makeWrapper({ folderPath: 'C:\\novel' }).wrapper,
        initialProps: { mode: 'memory' as EditorMode },
      },
    );

    await act(async () => { await result.current.trigger(); });
    expect((globalThis as any).fetch).not.toHaveBeenCalled();
  });
});

// ── Dispatch: draft mode ──

describe('useHintGeneration: draft mode', () => {
  it('does not call backend when no project folder is open', async () => {
    const editor = mockEditor();
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      {
        wrapper: makeWrapper({ folderPath: '' }).wrapper,
        initialProps: { mode: 'draft' as EditorMode },
      },
    );

    await act(async () => { await result.current.trigger(); });
    expect((globalThis as any).fetch).not.toHaveBeenCalled();
  });
});

// ── Dispatch: guide mode ──

describe('useHintGeneration: guide mode', () => {
  it('returns early with guidance empty text when context too short (cursor flavor)', async () => {
    const editor = mockEditor({ editorText: 'a' }); // 1 char < 2 threshold
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      {
        wrapper: makeWrapper().wrapper,
        initialProps: { mode: 'guide' as EditorMode },
      },
    );

    await act(async () => { await result.current.trigger(); });
    await waitFor(() => expect(result.current.hintLoading).toBe(false));

    expect(result.current.hintText).toBe('guideCard.empty');
    expect((globalThis as any).fetch).not.toHaveBeenCalled();
  });

  it('calls the guidance endpoint (cursor flavor, non-streaming)', async () => {
    const editor = mockEditor({ editorText: '一段足够长的上下文文字' });
    const fetchMock = mockFetchResponse({
      hint_text: '1. 建议一\n2. 建议二',
      reasoning_text: '',
      tokens_used: 10,
      cache_hit_tokens: 0,
      cache_miss_tokens: 0,
    });
    (globalThis as any).fetch = fetchMock;

    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      {
        wrapper: makeWrapper().wrapper,
        initialProps: { mode: 'guide' as EditorMode },
      },
    );

    await act(async () => { await result.current.trigger(); });
    await waitFor(() => expect(result.current.hintLoading).toBe(false));

    // Dispatch contract: exactly one call, to the guidance endpoint (not memory).
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const url = String(fetchMock.mock.calls[0][0]);
    expect(url).toContain('/api/hint/guidance');
    expect(url).not.toContain('/memory');
  });

  it('routes to the memory endpoint when guideContextMode is memory', async () => {
    const editor = mockEditor({ editorText: 'x', currentFile: A_FILE });
    const fetchMock = mockFetchResponse({
      hint_text: '1. 建议',
      reasoning_text: '',
      tokens_used: 5,
      cache_hit_tokens: 0,
      cache_miss_tokens: 0,
    });
    (globalThis as any).fetch = fetchMock;

    const { wrapper } = makeWrapperWithSettings({ guideContextMode: 'memory', folderPath: 'C:\\novel' });
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      { wrapper, initialProps: { mode: 'guide' as EditorMode } },
    );

    await act(async () => { await result.current.trigger(); });
    await waitFor(() => expect(result.current.hintLoading).toBe(false));

    expect(String(fetchMock.mock.calls[0][0])).toContain('/api/hint/guidance/memory');
  });

  it('guards (no backend call) in memory flavor when folder missing', async () => {
    const editor = mockEditor({ currentFile: A_FILE });
    const { wrapper } = makeWrapperWithSettings({ guideContextMode: 'memory' }); // folderPath stays ''
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      { wrapper, initialProps: { mode: 'guide' as EditorMode } },
    );

    await act(async () => { await result.current.trigger(); });
    expect((globalThis as any).fetch).not.toHaveBeenCalled();
  });
});

// ── Loading guard ──

describe('useHintGeneration: debounce / loading guard', () => {
  it('does not trigger a second time while loading', async () => {
    const editor = mockEditor({ editorText: '一段足够长的上下文文字' });
    (globalThis as any).fetch = mockFetchResponse({
      hint_text: 'x', reasoning_text: '', tokens_used: 1, cache_hit_tokens: 0, cache_miss_tokens: 0,
    });

    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      {
        wrapper: makeWrapper().wrapper,
        initialProps: { mode: 'hint' as EditorMode },
      },
    );

    // Fire first trigger and don't await — immediately fire a second.
    await act(async () => {
      result.current.trigger(); // not awaited
      await result.current.trigger(); // second call should be guarded
    });
    // Even after both return, only one fetch occurred (guard + debounce).
    expect((globalThis as any).fetch).toHaveBeenCalledTimes(1);
  });
});

// ── Hint context cap (hintContextLimit) ──

describe('useHintGeneration: hint context cap', () => {
  const OVER_TEXT = '前'.repeat(600); // no sentence enders → hard cut when truncating

  function overLimitFetchMock() {
    return mockFetchResponse({
      hint_text: '续写内容',
      reasoning_text: '',
      tokens_used: 10,
      cache_hit_tokens: 0,
      cache_miss_tokens: 0,
    });
  }

  it('warns (no backend call) when context exceeds the cap', async () => {
    const editor = mockEditor({ editorText: OVER_TEXT });
    (globalThis as any).fetch = overLimitFetchMock();
    const { wrapper } = makeWrapperWithSettings({ hintContextLimit: 500 });
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      { wrapper, initialProps: { mode: 'hint' as EditorMode } },
    );

    await act(async () => { await result.current.trigger(); });

    expect(result.current.contextWarning).toEqual({ actual: 600, limit: 500 });
    expect((globalThis as any).fetch).not.toHaveBeenCalled();
  });

  it('resolve(truncate) sends a boundary-aligned context within the cap', async () => {
    const editor = mockEditor({ editorText: OVER_TEXT });
    const fetchMock = overLimitFetchMock();
    (globalThis as any).fetch = fetchMock;
    const { wrapper } = makeWrapperWithSettings({ hintContextLimit: 500 });
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      { wrapper, initialProps: { mode: 'hint' as EditorMode } },
    );

    await act(async () => { await result.current.trigger(); });
    await act(async () => { result.current.resolveContextWarning('truncate'); });
    await waitFor(() => expect(result.current.hintLoading).toBe(false));

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.context.length).toBe(500); // hard cut: no boundary in the window
    expect(result.current.contextWarning).toBeNull();
  });

  it('resolve(full) sends the entire context', async () => {
    const editor = mockEditor({ editorText: OVER_TEXT });
    const fetchMock = overLimitFetchMock();
    (globalThis as any).fetch = fetchMock;
    const { wrapper } = makeWrapperWithSettings({ hintContextLimit: 500 });
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      { wrapper, initialProps: { mode: 'hint' as EditorMode } },
    );

    await act(async () => { await result.current.trigger(); });
    await act(async () => { result.current.resolveContextWarning('full'); });
    await waitFor(() => expect(result.current.hintLoading).toBe(false));

    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.context.length).toBe(600);
  });

  it('resolve(cancel) aborts without a backend call', async () => {
    const editor = mockEditor({ editorText: OVER_TEXT });
    (globalThis as any).fetch = overLimitFetchMock();
    const { wrapper } = makeWrapperWithSettings({ hintContextLimit: 500 });
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      { wrapper, initialProps: { mode: 'hint' as EditorMode } },
    );

    await act(async () => { await result.current.trigger(); });
    await act(async () => { result.current.resolveContextWarning('cancel'); });

    expect((globalThis as any).fetch).not.toHaveBeenCalled();
    expect(result.current.contextWarning).toBeNull();
  });

  it('does not warn when the context is within the cap', async () => {
    const editor = mockEditor({ editorText: '一段足够长的上下文文字' });
    const fetchMock = overLimitFetchMock();
    (globalThis as any).fetch = fetchMock;
    const { wrapper } = makeWrapperWithSettings({ hintContextLimit: 500 });
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      { wrapper, initialProps: { mode: 'hint' as EditorMode } },
    );

    await act(async () => { await result.current.trigger(); });
    await waitFor(() => expect(result.current.hintLoading).toBe(false));

    expect(result.current.contextWarning).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

// ── dismissHint ──

describe('useHintGeneration: dismissHint', () => {
  it('clears hint text and reasoning', async () => {
    const editor = mockEditor({ editorText: '一段足够长的上下文文字' });
    (globalThis as any).fetch = mockFetchResponse({
      hint_text: '提示', reasoning_text: '', tokens_used: 1, cache_hit_tokens: 0, cache_miss_tokens: 0,
    });
    const { result } = renderHook(
      ({ mode }: any) => useHintGeneration(editor, () => Promise.resolve(true), mode),
      {
        wrapper: makeWrapper().wrapper,
        initialProps: { mode: 'hint' as EditorMode },
      },
    );

    await act(async () => { await result.current.trigger(); });
    await waitFor(() => expect(result.current.hintLoading).toBe(false));
    expect(result.current.hintText || result.current.hintReasoning).not.toBe('');

    act(() => result.current.dismissHint());
    expect(result.current.hintText).toBe('');
    expect(result.current.hintReasoning).toBe('');
  });
});