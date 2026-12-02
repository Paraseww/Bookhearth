/**
 * Equations the backend cut from the page as pictures (services/formula_images.py):
 *
 *   <!-- echo:formula <book>_formula_<sha16>.png 11.2 -->
 *
 * The last part is the printed equation number (may be absent). Like contents blocks, each marker is
 * swapped for a one-word token paragraph before the reader's clean-up, then drawn as the picture.
 */
export interface Formula {
  name: string;
  label: string;
}

const MARKER_RE = /<!-- echo:formula (\S+\.png)(?: (\S+))? -->/g;
const TOKEN_RE = /^@@ECHOFORMULA(\d+)@@$/;

export function formulaToken(index: number): string {
  return `@@ECHOFORMULA${index}@@`;
}

/** Index of the equation a paragraph stands for, or null. */
export function formulaTokenIndex(paragraph: string): number | null {
  const m = TOKEN_RE.exec(paragraph.trim());
  return m ? Number(m[1]) : null;
}

/** Replaces each equation marker with its own paragraph token and returns the equations in order. */
export function extractFormulas(text: string): { text: string; formulas: Formula[] } {
  const formulas: Formula[] = [];
  const replaced = text.replace(MARKER_RE, (_whole, name: string, label?: string) => {
    formulas.push({ name, label: label ?? '' });
    return `\n\n${formulaToken(formulas.length - 1)}\n\n`;
  });
  return { text: formulas.length ? replaced : text, formulas };
}

export function formulaAlt(f: Formula): string {
  return f.label ? `Equation ${f.label}` : 'Equation';
}
