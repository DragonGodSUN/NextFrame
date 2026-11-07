/**
 * Per-project settings store.
 *
 * Structure (localStorage key "nextframe-settings"):
 *   {
 *     backendUrl: string;        // global
 *     shortcutKey: string;       // global UI preference
 *     hintStreaming: boolean;    // global UI preference
 *     autoSaveIntervalMin: number; // global editor preference
 *     projects: {
 *       [folderPath]: {
 *         draftWordCount, hintWordCount, temperature, showConfirm,
 *         backupIntervalMin, backupCount,
 *         memoryContextMode, memoryStartChapter,
 *         hintContextLimit, noRegretMode, noRegretQuota,
 *         setupPrefixHint, setupPrefixMemory, setupPrefixDraft,
 *         lastOpened: timestamp,
 *       }
 *     }
 *   }
 */

import { defaultBackendUrl } from './backendUrl';

export interface ProjectConfig {
  draftWordCount: number;
  hintWordCount: number;
  temperature: number;
  showConfirm: boolean;
  backupIntervalMin: number;
  backupCount: number;
  memoryContextMode: 'end' | 'cursor';
  memoryStartChapter: number;
  /** Hint-mode preceding-text cap in chars (0 = all preceding text). */
  hintContextLimit: number;
  /** 「落子无悔」mode: editor rejects every deletion; only additions allowed. */
  noRegretMode: boolean;
  /** 「小悔不是悔」: chars of deletion allowed per session while 落子无悔 is
   * on (0 = strictly no deletion at all). */
  noRegretQuota: number;
  setupPrefixHint: boolean;
  setupPrefixMemory: boolean;
  setupPrefixDraft: boolean;
  lastOpened: number; // Date.now()
}

export interface GlobalConfig {
  backendUrl: string;
  shortcutKey: string;
  hintStreaming: boolean;
  autoSaveIntervalMin: number;
}

export interface SettingsStore extends GlobalConfig {
  projects: Record<string, ProjectConfig>;
}

const STORAGE_KEY = 'nextframe-settings';

const DEFAULT_GLOBAL: GlobalConfig = {
  backendUrl: defaultBackendUrl(),
  shortcutKey: 'F2',
  hintStreaming: true,
  autoSaveIntervalMin: 10,
};

const DEFAULT_PROJECT: Omit<ProjectConfig, 'lastOpened'> = {
  draftWordCount: 3000,
  hintWordCount: 100,
  temperature: 1.2,
  showConfirm: true,
  backupIntervalMin: 30,
  backupCount: 10,
  memoryContextMode: 'end',
  memoryStartChapter: 1,
  hintContextLimit: 0,
  noRegretMode: false,
  noRegretQuota: 50,
  setupPrefixHint: false,
  setupPrefixMemory: true,
  setupPrefixDraft: true,
};

function normalizeProjectConfig(existing: any): ProjectConfig {
  // Migrate old hintTokens → hintWordCount
  const hintWordCount = existing?.hintWordCount ?? existing?.hintTokens ?? DEFAULT_PROJECT.hintWordCount;
  const mode = existing?.memoryContextMode;
  return {
    draftWordCount: existing?.draftWordCount ?? DEFAULT_PROJECT.draftWordCount,
    hintWordCount,
    temperature: existing?.temperature ?? DEFAULT_PROJECT.temperature,
    showConfirm: existing?.showConfirm ?? DEFAULT_PROJECT.showConfirm,
    backupIntervalMin: existing?.backupIntervalMin ?? DEFAULT_PROJECT.backupIntervalMin,
    backupCount: existing?.backupCount ?? DEFAULT_PROJECT.backupCount,
    memoryContextMode: mode === 'cursor' || mode === 'end' ? mode : DEFAULT_PROJECT.memoryContextMode,
    memoryStartChapter: existing?.memoryStartChapter ?? DEFAULT_PROJECT.memoryStartChapter,
    hintContextLimit: existing?.hintContextLimit ?? DEFAULT_PROJECT.hintContextLimit,
    noRegretMode: existing?.noRegretMode ?? DEFAULT_PROJECT.noRegretMode,
    noRegretQuota: existing?.noRegretQuota ?? DEFAULT_PROJECT.noRegretQuota,
    setupPrefixHint: existing?.setupPrefixHint ?? DEFAULT_PROJECT.setupPrefixHint,
    setupPrefixMemory: existing?.setupPrefixMemory ?? DEFAULT_PROJECT.setupPrefixMemory,
    setupPrefixDraft: existing?.setupPrefixDraft ?? DEFAULT_PROJECT.setupPrefixDraft,
    lastOpened: existing?.lastOpened ?? 0,
  };
}

