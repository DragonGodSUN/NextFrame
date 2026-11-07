import { describe, it, expect, beforeEach } from 'vitest';
import {
  loadBackendUrl,
  saveBackendUrl,
  loadGlobalConfig,
  saveGlobalConfig,
  loadProjectConfig,
  saveProjectConfig,
  touchProject,
  getRecentProjects,
  removeProject,
} from './projectStore';

// localStorage is reset by setup.ts beforeEach, so each test starts clean.

// ── backendUrl (global, not per-project) ──

describe('backendUrl / global config', () => {
  it('defaults to 8001 when unset', () => {
    expect(loadBackendUrl()).toBe('http://127.0.0.1:8001');
  });

  it('persists backendUrl after save', () => {
    saveBackendUrl('http://192.168.1.1:9000');
    expect(loadBackendUrl()).toBe('http://192.168.1.1:9000');
  });

  it('loads global defaults for newly persisted fields', () => {
    expect(loadGlobalConfig()).toEqual({
      backendUrl: 'http://127.0.0.1:8001',
      shortcutKey: 'F2',
      hintStreaming: true,
      autoSaveIntervalMin: 10,
    });
  });

  it('saveGlobalConfig patches fields and preserves backendUrl', () => {
    saveBackendUrl('http://keep:1');
    saveGlobalConfig({ shortcutKey: 'F4', hintStreaming: false, autoSaveIntervalMin: 3 });
    expect(loadGlobalConfig()).toEqual({
      backendUrl: 'http://keep:1',
      shortcutKey: 'F4',
      hintStreaming: false,
      autoSaveIntervalMin: 3,
    });
  });
});

// ── loadProjectConfig / saveProjectConfig ──

describe('loadProjectConfig', () => {
  it('returns defaults for unknown project', () => {
    const cfg = loadProjectConfig('C:\\novel\\A');
    expect(cfg.draftWordCount).toBe(3000);
    expect(cfg.hintWordCount).toBe(100);
    expect(cfg.temperature).toBe(1.2);
    expect(cfg.showConfirm).toBe(true);
    expect(cfg.backupIntervalMin).toBe(30);
    expect(cfg.backupCount).toBe(10);
    expect(cfg.memoryContextMode).toBe('end');
    expect(cfg.memoryStartChapter).toBe(1);
    expect(cfg.noRegretMode).toBe(false);
    expect(cfg.noRegretQuota).toBe(50);
    expect(cfg.lastOpened).toBe(0);
  });

  it('round-trips a saved config and bumps lastOpened', () => {
    const fp = 'C:\\novel\\A';
    saveProjectConfig(fp, {
      draftWordCount: 5000,
      hintWordCount: 150,
      temperature: 1.5,
      showConfirm: false,
      backupIntervalMin: 15,
      backupCount: 5,
      memoryContextMode: 'cursor',
      memoryStartChapter: 3,
      noRegretMode: true,
      noRegretQuota: 120,
    });
    const cfg = loadProjectConfig(fp);
    expect(cfg.draftWordCount).toBe(5000);
    expect(cfg.hintWordCount).toBe(150);
    expect(cfg.temperature).toBe(1.5);
    expect(cfg.showConfirm).toBe(false);
    expect(cfg.backupIntervalMin).toBe(15);
    expect(cfg.backupCount).toBe(5);
    expect(cfg.memoryContextMode).toBe('cursor');
    expect(cfg.memoryStartChapter).toBe(3);
    expect(cfg.noRegretMode).toBe(true);
    expect(cfg.noRegretQuota).toBe(120);
    expect(cfg.lastOpened).toBeGreaterThan(0);
  });

  it('migrates legacy hintTokens → hintWordCount', () => {
    // Simulate a legacy store entry with hintTokens instead of hintWordCount.
    const store = { backendUrl: 'http://x', projects: {} as Record<string, any> };
    store.projects['C:\\old'] = {
      draftWordCount: 3000,
      hintTokens: 80, // legacy field
      temperature: 1.0,
      showConfirm: true,
      lastOpened: 0,
    } as any;
    localStorage.setItem('nextframe-settings', JSON.stringify(store));

    const cfg = loadProjectConfig('C:\\old');
    expect(cfg.hintWordCount).toBe(80);
  });

  it('fills defaults for old project configs missing new fields', () => {
    localStorage.setItem('nextframe-settings', JSON.stringify({
      backendUrl: 'http://x',
      projects: {
        'C:\\old-schema': {
          draftWordCount: 4000,
          hintWordCount: 90,
          temperature: 1.1,
          showConfirm: false,
          lastOpened: 123,
        },
      },
    }));

    const cfg = loadProjectConfig('C:\\old-schema');
    expect(cfg.draftWordCount).toBe(4000);
    expect(cfg.backupIntervalMin).toBe(30);
    expect(cfg.backupCount).toBe(10);
    expect(cfg.memoryContextMode).toBe('end');
    expect(cfg.memoryStartChapter).toBe(1);
    expect(cfg.noRegretMode).toBe(false);
    expect(cfg.noRegretQuota).toBe(50);
  });
});

