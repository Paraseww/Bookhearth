/**
 * Pictures the backend cut from the page (services/formula_images.py):
 *
 *   <!-- echo:formula <book>_formula_<sha16>.png 11.2 -->      an equation and its printed number (may be absent)
 *   <!-- echo:figure <book>_figure_<sha16>.png table -->       a figure, table, chart or contents page
 *
 * Like contents blocks, each marker is swapped for a one-word token paragraph before the reader's
 * clean-up, then drawn as the picture.
 */
export type FigureKind = 'picture' | 'table' | 'chart' | 'contents';

export interface Formula {
  name: string;
  label: string;
  /** Set for figures; absent for equations. */
  kind?: FigureKind;
}

const MARKER_RE = /<!-- echo:formula (\S+\.png)(?: (\S+))? -->|<!-- echo:figure (\S+\.(?:png|jpg|gif|webp|svg)) (picture|table|chart|contents) -->/g;
const TOKEN_RE = /^@@ECHOFORMULA(\d+)@@$/;

export function formulaToken(index: number): string {
  return `@@ECHOFORMULA${index}@@`;
}

/** Index of the picture a paragraph stands for, or null. */
export function formulaTokenIndex(paragraph: string): number | null {
  const m = TOKEN_RE.exec(paragraph.trim());
  return m ? Number(m[1]) : null;
}

/** Replaces each picture marker with its own paragraph token and returns the pictures in order. */
export function extractFormulas(text: string): { text: string; formulas: Formula[] } {
  const formulas: Formula[] = [];
  const replaced = text.replace(
    MARKER_RE,
    (_whole, name?: string, label?: string, figName?: string, kind?: FigureKind) => {
      formulas.push(figName ? { name: figName, label: '', kind } : { name: name ?? '', label: label ?? '' });
      return `\n\n${formulaToken(formulas.length - 1)}\n\n`;
    },
  );
  return { text: formulas.length ? replaced : text, formulas };
}

const KIND_ALT: Record<FigureKind, string> = {
  picture: 'Figure',
  table: 'Table',
  chart: 'Chart',
  contents: 'Contents page',
};

export function formulaAlt(f: Formula): string {
  if (f.kind) return KIND_ALT[f.kind];
  return f.label ? `Equation ${f.label}` : 'Equation';
}

/**
 * Pictures that are only ink on the page (equations, contents pages, Echo's charts) blend in like text:
 * see-through, with light ink in Night. Figures and tables have their own colours and sit on a white card.
 */
export function blendsLikeText(f: Formula): boolean {
  return !f.kind || f.kind === 'contents' || f.kind === 'chart';
}

/** A pixel counts as drawn above this opacity (0-255); the page around a cut picture is see-through. */
const DRAWN_ALPHA = 32;
/** A pixel this light in every channel is the page's paper (a table cut with its white background), not ink. */
const PAPER = 235;
/** More of the picture drawn than this share: a photo or a filled drawing, not ink on the page. */
const MAX_DRAWN_SHARE = 0.4;
/** A drawn pixel is coloured when its channels differ by more than this; ink is black or grey. */
const COLOUR_SPREAD = 40;
/** Drawn pixels allowed to be coloured before the picture keeps its card. */
const MAX_COLOURED_SHARE = 0.02;

/**
 * True when a cut picture (RGBA pixels) is only dark or grey ink on the see-through or white page: text, rules and light
 * shading, like a table or a chart. Such a picture blends in like text, whatever kind Docling gave it, so a chart
 * Docling called a table on its next page looks the same as its first page. Colour or a filled picture keeps its card.
 */
export function inkOnly(rgba: ArrayLike<number>): boolean {
  let drawn = 0;
  let coloured = 0;
  const total = rgba.length / 4;
  for (let i = 0; i < rgba.length; i += 4) {
    if (rgba[i + 3] <= DRAWN_ALPHA) continue;
    const r = rgba[i], g = rgba[i + 1], b = rgba[i + 2];
    if (r >= PAPER && g >= PAPER && b >= PAPER) continue;
    drawn += 1;
    if (Math.max(r, g, b) - Math.min(r, g, b) > COLOUR_SPREAD) coloured += 1;
  }
  if (drawn === 0 || drawn > total * MAX_DRAWN_SHARE) return false;
  return coloured <= drawn * MAX_COLOURED_SHARE;
}

/** Pictures are cut from PDF pages at this many pixels per point (formula_images.SCALE, 216 dpi). */
export const CUT_SCALE = 3;
/** Echo's text has small letters half as high as its size (fonts.css sees to it). */
const READER_SMALL_LETTERS = 0.5;

/**
 * Width (CSS px) at which a picture cut from a PDF page shows its letters as big as the reader's text:
 * the book's small letters (`bodyXPt`, points) match the reader's (`fontPx` * 0.5). Null when either size is
 * unknown (an EPUB's own picture, a scan): the picture keeps its own size.
 */
export function pictureWidth(naturalPx: number, bodyXPt: number | null | undefined, fontPx: number): number | null {
  if (!bodyXPt || bodyXPt <= 0 || !naturalPx || naturalPx <= 0 || !fontPx) return null;
  return Math.round((naturalPx / CUT_SCALE) * ((fontPx * READER_SMALL_LETTERS) / bodyXPt));
}

/** Room the enlarged view keeps free: the sides, the close bar on top, and the bottom. */
export const ZOOM_SIDE_PX = 24;
export const ZOOM_TOP_PX = 64;
export const ZOOM_BOTTOM_PX = 24;

/**
 * How big a picture shows when the reader enlarges it (user, 2026-12-22: "the enlarged view should be clear to read";
 * before it was only ~1.1x the page size, and a tall picture ran off the screen with no sign of the rest).
 * The picture never goes past its own pixels (cut at 3x print, so still sharp). When the whole picture fits on the
 * screen at a size clearly bigger than on the page (1.25x), it shows whole. Otherwise it fills the width and the rest
 * is scrolled to (`scrolls`). Null when enlarging would not make it clearly bigger (1.15x), so the picture is not
 * offered for enlarging at all.
 */
export function zoomView(
  natural: { w: number; h: number },
  shownW: number,
  viewport: { w: number; h: number },
): { w: number; h: number; scrolls: boolean } | null {
  const { w: nw, h: nh } = natural;
  if (!nw || !nh || !shownW || !viewport.w || !viewport.h) return null;
  const availW = Math.max(1, viewport.w - 2 * ZOOM_SIDE_PX);
  const availH = Math.max(1, viewport.h - ZOOM_TOP_PX - ZOOM_BOTTOM_PX);
  const whole = Math.min(availW / nw, availH / nh, 1);
  if (nw * whole >= shownW * 1.25) return { w: Math.round(nw * whole), h: Math.round(nh * whole), scrolls: false };
  const wide = Math.min(availW / nw, 1);
  if (nw * wide >= shownW * 1.15) {
    const h = Math.round(nh * wide);
    return { w: Math.round(nw * wide), h, scrolls: h > availH };
  }
  // A narrow screen (a phone): the screen is no wider than the page, so show it bigger and scroll both ways.
  if (nw >= shownW * 1.25) {
    const scale = Math.min(1, (shownW * 2) / nw);
    return { w: Math.round(nw * scale), h: Math.round(nh * scale), scrolls: true };
  }
  return null;
}
