import React from 'react';
import { PALETTES, THEME_LABELS, type ReaderTheme } from '@/lib/theme';

const THEMES: ReaderTheme[] = ['cream', 'sepia', 'dark'];

/** The three colours of Echo, each shown in itself. */
export const ThemeSwatches: React.FC<{ theme: ReaderTheme; onPick: (theme: ReaderTheme) => void }> = ({ theme, onPick }) => (
  <div className="flex gap-2.5">
    {THEMES.map((t) => {
      const on = theme === t;
      return (
        <button
          key={t}
          type="button"
          data-theme-swatch
          aria-pressed={on}
          onClick={() => onPick(t)}
          style={{
            background: PALETTES[t].page,
            color: PALETTES[t].ink,
            borderColor: PALETTES[t].line,
            boxShadow: on ? '0 0 0 2px var(--paper), 0 0 0 4px var(--accent)' : undefined,
          }}
          className="flex-1 rounded-xl border px-3 py-2.5 text-left outline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
        >
          <span aria-hidden="true" className="font-serif block text-xl leading-tight">
            Aa
          </span>
          <span className="text-xs">{THEME_LABELS[t]}</span>
        </button>
      );
    })}
  </div>
);
