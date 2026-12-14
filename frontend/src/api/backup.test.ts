/**
 * Backup API contract tests.
 *
 * The backend is implemented in parallel (server/routers/backup_router.py), so
 * these tests pin the wire contract the settings panel depends on: URL
 * encoding of the project path, response parsing, newest-first ordering, and
 * the error shapes (HTTP detail, non-JSON body, offline backend, malformed
 * payload). Only global.fetch is mocked — no test touches the network.
 */

import { createElement, useEffect } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import '../i18n';
import { SettingsPanel } from '../components/SettingsPanel';
import { Toast } from '../components/Toast';
import { AppProvider, useDispatch } from '../context/AppContext';
import {
  BackupApiError,
  createBackup,
  formatBackupSize,
  formatBackupTime,
  listBackups,
  restoreBackup,
  sortBackupsNewestFirst,
} from './backup';

interface FetchCall {
  url: string;
  init?: RequestInit;
}

function jsonResponse(
  body: unknown,
  init: { status?: number; statusText?: string } = {},
): Response {
  const status = init.status ?? 200;
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: init.statusText ?? '',
    json: async () => body,
  } as unknown as Response;
}

function errorResponse(
  body: unknown,
  status = 500,
  statusText = 'Internal Server Error',
): Response {
  return jsonResponse(body, { status, statusText });
}

function mockFetch(
  handler: (url: string, init?: RequestInit) => Response | Promise<Response>,
): { calls: FetchCall[]; fn: ReturnType<typeof vi.fn> } {
  const calls: FetchCall[] = [];
  const fn = vi.fn(async (input: unknown, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    return handler(url, init);
  });
  vi.stubGlobal('fetch', fn);
  return { calls, fn };
}

