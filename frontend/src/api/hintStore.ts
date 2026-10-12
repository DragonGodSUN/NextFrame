/**
 * Hint persistence — saves/loads via backend file storage in _提示记录/.
 */

export interface HintItem {
  path: string;
  name: string;
  content: string;
  preview: string;
  modified: string;
}

/** Save a hint to the project's _提示记录/ folder. */
export async function saveHintRemote(
  backendUrl: string,
  folderPath: string,
  context: string,
  hintText: string,
  mode: string,
  temperature: number,
  reasoningText?: string,
) {
  try {
    await fetch(`${backendUrl}/api/hints/save`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        folder_path: folderPath,
        context,
        hint_text: hintText,
        mode,
        temperature,
        reasoning_text: reasoningText || '',
      }),
    });
  } catch { /* silently fail */ }
}

/** List all hint files in the project. */
export async function listHints(backendUrl: string, folderPath: string): Promise<HintItem[]> {
  try {
    const resp = await fetch(
      `${backendUrl}/api/hints?folder_path=${encodeURIComponent(folderPath)}`
    );
    const data = await resp.json();
    return data.hints || [];
  } catch {
    return [];
  }
}

/** Read a single hint file. */
export async function readHint(backendUrl: string, filePath: string): Promise<string> {
  try {
    const resp = await fetch(
      `${backendUrl}/api/hints/read?file_path=${encodeURIComponent(filePath)}`
    );
    const data = await resp.json();
    return data.content || '';
  } catch {
    return '';
  }
}

/** Delete all hint files in the project. */
export async function clearHintsRemote(backendUrl: string, folderPath: string) {
  try {
    await fetch(
      `${backendUrl}/api/hints/clear?folder_path=${encodeURIComponent(folderPath)}`,
      { method: 'DELETE' }
    );
  } catch { /* silently fail */ }
}

/** Extract hint text from stored markdown content. */
export function extractHintText(content: string): string {
  // Match "## 续写" or "## 建议" (guidance records) — stops at next ## or end
  const m = content.match(/## (?:续写|建议)\n([\s\S]*?)(?=\n##|\n*$)/);
  return m ? m[1].trim() : content;
}

/** Extract reasoning from stored markdown content (blockquoted under ## 推理过程). */
export function extractReasoning(content: string): string {
  const m = content.match(/## 推理过程\n([\s\S]*?)(?=\n##|\n*$)/);
  if (!m) return '';
  // Strip blockquote markers
  return m[1]
    .split('\n')
    .map(line => line.replace(/^>\s?/, ''))
    .join('\n')
    .trim();
}

/** Extract context from stored markdown content. */
export function extractContext(content: string): string {
  const m = content.match(/## 上下文\n([\s\S]*?)\n##/);
  return m ? m[1].trim() : '';
}

/** Extract mode from stored markdown content. */
export function extractMode(content: string): string {
  const m = content.match(/- 模式: (\w+)/);
  return m ? m[1] : 'hint';
}

/** Icon for a record mode (💡 hint/memory · 📄 draft · 🧭 guide · 🪝 attach). */
export function modeIcon(mode: string): string {
  if (mode === 'draft') return '📄';
  if (mode === 'guide') return '🧭';
  if (mode === 'attach') return '🪝';
  return '💡';
}

/** Parse timestamp from filename or content. */
export function parseHintTime(name: string, modified: string): string {
  // Filename: 20260701_173045.md
  const m = name.match(/^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})/);
  if (m) {
    return `${m[1]}-${m[2]}-${m[3]} ${m[4]}:${m[5]}`;
  }
  // Fallback: use modified date
  const d = new Date(modified);
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** Split reasoning text into paragraphs for rendering. */
export function splitReasoning(text: string): string[] {
  return text.split(/\n{2,}/).filter(Boolean);
}

/**
 * Split guidance text into numbered suggestions for list rendering.
 *
 * Recognizes "1." / "1、" / "1)" markers (possibly markdown-bolded). Lines
 * without a marker are appended to the previous item (continuation), or
 * kept as loose blocks before the first marker. Returns an empty array
 * when the text has no suggestion structure at all (caller falls back to
 * plain paragraph rendering).
 */
export function splitSuggestions(text: string): string[] {
  const items: string[] = [];
  let current = '';
  let sawMarker = false;

  for (const rawLine of text.split('\n')) {
    const line = rawLine.trim();
    if (!line) continue;
    if (/^\d+\s*[.、)）]/.test(line)) {
      sawMarker = true;
      if (current) items.push(current);
      current = line.replace(/^\d+\s*[.、)）]\s*/, '');
    } else if (current) {
      current += '\n' + line;
    } else {
      items.push(line);
    }
  }
  if (current) items.push(current);

  return sawMarker ? items : [];
}
