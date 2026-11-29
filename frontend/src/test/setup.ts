import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach } from 'vitest';
import { cleanup } from '@testing-library/react';

// jsdom lacks ResizeObserver — the navigator minimap observes the canvas
// via it; a no-op stub is enough (real size tracking is a browser concern).
class ResizeObserverStub {
  observe() { /* no-op */ }
  unobserve() { /* no-op */ }
  disconnect() { /* no-op */ }
}
if (typeof (globalThis as any).ResizeObserver === 'undefined') {
  (globalThis as any).ResizeObserver = ResizeObserverStub;
}

// Unmount React trees after each test (testing-library housekeeping).
afterEach(() => {
  cleanup();
});

// Isolate localStorage between tests so projectStore tests don't bleed.
beforeEach(() => {
  localStorage.clear();
});