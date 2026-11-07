import { createContext, useContext, useReducer, type ReactNode } from 'react';
import type { ScanResponse } from '@nextframe/shared';
import { loadGlobalConfig } from '../api/projectStore';

// ── Theme persistence ──
const THEME_KEY = 'nextframe-theme';
function loadTheme(): Theme {
  try {
    const saved = localStorage.getItem(THEME_KEY);
    if (saved === 'dark' || saved === 'light') return saved;
  } catch {}
  return 'light';
}
function saveTheme(theme: Theme) {
  try { localStorage.setItem(THEME_KEY, theme); } catch {}
}

// ── Types ──

export interface AppSettings {
  backendUrl: string;
  draftWordCount: number;
  temperature: number;
  showConfirm: boolean;
  folderPath: string;
  hintWordCount: number;
  /** Stream hint output token-by-token instead of waiting for the full response. */
  hintStreaming: boolean;
  /** Custom shortcut key for generating hints/drafts (default: F2) */
  shortcutKey: string;
  /** Auto-save interval in minutes (0 = disabled) */
  autoSaveIntervalMin: number;
  /** Auto-backup interval in minutes (0 = disabled) */
  backupIntervalMin: number;
  /** Number of backups to keep */
  backupCount: number;
  /** Memory-bank context mode: 'end' (document end) or 'cursor' (cursor position) */
  memoryContextMode: 'end' | 'cursor';
  /** Which chapter to start context from (1-based, 1 = from beginning) */
  memoryStartChapter: number;
  /** Hint-mode preceding-text cap in chars (0 = all preceding text, which
   * keeps the prompt prefix stable for cache hits). Over the cap, a warning
   * asks for confirmation before sending. */
  hintContextLimit: number;
  /** 「落子无悔」mode: the editor rejects every deletion (Backspace/Delete/
   * cut/undo/overwrite) and only accepts additions; turning it off requires
   * clicking through a confirmation modal. */
  noRegretMode: boolean;
  /** 「小悔不是悔」: chars of deletion allowed per session while noRegretMode
   * is on (0 = strictly no deletion). Charged by real deleted chars; resets
   * when the mode is re-enabled or the app reloads. */
  noRegretQuota: number;
  /** Guidance mode context source: 'cursor' (selection/before-cursor) or 'memory' (preceding chapters) */
  guideContextMode: 'cursor' | 'memory';
  /** Inject writing setup before normal hint context. */
  setupPrefixHint: boolean;
  /** Inject writing setup before memory-bank context. */
  setupPrefixMemory: boolean;
  /** Inject writing setup before draft context. */
  setupPrefixDraft: boolean;
}

export type Theme = 'dark' | 'light';

export interface AppState {
  settings: AppSettings;
  /** Current theme */
  theme: Theme;
  /** Whether focus mode is active (hides chrome) */
  focusMode: boolean;
  /** Current scan result (cached). null if not scanned yet. */
  scanResult: ScanResponse | null;
  /** Whether the confirmation modal is visible */
  confirmOpen: boolean;
  /** Whether generation is in progress */
  generating: boolean;
  /** Streaming draft progress text */
  draftProgress: string;
  /** Streaming draft reasoning progress */
  draftReasoningProgress: string;
  /** Last error message, null if ok */
  lastError: string | null;
  /** Toast: string for plain text, {key, values} for i18n, optional
   * admonishKey renders a smaller second line (落子无悔 告诫语). */
  toast: string | { key: string; values?: Record<string, string | number>; admonishKey?: string } | null;
}

const GLOBAL_CONFIG = loadGlobalConfig();

export const DEFAULT_SETTINGS: AppSettings = {
  backendUrl: GLOBAL_CONFIG.backendUrl,
  draftWordCount: 3000,
  temperature: 1.2,
  showConfirm: true,
  folderPath: '',
  hintWordCount: 100,
  hintStreaming: GLOBAL_CONFIG.hintStreaming,
  shortcutKey: GLOBAL_CONFIG.shortcutKey,
  autoSaveIntervalMin: GLOBAL_CONFIG.autoSaveIntervalMin,
  backupIntervalMin: 30,
  backupCount: 10,
  memoryContextMode: 'end',
  memoryStartChapter: 1,
  hintContextLimit: 0,
  noRegretMode: false,
  noRegretQuota: 50,
  guideContextMode: 'cursor',
  setupPrefixHint: false,
  setupPrefixMemory: true,
  setupPrefixDraft: true,
};

const initialState: AppState = {
  settings: { ...DEFAULT_SETTINGS },
  theme: loadTheme(),
  focusMode: false,
  scanResult: null,
  confirmOpen: false,
  generating: false,
  draftProgress: '',
  draftReasoningProgress: '',
  lastError: null,
  toast: null,
};

// ── Actions ──

export type Action =
  | { type: 'SETTINGS_UPDATE'; payload: Partial<AppSettings> }
  | { type: 'SETTINGS_REPLACE'; payload: AppSettings }
  | { type: 'SCAN_RESULT'; payload: ScanResponse }
  | { type: 'CONFIRM_OPEN' }
  | { type: 'CONFIRM_CLOSE' }
  | { type: 'GENERATING_START' }
  | { type: 'GENERATING_END' }
  | { type: 'DRAFT_PROGRESS'; payload: { text: string; reasoning: string } }
  | { type: 'SET_ERROR'; payload: string | null }
  | { type: 'SET_TOAST'; payload: string | { key: string; values?: Record<string, string | number>; admonishKey?: string } | null }
  | { type: 'THEME_TOGGLE' }
  | { type: 'FOCUS_TOGGLE' };

export function reducer(state: AppState, action: Action): AppState {
  switch (action.type) {
    case 'SETTINGS_UPDATE':
      return { ...state, settings: { ...state.settings, ...action.payload } };
    case 'SETTINGS_REPLACE':
      return { ...state, settings: action.payload };
    case 'SCAN_RESULT':
      return { ...state, scanResult: action.payload };
    case 'CONFIRM_OPEN':
      return { ...state, confirmOpen: true };
    case 'CONFIRM_CLOSE':
      return { ...state, confirmOpen: false };
    case 'GENERATING_START':
      return { ...state, generating: true, draftProgress: '', draftReasoningProgress: '', lastError: null };
    case 'GENERATING_END':
      return { ...state, generating: false };
    case 'DRAFT_PROGRESS':
      return { ...state, draftProgress: action.payload.text, draftReasoningProgress: action.payload.reasoning };
    case 'SET_ERROR':
      return { ...state, lastError: action.payload };
    case 'SET_TOAST':
      return { ...state, toast: action.payload };
    case 'THEME_TOGGLE': {
      const next = state.theme === 'dark' ? 'light' : 'dark';
      saveTheme(next);
      return { ...state, theme: next };
    }
    case 'FOCUS_TOGGLE':
      return { ...state, focusMode: !state.focusMode };
  }
}

// ── Context ──

const AppCtx = createContext<AppState>(initialState);
const DispatchCtx = createContext<React.Dispatch<Action>>(() => {});

export function AppProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initialState);
  return (
    <AppCtx.Provider value={state}>
      <DispatchCtx.Provider value={dispatch}>{children}</DispatchCtx.Provider>
    </AppCtx.Provider>
  );
}

export function useApp() {
  return useContext(AppCtx);
}

export function useDispatch() {
  return useContext(DispatchCtx);
}

/** Sync theme to <html data-theme> for CSS variable switching. */
export function useTheme() {
  const { theme } = useApp();
  return theme;
}
