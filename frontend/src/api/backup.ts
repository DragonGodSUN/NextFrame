/**
 * Backup API — list, create and restore project snapshots.
 *
 * Backend routes (server/routers/backup_router.py):
 *   GET  /api/backup/list?folder_path=<encoded>
 *        -> { status, backups: [{ name, size_bytes, created }], count }
 *   POST /api/backup/restore body { folder_path, backup_name }
 *        -> { status, backup_name, restored, safety_backup }
 *   POST /api/backup/create body { folder_path, keep_count }
 *        -> { status, backup_name, path, kept_count, removed_count }
 *
 * This module is transport-only: it never writes to the project itself, and
 * every failure is normalised into a BackupApiError carrying the HTTP status
 * (0 for network failures) plus the backend's `detail` when one was returned.
 */

export interface BackupEntry {
  name: string;
  size_bytes: number;
  /** Timestamp supplied by the backend, e.g. "2026-12-14T21:17:48". */
  created: string;
}

export interface BackupListResult {
  backups: BackupEntry[];
  count: number;
}

export interface RestoreBackupResult {
  backup_name: string;
  /** Number of files written back into the project folder. */
  restored: number;
  /** Name of the safety backup taken before restoring, or null if none. */
  safety_backup: string | null;
}

export interface CreateBackupResult {
  backup_name: string;
  path: string;
  kept_count: number;
  removed_count: number;
}

/**
 * `network`   — fetch itself failed (backend offline / refused).
 * `http`      — the backend answered with an error status or `status !== "ok"`;
 *               `message` is the server's `detail` when available.
 * `malformed` — the backend replied 2xx but the payload did not match the
 *               contract; `message` is a developer-facing description and the
 *               UI should show its own translated "unexpected response" text.
 */
export type BackupErrorKind = 'network' | 'http' | 'malformed';

export class BackupApiError extends Error {
  readonly status: number;
  readonly kind: BackupErrorKind;
  /**
   * Server-provided `detail` when the backend sent one. The UI shows this
   * directly and only falls back to localized text when it is null, so our
   * own English fallback messages never leak into a non-English interface.
   */
  readonly detail: string | null;

  constructor(
    message: string,
    status: number,
    kind: BackupErrorKind,
    detail: string | null = null,
  ) {
    super(message);
    this.name = 'BackupApiError';
    this.status = status;
    this.kind = kind;
    this.detail = detail;
  }
}

function apiBase(backendUrl: string): string {
  return backendUrl.replace(/\/+$/, '');
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** Pull a human-readable message out of FastAPI's error payload. */
async function readErrorDetail(resp: Response): Promise<string> {
  let payload: unknown;
  try {
    payload = await resp.json();
  } catch {
    return '';
  }
  if (typeof payload === 'string') return payload.trim();
  if (!isRecord(payload)) return '';
  const detail = payload.detail ?? payload.error ?? payload.message;
  if (typeof detail === 'string') return detail.trim();
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (isRecord(item) && typeof item.msg === 'string') return item.msg;
        return '';
      })
      .filter((part) => part.length > 0)
      .join('; ');
  }
  return '';
}

async function requestJson(
  url: string,
  init: RequestInit,
  fallbackMessage: string,
): Promise<{ data: unknown; status: number }> {
  let resp: Response;
  try {
    resp = await fetch(url, init);
  } catch {
    throw new BackupApiError('Cannot reach the NextFrame backend', 0, 'network');
  }

  const status = typeof resp.status === 'number' && resp.status > 0 ? resp.status : 0;

  if (!resp.ok) {
    const detail = await readErrorDetail(resp);
    const message = detail || `${fallbackMessage}${status ? ` (HTTP ${status})` : ''}`;
    throw new BackupApiError(message, status, 'http', detail || null);
  }

  let data: unknown;
  try {
    data = await resp.json();
  } catch {
    throw new BackupApiError(
      'Backend returned an unreadable JSON response',
      status || 200,
      'malformed',
    );
  }
  return { data, status: status || 200 };
}

/** A 2xx body can still carry `{status: "error", detail: "..."}`. */
function assertStatusOk(
  data: Record<string, unknown>,
  fallbackMessage: string,
  status: number,
): void {
  if (data.status === undefined || data.status === 'ok') return;
  const detail =
    typeof data.detail === 'string'
      ? data.detail.trim()
      : typeof data.error === 'string'
        ? data.error.trim()
        : '';
  if (detail) throw new BackupApiError(detail, status, 'http', detail);
  throw new BackupApiError(fallbackMessage, status, 'malformed');
}

