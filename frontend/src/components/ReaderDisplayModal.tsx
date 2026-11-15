'use client';

import React from 'react';
import { X, Moon, Sun, BookOpen } from 'lucide-react';
import { useEscapeKey } from '@/lib/hooks';

export type ReaderTheme = 'dark' | 'light' | 'sepia';
export type ReaderFont = 'serif' | 'sans';

export interface ReaderDisplaySettings {
  theme: ReaderTheme;
  font: ReaderFont;
  fontSize: number; // 14 to 26
  lineHeight: number; // 1.5, 1.8, 2.1
  maxWidth: number; // 640, 740, 860
}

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

  const isDark = settings.theme === 'dark';
  const isSepia = settings.theme === 'sepia';

  const modalBg = isDark
    ? 'bg-[#1A1D23] border-[#292E38] text-[#DDD7CE]'
    : isSepia
    ? 'bg-[#EFE7D2] border-[#DBCFAD] text-[#3D3222]'
    : 'bg-[#F5EFE4] border-[#E2D8C6] text-[#2C2621]';

  const buttonActive = isDark
    ? 'bg-[#2B313D] border-[#444D5E] text-white shadow-sm'
    : isSepia
    ? 'bg-[#DFCFA9] border-[#BFA779] text-[#2A2114] shadow-sm'
    : 'bg-[#E3D6C1] border-[#C7B597] text-[#1E1914] shadow-sm';

  const buttonInactive = isDark
    ? 'bg-[#15171B] border-[#242932] text-slate-400 hover:text-slate-200'
    : isSepia
    ? 'bg-[#E6DBBE] border-[#D4C39B] text-[#695844] hover:text-[#3D3222]'
    : 'bg-[#EDE4D3] border-[#DCD0BB] text-[#6E6459] hover:text-[#2C2621]';

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-start justify-end p-4 pt-16 sm:p-6 sm:pt-20 bg-black/40 backdrop-blur-[2px] animate-in fade-in duration-150"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="display-modal-title"
        onClick={(e) => e.stopPropagation()}
        className={`w-full max-w-sm rounded-3xl border p-5 sm:p-6 shadow-2xl transition-all ${modalBg}`}
      >
        <div className="flex items-center justify-between pb-3.5 border-b border-black/10 dark:border-white/10 mb-4">
          <div className="flex items-center gap-2">
            <span id="display-modal-title" className="text-sm font-bold tracking-tight">Display Settings</span>
            <span className="text-[10px] uppercase font-bold tracking-widest px-2 py-0.5 rounded-full bg-black/5 dark:bg-white/10 opacity-70">
              Aa
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close display settings"
            className="p-1.5 rounded-xl hover:bg-black/5 dark:hover:bg-white/10 transition"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* 1. Vision Themes */}
        <div className="mb-5">
          <label className="text-[11px] font-bold uppercase tracking-wider block mb-2 opacity-70">
            Vision Mode
          </label>
          <div className="grid grid-cols-3 gap-2">
            {/* Dark Mode */}
            <button
              type="button"
              aria-pressed={settings.theme === 'dark'}
              onClick={() => onChange({ ...settings, theme: 'dark' })}
              className={`p-3 rounded-2xl border text-center transition flex flex-col items-center gap-1.5 ${
                settings.theme === 'dark' ? 'ring-2 ring-amber-500/80 border-transparent' : ''
              } bg-[#121316] text-[#DDD7CE] border-[#2E333D]`}
            >
              <Moon className="w-4 h-4 text-amber-400" />
              <span className="text-xs font-semibold">Noir</span>
            </button>

            {/* Paper Light */}
            <button
              type="button"
              aria-pressed={settings.theme === 'light'}
              onClick={() => onChange({ ...settings, theme: 'light' })}
              className={`p-3 rounded-2xl border text-center transition flex flex-col items-center gap-1.5 ${
                settings.theme === 'light' ? 'ring-2 ring-amber-700/80 border-transparent' : ''
              } bg-[#FBF8F1] text-[#2C2621] border-[#DFD5C4]`}
            >
              <Sun className="w-4 h-4 text-amber-700" />
              <span className="text-xs font-semibold">Warm Paper</span>
            </button>

            {/* Sepia */}
            <button
              type="button"
              aria-pressed={settings.theme === 'sepia'}
              onClick={() => onChange({ ...settings, theme: 'sepia' })}
              className={`p-3 rounded-2xl border text-center transition flex flex-col items-center gap-1.5 ${
                settings.theme === 'sepia' ? 'ring-2 ring-amber-800/80 border-transparent' : ''
              } bg-[#F4ECD8] text-[#3D3222] border-[#DBCFAD]`}
            >
              <BookOpen className="w-4 h-4 text-[#8C6B3E]" />
              <span className="text-xs font-semibold">Sepia</span>
            </button>
          </div>
        </div>

        {/* 2. Typeface */}
        <div className="mb-5">
          <label className="text-[11px] font-bold uppercase tracking-wider block mb-2 opacity-70">
            Typeface
          </label>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              aria-pressed={settings.font === 'serif'}
              onClick={() => onChange({ ...settings, font: 'serif' })}
              className={`p-2.5 rounded-xl border text-xs font-bookerly font-semibold transition ${
                settings.font === 'serif' ? buttonActive : buttonInactive
              }`}
            >
              Bookerly Serif
            </button>
            <button
              type="button"
              aria-pressed={settings.font === 'sans'}
              onClick={() => onChange({ ...settings, font: 'sans' })}
              className={`p-2.5 rounded-xl border text-xs font-reader-sans font-semibold transition ${
                settings.font === 'sans' ? buttonActive : buttonInactive
              }`}
            >
              Clean Sans
            </button>
          </div>
        </div>

        {/* 3. Font Size */}
        <div className="mb-5">
          <div className="flex items-center justify-between mb-2">
            <label className="text-[11px] font-bold uppercase tracking-wider opacity-70">
              Font Size
            </label>
            <span className="text-xs font-mono font-medium">{settings.fontSize}px</span>
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={() =>
                onChange({ ...settings, fontSize: Math.max(14, settings.fontSize - 1) })
              }
              type="button"
              aria-label="Decrease font size"
              className={`w-10 h-10 rounded-xl border flex items-center justify-center font-bold text-sm ${buttonInactive}`}
            >
              A-
            </button>

            <input
              type="range"
              min={14}
              max={26}
              step={1}
              value={settings.fontSize}
              aria-label="Font size"
              aria-valuetext={`${settings.fontSize} pixels`}
              onChange={(e) =>
                onChange({ ...settings, fontSize: parseInt(e.target.value, 10) })
              }
              className="flex-1 accent-amber-600 cursor-pointer"
            />

            <button
              onClick={() =>
                onChange({ ...settings, fontSize: Math.min(26, settings.fontSize + 1) })
              }
              type="button"
              aria-label="Increase font size"
              className={`w-10 h-10 rounded-xl border flex items-center justify-center font-bold text-base ${buttonInactive}`}
            >
              A+
            </button>
          </div>
        </div>

        {/* 4. Line Spacing */}
        <div>
          <label className="text-[11px] font-bold uppercase tracking-wider block mb-2 opacity-70">
            Line Spacing
          </label>
          <div className="grid grid-cols-3 gap-2 text-xs font-semibold">
            <button
              type="button"
              aria-pressed={settings.lineHeight === 1.5}
              onClick={() => onChange({ ...settings, lineHeight: 1.5 })}
              className={`p-2 rounded-xl border text-center transition ${
                settings.lineHeight === 1.5 ? buttonActive : buttonInactive
              }`}
            >
              Compact
            </button>
            <button
              type="button"
              aria-pressed={settings.lineHeight === 1.8}
              onClick={() => onChange({ ...settings, lineHeight: 1.8 })}
              className={`p-2 rounded-xl border text-center transition ${
                settings.lineHeight === 1.8 ? buttonActive : buttonInactive
              }`}
            >
              Normal
            </button>
            <button
              type="button"
              aria-pressed={settings.lineHeight === 2.1}
              onClick={() => onChange({ ...settings, lineHeight: 2.1 })}
              className={`p-2 rounded-xl border text-center transition ${
                settings.lineHeight === 2.1 ? buttonActive : buttonInactive
              }`}
            >
              Relaxed
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

