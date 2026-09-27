import { describe, it, expect } from 'vitest';
import {
  splitReasoning,
  splitSuggestions,
  extractHintText,
  extractReasoning,
  extractContext,
  extractMode,
  parseHintTime,
} from './hintStore';

// ── splitReasoning ──

describe('splitReasoning', () => {
  it('splits on two-or-more newlines', () => {
    const r = splitReasoning('段一\n\n段二\n\n段三');
    expect(r).toEqual(['段一', '段二', '段三']);
  });

  it('collapses 3+ newlines into one split', () => {
    const r = splitReasoning('a\n\n\n\nb');
    // two groups: a / b
    expect(r).toEqual(['a', 'b']);
  });

  it('filters out empty segments', () => {
    const r = splitReasoning('a\n\n\n\n');
    expect(r).toEqual(['a']);
  });

  it('returns empty array for empty input', () => {
    expect(splitReasoning('')).toEqual([]);
  });

  it('returns single-element array for no blank lines', () => {
    expect(splitReasoning('单段文字')).toEqual(['单段文字']);
  });
});

// ── splitSuggestions — numbered guidance items ──

describe('splitSuggestions', () => {
  it('splits "1. 2. 3." numbered lines and strips the markers', () => {
    const r = splitSuggestions('1. 走向 A\n2. 走向 B\n3. 走向 C');
    expect(r).toEqual(['走向 A', '走向 B', '走向 C']);
  });

  it('recognizes Chinese and paren markers (1、 1))', () => {
    expect(splitSuggestions('1、甲\n2、乙')).toEqual(['甲', '乙']);
    expect(splitSuggestions('1) 甲\n2) 乙')).toEqual(['甲', '乙']);
  });

  it('appends unnumbered continuation lines to the previous item', () => {
    const r = splitSuggestions('1. 建议标题\n理由补充说明\n2. 下一条建议');
    expect(r).toEqual(['建议标题\n理由补充说明', '下一条建议']);
  });

  it('keeps loose prose before the first marker as its own block', () => {
    const r = splitSuggestions('总体评价一句话\n1. 建议');
    expect(r).toEqual(['总体评价一句话', '建议']);
  });

  it('returns empty array when no numbered markers (fallback to paragraphs)', () => {
    expect(splitSuggestions('一段没有编号的普通文字')).toEqual([]);
    expect(splitSuggestions('')).toEqual([]);
  });

  it('ignores blank lines between items', () => {
    const r = splitSuggestions('1. 甲\n\n\n2. 乙');
    expect(r).toEqual(['甲', '乙']);
  });
});

// ── extractHintText — strips markdown section headers ──

describe('extractHintText', () => {
  it('extracts text under "## 续写" until next ##', () => {
    const md = '## 上下文\n前文\n\n## 续写\n这是提示文本\n\n## 推理过程\n> 思考';
    expect(extractHintText(md)).toBe('这是提示文本');
  });

  it('extracts text under "## 建议" (guidance records)', () => {
    const md = '## 上下文\n前文\n\n## 建议\n1. 建议一\n2. 建议二';
    expect(extractHintText(md)).toBe('1. 建议一\n2. 建议二');
  });

  it('returns content as-is when no 续写 header', () => {
    expect(extractHintText('plain content')).toBe('plain content');
  });

  it('captures to end when 续写 is the last section', () => {
    const md = '## 续写\n结尾文本';
    expect(extractHintText(md).replace(/\s+$/, '')).toBe('结尾文本');
  });
});

// ── extractReasoning — strips blockquote markers ──

describe('extractReasoning', () => {
  it('extracts and de-blockquotes reasoning section', () => {
    const md = '## 续写\nhint\n\n## 推理过程\n> 思考一\n> 思考二';
    expect(extractReasoning(md)).toBe('思考一\n思考二');
  });

  it('returns empty when no 推理过程 section', () => {
    expect(extractReasoning('## 续写\nonly')).toBe('');
  });

  it('handles lines without blockquote markers', () => {
    const md = '## 推理过程\n普通行\n> 引用行';
    expect(extractReasoning(md)).toBe('普通行\n引用行');
  });
});

// ── extractContext ──

describe('extractContext', () => {
  it('extracts text between 上下文 and next ## header', () => {
    const md = '## 上下文\n这段是上下文\n## 续写\nx';
    expect(extractContext(md)).toBe('这段是上下文');
  });

  it('returns empty when no 上下文 section', () => {
    expect(extractContext('## 续写\nx')).toBe('');
  });
});

// ── extractMode ──

describe('extractMode', () => {
  it('parses mode from "- 模式: xxx" line', () => {
    expect(extractMode('- 模式: hint')).toBe('hint');
    expect(extractMode('- 模式: memory')).toBe('memory');
  });

  it('defaults to hint when no pattern found', () => {
    expect(extractMode('no mode here')).toBe('hint');
  });
});

// ── parseHintTime ──

describe('parseHintTime', () => {
  it('parses timestamp from filename prefix', () => {
    expect(parseHintTime('20260701_173045_hint.md', '')).toBe('2026-07-01 17:30');
  });

  it('falls back to modified date when filename has no timestamp', () => {
    const modified = '2026-07-01T17:30:45';
    const r = parseHintTime('hint.md', modified);
    // Format: YYYY-MM-DD HH:MM
    expect(r).toMatch(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
    expect(r).toBe('2026-07-01 17:30');
  });

  it('pads single-digit month/day/hour', () => {
    expect(parseHintTime('20260105_090000.md', '')).toBe('2026-01-05 09:00');
  });
});