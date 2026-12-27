'use client';

import { useSyncExternalStore } from 'react';

const watch = (changed: () => void) => {
  window.addEventListener('online', changed);
  window.addEventListener('offline', changed);
  return () => {
    window.removeEventListener('online', changed);
    window.removeEventListener('offline', changed);
  };
};

/** False only when the computer itself says it has no network at all. */
export const useOnline = () => useSyncExternalStore(watch, () => navigator.onLine, () => true);
