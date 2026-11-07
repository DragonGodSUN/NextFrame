/**
 * 「落子无悔」editor guard — once enabled, the textarea refuses mass
 * deletion and only accepts additions, forcing the writer forward instead
 * of endlessly rewriting (the classic way articles never get finished).
 *
 * 「小悔不是悔」quota: `quota` chars of deletion are allowed per session
 * (typo fixes, a phrase rewrite). Every allowed deletion is charged by its
 * REAL size against the ledger; once the budget is spent, the guard is
 * strict again. quota = 0 degrades to the original all-blocked behaviour
 * with no special casing.
 *
 * Three interception layers, cheapest first:
 *   1. keydown   — Backspace/Delete, and any printable key typed over a
 *                  non-empty selection. The estimated size (selection
 *                  length, else 1) is checked against the remaining budget;
 *                  oversized attempts are prevented here. Ctrl+Z undo is
 *                  let through with size unknown — the net guard measures
 *                  the actual shrink and charges it.
 *   2. clipboard — cut/paste-over-selection same estimate-then-allow flow;
 *                  drop is cancelled outright (internal drag-move deletes
 *                  at its source).
 *   3. onChange  — authoritative ledger. A committed change whose actual
 *                  deletion (net shrink, or the pre-approved estimate for
 *                  type-overs) exceeds the remaining budget is reverted in
 *                  the DOM. Catches whatever slipped past the first two
 *                  layers (browser-menu undo, Ctrl+Backspace word-deletes,
 *                  exotic context-menu items, …).
 *
 * IME safety: every check is skipped while a composition is active —
 * pinyin intermediates shrink/grow freely, and committing "nihao" → "你好"
 * must never be read as a deletion. Known trade-off: starting a composition
 * over an existing selection lets the commit replace that selection.
 *
 * Programmatic writes (file load, AI insert) go through setEditorText
 * directly and never see these handlers, so they stay unaffected.
 */

import { useCallback, useEffect, useMemo, useRef } from 'react';
import { useDispatch } from '../context/AppContext';

const TOAST_MS = 2000;

/**
 * 告诫语池 — shown on every blocked deletion, randomly (never twice in a
 * row). Tone: the draft you are polishing is 厕纸/废稿 anyway, so stop
 * revising and pile up new pages instead.
 */
const ADMONISH_KEYS = [
  'editor.admonish0', 'editor.admonish1', 'editor.admonish2', 'editor.admonish3',
  'editor.admonish4', 'editor.admonish5', 'editor.admonish6', 'editor.admonish7',
  'editor.admonish8', 'editor.admonish9',
];

function pickAdmonish(lastRef?: React.MutableRefObject<number>): string {
  let idx = Math.floor(Math.random() * ADMONISH_KEYS.length);
  if (lastRef && idx === lastRef.current && ADMONISH_KEYS.length > 1) {
    idx = (idx + 1 + Math.floor(Math.random() * (ADMONISH_KEYS.length - 1))) % ADMONISH_KEYS.length;
  }
  if (lastRef) lastRef.current = idx;
  return ADMONISH_KEYS[idx];
}

