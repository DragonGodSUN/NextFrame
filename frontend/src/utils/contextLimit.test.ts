import { describe, it, expect } from 'vitest';
import { truncateAtBoundary } from './contextLimit';

describe('truncateAtBoundary', () => {
  it('returns text unchanged when within the limit', () => {
    expect(truncateAtBoundary('短文本', 100)).toBe('短文本');
  });

  it('returns text unchanged when limit is 0 (no cap)', () => {
    const long = '任何长度'.repeat(1000);
    expect(truncateAtBoundary(long, 0)).toBe(long);
  });

  it('hard-cuts to the tail when over the limit', () => {
    const text = 'a'.repeat(600);
    expect(truncateAtBoundary(text, 100)).toBe('a'.repeat(100));
  });

  it('realigns to the first paragraph break in the lookahead window', () => {
    const tail = 'A'.repeat(80);
    const text = 'x'.repeat(500) + '\n' + 'abcdef' + tail;
    // limit 100 → hard cut at index 487; the \n at index 500 realigns the start.
    expect(truncateAtBoundary(text, 100)).toBe('abcdef' + tail);
  });

  it('falls back to a sentence ender when no paragraph break is near', () => {
    const tail = '这是完整结尾。';
    const text = 'x'.repeat(500) + '保留句一。保留句二。' + tail;
    // limit 30 → hard cut at index 487 (13 x's into the window);
    // the first 。 realigns the start to the beginning of 保留句二。
    expect(truncateAtBoundary(text, 30)).toBe('保留句二。' + tail);
  });

  it('falls back to the hard cut when no boundary exists in the window', () => {
    const text = 'a'.repeat(600);
    expect(truncateAtBoundary(text, 100)).toBe('a'.repeat(100));
  });
});
