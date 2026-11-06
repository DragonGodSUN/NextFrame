/**
 * Consume an SSE stream from the backend.
 *
 * Calls onToken for each text delta, onDone when streaming completes.
 * Returns an abort function to cancel the stream.
 */

/** Token usage reported on the stream's terminal frame (all zero when the
 * provider sent no usage block). */
export interface HintUsage {
  promptTokens: number;
  completionTokens: number;
  cacheHitTokens: number;
  cacheMissTokens: number;
}

export function streamFromBackend(
  url: string,
  body: unknown,
  callbacks: {
    onToken: (text: string, accumulated: string) => void;
    onReasoning?: (reasoning: string, accumulated: string) => void;
    onDone: (fullText: string, reasoningText?: string, usage?: HintUsage) => void;
    onError: (error: string) => void;
    onSaved?: (filepath: string, filename: string) => void;
  },
): () => void {
  const controller = new AbortController();

  (async () => {
    try {
      const resp = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: controller.signal,
      });

      if (!resp.ok) {
        const errText = await resp.text().catch(() => resp.statusText);
        // Try to extract clean error message (FastAPI returns JSON for validation errors)
        let msg = errText;
        try {
          const parsed = JSON.parse(errText);
          msg = parsed.detail || errText;
        } catch {}
        callbacks.onError(msg.slice(0, 200));
        return;
      }

      const reader = resp.body?.getReader();
      if (!reader) {
        callbacks.onError('Response body is not readable');
        return;
      }

      const decoder = new TextDecoder();
      let buffer = '';
      let fullText = '';
      let fullReasoning = '';
      let doneCalled = false;

      const processLine = (line: string) => {
        if (!line.startsWith('data: ')) return;
        try {
          const data = JSON.parse(line.slice(6));
          if (data.text) {
            fullText = data.accumulated || fullText + data.text;
            callbacks.onToken(data.text, fullText);
          }
          if (data.reasoning) {
            fullReasoning = data.reasoning_accumulated || fullReasoning + data.reasoning;
            callbacks.onReasoning?.(data.reasoning, fullReasoning);
          }
          if (data.done) {
            fullText = data.full_text || fullText;
            const reasoningText = data.reasoning_text || fullReasoning;
            const usage: HintUsage = {
              promptTokens: data.prompt_tokens ?? 0,
              completionTokens: data.completion_tokens ?? 0,
              cacheHitTokens: data.cache_hit_tokens ?? 0,
              cacheMissTokens: data.cache_miss_tokens ?? 0,
            };
            callbacks.onDone(fullText, reasoningText || undefined, usage);
            doneCalled = true;
          } else if (data.saved) {
            callbacks.onSaved?.(data.saved, data.filename || '');
          } else if (data.error) {
            callbacks.onError(data.error);
          }
        } catch { /* skip */ }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) {
          // Flush remaining buffer
          if (buffer) {
            for (const line of buffer.split('\n')) {
              processLine(line);
            }
          }
          // Fallback: ensure onDone is called at least once
          if (!doneCalled) {
            callbacks.onDone(fullText);
          }
          break;
        }

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          processLine(line);
        }
      }
    } catch (err: any) {
      if (err.name === 'AbortError') return;
      callbacks.onError(err.message || 'Stream connection failed');
    }
  })();

  return () => controller.abort();
}
