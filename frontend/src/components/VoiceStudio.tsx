'use client';

import React, { useState, useEffect } from 'react';
import {
  Theater,
  Play,
  Loader2,
  X,
  MessageSquare,
} from 'lucide-react';
import { Chapter, VoiceInfo, CastMembersResponse } from '@/lib/types';
import { getCastAssignment } from '@/lib/api';

interface VoiceStudioProps {
  isOpen: boolean;
  onClose: () => void;
  chapter: Chapter | null;
  bookId: string;
  voices: VoiceInfo[];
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
  onPlayCinematicWithOverrides,
  isSynthesizing,
}) => {
  const [loading, setLoading] = useState(false);
  const [castData, setCastData] = useState<CastMembersResponse | null>(null);
  const [customAssignments, setCustomAssignments] = useState<Record<string, string>>({});

  useEffect(() => {
    if (isOpen && chapter) {
      loadCast();
    }
  }, [isOpen, chapter?.id]);

  const loadCast = async () => {
    if (!chapter) return;
    setLoading(true);
    try {
      const data = await getCastAssignment(bookId, chapter.id);
      setCastData(data);
      const initialMap: Record<string, string> = {};
      (data.characters || []).forEach((c: any) => {
        const name = c.character_name || c.name;
        const voice = c.voice_id || c.voice;
        if (name && voice) {
          initialMap[name] = voice;
        }
      });
      setCustomAssignments(initialMap);
    } catch (err: any) {
      console.error('Failed to load cast assignment:', err);
    } finally {
      setLoading(false);
    }
  };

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

  const charactersList = castData?.characters || [];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-in fade-in duration-200">
      <div className="relative w-full max-w-4xl max-h-[90vh] bg-gradient-to-b from-[#131722] to-[#0B0F17] border border-pink-500/30 rounded-3xl p-6 sm:p-8 shadow-2xl flex flex-col overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-800 pb-4 mb-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-gradient-to-tr from-pink-600 to-purple-600 flex items-center justify-center text-white shadow-lg shadow-pink-600/30">
              <Theater className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-lg font-bold text-white">Echo Voice Studio</h3>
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
              onClick={onClose}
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
                  {charactersList.map((member: any) => {
                    const charName = member.character_name || member.name;
                    const assignedVoice = customAssignments[charName] || member.voice_id || member.voice;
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

                          {member.sample_line && (
                            <p className="text-[11px] text-slate-400 italic line-clamp-2 bg-slate-950/80 p-2 rounded-lg border border-slate-800/60 mb-3">
                              "{member.sample_line}"
                            </p>
                          )}
                        </div>

                        {/* Voice Selector Dropdown */}
                        <div className="mt-2">
                          <label className="text-[10px] font-semibold text-slate-400 uppercase tracking-wider block mb-1">
                            Voice Actor
                          </label>
                          <select
                            value={assignedVoice}
                            onChange={(e) => handleVoiceChange(charName, e.target.value)}
                            className="w-full bg-slate-950 border border-slate-700/80 rounded-xl px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-pink-500 cursor-pointer"
                          >
                            {voices.map((v) => (
                              <option key={v.id} value={v.id}>
                                {v.name} ({v.style} • {v.locale})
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
              {castData?.segments && castData.segments.length > 0 && (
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
