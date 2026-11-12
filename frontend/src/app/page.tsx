'use client';

import React, { useState, useEffect } from 'react';
import { ReaderNavbar } from '@/components/ReaderNavbar';
import { ReaderCanvas } from '@/components/ReaderCanvas';
import { ReaderAudioRibbon } from '@/components/ReaderAudioRibbon';
import { EchoBookshelf } from '@/components/EchoBookshelf';
import { ReaderTocDrawer } from '@/components/ReaderTocDrawer';
import { ReaderNotesDrawer } from '@/components/ReaderNotesDrawer';
import { ReaderDisplayModal, ReaderDisplaySettings } from '@/components/ReaderDisplayModal';
import { VoiceStudio } from '@/components/VoiceStudio';
import { AiGatewayModal } from '@/components/AiGatewayModal';

import {
  BookMetadata,
  Chapter,
  VoiceInfo,
  ModelConfigResponse,
  StudySummary,
} from '@/lib/types';
import {
  getModelConfig,
  getVoices,
  synthesizeChapter,
  cinematicSynthesize,
  getSummary,
  cleanScript,
  enhanceChapterLayout,
  getBookStatus,
} from '@/lib/api';

const DEFAULT_SETTINGS: ReaderDisplaySettings = {
  theme: 'dark',
  font: 'serif',
  fontSize: 18,
  lineHeight: 1.8,
  maxWidth: 720,
};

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

  // Initialize display settings from localStorage & fetch models/voices
  useEffect(() => {
    try {
      const saved = localStorage.getItem('echo_reader_settings');
      if (saved) {
        setDisplaySettings(JSON.parse(saved));
      }
    } catch (e) {
      console.warn('Could not read saved settings:', e);
    }

    const init = async () => {
      try {
        const config = await getModelConfig();
        setModelConfig(config);
      } catch (e) {
        console.warn('Backend currently offline or unreachable:', e);
      }

      try {
        const v = await getVoices();
        setVoices(v);
        if (v.length > 0) {
          setSelectedVoice(v[0].id);
        }
      } catch (e) {
        console.warn('Could not load voices:', e);
      }
    };

    init();
  }, []);

  const handleUpdateDisplaySettings = (updated: ReaderDisplaySettings) => {
    setDisplaySettings(updated);
    try {
      localStorage.setItem('echo_reader_settings', JSON.stringify(updated));
    } catch (e) {
      console.warn('Could not save settings:', e);
    }
  };

  const getBookId = () => {
    return activeBook?.id || activeBook?.book_id || '';
  };

  const ensureChapterEnhanced = async (bookId: string, chapter: Chapter) => {
    if (chapter.enhanced_layout_text) return;
    setIsEnhancingLayout(true);
    try {
      const res = await enhanceChapterLayout(bookId, chapter.id);
      const updated: Chapter = {
        ...chapter,
        enhanced_layout_text: res.enhanced_layout_text,
        extraction_status: 'ready',
      };
      setActiveChapter((curr) => (curr?.id === chapter.id ? updated : curr));
      setChapters((prev) =>
        prev.map((c) => (c.id === chapter.id ? updated : c))
      );
    } catch (err) {
      console.warn('On-demand Docling enhancement failed, using base text:', err);
    } finally {
      setIsEnhancingLayout(false);
    }
  };

  // Real-time polling for background chapter extraction status
  useEffect(() => {
    const bId = getBookId();
    if (currentView !== 'reader' || !bId) return;

    let isMounted = true;
    const interval = setInterval(async () => {
      try {
        const res = await getBookStatus(bId);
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
      } catch (e) {
        // Silent catch during page navigation
      }
    }, 3000);

    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, [currentView, activeBook?.id, activeBook?.book_id]);

  const handleUploadSuccess = (data: { metadata: BookMetadata; chapters: Chapter[] }) => {
    const book = data.metadata;
    if (book && !book.id && book.book_id) {
      book.id = book.book_id;
    }
    setActiveBook(book);
    setChapters(data.chapters || []);

    // Add to library list if not present
    setLibraryBooks((prev) => {
      const exists = prev.some((b) => (b.id || b.book_id) === (book.id || book.book_id));
      if (!exists) return [book, ...prev];
      return prev;
    });

    if (data.chapters && data.chapters.length > 0) {
      const ch1 = data.chapters[0];
      setActiveChapter(ch1);
      const bId = book.id || book.book_id;
      if (bId) {
        ensureChapterEnhanced(bId, ch1);
      }
    }
    setCurrentView('reader');
  };

  const handleOpenBook = (book: BookMetadata) => {
    setActiveBook(book);
    setCurrentView('reader');
    const bId = book.id || book.book_id;
    if (bId && chapters.length > 0) {
      ensureChapterEnhanced(bId, chapters[0]);
    }
  };

  const handleSelectChapter = (chapter: Chapter) => {
    setActiveChapter(chapter);
    setAudioUrl(null);
    setIsPlaying(false);
    setChapterSummary(null);

    const bId = getBookId();
    if (bId) {
      ensureChapterEnhanced(bId, chapter);
    }
  };

  const handlePlayNarrator = async () => {
    const bId = getBookId();
    if (!bId || !activeChapter) return;

    setIsSynthesizing(true);
    try {
      const res = await synthesizeChapter(bId, activeChapter.id, selectedVoice, 1.0);
      setAudioUrl(res.audio_url);
      setIsPlaying(true);
    } catch (err: any) {
      alert(err.message || 'Speech synthesis failed');
    } finally {
      setIsSynthesizing(false);
    }
  };

  const handlePlayCinematic = async (voiceOverrides: Record<string, string> = {}) => {
    const bId = getBookId();
    if (!bId || !activeChapter) return;

    setIsSynthesizing(true);
    try {
      const res = await cinematicSynthesize(bId, activeChapter.id, voiceOverrides, 1.0, selectedVoice);
      setAudioUrl(res.audio_url);
      setIsPlaying(true);
    } catch (err: any) {
      alert(err.message || 'Cinematic synthesis failed');
    } finally {
      setIsSynthesizing(false);
    }
  };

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
      setIsPlaying(!isPlaying);
    }
  };

  const handleGenerateSummary = async () => {
    const bId = getBookId();
    if (!bId || !activeChapter) return;

    setIsLoadingSummary(true);
    try {
      const res = await getSummary(bId, activeChapter.id);
      setChapterSummary(res);
    } catch (err: any) {
      alert(err.message || 'Failed to generate summary');
    } finally {
      setIsLoadingSummary(false);
    }
  };

  const handleRunScriptDoctor = async () => {
    const bId = getBookId();
    if (!bId || !activeChapter) return;

    setIsLoadingScriptDoctor(true);
    try {
      const res = await cleanScript(bId, activeChapter.id);
      const updatedChapter = {
        ...activeChapter,
        clean_script: res.clean_script,
        cleaned_text: res.clean_script,
      };
      setActiveChapter(updatedChapter);
      setChapters((prev) =>
        prev.map((c) => (c.id === updatedChapter.id ? updatedChapter : c))
      );
      setUseCleanScript(true);
    } catch (err: any) {
      alert(err.message || 'Failed to run script doctor');
    } finally {
      setIsLoadingScriptDoctor(false);
    }
  };

  // Automatically extract structured Docling AI layout on demand whenever a chapter is viewed
  useEffect(() => {
    const bId = getBookId();
    if (!bId || !activeChapter) return;
    // If the active chapter already has the Docling AI layout, nothing more to do
    if (activeChapter.enhanced_layout_text) return;

    let isMounted = true;
    setIsEnhancingLayout(true);

    enhanceChapterLayout(bId, activeChapter.id)
      .then((res) => {
        if (!isMounted) return;
        const updatedChapter = {
          ...activeChapter,
          enhanced_layout_text: res.enhanced_layout_text,
        };
        setActiveChapter((prev) =>
          prev && prev.id === updatedChapter.id ? updatedChapter : prev
        );
        setChapters((prev) =>
          prev.map((c) => (c.id === updatedChapter.id ? updatedChapter : c))
        );
      })
      .catch((err) => {
        console.warn('Docling auto-layout background extraction error:', err);
      })
      .finally(() => {
        if (isMounted) {
          setIsEnhancingLayout(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [activeChapter?.id, activeBook?.id]);

  // Dynamic Theme Styling
  const themeClass =
    displaySettings.theme === 'dark'
      ? 'bg-[#121316] text-[#DDD7CE]'
      : displaySettings.theme === 'sepia'
        ? 'bg-[#F4ECD8] text-[#3D3222]'
        : 'bg-[#FBF8F1] text-[#2C2621]';

  return (
    <div className={`min-h-screen flex flex-col transition-colors duration-200 ${themeClass}`}>
      {currentView === 'library' ? (
        /* The Bookshelf View */
        <EchoBookshelf
          books={libraryBooks}
          activeBook={activeBook}
          activeChapter={activeChapter}
          onOpenBook={handleOpenBook}
          onResumeReading={() => setCurrentView('reader')}
          onUploadSuccess={handleUploadSuccess}
          theme={displaySettings.theme}
          onOpenGateway={() => setIsGatewayOpen(true)}
          isAiConfigured={Boolean(modelConfig?.configured)}
          activeProviderName={modelConfig?.providers?.find((p) => p.id === modelConfig?.active_provider)?.name}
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
            isAiConfigured={Boolean(modelConfig?.configured)}
            activeProviderName={modelConfig?.providers?.find((p) => p.id === modelConfig?.active_provider)?.name}
          />

          {/* Central Editorial Reading Column */}
          <ReaderCanvas
            chapter={activeChapter}
            settings={displaySettings}
            useCleanScript={useCleanScript}
            onToggleScriptMode={() => setUseCleanScript(!useCleanScript)}
            isEnhancingLayout={isEnhancingLayout}
          />

          {/* Floating Immersion Audio Ribbon */}
          <ReaderAudioRibbon
            currentChapter={activeChapter}
            bookTitle={activeBook?.title || 'Echo Book'}
            bookAuthor={activeBook?.author || 'Echo'}
            audioUrl={audioUrl}
            isPlaying={isPlaying}
            onPlayPause={handlePlayPause}
            voices={voices}
            selectedVoice={selectedVoice}
            onVoiceChange={(v) => setSelectedVoice(v)}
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
        activeChapterId={activeChapter?.id || null}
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
        bookId={getBookId()}
        voices={voices}
        onPlayCinematicWithOverrides={(chapter, overrides) => {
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
        onConfigUpdated={(updated) => setModelConfig(updated)}
      />
    </div>
  );
}