// ── touchProject — bump lastOpened ──

describe('touchProject', () => {
  it('bumps lastOpened on existing project', () => {
    saveProjectConfig('C:\\A', { draftWordCount: 3000, hintWordCount: 100, temperature: 1.2, showConfirm: true });
    const before = loadProjectConfig('C:\\A').lastOpened;
    // millisecond resolution → ensure time advances
    touchProject('C:\\A');
    const after = loadProjectConfig('C:\\A').lastOpened;
    expect(after).toBeGreaterThanOrEqual(before);
  });

  it('creates a default entry when project does not exist', () => {
    touchProject('C:\\new');
    const cfg = loadProjectConfig('C:\\new');
    expect(cfg.draftWordCount).toBe(3000);
    expect(cfg.lastOpened).toBeGreaterThan(0);
  });
});

// ── getRecentProjects — sorted by lastOpened desc ──

describe('getRecentProjects', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('returns empty when no projects', () => {
    expect(getRecentProjects()).toEqual([]);
  });

  it('sorts by lastOpened descending', () => {
    saveProjectConfig('C:\\old', { draftWordCount: 3000, hintWordCount: 100, temperature: 1.2, showConfirm: true });
    // advance mocked time implicitly via Date.now
    saveProjectConfig('C:\\newer', { draftWordCount: 3000, hintWordCount: 100, temperature: 1.2, showConfirm: true });
    const recent = getRecentProjects();
    expect(recent.length).toBe(2);
    expect(recent[0].lastOpened).toBeGreaterThanOrEqual(recent[1].lastOpened);
  });

  it('includes folderPath in each entry', () => {
    saveProjectConfig('C:\\X', { draftWordCount: 3000, hintWordCount: 100, temperature: 1.2, showConfirm: true });
    const recent = getRecentProjects();
    expect(recent[0].folderPath).toBe('C:\\X');
  });
});

// ── removeProject ──

describe('removeProject', () => {
  it('removes the project entry', () => {
    saveProjectConfig('C:\\gone', { draftWordCount: 3000, hintWordCount: 100, temperature: 1.2, showConfirm: true });
    removeProject('C:\\gone');
    const cfg = loadProjectConfig('C:\\gone');
    expect(cfg.draftWordCount).toBe(3000); // back to defaults
    expect(cfg.lastOpened).toBe(0);
  });

  it('does nothing for unknown project', () => {
    removeProject('C:\\nope');
    // no throw, store still valid
    expect(loadBackendUrl()).toBe('http://127.0.0.1:8001');
  });

  it('preserves other projects and backendUrl', () => {
    saveBackendUrl('http://keep:1');
    saveProjectConfig('C:\\keep', { draftWordCount: 3000, hintWordCount: 100, temperature: 1.2, showConfirm: true });
    saveProjectConfig('C:\\gone', { draftWordCount: 3000, hintWordCount: 100, temperature: 1.2, showConfirm: true });
    removeProject('C:\\gone');
    expect(loadBackendUrl()).toBe('http://keep:1');
    expect(loadProjectConfig('C:\\keep').draftWordCount).toBe(3000);
    expect(getRecentProjects().length).toBe(1);
  });
});