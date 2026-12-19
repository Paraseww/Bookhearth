'use client';

import React, { useRef, useState, useEffect } from 'react';
import { Chapter } from '@/lib/types';
import { getAudioStreamUrl } from '@/lib/api';
import { publishTime } from '@/lib/playbackClock';

const SPEEDS = [0.75, 1.0, 1.25, 1.5, 1.75, 2.0];

import { ReaderProgressFooter } from './ReaderProgressFooter';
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
  mode: 'narrator' | 'cinematic';
  onOpenVoices: () => void;
  isSynthesizing: boolean;
  /** The voice waits for the next part of the chapter to be made. */
  waiting?: boolean;
  /** A short line above the controls (e.g. the character voices are being made ready); null hides it. */
  notice?: string | null;
  /** Seconds of the chapter made so far (the bar's length; seeking stops there); null: the audio's own length. */
  madeSeconds?: number | null;
  /** Skipping back past the start of the audio; true when handled (the voice starts earlier). */
  onBeforeStart?: () => boolean;
  /** Listening goes on: every few seconds while playing, and on pause and at the end. */
  onProgress?: (ended: boolean) => void;
  /** Start the next loaded audio at this second (Continue), then `onStartApplied`. */
  startAt?: number | null;
  onStartApplied?: () => void;
  /** Time left and the book's percent from where the reader is now; null hides the line. */
  progress?: { left: string; right: string; percent: number } | null;
  /** On the shelf (the voice keeps playing there): "Book · Chapter", a button back to the reader. */
  shelfLabel?: string;
  onOpenReader?: () => void;
}

