import { useState, useEffect, useCallback, useRef } from 'react';

const DRAFT_KEY = 'nextframe-draft';

/** Load draft from localStorage. Returns '' if none found. */
export function loadDraft(): string {
  try {
    return localStorage.getItem(DRAFT_KEY) ?? '';
  } catch {
    return '';
  }
}

/** Save draft to localStorage. */
function saveDraft(text: string) {
  try {
    localStorage.setItem(DRAFT_KEY, text);
  } catch { /* quota exceeded, ignore */ }
}

/**
 * Hook that manages editor text with auto-save to localStorage.
 * Debounces saves by 800ms.
 */
export function useAutoSave() {
  const [text, setText] = useState(() => loadDraft());
  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  // Load on mount once
  useEffect(() => {
    setText(loadDraft());
  }, []);

  const setTextAndSave = useCallback((value: string) => {
    setText(value);
    clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => saveDraft(value), 800);
  }, []);

  // Flush on unmount
  useEffect(() => {
    return () => {
      clearTimeout(timerRef.current);
      if (text) saveDraft(text);
    };
    // Only on unmount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return [text, setTextAndSave] as const;
}
