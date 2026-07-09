import { describe, it, expect } from 'vitest';
import { reducer, DEFAULT_SETTINGS, type AppState } from './AppContext';
import type { ScanResponse } from '@nextframe/shared';

function baseState(overrides: Partial<AppState> = {}): AppState {
  return {
    settings: { ...DEFAULT_SETTINGS },
    theme: 'light',
    focusMode: false,
    scanResult: null,
    confirmOpen: false,
    generating: false,
    draftProgress: '',
    draftReasoningProgress: '',
    lastError: null,
    toast: null,
    ...overrides,
  };
}

// ── SETTINGS actions ──

describe('reducer: SETTINGS_UPDATE', () => {
  it('merges payload into settings', () => {
    const s = reducer(baseState(), { type: 'SETTINGS_UPDATE', payload: { temperature: 1.5 } });
    expect(s.settings.temperature).toBe(1.5);
    // other fields preserved
    expect(s.settings.draftWordCount).toBe(DEFAULT_SETTINGS.draftWordCount);
  });

  it('merges multiple fields', () => {
    const s = reducer(baseState(), {
      type: 'SETTINGS_UPDATE',
      payload: { draftWordCount: 5000, hintWordCount: 200, folderPath: 'C:\\x' },
    });
    expect(s.settings.draftWordCount).toBe(5000);
    expect(s.settings.hintWordCount).toBe(200);
    expect(s.settings.folderPath).toBe('C:\\x');
  });

  it('does not mutate the original state', () => {
    const original = baseState();
    reducer(original, { type: 'SETTINGS_UPDATE', payload: { temperature: 1.0 } });
    expect(original.settings.temperature).toBe(DEFAULT_SETTINGS.temperature);
  });
});

describe('reducer: SETTINGS_REPLACE', () => {
  it('replaces settings wholesale', () => {
    const newSettings = { ...DEFAULT_SETTINGS, draftWordCount: 9999, folderPath: 'C:\\new' };
    const s = reducer(baseState(), { type: 'SETTINGS_REPLACE', payload: newSettings });
    expect(s.settings).toEqual(newSettings);
    expect(s.settings.draftWordCount).toBe(9999);
  });
});

// ── Generation state machine ──

describe('reducer: GENERATING_START / END', () => {
  it('START sets generating and clears progress/error', () => {
    const s = reducer(
      baseState({ draftProgress: 'old', draftReasoningProgress: 'old r', lastError: 'err' }),
      { type: 'GENERATING_START' },
    );
    expect(s.generating).toBe(true);
    expect(s.draftProgress).toBe('');
    expect(s.draftReasoningProgress).toBe('');
    expect(s.lastError).toBeNull();
  });

  it('END clears generating', () => {
    const s = reducer(baseState({ generating: true }), { type: 'GENERATING_END' });
    expect(s.generating).toBe(false);
  });
});

describe('reducer: DRAFT_PROGRESS', () => {
  it('updates progress text and reasoning', () => {
    const s = reducer(baseState(), {
      type: 'DRAFT_PROGRESS',
      payload: { text: 'partial', reasoning: 'thinking' },
    });
    expect(s.draftProgress).toBe('partial');
    expect(s.draftReasoningProgress).toBe('thinking');
  });
});

// ── Confirm modal ──

describe('reducer: CONFIRM_OPEN / CLOSE', () => {
  it('OPEN sets confirmOpen', () => {
    expect(reducer(baseState(), { type: 'CONFIRM_OPEN' }).confirmOpen).toBe(true);
  });
  it('CLOSE clears confirmOpen', () => {
    expect(reducer(baseState({ confirmOpen: true }), { type: 'CONFIRM_CLOSE' }).confirmOpen).toBe(false);
  });
});

// ── SCAN_RESULT ──

describe('reducer: SCAN_RESULT', () => {
  it('stores scan result', () => {
    const scan: ScanResponse = {
      status: 'ok', chapters: [], total_words: 0, total_tokens: 0,
      chapter_count: 0, exceeded: false, limit: 1_000_000,
      invalid_files: [], has_invalid_files: false,
    };
    const s = reducer(baseState(), { type: 'SCAN_RESULT', payload: scan });
    expect(s.scanResult).toBe(scan);
  });
});

// ── Toast / error / theme / focus ──

describe('reducer: SET_TOAST / SET_ERROR / THEME_TOGGLE / FOCUS_TOGGLE', () => {
  it('SET_TOAST stores string toast', () => {
    expect(reducer(baseState(), { type: 'SET_TOAST', payload: 'hi' }).toast).toBe('hi');
  });
  it('SET_TOAST stores i18n key object', () => {
    const s = reducer(baseState(), { type: 'SET_TOAST', payload: { key: 'hintCard.error' } });
    expect(s.toast).toEqual({ key: 'hintCard.error' });
  });
  it('SET_TOAST clears with null', () => {
    expect(reducer(baseState({ toast: 'x' }), { type: 'SET_TOAST', payload: null }).toast).toBeNull();
  });
  it('SET_ERROR stores error', () => {
    expect(reducer(baseState(), { type: 'SET_ERROR', payload: 'boom' }).lastError).toBe('boom');
  });
  it('THEME_TOGGLE flips theme', () => {
    expect(reducer(baseState({ theme: 'light' }), { type: 'THEME_TOGGLE' }).theme).toBe('dark');
    expect(reducer(baseState({ theme: 'dark' }), { type: 'THEME_TOGGLE' }).theme).toBe('light');
  });
  it('FOCUS_TOGGLE flips focusMode', () => {
    expect(reducer(baseState({ focusMode: false }), { type: 'FOCUS_TOGGLE' }).focusMode).toBe(true);
    expect(reducer(baseState({ focusMode: true }), { type: 'FOCUS_TOGGLE' }).focusMode).toBe(false);
  });
});