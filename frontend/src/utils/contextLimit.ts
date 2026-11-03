/**
 * Sentence/paragraph-boundary-aligned truncation for prediction contexts.
 *
 * Keeps the TAIL of the text (the continuation attaches to the end) and
 * realigns the cut start to the first paragraph break — falling back to
 * the first sentence-ending punctuation — within a small lookahead window,
 * so the context never begins mid-word or mid-sentence.
 */

/** Characters that may end a sentence (CJK + Latin). */
const SENTENCE_END = /[。！？…”』」!?]/;

/** How far past the hard-cut point to look for a boundary before giving up. */
const LOOKAHEAD = 400;

export function truncateAtBoundary(text: string, limit: number): string {
  if (limit <= 0 || text.length <= limit) return text;
  const start = text.length - limit;
  const window = text.slice(start, start + LOOKAHEAD);

  // Prefer a paragraph break (line start) over a sentence ender.
  const nl = window.indexOf('\n');
  if (nl >= 0) {
    return text.slice(start + nl + 1);
  }
  const m = SENTENCE_END.exec(window);
  if (m) {
    return text.slice(start + m.index + 1);
  }
  // No boundary nearby — fall back to the hard cut.
  return text.slice(start);
}
