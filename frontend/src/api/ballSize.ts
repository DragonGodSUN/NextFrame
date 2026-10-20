/**
 * Icon diameter bounds shared by the quick panel and the full settings panel.
 *
 * Keep these numbers in sync with the backend:
 * `server/models/config.py` (`ge=32, le=256`) and
 * `server/attach/overlay.py` (`_BALL_MIN_SIZE` / `_BALL_MAX_SIZE`).
 * The ball's own wheel/menu cycle through eight presets inside this range.
 */

export const BALL_MIN_SIZE = 32;
export const BALL_MAX_SIZE = 256;
export const BALL_SIZE_STEP = 8;

/** Clamp + snap a size to the 8 px grid both panels and the ball understand. */
export function clampBallSize(size: number): number {
  if (!Number.isFinite(size)) return 72;
  const clamped = Math.min(BALL_MAX_SIZE, Math.max(BALL_MIN_SIZE, size));
  return Math.round(clamped / BALL_SIZE_STEP) * BALL_SIZE_STEP;
}
