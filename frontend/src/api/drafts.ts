/**
 * Draft box (草稿箱 `_续写草稿/`) API — raw fetch module (hintStore style).
 * HistoryPanel still reads the list via inline fetch; this module adds the
 * typed read endpoint for callers that hold a draft file path (the event
 * tree's 📜 draft section).
 */

export interface DraftReadResponse {
  status: 'ok';
  content: string;
  char_count: number;
}

/** Read one draft file from the project's draft box by absolute path. */
export async function readDraft(
  backendUrl: string,
  filePath: string,
): Promise<DraftReadResponse> {
  const resp = await fetch(
    `${backendUrl}/api/drafts/read?file_path=${encodeURIComponent(filePath)}`,
  );
  const data = await resp.json();
  if (!resp.ok) {
    throw new Error(data?.detail || `HTTP ${resp.status}`);
  }
  return data as DraftReadResponse;
}
