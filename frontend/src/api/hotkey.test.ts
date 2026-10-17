/**
 * Tests for the hotkey recorder.
 *
 * The recorded string is handed to the Python `keyboard` library as-is, so a
 * name it cannot parse (browser `ArrowUp`, `PageDown`, `PrintScreen`) used to
 * save a hotkey that could never register — the UI said "saved" while the
 * global listener stayed dead. These cases pin the translation and the
 * refusals (modifiers alone, auto-repeat, Win/Cmd combos, navigation keys).
 */

import { describe, it, expect } from 'vitest';

import { comboFromKeydown, type KeyLike } from './hotkey';

function key(keyValue: string, mods: Partial<KeyLike> = {}): KeyLike {
  return {
    key: keyValue,
    repeat: false,
    ctrlKey: false,
    altKey: false,
    shiftKey: false,
    metaKey: false,
    ...mods,
  };
}

describe('comboFromKeydown', () => {
  it('records a plain key', () => {
    expect(comboFromKeydown(key('f2'))).toBe('f2');
    expect(comboFromKeydown(key('F2'))).toBe('f2');
    expect(comboFromKeydown(key('a'))).toBe('a');
  });

  it('records modifier combos', () => {
    expect(comboFromKeydown(key('F2', { altKey: true }))).toBe('alt+f2');
    expect(comboFromKeydown(key('p', { ctrlKey: true, shiftKey: true }))).toBe('ctrl+shift+p');
    expect(comboFromKeydown(key(' ', { ctrlKey: true }))).toBe('ctrl+space');
  });

  it('translates browser key names to keyboard-library names', () => {
    expect(comboFromKeydown(key('ArrowUp'))).toBe('up');
    expect(comboFromKeydown(key('ArrowDown', { altKey: true }))).toBe('alt+down');
    expect(comboFromKeydown(key('PageDown'))).toBe('page down');
    expect(comboFromKeydown(key('PrintScreen'))).toBe('print screen');
    expect(comboFromKeydown(key('Home'))).toBe('home');
  });

  it('refuses modifier-only presses and navigation keys', () => {
    for (const name of ['Control', 'Shift', 'Alt', 'Meta', 'Escape', 'Tab', 'Enter']) {
      expect(comboFromKeydown(key(name))).toBeNull();
    }
  });

  it('ignores auto-repeat so holding a key does not spam saves', () => {
    expect(comboFromKeydown(key('f2', { repeat: true }))).toBeNull();
  });

  it('refuses Win/Cmd combos instead of recording the bare key', () => {
    // Dropping the modifier would register a global "p" and swallow every p.
    expect(comboFromKeydown(key('p', { metaKey: true }))).toBeNull();
  });

  it('refuses keys the library cannot name', () => {
    expect(comboFromKeydown(key('F13'))).toBeNull(); // keyboard supports f1-f12
    expect(comboFromKeydown(key('Unidentified'))).toBeNull();
  });
});
