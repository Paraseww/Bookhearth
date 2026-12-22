'use client';

import React from 'react';
import { useEscapeKey } from '@/lib/hooks';

import type { ReaderDisplaySettings } from '@/lib/settings';
import { PALETTES, THEME_LABELS, type ReaderTheme } from '@/lib/theme';

// Kept so components that still import the types from here keep compiling.
export type { ReaderDisplaySettings, ReaderFont } from '@/lib/settings';
export type { ReaderTheme } from '@/lib/theme';

const THEMES: ReaderTheme[] = ['cream', 'sepia', 'dark'];
const LINE_HEIGHTS: [number, string][] = [
  [1.5, 'Compact'],
  [1.65, 'Normal'],
  [2.1, 'Relaxed'],
];

interface ReaderDisplayModalProps {
  isOpen: boolean;
  onClose: () => void;
  settings: ReaderDisplaySettings;
  onChange: (updated: ReaderDisplaySettings) => void;
}

export const ReaderDisplayModal: React.FC<ReaderDisplayModalProps> = ({
  isOpen,
  onClose,
  settings,
  onChange,
}) => {
  useEscapeKey(isOpen, onClose);

  if (!isOpen) return null;

  const label = 'mb-2.5 mt-5 block text-[10px] uppercase tracking-[0.18em] text-muted';
  // A soft pill switch: the chosen part sits raised on the paper colour.
  const pill = (on: boolean) =>
    `flex-1 rounded-full py-2 text-center text-sm transition-colors outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] ${
      on ? 'bg-paper text-ink shadow-[0_0_0_1px_var(--hairline)]' : 'text-muted hover:text-ink'
    }`;
  const setSize = (n: number) => onChange({ ...settings, fontSize: Math.min(26, Math.max(14, n)) });

  return (
    <div
      onClick={onClose}
      style={{ background: 'color-mix(in srgb, var(--ink) 20%, transparent)' }}
      className="fixed inset-0 z-50 flex items-start justify-end p-4 pt-16 sm:p-6 sm:pt-20"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="display-modal-title"
        onClick={(e) => e.stopPropagation()}
        className="max-h-full w-full max-w-sm overflow-y-auto rounded-2xl border border-hairline bg-paper p-5 font-serif text-ink sm:p-6"
      >
        <div className="flex items-center justify-between">
          <span id="display-modal-title" className="text-lg font-semibold">
            Text and colours
          </span>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-full px-2 py-1 text-lg leading-none text-muted hover:bg-page hover:text-ink"
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>

        <span className={label}>Colours</span>
        <div className="flex gap-2.5">
          {THEMES.map((t) => {
            const on = settings.theme === t;
            return (
              <button
                key={t}
                type="button"
                data-theme-swatch
                aria-pressed={on}
                onClick={() => onChange({ ...settings, theme: t })}
                style={{
                  background: PALETTES[t].page,
                  color: PALETTES[t].ink,
                  borderColor: PALETTES[t].line,
                  boxShadow: on ? '0 0 0 2px var(--paper), 0 0 0 4px var(--accent)' : undefined,
                }}
                className="flex-1 rounded-xl border px-3 py-2.5 text-left outline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
              >
                <span aria-hidden="true" className="block text-xl leading-tight">
                  Aa
                </span>
                <span className="text-xs">{THEME_LABELS[t]}</span>
              </button>
            );
          })}
        </div>

        <span className={label}>Typeface</span>
        <div className="flex rounded-full bg-page p-1">
          <button type="button" aria-pressed={settings.font === 'serif'} onClick={() => onChange({ ...settings, font: 'serif' })} className={`${pill(settings.font === 'serif')} font-serif`}>
            Serif
          </button>
          <button type="button" aria-pressed={settings.font === 'sans'} onClick={() => onChange({ ...settings, font: 'sans' })} className={`${pill(settings.font === 'sans')} font-reader-sans`}>
            Sans
          </button>
        </div>

        <span className={label}>
          Text size · <span className="tabular-nums">{settings.fontSize}</span>
        </span>
        <div className="flex items-center gap-3">
          <button type="button" aria-label="Smaller text" onClick={() => setSize(settings.fontSize - 1)} className="rounded-full px-1.5 text-xs text-muted hover:text-ink">
            A
          </button>
          <input
            type="range"
            min={14}
            max={26}
            step={1}
            value={settings.fontSize}
            aria-label="Text size"
            aria-valuetext={`${settings.fontSize} pixels`}
            onChange={(e) => setSize(parseInt(e.target.value, 10))}
            className="h-1 flex-1 cursor-pointer accent-[var(--accent)]"
          />
          <button type="button" aria-label="Larger text" onClick={() => setSize(settings.fontSize + 1)} className="rounded-full px-1.5 text-xl leading-none text-muted hover:text-ink">
            A
          </button>
        </div>

        <span className={label}>Line spacing</span>
        <div className="flex rounded-full bg-page p-1">
          {LINE_HEIGHTS.map(([value, name], i) => (
            <button
              key={name}
              type="button"
              aria-pressed={settings.lineHeight === value}
              aria-label={`Line spacing: ${name}`}
              title={name}
              onClick={() => onChange({ ...settings, lineHeight: value })}
              className={`${pill(settings.lineHeight === value)} flex justify-center`}
            >
              <SpacingIcon gap={[4, 5.5, 7.5][i]} />
            </button>
          ))}
        </div>

        {/* A sample that changes as the reader adjusts, so they see the page without closing the panel. */}
        <p
          data-text-sample
          aria-hidden="true"
          style={{ fontSize: settings.fontSize, lineHeight: settings.lineHeight }}
          className={`mt-5 rounded-xl border border-hairline bg-page px-4 py-3.5 text-ink ${settings.font === 'sans' ? 'font-reader-sans' : 'font-serif'}`}
        >
          It was the best of times, it was the worst of times, it was the age of wisdom…
        </p>
      </div>
    </div>
  );
};

/** Three lines drawn closer or further apart, for the line-spacing choices. */
const SpacingIcon: React.FC<{ gap: number }> = ({ gap }) => (
  <svg aria-hidden="true" width="22" height="18" viewBox="0 0 22 18" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round">
    {[0, 1, 2].map((i) => (
      <path key={i} d={`M2 ${9 + (i - 1) * gap}h18`} />
    ))}
  </svg>
);
