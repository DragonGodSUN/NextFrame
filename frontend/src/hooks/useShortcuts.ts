/**
 * Shortcuts hook — centralises all global keyboard handling that was
 * scattered across App.tsx (176-197, 496-530):
 *
 *   - <shortcutKey> (default F2) → trigger hint/draft generation
 *   - Ctrl/Cmd+S                  → save current file (then reload sidebar)
 *   - Ctrl/Cmd+H                  → toggle history panel
 *   - Esc                         → exit focus mode OR dismiss hint card
 *
 * Each handler is registered on window and cleaned up on unmount. The hook
 * takes the current callbacks as arguments so the keyboard layer stays a
 * thin dispatcher — it owns no business logic.
 */

import { useEffect } from 'react';
import { useApp, useDispatch } from '../context/AppContext';

export interface UseShortcutsArgs {
  /** F2-equivalent: run the active mode's generation. */
  onTrigger: () => void;
  /** Save current file (Ctrl+S). Returns after the save resolves. */
  onSave: () => Promise<void>;
  /** Reload the file sidebar after a save (passed through from App). */
  reloadFiles: () => void;
  /** Toggle the history panel (Ctrl+H). */
  setHistoryOpen: (fn: (v: boolean) => boolean) => void;
  /** Dismiss the hint card (Esc when a hint is showing). */
  dismissHint: () => void;
  /** Whether a hint card is currently visible (gates Esc behaviour). */
  hintVisible: boolean;
}

export function useShortcuts(args: UseShortcutsArgs) {
  const { settings, focusMode } = useApp();
  const dispatch = useDispatch();
  const { onTrigger, onSave, reloadFiles, setHistoryOpen, dismissHint, hintVisible } = args;

  // ── F2 (or custom shortcut key) ──
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === settings.shortcutKey && document.activeElement?.tagName !== 'INPUT') {
        e.preventDefault();
        onTrigger();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onTrigger, settings.shortcutKey]);

  // ── Ctrl+S / Ctrl+H ──
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 's') {
        e.preventDefault();
        onSave().then(() => reloadFiles());
      }
      if ((e.ctrlKey || e.metaKey) && e.key === 'h') {
        e.preventDefault();
        setHistoryOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onSave, reloadFiles, setHistoryOpen]);

  // ── Esc: focus mode exit takes priority, then hint dismiss ──
  useEffect(() => {
    if (!focusMode && !hintVisible) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      if (focusMode) {
        dispatch({ type: 'FOCUS_TOGGLE' });
      } else {
        e.preventDefault();
        dismissHint();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [focusMode, hintVisible, dispatch, dismissHint]);
}