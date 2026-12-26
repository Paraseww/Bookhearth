'use client';

import React, { useEffect, useState } from 'react';
import type { Chapter, VoiceInfo } from '@/lib/types';
import { getBookCharacters, getEchoChoices, prepareChapter, type EchoChoices } from '@/lib/api';
import { charactersNote, type BookCharacter } from '@/lib/characters';
import { useEscapeKey } from '@/lib/hooks';

interface VoicesPanelProps {
  isOpen: boolean;
  onClose: () => void;
  voices: VoiceInfo[];
  narratorVoice: string;
  onNarratorChange: (voiceId: string) => void;
  /** Quotes in the characters' own voices (the reader's account setting, on by default). */
  characterVoices: boolean;
  onCharacterVoicesChange: (on: boolean) => void;
  chapter: Chapter | null;
  bookId: string;
  isSynthesizing: boolean;
  /** The AI in use ("Claude", "ChatGPT"). */
  aiName: string;
}

const OVERLAY = { background: 'color-mix(in srgb, var(--ink) 20%, transparent)' };
const FOCUS =
  'outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';
const Switch: React.FC<{
  label: string;
  hint?: string;
  checked: boolean;
  onChange: (on: boolean) => void;
  disabled?: boolean;
}> = ({ label, hint, checked, onChange, disabled = false }) => (
  <div className="flex items-start justify-between gap-4">
    <div>
      <p className="text-sm text-ink">{label}</p>
      {hint && <p className="text-xs text-muted">{hint}</p>}
    </div>
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`shrink-0 rounded border border-ink px-3 py-1 font-serif text-sm disabled:opacity-50 ${FOCUS} ${
        checked ? 'bg-ink text-paper' : 'bg-paper text-ink'
      }`}
    >
      {checked ? 'On' : 'Off'}
    </button>
  </div>
);

export const VoicesPanel: React.FC<VoicesPanelProps> = ({
  isOpen,
  onClose,
  voices,
  narratorVoice,
  onNarratorChange,
  characterVoices,
  onCharacterVoicesChange,
  chapter,
  bookId,
  isSynthesizing,
  aiName,
}) => {
  useEscapeKey(isOpen, onClose);
  const [choices, setChoices] = useState<EchoChoices | null>(null);
  const [characters, setCharacters] = useState<BookCharacter[]>([]);
  const [prepared, setPrepared] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    let live = true;
    getEchoChoices().then((c) => live && setChoices(c)).catch(() => {});
    if (bookId) getBookCharacters(bookId).then((c) => live && setCharacters(c)).catch(() => {});
    return () => {
      live = false;
    };
  }, [isOpen, bookId]);
  useEffect(() => setPrepared(false), [chapter?.id]);

  const handlePrepare = () => {
    if (!chapter) return;
    setPrepared(true);
    prepareChapter(bookId, chapter.id).catch(() => setPrepared(false));
  };

  if (!isOpen) return null;
  const aiAuto = choices?.ai_auto ?? true;
  const note = charactersNote(characters.length, characterVoices, aiAuto, aiName);

  return (
    // A card only as tall as what it holds, just above the listening bar by the button that opens it (user,
    // 2026-12-22: "instead of giving a long panel we can make it short").
    <div className="fixed inset-0 z-50 flex items-end justify-end p-3 pb-28 sm:p-6 sm:pb-32" style={OVERLAY} onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="voices-title"
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-full w-full max-w-sm flex-col rounded-lg border border-hairline bg-paper p-6 font-serif text-ink"
      >
        <div className="mb-4 flex items-start justify-between border-b border-hairline pb-4">
          <div>
            <h3 id="voices-title" className="text-xl font-semibold">
              Voices
            </h3>
            <span className="text-xs text-muted">{chapter ? chapter.title : 'Open a chapter first'}</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close voices"
            className={`rounded px-2 py-1 text-lg leading-none hover:bg-page ${FOCUS}`}
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>

        <div className="min-h-0 shrink space-y-6 overflow-y-auto pr-1">
          {/* Themed buttons instead of a system dropdown: its dropdown's grey highlight can't take the theme's colours. */}
          <div>
            <span id="narrator-voice-label" className="mb-1.5 block text-sm text-ink">
              Narrator voice
            </span>
            <div
              role="radiogroup"
              aria-labelledby="narrator-voice-label"
              className="flex flex-wrap gap-2"
              onKeyDown={(e) => {
                if (!['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp'].includes(e.key) || voices.length === 0) return;
                e.preventDefault();
                const at = voices.findIndex((v) => v.id === narratorVoice);
                const step = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : -1;
                const next = voices[(at + step + voices.length) % voices.length];
                onNarratorChange(next.id);
                (e.currentTarget.querySelector(`[data-voice="${next.id}"]`) as HTMLElement | null)?.focus();
              }}
            >
              {voices.map((v) => {
                const on = v.id === narratorVoice;
                return (
                  <button
                    key={v.id}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    data-voice={v.id}
                    tabIndex={on || (!voices.some((x) => x.id === narratorVoice) && v === voices[0]) ? 0 : -1}
                    disabled={isSynthesizing}
                    onClick={() => onNarratorChange(v.id)}
                    className={`min-w-[5.5rem] rounded border px-4 py-1.5 text-sm disabled:opacity-50 ${FOCUS} ${
                      on ? 'border-ink bg-ink text-paper' : 'border-hairline bg-page text-ink hover:border-ink'
                    }`}
                  >
                    {v.name}
                  </button>
                );
              })}
            </div>
          </div>

          <Switch
            label="Character voices"
            hint="The people in the story speak in their own voices."
            checked={characterVoices}
            onChange={onCharacterVoicesChange}
          />

          {note && <p className="text-xs text-muted">{note}</p>}

          {characterVoices && chapter && choices && !aiAuto && (
            <div className="rounded border border-hairline p-3">
              <button
                type="button"
                onClick={handlePrepare}
                disabled={prepared}
                className={`rounded border border-ink px-3 py-1.5 text-sm text-ink hover:bg-page disabled:opacity-60 ${FOCUS}`}
              >
                {prepared ? `Preparing with ${aiName}…` : `Prepare this chapter with ${aiName}`}
              </button>
              <p className="mt-1.5 text-[11px] text-muted">
                A short summary and the character voices. Your {aiName} plan is used only when you ask.
              </p>
            </div>
          )}
        </div>

        <VoicesArt />
      </div>
    </div>
  );
};

/** Heights of the sound wave's bars: quiet at the ends, loudest in the middle. */
const WAVE = [6, 14, 24, 36, 30, 46, 58, 40, 64, 50, 34, 52, 30, 22, 38, 18, 10, 6];

/** A sound wave and one line under the controls (user picked mockup C, 2026-12-22). Only decoration, so screen
 * readers skip it; hidden when the window is too short to have the room. */
const VoicesArt: React.FC = () => (
  <div data-voices-art aria-hidden="true" className="mt-6 hidden select-none flex-col items-center border-t border-hairline pt-6 [@media(min-height:560px)]:flex">
    <svg viewBox="0 0 250 72" width="210" className="text-line">
      {WAVE.map((h, k) => (
        <rect
          key={k}
          x={12 + k * 13}
          y={36 - h / 2}
          width={5}
          height={h}
          rx={2.5}
          fill="currentColor"
          opacity={Math.min(0.9, 0.35 + 0.06 * Math.min(k, WAVE.length - 1 - k))}
        />
      ))}
    </svg>
    <p className="mt-4 text-center text-sm italic leading-relaxed text-muted">
      &ldquo;Every story sounds better
      <br />
      when someone reads it to you.&rdquo;
    </p>
  </div>
);
