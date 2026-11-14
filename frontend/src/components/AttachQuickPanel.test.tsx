/**
 * Tests for the 🪝 挂载运行 quick panel.
 *
 * The panel is the only place that writes attach config without going
 * through the full settings panel, so two behaviours matter most:
 *   - writes are PARTIAL patches. A stale full-config PUT could silently
 *     re-enable 挂载运行 (and its global hotkey) after the user turned it off
 *     from the floating ball.
 *   - it renders through a portal, so the status bar's backdrop-filter can
 *     no longer trap the fixed panel and its backdrop inside the 26px bar.
 */

import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, fireEvent, waitFor, act, screen } from '@testing-library/react';

import '../i18n';
import { AttachQuickPanel } from './AttachQuickPanel';
import { AppProvider } from '../context/AppContext';

function config(overrides: Record<string, unknown> = {}) {
  return {
    attach_enabled: false,
    attach_hotkey: 'f2',
    attach_mode: 'hint',
    attach_context: 'selection',
    attach_ball_enabled: true,
    attach_ball_size: 72,
    attach_ball_pack: 'geo-fish',
    attach_theme: 'dark',
    attach_word_count: 100,
    llm_api_key: 'sk-****',
    ...overrides,
  };
}

const PACKS = {
  packs: [
    { id: 'geo-fish', label: '几何鱼', label_en: 'Geo fish' },
    { id: 'orbit', label: '轨道环', label_en: 'Orbit' },
  ],
  default: 'geo-fish',
};

function mockFetch(
  responses: { config?: Record<string, unknown>; trigger?: string } = {},
) {
  const calls: Array<{ url: string; method: string; body: any }> = [];
  (globalThis as any).fetch = vi.fn(async (url: unknown, init?: RequestInit) => {
    const href = String(url);
    const method = (init?.method ?? 'GET').toUpperCase();
    let body: any = undefined;
    if (typeof init?.body === 'string') {
      try { body = JSON.parse(init.body); } catch { body = init.body; }
    }
    calls.push({ url: href, method, body });

    let payload: unknown = {};
    if (href.includes('/api/attach/trigger')) {
      payload = { status: responses.trigger ?? 'accepted' };
    } else if (href.includes('/api/attach/packs')) {
      payload = PACKS;
    } else if (href.includes('/api/config')) {
      payload = { config: responses.config ?? config() };
    }
    return { ok: true, json: async () => payload } as unknown as Response;
  });
  return calls;
}

interface PanelOverrides {
  open?: boolean;
  onClose?: () => void;
  onOpenFullSettings?: (section?: 'attach') => void;
  onChanged?: () => void;
}

async function renderPanel(props: PanelOverrides = {}) {
  const onClose = vi.fn();
  const onChanged = vi.fn();
  const onOpenFullSettings = vi.fn();
  let utils!: ReturnType<typeof render>;
  await act(async () => {
    utils = render(
      <AppProvider>
        <AttachQuickPanel
          open
          onClose={onClose}
          onOpenFullSettings={onOpenFullSettings}
          onChanged={onChanged}
          {...props}
        />
      </AppProvider>,
    );
  });
  return { ...utils, onClose, onChanged, onOpenFullSettings };
}

beforeEach(() => {
  (globalThis as any).fetch = vi.fn();
});

