/**
 * Right-dock width preference + divider drag for the hint / guide cards.
 *
 * The docked card lives in a right-hand column beside the editor (see
 * HintDock.tsx): a thin divider between the editor and the dock is a drag
 * handle — dragging it left widens the dock, right narrows it. The chosen
 * width persists in localStorage ("nextframe-hint-dock") so the next hint
 * reopens at the writer's width. Dragging uses window-level pointer events
 * (useFloatWindow idiom) and never steals keyboard focus from the editor.
 */
import { useCallback, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';

const STORAGE_KEY = 'nextframe-hint-dock';

/** Dock width bounds (px). The upper bound never exceeds half the
 * viewport so the editor keeps room even on narrow windows. */
const MIN_W = 280;
const MAX_W = 720;
export const DEFAULT_DOCK_W = 400;

export interface DockPrefs {
  width: number;
}

function loadPrefs(): DockPrefs {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const p = JSON.parse(raw) as Partial<DockPrefs>;
      if (typeof p.width === 'number' && Number.isFinite(p.width)) {
        return { width: clampWidth(p.width) };
      }
    }
  } catch {
    // corrupted prefs fall back to the default width
  }
  return { width: DEFAULT_DOCK_W };
}

function clampWidth(w: number): number {
  const halfViewport = Math.floor(window.innerWidth / 2);
  const max = Math.max(MIN_W, Math.min(MAX_W, halfViewport));
  return Math.min(Math.max(Math.round(w), MIN_W), max);
}

function savePrefs(p: DockPrefs) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(p));
  } catch {}
}

export function useHintDock() {
  const [prefs, setPrefs] = useState<DockPrefs>(loadPrefs);
  const prefsRef = useRef(prefs);

  const update = useCallback((next: DockPrefs) => {
    prefsRef.current = next;
    setPrefs(next);
    savePrefs(next);
  }, []);

  /** Dragging the divider left widens the dock (the editor shrinks). */
  const onDividerPointerDown = useCallback(
    (e: ReactPointerEvent) => {
      if (e.button !== 0) return;
      e.preventDefault(); // keep keyboard focus in the editor, no text selection
      const startX = e.clientX;
      const startW = prefsRef.current.width;
      let last = startW;
      const move = (ev: PointerEvent) => {
        last = clampWidth(startW - (ev.clientX - startX));
        setPrefs({ width: last });
      };
      const up = () => {
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', up);
        update({ width: last });
      };
      window.addEventListener('pointermove', move);
      window.addEventListener('pointerup', up);
    },
    [update],
  );

  return { width: prefs.width, onDividerPointerDown };
}
