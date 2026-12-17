'use client';

import React, { useState, useEffect } from 'react';
import { Chapter, VoiceInfo, CastAssignmentResponse } from '@/lib/types';
import { getCastAssignment, getEchoChoices, prepareChapter, type EchoChoices } from '@/lib/api';
import { useEscapeKey } from '@/lib/hooks';

interface VoicesPanelProps {
  isOpen: boolean;
  onClose: () => void;
  voices: VoiceInfo[];
  narratorVoice: string;
  onNarratorChange: (voiceId: string) => void;
  mode: 'narrator' | 'cinematic';
  onModeChange: (mode: 'narrator' | 'cinematic') => void;
  chapter: Chapter | null;
  bookId: string;
  onPlayCinematicWithOverrides: (
    chapter: Chapter,
    voiceAssignments: Record<string, string>
  ) => void;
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
  mode,
  onModeChange,
  chapter,
  bookId,
  onPlayCinematicWithOverrides,
  isSynthesizing,
}) => {
  const [loading, setLoading] = useState(false);
  const [choices, setChoices] = useState<EchoChoices | null>(null);
  const [prepared, setPrepared] = useState(false);
  useEffect(() => {
    if (!isOpen) return;
    let live = true;
    getEchoChoices().then((c) => live && setChoices(c)).catch(() => {});
    return () => {
      live = false;
    };
  }, [isOpen]);
  useEffect(() => setPrepared(false), [chapter?.id]);
  const handlePrepare = () => {
    if (!chapter) return;
    setPrepared(true);
    prepareChapter(bookId, chapter.id).catch(() => setPrepared(false));
  };
  const [castData, setCastData] = useState<CastAssignmentResponse | null>(null);
  const [customAssignments, setCustomAssignments] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  useEscapeKey(isOpen, onClose);

  const characterVoices = mode === 'cinematic';
  const chapterId = chapter?.id;
  useEffect(() => {
    if (!isOpen || !characterVoices || !chapterId || !bookId) return;

    let cancelled = false;
    setLoading(true);
    setError(null);
    setCastData(null);
    getCastAssignment(bookId, chapterId, narratorVoice)
      .then((data) => {
        if (cancelled) return;
        setCastData(data);
        const initialMap: Record<string, string> = {};
        for (const c of data.characters || []) {
          if (c.character_name && c.voice_id) {
            initialMap[c.character_name] = c.voice_id;
          }
        }
        setCustomAssignments(initialMap);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        console.error('Failed to load cast assignment:', err);
        setError(err instanceof Error && err.message ? err.message : 'Failed to load cast assignment');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [isOpen, characterVoices, bookId, chapterId, narratorVoice]);

  if (!isOpen) return null;

  const voiceOptions =
    castData?.available_voices && castData.available_voices.length > 0
      ? castData.available_voices
      : voices;
  const charactersList = castData?.characters || [];

  return (
    <div onClick={onClose} style={OVERLAY} className="fixed inset-0 z-50 flex items-stretch justify-end">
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
          <div className="space-y-5">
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
              hint="Men and women in the story get their own voices."
              checked={characterVoices}
              onChange={(on) => onModeChange(on ? 'cinematic' : 'narrator')}
            />

            {chapter && choices && !choices.ai_auto && (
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

          {characterVoices && (
            <div className="border-t border-hairline pt-5">
              {loading ? (
                <p role="status" className="py-8 text-center text-sm text-muted">
                  Finding who speaks in this chapter…
                </p>
              ) : error ? (
                <div role="alert" className="py-8 text-center">
                  <p className="text-sm text-ink">Could not find the characters in this chapter.</p>
                  <p className="mx-auto mt-1 max-w-sm text-xs text-muted">{error}</p>
                </div>
              ) : charactersList.length === 0 ? (
                <div className="py-8 text-center">
                  <p className="text-sm text-ink">No characters speak in this chapter.</p>
                  <p className="mx-auto mt-1 max-w-sm text-xs text-muted">
                    It will be read with the narrator voice.
                  </p>
                </div>
              ) : (
                <>
                  <div className="mb-3 flex items-baseline justify-between gap-2">
                    <h4 className="text-sm font-semibold">
                      Characters ({charactersList.length})
                    </h4>
                    <span className="text-xs text-muted">Change any voice below.</span>
                  </div>

                  <div className="space-y-3">
                    {charactersList.map((member) => {
                      const charName = member.character_name;
                      const assignedVoice = customAssignments[charName] || member.voice_id;
                      const selectId = `voice-select-${charName.replace(/[^a-zA-Z0-9_-]/g, '_')}`;
                      return (
                        <div key={charName} className="rounded border border-hairline p-3">
                          <div className="mb-1 flex items-baseline justify-between gap-2">
                            <span className="truncate text-sm font-semibold">{charName}</span>
                            <span className="shrink-0 text-xs text-muted">
                              {member.gender || 'unknown'}
                              {typeof member.line_count === 'number' &&
                                ` · ${member.line_count} ${member.line_count === 1 ? 'line' : 'lines'}`}
                            </span>
                          </div>
                          {member.sample_line && (
                            <p className="mb-2 line-clamp-2 text-xs italic text-muted">
                              &ldquo;{member.sample_line}&rdquo;
                            </p>
                          )}
                          <label htmlFor={selectId} className="sr-only">
                            Voice for {charName}
                          </label>
                          <select
                            id={selectId}
                            value={assignedVoice}
                            onChange={(e) =>
                              setCustomAssignments((prev) => ({ ...prev, [charName]: e.target.value }))
                            }
                            className={SELECT}
                          >
                            {!voiceOptions.some((v) => v.id === assignedVoice) && assignedVoice && (
                              <option value={assignedVoice}>{member.voice_name || assignedVoice}</option>
                            )}
                            {voiceOptions.map((v) => (
                              <option key={v.id} value={v.id}>
                                {v.name} ({v.style ? `${v.style}, ` : ''}{v.locale})
                              </option>
                            ))}
                          </select>
                        </div>
                      );
                    })}
                  </div>

                  {castData && castData.segments?.length > 0 && (
                    <div className="mt-6">
                      <h4 className="mb-2 text-sm font-semibold">
                        Who says what ({castData.segments.length})
                      </h4>
                      <div className="max-h-60 space-y-2 overflow-y-auto pr-1">
                        {castData.segments.map((seg, idx) => (
                          <div key={idx} className="rounded border border-hairline p-2 text-xs">
                            <span className="font-semibold">{seg.speaker}</span>
                            <p className="mt-0.5 leading-relaxed text-muted">{seg.text}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <button
                    type="button"
                    onClick={() => chapter && onPlayCinematicWithOverrides(chapter, customAssignments)}
                    disabled={isSynthesizing || loading || !chapter}
                    className={`mt-6 w-full rounded border border-ink px-4 py-2 text-sm text-ink hover:bg-page disabled:opacity-50 ${FOCUS}`}
                  >
                    {isSynthesizing ? 'Preparing audio…' : 'Listen with these voices'}
                  </button>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
