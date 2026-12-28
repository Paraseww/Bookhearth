'use client';

import React, { useRef, useState, useEffect } from 'react';
import { nextSpeed } from '@/lib/speeds';
import { Chapter } from '@/lib/types';
import { getAudioStreamUrl } from '@/lib/api';
import { publishTime } from '@/lib/playbackClock';
import type { Sleep } from '@/lib/useSleepTimer';
import { SleepButton } from './SleepButton';


import { clock, slideMs, timeLeft, voiceChip } from '@/lib/audioBar';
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
  notice?: string | readonly string[] | null;
  /** Seconds of the chapter made so far (the bar's length; seeking stops there); null: the audio's own length. */
  /** Tells the page the listening speed, so time-left lines follow it. */
  onRateChange?: (rate: number) => void;
  madeSeconds?: number | null;
  /** Skipping back past the start of the audio; true when handled (the voice starts earlier). */
  onBeforeStart?: () => boolean;
  /** Listening goes on: every few seconds while playing, and on pause and at the end. */
  onProgress?: (ended: boolean) => void;
  /** Start the next loaded audio at this second (Continue), then `onStartApplied`. */
  startAt?: number | null;
  onStartApplied?: () => void;
  /** Time left and the book's percent from where the reader is now; null hides the line. */
  progress?: { left: string; right: string; book: string; percent: number } | null;
  /** The chapter after this one (null at the book's end: no button), and opening it. */
  nextChapter?: { title: string } | null;
  onNextChapter?: () => void;
  /** On the shelf (the voice keeps playing there): "Book · Chapter", a button back to the reader. */
  shelfLabel?: string;
  onOpenReader?: () => void;
  sleep: Sleep;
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
  onRateChange,
  onBeforeStart,
  onProgress,
  startAt = null,
  progress = null,
  shelfLabel,
  onOpenReader,
  nextChapter,
  onNextChapter,
  onStartApplied,
  sleep,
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
    const nextRate = nextSpeed(playbackRate);
    setPlaybackRate(nextRate);
    onRateChange?.(nextRate);
    if (audioRef.current) {
      audioRef.current.playbackRate = nextRate;
    }
  };

  if (!currentChapter) return null;
  // While the chapter is still being made, the bar is as long as what is made so far.
  const shownDuration = madeSeconds ?? duration;

  const BTN =
    'rounded px-2 py-1 font-serif text-sm text-ink outline-offset-2 hover:bg-page focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]';
  const ICON_BTN =
    'flex h-9 w-9 items-center justify-center rounded-full text-ink outline-offset-2 hover:bg-page focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] disabled:opacity-40';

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

      {notice && notice.length > 0 && <TakingTurns lines={typeof notice === 'string' ? [notice] : notice} />}
      <div className="mx-auto max-w-4xl px-3 pb-2 pt-2 sm:px-6">
        {/* Row: what is playing | back 15, play, forward 15 | speed and voice. */}
        <div
          className={`grid items-center gap-3 sm:grid-cols-[1fr_auto_1fr] ${
            shelfLabel ? 'grid-cols-[minmax(0,1fr)_auto_auto]' : 'grid-cols-[auto_1fr]'
          }`}
        >
          {/* On phones only the shelf keeps it: there it is the way back to the reader. */}
          <div className={shelfLabel ? 'min-w-0' : 'hidden min-w-0 sm:block'}>
            {shelfLabel && onOpenReader ? (
              <button
                type="button"
                onClick={onOpenReader}
                title="Back to the chapter"
                className="block max-w-full text-left underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
              >
                <NowPlaying chapter={currentChapter.title} book={bookTitle} />
              </button>
            ) : (
              <NowPlaying chapter={currentChapter.title} book={bookTitle} />
            )}
          </div>
          <div className="flex items-center gap-3 sm:gap-4">
            <button type="button" aria-label="Back 15 seconds" onClick={() => skipTime(-15)} disabled={!audioUrl} className={ICON_BTN}>
              <SkipIcon forward={false} />
            </button>
            <button
              type="button"
              aria-label={isSynthesizing ? 'Preparing audio' : isPlaying ? (waiting ? 'Preparing audio, pause' : 'Pause') : 'Play'}
              aria-busy={isSynthesizing || waiting}
              onClick={onPlayPause}
              disabled={isSynthesizing}
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-ink text-paper outline-offset-2 hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] disabled:opacity-50"
            >
              {isSynthesizing || (isPlaying && waiting) ? (
                <span aria-hidden="true" className="text-sm">…</span>
              ) : isPlaying ? (
                <svg aria-hidden="true" width="14" height="16" viewBox="0 0 14 16" fill="currentColor"><rect x="1" y="1" width="4" height="14" rx="1" /><rect x="9" y="1" width="4" height="14" rx="1" /></svg>
              ) : (
                <svg aria-hidden="true" width="16" height="18" viewBox="0 0 16 18" fill="currentColor"><path d="M3 1.5l12 7.5-12 7.5z" /></svg>
              )}
            </button>
            <button type="button" aria-label="Forward 15 seconds" onClick={() => skipTime(15)} disabled={!audioUrl} className={ICON_BTN}>
              <SkipIcon forward />
            </button>
            {nextChapter && onNextChapter && (
              <button
                type="button"
                aria-label={`Next chapter: ${nextChapter.title}`}
                title={`Next: ${nextChapter.title}`}
                onClick={onNextChapter}
                className={ICON_BTN}
              >
                <NextIcon />
              </button>
            )}
          </div>
          <div className="flex items-center justify-end gap-1 sm:gap-2">
            <SleepButton sleep={sleep} />
            <button
              type="button"
              aria-label={`Playback speed ${playbackRate}x, change speed`}
              onClick={cycleSpeed}
              className={`${BTN} shrink-0 tabular-nums`}
            >
              {playbackRate}×
            </button>
            <button
              type="button"
              onClick={onOpenVoices}
              aria-label={`Voices, now ${mode === 'cinematic' ? 'Character voices' : 'Narrator'}`}
              className="shrink-0 rounded-full border border-hairline px-3 py-1 font-serif text-sm text-ink outline-offset-2 hover:bg-page focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)]"
            >
              {voiceChip(mode)}
            </button>
          </div>
        </div>

        {/* One seek line: time played, time left. */}
        <div className="mt-1.5 flex items-center gap-3">
          <span className="w-11 shrink-0 text-right text-xs tabular-nums text-muted">{audioUrl ? clock(currentTime) : clock(NaN)}</span>
          <div className="relative flex h-4 min-w-0 flex-1 items-center">
            <div aria-hidden="true" className="absolute inset-x-0 h-[2px] rounded" style={{ background: 'var(--hairline)' }} />
            <div
              aria-hidden="true"
              className="absolute left-0 h-[2px] rounded bg-accent"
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
          <span className="w-11 shrink-0 text-xs tabular-nums text-muted">{audioUrl ? timeLeft(currentTime, shownDuration) : clock(NaN)}</span>
        </div>

        {/* How long the book still takes, as one quiet line (user picked A, 2026-12-22); the chapter's time
            left is at the end of the seek line. Screen readers still hear the whole sentence. */}
        {progress && (
          <p
            data-reading-progress
            role="progressbar"
            aria-label="Share of the book read"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.min(100, Math.max(0, progress.percent))}
            aria-valuetext={`${progress.left}, ${progress.right}`}
            className="mt-0.5 truncate text-center text-[11px] italic leading-tight text-muted"
          >
            {progress.book}
          </p>
        )}
      </div>
    </div>
  );
};