async function captureError(promise: Promise<unknown>): Promise<BackupApiError> {
  try {
    await promise;
  } catch (err) {
    return err as BackupApiError;
  }
  throw new Error('Expected the backup request to reject');
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('listBackups', () => {
  it('GETs /api/backup/list with an encoded folder_path', async () => {
    const folder = 'C:\\Users\\me\\My Novel & 续写#1';
    const { calls } = mockFetch(() =>
      jsonResponse({ status: 'ok', backups: [], count: 0 }),
    );

    const result = await listBackups('http://127.0.0.1:8001', folder);

    expect(result).toEqual({ backups: [], count: 0 });
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe(
      `http://127.0.0.1:8001/api/backup/list?folder_path=${encodeURIComponent(folder)}`,
    );
    // Spaces, ampersands, hashes, backslashes and CJK must all be escaped.
    expect(calls[0].url).toContain('C%3A%5CUsers%5Cme%5CMy%20Novel%20%26%20%E7%BB%AD%E5%86%99%231');
    expect(calls[0].init?.method).toBe('GET');
    expect(calls[0].init?.body).toBeUndefined();
  });

  it('normalises a trailing slash on backendUrl', async () => {
    const { calls } = mockFetch(() =>
      jsonResponse({ status: 'ok', backups: [], count: 0 }),
    );

    await listBackups('http://localhost:8001/', 'C:\\novel');

    expect(calls[0].url).toBe(
      `http://localhost:8001/api/backup/list?folder_path=${encodeURIComponent('C:\\novel')}`,
    );
  });

  it('parses entries and returns them newest first', async () => {
    mockFetch(() =>
      jsonResponse({
        status: 'ok',
        count: 4,
        backups: [
          { name: 'backup_20261213_090000.zip', size_bytes: 2048, created: '2026-12-13T09:00:00' },
          { name: 'backup_20261214_211748.zip', size_bytes: 1536, created: '2026-12-14T21:17:48' },
          { name: 'backup_20261214_210000.zip', size_bytes: 0, created: '2026-12-14T21:00:00' },
          { name: '', size_bytes: 10, created: '2026-12-14T22:00:00' },
        ],
      }),
    );

    const result = await listBackups('http://127.0.0.1:8001', 'C:\\novel');

    expect(result.count).toBe(3);
    expect(result.backups.map((b) => b.name)).toEqual([
      'backup_20261214_211748.zip',
      'backup_20261214_210000.zip',
      'backup_20261213_090000.zip',
    ]);
    expect(result.backups[0]).toEqual({
      name: 'backup_20261214_211748.zip',
      size_bytes: 1536,
      created: '2026-12-14T21:17:48',
    });
  });

  it('handles an empty backup directory', async () => {
    mockFetch(() => jsonResponse({ status: 'ok', backups: [], count: 0 }));

    await expect(listBackups('http://127.0.0.1:8001', 'C:\\novel')).resolves.toEqual({
      backups: [],
      count: 0,
    });
  });

  it('throws an http error carrying the backend detail', async () => {
    mockFetch(() =>
      errorResponse({ detail: 'Project folder not found: C:\\nope' }, 404, 'Not Found'),
    );

    const err = await captureError(listBackups('http://127.0.0.1:8001', 'C:\\nope'));

    expect(err).toBeInstanceOf(BackupApiError);
    expect(err.name).toBe('BackupApiError');
    expect(err.kind).toBe('http');
    expect(err.status).toBe(404);
    expect(err.message).toBe('Project folder not found: C:\\nope');
    expect(err.detail).toBe('Project folder not found: C:\\nope');
  });

  it('joins FastAPI validation-array details into one message', async () => {
    mockFetch(() =>
      errorResponse(
        {
          detail: [
            { loc: ['query', 'folder_path'], msg: 'field required' },
            { msg: 'must not be empty' },
          ],
        },
        422,
        'Unprocessable Entity',
      ),
    );

    const err = await captureError(listBackups('http://127.0.0.1:8001', ''));

    expect(err.kind).toBe('http');
    expect(err.status).toBe(422);
    expect(err.message).toBe('field required; must not be empty');
    expect(err.detail).toBe('field required; must not be empty');
  });

  it('falls back to status text when the error body is not JSON', async () => {
    mockFetch(
      () =>
        ({
          ok: false,
          status: 503,
          statusText: 'Service Unavailable',
          json: async () => {
            throw new SyntaxError('Unexpected token < in JSON');
          },
        }) as unknown as Response,
    );

    const err = await captureError(listBackups('http://127.0.0.1:8001', 'C:\\novel'));

    expect(err.kind).toBe('http');
    expect(err.status).toBe(503);
    expect(err.message).toBe('Failed to load backups (HTTP 503)');
    expect(err.detail).toBeNull();
  });

  it('maps a network failure to kind "network" with status 0', async () => {
    mockFetch(() => {
      throw new TypeError('Failed to fetch');
    });

    const err = await captureError(listBackups('http://127.0.0.1:8001', 'C:\\novel'));

    expect(err.kind).toBe('network');
    expect(err.status).toBe(0);
  });

  it('rejects a 2xx payload with a non-ok status and surfaces its detail', async () => {
    mockFetch(() =>
      jsonResponse({ status: 'error', detail: 'Backup directory is unreadable' }),
    );

    const err = await captureError(listBackups('http://127.0.0.1:8001', 'C:\\novel'));

    expect(err.kind).toBe('http');
    expect(err.message).toBe('Backup directory is unreadable');
    expect(err.detail).toBe('Backup directory is unreadable');
  });

  it('rejects a 2xx payload with a non-ok status and no detail as malformed', async () => {
    mockFetch(() => jsonResponse({ status: 'error' }));

    const err = await captureError(listBackups('http://127.0.0.1:8001', 'C:\\novel'));

    expect(err.kind).toBe('malformed');
    expect(err.status).toBe(200);
    expect(err.detail).toBeNull();
  });

  it('rejects a payload that is missing the backups array', async () => {
    mockFetch(() => jsonResponse({ status: 'ok', count: 0 }));

    const err = await captureError(listBackups('http://127.0.0.1:8001', 'C:\\novel'));

    expect(err.kind).toBe('malformed');
    expect(err.status).toBe(200);
  });

  it('rejects an unreadable 2xx JSON body as malformed', async () => {
    mockFetch(
      () =>
        ({
          ok: true,
          status: 200,
          statusText: 'OK',
          json: async () => {
            throw new Error('bad json');
          },
        }) as unknown as Response,
    );

    const err = await captureError(listBackups('http://127.0.0.1:8001', 'C:\\novel'));

    expect(err.kind).toBe('malformed');
    expect(err.status).toBe(200);
  });
});

describe('restoreBackup', () => {
  it('POSTs folder_path + backup_name and parses the result', async () => {
    const { calls } = mockFetch(() =>
      jsonResponse({
        status: 'ok',
        backup_name: 'backup_20261214_211748.zip',
        restored: 12,
        safety_backup: 'backup_20261214_212000.zip',
      }),
    );

    const result = await restoreBackup(
      'http://127.0.0.1:8001/',
      'C:\\My Novel',
      'backup_20261214_211748.zip',
    );

    expect(result).toEqual({
      backup_name: 'backup_20261214_211748.zip',
      restored: 12,
      safety_backup: 'backup_20261214_212000.zip',
    });
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe('http://127.0.0.1:8001/api/backup/restore');
    expect(calls[0].init?.method).toBe('POST');
    expect(calls[0].init?.headers).toEqual({ 'Content-Type': 'application/json' });
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({
      folder_path: 'C:\\My Novel',
      backup_name: 'backup_20261214_211748.zip',
    });
  });

  it('treats a null/missing safety_backup as null and falls back to the requested name', async () => {
    mockFetch(() =>
      jsonResponse({ status: 'ok', backup_name: '', restored: 0, safety_backup: null }),
    );

    const result = await restoreBackup(
      'http://127.0.0.1:8001',
      'C:\\novel',
      'backup_20261214_211748.zip',
    );

    expect(result).toEqual({
      backup_name: 'backup_20261214_211748.zip',
      restored: 0,
      safety_backup: null,
    });
  });

  it('surfaces a 400 validation error from the backend', async () => {
    mockFetch(() =>
      errorResponse({ detail: 'Invalid backup name' }, 400, 'Bad Request'),
    );

    const err = await captureError(
      restoreBackup('http://127.0.0.1:8001', 'C:\\novel', '../evil.zip'),
    );

    expect(err.kind).toBe('http');
    expect(err.status).toBe(400);
    expect(err.message).toBe('Invalid backup name');
    expect(err.detail).toBe('Invalid backup name');
  });

  it('rejects a restore payload without a numeric restored count', async () => {
    mockFetch(() =>
      jsonResponse({ status: 'ok', backup_name: 'backup_20261214_211748.zip' }),
    );

    const err = await captureError(
      restoreBackup('http://127.0.0.1:8001', 'C:\\novel', 'backup_20261214_211748.zip'),
    );

    expect(err.kind).toBe('malformed');
  });

  it('maps a refused connection to kind "network"', async () => {
    mockFetch(() => {
      throw new TypeError('fetch failed');
    });

    const err = await captureError(
      restoreBackup('http://127.0.0.1:8001', 'C:\\novel', 'backup_20261214_211748.zip'),
    );

    expect(err.kind).toBe('network');
    expect(err.status).toBe(0);
  });
});

describe('createBackup', () => {
  it('POSTs folder_path + keep_count and parses the created backup', async () => {
    const { calls } = mockFetch(() =>
      jsonResponse({
        status: 'ok',
        backup_name: 'backup_20261214_211748_123456.zip',
        path: 'C:\\novel\\_backups\\backup_20261214_211748_123456.zip',
        kept_count: 5,
        removed_count: 1,
      }),
    );

    const result = await createBackup('http://127.0.0.1:8001', 'C:\\novel', 5);

    expect(result).toEqual({
      backup_name: 'backup_20261214_211748_123456.zip',
      path: 'C:\\novel\\_backups\\backup_20261214_211748_123456.zip',
      kept_count: 5,
      removed_count: 1,
    });
    expect(calls[0].url).toBe('http://127.0.0.1:8001/api/backup/create');
    expect(calls[0].init?.method).toBe('POST');
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({
      folder_path: 'C:\\novel',
      keep_count: 5,
    });
  });

  it('defaults keep_count to 10', async () => {
    const { calls } = mockFetch(() =>
      jsonResponse({ status: 'ok', backup_name: 'b.zip', path: 'p', kept_count: 10 }),
    );

    await createBackup('http://127.0.0.1:8001', 'C:\\novel');

    expect(JSON.parse(String(calls[0].init?.body))).toEqual({
      folder_path: 'C:\\novel',
      keep_count: 10,
    });
  });

  it('surfaces a 404 when the project folder vanished', async () => {
    mockFetch(() =>
      errorResponse({ detail: 'Project folder not found: C:\\gone' }, 404, 'Not Found'),
    );

    const err = await captureError(createBackup('http://127.0.0.1:8001', 'C:\\gone', 10));

    expect(err.kind).toBe('http');
    expect(err.status).toBe(404);
    expect(err.message).toBe('Project folder not found: C:\\gone');
    expect(err.detail).toBe('Project folder not found: C:\\gone');
  });
});

describe('sortBackupsNewestFirst', () => {
  it('falls back to descending name order when timestamps are missing or invalid', () => {
    const sorted = sortBackupsNewestFirst([
      { name: 'backup_20261213_090000.zip', size_bytes: 0, created: '' },
      { name: 'backup_20261214_211748.zip', size_bytes: 0, created: 'not-a-date' },
      { name: 'backup_20261214_210000.zip', size_bytes: 0, created: '2026-12-14T21:00:00' },
    ]);

    expect(sorted.map((b) => b.name)).toEqual([
      'backup_20261214_210000.zip',
      'backup_20261214_211748.zip',
      'backup_20261213_090000.zip',
    ]);
  });

  it('does not mutate the input array', () => {
    const input = [
      { name: 'a', size_bytes: 0, created: '2026-01-01T00:00:00' },
      { name: 'b', size_bytes: 0, created: '2026-02-01T00:00:00' },
    ];
    sortBackupsNewestFirst(input);
    expect(input.map((b) => b.name)).toEqual(['a', 'b']);
  });
});

describe('formatBackupSize', () => {
  it('renders human-readable sizes', () => {
    expect(formatBackupSize(0)).toBe('0 B');
    expect(formatBackupSize(-5)).toBe('0 B');
    expect(formatBackupSize(Number.NaN)).toBe('0 B');
    expect(formatBackupSize(512)).toBe('512 B');
    expect(formatBackupSize(1023)).toBe('1023 B');
    expect(formatBackupSize(1024)).toBe('1 KB');
    expect(formatBackupSize(1536)).toBe('1.5 KB');
    expect(formatBackupSize(10 * 1024)).toBe('10 KB');
    expect(formatBackupSize(1024 * 1024 * 1.25)).toBe('1.3 MB');
    expect(formatBackupSize(1024 * 1024 * 1024 * 2)).toBe('2 GB');
  });
});

describe('formatBackupTime', () => {
  it('formats a local timestamp as YYYY-MM-DD HH:mm:ss', () => {
    expect(formatBackupTime('2026-12-14T21:17:48')).toBe('2026-12-14 21:17:48');
    expect(formatBackupTime('2026-01-02T03:04:05')).toBe('2026-01-02 03:04:05');
  });

  it('preserves unparseable timestamps and marks an empty one', () => {
    expect(formatBackupTime('not-a-date')).toBe('not-a-date');
    expect(formatBackupTime('')).toBe('—');
  });
});

// ── SettingsPanel backup UI ──
//
// The panel is the only caller of these endpoints, so the flow is exercised
// through the real component: list on open, inline empty/error states, the
// confirmation gate before restoring, toasts, list refresh after
// create/restore. Every request still goes through the fetch mock above.

interface UiRoute {
  fragment: string;
  respond: (init?: RequestInit) => Response;
}

function mockUiBackend(extra: UiRoute[]): FetchCall[] {
  const routes: UiRoute[] = [
    { fragment: '/api/attach/packs', respond: () => jsonResponse({ packs: [] }) },
    { fragment: '/api/config', respond: () => jsonResponse({ config: {} }) },
    ...extra,
  ];
  const calls: FetchCall[] = [];
  const fn = vi.fn(async (input: unknown, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    const route = routes.find((r) => url.includes(r.fragment));
    return route ? route.respond(init) : jsonResponse({ status: 'ok' });
  });
  vi.stubGlobal('fetch', fn);
  return calls;
}

function SettingsHarness({ folderPath }: { folderPath: string }) {
  const dispatch = useDispatch();
  useEffect(() => {
    dispatch({
      type: 'SETTINGS_UPDATE',
      payload: { folderPath, backendUrl: 'http://127.0.0.1:8001' },
    });
  }, [dispatch, folderPath]);
  // Plain createElement: this file is `.ts` (within the task's write scope),
  // so JSX syntax is not available here.
  return createElement(
    'div',
    null,
    createElement(SettingsPanel, { open: true, onClose: () => {} }),
    createElement(Toast, null),
  );
}

async function renderSettings(folderPath: string) {
  let utils!: ReturnType<typeof render>;
  await act(async () => {
    utils = render(
      createElement(
        AppProvider,
        null,
        createElement(SettingsHarness, { folderPath }),
      ),
    );
  });
  return utils;
}

describe('SettingsPanel backup UI', () => {
  it('lists backups newest first and restores only after confirmation', async () => {
    const backups = [
      { name: 'backup_20261213_090000.zip', size_bytes: 2048, created: '2026-12-13T09:00:00' },
      { name: 'backup_20261214_211748.zip', size_bytes: 1536, created: '2026-12-14T21:17:48' },
    ];
    const safety = 'backup_20261214_212000.zip';
    const calls = mockUiBackend([
      {
        fragment: '/api/backup/list',
        respond: () => jsonResponse({ status: 'ok', backups, count: backups.length }),
      },
      {
        fragment: '/api/backup/restore',
        respond: () =>
          jsonResponse({
            status: 'ok',
            backup_name: 'backup_20261214_211748.zip',
            restored: 7,
            safety_backup: safety,
          }),
      },
    ]);

    const { container } = await renderSettings('C:\\My Novel');

    await waitFor(() => expect(container.querySelectorAll('.nf-backup-item')).toHaveLength(2));
    const listCalls = calls.filter((c) => c.url.includes('/api/backup/list'));
    expect(listCalls).toHaveLength(1);
    expect(listCalls[0].url).toBe(
      `http://127.0.0.1:8001/api/backup/list?folder_path=${encodeURIComponent('C:\\My Novel')}`,
    );
    expect(listCalls[0].init?.method).toBe('GET');

    const rows = [...container.querySelectorAll('.nf-backup-item')];
    expect(rows.map((row) => row.querySelector('.nf-backup-name')?.textContent)).toEqual([
      'backup_20261214_211748.zip',
      'backup_20261213_090000.zip',
    ]);
    expect(rows[0].querySelector('.nf-backup-time')?.textContent).toBe('2026-12-14 21:17:48');
    expect(rows[0].querySelector('.nf-backup-size')?.textContent).toBe('1.5 KB');
    expect(rows[0].querySelector('.nf-backup-name')?.getAttribute('title')).toBe(
      'backup_20261214_211748.zip',
    );
    expect(rows[1].querySelector('.nf-backup-time')?.textContent).toBe('2026-12-13 09:00:00');
    expect(rows[1].querySelector('.nf-backup-size')?.textContent).toBe('2 KB');

    // Opening the confirmation must not restore anything yet.
    const restoreButton = rows[0].querySelector('.nf-backup-restore') as HTMLButtonElement;
    expect(restoreButton.textContent).toBe('恢复');
    fireEvent.click(restoreButton);
    const dialog = await screen.findByRole('dialog');
    expect(dialog.textContent).toContain('恢复备份');
    expect(dialog.textContent).toContain('backup_20261214_211748.zip');
    expect(dialog.textContent).toContain('恢复前会自动为当前状态创建一份安全备份。');
    expect(calls.some((c) => c.url.includes('/api/backup/restore'))).toBe(false);

    // Cancelling leaves everything untouched.
    fireEvent.click(within(dialog).getByRole('button', { name: '取消' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(calls.some((c) => c.url.includes('/api/backup/restore'))).toBe(false);

    // Confirming restores the chosen backup.
    fireEvent.click(rows[0].querySelector('.nf-backup-restore') as HTMLButtonElement);
    const confirmDialog = await screen.findByRole('dialog');
    fireEvent.click(within(confirmDialog).getByRole('button', { name: /确认恢复/ }));

    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/backup/restore'))).toBe(true));
    const restoreCall = calls.find((c) => c.url.includes('/api/backup/restore'))!;
    expect(restoreCall.url).toBe('http://127.0.0.1:8001/api/backup/restore');
    expect(restoreCall.init?.method).toBe('POST');
    expect(JSON.parse(String(restoreCall.init?.body))).toEqual({
      folder_path: 'C:\\My Novel',
      backup_name: 'backup_20261214_211748.zip',
    });

    // The dialog closes, the safety backup is reported, and the list reloads.
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(
      await screen.findByText(`恢复完成，已恢复 7 个文件；恢复前的安全备份：${safety}`),
    ).toBeTruthy();
    await waitFor(() =>
      expect(calls.filter((c) => c.url.includes('/api/backup/list')).length).toBeGreaterThanOrEqual(2),
    );
    await waitFor(() => {
      const button = container.querySelector('.nf-backup-restore') as HTMLButtonElement;
      expect(button.disabled).toBe(false);
    });
  });

  it('shows the empty state with no backups and refreshes after 立即备份 succeeds', async () => {
    const calls = mockUiBackend([
      {
        fragment: '/api/backup/list',
        respond: () => jsonResponse({ status: 'ok', backups: [], count: 0 }),
      },
      {
        fragment: '/api/backup/create',
        respond: () =>
          jsonResponse({
            status: 'ok',
            backup_name: 'backup_20261214_212000.zip',
            path: 'C:\\novel\\_backups\\backup_20261214_212000.zip',
            kept_count: 1,
            removed_count: 0,
          }),
      },
    ]);

    await renderSettings('C:\\novel');
    expect(await screen.findByText('还没有备份。点击「立即备份」创建第一份。')).toBeTruthy();
    expect(calls.filter((c) => c.url.includes('/api/backup/list'))).toHaveLength(1);

    fireEvent.click(screen.getByRole('button', { name: '立即备份' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/backup/create'))).toBe(true));
    const createCall = calls.find((c) => c.url.includes('/api/backup/create'))!;
    expect(createCall.url).toBe('http://127.0.0.1:8001/api/backup/create');
    expect(createCall.init?.method).toBe('POST');
    expect(JSON.parse(String(createCall.init?.body))).toEqual({
      folder_path: 'C:\\novel',
      keep_count: 10,
    });
    expect(await screen.findByText('备份完成')).toBeTruthy();
    await waitFor(() =>
      expect(calls.filter((c) => c.url.includes('/api/backup/list')).length).toBeGreaterThan(1),
    );
  });

  it('explains the missing-folder state and does not query the backend for backups', async () => {
    const calls = mockUiBackend([]);
    await renderSettings('');
    expect(
      screen.getByText('先在「项目」中设置项目文件夹，这里会列出可恢复的备份。'),
    ).toBeTruthy();
    expect(calls.some((c) => c.url.includes('/api/backup/list'))).toBe(false);
    const backupNow = screen.getByRole('button', { name: '立即备份' }) as HTMLButtonElement;
    expect(backupNow.disabled).toBe(true);
    expect(backupNow.getAttribute('title')).toBe('请先设置项目文件夹');
  });

  it('shows an inline error when the backup list fails to load', async () => {
    mockUiBackend([
      {
        fragment: '/api/backup/list',
        respond: () => errorResponse({ detail: 'Project folder not found: C:\\gone' }, 404, 'Not Found'),
      },
    ]);

    const { container } = await renderSettings('C:\\gone');
    await waitFor(() => {
      expect(container.querySelector('.nf-backup-error')?.textContent).toContain(
        '加载备份列表失败：Project folder not found: C:\\gone',
      );
    });
    expect(container.querySelectorAll('.nf-backup-item')).toHaveLength(0);
    expect(container.querySelector('.nf-backup-empty')).toBeNull();
  });

  it('uses a localized fallback when an HTTP error carries no JSON detail', async () => {
    mockUiBackend([
      {
        fragment: '/api/backup/list',
        respond: () =>
          ({
            ok: false,
            status: 502,
            statusText: 'Bad Gateway',
            json: async () => {
              throw new SyntaxError('Unexpected token <');
            },
          }) as unknown as Response,
      },
    ]);

    const { container } = await renderSettings('C:\\novel');
    await waitFor(() => {
      expect(container.querySelector('.nf-backup-error')?.textContent).toContain(
        '加载备份列表失败：后端返回错误（HTTP 502）',
      );
    });
    // The English dev fallback from the API layer must never reach the UI.
    expect(container.querySelector('.nf-backup-error')?.textContent).not.toContain('Failed to load');
  });

  it('reports a failed restore as an error toast and closes the dialog', async () => {
    const backups = [
      { name: 'backup_20261214_211748.zip', size_bytes: 1536, created: '2026-12-14T21:17:48' },
    ];
    const calls = mockUiBackend([
      {
        fragment: '/api/backup/list',
        respond: () => jsonResponse({ status: 'ok', backups, count: 1 }),
      },
      {
        fragment: '/api/backup/restore',
        respond: () => errorResponse({ detail: 'Zip is corrupt' }, 400, 'Bad Request'),
      },
    ]);

    const { container } = await renderSettings('C:\\novel');
    await waitFor(() => expect(container.querySelectorAll('.nf-backup-item')).toHaveLength(1));
    fireEvent.click(container.querySelector('.nf-backup-restore') as HTMLButtonElement);
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: /确认恢复/ }));

    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/backup/restore'))).toBe(true));
    expect(await screen.findByText('恢复失败：Zip is corrupt')).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    // A failed restore must not refresh or clear the backup list.
    expect(calls.filter((c) => c.url.includes('/api/backup/list'))).toHaveLength(1);
    expect(container.querySelectorAll('.nf-backup-item')).toHaveLength(1);
  });
});
