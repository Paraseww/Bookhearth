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
