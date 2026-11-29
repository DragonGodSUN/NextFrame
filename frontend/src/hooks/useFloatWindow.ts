/**
 * Float-window behaviour for the hint / guide cards.
 *
 * The card lives in one of two forms:
 *  - docked (default): inline above the editor textarea, in normal flow;
 *  - floating: rendered through a portal as a fixed-position window that can
 *    be dragged by its header and resized by its bottom-right grip, leaving
 *    the textarea at full height.
 *
 * The form choice, last window position and size persist in localStorage
 * ("nextframe-hint-float") so the next hint reopens the way the writer left
 * it. Dragging uses pointer events on the card header and never steals
 * keyboard focus from the editor.
 */
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type CSSProperties } from 'react';

const STORAGE_KEY = 'nextframe-hint-float';

/** Smallest window the resize grip allows. */
const MIN_W = 260;
const MIN_H = 120;

export interface FloatPrefs {
  floating: boolean;
  /** Window top-left in viewport coordinates; null = place on first float. */
  x: number | null;
  y: number | null;
  /** Custom window size in px; null = keep the CSS default size. */
  w: number | null;
  h: number | null;
}

function loadPrefs(): FloatPrefs {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const p = JSON.parse(raw) as Partial<FloatPrefs>;
      return {
        floating: p.floating === true,
        x: typeof p.x === 'number' ? p.x : null,
        y: typeof p.y === 'number' ? p.y : null,
        w: typeof p.w === 'number' ? p.w : null,
        h: typeof p.h === 'number' ? p.h : null,
      };
    }
  } catch {
    // corrupted prefs fall back to defaults
  }
  return { floating: false, x: null, y: null, w: null, h: null };
}

function savePrefs(p: FloatPrefs) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(p));
  } catch {}
}

/** Keep the window inside the viewport (8px margin on every side). */
function clampPos(x: number, y: number, w: number, h: number) {
  const maxX = Math.max(8, window.innerWidth - w - 8);
  const maxY = Math.max(8, window.innerHeight - h - 8);
  return { x: Math.min(Math.max(x, 8), maxX), y: Math.min(Math.max(y, 8), maxY) };
}

/** Keep the window size between the minimum and the viewport edge it grows towards. */
function clampSize(w: number, h: number, x: number, y: number) {
  const maxW = Math.max(MIN_W, window.innerWidth - x - 8);
  const maxH = Math.max(MIN_H, window.innerHeight - y - 8);
  return {
    w: Math.min(Math.max(Math.round(w), MIN_W), maxW),
    h: Math.min(Math.max(Math.round(h), MIN_H), maxH),
  };
}

export function useFloatWindow() {
  const [prefs, setPrefs] = useState<FloatPrefs>(loadPrefs);
  const ref = useRef<HTMLDivElement | null>(null);
  const prefsRef = useRef(prefs);
  useEffect(() => {
    prefsRef.current = prefs;
  }, [prefs]);

  const update = useCallback((next: FloatPrefs) => {
    prefsRef.current = next;
    setPrefs(next);
    savePrefs(next);
  }, []);

  const toggleFloat = useCallback(() => {
    update({ ...prefsRef.current, floating: !prefsRef.current.floating });
  }, [update]);

  /** Inline styles that turn the card into a window at its remembered place. */
  const windowStyle: CSSProperties | undefined = prefs.floating
    ? {
        left: prefs.x ?? 0,
        top: prefs.y ?? 0,
        width: prefs.w ?? undefined,
        height: prefs.h ?? undefined,
        // An explicit height wins over the CSS max-height cap.
        maxHeight: prefs.h != null ? 'none' : undefined,
      }
    : undefined;

  // First float without saved coordinates: anchor to the bottom-right corner.
  useLayoutEffect(() => {
    if (!prefs.floating || prefs.x !== null || prefs.y !== null) return;
    const el = ref.current;
    if (!el) return;
    const w = prefs.w ?? el.offsetWidth;
    const h = prefs.h ?? el.offsetHeight;
    update({
      ...prefs,
      ...clampPos(window.innerWidth - w - 48, window.innerHeight - h - 96, w, h),
    });
  }, [prefs, update]);

  // Viewport resize: keep the window reachable. Debounced because viewport
  // values flap during pane animations / tab activation; clamping against a
  // transient intermediate size would permanently corrupt the saved spot.
  useEffect(() => {
    if (!prefs.floating) return;
    let timer: number | undefined;
    const onResize = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        const el = ref.current;
        if (!el) return;
        const w = prefsRef.current.w ?? el.offsetWidth;
        const h = prefsRef.current.h ?? el.offsetHeight;
        update({
          ...prefsRef.current,
          ...clampPos(prefsRef.current.x ?? 0, prefsRef.current.y ?? 0, w, h),
        });
      }, 200);
    };
    window.addEventListener('resize', onResize);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('resize', onResize);
    };
  }, [prefs.floating, update]);

  /** Pointer-down handler for the card header: starts a drag when floating. */
  const onHeaderPointerDown = useCallback(
    (e: ReactPointerEvent) => {
      if (e.button !== 0 || !prefsRef.current.floating) return;
      const el = ref.current;
      if (!el) return;
      e.preventDefault(); // keep keyboard focus in the editor, no text selection
      const rect = el.getBoundingClientRect();
      const offX = e.clientX - rect.left;
      const offY = e.clientY - rect.top;
      let last = { x: prefsRef.current.x ?? 0, y: prefsRef.current.y ?? 0 };
      const move = (ev: PointerEvent) => {
        last = clampPos(ev.clientX - offX, ev.clientY - offY, el.offsetWidth, el.offsetHeight);
        setPrefs((prev) => ({ ...prev, ...last }));
      };
      const up = () => {
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', up);
        update({ ...prefsRef.current, ...last });
      };
      window.addEventListener('pointermove', move);
      window.addEventListener('pointerup', up);
    },
    [update],
  );

  /** Pointer-down handler for the bottom-right grip: starts a resize when floating. */
  const onResizePointerDown = useCallback(
    (e: ReactPointerEvent) => {
      if (e.button !== 0 || !prefsRef.current.floating) return;
      const el = ref.current;
      if (!el) return;
      e.preventDefault(); // keep keyboard focus in the editor, no text selection
      const startX = e.clientX;
      const startY = e.clientY;
      const startW = el.offsetWidth;
      const startH = el.offsetHeight;
      const x = prefsRef.current.x ?? 0;
      const y = prefsRef.current.y ?? 0;
      let last = { w: prefsRef.current.w ?? startW, h: prefsRef.current.h ?? startH };
      const move = (ev: PointerEvent) => {
        last = clampSize(startW + (ev.clientX - startX), startH + (ev.clientY - startY), x, y);
        setPrefs((prev) => ({ ...prev, ...last }));
      };
      const up = () => {
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', up);
        update({ ...prefsRef.current, ...last });
      };
      window.addEventListener('pointermove', move);
      window.addEventListener('pointerup', up);
    },
    [update],
  );

  return {
    floating: prefs.floating,
    ref,
    windowStyle,
    toggleFloat,
    onHeaderPointerDown,
    onResizePointerDown,
  };
}

/** The public shape of {@link useFloatWindow} — App hoists one instance and
 * passes it down so the dock shell knows when the card has floated away. */
export type FloatWindowApi = ReturnType<typeof useFloatWindow>;
