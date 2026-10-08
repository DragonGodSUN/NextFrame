/**
 * Where the NextFrame backend lives.
 *
 * The UI runs in two shapes, and the right default differs between them:
 *
 *   - `vite dev` / tests — the UI is served by Vite on :5173 while the API is a
 *     separate process on :8001, so the default must be an absolute URL.
 *   - packaged release — the backend serves this UI itself, so the API shares
 *     the page's origin. Deriving it from `window.location` keeps the bundle
 *     working even when the port is not the default 8001.
 *
 * A URL the user saved in Settings always wins over this default.
 */

export const FALLBACK_BACKEND_URL = 'http://127.0.0.1:8001';

export function defaultBackendUrl(): string {
  if (import.meta.env.DEV) return FALLBACK_BACKEND_URL;

  const origin =
    typeof window !== 'undefined' ? window.location?.origin : undefined;
  if (origin && /^https?:\/\//.test(origin)) return origin;

  return FALLBACK_BACKEND_URL;
}
