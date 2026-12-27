import type { ReaderTheme } from './theme.ts';
import { FIRST_WALLPAPERS, parseWallpapers, type WallpaperPicks } from './wallpapers.ts';

export type { ReaderTheme };
export type ReaderFont = 'serif' | 'sans';

export interface ReaderDisplaySettings {
  theme: ReaderTheme;
  /** Night when Windows is dark, Cream when it is light; `theme` is then what shows now. */
  sameAsWindows: boolean;
  /** Behind the shelf. */
  wallpapers: WallpaperPicks;
  font: ReaderFont;
  fontSize: number; // 14 to 26
  lineHeight: number; // 1.2 to 2.5
  maxWidth: number; // 480 to 1200
}

export const SETTINGS_KEY = 'echo_reader_settings_v2';

export const DEFAULT_SETTINGS: ReaderDisplaySettings = {
  theme: 'cream',
  sameAsWindows: false,
  wallpapers: FIRST_WALLPAPERS,
  font: 'serif',
  fontSize: 18,
  lineHeight: 1.65,
  maxWidth: 720,
};

function finiteInRange(value: unknown, min: number, max: number): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
}

function parseTheme(value: unknown, fallback: ReaderTheme): ReaderTheme {
  if (value === 'cream' || value === 'sepia' || value === 'dark') return value;
  if (value === 'light') return 'cream';
  if (value === undefined) return fallback;
  return DEFAULT_SETTINGS.theme;
}

/**
 * Merges untrusted saved settings over the defaults, keeping only valid values. With no saved theme, a device set to
 * dark mode (`prefersDark`) starts in Night.
 */
export function parseSavedSettings(raw: string | null, prefersDark = false): ReaderDisplaySettings {
  const first: ReaderDisplaySettings = prefersDark ? { ...DEFAULT_SETTINGS, theme: 'dark' } : DEFAULT_SETTINGS;
  if (!raw) return first;
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return first;
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return first;
  const s = parsed as Record<string, unknown>;
  return {
    theme: s.sameAsWindows === true ? first.theme : parseTheme(s.theme, first.theme),
    sameAsWindows: s.sameAsWindows === true,
    wallpapers: parseWallpapers(s.wallpapers),
    font: s.font === 'serif' || s.font === 'sans' ? s.font : DEFAULT_SETTINGS.font,
    fontSize: finiteInRange(s.fontSize, 14, 26) ? s.fontSize : DEFAULT_SETTINGS.fontSize,
    // 1.8 was "Normal" until 2026-12-21; Normal is now the tighter printed-page spacing.
    lineHeight: s.lineHeight === 1.8 ? 1.65 : finiteInRange(s.lineHeight, 1.2, 2.5) ? s.lineHeight : DEFAULT_SETTINGS.lineHeight,
    maxWidth: finiteInRange(s.maxWidth, 480, 1200) ? s.maxWidth : DEFAULT_SETTINGS.maxWidth,
  };
}

/** Switches the whole app's palette. Only touches the document when called. */
export function applyTheme(theme: ReaderTheme): void {
  document.documentElement.dataset.theme = theme;
}
