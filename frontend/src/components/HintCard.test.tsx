/**
 * Tests for HintCard's floating-window form: docked by default, popped out
 * through a portal on toggle, draggable by its header, with the form choice
 * and last position persisted in localStorage ("nextframe-hint-float").
 *
 * jsdom has no layout engine: getBoundingClientRect() and offsetWidth/Height
 * are always 0, so drag expectations use offsets measured from (0, 0).
 */
import { describe, it, expect, vi } from 'vitest';
import { render, fireEvent } from '@testing-library/react';
import { HintCard } from './HintCard';
// Real i18n resources so t() interpolates the usage numbers.
import '../i18n';

const baseProps = {
  text: '她推开那扇沉重的木门……',
  onDismiss: () => {},
};

const FLOAT_KEY = 'nextframe-hint-float';

function readPrefs() {
  return JSON.parse(localStorage.getItem(FLOAT_KEY) ?? 'null');
}

/** PointerEvent where available, MouseEvent fallback for old jsdom. */
function pointerEvt(type: string, x: number, y: number) {
  const Ctor = ((window as any).PointerEvent ?? window.MouseEvent) as typeof MouseEvent;
  return new Ctor(type, { clientX: x, clientY: y, bubbles: true });
}

describe('HintCard floating window', () => {
  it('renders docked (in flow) by default', () => {
    const { container } = render(<HintCard {...baseProps} />);
    expect(container.querySelector('.nf-hint-card')).not.toBeNull();
    expect(container.querySelector('.nf-hint-card--float')).toBeNull();
    expect(document.body.querySelector('.nf-hint-card--float')).toBeNull();
  });

  it('pops out into a portal window and persists the choice', () => {
    const { container } = render(<HintCard {...baseProps} />);
    fireEvent.click(container.querySelector('.nf-hint-float-btn')!);
    // The card leaves the inline tree and appears as a floating window on body.
    expect(container.querySelector('.nf-hint-card')).toBeNull();
    const floatCard = document.body.querySelector('.nf-hint-card--float');
    expect(floatCard).not.toBeNull();
    const prefs = readPrefs();
    expect(prefs.floating).toBe(true);
    // Default position was assigned inside the viewport.
    expect(prefs.x).toBeGreaterThan(0);
    expect(prefs.x).toBeLessThan(window.innerWidth);
    expect(prefs.y).toBeGreaterThan(0);
    expect(prefs.y).toBeLessThan(window.innerHeight);
  });

  it('restores floating state and saved position on next mount', () => {
    localStorage.setItem(FLOAT_KEY, JSON.stringify({ floating: true, x: 40, y: 60 }));
    const { container } = render(<HintCard {...baseProps} />);
    // Floats immediately, at the remembered spot.
    expect(container.querySelector('.nf-hint-card')).toBeNull();
    const card = document.body.querySelector('.nf-hint-card--float')! as HTMLElement;
    expect(card).not.toBeNull();
    expect(card.style.left).toBe('40px');
    expect(card.style.top).toBe('60px');
    // Docking again keeps the coordinates for the next float.
    fireEvent.click(card.querySelector('.nf-hint-float-btn')!);
    expect(readPrefs()).toEqual({ floating: false, x: 40, y: 60, w: null, h: null });
    expect(container.querySelector('.nf-hint-card')).not.toBeNull();
  });

  it('drags the window by its header and persists the drop point', () => {
    // jsdom rect is (0,0)-sized: pointerdown at (110,120) means offset (110,120).
    localStorage.setItem(FLOAT_KEY, JSON.stringify({ floating: true, x: 100, y: 100 }));
    render(<HintCard {...baseProps} />);
    const header = document.body.querySelector('.nf-hint-card--float .nf-hint-header')! as HTMLElement;
    fireEvent.pointerDown(header, { button: 0, clientX: 110, clientY: 120 });
    fireEvent(window, pointerEvt('pointermove', 250, 210));
    fireEvent(window, pointerEvt('pointerup', 250, 210));
    const card = document.body.querySelector('.nf-hint-card--float')! as HTMLElement;
    expect(card.style.left).toBe('140px');
    expect(card.style.top).toBe('90px');
    expect(readPrefs()).toEqual({ floating: true, x: 140, y: 90, w: null, h: null });
  });

  it('keeps dismiss working while floating', () => {
    const onDismiss = vi.fn();
    localStorage.setItem(FLOAT_KEY, JSON.stringify({ floating: true, x: 40, y: 60 }));
    render(<HintCard {...baseProps} onDismiss={onDismiss} />);
    fireEvent.click(document.body.querySelector('.nf-hint-actions button')!);
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('hides the resize grip while docked', () => {
    const { container } = render(<HintCard {...baseProps} />);
    expect(container.querySelector('.nf-hint-resize')).toBeNull();
  });

  it('restores a saved custom size on mount', () => {
    localStorage.setItem(FLOAT_KEY, JSON.stringify({ floating: true, x: 40, y: 60, w: 500, h: 300 }));
    render(<HintCard {...baseProps} />);
    const card = document.body.querySelector('.nf-hint-card--float')! as HTMLElement;
    expect(card.style.width).toBe('500px');
    expect(card.style.height).toBe('300px');
    // An explicit height replaces the CSS max-height cap.
    expect(card.style.maxHeight).toBe('none');
  });

  it('resizes from the corner grip and persists the new size', () => {
    // jsdom offsetWidth/Height are 0, so the new size equals the pointer delta.
    localStorage.setItem(FLOAT_KEY, JSON.stringify({ floating: true, x: 40, y: 60 }));
    render(<HintCard {...baseProps} />);
    const grip = document.body.querySelector('.nf-hint-resize')! as HTMLElement;
    fireEvent.pointerDown(grip, { button: 0, clientX: 500, clientY: 400 });
    fireEvent(window, pointerEvt('pointermove', 760, 560));
    fireEvent(window, pointerEvt('pointerup', 760, 560));
    const card = document.body.querySelector('.nf-hint-card--float')! as HTMLElement;
    expect(card.style.width).toBe('260px');
    expect(card.style.height).toBe('160px');
    expect(readPrefs()).toEqual({ floating: true, x: 40, y: 60, w: 260, h: 160 });
  });

  it('clamps resize to the minimum window size', () => {
    localStorage.setItem(FLOAT_KEY, JSON.stringify({ floating: true, x: 40, y: 60 }));
    render(<HintCard {...baseProps} />);
    const grip = document.body.querySelector('.nf-hint-resize')! as HTMLElement;
    fireEvent.pointerDown(grip, { button: 0, clientX: 500, clientY: 400 });
    fireEvent(window, pointerEvt('pointermove', 530, 430));
    fireEvent(window, pointerEvt('pointerup', 530, 430));
    const card = document.body.querySelector('.nf-hint-card--float')! as HTMLElement;
    expect(card.style.width).toBe('260px');
    expect(card.style.height).toBe('120px');
  });

  it('debounces viewport resize so transient sizes do not corrupt the spot', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      localStorage.setItem(FLOAT_KEY, JSON.stringify({ floating: true, x: 400, y: 300, w: 300, h: 200 }));
      render(<HintCard {...baseProps} />);
      // Burst of transient viewport sizes (pane animation / tab activation)…
      window.innerWidth = 500; window.innerHeight = 400;
      window.dispatchEvent(new Event('resize'));
      window.innerWidth = 300; window.innerHeight = 250;
      window.dispatchEvent(new Event('resize'));
      // …settling at the real viewport.
      window.innerWidth = 1280; window.innerHeight = 768;
      window.dispatchEvent(new Event('resize'));
      vi.advanceTimersByTime(250);
      // Only the settled viewport counts — the spot is untouched.
      expect(readPrefs()).toMatchObject({ x: 400, y: 300 });
      // A single settled shrink pulls the window back inside.
      window.innerWidth = 500; window.innerHeight = 400;
      window.dispatchEvent(new Event('resize'));
      vi.advanceTimersByTime(250);
      expect(readPrefs()).toEqual({ floating: true, x: 192, y: 192, w: 300, h: 200 });
    } finally {
      vi.useRealTimers();
      window.innerWidth = 1024; window.innerHeight = 768;
    }
  });
});

describe('HintCard token usage line', () => {
  it('shows input, output and cache rate when usage is reported', () => {
    const { container } = render(
      <HintCard
        {...baseProps}
        usage={{ promptTokens: 1234, completionTokens: 56, cacheHitTokens: 1100, cacheMissTokens: 134 }}
      />,
    );
    const line = container.querySelector('.nf-hint-usage');
    expect(line).not.toBeNull();
    // zh-CN resources (test default): 输入 1,234 · 输出 56 · 缓存命中 89%（1,100/1,234）
    expect(line!.textContent).toContain('输入 1,234');
    expect(line!.textContent).toContain('输出 56');
    expect(line!.textContent).toContain('89%');
    expect(line!.textContent).toContain('1,100/1,234');
  });

  it('renders nothing when no usage was reported', () => {
    const { container } = render(<HintCard {...baseProps} />);
    expect(container.querySelector('.nf-hint-usage')).toBeNull();
  });
});
