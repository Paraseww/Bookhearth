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

  const choice = (on: boolean) =>
    `rounded border px-2.5 py-2 text-sm text-ink transition-colors ${
      on ? 'border-ink bg-page font-semibold' : 'border-hairline bg-paper hover:bg-page'
    }`;
  const label = 'mb-2 block text-[11px] uppercase tracking-[0.18em] text-muted';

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
        className="w-full max-w-sm rounded border border-hairline bg-paper p-5 font-serif text-ink sm:p-6"
      >
        <div className="mb-4 flex items-center justify-between border-b border-hairline pb-3">
          <span id="display-modal-title" className="text-lg font-semibold">
            Text and colours
          </span>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded px-2 py-1 text-lg leading-none hover:bg-page"
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>

        <div className="mb-5">
          <span className={label}>Colours</span>
          <div className="grid grid-cols-3 gap-2">
            {THEMES.map((t) => (
              <button
                key={t}
                type="button"
                aria-pressed={settings.theme === t}
                onClick={() => onChange({ ...settings, theme: t })}
                style={{
                  background: PALETTES[t].page,
                  color: PALETTES[t].ink,
                  borderColor: settings.theme === t ? PALETTES[t].ink : PALETTES[t].line,
                  borderWidth: settings.theme === t ? 2 : 1,
                }}
                className="rounded border px-2 py-3 text-center text-sm"
              >
                {THEME_LABELS[t]}
              </button>
            ))}
          </div>
        </div>

        <div className="mb-5">
          <span className={label}>Typeface</span>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              aria-pressed={settings.font === 'serif'}
              onClick={() => onChange({ ...settings, font: 'serif' })}
              className={`${choice(settings.font === 'serif')} font-serif`}
            >
              Serif
            </button>
            <button
              type="button"
              aria-pressed={settings.font === 'sans'}
              onClick={() => onChange({ ...settings, font: 'sans' })}
              className={`${choice(settings.font === 'sans')} font-reader-sans`}
            >
              Sans
            </button>
          </div>
        </div>

        <div className="mb-5">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[11px] uppercase tracking-[0.18em] text-muted">Text size</span>
            <span className="text-xs tabular-nums text-muted">{settings.fontSize}px</span>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              aria-label="Smaller text"
              onClick={() => onChange({ ...settings, fontSize: Math.max(14, settings.fontSize - 1) })}
              className={`h-10 w-10 text-sm ${choice(false)}`}
            >
              A-
            </button>
            <input
              type="range"
              min={14}
              max={26}
              step={1}
              value={settings.fontSize}
              aria-label="Text size"
              aria-valuetext={`${settings.fontSize} pixels`}
              onChange={(e) => onChange({ ...settings, fontSize: parseInt(e.target.value, 10) })}
              className="flex-1 cursor-pointer accent-[var(--accent)]"
            />
            <button
              type="button"
              aria-label="Larger text"
              onClick={() => onChange({ ...settings, fontSize: Math.min(26, settings.fontSize + 1) })}
              className={`h-10 w-10 text-base ${choice(false)}`}
            >
              A+
            </button>
          </div>
        </div>

        <div>
          <span className={label}>Line spacing</span>
          <div className="grid grid-cols-3 gap-2">
            {LINE_HEIGHTS.map(([value, name]) => (
              <button
                key={name}
                type="button"
                aria-pressed={settings.lineHeight === value}
                onClick={() => onChange({ ...settings, lineHeight: value })}
                className={choice(settings.lineHeight === value)}
              >
                {name}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
