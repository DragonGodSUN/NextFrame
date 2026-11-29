/**
 * Tests for the hint dock (预测栏右侧停靠): default width, divider drag
 * widening/narrowing with clamps, and the localStorage width preference.
 *
 * jsdom's CSS parser drops min()/vw values, so the dock width is a plain px
 * number (the viewport cap is applied in JS during drag/load) and the tests
 * stub window.innerWidth to keep the cap out of the way.
 */
import { describe, it, expect, beforeEach } from 'vitest';
import { render, fireEvent } from '@testing-library/react';

import '../i18n';
import { HintDock } from './HintDock';
import { DEFAULT_DOCK_W } from '../hooks/useHintDock';

const DOCK_KEY = 'nextframe-hint-dock';
const MIN_W = 280;
const MAX_W = 720;

function readPrefs() {
  return JSON.parse(localStorage.getItem(DOCK_KEY) ?? 'null');
}

/** PointerEvent where available, MouseEvent fallback for old jsdom. */
function pointerEvt(type: string, x: number, y: number) {
  const Ctor = ((window as any).PointerEvent ?? window.MouseEvent) as typeof MouseEvent;
  return new Ctor(type, { clientX: x, clientY: y, bubbles: true });
}

/** jsdom 默认 1024px 宽：加宽视口让 720 上限不被“半视口”钳制挡住。 */
function withViewport(width: number, fn: () => void) {
  const orig = window.innerWidth;
  Object.defineProperty(window, 'innerWidth', { value: width, configurable: true });
  try {
    fn();
  } finally {
    Object.defineProperty(window, 'innerWidth', { value: orig, configurable: true });
  }
}

describe('HintDock', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('renders the divider and dock at the default width', () => {
    withViewport(1600, () => {
      const { container } = render(<HintDock><div>预测卡</div></HintDock>);
      expect(container.querySelector('.nf-hint-dock-divider')).not.toBeNull();
      const dock = container.querySelector('.nf-hint-dock') as HTMLElement;
      expect(dock).not.toBeNull();
      expect(dock.textContent).toContain('预测卡');
      expect(dock.style.width).toBe(`${DEFAULT_DOCK_W}px`);
    });
  });

  it('restores the saved width on mount', () => {
    withViewport(1600, () => {
      localStorage.setItem(DOCK_KEY, JSON.stringify({ width: 520 }));
      const { container } = render(<HintDock><div /></HintDock>);
      const dock = container.querySelector('.nf-hint-dock') as HTMLElement;
      expect(dock.style.width).toBe('520px');
    });
  });

  it('dragging the divider left widens the dock and persists on drop', () => {
    withViewport(1600, () => {
      const { container } = render(<HintDock><div /></HintDock>);
      const divider = container.querySelector('.nf-hint-dock-divider') as HTMLElement;

      fireEvent.pointerDown(divider, { button: 0, clientX: 1000, clientY: 0 });
      fireEvent(window, pointerEvt('pointermove', 880, 0)); // -120 → 400 + 120
      const dock = container.querySelector('.nf-hint-dock') as HTMLElement;
      expect(dock.style.width).toBe(`${DEFAULT_DOCK_W + 120}px`);
      fireEvent(window, pointerEvt('pointerup', 880, 0));

      expect(dock.style.width).toBe(`${DEFAULT_DOCK_W + 120}px`);
      expect(readPrefs()).toEqual({ width: DEFAULT_DOCK_W + 120 });
    });
  });

  it('dragging right narrows the dock', () => {
    withViewport(1600, () => {
      const { container } = render(<HintDock><div /></HintDock>);
      const divider = container.querySelector('.nf-hint-dock-divider') as HTMLElement;

      fireEvent.pointerDown(divider, { button: 0, clientX: 1000, clientY: 0 });
      fireEvent(window, pointerEvt('pointermove', 1060, 0)); // +60 → 400 - 60
      fireEvent(window, pointerEvt('pointerup', 1060, 0));

      expect(readPrefs()).toEqual({ width: DEFAULT_DOCK_W - 60 });
    });
  });

  it('clamps at the minimum and maximum widths', () => {
    withViewport(1600, () => {
      const { container } = render(<HintDock><div /></HintDock>);
      const divider = container.querySelector('.nf-hint-dock-divider') as HTMLElement;

      // 往右拖到头 → MIN
      fireEvent.pointerDown(divider, { button: 0, clientX: 1000, clientY: 0 });
      fireEvent(window, pointerEvt('pointermove', 1800, 0));
      fireEvent(window, pointerEvt('pointerup', 1800, 0));
      expect(readPrefs()).toEqual({ width: MIN_W });

      // 再往左拖到头 → MAX
      fireEvent.pointerDown(divider, { button: 0, clientX: 1000, clientY: 0 });
      fireEvent(window, pointerEvt('pointermove', 100, 0));
      fireEvent(window, pointerEvt('pointerup', 100, 0));
      expect(readPrefs()).toEqual({ width: MAX_W });
    });
  });

  it('caps a saved width at half the viewport on load', () => {
    // jsdom 默认 1024 → 半视口 512：过宽的存量偏好加载时收敛
    localStorage.setItem(DOCK_KEY, JSON.stringify({ width: 720 }));
    const { container } = render(<HintDock><div /></HintDock>);
    const dock = container.querySelector('.nf-hint-dock') as HTMLElement;
    expect(dock.style.width).toBe('512px');
  });

  it('corrupted prefs fall back to the default width', () => {
    withViewport(1600, () => {
      localStorage.setItem(DOCK_KEY, 'not json{');
      const { container } = render(<HintDock><div /></HintDock>);
      const dock = container.querySelector('.nf-hint-dock') as HTMLElement;
      expect(dock.style.width).toBe(`${DEFAULT_DOCK_W}px`);
    });
  });

  it('ignores non-primary button presses on the divider', () => {
    withViewport(1600, () => {
      const { container } = render(<HintDock><div /></HintDock>);
      const divider = container.querySelector('.nf-hint-dock-divider') as HTMLElement;
      fireEvent.pointerDown(divider, { button: 2, clientX: 1000, clientY: 0 });
      fireEvent(window, pointerEvt('pointermove', 500, 0));
      fireEvent(window, pointerEvt('pointerup', 500, 0));
      expect(readPrefs()).toBeNull(); // 拖拽从未开始
    });
  });
});
