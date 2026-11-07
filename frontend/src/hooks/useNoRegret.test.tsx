import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, fireEvent, createEvent, act } from '@testing-library/react';
import { useRef, useState } from 'react';
import '../i18n';
import { AppProvider, useApp } from '../context/AppContext';
import { useNoRegret } from './useNoRegret';

const SEED = '已落子的正文不可删除';

function ToastProbe() {
  const { toast } = useApp();
  return <div data-testid="toast">{toast ? JSON.stringify(toast) : ''}</div>;
}

function Harness({ enabled, quota = 0 }: { enabled: boolean; quota?: number }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const [text, setText] = useState(SEED);
  const handlers = useNoRegret(enabled, quota, text, setText, ref);
  return (
    <>
      <textarea ref={ref} data-testid="ta" value={text} {...handlers} />
      <ToastProbe />
    </>
  );
}

async function renderHarness(enabled: boolean, quota = 0) {
  return await act(async () => render(<AppProvider><Harness enabled={enabled} quota={quota} /></AppProvider>));
}

function firedKeydown(ta: HTMLTextAreaElement, init: Record<string, unknown>) {
  const evt = createEvent.keyDown(ta, init as never);
  const spy = vi.spyOn(evt, 'preventDefault');
  fireEvent(ta, evt);
  return spy; // the mock function itself — assert with toHaveBeenCalled()
}

/** Parse the probe's toast payload JSON. */
function toastPayload(getByTestId: (id: string) => HTMLElement) {
  return JSON.parse(getByTestId('toast').textContent || '{}');
}

/** Blocked toasts must carry a random admonition key from the pool. */
function expectAdmonishKey(payload: { admonishKey?: string }) {
  expect(payload.admonishKey).toMatch(/^editor\.admonish\d$/);
}

