'use client';

import React, { useRef, useState, useEffect } from 'react';
import {
  Play,
  Pause,
  RotateCcw,
  RotateCw,
  Volume2,
  VolumeX,
  Download,
  Headphones,
  Theater,
  SkipBack,
  SkipForward,
} from 'lucide-react';
import { Chapter, VoiceInfo } from '@/lib/types';
import { getAudioStreamUrl } from '@/lib/api';

interface AudioPlayerBarProps {
  currentChapter: Chapter | null;
  bookTitle: string;
  bookAuthor: string;
  audioUrl: string | null;
  isPlaying: boolean;
  onPlayPause: () => void;
  onPreviousChapter?: () => void;
  onNextChapter?: () => void;
  voices: VoiceInfo[];
  selectedVoice: string;
  onVoiceChange: (voiceId: string) => void;
  mode: 'narrator' | 'cinematic';
}

export const AudioPlayerBar: React.FC<AudioPlayerBarProps> = ({
  currentChapter,
  bookTitle,
  bookAuthor,
  audioUrl,
  isPlaying,
  onPlayPause,
  onPreviousChapter,
  onNextChapter,
  voices,
  selectedVoice,
  onVoiceChange,
  mode,
}) => {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [currentTime, setCurrentTime] = useState<number>(0);
  const [duration, setDuration] = useState<number>(0);
  const [playbackRate, setPlaybackRate] = useState<number>(1.0);
  const [volume, setVolume] = useState<number>(1.0);
  const [isMuted, setIsMuted] = useState<boolean>(false);

  const SPEEDS = [0.75, 1.0, 1.25, 1.5, 1.75, 2.0];

  // Sync isPlaying with HTML audio element
  useEffect(() => {
    if (!audioRef.current || !audioUrl) return;

    if (isPlaying) {
      audioRef.current.play().catch((err) => {
        console.warn('Playback error / Autoplay prevented:', err);
      });
    } else {
      audioRef.current.pause();
    }
  }, [isPlaying, audioUrl]);

  // Audio source change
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

  // Web MediaSession API Integration (Mobile Lock Screen & Smartwatches)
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

      navigator.mediaSession.setActionHandler('seekbackward', (details) => {
        skipTime(-(details.seekOffset || 15));
      });

      navigator.mediaSession.setActionHandler('seekforward', (details) => {
        skipTime(details.seekOffset || 15);
      });

      if (onPreviousChapter) {
        navigator.mediaSession.setActionHandler('previoustrack', onPreviousChapter);
      }
      if (onNextChapter) {
        navigator.mediaSession.setActionHandler('nexttrack', onNextChapter);
      }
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
    const currentIndex = SPEEDS.indexOf(playbackRate);
    const nextIndex = (currentIndex + 1) % SPEEDS.length;
    const newRate = SPEEDS[nextIndex];
    setPlaybackRate(newRate);
    if (audioRef.current) {
      audioRef.current.playbackRate = newRate;
    }
  };

  const handleVolumeChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const newVol = parseFloat(e.target.value);
    setVolume(newVol);
    setIsMuted(newVol === 0);
    if (audioRef.current) {
      audioRef.current.volume = newVol;
    }
  };

  const toggleMute = () => {
    if (audioRef.current) {
      if (isMuted) {
        audioRef.current.volume = volume || 0.5;
        setIsMuted(false);
      } else {
        audioRef.current.volume = 0;
        setIsMuted(true);
      }
    }
  };

  const formatSeconds = (sec: number) => {
    if (isNaN(sec) || !isFinite(sec)) return '00:00';
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
  };

  if (!currentChapter) return null;

  return (
    <div className="fixed bottom-0 left-0 right-0 z-40 bg-[#0E121B]/95 backdrop-blur-xl border-t border-slate-800 px-4 sm:px-8 py-3 shadow-2xl transition-all">
      <audio
        ref={audioRef}
        onTimeUpdate={handleTimeUpdate}
        onLoadedMetadata={handleLoadedMetadata}
        onEnded={() => onNextChapter && onNextChapter()}
      />

      <div className="max-w-7xl mx-auto flex flex-col md:flex-row items-center justify-between gap-3 sm:gap-4">
        {/* Track Metadata */}
        <div className="flex items-center gap-3 w-full md:w-1/4 min-w-0">
          <div
            className={`w-11 h-11 rounded-2xl flex items-center justify-center text-white shrink-0 shadow-lg ${
              mode === 'cinematic'
                ? 'bg-gradient-to-tr from-purple-600 to-pink-600 shadow-pink-600/20'
                : 'bg-gradient-to-tr from-indigo-600 to-cyan-500 shadow-indigo-600/20'
            }`}
          >
            {mode === 'cinematic' ? (
              <Theater className="w-5 h-5" />
            ) : (
              <Headphones className="w-5 h-5" />
            )}
          </div>

          <div className="min-w-0 flex-1">
            <h4 className="text-xs sm:text-sm font-bold text-white truncate">
              {currentChapter.title}
            </h4>
            <div className="flex items-center gap-2 text-[11px] text-slate-400 mt-0.5 truncate">
              <span className="truncate">{bookTitle || 'Echo Audiobook'}</span>
              <span>•</span>
              <span className={mode === 'cinematic' ? 'text-pink-400 font-semibold' : 'text-indigo-400'}>
                {mode === 'cinematic' ? 'Full-Cast Drama' : 'Narrator Mode'}
              </span>
            </div>
          </div>
        </div>

        {/* Player Controls & Scrubber (Center) */}
        <div className="flex flex-col items-center gap-1.5 w-full md:w-2/4 max-w-xl">
          {/* Action Buttons */}
          <div className="flex items-center gap-3 sm:gap-4">
            {onPreviousChapter && (
              <button
                onClick={onPreviousChapter}
                className="text-slate-400 hover:text-white transition p-1"
                title="Previous Chapter"
              >
                <SkipBack className="w-4 h-4" />
              </button>
            )}

            <button
              onClick={() => skipTime(-15)}
              className="text-slate-400 hover:text-white transition p-1 flex items-center gap-0.5"
              title="Skip back 15s"
            >
              <RotateCcw className="w-4 h-4" />
              <span className="text-[10px] font-bold">15</span>
            </button>

            <button
              onClick={onPlayPause}
              disabled={!audioUrl}
              className={`w-10 h-10 rounded-2xl flex items-center justify-center text-white transition shadow-lg disabled:opacity-40 ${
                mode === 'cinematic'
                  ? 'bg-gradient-to-r from-pink-600 to-purple-600 hover:from-pink-500 hover:to-purple-500 shadow-pink-600/30'
                  : 'bg-indigo-600 hover:bg-indigo-500 shadow-indigo-600/30'
              }`}
            >
              {isPlaying ? (
                <Pause className="w-5 h-5 fill-white" />
              ) : (
                <Play className="w-5 h-5 fill-white ml-0.5" />
              )}
            </button>

            <button
              onClick={() => skipTime(15)}
              className="text-slate-400 hover:text-white transition p-1 flex items-center gap-0.5"
              title="Skip forward 15s"
            >
              <RotateCw className="w-4 h-4" />
              <span className="text-[10px] font-bold">15</span>
            </button>

            {onNextChapter && (
              <button
                onClick={onNextChapter}
                className="text-slate-400 hover:text-white transition p-1"
                title="Next Chapter"
              >
                <SkipForward className="w-4 h-4" />
              </button>
            )}
          </div>

          {/* Time Scrubber */}
          <div className="flex items-center gap-2 w-full text-[11px] text-slate-400 font-mono">
            <span>{formatSeconds(currentTime)}</span>
            <input
              type="range"
              min={0}
              max={duration || 100}
              step={0.1}
              value={currentTime}
              onChange={handleSeek}
              disabled={!audioUrl}
              className="flex-1 h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-indigo-500 disabled:opacity-30"
            />
            <span>{formatSeconds(duration)}</span>
          </div>
        </div>

        {/* Right Tools: Speed, Voice Dropdown, Volume, Download */}
        <div className="hidden lg:flex items-center justify-end gap-2.5 w-1/4">
          {/* Speed Cycler Button */}
          <button
            onClick={cycleSpeed}
            className="px-2 py-1 rounded-lg bg-slate-900 border border-slate-800 hover:border-slate-700 text-slate-300 text-xs font-mono font-bold transition"
            title="Cycle Playback Speed"
          >
            {playbackRate}x
          </button>

          {/* Single Narrator Voice Selector */}
          {mode === 'narrator' && (
            <select
              value={selectedVoice}
              onChange={(e) => onVoiceChange(e.target.value)}
              className="bg-slate-900 border border-slate-800 text-slate-300 rounded-lg text-xs px-2 py-1 focus:outline-none focus:border-indigo-500 cursor-pointer"
            >
              {voices.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </select>
          )}

          {/* Volume Slider */}
          <div className="flex items-center gap-1.5">
            <button onClick={toggleMute} className="text-slate-400 hover:text-white p-1">
              {isMuted || volume === 0 ? (
                <VolumeX className="w-4 h-4" />
              ) : (
                <Volume2 className="w-4 h-4" />
              )}
            </button>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={isMuted ? 0 : volume}
              onChange={handleVolumeChange}
              className="w-16 h-1 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-indigo-500"
            />
          </div>

          {/* Download MP3 */}
          {audioUrl && (
            <a
              href={getAudioStreamUrl(audioUrl)}
              download={`${currentChapter.title || 'chapter'}.mp3`}
              className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-400 hover:text-white border border-slate-800 transition"
              title="Download Chapter MP3"
            >
              <Download className="w-4 h-4" />
            </a>
          )}
        </div>
      </div>
    </div>
  );
};

