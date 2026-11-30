import type { ReaderTheme } from './theme.ts';

export type { ReaderTheme };
export type ReaderFont = 'serif' | 'sans';
/** The light looks the night switch returns to. */
export type LightTheme = 'cream' | 'sepia';

export interface ReaderDisplaySettings {
  theme: ReaderTheme;
  font: ReaderFont;
  fontSize: number; // 14 to 26
  lineHeight: number; // 1.2 to 2.5
  maxWidth: number; // 480 to 1200
  /** The light look the night switch goes back to (the last one picked). */
  lightTheme: LightTheme;
}

export const SETTINGS_KEY = 'echo_reader_settings_v2';

export const DEFAULT_SETTINGS: ReaderDisplaySettings = {
  theme: 'cream',
  font: 'serif',
  fontSize: 18,
  lineHeight: 1.8,
  maxWidth: 720,
  lightTheme: 'cream',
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
    theme: parseTheme(s.theme, first.theme),
    font: s.font === 'serif' || s.font === 'sans' ? s.font : DEFAULT_SETTINGS.font,
    fontSize: finiteInRange(s.fontSize, 14, 26) ? s.fontSize : DEFAULT_SETTINGS.fontSize,
    lineHeight: finiteInRange(s.lineHeight, 1.2, 2.5) ? s.lineHeight : DEFAULT_SETTINGS.lineHeight,
    maxWidth: finiteInRange(s.maxWidth, 480, 1200) ? s.maxWidth : DEFAULT_SETTINGS.maxWidth,
    lightTheme: s.lightTheme === 'sepia' || (s.lightTheme === undefined && s.theme === 'sepia') ? 'sepia' : 'cream',
  };
}

/** Settings with this theme; picking a light look also makes it the one the night switch returns to. */
export function withTheme(settings: ReaderDisplaySettings, theme: ReaderTheme): ReaderDisplaySettings {
  return theme === 'dark' ? { ...settings, theme } : { ...settings, theme, lightTheme: theme };
}

/** The night switch: Night, or back to the light look the reader came from. */
export function toggleNight(settings: ReaderDisplaySettings): ReaderDisplaySettings {
  return withTheme(settings, settings.theme === 'dark' ? settings.lightTheme : 'dark');
}

/** Switches the whole app's palette. Only touches the document when called. */
export function applyTheme(theme: ReaderTheme): void {
  document.documentElement.dataset.theme = theme;
}