function loadStore(): SettingsStore {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as any;
      const projects: Record<string, ProjectConfig> = {};
      for (const [folderPath, cfg] of Object.entries(parsed.projects ?? {})) {
        projects[folderPath] = normalizeProjectConfig(cfg);
      }
      return {
        backendUrl: parsed.backendUrl ?? DEFAULT_GLOBAL.backendUrl,
        shortcutKey: parsed.shortcutKey ?? DEFAULT_GLOBAL.shortcutKey,
        hintStreaming: parsed.hintStreaming ?? DEFAULT_GLOBAL.hintStreaming,
        autoSaveIntervalMin: parsed.autoSaveIntervalMin ?? DEFAULT_GLOBAL.autoSaveIntervalMin,
        projects,
      };
    }
  } catch { /* ignore */ }
  return { ...DEFAULT_GLOBAL, projects: {} };
}

function saveStore(store: SettingsStore) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
  } catch { /* quota exceeded */ }
}

/** Load global app preferences. */
export function loadGlobalConfig(): GlobalConfig {
  const store = loadStore();
  return {
    backendUrl: store.backendUrl,
    shortcutKey: store.shortcutKey,
    hintStreaming: store.hintStreaming,
    autoSaveIntervalMin: store.autoSaveIntervalMin,
  };
}

/** Save global app preferences. Partial patches preserve existing fields. */
export function saveGlobalConfig(patch: Partial<GlobalConfig>) {
  const store = loadStore();
  saveStore({ ...store, ...patch });
}

/** Load global backend URL. */
export function loadBackendUrl(): string {
  return loadStore().backendUrl;
}

/** Save global backend URL. */
export function saveBackendUrl(url: string) {
  saveGlobalConfig({ backendUrl: url });
}

/** Load project config for a given folder path. Returns defaults if not found. */
export function loadProjectConfig(folderPath: string): ProjectConfig {
  const store = loadStore();
  return normalizeProjectConfig(store.projects[folderPath]);
}

/** Save project config and bump lastOpened timestamp. */
export function saveProjectConfig(folderPath: string, config: Partial<Omit<ProjectConfig, 'lastOpened'>>) {
  const store = loadStore();
  const current = loadProjectConfig(folderPath);
  store.projects[folderPath] = {
    ...current,
    ...config,
    lastOpened: Date.now(),
  };
  saveStore(store);
}

/** Bump lastOpened for a project (call on open/switch). */
export function touchProject(folderPath: string) {
  const store = loadStore();
  const current = normalizeProjectConfig(store.projects[folderPath]);
  store.projects[folderPath] = {
    ...current,
    lastOpened: Date.now(),
  };
  saveStore(store);
}

/** Get recent projects sorted by lastOpened descending, newest first. */
export function getRecentProjects(): Array<{ folderPath: string } & ProjectConfig> {
  const store = loadStore();
  return Object.entries(store.projects)
    .map(([folderPath, cfg]) => ({ folderPath, ...normalizeProjectConfig(cfg) }))
    .sort((a, b) => b.lastOpened - a.lastOpened);
}

/** Remove a project from history. */
export function removeProject(folderPath: string) {
  const store = loadStore();
  delete store.projects[folderPath];
  saveStore(store);
}