function normalizeBackup(raw: unknown): BackupEntry | null {
  if (!isRecord(raw)) return null;
  const name = typeof raw.name === 'string' ? raw.name.trim() : '';
  if (!name) return null;
  const rawSize = typeof raw.size_bytes === 'number' ? raw.size_bytes : Number(raw.size_bytes);
  const size = Number.isFinite(rawSize) && rawSize >= 0 ? rawSize : 0;
  const created = typeof raw.created === 'string' ? raw.created : '';
  return { name, size_bytes: size, created };
}

/**
 * Newest first. The backend already sorts, but the UI relies on this ordering
 * for its "latest backup on top" promise, so keep it defensive: invalid
 * timestamps fall back to descending name order (names embed the timestamp).
 */
export function sortBackupsNewestFirst(backups: BackupEntry[]): BackupEntry[] {
  return [...backups].sort((a, b) => {
    const ta = Date.parse(a.created);
    const tb = Date.parse(b.created);
    const aValid = !Number.isNaN(ta);
    const bValid = !Number.isNaN(tb);
    if (aValid && bValid && ta !== tb) return tb - ta;
    if (aValid !== bValid) return aValid ? -1 : 1;
    return b.name.localeCompare(a.name);
  });
}

export async function listBackups(
  backendUrl: string,
  folderPath: string,
): Promise<BackupListResult> {
  const url = `${apiBase(backendUrl)}/api/backup/list?folder_path=${encodeURIComponent(folderPath)}`;
  const { data, status } = await requestJson(url, { method: 'GET' }, 'Failed to load backups');
  if (!isRecord(data)) {
    throw new BackupApiError('Backend returned an unexpected backup list', status, 'malformed');
  }
  assertStatusOk(data, 'Failed to load backups', status);
  if (!Array.isArray(data.backups)) {
    throw new BackupApiError('Backend returned an unexpected backup list', status, 'malformed');
  }
  const backups = sortBackupsNewestFirst(
    data.backups.map(normalizeBackup).filter((entry): entry is BackupEntry => entry !== null),
  );
  return { backups, count: backups.length };
}

export async function restoreBackup(
  backendUrl: string,
  folderPath: string,
  backupName: string,
): Promise<RestoreBackupResult> {
  const url = `${apiBase(backendUrl)}/api/backup/restore`;
  const { data, status } = await requestJson(
    url,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ folder_path: folderPath, backup_name: backupName }),
    },
    'Failed to restore backup',
  );
  if (!isRecord(data)) {
    throw new BackupApiError('Backend returned an unexpected restore result', status, 'malformed');
  }
  assertStatusOk(data, 'Failed to restore backup', status);
  const restored = typeof data.restored === 'number' ? data.restored : Number(data.restored);
  if (!Number.isFinite(restored) || restored < 0) {
    throw new BackupApiError('Backend returned an unexpected restore result', status, 'malformed');
  }
  const safety =
    typeof data.safety_backup === 'string' && data.safety_backup.trim()
      ? data.safety_backup
      : null;
  return {
    backup_name:
      typeof data.backup_name === 'string' && data.backup_name ? data.backup_name : backupName,
    restored,
    safety_backup: safety,
  };
}

export async function createBackup(
  backendUrl: string,
  folderPath: string,
  keepCount = 10,
): Promise<CreateBackupResult> {
  const url = `${apiBase(backendUrl)}/api/backup/create`;
  const { data, status } = await requestJson(
    url,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ folder_path: folderPath, keep_count: keepCount }),
    },
    'Failed to create backup',
  );
  if (!isRecord(data)) {
    throw new BackupApiError('Backend returned an unexpected backup result', status, 'malformed');
  }
  assertStatusOk(data, 'Failed to create backup', status);
  const toCount = (value: unknown): number => {
    const n = typeof value === 'number' ? value : Number(value);
    return Number.isFinite(n) && n >= 0 ? n : 0;
  };
  return {
    backup_name: typeof data.backup_name === 'string' ? data.backup_name : '',
    path: typeof data.path === 'string' ? data.path : '',
    kept_count: toCount(data.kept_count),
    removed_count: toCount(data.removed_count),
  };
}

const SIZE_UNITS = ['B', 'KB', 'MB', 'GB', 'TB'] as const;

/** Human-readable byte size for the compact backup list ("1.5 KB", "12 MB"). */
export function formatBackupSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < SIZE_UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const rounded = unit === 0 || value >= 10 ? Math.round(value) : Number(value.toFixed(1));
  return `${rounded} ${SIZE_UNITS[unit]}`;
}

/**
 * "YYYY-MM-DD HH:mm:ss" in the viewer's local time. Falls back to the raw
 * backend string when it cannot be parsed, so an odd timestamp is still shown
 * instead of disappearing.
 */
export function formatBackupTime(created: string): string {
  const raw = (created ?? '').trim();
  if (!raw) return '—';
  const date = new Date(raw);
  if (Number.isNaN(date.getTime())) return raw;
  const pad = (n: number) => String(n).padStart(2, '0');
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ` +
    `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
  );
}
