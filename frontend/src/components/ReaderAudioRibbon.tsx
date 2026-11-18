'use client';

import React, { useRef, useState, useEffect } from 'react';
import {
  Play,
  Pause,
  RotateCcw,
  RotateCw,
  Headphones,
  Theater,
} from 'lucide-react';
import { Chapter, VoiceInfo } from '@/lib/types';
import { getAudioStreamUrl } from '@/lib/api';
import { ReaderTheme } from './ReaderDisplayModal';

const SPEEDS = [0.75, 1.0, 1.25, 1.5, 1.75, 2.0];

interface ReaderAudioRibbonProps {
  currentChapter: Chapter | null;
  bookTitle: string;
  bookAuthor: string;
  audioUrl: string | null;
  isPlaying: boolean;
  onPlayPause: () => void;
  /** Reports the real playback state of the <audio> element (play/pause/ended/error). */
  onPlayingChange: (playing: boolean) => void;
  onAudioError: (message: string) => void;
  voices: VoiceInfo[];
  selectedVoice: string;
  onVoiceChange: (voiceId: string) => void;
  mode: 'narrator' | 'cinematic';
  onToggleMode: (mode: 'narrator' | 'cinematic') => void;
  isSynthesizing: boolean;
  theme: ReaderTheme;
  /** Full Cast needs AI (it finds who speaks); without it the button shows "Needs AI". */
  isAiConfigured?: boolean;
}