/** What is playing: the chapter, and the book under it. A title too long for its space slides to show its end
 * while the pointer is on it, then back (user, 2026-12-22: no "…"). */
const NowPlaying: React.FC<{ chapter: string; book: string }> = ({ chapter, book }) => (
  <span className="echo-slide-group block min-w-0">
    <SlideText text={chapter} className="text-sm text-ink" />
    <SlideText text={book} className="text-xs italic text-muted" />
  </span>
);

/** One line of text, cut at its space's edge; when it doesn't fit it gets the distance and time to slide. */
const SlideText: React.FC<{ text: string; className: string }> = ({ text, className }) => {
  const box = useRef<HTMLSpanElement>(null);
  const inner = useRef<HTMLSpanElement>(null);
  const [distance, setDistance] = useState(0);
  useEffect(() => {
    const outer = box.current;
    const line = inner.current;
    if (!outer || !line) return;
    const measure = () => setDistance(Math.max(0, Math.ceil(line.scrollWidth - outer.clientWidth)));
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(outer);
    return () => watch.disconnect();
  }, [text]);
  const style = distance > 0
    ? ({ '--slide-x': `-${distance}px`, '--slide-ms': `${slideMs(distance) * 2 + 1600}ms` } as React.CSSProperties)
    : undefined;
  return (
    <span ref={box} title={distance > 0 ? text : undefined} className={`block overflow-hidden whitespace-nowrap ${className}`}>
      <span ref={inner} data-slides={distance > 0 ? '' : undefined} style={style} className="echo-slide inline-block">
        {text}
      </span>
    </span>
  );
};

/** Skip to the next chapter: a play triangle against a bar. */
const NextIcon: React.FC = () => (
  <svg aria-hidden="true" width="22" height="22" viewBox="0 0 22 22" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round">
    <path d="M5 5l9 6-9 6z" />
    <path d="M17 5v12" />
  </svg>
);

/** A round arrow with "15" inside, turning back or forward. */
const SkipIcon: React.FC<{ forward: boolean }> = ({ forward }) => (
  <svg aria-hidden="true" width="26" height="26" viewBox="-2 -4 24 26" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <path d="M5 3.5A8 8 0 1 0 15 3.5" />
    <path d={forward ? 'M15 3.5h3.5V0' : 'M5 3.5H1.5V0'} />
    <text x="10" y="14.5" fontSize="7" textAnchor="middle" fill="currentColor" stroke="none" fontFamily="'Gentium Book Plus', Georgia, serif">15</text>
  </svg>
);

/** How long each line of the note stays before the next one fades in. */
const TURN_MS = 3500;

/**
 * A short note above the controls; several lines take turns, fading in one after another ("Getting the character
 * voices ready…" / "About 2 more minutes. Thanks for being patient.", user 2026-12-21).
 */
const TakingTurns: React.FC<{ lines: readonly string[] }> = ({ lines }) => {
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    if (lines.length < 2) return;
    const timer = window.setInterval(() => setTurn((t) => t + 1), TURN_MS);
    return () => window.clearInterval(timer);
  }, [lines.length]);
  const line = lines[turn % lines.length];
  return (
    // Screen readers get all lines once (and again only when the time phrase changes), not every turn.
    <p className="mx-auto max-w-4xl px-3 pt-2 text-center text-xs italic text-muted sm:px-6">
      <span role="status" className="sr-only">{lines.join(' ')}</span>
      <span key={line} aria-hidden="true" className="echo-turn inline-block">
        {line}
      </span>
    </p>
  );
};
