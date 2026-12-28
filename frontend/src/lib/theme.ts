export type ReaderTheme = 'cream' | 'sepia' | 'dark';

export interface Palette {
  page: string;
  paper: string;
  ink: string;
  muted: string;
  line: string;
  hairline: string;
  accent: string;
  /** Green of the dotted "Fixed" mark. */
  fixed: string;
}

/** The three palettes. Keep in step with the [data-theme] blocks in globals.css. */
export const PALETTES: Record<ReaderTheme, Palette> = {
  cream: {
    page: '#F4ECDA',
    paper: '#FBF6EA',
    ink: '#3A2E24',
    muted: '#6B5A47',
    line: '#8A7458',
    hairline: '#D9C9AA',
    accent: '#B07A2E',
    fixed: '#4F7A4A',
  },
  sepia: {
    page: '#E9DCC0',
    paper: '#F1E6CC',
    ink: '#3B2F1E',
    muted: '#66543B',
    line: '#7F6844',
    hairline: '#CDBB93',
    accent: '#8F5F1C',
    fixed: '#4A7345',
  },
  dark: {
    page: '#121316',
    paper: '#1B1D22',
    ink: '#DDD7CE',
    muted: '#A39D93',
    line: '#7F786D',
    hairline: '#2E3239',
    accent: '#D9A04A',
    fixed: '#7FB07A',
  },
};

/** The tour's one-colour pages. Keep in step with tour.css. */
export const TOUR_PAGES: Record<ReaderTheme, string> = { cream: '#FAF5EA', sepia: '#F0E4CB', dark: '#1C1D21' };

export const THEME_LABELS: Record<ReaderTheme, string> = {
  cream: 'Cream',
  sepia: 'Sepia',
  dark: 'Night',
};

function channel(v: number): number {
  const s = v / 255;
  return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
}

function luminance(hex: string): number {
  const h = hex.replace('#', '');
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

/** WCAG contrast ratio between two #RRGGBB colours (1 to 21). */
export function contrastRatio(a: string, b: string): number {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}
