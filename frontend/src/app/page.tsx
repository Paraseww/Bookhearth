'use client';

import { pollDelay, restNote, textChanged, type AgentState, type PlanRest } from '@/lib/agent';
import React, { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import {
  LAST_CHAPTER_KEY,
  latestEntry,
  parseLastChapters,
  recordChapter,
  resumeChapterId,
  shelfNote,
  continueLabel,
  displayAuthor,
  displayTitle,
  shelfStyles,
  authorPending,
  type LastChapters,
} from '@/lib/shelf';
import {
  SPOTS_KEY,
  forgetProgress,
  bookPercent,
  setListenSpot,
  setHereSpot,
  chapterSpot,
  nextChapterAfter,
  findPara,
  paraFraction,
  parseSpots,
  resumeSpot,
  readAgain,
  shelfOrder,
  ringProgress,
  hintWithProgress,
  listenStartAt,
  listeningSpot,
  snippetOf,
  type Spots,
} from '@/lib/reading';
import { progressFooter } from '@/lib/timeLeft';
import {
  addChapterNote,
  addHighlight,
  chapterHighlights,
  ownWriting,
  removeChapterNote,
  removeHighlight,
  updateChapterNote,
  updateHighlight,
} from '@/lib/highlights';
import type { ChapterBubble } from '@/lib/highlights';
import { playStart, savesReadingSpot, type SpotCandidate } from '@/lib/readingSpot';
import { nextSpeed } from '@/lib/speeds';
import { PACE_KEY, learnPace, parsePace, spokenWords } from '@/lib/summaryVoice';
import { usableSummary } from '@/lib/summaryResult';
import { bookEnding, earnedLastChapter, END_SEEN_KEY, forgetEnding, LAST_CHAPTER_SEEN_KEY, markEndingSeen, seenEnding } from '@/lib/bookEnd';
import { CHAPTER_READ_KEY, forgetChapters, parseChapterRead, readShares, recordRead, shareInChapter, tickChapters, tickedChapters, type ChapterRead } from '@/lib/tocProgress';
import { listenFromDecision, spokenStartMs, type Word } from '@/lib/readalong';
import {
  ListenStream,
  voicesWait as voicesWaitNote,
  createMediaSourceMedia,
  stillWaitingForVoices,
  voiceCarriesOn,
  supportsParts,
} from '@/lib/listenStream';
import { onTime } from '@/lib/playbackClock';
import { fromServer, mergeReading, SyncQueue, toServer, type BookReading, isFinished } from '@/lib/readingSync';
import { X, AlertCircle } from 'lucide-react';
import { ReaderNavbar } from '@/components/ReaderNavbar';
import { linkTarget, needsChapterText } from '@/lib/epubHtml';
import { ReaderCanvas } from '@/components/ReaderCanvas';
import { ReaderAudioRibbon } from '@/components/ReaderAudioRibbon';
import { EchoBookshelf } from '@/components/EchoBookshelf';
import { hasDraggedFiles, nextNarratedChapterId, showsPages } from '@/lib/books';
import { ReaderTocDrawer } from '@/components/ReaderTocDrawer';
import { ReaderNotesDrawer } from '@/components/ReaderNotesDrawer';
import { ReaderDisplayModal } from '@/components/ReaderDisplayModal';
import {
  DEFAULT_SETTINGS,
  SETTINGS_KEY,
  applyTheme,
  parseSavedSettings,
  type ReaderDisplaySettings,
} from '@/lib/settings';
import { VoicesPanel } from '@/components/VoicesPanel';
import { ProfileWindow, type Section } from '@/components/ProfileWindow';
import { EndStamps, StampNote } from '@/components/NewStamps';
import { comesFromABook } from '@/lib/achievements';
import type { ReaderTheme } from '@/lib/theme';
import { TourAgain, Welcome } from '@/components/Welcome';
import { useListenedTime } from '@/lib/useListenedTime';
import { useSleepTimer } from '@/lib/useSleepTimer';
import { useTitleBar } from '@/lib/useTitleBar';
import type { NoteItem } from '@/lib/profileBooks';
import { withFavourite, type Profile } from '@/lib/profile';
import { useOnline } from '@/lib/useOnline';
import { aiHint, aiInUse, aiName, withAiState } from '@/lib/ai';

import {
  BookMetadata,
  Chapter,
  VoiceInfo,
  ModelConfigResponse,
  StudySummary,
  ChapterFixResponse,
} from '@/lib/types';
import {
  getAiState,
  getAudioWords,
  getModelConfig,
  getProfile,
  seeAchievements,
  setFavourite,
  getVoices,
  listBooks,
  getBook,
  getChapter,
  deleteBook,
  startListening,
  getPart,
  fetchPartAudio,
  getSummary,
  getSavedSummary,
  synthesizeSummary,
  enhanceChapterLayout,
  focusAgent,
  getAgentState,
  getBookStatus,
  extractAgain,
  setAiRequiredHandler,
  syncReading,
  putReading,
  getEchoChoices,
  saveEchoChoices,
} from '@/lib/api';

const VOICE_KEY = 'echo_voice';
const DARK = '(prefers-color-scheme: dark)';
const windowsIsDark = () => window.matchMedia?.(DARK).matches ?? false;
/** Until the profile is loaded. It counts as saved: a failed load must not ask the reader who they are. */
const NO_PROFILE: Profile = { saved: true, name: '', avatar: 'fox', books_finished: 0, books_this_year: 0, listened_seconds: 0, daily_seconds: 0, new_achievements: [], rewards: [], favourites: [] };

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

const NO_NOTES: Record<string, string> = {};

const EMPTY_NOTES: ChapterBubble[] = [];

export default function Home() {
  // Navigation: 'library' or 'reader'
  const [currentView, setCurrentView] = useState<'library' | 'reader'>('library');

  // Book & Chapter state
  const [libraryBooks, setLibraryBooks] = useState<BookMetadata[]>([]);
  const [activeBook, setActiveBook] = useState<BookMetadata | null>(null);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [activeChapter, setActiveChapter] = useState<Chapter | null>(null);
  // Last opened chapter per book, kept in this browser only.
  const [lastChapters, setLastChapters] = useState<LastChapters>({});
  // Ticks and listening spots per book (this browser).
  const [spots, setSpots] = useState<Spots>({});
  // The open chapter's blocks as the reader shows them.
  const [shownParas, setShownParas] = useState<{ chapterId: string; paras: string[] } | null>(null);
  // Continue: the spot to scroll to (and glow), and the second to start that chapter's audio at.
  // `html`: a block of the chapter's own EPUB HTML (a contents link), so wait for that HTML before scrolling.
  const [goTo, setGoTo] = useState<{
    chapterId: string;
    para: number;
    snippet: string;
    key: number;
    html?: boolean;
    word?: number;
    /** A Continue jump: it saves no new reading spot. */
    resume?: boolean;
  } | null>(null);
  const [audioStart, setAudioStart] = useState<{ chapterId: string; seconds: number } | null>(null);
  const goToKey = useRef(0);
  // Read-along: the word timings of the loaded narration, and the block whose sentence is being spoken.
  const [readAlong, setReadAlong] = useState<{ audioUrl: string; chapterId: string; words: Word[] } | null>(null);
  const spokenBlock = useRef<{ chapterId: string; block: number; word: number } | null>(null);

  // Where the reader stopped, saved on the account too (readingSync): the browser copy shows at once, the account's
  // merged copy replaces it when it arrives, and every later change of a book is sent (one request per book at a time).
  const spotsRef = useRef<Spots>({});
  const lastChaptersRef = useRef<LastChapters>({});
  spotsRef.current = spots;
  lastChaptersRef.current = lastChapters;
  const sentReading = useRef<Record<string, string>>({});
  const [readingSynced, setReadingSynced] = useState(false);
  const applyReading = useCallback((books: Record<string, BookReading>) => {
    // The account's copy is merged with the browser's current one, not put in its place: a tick placed while the
    // answer was on its way is kept. What the account holds is remembered as sent, so such a change is sent again.
    const combined: Record<string, BookReading> = {};
    for (const [id, server] of Object.entries(books)) {
      combined[id] = mergeReading(server, toServer(spotsRef.current, lastChaptersRef.current, id));
      const held = fromServer({ [id]: server }, {}, {});
      sentReading.current[id] = JSON.stringify(toServer(held.spots, held.lastChapters, id));
    }
    const merged = fromServer(combined, spotsRef.current, lastChaptersRef.current);
    spotsRef.current = merged.spots;
    lastChaptersRef.current = merged.lastChapters;
    setSpots(merged.spots);
    setLastChapters(merged.lastChapters);
    try {
      localStorage.setItem(SPOTS_KEY, JSON.stringify(merged.spots));
      localStorage.setItem(LAST_CHAPTER_KEY, JSON.stringify(merged.lastChapters));
    } catch {
      // ignore storage failures
    }
  }, []);
  /** Books saved as finished since Echo opened: each asks once what it brought. */
  const finishedNow = useRef(new Set<string>());
  const onSavedReading = useCallback(
    (id: string, data: BookReading) => {
      applyReading({ [id]: data });
      if (!isFinished(data) || finishedNow.current.has(id)) return;
      finishedNow.current.add(id);
      getProfile().then(setProfile).catch(() => {});
    },
    [applyReading],
  );
  const readingQueue = useRef<SyncQueue | null>(null);
  if (!readingQueue.current) {
    readingQueue.current = new SyncQueue(putReading, onSavedReading);
  }

  const updateSpots = useCallback((change: (prev: Spots) => Spots) => {
    setSpots((prev) => {
      const next = change(prev);
      if (next !== prev) {
        try {
          localStorage.setItem(SPOTS_KEY, JSON.stringify(next));
        } catch {
          // ignore storage failures
        }
      }
      return next;
    });
  }, []);

  // Display Settings (Vision mode, font, size)
  const [displaySettings, setDisplaySettings] = useState<ReaderDisplaySettings>(DEFAULT_SETTINGS);

  // Audio Playback state
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  // New or no narration: the spoken block is unknown again until read-along reports one (more words of the same
  // session keep it).
  useEffect(() => {
    spokenBlock.current = null;
  }, [audioUrl]);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  // The listening session: the chapter's audio arriving in parts from `startBlock` (session time 0).
  const listening = useRef<{ stream: ListenStream; chapterId: string; startBlock: number; overrides: Record<string, string> } | null>(null);
  // Seconds made so far (the bar's length), and whether the voice waits for the next part.
  const [madeSeconds, setMadeSeconds] = useState<number | null>(null);
  const [streamWaiting, setStreamWaiting] = useState(false);
  // The session waits for the chapter's character voices (nothing is read meanwhile): the audio bar says so.
  const [voicesWait, setVoicesWait] = useState(false);
  // When the voices should be ready (ms clock time, from the server's estimate), and the seconds left now.
  const [voicesReadyAt, setVoicesReadyAt] = useState<number | null>(null);
  const [voicesLeft, setVoicesLeft] = useState<number | null>(null);
  const [voicesTotal, setVoicesTotal] = useState<number | null>(null);
  useEffect(() => {
    if (!voicesWait || voicesReadyAt == null) {
      setVoicesLeft(null);
      return;
    }
    const tick = () => setVoicesLeft(Math.round((voicesReadyAt - Date.now()) / 1000));
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [voicesWait, voicesReadyAt]);
  // The playing time (ms of the session), for the parts asked for and how far ahead they are buffered.
  const clockMs = useRef(0);
  useEffect(() => onTime((ms) => void (clockMs.current = ms)), []);
  // The block last reported as spoken (for time left while listening).
  const [listenBlock, setListenBlock] = useState<{ chapterId: string; block: number } | null>(null);
  // Quotes in the characters' own voices: the reader's account setting (on by default), read when the reader opens.
  const [characterVoices, setCharacterVoices] = useState(true);
  const playbackMode = 'narrator' as const;
  const [isSynthesizing, setIsSynthesizing] = useState<boolean>(false);

  // Configuration state
  const [modelConfig, setModelConfig] = useState<ModelConfigResponse | null>(null);
  // False until the first status answer (or failure), so the sign-in screen does not flash.
  const [configChecked, setConfigChecked] = useState(false);
  // Who is reading: name, avatar, books finished, time listened. Known (or not to be had) before the first screen shows.
  const [profile, setProfile] = useState<Profile>(NO_PROFILE);
  const [profileChecked, setProfileChecked] = useState(false);
  useEffect(() => {
    getProfile().then(setProfile).catch((e) => console.warn('Could not load the profile:', e)).finally(() => setProfileChecked(true));
  }, []);
  const [voices, setVoices] = useState<VoiceInfo[]>([]);
  const [selectedVoice, setSelectedVoice] = useState<string>('af_heart');

  // Drawers & Modals
  const [isTocOpen, setIsTocOpen] = useState(false);
  const [isDisplayModalOpen, setIsDisplayModalOpen] = useState(false);
  const [isNotesOpen, setIsNotesOpen] = useState(false);
  const [isVoicesOpen, setIsVoicesOpen] = useState(false);
  const [isProfileOpen, setIsProfileOpen] = useState(false);
  const online = useOnline();
  const [profileAt, setProfileAt] = useState<Section>('Profile');

  // Study Notes & Script Doctor
  const [chapterSummary, setChapterSummary] = useState<StudySummary | null>(null);
  const [isLoadingSummary, setIsLoadingSummary] = useState(false);
  // The summary read aloud, in its own player: it pauses the chapter voice and never moves the listening bookmark.
  const summaryAudio = useRef<HTMLAudioElement | null>(null);
  const summaryAudioFor = useRef<string | null>(null);
  const [summaryListen, setSummaryListen] = useState<'idle' | 'loading' | 'playing' | 'paused'>('idle');
  // Hours listened count only while a voice is heard: a chapter or a summary, not a wait for the next part.
  useListenedTime((isPlaying && !streamWaiting && !voicesWait) || summaryListen === 'playing', setProfile);
  const sleep = useSleepTimer((isPlaying && !streamWaiting && !voicesWait) || summaryListen === 'playing', () => {
    setIsPlaying(false);
    summaryAudio.current?.pause();
  });
  // The listening speed from the bar (1 = normal), so the time-left lines follow it.
  const [listenRate, setListenRate] = useState(1);
  // When each word of the summary is spoken, and where its audio is, for the highlight in the panel.
  const [summaryWords, setSummaryWords] = useState<Word[] | null>(null);
  const summaryClock = useCallback(() => (summaryAudio.current?.currentTime ?? 0) * 1000, []);
  // Some voice was already made since Echo opened, so it does not have to start first.
  const [voiceStarted, setVoiceStarted] = useState(false);
  useEffect(() => {
    if (isPlaying) setVoiceStarted(true);
  }, [isPlaying]);
  // The summary's own speed once the reader picks one; until then the bar's.
  const [summaryRate, setSummaryRate] = useState<number | null>(null);
  const summarySpeed = summaryRate ?? listenRate;
  useEffect(() => {
    const a = summaryAudio.current;
    if (a) a.defaultPlaybackRate = a.playbackRate = summarySpeed; // the default too: a new summary starts with it
  }, [summarySpeed]);
  const [summaryTime, setSummaryTime] = useState<{ t: number; d: number } | null>(null);
  const [useCleanScript, setUseCleanScript] = useState(false);
  const [isEnhancingLayout, setIsEnhancingLayout] = useState(false);
  // Fixes in progress, keyed `${chapterId}:${issueId}`, `${chapterId}:all`.
  const [fixingKeys, setFixingKeys] = useState<Set<string>>(new Set());

  // Inline error banner shown instead of browser alert dialogs
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const bookId = activeBook?.id ?? '';
  const activeChapterId = activeChapter?.id ?? null;

  // Latest ids, read by async callbacks to discard stale responses.
  const bookIdRef = useRef(bookId);
  const activeChapterIdRef = useRef<string | null>(activeChapterId);
  useEffect(() => {
    bookIdRef.current = bookId;
    activeChapterIdRef.current = activeChapterId;
  }, [bookId, activeChapterId]);

  const chaptersRef = useRef<Chapter[]>([]);
  useEffect(() => {
    chaptersRef.current = chapters;
  }, [chapters]);

  // Load the saved reading positions once.
  useEffect(() => {
    try {
      setLastChapters(parseLastChapters(localStorage.getItem(LAST_CHAPTER_KEY)));
      setSpots(parseSpots(localStorage.getItem(SPOTS_KEY)));
    } catch {
      // storage unavailable: shelf notes show "New"
    }
  }, []);

  // Every chapter open records the reading position, and reaching its start counts toward the book's share read.
  useEffect(() => {
    if (!bookId || !activeChapterId) return;
    const list = chaptersRef.current;
    if (!list.some((c) => c.id === activeChapterId)) return;
    setLastChapters((prev) => {
      const next = recordChapter(prev, bookId, list, activeChapterId);
      try {
        localStorage.setItem(LAST_CHAPTER_KEY, JSON.stringify(next));
      } catch {
        // ignore storage failures
      }
      return next;
    });
  }, [bookId, activeChapterId, updateSpots]);

  // How far the reader is shows on each cover (its progress ring), with the chapter and share on hover.
  const shelfProgress = useMemo(() => {
    const out: Record<string, number | 'done' | null> = {};
    for (const b of libraryBooks) out[b.id] = ringProgress(spots[b.id], lastChapters[b.id]);
    return out;
  }, [libraryBooks, spots, lastChapters]);
  const shelfHints = useMemo(() => {
    const out: Record<string, string> = {};
    for (const b of libraryBooks) {
      const hint = hintWithProgress(lastChapters[b.id] ? shelfNote(lastChapters[b.id]) : undefined, shelfProgress[b.id]);
      if (hint) out[b.id] = hint;
    }
    return out;
  }, [libraryBooks, lastChapters, shelfProgress]);

  const shelfOrderIds = useMemo(
    () => shelfOrder(libraryBooks.map((b) => b.id), spots, lastChapters),
    [libraryBooks, spots, lastChapters],
  );

  const continueBook = useMemo(() => {
    const id = latestEntry(lastChapters, libraryBooks.map((b) => b.book_id));
    const book = id ? libraryBooks.find((b) => b.book_id === id) : undefined;
    if (!book || !id) return null;
    return { book, label: continueLabel(lastChapters[id]) };
  }, [libraryBooks, lastChapters]);

  // Per-operation request sequence numbers. A response is applied only if its
  // sequence number is still the latest one for that operation.
  const openBookSeq = useRef(0);
  const synthSeq = useRef(0);
  const summarySeq = useRef(0);
  const scriptSeq = useRef(0);
  const enhanceInFlight = useRef<Set<string>>(new Set());

  // Initialize display settings & voice from localStorage, and fetch models/voices/library
  useEffect(() => {
    try {
      const saved = parseSavedSettings(localStorage.getItem(SETTINGS_KEY), windowsIsDark());
      setDisplaySettings(saved);
      applyTheme(saved.theme);
      const savedVoice = localStorage.getItem(VOICE_KEY);
      if (savedVoice) setSelectedVoice(savedVoice);
    } catch (e) {
      console.warn('Could not read saved settings:', e);
    }
  }, []);

  const stopListeningRef = useRef<() => void>(() => {});
  // The session startSession is making, until the server answers (a change meanwhile restarts it, never drops it).
  const startingSession = useRef<{
    seq: number;
    chapterId: string;
    block: number;
    word?: number;
    overrides: Record<string, string>;
  } | null>(null);

  // Books, AI status and voices. The shelf does not wait for the AI: how it really is comes right after (look, below).
  useEffect(() => {
    getModelConfig(true)
      .then(setModelConfig)
      .catch((e) => console.warn('Backend currently offline or unreachable:', e))
      .finally(() => setConfigChecked(true));

    getVoices()
      .then((v) => {
        setVoices(v);
        if (v.length > 0) {
          // Keep the current (saved) voice if the backend still offers it.
          setSelectedVoice((curr) => (v.some((voice) => voice.id === curr) ? curr : v[0].id));
        }
      })
      .catch((e) => console.warn('Could not load voices:', e));

    // Nothing is sent until the first sync.
    sentReading.current = {};
    setReadingSynced(false);
    readingQueue.current = new SyncQueue(putReading, onSavedReading);
    listBooks()
      .then((books) => {
        setLibraryBooks((prev) => {
          // Keep anything added locally (e.g. an upload that finished first).
          const known = new Set(books.map((b) => b.id));
          return [...prev.filter((b) => !known.has(b.id)), ...books];
        });
        // Where the reader stopped, merged with the copy saved on the account (another device, an earlier visit).
        const local: Record<string, BookReading> = {};
        for (const b of books) {
          if (spotsRef.current[b.id] || lastChaptersRef.current[b.id]) {
            local[b.id] = toServer(spotsRef.current, lastChaptersRef.current, b.id);
          }
        }
        return syncReading(local)
          .then(applyReading)
          .catch((e) => console.warn('Could not load saved reading places:', e))
          .finally(() => {
            setReadingSynced(true);
            getProfile().then(setProfile).catch(() => {}); // books finished before may have brought achievements
          });
      })
      .catch(() => {
        // Library listing is optional (older backends lack GET /api/books).
      });
  }, [applyReading, onSavedReading]);

  // Every change of where the reader stopped is saved on the account, per book (after the first sync).
  useEffect(() => {
    if (!readingSynced) return;
    const mine = new Set(libraryBooks.map((b) => b.id)); // never a deleted book
    const ids = new Set([...Object.keys(spots), ...Object.keys(lastChapters)]);
    for (const id of ids) {
      if (!mine.has(id)) continue;
      const data = toServer(spots, lastChapters, id);
      const json = JSON.stringify(data);
      if (sentReading.current[id] === json) continue;
      sentReading.current[id] = json;
      readingQueue.current?.push(id, data);
    }
  }, [spots, lastChapters, readingSynced, libraryBooks]);

  // Changes made offline are sent when the connection comes back.
  useEffect(() => {
    const retry = () => readingQueue.current?.flush();
    window.addEventListener('online', retry);
    window.addEventListener('focus', retry);
    return () => {
      window.removeEventListener('online', retry);
      window.removeEventListener('focus', retry);
    };
  }, []);

  // The AI reads each new book's cover for the author in the background: refresh the
  // shelf every 5 s while some author is still pending (for at most 2 minutes).
  const authorsPending = currentView === 'library' && authorPending(libraryBooks);
  useEffect(() => {
    if (!authorsPending) return;
    let tries = 0;
    const timer = setInterval(() => {
      tries += 1;
      if (tries > 24) {
        clearInterval(timer);
        return;
      }
      listBooks()
        .then((books) => {
          const fresh = new Map(books.map((b) => [b.id, b]));
          setLibraryBooks((prev) => prev.map((b) => {
            const f = fresh.get(b.id);
            return f && (f.author !== b.author || f.details_checked !== b.details_checked) ? { ...b, ...f } : b;
          }));
        })
        .catch(() => {
          // Try again on the next tick.
        });
    }, 5000);
    return () => clearInterval(timer);
  }, [authorsPending]);

  // Any request that finds the AI disconnected (signed out, account removed) brings the
  // sign-in screen back. The open book and chapter stay in state, so signing in resumes them.
  useEffect(() => {
    setAiRequiredHandler(() => {
      getModelConfig()
        .then(setModelConfig)
        .catch((e) => console.warn('Could not check the AI status:', e));
    });
    return () => setAiRequiredHandler(null);
  }, []);

  // Back at the gate: close the AI dialog and drop any "Choose your AI" error behind it.
  // The AI's button must never say "connected" when it is not: look every few seconds while Echo is on screen, and at
  // once when the reader comes back to it.
  useEffect(() => {
    const look = () => {
      if (document.visibilityState !== 'visible') return;
      getAiState()
        .then((now) => setModelConfig((c) => withAiState(c, now)))
        .catch(() => {}); // the next look tries again
    };
    if (configChecked) look();
    const timer = window.setInterval(look, 5000);
    window.addEventListener('focus', look);
    document.addEventListener('visibilitychange', look);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('focus', look);
      document.removeEventListener('visibilitychange', look);
    };
  }, [configChecked]);

  const isAiReady = Boolean(modelConfig?.configured || modelConfig?.set_up);
  useEffect(() => {
    if (isAiReady) return;
    setIsProfileOpen(false);
    setErrorMessage(null);
  }, [isAiReady]);

  // A new reader leaves the welcome with its last button, not at the moment their AI is ready.
  const [welcoming, setWelcoming] = useState(false);
  const newReader = configChecked && profileChecked && !isAiReady && !profile.saved;
  useEffect(() => {
    if (newReader) setWelcoming(true);
  }, [newReader]);
  const [tourOpen, setTourOpen] = useState(false);
  useTitleBar(displaySettings.theme, tourOpen || (configChecked && (isAiReady ? welcoming : profileChecked)));

  // "Same as Windows": the colours change with Windows while Echo is open.
  const { sameAsWindows } = displaySettings;
  useEffect(() => {
    const dark = window.matchMedia?.(DARK);
    if (!sameAsWindows || !dark) return;
    const follow = () => {
      const theme = dark.matches ? 'dark' : 'cream';
      setDisplaySettings((s) => ({ ...s, theme }));
      applyTheme(theme);
    };
    dark.addEventListener('change', follow);
    return () => dark.removeEventListener('change', follow);
  }, [sameAsWindows]);

  const handleUpdateDisplaySettings = (updated: ReaderDisplaySettings) => {
    setDisplaySettings(updated);
    applyTheme(updated.theme);
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(updated));
    } catch (e) {
      console.warn('Could not save settings:', e);
    }
  };

  /** Stops the listening session: its parts stop arriving. */
  const stopListening = () => {
    listening.current?.stream.cancel();
    listening.current = null;
    setMadeSeconds(null);
    setStreamWaiting(false);
    setVoicesWait(false);
  };

  stopListeningRef.current = stopListening;
  useEffect(() => () => stopListeningRef.current(), []);

  /** Discards in-flight chapter-scoped requests and resets per-chapter UI state. */
  const resetChapterState = () => {
    stopListening();
    synthSeq.current++;
    summarySeq.current++;
    scriptSeq.current++;
    setIsSynthesizing(false);
    setIsLoadingSummary(false);
    setAudioUrl(null);
    setIsPlaying(false);
    setChapterSummary(null);
    summaryAudio.current?.pause();
    summaryAudioFor.current = null;
    summaryFrom.current = null;
    setSummaryWords(null);
    setSummaryTime(null);
    setSummaryListen('idle');
  };

  // Real-time polling for background chapter extraction status
  useEffect(() => {
    if (currentView !== 'reader' || !bookId) return;

    let isMounted = true;
    const interval = setInterval(async () => {
      try {
        const res = await getBookStatus(bookId);
        if (!isMounted) return;

        setChapters((prev) => {
          let hasChange = false;
          const next = prev.map((ch) => {
            const serverStatus = res.chapters_status[ch.id];
            if (serverStatus && serverStatus !== ch.extraction_status) {
              hasChange = true;
              return { ...ch, extraction_status: serverStatus };
            }
            return ch;
          });
          return hasChange ? next : prev;
        });

        if (res.is_complete) {
          clearInterval(interval);
        }
      } catch {
        // Silent catch during page navigation
      }
    }, 3000);

    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, [currentView, bookId]);

  // Fetch the Docling layout for the active chapter once, de-duplicated across re-renders.
  // EPUB chapters are also loaded once for their own HTML (the book listing carries only their text).
  const needsEnhancement = needsChapterText(activeChapter, activeBook);
  useEffect(() => {
    if (!bookId || !activeChapterId || !needsEnhancement) {
      setIsEnhancingLayout(false);
      return;
    }
    setIsEnhancingLayout(true);

    const key = `${bookId}:${activeChapterId}`;
    if (enhanceInFlight.current.has(key)) return;
    enhanceInFlight.current.add(key);

    enhanceChapterLayout(bookId, activeChapterId)
      .then((res) => {
        if (bookIdRef.current !== bookId) return;
        const patch = (c: Chapter): Chapter =>
          c.id === activeChapterId
            ? {
                ...c,
                enhanced_layout_text: res.enhanced_layout_text,
                html_blocks: res.html_blocks ?? [],
                body_x_pt: res.body_x_pt ?? null,
                extraction_status: 'ready',
                issues: res.issues ?? [],
                fixes: res.fixes ?? [],
                too_short: Boolean(res.too_short),
              }
            : c;
        setChapters((prev) => prev.map(patch));
        setActiveChapter((curr) => (curr ? patch(curr) : curr));
      })
      .catch((err) => {
        console.warn('On-demand Docling enhancement failed, using base text:', err);
      })
      .finally(() => {
        enhanceInFlight.current.delete(key);
        // Only the request for the chapter on screen may clear the spinner.
        if (bookIdRef.current === bookId && activeChapterIdRef.current === activeChapterId) {
          setIsEnhancingLayout(false);
        }
      });
  }, [bookId, activeChapterId, needsEnhancement]);

  // Start the book agent for the chapter on screen (it prepares this chapter and the next one), then
  // follow its progress; when its layout or fix step has changed the text, load the text again.
  // Focusing again each time a chapter is opened moves it back to the front of the agent's queue.
  const isPlayingRef = useRef(isPlaying);
  useEffect(() => {
    isPlayingRef.current = isPlaying;
  }, [isPlaying]);
  const chapterReady = Boolean(activeChapter?.enhanced_layout_text);
  // The book listing carries each chapter's text but not its text size: ask once when a PDF chapter opens, so
  // pictures cut from its pages show their letters at the reader's size.
  const needsBodySize = Boolean(activeChapter && activeBook?.format !== 'epub' && activeChapter.body_x_pt == null);
  useEffect(() => {
    if (!bookId || !activeChapterId || !needsBodySize) return;
    let stopped = false;
    getChapter(bookId, activeChapterId)
      .then((c) => {
        if (stopped || bookIdRef.current !== bookId) return;
        const patch = (x: Chapter): Chapter => (x.id === activeChapterId ? { ...x, body_x_pt: c.body_x_pt ?? null } : x);
        setChapters((prev) => prev.map(patch));
        setActiveChapter((curr) => (curr ? patch(curr) : curr));
      })
      .catch(() => {
        // Without the size, pictures keep their old sizing.
      });
    return () => {
      stopped = true;
    };
  }, [bookId, activeChapterId, needsBodySize]);
  const [planRest, setPlanRest] = useState<{ chapterId: string; rest: PlanRest | null } | null>(null);
  const activeTextRef = useRef<string | undefined>(activeChapter?.enhanced_layout_text);
  useEffect(() => {
    activeTextRef.current = activeChapter?.enhanced_layout_text;
  }, [activeChapter?.enhanced_layout_text]);
  useEffect(() => {
    if (!bookId || !activeChapterId || !chapterReady) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let last: AgentState | null = null;

    const reloadText = () =>
      enhanceChapterLayout(bookId, activeChapterId)
        .then((res) => {
          if (stopped || bookIdRef.current !== bookId) return;
          const onScreen = activeChapterIdRef.current === activeChapterId;
          const changed = !onScreen || activeTextRef.current !== res.enhanced_layout_text;
          if (!changed) return;
          const patch = (c: Chapter): Chapter =>
            c.id === activeChapterId
              ? { ...c, enhanced_layout_text: res.enhanced_layout_text, html_blocks: res.html_blocks ?? [], body_x_pt: res.body_x_pt ?? null, issues: res.issues ?? [], fixes: res.fixes ?? [] }
              : c;
          setChapters((prev) => prev.map(patch));
          setActiveChapter((curr) => (curr ? patch(curr) : curr));
          // Audio and scripts made from the old text no longer match it (left alone while it plays).
          if (onScreen && !isPlayingRef.current) resetChapterState();
        })
        .catch((err) => console.warn('Reloading the fixed chapter text failed:', err));

    const follow = (state: AgentState) => {
      if (stopped) return;
      if (textChanged(last, state)) void reloadText();
      setPlanRest({ chapterId: activeChapterId, rest: state.resting ?? null });
      last = state;
      const delay = pollDelay(state);
      if (delay !== null) {
        timer = setTimeout(() => {
          getAgentState(bookId, activeChapterId).then(follow).catch(() => undefined);
        }, delay);
      }
    };

    focusAgent(bookId, activeChapterId)
      .then((state) => {
        // Steps that finished before we looked may have changed the text since it was loaded.
        if (state.steps.layout?.status === 'done' || state.steps.fix?.status === 'done') void reloadText();
        last = state;
        follow(state);
      })
      .catch((err) => console.warn('Starting the book agent failed:', err));
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, [bookId, activeChapterId, chapterReady]);

  const addToLibrary = (book: BookMetadata) => {
    setLibraryBooks((prev) => [book, ...prev.filter((b) => b.id !== book.id)]);
  };

  const showBook = (book: BookMetadata, bookChapters: Chapter[], resume = false, atChapter?: string, after = false) => {
    setActiveBook(book);
    setChapters(bookChapters);
    // Reopen the saved chapter when there is one; else the first real chapter, not the cover or contents page.
    const saved = resume ? lastChapters[book.book_id] : undefined;
    // `after`: the chapter was listened to its end, so the next one opens (the last one stays when there is none).
    const at = atChapter && after ? (nextChapterAfter(bookChapters, atChapter) ?? atChapter) : atChapter;
    const startId = at && bookChapters.some((c) => c.id === at) ? at : resumeChapterId(saved, bookChapters);
    setActiveChapter(bookChapters.find((c) => c.id === startId) ?? null);
  };

  // A dropped file must never be opened by the window itself (it would replace Echo): on every screen.
  // The shelf adds dropped books; anywhere else a drop does nothing.
  useEffect(() => {
    const stop = (e: DragEvent) => {
      if (hasDraggedFiles(e.dataTransfer?.types)) e.preventDefault();
    };
    window.addEventListener('dragover', stop);
    window.addEventListener('drop', stop);
    return () => {
      window.removeEventListener('dragover', stop);
      window.removeEventListener('drop', stop);
    };
  }, []);

  const handleUploadSuccess = (data: { metadata: BookMetadata; chapters: Chapter[] }, open = true) => {
    // Not on the shelf until now: anything still known about it is from before it was removed.
    if (readingSynced && !libraryBooks.some((b) => b.id === data.metadata.id)) forgetBook(data.metadata.id);
    if (!open) {
      addToLibrary(data.metadata); // several dropped books: each lands on the shelf, the reader stays there
      return;
    }
    openBookSeq.current++; // cancel any pending book open
    resetChapterState();
    setUseCleanScript(false);
    showBook(data.metadata, data.chapters || []);
    addToLibrary(data.metadata);
    setCurrentView('reader');
  };

  const handleSpokenBlock = useCallback(
    (block: number, word: number) => {
      if (activeChapterIdRef.current) spokenBlock.current = { chapterId: activeChapterIdRef.current, block, word };
    },
    [],
  );

  const handleParagraphs = useCallback((chapterId: string, paras: string[]) => {
    setShownParas({ chapterId, paras });
  }, []);

  // The open chapter's blocks, once the reader has shown them.
  const paras = shownParas && shownParas.chapterId === activeChapterId ? shownParas.paras : null;

  // This chapter's highlights in reading order, placed on the blocks as shown (Notes drawer and the page).
  // Places are counted in the text the reader shows in each block (reported by the reader).
  const [blockTexts, setBlockTexts] = useState<{ chapterId: string; texts: string[] } | null>(null);
  const handleBlockTexts = useCallback((chapterId: string, texts: string[]) => setBlockTexts({ chapterId, texts }), []);
  const shownTexts = blockTexts && blockTexts.chapterId === activeChapterId ? blockTexts.texts : null;
  const bookHighlights = spots[bookId]?.highlights;
  const pageHighlights = useMemo(
    () => (bookHighlights ?? []).filter((h) => h.chapter_id === activeChapterId),
    [bookHighlights, activeChapterId],
  );
  const chapterHighlightList = useMemo(
    () => (activeChapterId ? chapterHighlights(pageHighlights, activeChapterId, shownTexts ?? []) : []),
    [pageHighlights, activeChapterId, shownTexts],
  );

  // Time left and the book's share from where the reader is now: the audio position while this chapter plays, else
  // the newest spot in this chapter (the chapter's top when there is none yet).
  const readingProgress = useMemo(() => {
    if (!activeChapterId || chapters.length === 0) return null;
    if (isPlaying && listenBlock && listenBlock.chapterId === activeChapterId && paras && listenBlock.block < paras.length) {
      return progressFooter(chapters, activeChapterId, { fraction: paraFraction(paras, listenBlock.block), listening: true, rate: listenRate });
    }
    const now = chapterSpot(spots[bookId], activeChapterId)?.spot;
    let fraction = 0;
    if (now && now.chapter_id === activeChapterId && paras && paras.length > 0) {
      const shown = findPara(paras, now);
      if (shown != null) fraction = paraFraction(paras, shown);
    }
    // Always listening time: this line sits in the listening bar (it used to switch to reading speed when paused).
    return progressFooter(chapters, activeChapterId, { fraction, listening: true, rate: listenRate });
  }, [activeChapterId, chapters, isPlaying, listenBlock, spots, bookId, paras, listenRate]);

  // Where the reader is now while reading: the block at the top of the screen once the reader's scrolling stops (also
  // sent as the chapter closes, so the chapter is checked against this book, not against the open one). Not while
  // this chapter's audio plays: then the page follows the voice and the listening spot is where the reader is.
  const handleReadingSpot = (chapterId: string, c: SpotCandidate & { at: number }) => {
    if (!bookId || !chapters.some((ch) => ch.id === chapterId)) return;
    if (!savesReadingSpot(isPlaying ? (listening.current?.chapterId ?? activeChapterId) : null, chapterId)) return;
    const percent = bookPercent(chapters, chapterId, c.fraction);
    updateSpots((prev) =>
      // Stamped when the reader scrolled there, so a mark placed since stays newer (Continue goes to the newest).
      setHereSpot(prev, bookId, { chapter_id: chapterId, para: c.para, snippet: c.snippet, percent, at: c.at }),
    );
  };

  // The listening spot, from the spoken block (and word, when read-along knows it); else the session's start block.
  const handleListenProgress = (ended: boolean) => {
    const cur = listening.current;
    if (!bookId || !activeChapterId || !paras || paras.length === 0 || !cur || cur.chapterId !== activeChapterId) return;
    const spoken = spokenBlock.current;
    const known = spoken && spoken.chapterId === activeChapterId && spoken.block < paras.length ? spoken : null;
    const para = known ? known.block : ended ? paras.length - 1 : Math.min(cur.startBlock, paras.length - 1);
    setListenBlock({ chapterId: activeChapterId, block: para });
    updateSpots((prev) =>
      setListenSpot(prev, bookId, listeningSpot(chapters, activeChapterId, paras, para, known?.word, ended)),
    );
  };

  // Continue: open the book at the newest tick or listening spot (when there is one), else at the last chapter's top.
  const handleContinue = (book: BookMetadata) => {
    const target = resumeSpot(spots[book.id], lastChapters[book.id]);
    // Listened to the chapter's end: the next chapter opens at its top.
    const finished = target?.kind === 'audio' && !!target.spot.done;
    // Open first: switching chapters in the book already open clears the scroll target, which is set after it.
    void handleOpenBook(book, target?.spot.chapter_id, finished);
    if (target && !finished) {
      const { spot, kind } = target;
      // A listening spot also points at the word where the voice stopped.
      const word = kind === 'audio' ? spot.word : undefined;
      setGoTo({ chapterId: spot.chapter_id, para: spot.para, snippet: spot.snippet, key: ++goToKey.current, word, resume: true });
    } else {
      setGoTo(null);
    }
    // Where the voice starts is decided when play is pressed (playStart): the newest mark or listening spot.
    setAudioStart(null);
  };

  const glow = useMemo(() => {
    if (!goTo || !paras || goTo.chapterId !== activeChapterId) return null;
    if (goTo.html && !activeChapter?.html_blocks?.length) return null;
    const para = findPara(paras, goTo);
    if (para == null) return null;
    // The word's place only holds when the block was found where it was saved (the text did not move).
    return { para, key: goTo.key, resume: goTo.resume, ...(goTo.word !== undefined && para === goTo.para ? { word: goTo.word } : {}) };
  }, [goTo, paras, activeChapterId, activeChapter?.html_blocks]);

  const handleOpenBook = async (book: BookMetadata, atChapter?: string, after = false, fromStart = false) => {
    if (book.id === activeBook?.id && chapters.length > 0) {
      const target = fromStart
        ? (resumeChapterId(undefined, chapters) ?? undefined)
        : atChapter && after
          ? (nextChapterAfter(chapters, atChapter) ?? atChapter)
          : atChapter;
      const at = target ? chapters.find((c) => c.id === target) : undefined;
      if (at && at.id !== activeChapterId) handleSelectChapter(at);
      setCurrentView('reader');
      return;
    }

    const token = ++openBookSeq.current;
    resetChapterState();
    setUseCleanScript(false);
    showBook(book, []);
    setCurrentView('reader');

    try {
      const res = await getBook(book.id);
      if (token !== openBookSeq.current) return;
      showBook(res.book, res.chapters, !fromStart, atChapter, after);
      addToLibrary(res.book);
    } catch (err) {
      if (token !== openBookSeq.current) return;
      setErrorMessage(errorText(err, 'Could not open this book'));
      setActiveBook(null);
      setCurrentView('library');
    }
  };

  // Read again (a finished book): its place and progress are cleared on every device (highlights, notes and
  // summaries stay), and it opens at the first chapter.
  const handleReadAgain = (book: BookMetadata) => {
    const next = readAgain(spotsRef.current, lastChaptersRef.current, book.id);
    spotsRef.current = next.spots;
    lastChaptersRef.current = next.lastChapters;
    updateSpots(() => next.spots);
    setLastChapters(next.lastChapters);
    try {
      localStorage.setItem(LAST_CHAPTER_KEY, JSON.stringify(next.lastChapters));
    } catch {
      // ignore storage failures
    }
    setGoTo(null);
    setAudioStart(null);
    void handleOpenBook(book, undefined, false, true);
  };

  /** A book removed, or added while it is not on the shelf, starts as a new one (user, 2026-12-29): Echo knows a book by
   * its file, so its old chapter ticks and place came back with it. Highlights and notes stay unless the reader chose otherwise. */
  const forgetBook = (id: string, withNotes = false) => {
    const next = forgetProgress(spotsRef.current, lastChaptersRef.current, id, withNotes);
    spotsRef.current = next.spots;
    lastChaptersRef.current = next.lastChapters;
    updateSpots(() => next.spots);
    setLastChapters(next.lastChapters);
    delete sentReading.current[id]; // what stays is saved again when the book is back
    finishedNow.current.delete(id);
    setChapterRead((prev) => forgetChapters(prev, id));
    setLastChapterSeen((prev) => forgetEnding(prev, id));
    try {
      // From what is saved now: several books can be added in one go.
      localStorage.setItem(LAST_CHAPTER_KEY, JSON.stringify(next.lastChapters));
      localStorage.setItem(CHAPTER_READ_KEY, JSON.stringify(forgetChapters(parseChapterRead(localStorage.getItem(CHAPTER_READ_KEY)), id)));
      localStorage.setItem(LAST_CHAPTER_SEEN_KEY, forgetEnding(localStorage.getItem(LAST_CHAPTER_SEEN_KEY), id));
      localStorage.setItem(END_SEEN_KEY, forgetEnding(localStorage.getItem(END_SEEN_KEY), id));
    } catch {
      // ignore storage failures
    }
  };

  const handleDeleteBook = async (book: BookMetadata, withNotes: boolean) => {
    await deleteBook(book.id);
    forgetBook(book.id, withNotes);
    setLibraryBooks((prev) => prev.filter((b) => b.id !== book.id));
    if (book.id === bookIdRef.current) {
      openBookSeq.current++; // cancel a pending open of this book
      resetChapterState();
      setActiveBook(null);
      setChapters([]);
      setActiveChapter(null);
    }
  };

  // The bar's next-chapter button (user, 2026-12-22): opens the chapter after this one; listening carries on there.
  const nextChapterId = activeChapterId ? nextChapterAfter(chapters, activeChapterId) : null;
  const nextChapter = nextChapterId ? (chapters.find((c) => c.id === nextChapterId) ?? null) : null;
  const [playNext, setPlayNext] = useState<string | null>(null);
  const handleNextChapter = () => {
    if (!nextChapter) return;
    setPlayNext(isPlaying ? nextChapter.id : null);
    handleSelectChapter(nextChapter);
  };
  useEffect(() => {
    if (!playNext || playNext !== activeChapterId || !paras || paras.length === 0 || audioUrl || isSynthesizing) return;
    setPlayNext(null);
    handlePlayPause(); // the next chapter's voice starts at its top
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playNext, activeChapterId, paras, audioUrl, isSynthesizing]);

  // What each chapter has really been read or listened to (user, 2026-12-22): every saved reading or listening
  // spot moves its own chapter's furthest point; chapters skipped over stay unread. Kept on this device.
  const [chapterRead, setChapterRead] = useState<ChapterRead>({});
  useEffect(() => {
    try {
      setChapterRead(parseChapterRead(window.localStorage.getItem(CHAPTER_READ_KEY)));
    } catch {
      /* private mode: starts empty */
    }
  }, []);
  /** Chapters read somewhere else, marked by hand in the chapter list (user, 2026-12-28). */
  const handleTickChapters = (chapterIds: string[], on: boolean) => {
    if (!bookId) return;
    const next = tickChapters(chapterRead, bookId, chapterIds, on);
    setChapterRead(next);
    try {
      window.localStorage.setItem(CHAPTER_READ_KEY, JSON.stringify(next));
    } catch {
      /* private mode: until Echo closes */
    }
  };
  const hereSpot = bookId ? spots[bookId]?.here : undefined;
  const audioSpot = bookId ? spots[bookId]?.audio : undefined;
  useEffect(() => {
    if (!bookId || chapters.length === 0) return;
    setChapterRead((prev) => {
      let next = prev;
      for (const spot of [hereSpot, audioSpot]) {
        if (!spot) continue;
        const share = spot.done ? 1 : shareInChapter(chapters, spot.chapter_id, spot.percent);
        if (share !== null) next = recordRead(next, bookId, spot.chapter_id, share, spot.at);
      }
      if (next !== prev) {
        try {
          window.localStorage.setItem(CHAPTER_READ_KEY, JSON.stringify(next));
        } catch {
          /* private mode */
        }
      }
      return next;
    });
  }, [bookId, chapters, hereSpot, audioSpot]);

  // "The End" after the book's last real chapter; its words fade in only the first time (user, 2026-12-22).
  // Not while the chapter is still being prepared: nothing has been read yet (user, 2026-12-26).
  const endingInfo = activeChapterId && !needsEnhancement ? bookEnding(chapters, activeChapterId) : null;
  const [endSeenBefore, setEndSeenBefore] = useState<{ chapterId: string; seen: boolean } | null>(null);
  useEffect(() => {
    if (!endingInfo || !bookId || !activeChapterId || endSeenBefore?.chapterId === activeChapterId) return;
    let raw: string | null = null;
    try {
      raw = window.localStorage.getItem(END_SEEN_KEY);
      window.localStorage.setItem(END_SEEN_KEY, markEndingSeen(raw, bookId));
    } catch {
      /* private mode: the words just fade in again */
    }
    setEndSeenBefore({ chapterId: activeChapterId, seen: seenEnding(raw, bookId) });
  }, [endingInfo, bookId, activeChapterId, endSeenBefore]);
  // A book just finished on this page brings its stamps to "The End"; every other new stamp waits in a small note.
  const [endStamps, setEndStamps] = useState<{ bookId: string; ids: string[] } | null>(null);
  const atTheEnd = currentView === 'reader' && !!endingInfo && !!bookId && finishedNow.current.has(bookId);
  const newStamps = profile.new_achievements;
  useEffect(() => {
    const ids = newStamps.filter(comesFromABook);
    if (!atTheEnd || !bookId || ids.length === 0) return;
    setEndStamps((was) => ({ bookId, ids: was?.bookId === bookId ? [...new Set([...was.ids, ...ids])] : ids }));
    seeAchievements(ids).then(setProfile).catch(() => {});
  }, [atTheEnd, bookId, newStamps]);
  const noteStamps = atTheEnd ? newStamps.filter((id) => !comesFromABook(id)) : newStamps;
  const ending =
    endingInfo && activeBook
      ? {
          title: displayTitle(activeBook.title),
          ...endingInfo,
          firstTime: endSeenBefore?.chapterId === activeChapterId ? !endSeenBefore.seen : false,
          stamps: endStamps?.bookId === bookId ? <EndStamps ids={endStamps.ids} profile={profile} onProfile={setProfile} /> : null,
        }
      : null;

  // The last chapter's opening lights up once per book, for a reader who really read their way there (user, 2026-12-26).
  const [lastChapterSeen, setLastChapterSeen] = useState<string | null>(null);
  useEffect(() => {
    try {
      setLastChapterSeen(window.localStorage.getItem(LAST_CHAPTER_SEEN_KEY));
    } catch {
      /* private mode: once per visit */
    }
  }, []);
  const lastChapterSurprise = Boolean(
    endingInfo && bookId && !seenEnding(lastChapterSeen, bookId) && activeChapterId &&
      earnedLastChapter(chapters, activeChapterId, readShares(chapterRead, bookId, chapters, spots[bookId]?.restart)),
  );
  const handleLastChapterPlayed = () => {
    if (!bookId) return;
    const next = markEndingSeen(lastChapterSeen, bookId);
    setLastChapterSeen(next);
    try {
      window.localStorage.setItem(LAST_CHAPTER_SEEN_KEY, next);
    } catch {
      /* private mode */
    }
  };

  const handleSelectChapter = (chapter: Chapter) => {
    if (chapter.id === activeChapterId) return;
    resetChapterState();
    setUseCleanScript(false);
    setActiveChapter(chapter);
    // Another chapter: the Continue spot and its audio second no longer apply.
    setGoTo(null);
    setAudioStart(null);
  };

  // Back to the shelf: the voice keeps playing there (the audio bar stays mounted across views, so the streamed
  // session's player is never replaced: that was "Audio playback failed" after Continue). The spot is saved.
  const handleBackToShelf = () => {
    if (listening.current) handleListenProgress(false);
    setCurrentView('library');
  };

  // Another narrator voice (user, 2026-12-16): listening carries on in the new voice from the sentence it was on;
  // paused, Play later resumes there.
  const handleVoiceChange = (voiceId: string) => {
    const cur = listening.current;
    // A session another change just started (its first part not made yet) counts as playing: it carries on too.
    const start = startingSession.current;
    const starting = start && start.seq === synthSeq.current ? start : null;
    const carryOn = voiceCarriesOn({ chapterId: activeChapterId, playing: isPlaying, hasAudio: !!audioUrl, session: cur, starting });
    const spoken = spokenBlock.current;
    const here = starting
      ? { block: starting.block, word: starting.word }
      : cur && spoken && spoken.chapterId === activeChapterId ? { block: spoken.block, word: spoken.word } : savedStart();
    const overrides = (cur ?? starting)?.overrides ?? {};
    if (cur) handleListenProgress(false); // saved before the session goes
    setSelectedVoice(voiceId);
    try {
      localStorage.setItem(VOICE_KEY, voiceId);
    } catch {
      // ignore storage failures
    }
    // The current track was rendered with the old voice.
    stopListening();
    synthSeq.current++;
    setIsSynthesizing(false);
    setAudioUrl(null);
    setIsPlaying(false);
    if (carryOn) void startSession(here.block, playbackMode, overrides, here.word, voiceId);
  };
  // The newest render's handler and narrator: what an awaited change (the Character voices save) must use, not the
  // ones of the render it started in.
  const voiceChangeRef = useRef(handleVoiceChange);
  voiceChangeRef.current = handleVoiceChange;
  const selectedVoiceRef = useRef(selectedVoice);
  selectedVoiceRef.current = selectedVoice;

  /**
   * Runs a fix request for one chapter and patches that chapter with the result.
   * The text changed, so for the chapter on screen the old audio and summary go too.
   */
  const runFix = async (
    chapterId: string,
    key: string,
    call: () => Promise<ChapterFixResponse>
  ): Promise<ChapterFixResponse | null> => {
    const fullKey = `${chapterId}:${key}`;
    const forBook = bookId;
    setFixingKeys((prev) => new Set(prev).add(fullKey));
    try {
      const res = await call();
      if (bookIdRef.current !== forBook) return null;
      const patch = (c: Chapter): Chapter =>
        c.id === chapterId
          ? {
              ...c,
              enhanced_layout_text: res.enhanced_layout_text,
              clean_script: res.clean_script ?? null,
              issues: res.issues ?? [],
              fixes: res.fixes ?? [],
              too_short: Boolean(res.too_short),
            }
          : c;
      setChapters((prev) => prev.map(patch));
      setActiveChapter((curr) => (curr ? patch(curr) : curr));
      if (chapterId === activeChapterIdRef.current) {
        resetChapterState();
        setUseCleanScript(false);
      }
      if (res.fix_error) setErrorMessage(res.fix_error);
      return res;
    } catch (err) {
      const message = errorText(err, 'Could not fix this');
      if (message === 'Connect AI to fix this.') setIsProfileOpen(true);
      else setErrorMessage(message);
      return null;
    } finally {
      setFixingKeys((prev) => {
        const next = new Set(prev);
        next.delete(fullKey);
        return next;
      });
    }
  };

  // The background effect below calls the latest runFix without re-running on every render.
  const runFixRef = useRef(runFix);
  useEffect(() => {
    runFixRef.current = runFix;
  });


  // Part of a chapter could not be read: Echo reads its pages again by itself, once per chapter.
  const extractTried = useRef<Set<string>>(new Set());
  const missingText = Boolean(activeChapter?.too_short);
  useEffect(() => {
    if (!bookId || !activeChapterId || !missingText) return;
    const key = `${bookId}:${activeChapterId}`;
    if (extractTried.current.has(key)) return;
    extractTried.current.add(key);
    const b = bookId;
    const chapterId = activeChapterId;
    void runFixRef.current(chapterId, 'extract', () => extractAgain(b, chapterId));
  }, [bookId, activeChapterId, missingText]);


  // A listening session from block `block` (at the sentence holding character `word` of it, when given): the voice
  // starts as soon as its first part is made. `voice`: a narrator just chosen, before its state has settled.
  const startSession = async (
    block: number,
    mode: 'narrator' | 'cinematic',
    overrides: Record<string, string> = {},
    word?: number,
    voice?: string,
  ) => {
    if (!bookId || !activeChapter) return;
    const chapterId = activeChapter.id;
    const seq = ++synthSeq.current;
    startingSession.current = { seq, chapterId, block, word, overrides };
    stopListening();
    setAudioUrl(null);
    setAudioStart(null);
    setIsSynthesizing(true);
    try {
      const res = await startListening(bookId, chapterId, {
        voice: voice ?? selectedVoice,
        mode,
        voice_overrides: overrides,
        ...listenStartAt(paras ?? [], block, word),
        next_chapter_id: mode === 'narrator' ? nextNarratedChapterId(chapters, chapterId) : null,
      });
      if (startingSession.current?.seq === seq) startingSession.current = null;
      if (seq !== synthSeq.current || chapterId !== activeChapterIdRef.current) return;
      const media = supportsParts() ? createMediaSourceMedia(() => clockMs.current / 1000) : null;
      const stream = new ListenStream(res.session_id, {
        getPart: (n, heardMs) => getPart(res.session_id, n, heardMs),
        fetchAudio: fetchPartAudio,
        heardMs: () => clockMs.current,
        media,
      });
      listening.current = { stream, chapterId, startBlock: block, overrides };
      let waitingForVoices = !!res.waiting_for_voices;
      setVoicesReadyAt(res.voices_eta_s != null ? Date.now() + res.voices_eta_s * 1000 : null);
      setVoicesTotal(res.voices_eta_s ?? null);
      setVoicesWait(waitingForVoices);
      const mine = () => listening.current?.stream === stream;
      let words: Word[] = [];
      stream.onWords((all) => {
        if (!mine()) return;
        words = all;
        setMadeSeconds(stream.madeUntilMs() / 1000);
        if (stream.url()) setReadAlong({ audioUrl: stream.url(), chapterId, words: all });
      });
      stream.onState((state) => {
        if (!mine()) return;
        setStreamWaiting(state === 'waiting');
        waitingForVoices = stillWaitingForVoices(waitingForVoices, state);
        setVoicesWait(waitingForVoices);
        if (state === 'playing' || state === 'done') setIsSynthesizing(false);
        if (state === 'done' && !media) {
          // No MediaSource here: the parts joined play once all are made.
          setAudioUrl(stream.url());
          setReadAlong({ audioUrl: stream.url(), chapterId, words });
          setIsPlaying(true);
        } else if (state === 'error' || state === 'gone') {
          // Play starts again from the listening spot (the spoken block).
          setIsSynthesizing(false);
          if (state === 'error') setErrorMessage('Speech synthesis failed');
          stopListening();
          setAudioUrl(null);
        }
      });
      setListenBlock({ chapterId, block });
      if (media) {
        setAudioUrl(stream.url());
        setIsPlaying(true);
      }
    } catch (err) {
      if (startingSession.current?.seq === seq) startingSession.current = null;
      if (seq !== synthSeq.current) return;
      setErrorMessage(errorText(err, mode === 'cinematic' ? 'Character voices failed to play' : 'Speech synthesis failed'));
      setIsSynthesizing(false);
    }
  };

  // Play starts where listening stopped in this chapter (its block found again, at the sentence the voice was on),
  // else at the chapter's start.
  const savedStart = (): { block: number; word?: number } => {
    const at = activeChapterId ? playStart(spotsRef.current[bookId], activeChapterId) : null;
    const block = at && paras ? findPara(paras, at) : null;
    if (block === null || !at) return { block: 0 };
    // The word offset belongs to the saved block's text: only used when the block is the same one.
    return block === at.para && at.word !== undefined ? { block, word: at.word } : { block };
  };

  // Listen from here (user, 2026-12-06): the voice reads from the start of the chosen block. Inside the audio made so
  // far it jumps there; before the session's start, or past what is made, a new session starts at the block.
  const handleListenFrom = (para: number, word?: number, ms?: number | null) => {
    if (!activeChapterId || !paras || para >= paras.length) return;
    const cur = listening.current;
    if (!audioUrl || !cur || cur.chapterId !== activeChapterId) {
      void startSession(para, playbackMode, cur?.overrides, word);
      return;
    }
    if (word !== undefined) {
      // A tapped line: exactly there when it is made, else a new session that begins with it.
      if (ms == null) void startSession(para, playbackMode, cur.overrides, word);
      else {
        setAudioStart({ chapterId: activeChapterId, seconds: Math.max(0.01, ms / 1000 + 0.001) });
        setIsPlaying(true);
      }
      return;
    }
    const words = readAlong && readAlong.audioUrl === audioUrl && readAlong.chapterId === activeChapterId ? readAlong.words : [];
    const d = listenFromDecision(words, paras, para, { startBlock: cur.startBlock, madeUntilMs: cur.stream.madeUntilMs() });
    if ('newSession' in d) {
      void startSession(para, playbackMode, cur.overrides);
      return;
    }
    setAudioStart({ chapterId: activeChapterId, seconds: Math.max(0.01, d.seekMs / 1000) });
    setIsPlaying(true);
  };

  // Skipping back past the session's start: a new session at the block before it (true: handled here).
  const handleBeforeStart = () => {
    const cur = listening.current;
    if (!cur || cur.chapterId !== activeChapterId || cur.startBlock === 0) return false;
    void startSession(cur.startBlock - 1, playbackMode, cur.overrides);
    return true;
  };

  // Character voices on or off: saved on the account (Play reads it), and a playing voice carries on from its word.
  const handleCharacterVoices = async (on: boolean) => {
    setCharacterVoices(on);
    try {
      await saveEchoChoices({ character_voices: on });
    } catch {
      setCharacterVoices(!on);
      return;
    }
    // Turned on: the agent casts the open chapter now (it was skipped while off); the voices join when ready.
    if (on && bookId && activeChapter) void focusAgent(bookId, activeChapter.id).catch(() => {});
    voiceChangeRef.current(selectedVoiceRef.current);
  };

  useEffect(() => {
    if (currentView !== 'reader' && !isProfileOpen) return;
    getEchoChoices().then((c) => setCharacterVoices(c.character_voices)).catch(() => {});
  }, [currentView, isProfileOpen]);

  const handlePlayPause = () => {
    if (!audioUrl) {
      if (!isSynthesizing) {
        const at = savedStart();
        void startSession(at.block, playbackMode, {}, at.word);
      }
    } else {
      setIsPlaying((p) => !p);
    }
  };

  // A summary made before shows at once (no AI).
  useEffect(() => {
    if (!bookId || !activeChapterId) return;
    const seq = summarySeq.current;
    const chapterId = activeChapterId;
    getSavedSummary(bookId, chapterId)
      .then((saved) => {
        if (!saved || seq !== summarySeq.current || chapterId !== activeChapterIdRef.current) return;
        setChapterSummary((now) => now ?? saved);
      })
      .catch(() => {});
  }, [bookId, activeChapterId]);

  // The chapter voice starting pauses the summary.
  useEffect(() => {
    if (isPlaying && summaryListen === 'playing') summaryAudio.current?.pause();
  }, [isPlaying, summaryListen]);

  /** A line of the summary was tapped: the voice goes there, now or as soon as it is prepared. */
  const summaryFrom = useRef<{ from: number; page: string[] } | null>(null);
  const goToSummaryLine = (words: Word[] | null) => {
    const a = summaryAudio.current;
    const line = summaryFrom.current;
    summaryFrom.current = null;
    const ms = line && words ? spokenStartMs(words, line.page, line.from) : null;
    if (a && ms !== null) a.currentTime = ms / 1000 + 0.001;
  };
  const handleListenSummaryFrom = (from: number, page: string[]) => {
    summaryFrom.current = { from, page };
    if (summaryListen === 'loading') return; // it starts there once the voice is ready
    if (summaryListen === 'playing') goToSummaryLine(summaryWords);
    else void handleListenSummary();
  };
  /** The playing line was moved by hand. */
  const handleSeekSummary = (seconds: number) => {
    const a = summaryAudio.current;
    if (!a) return;
    a.currentTime = seconds;
    setSummaryListen((s) => (s === 'idle' ? 'paused' : s));
  };

  /** The summary's voice file is going: the next listen asks for it again. The chapter's voice plays from its own copy. */
  const forgetSummaryVoice = () => {
    const a = summaryAudio.current;
    a?.pause();
    a?.removeAttribute('src');
    summaryAudioFor.current = null;
    setSummaryListen((s) => (s === 'loading' ? s : 'idle'));
  };

  const handleListenSummary = async () => {
    const a = summaryAudio.current;
    if (!a || !bookId || !activeChapterId) return;
    if (summaryListen === 'playing') {
      a.pause();
      return;
    }
    setIsPlaying(false);
    if (summaryAudioFor.current === activeChapterId && a.src) {
      goToSummaryLine(summaryWords);
      void a.play().catch(() => setSummaryListen('paused'));
      return;
    }
    const chapterId = activeChapterId;
    const seq = summarySeq.current;
    setSummaryListen('loading');
    const asked = performance.now();
    try {
      const res = await synthesizeSummary(bookId, chapterId, selectedVoice);
      const took = (performance.now() - asked) / 1000;
      if (seq !== summarySeq.current || chapterId !== activeChapterIdRef.current) return;
      if (!res.cached) setVoiceStarted(true);
      if (chapterSummary && !res.cached) {
        try {
          localStorage.setItem(PACE_KEY, String(learnPace(parsePace(localStorage.getItem(PACE_KEY)), spokenWords(chapterSummary), took, !voiceStarted)));
        } catch {} // only the next estimate would be better
      }
      const spoken = res.words_url ? await getAudioWords(res.words_url).catch(() => null) : null; // null: read without the highlight
      if (seq !== summarySeq.current || chapterId !== activeChapterIdRef.current) return;
      setSummaryWords(spoken);
      summaryAudioFor.current = chapterId;
      a.src = res.audio_url;
      a.defaultPlaybackRate = a.playbackRate = summarySpeed;
      goToSummaryLine(spoken);
      await a.play();
    } catch (err) {
      if (seq !== summarySeq.current) return;
      summaryFrom.current = null;
      setSummaryListen('idle');
      setErrorMessage(errorText(err, 'The summary could not be read aloud'));
    }
  };

  const handleGenerateSummary = async () => {
    if (!bookId || !activeChapter) return;
    const chapterId = activeChapter.id;
    const seq = ++summarySeq.current;

    setIsLoadingSummary(true);
    try {
      const res = usableSummary(await getSummary(bookId, chapterId));
      if (seq !== summarySeq.current || chapterId !== activeChapterIdRef.current) return;
      setChapterSummary(res);
    } catch (err) {
      if (seq !== summarySeq.current) return;
      setErrorMessage(errorText(err, 'Failed to generate summary'));
    } finally {
      if (seq === summarySeq.current) setIsLoadingSummary(false);
    }
  };

  // The gate comes first: nothing else shows until an AI is chosen.
  if (!configChecked || (!isAiReady && !profileChecked)) return <div className="min-h-screen" />;
  const tourColours = {
    theme: displaySettings.theme,
    onPick: (theme: ReaderTheme) => handleUpdateDisplaySettings({ ...displaySettings, theme, sameAsWindows: false }),
  };
  if (!isAiReady || welcoming) {
    return (
      <Welcome
        profile={profile}
        onProfile={setProfile}
        config={modelConfig}
        onConfigUpdated={setModelConfig}
        ready={isAiReady}
        onShelf={() => setWelcoming(false)}
        colours={tourColours}
      />
    );
  }

  /** A click on the star: shown at once, then saved (and put back when it could not be). */
  const handleFavourite = (id: string, on: boolean) => {
    const show = (value: boolean) => setProfile((p) => ({ ...p, favourites: withFavourite(p.favourites, id, value) }));
    show(on);
    setFavourite(id, on).then(setProfile).catch(() => show(!on));
  };
  const coverStyles = shelfStyles(libraryBooks.map((b) => b.book_id));
  const profileBooks = libraryBooks.map((b, i) => ({ id: b.id, title: displayTitle(b.title), author: displayAuthor(b.author), colour: coverStyles[i].bg }));
  const favouriteBooks = profile.favourites.flatMap((id) =>
    profileBooks.filter((b) => b.id === id).map((b) => ({ ...b, progress: shelfProgress[id] ?? null })),
  );
  const nowId = continueBook && shelfProgress[continueBook.book.id] !== 'done' ? continueBook.book.id : null;
  const nowBook = profileBooks.find((b) => b.id === nowId);
  const readingNow = nowBook ? { ...nowBook, percent: resumeSpot(spots[nowBook.id], lastChapters[nowBook.id])?.spot.percent ?? 0 } : null;
  const handleOpenFavourite = (id: string) => {
    const book = libraryBooks.find((b) => b.id === id);
    if (!book || (currentView === 'reader' && book.id === activeBook?.id)) return; // already open: stay where the reader is
    if (listening.current) handleListenProgress(false);
    handleContinue(book);
  };

  const handleOpenNote = (id: string, note: NoteItem) => {
    const book = libraryBooks.find((b) => b.id === id);
    if (!book) return;
    if (listening.current) handleListenProgress(false);
    void handleOpenBook(book, note.chapterId);
    setGoTo(note.para === null ? null : { chapterId: note.chapterId, para: note.para, snippet: '', key: ++goToKey.current });
    setAudioStart(null);
  };

  const profileButton = {
    onOpen: () => {
      setProfileAt('Profile');
      setIsProfileOpen(true);
    },
    avatar: profile.avatar,
    onOpenAi: () => {
      setProfileAt('AI models');
      setIsProfileOpen(true);
    },
    label: profile.name || 'Your profile',
    ai: aiInUse(modelConfig),
    hint: aiHint(modelConfig, online),
    quiet: isProfileOpen,
  };

  // No background on the frame: the body shows the page colour (the shelf draws its window light over it).
  return (
    <div className={`min-h-screen flex flex-col transition-colors duration-200 text-ink`}>
      {errorMessage && (
        <div
          role="alert"
          className="fixed top-3 left-1/2 -translate-x-1/2 z-[60] w-[calc(100%-2rem)] max-w-xl flex items-start gap-2.5 px-4 py-3 rounded border border-ink bg-paper text-ink text-xs font-sans"
        >
          <AlertCircle className="w-4 h-4 text-ink shrink-0 mt-0.5" aria-hidden="true" />
          <p className="flex-1 leading-relaxed break-words">{errorMessage}</p>
          <button
            type="button"
            onClick={() => setErrorMessage(null)}
            aria-label="Dismiss error"
            className="p-0.5 rounded text-ink hover:bg-page transition shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {currentView === 'library' ? (
        /* The Bookshelf View */
        <EchoBookshelf
          books={libraryBooks}
          order={shelfOrderIds}
          favourites={profile.favourites}
          onFavourite={handleFavourite}
          onReadAgain={handleReadAgain}
          onOpenBook={handleContinue}
          onDeleteBook={handleDeleteBook}
          ownWritingIn={(id) => ownWriting(spots[id])}
          onUploadSuccess={handleUploadSuccess}
          profileButton={profileButton}
          notes={NO_NOTES}
          continueBook={continueBook}
          onContinue={() => continueBook && handleContinue(continueBook.book)}
          hints={shelfHints}
          progress={shelfProgress}
          wallpaper={displaySettings.wallpaper}
          theme={displaySettings.theme}
          onPickTheme={(theme) => handleUpdateDisplaySettings({ ...displaySettings, theme, sameAsWindows: false })}
        />
      ) : (
        /* Distraction-Free Reader Canvas */
        <>
          {/* Whisper-quiet Top Header */}
          <ReaderNavbar
            bookTitle={activeBook ? displayTitle(activeBook.title) : undefined}
            chapterTitle={activeChapter?.title}
            onBackToLibrary={handleBackToShelf}
            onOpenToc={() => setIsTocOpen(true)}
            onOpenDisplay={() => setIsDisplayModalOpen(true)}
            onOpenNotes={() => setIsNotesOpen(true)}
            favourite={!!activeBook && profile.favourites.includes(activeBook.id)}
            onFavourite={() => activeBook && handleFavourite(activeBook.id, !profile.favourites.includes(activeBook.id))}
            profileButton={profileButton}
          />

          {/* Central Editorial Reading Column */}
          <ReaderCanvas
            chapter={activeChapter}
            ending={ending}
            lastChapterSurprise={lastChapterSurprise}
            onLastChapterPlayed={handleLastChapterPlayed}
            onBackToShelf={handleBackToShelf}
            book={activeBook}
            settings={displaySettings}
            useCleanScript={useCleanScript}
            onShowPageText={() => setUseCleanScript(false)}
            isEnhancingLayout={isEnhancingLayout}
            restNote={planRest?.chapterId === activeChapterId ? restNote(planRest.rest) : null}
            isAiConfigured
            fixingKeys={fixingKeys}
            onParagraphs={handleParagraphs}
            onListenFrom={handleListenFrom}
            glow={glow}
            onGlowDone={() => setGoTo(null)}
            words={
              readAlong && readAlong.audioUrl === audioUrl && readAlong.chapterId === activeChapterId
                ? readAlong.words
                : null
            }
            onSpokenBlock={handleSpokenBlock}
            onReadingSpot={handleReadingSpot}
            pageHighlights={pageHighlights}
            onBlockTexts={handleBlockTexts}
            onAddHighlight={(h) => {
              if (bookId) updateSpots((prev) => addHighlight(prev, bookId, h));
            }}
            onEditHighlight={(id, change) => {
              if (!bookId) return;
              updateSpots((prev) => (change === 'remove' ? removeHighlight(prev, bookId, id) : updateHighlight(prev, bookId, id, change)));
            }}
            onOpenLink={(chapterValue, blockValue) => {
              const target = linkTarget(chapterValue, blockValue, chapters);
              if (!target) return;
              handleSelectChapter(target.chapter);
              // A section inside the chapter: scroll there once the chapter's own HTML is on screen.
              if (target.block !== null) {
                setGoTo({ chapterId: target.chapter.id, para: target.block, snippet: '', key: ++goToKey.current, html: true });
              }
            }}
          />

          {/* Floating Immersion Audio Ribbon */}
        </>
      )}

      {/* The voice keeps playing on the shelf (user, 2026-12-17): one audio bar for both views, never remounted. */}
      {(currentView === 'reader' || audioUrl) && (
        <ReaderAudioRibbon
          currentChapter={activeChapter}
          onRateChange={setListenRate}
          bookTitle={activeBook ? displayTitle(activeBook.title) : 'Bookhearth'}
          bookAuthor={activeBook?.author && activeBook.author !== 'Unknown' ? activeBook.author : 'Bookhearth'}
          audioUrl={audioUrl}
          isPlaying={isPlaying}
          onPlayPause={handlePlayPause}
          onPlayingChange={setIsPlaying}
          onAudioError={setErrorMessage}
          mode={characterVoices ? 'cinematic' : 'narrator'}
          onOpenVoices={() => setIsVoicesOpen(true)}
          isSynthesizing={isSynthesizing}
          waiting={streamWaiting}
          voices={voicesWait ? voicesWaitNote(voicesLeft, voicesTotal) : null}
          madeSeconds={madeSeconds}
          onBeforeStart={handleBeforeStart}
          onProgress={handleListenProgress}
          startAt={audioStart && audioStart.chapterId === activeChapterId ? audioStart.seconds : null}
          onStartApplied={() => setAudioStart(null)}
          progress={currentView === 'reader' ? readingProgress : null}
          shelfLabel={currentView === 'library' && activeChapter ? `${activeBook ? displayTitle(activeBook.title) : ''} · ${activeChapter.title}` : undefined}
          onOpenReader={() => setCurrentView('reader')}
          nextChapter={nextChapter}
          onNextChapter={handleNextChapter}
          sleep={sleep}
        />
      )}

      {/* Table of Contents Slide-Out Drawer */}
      <ReaderTocDrawer
        isOpen={isTocOpen}
        onClose={() => setIsTocOpen(false)}
        chapters={chapters}
        showPages={showsPages(activeBook)}
        activeChapterId={activeChapterId}
        onSelectChapter={handleSelectChapter}
        listenRate={listenRate}
        minutesToEnd={readingProgress?.bookMin ?? null}
        readShares={bookId ? readShares(chapterRead, bookId, chapters, spots[bookId]?.restart) : undefined}
        ticked={bookId ? tickedChapters(chapterRead, bookId, chapters, spots[bookId]?.restart) : undefined}
        onTick={handleTickChapters}
      />

      {/* Aa Display Settings Modal */}
      <ReaderDisplayModal
        isOpen={isDisplayModalOpen}
        onClose={() => setIsDisplayModalOpen(false)}
        settings={displaySettings}
        onChange={handleUpdateDisplaySettings}
      />

      <audio
        ref={summaryAudio}
        preload="none"
        onPlay={() => setSummaryListen('playing')}
        onPause={() => setSummaryListen((s) => (s === 'playing' ? 'paused' : s))}
        onEnded={() => {
          setSummaryListen('idle');
          setSummaryTime((v) => (v ? { t: 0, d: v.d } : v));
        }}
        onLoadedMetadata={(e) => setSummaryTime({ t: e.currentTarget.currentTime, d: Number.isFinite(e.currentTarget.duration) ? e.currentTarget.duration : 0 })}
        onTimeUpdate={(e) => {
          const a = e.currentTarget;
          setSummaryTime({ t: a.currentTime, d: Number.isFinite(a.duration) ? a.duration : 0 });
        }}
        className="hidden"
      />

      {/* Study Companion Notes Drawer */}
      <ReaderNotesDrawer
        isOpen={isNotesOpen}
        onClose={() => setIsNotesOpen(false)}
        chapter={activeChapter}
        bookTitle={activeBook ? displayTitle(activeBook.title) : ''}
        summary={chapterSummary}
        isLoadingSummary={isLoadingSummary}
        onGenerateSummary={handleGenerateSummary}
        summaryListen={summaryListen}
        onListenSummary={handleListenSummary}
        onListenSummaryFrom={handleListenSummaryFrom}
        onSeekSummary={handleSeekSummary}
        summaryWords={summaryWords}
        summaryClock={summaryClock}
        voiceStarted={voiceStarted}
        summarySpeed={summarySpeed}
        onSummarySpeed={() => setSummaryRate(nextSpeed(summarySpeed))}
        summaryTime={summaryAudioFor.current === activeChapterId ? summaryTime : null}
        chapterNotes={spots[bookId]?.chapter_notes ?? EMPTY_NOTES}
        onAddNote={(chapterId, text) => {
          if (bookId) updateSpots((prev) => addChapterNote(prev, bookId, chapterId, text));
        }}
        onEditNote={(id, text) => {
          if (bookId) updateSpots((prev) => updateChapterNote(prev, bookId, id, text));
        }}
        onRemoveNote={(id) => {
          if (bookId) updateSpots((prev) => removeChapterNote(prev, bookId, id));
        }}
        highlights={chapterHighlightList}
        onRemoveHighlight={(id) => {
          if (bookId) updateSpots((prev) => removeHighlight(prev, bookId, id));
        }}
        onEditHighlight={(id, change) => {
          if (bookId) updateSpots((prev) => updateHighlight(prev, bookId, id, change));
        }}
        onOpenHighlight={(h, at) => {
          setIsNotesOpen(false);
          setGoTo({ chapterId: h.chapter_id, para: at.from.para, snippet: snippetOf(paras?.[at.from.para] ?? ''), key: ++goToKey.current });
        }}
      />

      {/* Voices panel */}
      <VoicesPanel
        isOpen={isVoicesOpen}
        onClose={() => setIsVoicesOpen(false)}
        voices={voices}
        narratorVoice={selectedVoice}
        onNarratorChange={handleVoiceChange}
        characterVoices={characterVoices}
        onCharacterVoicesChange={(on) => void handleCharacterVoices(on)}
        chapter={activeChapter}
        bookId={bookId}
        isSynthesizing={isSynthesizing}
        aiName={aiName(modelConfig)}
      />

      {/* Never while a voice plays: it would pull the listener out of the story. */}
      {noteStamps.length > 0 && !isProfileOpen && !isPlaying && !isSynthesizing && summaryListen !== 'playing' && (
        <StampNote
          ids={noteStamps}
          raised={currentView === 'reader' || !!audioUrl}
          onOpen={() => {
            setProfileAt('Achievements');
            setIsProfileOpen(true);
          }}
          onClose={() => void seeAchievements(noteStamps).then(setProfile).catch(() => {})}
        />
      )}

      {isProfileOpen && (
        <ProfileWindow
          onClose={() => setIsProfileOpen(false)}
          profile={profile}
          onProfile={setProfile}
          config={modelConfig}
          onConfigUpdated={setModelConfig}
          favourites={favouriteBooks}
          onOpenBook={handleOpenFavourite}
          readingNow={readingNow}
          listenRate={listenRate}
          annotated={profileBooks.map((b) => ({ ...b, highlights: spots[b.id]?.highlights, chapter_notes: spots[b.id]?.chapter_notes }))}
          onOpenNote={handleOpenNote}
          listening={{
            voices,
            narrator: selectedVoice,
            onNarrator: handleVoiceChange,
            busy: isSynthesizing,
            characterVoices,
            onCharacterVoices: (on) => void handleCharacterVoices(on),
            sleep: sleep.usual,
            onSleep: sleep.setUsual,
          }}
          colours={{ settings: displaySettings, onChange: handleUpdateDisplaySettings, windowsIsDark }}
          onVoicesCleared={forgetSummaryVoice}
          onTour={() => {
            setIsPlaying(false); // the tour has voices of its own
            summaryAudio.current?.pause();
            setTourOpen(true);
          }}
          openAt={profileAt}
        />
      )}
      {tourOpen && <TourAgain colours={tourColours} onClose={() => setTourOpen(false)} />}
    </div>
  );
}
