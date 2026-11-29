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

// ── Event Tree（事件树）──

/** One event node: a chapter-derived unit on the main axis (written) or an
 * LLM-speculated future unit (fictional). The tree is single-parent linked. */
export interface EventTreeNode {
  id: string;
  /** Parent node id; null for the first event of the first chapter. */
  parent_id: string | null;
  /** "written" = decomposed from chapter text; "fictional" = speculated. */
  kind: 'written' | 'fictional';
  title: string;
  summary: string;
  /** written only: 1-based chapter number this event belongs to. */
  chapter_index?: number;
  /** fictional branch root only: display label, e.g. "分支③". */
  branch_label?: string | null;
  /** fictional branch root only: chapter the branch originally grew from,
   * used to re-attach the branch when that chapter is rebuilt. */
  origin_chapter_index?: number | null;
  /** written only: verbatim quote pinning the event in the chapter text. */
  anchor_text?: string | null;
  /** written only: char offsets of the quote in the chapter (null when the
   * quote wasn't found — e.g. hand-edited records). */
  anchor_start?: number | null;
  anchor_end?: number | null;
  /** fictional only: palette key ("rose"|"peach"|…|null) tinting the node
   * and its descendants (nearest colored ancestor wins). */
  color?: string | null;
  /** fictional only: short preview of the speculation draft (the full prose
   * lives in the project's draft box, linked via draft_file). Stored on the
   * run's first created node. */
  draft?: string | null;
  /** fictional only: absolute path of the full draft file in the project's
   * draft box (`_续写草稿/`), when the run produced one. */
  draft_file?: string | null;
  created_at: string;
  updated_at: string;
}

/** One woven chapter's record: content hash + filename at decomposition
 * time, plus the LLM-generated (and hand-editable) chapter digest. */
export interface EventTreeChapterRecord {
  hash: string;
  name: string;
  summary?: string;
}

export interface EventTreeData {
  version: number;
  counter: number;
  /** chapter number → decomposition record (hash / name / summary). */
  chapters: Record<string, EventTreeChapterRecord>;
  nodes: EventTreeNode[];
}

export interface ChapterStatus {
  name: string;
  /** True when the chapter has decomposed events. */
  woven: boolean;
  /** True when the chapter changed on disk after decomposition. */
  stale: boolean;
}

export interface EventTreeResponse {
  status: 'ok';
  folder_path: string;
  tree: EventTreeData;
  /** chapter number → status, computed against the files on disk right now. */
  chapter_status: Record<string, ChapterStatus>;
}

export type EventTreeWeaveMode = 'new' | 'full' | 'chapter';

export interface EventTreeWeaveRequest {
  folder_path: string;
  mode: EventTreeWeaveMode;
  /** chapter mode only: which chapter to re-weave. */
  chapter_index?: number;
  lang?: string;
}

export interface EventTreeWeaveResponse {
  status: 'ok';
  tree: EventTreeData;
  /** Chapter numbers actually decomposed this run. */
  woven: number[];
  /** Chapter numbers detected stale but left untouched. */
  stale: number[];
  tokens_used: number;
}

export interface EventTreeSpeculateRequest {
  folder_path: string;
  origin_node_id: string;
  /** 1–10 speculative events per run. */
  count: number;
  /** "new_branch" = fork a fresh branch at the origin; "append" = extend the
   * branch the origin belongs to (origin must be that branch's tail). */
  attach: 'new_branch' | 'append';
  /** Optional author steering hint prepended to the speculation context. */
  direction?: string;
  /** Also ask the LLM to turn the speculated events into a prose draft. */
  draft?: boolean;
  /** Target draft length in characters (100–20000, default 500); longer
   * targets run continuation rounds until met or the round cap is spent. */
  draft_chars?: number;
  lang?: string;
}

export interface EventTreeSpeculateResponse {
  status: 'ok';
  tree: EventTreeData;
  /** Ids of the fictional nodes created by this run, in chain order. */
  created_ids: string[];
  tokens_used: number;
  /** Prose draft when requested (preview also stored on the first node). */
  draft?: string | null;
  /** Absolute path of the draft file in the project's draft box. */
  draft_file?: string | null;
  /** Set when the draft leg failed but the events were still saved. */
  draft_error?: string | null;
}

export interface EventTreeNodeCreateRequest {
  folder_path: string;
  /** Any existing node; a written parent starts a labeled branch root. */
  parent_id: string;
  title: string;
  summary?: string;
}

export interface EventTreeNodeCreateResponse {
  status: 'ok';
  tree: EventTreeData;
  node: EventTreeNode;
}

export interface EventTreeNodeUpdateRequest {
  folder_path: string;
  node_id: string;
  /** Omitted fields stay unchanged; "" clears branch_label/color. */
  title?: string;
  summary?: string;
  /** Branch-root display label (fictional only). */
  branch_label?: string | null;
  /** Palette key from the fixed set, "" clears (fictional only). */
  color?: string | null;
}

export interface EventTreeNodeUpdateResponse {
  status: 'ok';
  tree: EventTreeData;
}

export interface EventTreeChapterUpdateRequest {
  folder_path: string;
  chapter_index: number;
  summary: string;
}

export interface EventTreeChapterUpdateResponse {
  status: 'ok';
  tree: EventTreeData;
}

export interface EventTreeNodeDeleteResponse {
  status: 'ok';
  tree: EventTreeData;
  /** Ids removed (the node plus its fictional descendants). */
  removed_ids: string[];
}

export interface EventTreeResetResponse {
  status: 'ok';
  tree: EventTreeData;
}

// ── Event tree run records（编织/推演记录）──

export interface EventTreeRecordItem {
  name: string;
  modified: string;
  size: number;
  preview: string;
}

export interface EventTreeRecordsResponse {
  status: 'ok';
  records: EventTreeRecordItem[];
}

export interface EventTreeRecordReadResponse {
  status: 'ok';
  name: string;
  content: string;
}

export type EventTreeRecordKind = 'weave' | 'speculate';

export interface EventTreeRestoreRequest {
  folder_path: string;
  kind: EventTreeRecordKind;
  name: string;
}

export interface EventTreeRestoreResponse {
  status: 'ok';
  tree: EventTreeData;
  kind: EventTreeRecordKind;
  /** Restored chapter indices (weave) or created node ids (speculate). */
  restored: Array<number | string>;
  summary: string;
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