describe('AttachQuickPanel', () => {
  it('renders through a portal outside the mounted tree', async () => {
    mockFetch();
    const { container } = await renderPanel();

    // The panel lives on document.body, not under the component's container:
    // this is what keeps it out of the status bar's stacking context.
    expect(container.querySelector('.nf-aq')).toBeNull();
    await waitFor(() => expect(document.body.querySelector('.nf-aq')).not.toBeNull());
  });

  it('patches only the field that changed', async () => {
    const calls = mockFetch();
    await renderPanel();

    fireEvent.click(await screen.findByText('🧭 写作建议'));

    await waitFor(() => {
      const patch = calls.find((c) => c.url.includes('/api/config') && c.method === 'PATCH');
      expect(patch).toBeTruthy();
      expect(patch!.body).toEqual({ attach_mode: 'guide' });
    });
  });

  it('never re-sends attach_enabled when another setting is tweaked', async () => {
    // Regression: the state was disabled while the panel held a stale
    // snapshot that still said true; a full PUT re-armed the global hotkey.
    const calls = mockFetch({ config: config({ attach_enabled: false }) });
    await renderPanel();

    fireEvent.click(await screen.findByText('选中的文字'));

    await waitFor(() => {
      const patch = calls.find((c) => c.method === 'PATCH');
      expect(patch).toBeTruthy();
      expect(Object.keys(patch!.body)).toEqual(['attach_context']);
    });
  });

  it('closes on Escape', async () => {
    mockFetch();
    const { onClose } = await renderPanel();

    fireEvent.keyDown(document, { key: 'Escape' });

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('disables 试一下 while attach is off', async () => {
    const calls = mockFetch({ config: config({ attach_enabled: false }) });
    await renderPanel();

    const tryButton = await screen.findByText('试一下');
    expect((tryButton as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(tryButton);

    expect(calls.some((c) => c.url.includes('/api/attach/trigger'))).toBe(false);
  });

  it('sends a deterministic demo context when trying it while enabled', async () => {
    const calls = mockFetch({ config: config({ attach_enabled: true }) });
    await renderPanel();

    fireEvent.click(await screen.findByText('试一下'));

    await waitFor(() => {
      const trigger = calls.find((c) => c.url.includes('/api/attach/trigger'));
      expect(trigger).toBeTruthy();
      // A real clipboard capture from inside the web UI usually returns
      // nothing; the demo context makes the card actually appear.
      expect(typeof trigger!.body?.context).toBe('string');
      expect(trigger!.body.context.length).toBeGreaterThan(0);
    });
  });

  it('shows a clamped icon size and patches once per slider gesture', async () => {
    const calls = mockFetch({ config: config({ attach_ball_size: 50 }) });
    await renderPanel();

    const slider = (await screen.findByRole('slider', {
      name: '图标大小',
    })) as HTMLInputElement;

    // 32–256 range, 8 px steps: 50 snaps to 48.
    expect(slider.value).toBe('48');
    expect(slider.min).toBe('32');
    expect(slider.max).toBe('256');

    fireEvent.change(slider, { target: { value: '160' } });
    // Dragging must not PATCH on every px; releasing commits once.
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);

    fireEvent.pointerUp(slider);

    await waitFor(() => {
      const patch = calls.find((c) => c.method === 'PATCH');
      expect(patch).toBeTruthy();
      expect(patch!.body).toEqual({ attach_ball_size: 160 });
    });
    expect(slider.value).toBe('160');
  });

  it('switches the animation pack from the backend registry', async () => {
    const calls = mockFetch({ config: config({ attach_ball_pack: 'geo-fish' }) });
    await renderPanel();

    fireEvent.click(await screen.findByText('轨道环'));

    await waitFor(() => {
      const patch = calls.find((c) => c.method === 'PATCH');
      expect(patch).toBeTruthy();
      expect(patch!.body).toEqual({ attach_ball_pack: 'orbit' });
    });
  });

  it('patches the prediction word count once per slider gesture', async () => {
    const calls = mockFetch({ config: config({ attach_word_count: 100 }) });
    await renderPanel();

    const slider = (await screen.findByRole('slider', {
      name: '提示字数',
    })) as HTMLInputElement;

    // 20–500, step 10 — same bounds the server validates.
    expect(slider.min).toBe('20');
    expect(slider.max).toBe('500');
    expect(slider.value).toBe('100');

    fireEvent.change(slider, { target: { value: '260' } });
    // Dragging must not PATCH on every tick; releasing commits once.
    expect(calls.some((c) => c.method === 'PATCH')).toBe(false);

    fireEvent.pointerUp(slider);

    await waitFor(() => {
      const patch = calls.find((c) => c.method === 'PATCH');
      expect(patch).toBeTruthy();
      expect(patch!.body).toEqual({ attach_word_count: 260 });
    });
    expect(slider.value).toBe('260');
  });

  it('shows the save-target hint for the configured project', async () => {
    mockFetch({ config: config({ attach_save_folder: 'F:/proj/StrangeBox' }) });
    await renderPanel();

    await waitFor(() => {
      expect(screen.getByText(/预测记录将保存到「StrangeBox」/)).toBeTruthy();
    });
  });

  it('falls back to the scrap-bin hint when no save folder is set', async () => {
    mockFetch({ config: config({ attach_save_folder: '' }) });
    await renderPanel();

    await waitFor(() => {
      expect(screen.getByText(/废纸篓/)).toBeTruthy();
    });
  });

  it('hands 「完整设置 →」 the attach section anchor', async () => {
    mockFetch();
    const { onOpenFullSettings } = await renderPanel();

    fireEvent.click(await screen.findByText('完整设置 →'));

    expect(onOpenFullSettings).toHaveBeenCalledWith('attach');
  });
});
