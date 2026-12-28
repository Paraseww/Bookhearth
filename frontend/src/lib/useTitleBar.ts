'use client';

import { useEffect } from 'react';
import { PALETTES, TOUR_PAGES, type ReaderTheme } from './theme';

/** The window's title bar takes the colour of the page below it (backend/window_bar.py; user, 2026-12-28). */
export function useTitleBar(theme: ReaderTheme, onTour: boolean): void {
  useEffect(() => {
    // Before the saved settings are read, `theme` is only the default: wait for the one that is on the page.
    if (document.documentElement.dataset.theme !== theme) return;
    const colour = (onTour ? TOUR_PAGES[theme] : PALETTES[theme].page).slice(1);
    // Without Echo's window (development in a browser) there is no bar to colour.
    fetch(`/echo-window/bar?colour=${colour}`, { method: 'POST' }).catch(() => {});
  }, [theme, onTour]);
}