describe('useNoRegret — enabled', () => {
  beforeEach(() => { localStorage.clear(); });

  it('blocks Backspace and Delete keydowns', async () => {
    const { getByTestId } = await renderHarness(true);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    for (const key of ['Backspace', 'Delete']) {
      const spy = firedKeydown(ta, { key });
      expect(spy).toHaveBeenCalled();
    }
    expect(ta.value).toBe(SEED);
  });

  it('delegates Ctrl+Z undo to the net guard; allows redo and copy', async () => {
    const { getByTestId } = await renderHarness(true);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    // Undo size is unknowable at keydown — it is let through and measured by
    // the onChange ledger against the quota.
    expect(firedKeydown(ta, { key: 'z', ctrlKey: true })).not.toHaveBeenCalled();
    expect(firedKeydown(ta, { key: 'z', ctrlKey: true, shiftKey: true })).not.toHaveBeenCalled();
    expect(firedKeydown(ta, { key: 'c', ctrlKey: true })).not.toHaveBeenCalled();
  });

  it('blocks printable keys typed over a selection, allows plain typing keys', async () => {
    const { getByTestId } = await renderHarness(true);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    // No selection: printable keys pass through.
    expect(firedKeydown(ta, { key: 'x' })).not.toHaveBeenCalled();
    // Selection: typing over it would delete — blocked.
    ta.setSelectionRange(2, 7);
    expect(firedKeydown(ta, { key: 'x' })).toHaveBeenCalled();
    expect(ta.value).toBe(SEED);
  });

  it('lets IME composition keystrokes through (keyCode 229 / isComposing)', async () => {
    const { getByTestId } = await renderHarness(true);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    expect(firedKeydown(ta, { key: 'Backspace', keyCode: 229 })).not.toHaveBeenCalled();
    expect(firedKeydown(ta, { key: 'Backspace', isComposing: true })).not.toHaveBeenCalled();
  });

  it('blocks cut with a selection, paste-over-selection and drop; allows no-op cut and insertion paste', async () => {
    const { getByTestId } = await renderHarness(true);
    const ta = getByTestId('ta') as HTMLTextAreaElement;

    // Cut with a collapsed selection removes nothing — a no-op, allowed.
    const cutNoop = createEvent.cut(ta);
    const cutNoopSpy = vi.spyOn(cutNoop, 'preventDefault');
    fireEvent(ta, cutNoop);
    expect(cutNoopSpy).not.toHaveBeenCalled();

    ta.setSelectionRange(0, 4);
    const cut = createEvent.cut(ta);
    const cutSpy = vi.spyOn(cut, 'preventDefault');
    fireEvent(ta, cut);
    expect(cutSpy).toHaveBeenCalled();

    ta.setSelectionRange(0, 4);
    const pasteOver = createEvent.paste(ta);
    const pasteOverSpy = vi.spyOn(pasteOver, 'preventDefault');
    fireEvent(ta, pasteOver);
    expect(pasteOverSpy).toHaveBeenCalled();

    ta.setSelectionRange(4, 4); // collapsed caret → pure insertion
    const pasteIn = createEvent.paste(ta);
    const pasteInSpy = vi.spyOn(pasteIn, 'preventDefault');
    fireEvent(ta, pasteIn);
    expect(pasteInSpy).not.toHaveBeenCalled();

    const drop = createEvent.drop(ta);
    const dropSpy = vi.spyOn(drop, 'preventDefault');
    fireEvent(ta, drop);
    expect(dropSpy).toHaveBeenCalled();
  });

  it('reverts a committed shortening via the onChange net guard', async () => {
    const { getByTestId } = await renderHarness(true);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    fireEvent.change(ta, { target: { value: SEED.slice(0, 5) } });
    expect(ta.value).toBe(SEED); // DOM restored, state untouched
    const payload = toastPayload(getByTestId);
    expect(payload).toMatchObject({ key: 'editor.noRegretBlocked', values: { n: 1 } });
    expectAdmonishKey(payload);
  });

  it('accepts additions via onChange and counts blocked attempts', async () => {
    const { getByTestId } = await renderHarness(true);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    fireEvent.change(ta, { target: { value: SEED + '接着写' } });
    expect(ta.value).toBe(SEED + '接着写');

    fireEvent.change(ta, { target: { value: '后悔了' } }); // blocked (#1)
    fireEvent.change(ta, { target: { value: '又后悔' } }); // blocked (#2)
    const payload = toastPayload(getByTestId);
    expect(payload).toMatchObject({ key: 'editor.noRegretBlocked', values: { n: 2 } });
    expectAdmonishKey(payload);
    expect(ta.value).toBe(SEED + '接着写');
  });

  it('rotates admonitions without repeating the same line back to back', async () => {
    const { getByTestId } = await renderHarness(true);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    fireEvent.change(ta, { target: { value: '悔一' } });
    const first = toastPayload(getByTestId).admonishKey;
    fireEvent.change(ta, { target: { value: '悔二' } });
    const second = toastPayload(getByTestId).admonishKey;
    expectAdmonishKey({ admonishKey: first });
    expectAdmonishKey({ admonishKey: second });
    expect(second).not.toBe(first); // no consecutive repeats
  });

  it('allows shrink during IME composition (pinyin → hanzi commit)', async () => {
    const { getByTestId } = await renderHarness(true);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    fireEvent.compositionStart(getByTestId('ta'));
    fireEvent.change(ta, { target: { value: '你好' } });
    expect(ta.value).toBe('你好');
    fireEvent.compositionEnd(getByTestId('ta'));
    // One-event grace after compositionend (Safari fires the final commit
    // input after the end event) — the first change is accepted as-is.
    fireEvent.change(ta, { target: { value: '你' } });
    expect(ta.value).toBe('你');
    // Grace consumed: the guard resumes and blocks this shrink.
    fireEvent.change(ta, { target: { value: '' } });
    expect(ta.value).toBe('你');
    // Growth still accepted.
    fireEvent.change(ta, { target: { value: '你好多余' } });
    expect(ta.value).toBe('你好多余');
  });
});

