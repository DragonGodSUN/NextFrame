/**
 * HTTP client for the NextFrame backend API.
 *
 * Usage:
 *   const client = new NextFrameClient('http://127.0.0.1:8000');
 *   const scan = await client.scan('/path/to/project');
 */

import type {
  ConfigData,
  ConfigResponse,
  ScanRequest,
  ScanResponse,
  GenerateRequest,
  GenerateResponse,
  ApiErrorDetail,
  FileListResponse,
  FileReadResponse,
  FileSaveRequest,
  FileSaveResponse,
  FileCreateRequest,
  HintRequest,
  HintResponse,
  MemoryHintRequest,
  ProjectSettingsResponse,
  ProjectSettingsRequest,
  AttachPackListResponse,
} from './types';
import { NextFrameApiError, ApiErrorCode } from './types';

const DEFAULT_TIMEOUT = 30_000; // 30s

export class NextFrameClient {
  private baseUrl: string;
  private timeout: number;

  constructor(baseUrl = 'http://127.0.0.1:8000', timeout = DEFAULT_TIMEOUT) {
    // Normalize trailing slash
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.timeout = timeout;
  }

  // ── Config ──

  async getConfig(): Promise<ConfigResponse> {
    return this.get<ConfigResponse>('/api/config');
  }

  /** Get config with unmasked API key (for reveal eye toggle). */
  async getConfigReveal(): Promise<ConfigResponse> {
    return this.get<ConfigResponse>('/api/config?reveal_key=true');
  }

  async updateConfig(config: ConfigData): Promise<ConfigResponse> {
    return this.put<ConfigResponse>('/api/config', config);
  }

  /**
   * Apply a partial config update: only the fields in `patch` change.
   *
   * Prefer this over `updateConfig` for one-field UI controls. A full PUT
   * from a panel holding a stale snapshot silently reverts changes made
   * elsewhere in the meantime.
   */
  async patchConfig(patch: Partial<ConfigData>): Promise<ConfigResponse> {
    return this.request<ConfigResponse>('/api/config', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
  }

  // ── 挂载运行 launcher animation packs ──

  /** List the installed launcher animation packs (adds show up here). */
  async getAttachPacks(): Promise<AttachPackListResponse> {
    return this.get<AttachPackListResponse>('/api/attach/packs');
  }

  // ── Scan ──

  async scan(folderPath: string): Promise<ScanResponse> {
    const body: ScanRequest = { folder_path: folderPath };
    return this.post<ScanResponse>('/api/scan', body);
  }

  // ── Generate ──

  async generate(
    folderPath: string,
    draftWordCount = 3000,
    temperature = 1.2,
    lang = 'zh-CN',
    useSetupPrefix = true,
  ): Promise<GenerateResponse> {
    const body: GenerateRequest = {
      folder_path: folderPath,
      draft_word_count: draftWordCount,
      temperature,
      lang,
      use_setup_prefix: useSetupPrefix,
    };
    return this.post<GenerateResponse>('/api/generate', body);
  }

  // ── Health ──

  async health(): Promise<{ status: string; version: string }> {
    return this.get<{ status: string; version: string }>('/api/health');
  }

  // ── File CRUD ──

  async listFiles(folderPath: string): Promise<FileListResponse> {
    return this.get<FileListResponse>(`/api/files?folder_path=${encodeURIComponent(folderPath)}`);
  }

  async readFile(filePath: string): Promise<FileReadResponse> {
    return this.get<FileReadResponse>(`/api/files/read?file_path=${encodeURIComponent(filePath)}`);
  }

  async saveFile(filePath: string, content: string): Promise<FileSaveResponse> {
    const body: FileSaveRequest = { file_path: filePath, content };
    return this.post<FileSaveResponse>('/api/files/save', body);
  }

  async createFile(folderPath: string, filename: string): Promise<FileSaveResponse> {
    const body: FileCreateRequest = { folder_path: folderPath, filename };
    return this.post<FileSaveResponse>('/api/files/create', body);
  }

  async renameFile(filePath: string, newName: string): Promise<FileSaveResponse> {
    return this.post<FileSaveResponse>('/api/files/rename', { file_path: filePath, new_name: newName });
  }

  // ── Hint ──

  async hint(
    context: string,
    temperature = 1.2,
    hintWordCount = 100,
    lang = 'zh-CN',
    folderPath: string | null = null,
    useSetupPrefix = false,
  ): Promise<HintResponse> {
    const body: HintRequest = {
      context,
      temperature,
      hint_word_count: hintWordCount,
      lang,
      folder_path: folderPath,
      use_setup_prefix: useSetupPrefix,
    };
    return this.post<HintResponse>('/api/hint', body);
  }

  // ── Memory Hint ──

  async memoryHint(
    folderPath: string,
    currentFilePath: string | null,
    cursorCharPosition: number | null,
    startChapter = 1,
    temperature = 1.2,
    hintWordCount = 100,
    lang = 'zh-CN',
    useSetupPrefix = true,
  ): Promise<HintResponse> {
    const body: MemoryHintRequest = {
      folder_path: folderPath,
      current_file_path: currentFilePath,
      cursor_char_position: cursorCharPosition,
      start_chapter: startChapter,
      temperature,
      hint_word_count: hintWordCount,
      lang,
      use_setup_prefix: useSetupPrefix,
    };
    return this.post<HintResponse>('/api/hint/memory', body);
  }

  // ── Guidance (writing suggestions, not prose) ──

  async guidance(
    context: string,
    temperature = 1.2,
    hintWordCount = 100,
    lang = 'zh-CN',
    folderPath: string | null = null,
    useSetupPrefix = false,
  ): Promise<HintResponse> {
    const body: HintRequest = {
      context,
      temperature,
      hint_word_count: hintWordCount,
      lang,
      folder_path: folderPath,
      use_setup_prefix: useSetupPrefix,
    };
    return this.post<HintResponse>('/api/hint/guidance', body);
  }

  async guidanceMemory(
    folderPath: string,
    currentFilePath: string | null,
    cursorCharPosition: number | null,
    startChapter = 1,
    temperature = 1.2,
    hintWordCount = 100,
    lang = 'zh-CN',
    useSetupPrefix = true,
  ): Promise<HintResponse> {
    const body: MemoryHintRequest = {
      folder_path: folderPath,
      current_file_path: currentFilePath,
      cursor_char_position: cursorCharPosition,
      start_chapter: startChapter,
      temperature,
      hint_word_count: hintWordCount,
      lang,
      use_setup_prefix: useSetupPrefix,
    };
    return this.post<HintResponse>('/api/hint/guidance/memory', body);
  }

  // ── Project Writing Settings ──

  async getProjectSettings(folderPath: string, lang = 'zh-CN'): Promise<ProjectSettingsResponse> {
    return this.get<ProjectSettingsResponse>(
      `/api/projects/settings?folder_path=${encodeURIComponent(folderPath)}&lang=${encodeURIComponent(lang)}`,
    );
  }

  async updateProjectSettings(folderPath: string, raw: string, lang = 'zh-CN'): Promise<ProjectSettingsResponse> {
    const body: ProjectSettingsRequest = { folder_path: folderPath, raw, lang };
    return this.put<ProjectSettingsResponse>('/api/projects/settings', body);
  }

  // ── Internal HTTP helpers ──

  private async get<T>(path: string): Promise<T> {
    return this.request<T>(path, { method: 'GET' });
  }

  private async post<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  }

