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
  const m = content.match(/## 续写\n([\s\S]*)/);
  return m ? m[1].trim() : content;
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
