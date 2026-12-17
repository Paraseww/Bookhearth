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
}

const OVERLAY = { background: 'color-mix(in srgb, var(--ink) 20%, transparent)' };
const FOCUS =
  'outline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';
const SELECT = `w-full rounded border border-hairline bg-page px-2 py-1.5 font-serif text-sm text-ink ${FOCUS}`;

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
  const note = charactersNote(characters.length, characterVoices, aiAuto);

  return (
    <div className="fixed inset-0 z-50 flex justify-end" style={OVERLAY} onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="voices-title"
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-sm flex-col border-l border-hairline bg-paper p-6 font-serif text-ink sm:max-w-md"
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

        <div className="flex-1 space-y-6 overflow-y-auto pr-1">
          <label className="block">
            <span className="mb-1 block text-sm text-ink">Narrator voice</span>
            <select
              value={narratorVoice}
              onChange={(e) => onNarratorChange(e.target.value)}
              disabled={isSynthesizing || voices.length === 0}
              className={`${SELECT} disabled:opacity-50`}
            >
              {voices.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          </label>

          <Switch
            label="Character voices"
            hint="The people in the story speak in their own voices."
            checked={characterVoices}
            onChange={onCharacterVoicesChange}
          />

          {characterVoices && characters.length > 0 && (
            <ul className="space-y-1 border-t border-hairline pt-4" aria-label="Characters">
              {characters.map((c) => (
                <li key={c.name} className="flex items-baseline justify-between gap-3 text-sm">
                  <span className="truncate text-ink">{c.name}</span>
                  <span className="shrink-0 text-xs italic text-muted">{c.voice_name}</span>
                </li>
              ))}
            </ul>
          )}
          {note && <p className="text-xs text-muted">{note}</p>}

          {characterVoices && chapter && choices && !aiAuto && (
            <div className="rounded border border-hairline p-3">
              <button
                type="button"
                onClick={handlePrepare}
                disabled={prepared}
                className={`rounded border border-ink px-3 py-1.5 text-sm text-ink hover:bg-page disabled:opacity-60 ${FOCUS}`}
              >
                {prepared ? 'Preparing with Claude…' : 'Prepare this chapter with Claude'}
              </button>
              <p className="mt-1.5 text-[11px] text-muted">
                A short summary and the character voices. Your Claude account is used only when you ask.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