  private async put<T>(path: string, body: unknown): Promise<T> {
    return this.request<T>(path, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
  }

  private async request<T>(path: string, init: RequestInit): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeout);

    try {
      const resp = await fetch(`${this.baseUrl}${path}`, {
        ...init,
        signal: controller.signal,
      });

      if (!resp.ok) {
        const detail: ApiErrorDetail = {
          status: resp.status,
          message: await resp.text().catch(() => resp.statusText),
        };
        throw new NextFrameApiError(
          this.statusToErrorCode(resp.status),
          detail.message,
          resp.status,
        );
      }

      return (await resp.json()) as T;
    } catch (err) {
      if (err instanceof NextFrameApiError) throw err;
      if (err instanceof DOMException && err.name === 'AbortError') {
        throw new NextFrameApiError(
          ApiErrorCode.TIMEOUT,
          `Request timed out after ${this.timeout}ms`,
        );
      }
      // Network error
      const msg = err instanceof Error ? err.message : String(err);
      throw new NextFrameApiError(ApiErrorCode.NETWORK, msg);
    } finally {
      clearTimeout(timer);
    }
  }

  private statusToErrorCode(status: number): ApiErrorCode {
    switch (status) {
      case 400: return ApiErrorCode.BAD_REQUEST;
      case 404: return ApiErrorCode.NOT_FOUND;
      case 429: return ApiErrorCode.RATE_LIMITED;
      case 502: return ApiErrorCode.SERVER_ERROR;
      case 504: return ApiErrorCode.TIMEOUT;
      default: return status >= 500 ? ApiErrorCode.SERVER_ERROR : ApiErrorCode.BAD_REQUEST;
    }
  }
}
