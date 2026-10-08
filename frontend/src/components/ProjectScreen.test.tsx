/**
 * Tests for ProjectScreen's "open project" flow.
 *
 * Regression cover for a real bug: the screen used to open the project folder
 * through `<input type="file" webkitdirectory>`. Browsers treat that as an
 * *upload* control, so the dialog's confirm button read 「上传」, and it never
 * reveals an absolute path — the old code had to follow it with a `prompt()`
 * asking the user to type the path by hand. The screen now asks the backend for
 * a native folder dialog, with a manual path box as the fallback.
 */

import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';

import '../i18n'; // real zh-CN strings, so assertions read like the UI
import { ProjectScreen } from './ProjectScreen';
import { AppProvider, useApp } from '../context/AppContext';

// ── Harness ──

/** Exposes the state the screen mutates, so tests can assert on it. */
function Probe() {
  const { settings, toast } = useApp();
  return (
    <>
      <span data-testid="folder">{settings.folderPath}</span>
      <span data-testid="toast">{typeof toast === 'string' ? toast : ''}</span>
    </>
  );
}

type Routes = Record<string, unknown>;

/**
 * Route-based fetch stub. Keys are URL fragments; the first match wins.
 * Unmatched requests resolve to `{}` so incidental calls stay harmless.
 */
function mockFetch(routes: Routes) {
  const calls: Array<{ url: string; init?: RequestInit }> = [];
  (globalThis as any).fetch = vi.fn(async (url: unknown, init?: RequestInit) => {
    const href = String(url);
    calls.push({ url: href, init });
    for (const [fragment, payload] of Object.entries(routes)) {
      if (href.includes(fragment)) {
        return { ok: true, json: async () => payload } as unknown as Response;
      }
    }
    return { ok: true, json: async () => ({}) } as unknown as Response;
  });
  return calls;
}

const BASE_ROUTES: Routes = {
  '/api/projects/default-path': { status: 'ok', path: 'D:\\projects' },
  '/api/projects/list': { status: 'ok', projects: [] },
};

/**
 * Render inside `act` so the mount-time project fetches settle before the test
 * body runs — otherwise every case emits noisy "not wrapped in act" warnings
 * that bury real failures.
 */
async function renderScreen() {
  const onProjectOpen = vi.fn();
  let utils!: ReturnType<typeof render>;
  await act(async () => {
    utils = render(
      <AppProvider>
        <ProjectScreen onProjectOpen={onProjectOpen} />
        <Probe />
      </AppProvider>,
    );
  });
  return { onProjectOpen, ...utils };
}

/** The primary 📂 button, and the manual-entry row. */
function pickButton(container: HTMLElement) {
  return container.querySelector('.nf-project-actions .nf-btn') as HTMLButtonElement;
}
function manualInput(container: HTMLElement) {
  return container.querySelector('.nf-project-manual-row input') as HTMLInputElement;
}
function manualButton(container: HTMLElement) {
  return container.querySelector('.nf-project-manual-row .nf-btn') as HTMLButtonElement;
}

beforeEach(() => {
  (globalThis as any).fetch = vi.fn();
});

// ── The bug itself ──

describe('ProjectScreen: no file-upload control', () => {
  it('renders no input[type=file] anywhere', async () => {
    mockFetch(BASE_ROUTES);
    const { container } = await renderScreen();
    // The presence of one is exactly what made the browser say 「上传」.
    expect(container.querySelectorAll('input[type="file"]')).toHaveLength(0);
  });

  it('does not fall back to window.prompt for the path', async () => {
    // prompt() is the tell that the picker could not deliver a real path.
    const promptSpy = vi.fn();
    (window as any).prompt = promptSpy;
    mockFetch({ ...BASE_ROUTES, '/api/system/pick-folder': { status: 'cancelled' } });

    const { container } = await renderScreen();
    fireEvent.click(pickButton(container));
    await waitFor(() => expect((globalThis as any).fetch).toHaveBeenCalled());

    expect(promptSpy).not.toHaveBeenCalled();
  });
});

// ── Native picker ──

