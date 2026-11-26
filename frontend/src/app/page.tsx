'use client';

import { pollDelay, textChanged, type AgentState } from '@/lib/agent';
import React, { useState, useEffect, useRef } from 'react';
import { X, AlertCircle } from 'lucide-react';
import { ReaderNavbar } from '@/components/ReaderNavbar';
import { ReaderCanvas } from '@/components/ReaderCanvas';
import { ReaderAudioRibbon } from '@/components/ReaderAudioRibbon';
import { EchoBookshelf } from '@/components/EchoBookshelf';
import { ReaderTocDrawer } from '@/components/ReaderTocDrawer';
import { ReaderNotesDrawer } from '@/components/ReaderNotesDrawer';
import { ReaderDisplayModal, ReaderDisplaySettings } from '@/components/ReaderDisplayModal';
import { VoiceStudio } from '@/components/VoiceStudio';
import { AiGatewayModal } from '@/components/AiGatewayModal';
import { AiGate } from '@/components/AiGate';

import {
  BookMetadata,
  Chapter,
  VoiceInfo,
  ModelConfigResponse,
  StudySummary,
  ChapterFix,
  ChapterFixResponse,
  ChapterIssue,
} from '@/lib/types';
import {
  getModelConfig,
  getVoices,
  listBooks,
  getBook,
  deleteBook,
  synthesizeChapter,
  cinematicSynthesize,
  getSummary,
  cleanScript,
  enhanceChapterLayout,
  focusAgent,
  getAgentState,
  getBookStatus,
  applyFixes,
  undoFix,
  prepareFixes,
  extractAgain,
  setAiRequiredHandler,
} from '@/lib/api';

const DEFAULT_SETTINGS: ReaderDisplaySettings = {
  theme: 'dark',
  font: 'serif',
  fontSize: 18,
  lineHeight: 1.8,
  maxWidth: 720,
};

const SETTINGS_KEY = 'echo_reader_settings';
const VOICE_KEY = 'echo_voice';
const AUTO_FIX_KEY = 'echo_auto_fix_ai';

function finiteInRange(value: unknown, min: number, max: number): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value >= min && value <= max;
}

/** Merges untrusted saved settings over the defaults, keeping only valid values. */
function parseSavedSettings(raw: string | null): ReaderDisplaySettings {
  if (!raw) return DEFAULT_SETTINGS;
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return DEFAULT_SETTINGS;
  }
  if (!parsed || typeof parsed !== 'object') return DEFAULT_SETTINGS;
  const s = parsed as Record<string, unknown>;
  return {
    theme: s.theme === 'dark' || s.theme === 'sepia' || s.theme === 'light' ? s.theme : DEFAULT_SETTINGS.theme,
    font: s.font === 'serif' || s.font === 'sans' ? s.font : DEFAULT_SETTINGS.font,
    fontSize: finiteInRange(s.fontSize, 14, 26) ? s.fontSize : DEFAULT_SETTINGS.fontSize,
    lineHeight: finiteInRange(s.lineHeight, 1.2, 2.5) ? s.lineHeight : DEFAULT_SETTINGS.lineHeight,
    maxWidth: finiteInRange(s.maxWidth, 480, 1200) ? s.maxWidth : DEFAULT_SETTINGS.maxWidth,
  };
}

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

