/**
 * Turn a browser keydown into a combo string the Python `keyboard` library
 * can register (e.g. `f2`, `alt+f2`, `ctrl+shift+space`).
 *
 * `e.key` does not use the library's names: arrows arrive as `ArrowUp`,
 * PageDown as `PageDown`, and so on. Recording those verbatim produced a
 * hotkey that saved fine but could never be registered — the UI claimed
 * success while the global listener stayed dead. This maps/whitelists the
 * names, and returns null for keys that cannot be a global hotkey.
 */

export interface KeyLike {
  key: string;
  repeat?: boolean;
  ctrlKey: boolean;
  altKey: boolean;
  shiftKey: boolean;
  metaKey?: boolean;
}

/** Browser `e.key` → `keyboard` library name. */
const NAMED_KEYS: Record<string, string> = {
  arrowup: 'up',
  arrowdown: 'down',
  arrowleft: 'left',
  arrowright: 'right',
  pageup: 'page up',
  pagedown: 'page down',
  home: 'home',
  end: 'end',
  insert: 'insert',
  delete: 'delete',
  backspace: 'backspace',
  space: 'space',
  ' ': 'space',
  printscreen: 'print screen',
  capslock: 'caps lock',
};

/** Bare modifier presses are not hotkeys on their own. */
const MODIFIER_KEYS = new Set([
  'control',
  'shift',
  'alt',
  'meta',
  'altgraph',
  'os',
  'hyper',
]);

/** Keys we refuse to record: they would hijack normal dialog navigation. */
const REFUSED_KEYS = new Set(['escape', 'tab', 'enter']);

const FUNCTION_KEY = /^f([1-9]|1[0-2])$/;

export function comboFromKeydown(e: KeyLike): string | null {
  // Holding a key must not emit a PUT per auto-repeat.
  if (e.repeat) return null;
  // A Win/Cmd combo cannot be recorded faithfully: the OS keeps the key for
  // itself, and dropping the modifier would register the bare letter instead
  // (a global "p" hotkey that swallows every p typed anywhere).
  if (e.metaKey) return null;
  const raw = e.key.toLowerCase();
  if (MODIFIER_KEYS.has(raw) || REFUSED_KEYS.has(raw)) return null;

  let main: string | null = NAMED_KEYS[raw] ?? null;
  if (main === null && e.key.length === 1 && raw !== ' ') {
    main = raw;
  }
  if (main === null && FUNCTION_KEY.test(raw)) {
    main = raw;
  }
  if (main === null) return null;

  const parts: string[] = [];
  if (e.ctrlKey) parts.push('ctrl');
  if (e.altKey) parts.push('alt');
  if (e.shiftKey) parts.push('shift');
  parts.push(main);
  return parts.join('+');
}
