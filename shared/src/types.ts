/** Type definitions matching the NextFrame backend API (v1.8). */

// ── Configuration ──

export interface ConfigData {
  draft_word_count: number;
  temperature: number;
  show_confirm: boolean;
  backend_port: number;
  llm_api_url: string;
  llm_api_key: string;
  llm_model: string;
  token_ratio: number;
  auto_complete_url: boolean;
  thinking_enabled: boolean;
  reasoning_effort: string;
  llm_max_tokens: number;
  llm_draft_max_tokens: number;
  /** 挂载运行 (attach): system-wide prediction in any document tool. */
  attach_enabled: boolean;
  /** keyboard-library combo string: "f2", "alt+f2", "ctrl+shift+space"… */
  attach_hotkey: string;
  /** "hint" (续写提示) or "guide" (写作建议) */
  attach_mode: string;
  attach_word_count: number;
  attach_temperature: number;
  /** Seconds to wait after the simulated Ctrl+C before reading the clipboard. */
  attach_copy_delay: number;
  /** Project folder the records go to ("" = do not save). */
  attach_save_folder: string;
  /** Floating card palette: "dark" (Catppuccin Mocha) or "light" (Latte). */
  attach_theme: string;
  /** Floating ball launcher: a small always-on-top icon; click = predict. */
  attach_ball_enabled: boolean;
  /** Icon diameter in px (32–256; the ball's wheel/menu use eight presets). */
  attach_ball_size: number;
  /** Animation pack id (see GET /api/attach/packs); unknown ids fall back. */
  attach_ball_pack: string;
  /** Animation intensity 0.4–1.6× (scales the animation clock + glitch amp). */
  attach_ball_intensity: number;
  /** Draw fault/glitch effects (threads/blocks, transition bursts). */
  attach_ball_glitch: boolean;
  /** Icon renderer: "auto" (true-alpha layered window) or "tk" (0.3.7 colour-key). */
  attach_ball_renderer: string;
  /** Halo glow strength 0–2× (RGBA renderer; 0 = no glow). */
  attach_ball_glow: number;
  /** Context source: "selection" (选中文本) or "document" (当前文档全文). */
  attach_context: string;
  /** Scrap bin (废纸篓): unsaved predictions land here instead of vanishing. */
  attach_scrap_enabled: boolean;
  /** Max records kept in the bin; oldest are pruned. */
  attach_scrap_capacity: number;
  /** Tail cap (chars) on the context sent to the LLM; 0 = send the full prefix. */
  attach_context_chars: number;
}

/** One installed launcher animation pack (GET /api/attach/packs). */
export interface AttachPackInfo {
  id: string;
  label: string;
  label_en: string;
}

export interface AttachPackListResponse {
  packs: AttachPackInfo[];
  default: string;
}

/** Live state of the 挂载运行 listener (GET /api/attach/status). */
export interface AttachStatus {
  status: string;
  /** Global hook (挂载运行) listening. */
  enabled: boolean;
  /** Launcher icon shown — independent of `enabled`. */
  icon: boolean;
  hotkey: string | null;
  /** Any prediction running (mount-run or an in-app hint/draft request). */
  busy: boolean;
  overlay: boolean;
}

export interface ConfigResponse {
  config: ConfigData;
  status: string;
}

// ── Folder Scan ──

export interface ChapterInfo {
  index: number;
  name: string;
  path: string;
  word_count: number;
  token_count: number;
}

export interface ScanRequest {
  folder_path: string;
}

export interface ScanResponse {
  status: 'ok' | 'exceeded';
  chapters: ChapterInfo[];
  total_words: number;
  total_tokens: number;
  chapter_count: number;
  exceeded: boolean;
  limit: number;
  invalid_files: string[];
  has_invalid_files: boolean;
}

// ── Draft Generation ──

export interface GenerateRequest {
  folder_path: string;
  draft_word_count: number;
  temperature: number;
  lang: string;
  use_setup_prefix?: boolean;
}

export interface GenerateResponse {
  status: 'ok' | 'error';
  file_path: string;
  file_name: string;
  draft_content: string;
  tokens_used: number;
  error_code: string;
  error_message: string;
}

// ── API Error ──

export interface ApiErrorDetail {
  status: number;
  message: string;
}

// ── File CRUD ──

export interface FileInfo {
  name: string;
  stem: string;
  path: string;
  index: number;
  char_count: number;
  size_bytes: number;
  modified: string;
}

export interface FileReadResponse {
  status: string;
  name: string;
  stem: string;
  path: string;
  content: string;
  char_count: number;
  size_bytes: number;
  modified: string;
}

export interface FileListResponse {
  status: string;
  files: FileInfo[];
  count: number;
}

export interface FileSaveRequest {
  file_path: string;
  content: string;
}

export interface FileCreateRequest {
  folder_path: string;
  filename: string;
}

export interface FileSaveResponse {
  status: string;
  name: string;
  stem: string;
  path: string;
  char_count: number;
  size_bytes: number;
  modified: string;
}

// ── Hint ──

export interface HintRequest {
  context: string;
  temperature: number;
  hint_word_count: number;
  lang: string;
  hint_mode?: string;  // "cursor" | "memory"
  folder_path?: string | null;
  use_setup_prefix?: boolean;
}

export interface MemoryHintRequest {
  folder_path: string;
  current_file_path: string | null;
  cursor_char_position: number | null;
  start_chapter: number;  // 1-based, which chapter to start context from (1 = from beginning)
  temperature: number;
  hint_word_count: number;
  lang: string;
  use_setup_prefix?: boolean;
}

export interface HintResponse {
  status: 'ok' | 'error';
  hint_text: string;
  reasoning_text: string;
  tokens_used: number;
  prompt_tokens?: number;      // context fed to the model (0 when unknown)
  completion_tokens?: number;  // tokens the model generated (0 when unknown)
  cache_hit_tokens: number;
  cache_miss_tokens: number;
}

// ── Project Writing Settings (`.nextframe/设定.md`) ──

export interface ProjectSettingsResponse {
  status: string;
  folder_path: string;
  raw: string;
  exists: boolean;
  meta: Record<string, unknown>;
  body: string;
}

export interface ProjectSettingsRequest {
  folder_path: string;
  raw: string;
  lang: string;
}

export enum ApiErrorCode {
  TIMEOUT = 'TIMEOUT',
  NETWORK = 'NETWORK',
  NOT_FOUND = 'NOT_FOUND',
  BAD_REQUEST = 'BAD_REQUEST',
  SERVER_ERROR = 'SERVER_ERROR',
  RATE_LIMITED = 'RATE_LIMITED',
  EXCEEDED = 'EXCEEDED',
}

export class NextFrameApiError extends Error {
  constructor(
    public code: ApiErrorCode,
    message: string,
    public statusCode?: number,
  ) {
    super(message);
    this.name = 'NextFrameApiError';
  }
}