export default function Home() {
  // Navigation: 'library' or 'reader'
  const [currentView, setCurrentView] = useState<'library' | 'reader'>('library');

  // Book & Chapter state
  const [libraryBooks, setLibraryBooks] = useState<BookMetadata[]>([]);
  const [activeBook, setActiveBook] = useState<BookMetadata | null>(null);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [activeChapter, setActiveChapter] = useState<Chapter | null>(null);

  // Display Settings (Vision mode, font, size)
  const [displaySettings, setDisplaySettings] = useState<ReaderDisplaySettings>(DEFAULT_SETTINGS);

  // Audio Playback state
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [playbackMode, setPlaybackMode] = useState<'narrator' | 'cinematic'>('narrator');
  const [isSynthesizing, setIsSynthesizing] = useState<boolean>(false);

  // Configuration state
  const [modelConfig, setModelConfig] = useState<ModelConfigResponse | null>(null);
  // False until the first status answer (or failure), so the sign-in screen does not flash.
  const [configChecked, setConfigChecked] = useState(false);
  const [voices, setVoices] = useState<VoiceInfo[]>([]);
  const [selectedVoice, setSelectedVoice] = useState<string>('en-US-ChristopherNeural');

  // Drawers & Modals
  const [isTocOpen, setIsTocOpen] = useState(false);
  const [isDisplayModalOpen, setIsDisplayModalOpen] = useState(false);
  const [isNotesOpen, setIsNotesOpen] = useState(false);
  const [isVoiceStudioOpen, setIsVoiceStudioOpen] = useState(false);
  const [isGatewayOpen, setIsGatewayOpen] = useState(false);

  // Study Notes & Script Doctor
  const [chapterSummary, setChapterSummary] = useState<StudySummary | null>(null);
  const [isLoadingSummary, setIsLoadingSummary] = useState(false);
  const [isLoadingScriptDoctor, setIsLoadingScriptDoctor] = useState(false);
  const [useCleanScript, setUseCleanScript] = useState(false);
  const [isEnhancingLayout, setIsEnhancingLayout] = useState(false);
  // Fixes in progress, keyed `${chapterId}:${issueId}`, `${chapterId}:undo:${fixId}`, `${chapterId}:all`.
  const [fixingKeys, setFixingKeys] = useState<Set<string>>(new Set());
  // Apply AI fixes without a click (open chapter and the next one). Off by default.
  const [autoFixAi, setAutoFixAi] = useState(false);
  // Chapters whose AI fixes were already asked for this session (never retried automatically).
  const aiPrepTried = useRef<Set<string>>(new Set());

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
      setDisplaySettings(parseSavedSettings(localStorage.getItem(SETTINGS_KEY)));
      const savedVoice = localStorage.getItem(VOICE_KEY);
      if (savedVoice) setSelectedVoice(savedVoice);
      setAutoFixAi(localStorage.getItem(AUTO_FIX_KEY) === '1');
    } catch (e) {
      console.warn('Could not read saved settings:', e);
    }

    getModelConfig()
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

    listBooks()
      .then((books) =>
        setLibraryBooks((prev) => {
          // Keep anything added locally (e.g. an upload that finished first).
          const known = new Set(books.map((b) => b.id));
          return [...prev.filter((b) => !known.has(b.id)), ...books];
        })
      )
      .catch(() => {
        // Library listing is optional (older backends lack GET /api/books).
      });
  }, []);

  // Any request that finds Claude disconnected (signed out, account removed) brings the
  // sign-in screen back. The open book and chapter stay in state, so signing in resumes them.
  useEffect(() => {
    setAiRequiredHandler(() => {
      getModelConfig()
        .then(setModelConfig)
        .catch((e) => console.warn('Could not check the AI status:', e));
    });
    return () => setAiRequiredHandler(null);
  }, []);

  // Back at the gate: close the AI dialog and drop any "Connect Claude" error behind it.
  const isAiReady = Boolean(modelConfig?.configured);
  useEffect(() => {
    if (isAiReady) return;
    setIsGatewayOpen(false);
    setErrorMessage(null);
  }, [isAiReady]);

  const handleUpdateDisplaySettings = (updated: ReaderDisplaySettings) => {
    setDisplaySettings(updated);
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(updated));
    } catch (e) {
      console.warn('Could not save settings:', e);
    }
  };

  /** Discards in-flight chapter-scoped requests and resets per-chapter UI state. */
  const resetChapterState = () => {
    synthSeq.current++;
    summarySeq.current++;
    scriptSeq.current++;
    setIsSynthesizing(false);
    setIsLoadingSummary(false);
    setIsLoadingScriptDoctor(false);
    setAudioUrl(null);
    setIsPlaying(false);
    setChapterSummary(null);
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
  const needsEnhancement = Boolean(activeChapter && !activeChapter.enhanced_layout_text);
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
              ? { ...c, enhanced_layout_text: res.enhanced_layout_text, issues: res.issues ?? [], fixes: res.fixes ?? [] }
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

  const showBook = (book: BookMetadata, bookChapters: Chapter[]) => {
    setActiveBook(book);
    setChapters(bookChapters);
    // Open the first real chapter, not the cover or contents page.
    setActiveChapter(bookChapters.find((c) => (c.kind ?? 'chapter') === 'chapter') ?? bookChapters[0] ?? null);
  };

  const handleUploadSuccess = (data: { metadata: BookMetadata; chapters: Chapter[] }) => {
    openBookSeq.current++; // cancel any pending book open
    resetChapterState();
    setUseCleanScript(false);
    showBook(data.metadata, data.chapters || []);
    addToLibrary(data.metadata);
    setCurrentView('reader');
  };

  const handleOpenBook = async (book: BookMetadata) => {
    if (book.id === activeBook?.id && chapters.length > 0) {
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
      showBook(res.book, res.chapters);
      addToLibrary(res.book);
    } catch (err) {
      if (token !== openBookSeq.current) return;
      setErrorMessage(errorText(err, 'Could not open this book'));
      setActiveBook(null);
      setCurrentView('library');
    }
  };

  const handleDeleteBook = async (book: BookMetadata) => {
    await deleteBook(book.id);
    setLibraryBooks((prev) => prev.filter((b) => b.id !== book.id));
    if (book.id === bookIdRef.current) {
      openBookSeq.current++; // cancel a pending open of this book
      resetChapterState();
      setActiveBook(null);
      setChapters([]);
      setActiveChapter(null);
    }
  };

  const handleSelectChapter = (chapter: Chapter) => {
    if (chapter.id === activeChapterId) return;
    resetChapterState();
    setActiveChapter(chapter);
  };

  const handleVoiceChange = (voiceId: string) => {
    setSelectedVoice(voiceId);
    try {
      localStorage.setItem(VOICE_KEY, voiceId);
    } catch {
      // ignore storage failures
    }
    // The current track was rendered with the old voice.
    synthSeq.current++;
    setIsSynthesizing(false);
    setAudioUrl(null);
    setIsPlaying(false);
  };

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
      if (message === 'Connect AI to fix this.') setIsGatewayOpen(true);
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


  const handleFixIssue = (issue: ChapterIssue) => {
    if (!bookId || !activeChapter) return;
    const b = bookId;
    const chapterId = activeChapter.id;
    runFix(chapterId, issue.id, () => applyFixes(b, chapterId, { issueIds: [issue.id], useAi: issue.kind === 'ai' }));
  };

  const handleFixAll = () => {
    if (!bookId || !activeChapter) return;
    const b = bookId;
    const chapterId = activeChapter.id;
    runFix(chapterId, 'all', () => applyFixes(b, chapterId, { all: true, useAi: true }));
  };

  const handleExtractAgain = async () => {
    if (!bookId || !activeChapter) return;
    const b = bookId;
    const chapterId = activeChapter.id;
    const res = await runFix(chapterId, 'extract', () => extractAgain(b, chapterId));
    if (res && !res.extract_improved) {
      setErrorMessage('Echo could not find more text for this chapter in the PDF.');
    }
  };

  const handleUndoFix = (fix: ChapterFix) => {
    if (!bookId || !activeChapter) return;
    const b = bookId;
    const chapterId = activeChapter.id;
    runFix(chapterId, `undo:${fix.id}`, () => undoFix(b, chapterId, fix.id));
  };

  const handleToggleAutoFix = () => {
    setAutoFixAi((on) => {
      try {
        localStorage.setItem(AUTO_FIX_KEY, on ? '0' : '1');
      } catch {
        // Not saved; the switch still works for this visit.
      }
      return !on;
    });
  };

  // With AI connected, get AI fixes ready for the open chapter and the next one while
  // the reader reads: a click then applies them at once (or, with auto-fix, they are applied).
  useEffect(() => {
    if (!isAiReady || !bookId || !activeChapterId) return;
    const at = chapters.findIndex((c) => c.id === activeChapterId);
    if (at < 0) return;
    for (const ch of [chapters[at], chapters[at + 1]]) {
      if (!ch) continue;
      const waiting = (ch.issues ?? []).filter((i) => i.kind === 'ai' && !i.prepared);
      const key = `${bookId}:${ch.id}`;
      if (waiting.length === 0 || aiPrepTried.current.has(key)) continue;
      aiPrepTried.current.add(key);
      const b = bookId;
      const chapterId = ch.id;
      if (autoFixAi) {
        runFixRef.current(chapterId, 'all', () => applyFixes(b, chapterId, { all: true, useAi: true }));
        continue;
      }
      prepareFixes(b, chapterId)
        .then((res) => {
          if (bookIdRef.current !== b) return;
          const patch = (c: Chapter): Chapter => (c.id === chapterId ? { ...c, issues: res.issues ?? [] } : c);
          setChapters((prev) => prev.map(patch));
          setActiveChapter((curr) => (curr ? patch(curr) : curr));
        })
        .catch((err) => console.warn('Could not prepare AI fixes:', err));
    }
  }, [isAiReady, bookId, activeChapterId, chapters, autoFixAi]);

  const handleToggleScriptMode = () => {
    setUseCleanScript((v) => !v);
    // The current track was rendered from the other script.
    synthSeq.current++;
    setIsSynthesizing(false);
    setAudioUrl(null);
    setIsPlaying(false);
  };

  const runSynthesis = async (
    synth: (bId: string, chapterId: string) => Promise<{ audio_url: string }>,
    fallbackError: string
  ) => {
    if (!bookId || !activeChapter) return;
    const chapterId = activeChapter.id;
    const seq = ++synthSeq.current;

    setIsSynthesizing(true);
    try {
      const res = await synth(bookId, chapterId);
      if (seq !== synthSeq.current || chapterId !== activeChapterIdRef.current) return;
      setAudioUrl(res.audio_url);
      setIsPlaying(true);
    } catch (err) {
      if (seq !== synthSeq.current) return;
      setErrorMessage(errorText(err, fallbackError));
    } finally {
      if (seq === synthSeq.current) setIsSynthesizing(false);
    }
  };

  const handlePlayNarrator = () =>
    runSynthesis(
      (bId, chId) => synthesizeChapter(bId, chId, selectedVoice, 1.0, useCleanScript),
      'Speech synthesis failed'
    );

  const handlePlayCinematic = (voiceOverrides: Record<string, string> = {}) =>
    runSynthesis(
      (bId, chId) => cinematicSynthesize(bId, chId, voiceOverrides, 1.0, selectedVoice),
      'Cinematic synthesis failed'
    );

  const handleToggleAudioMode = (newMode: 'narrator' | 'cinematic') => {
    setPlaybackMode(newMode);
    if (newMode === 'cinematic') {
      handlePlayCinematic();
    } else {
      handlePlayNarrator();
    }
  };

  const handlePlayPause = () => {
    if (!audioUrl) {
      if (playbackMode === 'cinematic') {
        handlePlayCinematic();
      } else {
        handlePlayNarrator();
      }
    } else {
      setIsPlaying((p) => !p);
    }
  };

  const handleGenerateSummary = async () => {
    if (!bookId || !activeChapter) return;
    const chapterId = activeChapter.id;
    const seq = ++summarySeq.current;

    setIsLoadingSummary(true);
    try {
      const res = await getSummary(bookId, chapterId);
      if (seq !== summarySeq.current || chapterId !== activeChapterIdRef.current) return;
      setChapterSummary(res);
    } catch (err) {
      if (seq !== summarySeq.current) return;
      setErrorMessage(errorText(err, 'Failed to generate summary'));
    } finally {
      if (seq === summarySeq.current) setIsLoadingSummary(false);
    }
  };

  const handleRunScriptDoctor = async () => {
    if (!bookId || !activeChapter) return;
    const chapterId = activeChapter.id;
    const requestBookId = bookId;
    const seq = ++scriptSeq.current;

    setIsLoadingScriptDoctor(true);
    try {
      const res = await cleanScript(requestBookId, chapterId);
      if (bookIdRef.current !== requestBookId) return;
      // Always store the result on the chapter it belongs to.
      const cleanScriptText = res.clean_script;
      setChapters((prev) =>
        prev.map((c) => (c.id === chapterId ? { ...c, clean_script: cleanScriptText } : c))
      );
      setActiveChapter((curr) =>
        curr?.id === chapterId ? { ...curr, clean_script: cleanScriptText } : curr
      );
      if (seq !== scriptSeq.current || chapterId !== activeChapterIdRef.current) return;
      setUseCleanScript(true);
      // The current track (if any) was rendered from the old text.
      synthSeq.current++;
      setIsSynthesizing(false);
      setAudioUrl(null);
      setIsPlaying(false);
    } catch (err) {
      if (seq !== scriptSeq.current) return;
      setErrorMessage(errorText(err, 'Failed to run script doctor'));
    } finally {
      if (seq === scriptSeq.current) setIsLoadingScriptDoctor(false);
    }
  };

  // Dynamic Theme Styling
  const themeClass =
    displaySettings.theme === 'dark'
      ? 'bg-[#121316] text-[#DDD7CE]'
      : displaySettings.theme === 'sepia'
        ? 'bg-[#F4ECD8] text-[#3D3222]'
        : 'bg-[#FBF8F1] text-[#2C2621]';

  const activeProviderName = modelConfig?.providers?.find(
    (p) => p.id === modelConfig?.active_provider
  )?.name;

  // The gate comes first: nothing else shows until a Claude account is connected.
  if (!configChecked) return <div className="min-h-screen bg-[#121316]" />;
  if (!isAiReady) {
    return <AiGate config={modelConfig} onReady={() => getModelConfig().then(setModelConfig).catch(() => {})} />;
  }

  return (
    <div className={`min-h-screen flex flex-col transition-colors duration-200 ${themeClass}`}>
      {errorMessage && (
        <div
          role="alert"
          className="fixed top-3 left-1/2 -translate-x-1/2 z-[60] w-[calc(100%-2rem)] max-w-xl flex items-start gap-2.5 px-4 py-3 rounded-2xl border border-rose-500/40 bg-rose-950/95 text-rose-100 text-xs shadow-2xl"
        >
          <AlertCircle className="w-4 h-4 text-rose-300 shrink-0 mt-0.5" aria-hidden="true" />
          <p className="flex-1 leading-relaxed break-words">{errorMessage}</p>
          <button
            type="button"
            onClick={() => setErrorMessage(null)}
            aria-label="Dismiss error"
            className="p-0.5 rounded-lg text-rose-300 hover:text-white hover:bg-white/10 transition shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {currentView === 'library' ? (
        /* The Bookshelf View */
        <EchoBookshelf
          books={libraryBooks}
          activeBook={activeBook}
          activeChapter={activeChapter}
          onOpenBook={handleOpenBook}
          onDeleteBook={handleDeleteBook}
          onResumeReading={() => setCurrentView('reader')}
          onUploadSuccess={handleUploadSuccess}
          theme={displaySettings.theme}
          onOpenGateway={() => setIsGatewayOpen(true)}
          activeProviderName={activeProviderName}
        />
      ) : (
        /* Distraction-Free Reader Canvas */
        <>
          {/* Whisper-quiet Top Header */}
          <ReaderNavbar
            theme={displaySettings.theme}
            bookTitle={activeBook?.title}
            chapterTitle={activeChapter?.title}
            onBackToLibrary={() => setCurrentView('library')}
            onOpenToc={() => setIsTocOpen(true)}
            onOpenDisplay={() => setIsDisplayModalOpen(true)}
            onOpenVoiceStudio={() => setIsVoiceStudioOpen(true)}
            onOpenNotes={() => setIsNotesOpen(true)}
            onOpenGateway={() => setIsGatewayOpen(true)}
              activeProviderName={activeProviderName}
          />

          {/* Central Editorial Reading Column */}
          <ReaderCanvas
            chapter={activeChapter}
            settings={displaySettings}
            useCleanScript={useCleanScript}
            onToggleScriptMode={handleToggleScriptMode}
            isEnhancingLayout={isEnhancingLayout}
            isAiConfigured
            fixingKeys={fixingKeys}
            onFixIssue={handleFixIssue}
            onFixAll={handleFixAll}
            onUndoFix={handleUndoFix}
            onConnectAi={() => setIsGatewayOpen(true)}
            onExtractAgain={handleExtractAgain}
            autoFixAi={autoFixAi}
            onToggleAutoFix={handleToggleAutoFix}
          />

          {/* Floating Immersion Audio Ribbon */}
          <ReaderAudioRibbon
            currentChapter={activeChapter}
            bookTitle={activeBook?.title || 'Echo Book'}
            bookAuthor={activeBook?.author || 'Echo'}
            audioUrl={audioUrl}
            isPlaying={isPlaying}
            onPlayPause={handlePlayPause}
            onPlayingChange={setIsPlaying}
            onAudioError={setErrorMessage}
            voices={voices}
            selectedVoice={selectedVoice}
            onVoiceChange={handleVoiceChange}
            mode={playbackMode}
            onToggleMode={handleToggleAudioMode}
            isSynthesizing={isSynthesizing}
            theme={displaySettings.theme}
          />
        </>
      )}

      {/* Table of Contents Slide-Out Drawer */}
      <ReaderTocDrawer
        isOpen={isTocOpen}
        onClose={() => setIsTocOpen(false)}
        chapters={chapters}
        activeChapterId={activeChapterId}
        onSelectChapter={handleSelectChapter}
        theme={displaySettings.theme}
      />

      {/* Aa Display Settings Modal */}
      <ReaderDisplayModal
        isOpen={isDisplayModalOpen}
        onClose={() => setIsDisplayModalOpen(false)}
        settings={displaySettings}
        onChange={handleUpdateDisplaySettings}
      />

      {/* Study Companion Notes Drawer */}
      <ReaderNotesDrawer
        isOpen={isNotesOpen}
        onClose={() => setIsNotesOpen(false)}
        chapter={activeChapter}
        summary={chapterSummary}
        isLoadingSummary={isLoadingSummary}
        onGenerateSummary={handleGenerateSummary}
        isLoadingScriptDoctor={isLoadingScriptDoctor}
        onRunScriptDoctor={handleRunScriptDoctor}
        theme={displaySettings.theme}
      />

      {/* Voice Casting Studio Modal */}
      <VoiceStudio
        isOpen={isVoiceStudioOpen}
        onClose={() => setIsVoiceStudioOpen(false)}
        chapter={activeChapter}
        bookId={bookId}
        voices={voices}
        narratorVoice={selectedVoice}
        onPlayCinematicWithOverrides={(_chapter, overrides) => {
          setPlaybackMode('cinematic');
          handlePlayCinematic(overrides);
          setIsVoiceStudioOpen(false);
        }}
        isSynthesizing={isSynthesizing}
      />

      {/* Universal AI Gateway Settings Modal */}
      <AiGatewayModal
        isOpen={isGatewayOpen}
        onClose={() => setIsGatewayOpen(false)}
        config={modelConfig}
        onConfigUpdated={setModelConfig}
      />
    </div>
  );
}
