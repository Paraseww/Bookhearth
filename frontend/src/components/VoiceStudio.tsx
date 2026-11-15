'use client';

import React, { useState, useEffect } from 'react';
import {
  Theater,
  Play,
  Loader2,
  X,
  AlertCircle,
} from 'lucide-react';
import { Chapter, VoiceInfo, CastAssignmentResponse } from '@/lib/types';
import { getCastAssignment } from '@/lib/api';
import { useEscapeKey } from '@/lib/hooks';

interface VoiceStudioProps {
  isOpen: boolean;
  onClose: () => void;
  chapter: Chapter | null;
  bookId: string;
  voices: VoiceInfo[];
  /** The narrator voice selected in the player; sent to the casting endpoint. */
  narratorVoice: string;
  onPlayCinematicWithOverrides: (
    chapter: Chapter,
    voiceAssignments: Record<string, string>
  ) => void;
  isSynthesizing: boolean;
}

export const VoiceStudio: React.FC<VoiceStudioProps> = ({
  isOpen,
  onClose,
  chapter,
  bookId,
  voices,
  narratorVoice,
  onPlayCinematicWithOverrides,
  isSynthesizing,
}) => {
  const [loading, setLoading] = useState(false);
  const [castData, setCastData] = useState<CastAssignmentResponse | null>(null);
  const [customAssignments, setCustomAssignments] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  useEscapeKey(isOpen, onClose);

  const chapterId = chapter?.id;
  useEffect(() => {
    if (!isOpen || !chapterId || !bookId) return;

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
  }, [isOpen, bookId, chapterId, narratorVoice]);

  const handleVoiceChange = (characterName: string, newVoice: string) => {
    setCustomAssignments((prev) => ({
      ...prev,
      [characterName]: newVoice,
    }));
  };

  const handleSynthesize = () => {
    if (!chapter) return;
    onPlayCinematicWithOverrides(chapter, customAssignments);
  };

  if (!isOpen) return null;

  const voiceOptions =
    castData?.available_voices && castData.available_voices.length > 0
      ? castData.available_voices
      : voices;
  const charactersList = castData?.characters || [];

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-in fade-in duration-200"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="voice-studio-title"
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-4xl max-h-[90vh] bg-gradient-to-b from-[#131722] to-[#0B0F17] border border-pink-500/30 rounded-3xl p-6 sm:p-8 shadow-2xl flex flex-col overflow-hidden"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-800 pb-4 mb-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-gradient-to-tr from-pink-600 to-purple-600 flex items-center justify-center text-white shadow-lg shadow-pink-600/30">
              <Theater className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 id="voice-studio-title" className="text-lg font-bold text-white">Echo Voice Studio</h3>
                <span className="text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded-full bg-pink-500/10 text-pink-400 border border-pink-500/20">
                  Full-Cast Casting Director
                </span>
              </div>
              <p className="text-xs text-slate-400">
                {chapter ? `Casting dialogue for: ${chapter.title}` : 'Select a chapter to cast'}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleSynthesize}
              disabled={isSynthesizing || loading || !charactersList.length}
              className="px-4 py-2 rounded-xl bg-gradient-to-r from-pink-600 to-purple-600 hover:from-pink-500 hover:to-purple-500 text-white text-xs font-bold shadow-lg shadow-pink-600/30 flex items-center gap-1.5 transition disabled:opacity-50"
            >
              {isSynthesizing ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Play className="w-4 h-4 fill-white" />
              )}
              <span>{isSynthesizing ? 'Synthesizing...' : '🎬 Synthesize Full Cast'}</span>
            </button>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close voice studio"
              className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 transition"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Content Body */}
        <div className="flex-1 overflow-y-auto pr-1 space-y-6">
          {loading ? (
            <div className="py-20 flex flex-col items-center justify-center text-slate-400">
              <Loader2 className="w-8 h-8 animate-spin text-pink-500 mb-3" />
              <p className="text-xs">
                Analyzing character gender and dialogue turns with AI Casting Director...
              </p>
            </div>
          ) : error ? (
            <div role="alert" className="py-16 text-center text-rose-300">
              <AlertCircle className="w-8 h-8 mx-auto text-rose-400 mb-2" />
              <p className="text-sm font-semibold">Could not cast this chapter.</p>
              <p className="text-xs text-rose-300/80 mt-1 max-w-sm mx-auto">{error}</p>
            </div>
          ) : charactersList.length === 0 ? (
            <div className="py-16 text-center text-slate-400">
              <Theater className="w-10 h-10 mx-auto text-slate-600 mb-2" />
              <p className="text-sm font-semibold text-slate-300">
                No distinct dialogue characters detected.
              </p>
              <p className="text-xs text-slate-500 mt-1 max-w-sm mx-auto">
                This chapter is purely narrative or expository. The engine will gracefully narrate it
                with the primary voice.
              </p>
            </div>
          ) : (
            <>
              {/* Voice Casting Cards Grid */}
              <div>
                <div className="flex items-center justify-between mb-3">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-pink-400">
                    Voice Actor Assignments ({charactersList.length} Roles)
                  </h4>
                  <span className="text-[11px] text-slate-500">
                    Neural voices auto-assigned by character gender. Override any voice below:
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {charactersList.map((member) => {
                    const charName = member.character_name;
                    const assignedVoice = customAssignments[charName] || member.voice_id;
                    const selectId = `voice-select-${charName.replace(/[^a-zA-Z0-9_-]/g, '_')}`;
                    const isFemale = (member.gender || '').toLowerCase() === 'female';

                    return (
                      <div
                        key={charName}
                        className="rounded-2xl p-3.5 bg-slate-900/60 border border-slate-800 hover:border-pink-500/40 transition flex flex-col justify-between"
                      >
                        <div>
                          <div className="flex items-center justify-between gap-2 mb-2">
                            <div className="flex items-center gap-2">
                              <div
                                className={`w-7 h-7 rounded-xl flex items-center justify-center text-xs font-bold ${isFemale
                                    ? 'bg-pink-500/20 text-pink-300 border border-pink-500/30'
                                    : 'bg-indigo-500/20 text-indigo-300 border border-indigo-500/30'
                                  }`}
                              >
                                {charName.charAt(0).toUpperCase()}
                              </div>
                              <span className="text-xs font-bold text-slate-100 truncate max-w-[120px]">
                                {charName}
                              </span>
                            </div>

                            <span
                              className={`text-[10px] px-2 py-0.5 rounded-full font-medium ${isFemale
                                  ? 'bg-pink-950/60 text-pink-300 border border-pink-800/40'
                                  : 'bg-indigo-950/60 text-indigo-300 border border-indigo-800/40'
                                }`}
                            >
                              {member.gender || 'neutral'}
                            </span>
                          </div>

                          {typeof member.line_count === 'number' && (
                            <p className="text-[10px] text-slate-500 mb-1.5">
                              {member.line_count} {member.line_count === 1 ? 'line' : 'lines'}
                            </p>
                          )}

                          {member.sample_line && (
                            <p className="text-[11px] text-slate-400 italic line-clamp-2 bg-slate-950/80 p-2 rounded-lg border border-slate-800/60 mb-3">
                              &ldquo;{member.sample_line}&rdquo;
                            </p>
                          )}
                        </div>

                        {/* Voice Selector Dropdown */}
                        <div className="mt-2">
                          <label
                            htmlFor={selectId}
                            className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider block mb-1"
                          >
                            Voice Actor
                          </label>
                          <select
                            id={selectId}
                            value={assignedVoice}
                            onChange={(e) => handleVoiceChange(charName, e.target.value)}
                            className="w-full bg-slate-950 border border-slate-700/80 rounded-xl px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-pink-500 cursor-pointer"
                          >
                            {!voiceOptions.some((v) => v.id === assignedVoice) && assignedVoice && (
                              <option value={assignedVoice}>{member.voice_name || assignedVoice}</option>
                            )}
                            {voiceOptions.map((v) => (
                              <option key={v.id} value={v.id}>
                                {v.name} ({v.style ? `${v.style} • ` : ''}{v.locale})
                              </option>
                            ))}
                          </select>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Dialogue Script Turns Preview */}
              {castData && castData.segments?.length > 0 && (
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-slate-400">
                      Script Turns Breakdown ({castData.segments.length} Turns)
                    </h4>
                    <span className="text-[11px] text-slate-500">
                      Sequential dialogue turns stitched into full cast track
                    </span>
                  </div>

                  <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                    {castData.segments.map((seg, idx) => {
                      const isNarrator = (seg.speaker || '').toLowerCase() === 'narrator';
                      return (
                        <div
                          key={idx}
                          className={`p-3 rounded-xl border text-xs flex items-start gap-2.5 ${isNarrator
                              ? 'bg-slate-950/60 border-slate-800/80 text-slate-300'
                              : 'bg-indigo-950/20 border-indigo-900/40 text-slate-200'
                            }`}
                        >
                          <div className="shrink-0 mt-0.5">
                            <span
                              className={`text-[10px] font-bold px-2 py-0.5 rounded-md ${isNarrator
                                  ? 'bg-slate-800 text-slate-400'
                                  : 'bg-pink-500/20 text-pink-300 border border-pink-500/30'
                                }`}
                            >
                              {seg.speaker}
                            </span>
                          </div>
                          <p className="flex-1 leading-relaxed">{seg.text}</p>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