describe('ProjectScreen: native folder picker', () => {
  it('opens the chosen folder', async () => {
    mockFetch({
      ...BASE_ROUTES,
      '/api/system/pick-folder': { status: 'ok', path: 'D:\\我的小说' },
    });
    const { container, onProjectOpen, getByTestId } = await renderScreen();

    fireEvent.click(pickButton(container));

    await waitFor(() => expect(onProjectOpen).toHaveBeenCalledTimes(1));
    expect(getByTestId('folder').textContent).toBe('D:\\我的小说');
  });

  it('sends the title and the default projects dir as the starting folder', async () => {
    const calls = mockFetch({
      ...BASE_ROUTES,
      '/api/system/pick-folder': { status: 'ok', path: 'D:\\x' },
    });
    const { container } = await renderScreen();

    fireEvent.click(pickButton(container));

    await waitFor(() => {
      const pick = calls.find(c => c.url.includes('pick-folder'));
      expect(pick).toBeTruthy();
      const body = JSON.parse(String(pick!.init?.body));
      // The mount-time default-path fetch has settled, so this is populated.
      expect(body.initial_dir).toBe('D:\\projects');
      expect(typeof body.title).toBe('string');
      expect(body.title.length).toBeGreaterThan(0);
    });
  });

  it('stays silent when the user cancels the dialog', async () => {
    mockFetch({ ...BASE_ROUTES, '/api/system/pick-folder': { status: 'cancelled' } });
    const { container, onProjectOpen, getByTestId } = await renderScreen();

    fireEvent.click(pickButton(container));

    await waitFor(() => {
      expect((globalThis as any).fetch).toHaveBeenCalledWith(
        expect.stringContaining('pick-folder'),
        expect.anything(),
      );
    });
    expect(onProjectOpen).not.toHaveBeenCalled();
    expect(getByTestId('toast').textContent).toBe('');
  });

  it('explains itself when the platform has no picker', async () => {
    mockFetch({ ...BASE_ROUTES, '/api/system/pick-folder': { status: 'unsupported' } });
    const { container, onProjectOpen, getByTestId } = await renderScreen();

    fireEvent.click(pickButton(container));

    await waitFor(() => expect(getByTestId('toast').textContent).toContain('不支持文件夹选择器'));
    expect(onProjectOpen).not.toHaveBeenCalled();
  });

  it('reports a dialog that is already open', async () => {
    mockFetch({ ...BASE_ROUTES, '/api/system/pick-folder': { status: 'busy' } });
    const { container, getByTestId } = await renderScreen();

    fireEvent.click(pickButton(container));

    await waitFor(() => expect(getByTestId('toast').textContent).toContain('已打开'));
  });

  it('survives the backend being unreachable', async () => {
    (globalThis as any).fetch = vi.fn(async (url: unknown) => {
      const href = String(url);
      if (href.includes('pick-folder')) throw new Error('connection refused');
      if (href.includes('default-path')) return { ok: true, json: async () => ({ status: 'ok', path: 'D:\\projects' }) };
      return { ok: true, json: async () => ({ status: 'ok', projects: [] }) };
    });
    const { container, getByTestId } = await renderScreen();

    fireEvent.click(pickButton(container));

    await waitFor(() => expect(getByTestId('toast').textContent).toContain('手动输入'));
  });
});

// ── Manual fallback ──

describe('ProjectScreen: manual path entry', () => {
  it('opens the typed path on Enter', async () => {
    mockFetch(BASE_ROUTES);
    const { container, onProjectOpen, getByTestId } = await renderScreen();

    fireEvent.change(manualInput(container), { target: { value: 'D:\\手写路径' } });
    fireEvent.keyDown(manualInput(container), { key: 'Enter' });

    await waitFor(() => expect(onProjectOpen).toHaveBeenCalledTimes(1));
    expect(getByTestId('folder').textContent).toBe('D:\\手写路径');
  });

  it('opens the typed path via the button', async () => {
    mockFetch(BASE_ROUTES);
    const { container, onProjectOpen, getByTestId } = await renderScreen();

    fireEvent.change(manualInput(container), { target: { value: 'D:\\另一个' } });
    fireEvent.click(manualButton(container));

    await waitFor(() => expect(onProjectOpen).toHaveBeenCalledTimes(1));
    expect(getByTestId('folder').textContent).toBe('D:\\另一个');
  });

  it('trims surrounding whitespace', async () => {
    mockFetch(BASE_ROUTES);
    const { container, onProjectOpen, getByTestId } = await renderScreen();

    fireEvent.change(manualInput(container), { target: { value: '  D:\\padded  ' } });
    fireEvent.click(manualButton(container));

    await waitFor(() => expect(onProjectOpen).toHaveBeenCalledTimes(1));
    expect(getByTestId('folder').textContent).toBe('D:\\padded');
  });

  it('keeps the button disabled while the path is blank', async () => {
    mockFetch(BASE_ROUTES);
    const { container } = await renderScreen();
    expect(manualButton(container).disabled).toBe(true);

    fireEvent.change(manualInput(container), { target: { value: '   ' } });
    expect(manualButton(container).disabled).toBe(true);

    fireEvent.change(manualInput(container), { target: { value: 'D:\\ok' } });
    expect(manualButton(container).disabled).toBe(false);
  });

  it('does nothing when Enter is pressed on an empty path', async () => {
    mockFetch(BASE_ROUTES);
    const { container, onProjectOpen } = await renderScreen();

    fireEvent.keyDown(manualInput(container), { key: 'Enter' });

    expect(onProjectOpen).not.toHaveBeenCalled();
  });
});

// ── Existing sections still work ──

describe('ProjectScreen: recent and default projects', () => {
  it('lists projects from the backend and opens one on click', async () => {
    mockFetch({
      ...BASE_ROUTES,
      '/api/projects/list': {
        status: 'ok',
        projects: [{ name: '示例项目', path: 'D:\\projects\\示例项目', has_content: true }],
      },
    });
    const { onProjectOpen, getByTestId } = await renderScreen();

    await waitFor(() => expect(screen.getByText('示例项目')).toBeTruthy());
    fireEvent.click(screen.getByText('示例项目'));

    await waitFor(() => expect(onProjectOpen).toHaveBeenCalledTimes(1));
    expect(getByTestId('folder').textContent).toBe('D:\\projects\\示例项目');
  });
});