const formatSeconds = (sec: number) => {
  if (isNaN(sec) || !isFinite(sec)) return '0:00';
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, '0')}`;
};

export const ReaderAudioRibbon: React.FC<ReaderAudioRibbonProps> = ({
  currentChapter,
  bookTitle,
  bookAuthor,
  audioUrl,
  isPlaying,
  onPlayPause,
  onPlayingChange,
  onAudioError,
  voices,
  selectedVoice,
  onVoiceChange,
  mode,
  onToggleMode,
  isAiConfigured = false,
  isSynthesizing,
  theme,
}) => {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [currentTime, setCurrentTime] = useState<number>(0);
  const [duration, setDuration] = useState<number>(0);
  const [playbackRate, setPlaybackRate] = useState<number>(1.0);

  // Latest values for long-lived callbacks (MediaSession handlers, play() rejections).
  const playbackRateRef = useRef(playbackRate);
  const isPlayingRef = useRef(isPlaying);
  const onPlayPauseRef = useRef(onPlayPause);
  const onPlayingChangeRef = useRef(onPlayingChange);
  useEffect(() => {
    playbackRateRef.current = playbackRate;
    isPlayingRef.current = isPlaying;
    onPlayPauseRef.current = onPlayPause;
    onPlayingChangeRef.current = onPlayingChange;
  });

  // Load (or unload) the audio source. Declared before the play/pause effect so
  // the new src is in place before play() is called.
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    if (!audioUrl) {
      // Chapter/voice changed: stop the old track instead of letting it keep playing.
      audio.pause();
      audio.removeAttribute('src');
      audio.load();
      setCurrentTime(0);
      setDuration(0);
      return;
    }
    const fullUrl = new URL(getAudioStreamUrl(audioUrl), window.location.href).href;
    if (audio.src !== fullUrl) {
      audio.src = fullUrl;
      audio.playbackRate = playbackRateRef.current;
      setCurrentTime(0);
      setDuration(0);
    }
  }, [audioUrl]);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !audioUrl) return;
    if (isPlaying) {
      audio.play().catch((err: unknown) => {
        // AbortError just means the load was interrupted by a newer src.
        if (err instanceof DOMException && err.name === 'AbortError') return;
        console.warn('Audio play() rejected:', err);
        onPlayingChangeRef.current(false);
      });
    } else {
      audio.pause();
    }
  }, [isPlaying, audioUrl]);

  const skipTime = (seconds: number) => {
    const audio = audioRef.current;
    if (!audio) return;
    const max = isFinite(audio.duration) && audio.duration > 0 ? audio.duration : Number.MAX_SAFE_INTEGER;
    const targetTime = Math.min(Math.max(audio.currentTime + seconds, 0), max);
    audio.currentTime = targetTime;
    setCurrentTime(targetTime);
  };
  const skipTimeRef = useRef(skipTime);
  useEffect(() => {
    skipTimeRef.current = skipTime;
  });

  // Web MediaSession API (lock screen integration): metadata
  const chapterTitle = currentChapter?.title;
  useEffect(() => {
    if (typeof window === 'undefined' || !('mediaSession' in navigator) || !chapterTitle) return;
    navigator.mediaSession.metadata = new MediaMetadata({
      title: chapterTitle,
      artist: mode === 'cinematic' ? 'Echo Full-Cast Drama' : bookAuthor || 'Echo Narrator',
      album: bookTitle || 'Echo Audiobook',
    });
  }, [chapterTitle, bookTitle, bookAuthor, mode]);

  // MediaSession action handlers: registered once, read the latest state via refs.
  useEffect(() => {
    if (typeof window === 'undefined' || !('mediaSession' in navigator)) return;
    const session = navigator.mediaSession;
    const handlers: [MediaSessionAction, MediaSessionActionHandler][] = [
      ['play', () => { if (!isPlayingRef.current) onPlayPauseRef.current(); }],
      ['pause', () => { if (isPlayingRef.current) onPlayPauseRef.current(); }],
      ['seekbackward', () => skipTimeRef.current(-15)],
      ['seekforward', () => skipTimeRef.current(15)],
    ];
    for (const [action, handler] of handlers) {
      try {
        session.setActionHandler(action, handler);
      } catch {
        // Action not supported by this browser
      }
    }
    return () => {
      for (const [action] of handlers) {
        try {
          session.setActionHandler(action, null);
        } catch {
          // ignore
        }
      }
      session.metadata = null;
    };
  }, []);

  const handleTimeUpdate = () => {
    if (audioRef.current) {
      setCurrentTime(audioRef.current.currentTime);
    }
  };

  const handleLoadedMetadata = () => {
    if (audioRef.current) {
      audioRef.current.playbackRate = playbackRateRef.current;
      setDuration(audioRef.current.duration || 0);
    }
  };

  const handleSeek = (e: React.ChangeEvent<HTMLInputElement>) => {
    const newTime = parseFloat(e.target.value);
    if (audioRef.current) {
      audioRef.current.currentTime = newTime;
      setCurrentTime(newTime);
    }
  };

  const cycleSpeed = () => {
    const idx = SPEEDS.indexOf(playbackRate);
    const nextRate = SPEEDS[(idx + 1) % SPEEDS.length];
    setPlaybackRate(nextRate);
    if (audioRef.current) {
      audioRef.current.playbackRate = nextRate;
    }
  };

  if (!currentChapter) return null;

  const isDark = theme === 'dark';
  const isSepia = theme === 'sepia';

  const ribbonBg = isDark
    ? 'bg-[#181B22]/95 border-[#282E3B] text-[#DDD7CE] shadow-2xl'
    : isSepia
    ? 'bg-[#EFE5CD]/95 border-[#DBCBA6] text-[#3D3222] shadow-2xl'
    : 'bg-[#F5ECE0]/95 border-[#E2D2BC] text-[#2C2621] shadow-2xl';

  const remainingSeconds = Math.max(0, duration - currentTime);
  const remainingMinutes = Math.ceil(remainingSeconds / 60);

  return (
    <div className="fixed bottom-4 left-4 right-4 z-40 max-w-3xl mx-auto transition-all animate-in slide-in-from-bottom-3 duration-300">
      <audio
        ref={audioRef}
        onTimeUpdate={handleTimeUpdate}
        onLoadedMetadata={handleLoadedMetadata}
        onPlay={() => onPlayingChange(true)}
        onPause={() => onPlayingChange(false)}
        onEnded={() => onPlayingChange(false)}
        onError={() => {
          // An <audio> with no src (after unloading) also fires error; ignore that case.
          if (!audioUrl) return;
          onPlayingChange(false);
          onAudioError('Audio playback failed');
        }}
      />

      <div className={`backdrop-blur-xl border rounded-2xl p-3 sm:px-5 shadow-xl ${ribbonBg}`}>
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3">
          {/* Left: Mode Toggle & Remaining Time */}
          <div className="flex items-center gap-3 w-full sm:w-auto justify-between sm:justify-start">
            {/* Mode switch button */}
            <div className="flex items-center gap-1 p-0.5 rounded-xl border border-black/10 dark:border-white/10 text-[11px] font-semibold">
              <button
                type="button"
                aria-pressed={mode === 'narrator'}
                onClick={() => onToggleMode('narrator')}
                className={`px-2.5 py-1 rounded-lg transition flex items-center gap-1 ${
                  mode === 'narrator'
                    ? 'bg-amber-600 text-white shadow-sm'
                    : 'opacity-60 hover:opacity-100'
                }`}
                title="Single Narrator Voice"
              >
                <Headphones className="w-3 h-3" />
                <span>Narrator</span>
              </button>
              <button
                type="button"
                aria-pressed={mode === 'cinematic'}
                onClick={() => onToggleMode('cinematic')}
                className={`px-2.5 py-1 rounded-lg transition flex items-center gap-1 ${
                  mode === 'cinematic'
                    ? 'bg-gradient-to-r from-purple-600 to-pink-600 text-white shadow-sm'
                    : 'opacity-60 hover:opacity-100'
                }`}
                title="Full-Cast Cinematic Drama"
              >
                <Theater className="w-3 h-3" />
                <span>Full Cast</span>
                {!isAiConfigured && <span className="ml-1 rounded px-1 py-px text-[9px] font-bold uppercase tracking-wide bg-amber-500/15 text-amber-500">Needs AI</span>}
              </button>
            </div>

            {/* Narrator voice */}
            {voices.length > 0 && (
              <label className="flex items-center gap-1 text-[11px]">
                <span className="sr-only">Narrator voice</span>
                <select
                  value={selectedVoice}
                  onChange={(e) => onVoiceChange(e.target.value)}
                  disabled={isSynthesizing}
                  className="max-w-[9rem] bg-transparent border border-black/10 dark:border-white/10 rounded-lg px-1.5 py-1 text-[11px] font-medium focus:outline-none focus:border-amber-500 cursor-pointer disabled:opacity-50"
                >
                  {voices.map((v) => (
                    <option key={v.id} value={v.id} className="text-black">
                      {v.name}
                    </option>
                  ))}
                </select>
              </label>
            )}

            {/* Remaining Time */}
            <span className="text-xs font-mono opacity-70">
              {duration > 0
                ? `${remainingMinutes} min left in chapter`
                : 'Immersion Reading'}
            </span>
          </div>

          {/* Center: Controls & Scrubber */}
          <div className="flex items-center gap-3 sm:gap-4">
            <button
              type="button"
              aria-label="Skip back 15 seconds"
              onClick={() => skipTime(-15)}
              className="opacity-60 hover:opacity-100 transition p-1"
              title="Skip back 15s"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>

            <button
              type="button"
              aria-label={isSynthesizing ? 'Preparing audio' : isPlaying ? 'Pause' : 'Play'}
              onClick={onPlayPause}
              disabled={isSynthesizing}
              className={`w-9 h-9 rounded-xl flex items-center justify-center text-white transition shadow-md ${
                mode === 'cinematic'
                  ? 'bg-gradient-to-r from-purple-600 to-pink-600'
                  : 'bg-amber-600 hover:bg-amber-500'
              }`}
            >
              {isPlaying ? (
                <Pause className="w-4 h-4 fill-white" />
              ) : (
                <Play className="w-4 h-4 fill-white ml-0.5" />
              )}
            </button>

            <button
              type="button"
              aria-label="Skip forward 15 seconds"
              onClick={() => skipTime(15)}
              className="opacity-60 hover:opacity-100 transition p-1"
              title="Skip forward 15s"
            >
              <RotateCw className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Right: Speed & Time Scrubber */}
          <div className="flex items-center gap-3 w-full sm:w-auto justify-between sm:justify-end">
            {/* Scrubber */}
            <div className="flex items-center gap-2 flex-1 sm:w-36 text-[11px] font-mono opacity-70">
              <span>{formatSeconds(currentTime)}</span>
              <input
                type="range"
                min={0}
                max={duration || 100}
                step={0.1}
                value={currentTime}
                onChange={handleSeek}
                disabled={!audioUrl}
                aria-label="Seek"
                aria-valuetext={`${formatSeconds(currentTime)} of ${formatSeconds(duration)}`}
                className="flex-1 h-1 bg-black/20 dark:bg-white/20 rounded-lg appearance-none cursor-pointer accent-amber-600"
              />
              <span>{formatSeconds(duration)}</span>
            </div>

            {/* Speed */}
            <button
              type="button"
              aria-label={`Playback speed ${playbackRate}x, change speed`}
              onClick={cycleSpeed}
              className="px-2 py-0.5 rounded-lg border border-black/10 dark:border-white/10 text-xs font-mono font-bold opacity-80 hover:opacity-100 transition"
              title="Cycle Speed"
            >
              {playbackRate}x
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

