/**
 * Tests for the StatusBar quit control.
 *
 * A windowed build has no window of its own, so the ⏻ button is the only
 * discoverable way to stop the app. It is deliberately two-step (arm, then
 * confirm) so a stray click cannot kill a writing session.
 */

import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, fireEvent, waitFor, act, screen } from '@testing-library/react';

import '../i18n';
import { StatusBar } from './StatusBar';
import { AppProvider } from '../context/AppContext';

function mockFetch(routes: Record<string, unknown>) {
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

const HEALTHY = { '/api/health': { status: 'ok', app: 'nextframe', pid: 111 } };

async function renderBar() {
  let utils!: ReturnType<typeof render>;
  await act(async () => {
    utils = render(
      <AppProvider>
        <StatusBar onSettingsOpen={() => {}} onSetupOpen={() => {}} onMonitorOpen={() => {}} />
      </AppProvider>,
    );
  });
  return utils;
}

function quitButton(container: HTMLElement) {
  return container.querySelector('.nf-status-quit') as HTMLButtonElement | null;
}

beforeEach(() => {
  (globalThis as any).fetch = vi.fn();
});

describe('StatusBar quit control', () => {
  it('appears once the backend is reachable', async () => {
    mockFetch(HEALTHY);
    const { container } = await renderBar();
    await waitFor(() => expect(quitButton(container)).not.toBeNull());
    expect(quitButton(container)!.textContent).toBe('⏻');
  });

  it('is hidden while the backend is unreachable', async () => {
    (globalThis as any).fetch = vi.fn(async () => { throw new Error('down'); });
    const { container } = await renderBar();
    await waitFor(() => expect(container.querySelector('.nf-status-dot.nf-status-err')).not.toBeNull());
    expect(quitButton(container)).toBeNull();
  });

  it('first click only arms — it must not quit yet', async () => {
    const calls = mockFetch(HEALTHY);
    const { container } = await renderBar();
    await waitFor(() => expect(quitButton(container)).not.toBeNull());

    fireEvent.click(quitButton(container)!);

    expect(quitButton(container)!.className).toContain('armed');
    expect(quitButton(container)!.textContent).toContain('确认退出');
    expect(calls.some((c) => c.url.includes('/api/quit'))).toBe(false);
    // The writing UI must still be there.
    expect(container.querySelector('.nf-quit-overlay')).toBeNull();
  });

  it('second click quits and tells the user the tab is safe to close', async () => {
    const calls = mockFetch(HEALTHY);
    const { container } = await renderBar();
    await waitFor(() => expect(quitButton(container)).not.toBeNull());

    fireEvent.click(quitButton(container)!); // arm
    fireEvent.click(quitButton(container)!); // confirm

    await waitFor(() => {
      expect(calls.some((c) => c.url.includes('/api/quit'))).toBe(true);
    });
    await waitFor(() => expect(container.querySelector('.nf-quit-overlay')).not.toBeNull());
    expect(screen.getByText(/已退出/)).toBeTruthy();
    expect(screen.getByText(/关闭此页面/)).toBeTruthy();
  });

  it('still shows the farewell when the request fails mid-shutdown', async () => {
    // The server exits before answering, so a thrown fetch is the normal path.
    (globalThis as any).fetch = vi.fn(async (url: unknown) => {
      if (String(url).includes('/api/quit')) throw new Error('connection reset');
      return { ok: true, json: async () => ({ status: 'ok', pid: 1 }) } as unknown as Response;
    });
    const { container } = await renderBar();
    await waitFor(() => expect(quitButton(container)).not.toBeNull());

    fireEvent.click(quitButton(container)!);
    fireEvent.click(quitButton(container)!);

    await waitFor(() => expect(container.querySelector('.nf-quit-overlay')).not.toBeNull());
  });

  it('uses POST for the quit request', async () => {
    const calls = mockFetch(HEALTHY);
    const { container } = await renderBar();
    await waitFor(() => expect(quitButton(container)).not.toBeNull());

    fireEvent.click(quitButton(container)!);
    fireEvent.click(quitButton(container)!);

    await waitFor(() => {
      const quit = calls.find((c) => c.url.includes('/api/quit'));
      expect(quit?.init?.method).toBe('POST');
    });
  });

  it('leaves the restart button separate from quit', async () => {
    mockFetch(HEALTHY);
    const { container } = await renderBar();
    await waitFor(() => expect(quitButton(container)).not.toBeNull());

    // Restart and quit must not be the same control: one relaunches, one stops.
    const restart = [...container.querySelectorAll('.nf-status-btn')]
      .find((b) => b.textContent === '🔄');
    expect(restart).toBeTruthy();
    expect(restart).not.toBe(quitButton(container));
  });
});
