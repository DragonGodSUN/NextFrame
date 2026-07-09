import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach } from 'vitest';
import { cleanup } from '@testing-library/react';

// Unmount React trees after each test (testing-library housekeeping).
afterEach(() => {
  cleanup();
});

// Isolate localStorage between tests so projectStore tests don't bleed.
beforeEach(() => {
  localStorage.clear();
});