/** How often the listening spot is saved while playing. */
const PROGRESS_MS = 5000;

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
  mode,
  onOpenVoices,
  isSynthesizing,
  waiting = false,
  notice = null,
  madeSeconds = null,
  onBeforeStart,
  onProgress,
  startAt = null,
  progress = null,
  shelfLabel,
  onOpenReader,
  onStartApplied,
}) => {
  const lastReport = useRef(0);
  // Read-along: while playing, publish the time every frame (the reader only acts when the spoken word changes).
  const frame = useRef(0);
  const publishNow = () => {
    const a = audioRef.current;
    if (a) publishTime(a.currentTime * 1000, !a.paused && !a.ended);
  };
  const runClock = () => {
    cancelAnimationFrame(frame.current);
    const tick = () => {
      publishNow();
      const a = audioRef.current;
      if (a && !a.paused && !a.ended) frame.current = requestAnimationFrame(tick);
    };
    tick();
  };
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  // New or no audio: the clock starts again from 0.
  useEffect(() => {
    publishTime(0, false);
  }, [audioUrl]);
  // Continue into audio that is already loaded: no new 'loadedmetadata', so seek here.
  useEffect(() => {
    const a = audioRef.current;
    if (startAt == null || !a || !audioUrl || a.readyState < 1) return;
    if (startAt > 0) {
      const d = a.duration;
      a.currentTime = isFinite(d) && d > 0 ? Math.min(startAt, Math.max(0, d - 1)) : startAt;
      setCurrentTime(a.currentTime);
    }
    onStartApplied?.();
  }, [startAt, audioUrl, onStartApplied]);
  const report = (ended: boolean) => {
    const a = audioRef.current;
    if (!a || !onProgress || !audioUrl || a.readyState < 1) return;
    lastReport.current = Date.now();
    onProgress(ended);
  };
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [currentTime, setCurrentTime] = useState<number>(0);
  const [duration, setDuration] = useState<number>(0);
  const [playbackRate, setPlaybackRate] = useState<number>(1.0);

  // Latest values for long-lived callbacks (MediaSession handlers, play() rejections).
  const playbackRateRef = useRef(playbackRate);
  const isPlayingRef = useRef(isPlaying);
  const onPlayPauseRef = useRef(onPlayPause);
  const onPlayingChangeRef = useRef(onPlayingChange);
  const onBeforeStartRef = useRef(onBeforeStart);
  const madeRef = useRef(madeSeconds);
  useEffect(() => {
    onBeforeStartRef.current = onBeforeStart;
    madeRef.current = madeSeconds;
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

  // The furthest the listener can go: what is made so far (a little before its end), else the audio's length.
  const seekMax = (audio: HTMLAudioElement) => {
    const made = madeRef.current;
    if (made != null) return Math.max(0, made - 0.5);
    return isFinite(audio.duration) && audio.duration > 0 ? audio.duration : Number.MAX_SAFE_INTEGER;
  };

  const skipTime = (seconds: number) => {
    const audio = audioRef.current;
    if (!audio) return;
    if (audio.currentTime + seconds < 0 && onBeforeStartRef.current?.()) return;
    const targetTime = Math.min(Math.max(audio.currentTime + seconds, 0), seekMax(audio));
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
      artist: mode === 'cinematic' ? 'Echo Character voices' : bookAuthor || 'Echo Narrator',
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
      if (!audioRef.current.paused && Date.now() - lastReport.current >= PROGRESS_MS) report(false);
    }
  };

  const handleLoadedMetadata = () => {
    if (audioRef.current) {
      audioRef.current.playbackRate = playbackRateRef.current;
      setDuration(audioRef.current.duration || 0);
      if (startAt != null && startAt > 0) {
        const d = audioRef.current.duration;
        audioRef.current.currentTime = isFinite(d) && d > 0 ? Math.min(startAt, Math.max(0, d - 1)) : startAt;
        setCurrentTime(audioRef.current.currentTime);
      }
      if (startAt != null) onStartApplied?.();
    }
  };

  const handleSeek = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (audioRef.current) {
      const newTime = Math.min(parseFloat(e.target.value), seekMax(audioRef.current));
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
  // While the chapter is still being made, the bar is as long as what is made so far.
  const shownDuration = madeSeconds ?? duration;

  const BTN =
    'rounded px-2 py-1 font-serif text-sm text-ink outline-offset-2 hover:bg-page focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';

  return (
    <div data-audio-bar className="fixed bottom-0 left-0 right-0 z-40 border-t border-hairline bg-paper font-serif text-ink">
      <audio
        ref={audioRef}
        onTimeUpdate={handleTimeUpdate}
        onLoadedMetadata={handleLoadedMetadata}
        onPlay={() => {
          onPlayingChange(true);
          runClock();
        }}
        onSeeked={publishNow}
        onPause={() => {
          publishNow();
          onPlayingChange(false);
          if (audioRef.current && !audioRef.current.ended) report(false);
        }}
        onEnded={() => {
          onPlayingChange(false);
          report(true);
        }}
        onError={() => {
          // An <audio> with no src (after unloading) also fires error; ignore that case.
          if (!audioUrl) return;
          onPlayingChange(false);
          onAudioError('Audio playback failed');
        }}
      />

      {progress && <ReaderProgressFooter {...progress} />}
      {notice && (
        <p role="status" className="mx-auto max-w-3xl px-3 pt-2 text-xs italic text-muted sm:px-6">
          {notice}
        </p>
      )}
      <div className="mx-auto flex max-w-3xl items-center gap-2 px-3 py-2 sm:gap-3 sm:px-6">
        {shelfLabel && (
          <button
            type="button"
            onClick={onOpenReader}
            title="Back to the chapter"
            className="min-w-0 max-w-[40%] shrink truncate text-left text-sm italic text-ink underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
          >
            {shelfLabel}
          </button>
        )}
        <button
          type="button"
          aria-label={isSynthesizing ? 'Preparing audio' : isPlaying ? (waiting ? 'Preparing audio, pause' : 'Pause') : 'Play'}
          aria-busy={isSynthesizing || waiting}
          onClick={onPlayPause}
          disabled={isSynthesizing}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-ink text-sm text-ink outline-offset-2 hover:bg-page focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] disabled:opacity-50"
        >
          <span aria-hidden="true">{isSynthesizing || (isPlaying && waiting) ? '…' : isPlaying ? '❚❚' : '▶'}</span>
        </button>

        <span className="w-10 shrink-0 text-right text-xs tabular-nums text-muted">
          {formatSeconds(currentTime)}
        </span>
        <div className="relative flex h-4 min-w-0 flex-1 items-center">
          <div
            aria-hidden="true"
            className="absolute inset-x-0 h-[2px]"
            style={{ background: 'var(--hairline)' }}
          />
          <div
            aria-hidden="true"
            className="absolute left-0 h-[2px] bg-ink"
            style={{ width: `${shownDuration > 0 ? Math.min(100, (currentTime / shownDuration) * 100) : 0}%` }}
          />
          <input
            type="range"
            min={0}
            max={shownDuration || 100}
            step={0.1}
            value={currentTime}
            onChange={handleSeek}
            disabled={!audioUrl}
            aria-label="Seek"
            aria-valuetext={`${formatSeconds(currentTime)} of ${formatSeconds(shownDuration)}`}
            className="echo-seek relative w-full"
          />
        </div>
        <span className="w-10 shrink-0 text-xs tabular-nums text-muted">{formatSeconds(shownDuration)}</span>

        <button
          type="button"
          aria-label={`Playback speed ${playbackRate}x, change speed`}
          onClick={cycleSpeed}
          className={`${BTN} shrink-0 tabular-nums`}
        >
          {playbackRate}x
        </button>
        <button
          type="button"
          onClick={onOpenVoices}
          aria-label={`Voices, now ${mode === 'cinematic' ? 'Character voices' : 'Narrator'}`}
          className={`${BTN} shrink-0`}
        >
          <span className="hidden sm:inline">{mode === 'cinematic' ? 'Character voices' : 'Narrator'} · </span>
          Voice <span aria-hidden="true">▾</span>
        </button>
      </div>
    </div>
  );
};
