/**
 * Per-project settings store.
 *
 * Structure:
 *   {
 *     backendUrl: string;        // global
 *     projects: {
 *       [folderPath]: {
 *         draftWordCount, temperature, showConfirm,
 *         lastOpened: timestamp,
 *       }
 *     }
 *   }
 *
 * Persisted to localStorage key "nextframe-settings".
 */

export interface ProjectConfig {
  draftWordCount: number;
  hintWordCount: number;
  temperature: number;
  showConfirm: boolean;
  lastOpened: number; // Date.now()
}

export interface SettingsStore {
  backendUrl: string;
  projects: Record<string, ProjectConfig>;
}

const STORAGE_KEY = 'nextframe-settings';

function loadStore(): SettingsStore {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) return JSON.parse(raw);
  } catch { /* ignore */ }
  return { backendUrl: 'http://127.0.0.1:8001', projects: {} };
}

function saveStore(store: SettingsStore) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
  } catch { /* quota exceeded */ }
}

/** Load global backend URL. */
export function loadBackendUrl(): string {
  return loadStore().backendUrl;
}

/** Save global backend URL. */
export function saveBackendUrl(url: string) {
  const store = loadStore();
  store.backendUrl = url;
  saveStore(store);
}

/** Load project config for a given folder path. Returns defaults if not found. */
export function loadProjectConfig(folderPath: string): ProjectConfig {
  const store = loadStore();
  const existing = store.projects[folderPath] as any;
  if (existing) {
    // Migrate old hintTokens → hintWordCount
    if (existing.hintTokens !== undefined && existing.hintWordCount === undefined) {
      existing.hintWordCount = existing.hintTokens;
    }
    return {
      draftWordCount: existing.draftWordCount ?? 3000,
      hintWordCount: existing.hintWordCount ?? 100,
      temperature: existing.temperature ?? 1.2,
      showConfirm: existing.showConfirm ?? true,
      lastOpened: existing.lastOpened ?? 0,
    };
  }
  return {
    draftWordCount: 3000,
    hintWordCount: 100,
    temperature: 1.2,
    showConfirm: true,
    lastOpened: 0,
  };
}

/** Save project config and bump lastOpened timestamp. */
export function saveProjectConfig(folderPath: string, config: Omit<ProjectConfig, 'lastOpened'>) {
  const store = loadStore();
  store.projects[folderPath] = {
    ...config,
    lastOpened: Date.now(),
  };
  saveStore(store);
}

/** Bump lastOpened for a project (call on open/switch). */
export function touchProject(folderPath: string) {
  const store = loadStore();
  if (store.projects[folderPath]) {
    store.projects[folderPath].lastOpened = Date.now();
  } else {
    store.projects[folderPath] = {
      draftWordCount: 3000,
      hintWordCount: 100,
      temperature: 1.2,
      showConfirm: true,
      lastOpened: Date.now(),
    };
  }
  saveStore(store);
}

/** Get recent projects sorted by lastOpened descending, newest first. */
export function getRecentProjects(): Array<{ folderPath: string } & ProjectConfig> {
  const store = loadStore();
  return Object.entries(store.projects)
    .map(([folderPath, cfg]) => ({ folderPath, ...cfg }))
    .sort((a, b) => b.lastOpened - a.lastOpened);
}

/** Remove a project from history. */
export function removeProject(folderPath: string) {
  const store = loadStore();
  delete store.projects[folderPath];
  saveStore(store);
}
