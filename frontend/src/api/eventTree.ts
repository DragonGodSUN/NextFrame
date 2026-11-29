/**
 * Event tree (事件树) API — weave chapters into the main axis, speculate
 * fictional future branches, hand-edit nodes.
 *
 * Raw fetch module (hintStore.ts style). The LLM-backed operations
 * (weave/speculate) deliberately have no timeout: decomposing several
 * chapters or speculating can take well over 30s.
 */

import type {
  EventTreeData,
  EventTreeNodeCreateRequest,
  EventTreeNodeCreateResponse,
  EventTreeNodeUpdateRequest,
  EventTreeChapterUpdateRequest,
  EventTreeChapterUpdateResponse,
  EventTreeRecordKind,
  EventTreeRecordsResponse,
  EventTreeResetResponse,
  EventTreeResponse,
  EventTreeRestoreRequest,
  EventTreeRestoreResponse,
  EventTreeSpeculateRequest,
  EventTreeSpeculateResponse,
  EventTreeNodeDeleteResponse,
  EventTreeNodeUpdateResponse,
  EventTreeWeaveRequest,
  EventTreeWeaveResponse,
} from '@nextframe/shared';

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
  const data = await resp.json();
  if (!resp.ok) {
    throw new Error(data?.detail || `HTTP ${resp.status}`);
  }
  return data as T;
}

function post<T>(url: string, body: unknown): Promise<T> {
  return fetchJson<T>(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

/** Load the whole tree plus per-chapter woven/stale status. */
export async function loadEventTree(
  backendUrl: string,
  folderPath: string,
): Promise<EventTreeResponse> {
  return fetchJson<EventTreeResponse>(
    `${backendUrl}/api/event-tree?folder_path=${encodeURIComponent(folderPath)}`,
  );
}

/** Weave new chapters / rebuild full tree / rebuild one chapter. */
export async function weaveEventTree(
  backendUrl: string,
  req: EventTreeWeaveRequest,
): Promise<EventTreeWeaveResponse> {
  return post<EventTreeWeaveResponse>(`${backendUrl}/api/event-tree/weave`, req);
}

/** Speculate fictional future events from a node (new branch or append). */
export async function speculateEventTree(
  backendUrl: string,
  req: EventTreeSpeculateRequest,
): Promise<EventTreeSpeculateResponse> {
  return post<EventTreeSpeculateResponse>(`${backendUrl}/api/event-tree/speculate`, req);
}

/** Hand-add one fictional event under an existing node (a written parent
 * starts a new labeled branch root). */
export async function createEventNode(
  backendUrl: string,
  req: EventTreeNodeCreateRequest,
): Promise<EventTreeNodeCreateResponse> {
  return post<EventTreeNodeCreateResponse>(`${backendUrl}/api/event-tree/node`, req);
}

/** Edit a node (partial): title/summary, branch label, color. */
export async function updateEventNode(
  backendUrl: string,
  req: EventTreeNodeUpdateRequest,
): Promise<EventTreeNodeUpdateResponse> {
  return fetchJson<EventTreeNodeUpdateResponse>(
    `${backendUrl}/api/event-tree/node`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    },
  );
}

/** Edit a woven chapter's digest (章节级简述). */
export async function updateEventChapter(
  backendUrl: string,
  req: EventTreeChapterUpdateRequest,
): Promise<EventTreeChapterUpdateResponse> {
  return fetchJson<EventTreeChapterUpdateResponse>(
    `${backendUrl}/api/event-tree/chapter`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    },
  );
}

/** Delete one or many fictional nodes (with their descendants); written
 * nodes are refused by the backend. Missing ids are skipped server-side. */
export async function deleteEventNodes(
  backendUrl: string,
  folderPath: string,
  nodeIds: string[],
): Promise<EventTreeNodeDeleteResponse> {
  const qs = nodeIds.map((id) => `node_ids=${encodeURIComponent(id)}`).join('&');
  return fetchJson<EventTreeNodeDeleteResponse>(
    `${backendUrl}/api/event-tree/node?folder_path=${encodeURIComponent(folderPath)}&${qs}`,
    { method: 'DELETE' },
  );
}

/** List run records (编织/推演 separate subfolders). */
export async function listEventRecords(
  backendUrl: string,
  folderPath: string,
  kind: EventTreeRecordKind,
): Promise<EventTreeRecordsResponse> {
  return fetchJson<EventTreeRecordsResponse>(
    `${backendUrl}/api/event-tree/records?folder_path=${encodeURIComponent(folderPath)}&kind=${kind}`,
  );
}

/** Re-apply a run record onto the tree. */
export async function restoreEventRecord(
  backendUrl: string,
  req: EventTreeRestoreRequest,
): Promise<EventTreeRestoreResponse> {
  return post<EventTreeRestoreResponse>(`${backendUrl}/api/event-tree/records/restore`, req);
}

/** Wipe the whole tree for the project. */
export async function resetEventTree(
  backendUrl: string,
  folderPath: string,
): Promise<EventTreeResetResponse> {
  return fetchJson<EventTreeResetResponse>(
    `${backendUrl}/api/event-tree?folder_path=${encodeURIComponent(folderPath)}`,
    { method: 'DELETE' },
  );
}

// ── 监控台：streaming monitor frames (SSE) ──

/** One monitor frame from /weave/stream or /speculate/stream. */
export interface EventTreeFrame {
  type:
    | 'chapter_start' | 'skip' | 'token' | 'retry' | 'fallback'
    | 'draft_token' | 'draft_error'
    | 'chapter_done' | 'done' | 'error';
  chapter_index?: number;
  name?: string;
  position?: number;
  total?: number;
  reason?: 'unchanged' | 'stale';
  text?: string;
  excerpt?: string;
  events?: number;
  tokens?: number;
  message?: string;
  woven?: number[];
  stale?: number[];
  created_ids?: string[];
  tokens_used?: number;
  /** Speculation draft file path (done frame of a draft-enabled run). */
  draft_file?: string | null;
  tree?: EventTreeData;
}

export type EventTreeStreamPath =
  | '/api/event-tree/weave/stream'
  | '/api/event-tree/speculate/stream';

/**
 * Consume the monitor SSE stream (stream.ts idiom): each ``data: `` frame
 * is a JSON monitor event handed to onFrame. Returns an abort function.
 */
export function streamEventTree(
  backendUrl: string,
  path: EventTreeStreamPath,
  body: unknown,
  onFrame: (frame: EventTreeFrame) => void,
): () => void {
  const controller = new AbortController();
  (async () => {
    try {
      const resp = await fetch(`${backendUrl}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: controller.signal,
      });
      if (!resp.ok) {
        let msg = `HTTP ${resp.status}`;
        try {
          const parsed = await resp.json();
          msg = parsed?.detail || msg;
        } catch { /* non-JSON error body */ }
        onFrame({ type: 'error', message: msg });
        return;
      }
      const reader = resp.body?.getReader();
      if (!reader) {
        onFrame({ type: 'error', message: 'Response body is not readable' });
        return;
      }
      const decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let idx: number;
        while ((idx = buffer.indexOf('\n\n')) !== -1) {
          const raw = buffer.slice(0, idx);
          buffer = buffer.slice(idx + 2);
          const line = raw.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;
          try {
            onFrame(JSON.parse(line.slice(6)));
          } catch { /* skip malformed frame */ }
        }
      }
    } catch (e) {
      if ((e as Error).name !== 'AbortError') {
        onFrame({ type: 'error', message: String((e as Error).message || e) });
      }
    }
  })();
  return () => controller.abort();
}
