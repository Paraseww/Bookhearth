'use client';

import React, { useRef, useState, useEffect } from 'react';
import {
  Play,
  Pause,
  RotateCcw,
  RotateCw,
  Headphones,
  Theater,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { Chapter, VoiceInfo } from '@/lib/types';
import { getAudioStreamUrl } from '@/lib/api';
import { KindleTheme } from './KindleDisplayModal';

interface KindleAudioRibbonProps {
  currentChapter: Chapter | null;
  bookTitle: string;
  bookAuthor: string;
  audioUrl: string | null;
  isPlaying: boolean;
  onPlayPause: () => void;
  voices: VoiceInfo[];
  selectedVoice: string;
  onVoiceChange: (voiceId: string) => void;
  mode: 'narrator' | 'cinematic';
  onToggleMode: (mode: 'narrator' | 'cinematic') => void;
  isSynthesizing: boolean;
  theme: KindleTheme;
}

export const KindleAudioRibbon: React.FC<KindleAudioRibbonProps> = ({
  currentChapter,
  bookTitle,
  bookAuthor,
  audioUrl,
  isPlaying,
  onPlayPause,
  voices,
  selectedVoice,
  onVoiceChange,
  mode,
  onToggleMode,
  isSynthesizing,
  theme,
}) => {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [currentTime, setCurrentTime] = useState<number>(0);
  const [duration, setDuration] = useState<number>(0);
  const [playbackRate, setPlaybackRate] = useState<number>(1.0);
  const [isMuted, setIsMuted] = useState<boolean>(false);

  const SPEEDS = [0.75, 1.0, 1.25, 1.5, 1.75, 2.0];

  useEffect(() => {
    if (!audioRef.current || !audioUrl) return;
    if (isPlaying) {
      audioRef.current.play().catch(console.warn);
    } else {
      audioRef.current.pause();
    }
  }, [isPlaying, audioUrl]);

  useEffect(() => {
    if (audioRef.current && audioUrl) {
      const fullUrl = getAudioStreamUrl(audioUrl);
      if (audioRef.current.src !== fullUrl) {
        audioRef.current.src = fullUrl;
        audioRef.current.playbackRate = playbackRate;
        if (isPlaying) {
          audioRef.current.play().catch(console.warn);
        }
      }
    }
  }, [audioUrl]);

  // Web MediaSession API (Lock screen integration)
  useEffect(() => {
    if (typeof window === 'undefined' || !('mediaSession' in navigator)) return;

    if (currentChapter) {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: currentChapter.title,
        artist: mode === 'cinematic' ? 'Echo Full-Cast Drama' : bookAuthor || 'Echo Narrator',
        album: bookTitle || 'Echo Audiobook',
        artwork: [
          {
            src: 'https://images.unsplash.com/photo-1544716278-ca5e3f4abd8c?w=512&auto=format&fit=crop&q=80',
            sizes: '512x512',
            type: 'image/jpeg',
          },
        ],
      });

      navigator.mediaSession.setActionHandler('play', () => {
        if (!isPlaying) onPlayPause();
      });
      navigator.mediaSession.setActionHandler('pause', () => {
        if (isPlaying) onPlayPause();
      });
      navigator.mediaSession.setActionHandler('seekbackward', () => skipTime(-15));
      navigator.mediaSession.setActionHandler('seekforward', () => skipTime(15));
    }
  }, [currentChapter, bookTitle, bookAuthor, mode, isPlaying]);

  const handleTimeUpdate = () => {
    if (audioRef.current) {
      setCurrentTime(audioRef.current.currentTime);
    }
  };

  const handleLoadedMetadata = () => {
    if (audioRef.current) {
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

  const skipTime = (seconds: number) => {
    if (audioRef.current) {
      const targetTime = Math.min(Math.max(audioRef.current.currentTime + seconds, 0), duration || 9999);
      audioRef.current.currentTime = targetTime;
      setCurrentTime(targetTime);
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

  const formatSeconds = (sec: number) => {
    if (isNaN(sec) || !isFinite(sec)) return '0:00';
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${m}:${s.toString().padStart(2, '0')}`;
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
      />

      <div className={`backdrop-blur-xl border rounded-2xl p-3 sm:px-5 shadow-xl ${ribbonBg}`}>
        <div className="flex flex-col sm:flex-row items-center justify-between gap-3">
          {/* Left: Mode Toggle & Remaining Time */}
          <div className="flex items-center gap-3 w-full sm:w-auto justify-between sm:justify-start">
            {/* Mode switch button */}
            <div className="flex items-center gap-1 p-0.5 rounded-xl border border-black/10 dark:border-white/10 text-[11px] font-semibold">
              <button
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
              </button>
            </div>

            {/* Signature Kindle metric */}
            <span className="text-xs font-mono opacity-70">
              {duration > 0
                ? `${remainingMinutes} min left in chapter`
                : 'Audible Immersion Reading'}
            </span>
          </div>

          {/* Center: Controls & Scrubber */}
          <div className="flex items-center gap-3 sm:gap-4">
            <button
              onClick={() => skipTime(-15)}
              className="opacity-60 hover:opacity-100 transition p-1"
              title="Skip back 15s"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>

            <button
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
                className="flex-1 h-1 bg-black/20 dark:bg-white/20 rounded-lg appearance-none cursor-pointer accent-amber-600"
              />
              <span>{formatSeconds(duration)}</span>
            </div>

            {/* Speed */}
            <button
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