export function useNoRegret(
  enabled: boolean,
  quota: number,
  editorText: string,
  onAccept: (value: string) => void,
  editorRef: React.RefObject<HTMLTextAreaElement | null>,
) {
  const dispatch = useDispatch();

  const enabledRef = useRef(enabled);
  enabledRef.current = enabled;

  // The ledger: remaining deletable chars this session, plus the configured
  // budget (decides which blocked-message flavour to use). Reset whenever
  // the mode is toggled or the budget is re-tuned.
  const budgetRef = useRef(quota);
  const remainingRef = useRef(quota);
  // Pre-approved deletion estimate from the last event-level decision; the
  // onChange ledger consumes it once. Reset on every new event so a no-op
  // event can't leave stale credit behind.
  const creditRef = useRef(0);
  useEffect(() => {
    budgetRef.current = quota;
    remainingRef.current = quota;
    creditRef.current = 0;
  }, [enabled, quota]);

  // Selection as of the last caret move — the pre-input selection for the
  // onChange net guard's caret restore.
  const selRef = useRef({ start: 0, end: 0 });
  // IME composition window + one-event grace (Safari fires compositionend
  // before the final input event).
  const composingRef = useRef(false);
  const justComposedRef = useRef(false);

  const blockedCountRef = useRef(0);
  const lastAdmonishRef = useRef(-1);
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => { if (toastTimerRef.current) clearTimeout(toastTimerRef.current); }, []);

  const flashToast = useCallback((payload: { key: string; values?: Record<string, string | number>; admonishKey?: string }) => {
    dispatch({ type: 'SET_TOAST', payload });
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => {
      dispatch({ type: 'SET_TOAST', payload: null });
    }, TOAST_MS);
  }, [dispatch]);

  const noteBlocked = useCallback((need?: number) => {
    const admonishKey = pickAdmonish(lastAdmonishRef);
    if (budgetRef.current > 0 && need != null) {
      flashToast({
        key: 'editor.noRegretQuotaExhausted',
        values: { need, left: remainingRef.current },
        admonishKey,
      });
      return;
    }
    blockedCountRef.current += 1;
    flashToast({ key: 'editor.noRegretBlocked', values: { n: blockedCountRef.current }, admonishKey });
  }, [flashToast]);

  const selection = (el: HTMLTextAreaElement) => ({
    start: el.selectionStart ?? 0,
    end: el.selectionEnd ?? 0,
  });

  const onKeyDown = useCallback((e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (!enabledRef.current) return;
    creditRef.current = 0;
    // IME: composition keystrokes (keyCode 229) may delete pinyin freely.
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    const el = e.currentTarget;
    const selLen = (el.selectionEnd ?? 0) - (el.selectionStart ?? 0);
    if (e.key === 'Backspace' || e.key === 'Delete') {
      // Collapsed caret deletes one char; Ctrl/Alt+Backspace may take a
      // whole word — the underestimate is corrected by the net guard.
      const need = selLen > 0 ? selLen : 1;
      if (need > remainingRef.current) {
        e.preventDefault();
        noteBlocked(need);
        return;
      }
      creditRef.current = need;
      return;
    }
    // Undo = taking back committed moves, size unknown → let it through and
    // let the net guard measure the real shrink. Redo re-adds — allow.
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
      return;
    }
    // Typing over a selection replaces (deletes) it — place the caret first.
    if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && selLen > 0) {
      if (selLen > remainingRef.current) {
        e.preventDefault();
        noteBlocked(selLen);
        return;
      }
      creditRef.current = selLen;
    }
  }, [noteBlocked]);

  const onCut = useCallback((e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    if (!enabledRef.current) return;
    creditRef.current = 0;
    const { start, end } = selection(e.currentTarget);
    const selLen = end - start;
    if (selLen > remainingRef.current) {
      e.preventDefault();
      noteBlocked(selLen);
      return;
    }
    creditRef.current = selLen;
  }, [noteBlocked]);

  const onPaste = useCallback((e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    if (!enabledRef.current) return;
    creditRef.current = 0;
    const { start, end } = selection(e.currentTarget);
    const selLen = end - start;
    if (selLen > 0 && selLen > remainingRef.current) {
      e.preventDefault();
      noteBlocked(selLen);
      return;
    }
    creditRef.current = selLen;
  }, [noteBlocked]);

  const onDrop = useCallback((e: React.DragEvent<HTMLTextAreaElement>) => {
    if (!enabledRef.current) return;
    creditRef.current = 0;
    e.preventDefault();
    noteBlocked();
  }, [noteBlocked]);

  const onSelect = useCallback((e: React.SyntheticEvent<HTMLTextAreaElement>) => {
    selRef.current = selection(e.currentTarget);
  }, []);

  const onCompositionStart = useCallback(() => { composingRef.current = true; }, []);
  const onCompositionEnd = useCallback(() => {
    composingRef.current = false;
    justComposedRef.current = true;
  }, []);

  const handleChange = useCallback((e: React.ChangeEvent<HTMLTextAreaElement>) => {
    const next = e.target.value;
    if (!enabledRef.current) {
      onAccept(next);
      return;
    }
    // React types ChangeEvent's nativeEvent as plain Event; the real event is
    // an InputEvent carrying isComposing (absent in some test environments).
    const composing = (e.nativeEvent as { isComposing?: boolean }).isComposing === true;
    if (composingRef.current || composing || justComposedRef.current) {
      justComposedRef.current = false;
      creditRef.current = 0;
      onAccept(next);
      return;
    }
    const credit = creditRef.current;
    creditRef.current = 0;
    const netShrink = editorText.length - next.length;
    if (credit > 0 || netShrink > 0) {
      // Charge the larger of the pre-approved estimate and the real shrink:
      // covers type-overs (net growth but N chars died) and underestimates
      // (Ctrl+Backspace word deletes).
      const need = Math.max(credit, netShrink);
      if (need <= remainingRef.current) {
        remainingRef.current -= need;
        onAccept(next);
        flashToast({
          key: 'editor.noRegretQuotaLeft',
          values: { n: need, left: remainingRef.current },
        });
        return;
      }
      // Over budget → restore the DOM; the controlled value never changed.
      const el = editorRef.current;
      if (el) {
        el.value = editorText;
        const { start, end } = selRef.current;
        requestAnimationFrame(() => {
          try { el.setSelectionRange(start, end); } catch { /* detached */ }
        });
      }
      noteBlocked(need);
      return;
    }
    onAccept(next);
  }, [editorText, editorRef, flashToast, noteBlocked, onAccept]);

  // Handlers change identity only with editorText/onAccept; the ledger and
  // guard flags live in refs so toggling the mode never re-wires the textarea.
  return useMemo(() => ({
    onKeyDown,
    onCut,
    onPaste,
    onDrop,
    onSelect,
    onCompositionStart,
    onCompositionEnd,
    onChange: handleChange,
  }), [onKeyDown, onCut, onPaste, onDrop, onSelect, onCompositionStart, onCompositionEnd, handleChange]);
}