describe('useNoRegret — quota (小悔不是悔)', () => {
  beforeEach(() => { localStorage.clear(); });

  it('allows a Backspace within quota, charges it and reports the remainder', async () => {
    const { getByTestId } = await renderHarness(true, 10);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    expect(firedKeydown(ta, { key: 'Backspace' })).not.toHaveBeenCalled();
    fireEvent.change(ta, { target: { value: SEED.slice(0, -1) } });
    expect(ta.value).toBe(SEED.slice(0, -1)); // accepted
    expect(toastPayload(getByTestId)).toMatchObject({
      key: 'editor.noRegretQuotaLeft',
      values: { n: 1, left: 9 },
    }); // quota-used toast carries no admonition
    expect(toastPayload(getByTestId).admonishKey).toBeUndefined();
  });

  it('blocks a deletion exceeding the quota and reverts the DOM', async () => {
    const { getByTestId } = await renderHarness(true, 5);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    fireEvent.change(ta, { target: { value: SEED.slice(0, 2) } }); // shrink 8 > 5
    expect(ta.value).toBe(SEED);
    const payload = toastPayload(getByTestId);
    expect(payload).toMatchObject({
      key: 'editor.noRegretQuotaExhausted',
      values: { need: 8, left: 5 },
    });
    expectAdmonishKey(payload);
  });

  it('charges the selection size for type-over even when the net result grows', async () => {
    const { getByTestId } = await renderHarness(true, 10);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    ta.setSelectionRange(2, 7); // 5 chars selected
    expect(firedKeydown(ta, { key: 'x' })).not.toHaveBeenCalled(); // within quota → allowed
    // Replace 5 chars with 1: net shrink 4, but the estimate (credit) is 5.
    fireEvent.change(ta, { target: { value: SEED.slice(0, 2) + 'x' + SEED.slice(7) } });
    expect(ta.value).toBe(SEED.slice(0, 2) + 'x' + SEED.slice(7));
    expect(toastPayload(getByTestId)).toMatchObject({
      key: 'editor.noRegretQuotaLeft',
      values: { n: 5, left: 5 },
    });
  });

  it('blocks type-over exceeding the quota', async () => {
    const { getByTestId } = await renderHarness(true, 2);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    ta.setSelectionRange(2, 7); // 5 chars selected > 2
    expect(firedKeydown(ta, { key: 'x' })).toHaveBeenCalled();
    expect(ta.value).toBe(SEED);
  });

  it('allows cut within quota and charges it', async () => {
    const { getByTestId } = await renderHarness(true, 10);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    ta.setSelectionRange(0, 4);
    const cut = createEvent.cut(ta);
    const cutSpy = vi.spyOn(cut, 'preventDefault');
    fireEvent(ta, cut);
    expect(cutSpy).not.toHaveBeenCalled();
    fireEvent.change(ta, { target: { value: SEED.slice(4) } });
    expect(ta.value).toBe(SEED.slice(4));
    expect(toastPayload(getByTestId)).toMatchObject({
      key: 'editor.noRegretQuotaLeft',
      values: { n: 4, left: 6 },
    });
  });

  it('blocks cut exceeding the quota', async () => {
    const { getByTestId } = await renderHarness(true, 2);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    ta.setSelectionRange(0, 4);
    const cut = createEvent.cut(ta);
    const cutSpy = vi.spyOn(cut, 'preventDefault');
    fireEvent(ta, cut);
    expect(cutSpy).toHaveBeenCalled();
  });

  it('measures undo by its real shrink via the net guard', async () => {
    const { getByTestId } = await renderHarness(true, 3);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    expect(firedKeydown(ta, { key: 'z', ctrlKey: true })).not.toHaveBeenCalled();
    fireEvent.change(ta, { target: { value: SEED.slice(0, -2) } }); // undo shrinks 2 ≤ 3
    expect(ta.value).toBe(SEED.slice(0, -2));
    expect(toastPayload(getByTestId)).toMatchObject({
      key: 'editor.noRegretQuotaLeft',
      values: { n: 2, left: 1 },
    });
    fireEvent.change(ta, { target: { value: SEED.slice(0, -7) } }); // shrink 5 > 1 → reverted
    expect(ta.value).toBe(SEED.slice(0, -2));
  });

  it('resets the ledger when the mode is re-enabled', async () => {
    const view = await renderHarness(true, 10);
    const ta = view.getByTestId('ta') as HTMLTextAreaElement;
    fireEvent.change(ta, { target: { value: SEED.slice(0, 7) } }); // charge 3 → 7 left
    expect(ta.value).toBe(SEED.slice(0, 7));

    await act(async () => view.rerender(<AppProvider><Harness enabled={false} quota={10} /></AppProvider>));
    fireEvent.change(ta, { target: { value: '' } }); // disabled → unaccounted
    expect(ta.value).toBe('');

    await act(async () => view.rerender(<AppProvider><Harness enabled quota={10} /></AppProvider>));
    // Ledger reset to the full budget: an 8-char shrink would exceed the
    // pre-reset remainder (7) but fits a fresh budget of 10.
    fireEvent.change(ta, { target: { value: '十个字十个字十个字' } }); // insert 9, accepted
    fireEvent.change(ta, { target: { value: '十' } }); // shrink 8 → charged
    expect(JSON.parse(view.getByTestId('toast').textContent || '{}')).toEqual({
      key: 'editor.noRegretQuotaLeft',
      values: { n: 8, left: 2 },
    });
    expect(ta.value).toBe('十');
  });
});

describe('useNoRegret — disabled', () => {
  beforeEach(() => { localStorage.clear(); });

  it('never interferes with normal editing', async () => {
    const { getByTestId } = await renderHarness(false);
    const ta = getByTestId('ta') as HTMLTextAreaElement;
    expect(firedKeydown(ta, { key: 'Backspace' })).not.toHaveBeenCalled();
    fireEvent.change(ta, { target: { value: SEED.slice(0, 3) } });
    expect(ta.value).toBe(SEED.slice(0, 3));
    expect(getByTestId('toast').textContent).toBe('');
  });
});
