'use client';

import React, { useState, useEffect } from 'react';
import { Header } from '@/components/Header';
import { PdfUploader } from '@/components/PdfUploader';
import { BookOverview } from '@/components/BookOverview';
import { ChapterList } from '@/components/ChapterList';
import { ReaderView } from '@/components/ReaderView';
import { VoiceStudio } from '@/components/VoiceStudio';
import { AiGatewayModal } from '@/components/AiGatewayModal';
import { AudioPlayerBar } from '@/components/AudioPlayerBar';
import {
  BookMetadata,
  Chapter,
  VoiceInfo,
  ModelConfigResponse,
} from '@/lib/types';
import {
  getModelConfig,
  getVoices,
  synthesizeChapter,
  cinematicSynthesize,
} from '@/lib/api';
import { Sparkles, Zap } from 'lucide-react';

export default function Home() {
  const [metadata, setMetadata] = useState<BookMetadata | null>(null);
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [activeChapter, setActiveChapter] = useState<Chapter | null>(null);

  // Playback state
  const [playingChapter, setPlayingChapter] = useState<Chapter | null>(null);
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [playbackMode, setPlaybackMode] = useState<'narrator' | 'cinematic'>('narrator');
  const [isSynthesizing, setIsSynthesizing] = useState<boolean>(false);
  const [synthesisNotification, setSynthesisNotification] = useState<string | null>(null);

  // Configuration state
  const [modelConfig, setModelConfig] = useState<ModelConfigResponse | null>(null);
  const [voices, setVoices] = useState<VoiceInfo[]>([]);
  const [selectedVoice, setSelectedVoice] = useState<string>('en-US-ChristopherNeural');
  const [backendOnline, setBackendOnline] = useState<boolean>(false);

  // Modals state
  const [isModelModalOpen, setIsModelModalOpen] = useState<boolean>(false);
  const [isVoiceStudioOpen, setIsVoiceStudioOpen] = useState<boolean>(false);

  useEffect(() => {
    // Initial fetch of config and voices
    const initializeApp = async () => {
      try {
        const configData = await getModelConfig();
        setModelConfig(configData);
        setBackendOnline(true);
      } catch (err) {
        console.warn('Backend currently offline or unreachable:', err);
        setBackendOnline(false);
      }

      try {
        const voiceData = await getVoices();
        setVoices(voiceData);
        if (voiceData.length > 0) {
          setSelectedVoice(voiceData[0].id);
        }
      } catch (err) {
        console.warn('Could not load voices:', err);
      }
    };

    initializeApp();
  }, []);

  const handleUploadSuccess = (data: { metadata: BookMetadata; chapters: Chapter[] }) => {
    const book = data.metadata;
    if (book && !book.id && book.book_id) {
      book.id = book.book_id;
    }
    setMetadata(book);
    setChapters(data.chapters || []);
    if (data.chapters && data.chapters.length > 0) {
      setActiveChapter(data.chapters[0]);
    }
  };

  const currentBookId = metadata ? metadata.id || metadata.book_id || '' : '';

  const handlePlayNarrator = async (chapter: Chapter) => {
    if (!currentBookId) return;
    setIsSynthesizing(true);
    setSynthesisNotification(`Synthesizing narration with ${selectedVoice.split('-')[2] || 'Neural Voice'}...`);

    try {
      const res = await synthesizeChapter(currentBookId, chapter.id, selectedVoice, 1.0);
      setPlayingChapter(chapter);
      setPlaybackMode('narrator');
      setAudioUrl(res.audio_url);
      setIsPlaying(true);

      const notice = res.cached ? '⚡ Instant playback (deterministic audio cache hit)' : '✓ Chapter synthesis complete';
      setSynthesisNotification(notice);
      setTimeout(() => setSynthesisNotification(null), 4000);
    } catch (err: any) {
      alert(err.message || 'Speech synthesis failed.');
      setSynthesisNotification(null);
    } finally {
      setIsSynthesizing(false);
    }
  };

  const handlePlayCinematic = async (chapter: Chapter) => {
    if (!currentBookId) return;
    setIsSynthesizing(true);
    setSynthesisNotification('AI Casting Director analyzing turns & synthesizing full cast drama...');

    try {
      const res = await cinematicSynthesize(currentBookId, chapter.id, {}, 1.0, selectedVoice);
      setPlayingChapter(chapter);
      setPlaybackMode('cinematic');
      setAudioUrl(res.audio_url);
      setIsPlaying(true);

      const notice = res.cached
        ? '⚡ Instant playback (deterministic drama track cache hit)'
        : `✓ Full-cast drama ready (${res.characters_count} actors, ${res.total_dialogue_turns} turns)`;
      setSynthesisNotification(notice);
      setTimeout(() => setSynthesisNotification(null), 4000);
    } catch (err: any) {
      alert(err.message || 'Full-cast synthesis failed.');
      setSynthesisNotification(null);
    } finally {
      setIsSynthesizing(false);
    }
  };

  const handlePlayCinematicWithOverrides = async (
    chapter: Chapter,
    voiceAssignments: Record<string, string>
  ) => {
    if (!currentBookId) return;
    setIsSynthesizing(true);
    setSynthesisNotification('Synthesizing customized full-cast drama track...');

    try {
      const res = await cinematicSynthesize(currentBookId, chapter.id, voiceAssignments, 1.0, selectedVoice);
      setPlayingChapter(chapter);
      setPlaybackMode('cinematic');
      setAudioUrl(res.audio_url);
      setIsPlaying(true);
      setIsVoiceStudioOpen(false);

      const notice = res.cached
        ? '⚡ Instant playback (deterministic drama track cache hit)'
        : `✓ Full-cast drama synthesized with ${res.characters_count} custom actors`;
      setSynthesisNotification(notice);
      setTimeout(() => setSynthesisNotification(null), 4000);
    } catch (err: any) {
      alert(err.message || 'Customized cinematic synthesis failed.');
      setSynthesisNotification(null);
    } finally {
      setIsSynthesizing(false);
    }
  };

  const handleChapterPlayFromList = (chapter: Chapter, mode: 'narrator' | 'cinematic') => {
    setActiveChapter(chapter);
    if (mode === 'cinematic') {
      handlePlayCinematic(chapter);
    } else {
      handlePlayNarrator(chapter);
    }
  };

  const handleNextChapter = () => {
    if (!playingChapter || chapters.length === 0) return;
    const currentIndex = chapters.findIndex((c) => c.id === playingChapter.id);
    if (currentIndex >= 0 && currentIndex < chapters.length - 1) {
      const next = chapters[currentIndex + 1];
      setActiveChapter(next);
      if (playbackMode === 'cinematic') {
        handlePlayCinematic(next);
      } else {
        handlePlayNarrator(next);
      }
    }
  };

  const handlePreviousChapter = () => {
    if (!playingChapter || chapters.length === 0) return;
    const currentIndex = chapters.findIndex((c) => c.id === playingChapter.id);
    if (currentIndex > 0) {
      const prev = chapters[currentIndex - 1];
      setActiveChapter(prev);
      if (playbackMode === 'cinematic') {
        handlePlayCinematic(prev);
      } else {
        handlePlayNarrator(prev);
      }
    }
  };

  const handleChapterUpdated = (updated: Chapter) => {
    setChapters((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
    if (activeChapter?.id === updated.id) {
      setActiveChapter(updated);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#0B0F17] text-slate-100 pb-36">
      {/* Brand Header */}
      <Header
        modelConfig={modelConfig}
        onOpenModelModal={() => setIsModelModalOpen(true)}
        backendOnline={backendOnline}
      />

      {/* Notification Toast */}
      {synthesisNotification && (
        <div className="fixed top-20 right-6 z-50 flex items-center gap-2 px-4 py-2.5 rounded-2xl bg-indigo-950/90 border border-indigo-500/50 text-indigo-200 text-xs shadow-2xl backdrop-blur-md animate-in slide-in-from-top duration-300">
          <Zap className="w-4 h-4 text-cyan-400 shrink-0" />
          <span>{synthesisNotification}</span>
        </div>
      )}

      {/* Main App Container */}
      <main className="max-w-7xl mx-auto px-4 sm:px-8 py-8 w-full flex-1 space-y-8">
        {!metadata ? (
          /* Empty State: Hero & PDF Uploader */
          <div className="max-w-3xl mx-auto py-10 sm:py-16 space-y-8 text-center">
            <div>
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-indigo-500/10 border border-indigo-500/20 text-indigo-400 text-xs font-semibold mb-4">
                <Sparkles className="w-3.5 h-3.5" />
                <span>Next-Gen Intelligent Audiobook Engine</span>
              </div>
              <h2 className="text-3xl sm:text-5xl font-extrabold tracking-tight text-white leading-tight">
                Turn any book into an{' '}
                <span className="bg-gradient-to-r from-indigo-400 via-purple-300 to-pink-400 bg-clip-text text-transparent">
                  immersive audio drama.
                </span>
              </h2>
              <p className="text-slate-400 text-sm sm:text-base mt-4 max-w-xl mx-auto leading-relaxed">
                Echo analyzes PDF bookmarks, strips academic citations, casts male and female
                characters with distinct voice actors, and streams high-fidelity neural audio.
              </p>
            </div>

            <PdfUploader onUploadSuccess={handleUploadSuccess} />
          </div>
        ) : (
          /* Active Book View */
          <div className="space-y-6 animate-in fade-in duration-300">
            {/* Book Overview Banner */}
            <BookOverview
              metadata={metadata}
              onMetadataUpdated={(updated) => setMetadata(updated)}
            />

            {/* Reader Grid: Chapter Playlist & Reader / Script Studio */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
              {/* Left Column: Chapter List */}
              <div className="lg:col-span-4 h-full">
                <ChapterList
                  chapters={chapters}
                  activeChapterId={activeChapter?.id || null}
                  onSelectChapter={(ch) => setActiveChapter(ch)}
                  onPlayChapter={handleChapterPlayFromList}
                  playingChapterId={playingChapter?.id || null}
                  isPlaying={isPlaying}
                />
              </div>

              {/* Right Column: Chapter Reader & Tools */}
              <div className="lg:col-span-8 h-full">
                <ReaderView
                  chapter={activeChapter}
                  bookId={currentBookId}
                  onPlayNarrator={handlePlayNarrator}
                  onPlayCinematic={handlePlayCinematic}
                  onOpenVoiceStudio={() => setIsVoiceStudioOpen(true)}
                  onChapterUpdated={handleChapterUpdated}
                  isSynthesizing={isSynthesizing}
                />
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Voice Casting Studio Modal */}
      <VoiceStudio
        isOpen={isVoiceStudioOpen}
        onClose={() => setIsVoiceStudioOpen(false)}
        chapter={activeChapter}
        bookId={currentBookId}
        voices={voices}
        onPlayCinematicWithOverrides={handlePlayCinematicWithOverrides}
        isSynthesizing={isSynthesizing}
      />

      {/* AI Gateway Settings Modal (OpenMaus Hub) */}
      <AiGatewayModal
        isOpen={isModelModalOpen}
        onClose={() => setIsModelModalOpen(false)}
        config={modelConfig}
        onConfigUpdated={(updated) => setModelConfig(updated)}
      />

      {/* Persistent Audio Player Bar with Web MediaSession */}
      <AudioPlayerBar
        currentChapter={playingChapter}
        bookTitle={metadata?.title || 'Echo Audiobook'}
        bookAuthor={metadata?.author || 'Echo'}
        audioUrl={audioUrl}
        isPlaying={isPlaying}
        onPlayPause={() => setIsPlaying(!isPlaying)}
        onPreviousChapter={handlePreviousChapter}
        onNextChapter={handleNextChapter}
        voices={voices}
        selectedVoice={selectedVoice}
        onVoiceChange={(v) => setSelectedVoice(v)}
        mode={playbackMode}
      />
    </div>
  );
}
