'use client';

import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { getEchoChoices, getProfile, getShelfChapters, saveEchoChoices, type EchoChoices } from '@/lib/api';
import { AI_IDS } from '@/lib/ai';
import { useEscapeKey } from '@/lib/hooks';
import { finishedLabel, listenedText, type Profile } from '@/lib/profile';
import { notesByBook, type NoteItem, type ProfileBook, type ShelfChapter } from '@/lib/profileBooks';
import type { ChapterBubble, Highlight } from '@/lib/highlights';
import { useAi } from '@/lib/useAi';
import type { ModelConfigResponse } from '@/lib/types';
import { AchievementsSection } from './AchievementsSection';
import { AllNotes, NotesLine } from './AllNotes';
import { AiSetup } from './AiSetup';
import { LINK } from './AiSignIn';
import { Avatar } from './Avatar';
import { FavouriteBooks, type FavouriteBook } from './FavouriteBooks';
import { ProfileForm } from './ProfileForm';
import { ReadingNow } from './ReadingNow';
import { ColoursSection, ListeningSection, StorageSection, type ColoursProps, type ListeningProps } from './ProfileSections';

interface ProfileWindowProps {
  onClose: () => void;
  profile: Profile;
  onProfile: (profile: Profile) => void;
  config: ModelConfigResponse | null;
  onConfigUpdated: (updated: ModelConfigResponse) => void;
  favourites: FavouriteBook[];
  onOpenBook: (id: string) => void;
  /** The book the reader is in, and how far. */
  readingNow: (ProfileBook & { percent: number }) | null;
  /** Listening speed: the time left follows it, like the listening bar. */
  listenRate: number;
  annotated: (ProfileBook & { highlights?: Highlight[]; chapter_notes?: ChapterBubble[] })[];
  onOpenNote: (bookId: string, note: NoteItem) => void;
  listening: ListeningProps;
  colours: ColoursProps;
  /** Before the saved voices are cleared: nothing may go on playing from them. */
  onVoicesCleared: () => void;
  /** The tour that new readers get, once more. */
  onTour: () => void;
  /** Where it opens; a trouble with the AI comes first. */
  openAt?: Section;
}

const SECTIONS = ['Profile', 'Achievements', 'AI models', 'Listening', 'Colours', 'Storage'] as const;
export type Section = (typeof SECTIONS)[number];

/** The reader's own window (user, 2026-12-27, picked C): the sections in a list at the left, like most programs. A new
 * section is one more name in the list. */
export const ProfileWindow: React.FC<ProfileWindowProps> = ({ onClose, profile, onProfile, config, onConfigUpdated, favourites, onOpenBook, readingNow, listenRate, annotated, onOpenNote, listening, colours, onVoicesCleared, onTour, openAt = 'Profile' }) => {
  const ai = useAi(onConfigUpdated);
  const [choices, setChoices] = useState<EchoChoices | null>(null);
  const [editing, setEditing] = useState(false);
  const [chapters, setChapters] = useState<Record<string, ShelfChapter[]>>({});
  const [notesOpen, setNotesOpen] = useState(false);
  const notes = notesByBook(annotated, chapters);
  // "Check your AI" on the button leads straight to it.
  const [section, setSection] = useState<Section>(config && !config.configured ? 'AI models' : openAt);

  // A sign-in nobody watches any more must not change the AI later.
  const leaveAi = () => {
    if (ai.signIn) void ai.cancel();
  };
  const close = () => {
    leaveAi();
    onClose();
  };
  const open = (next: Section) => {
    if (next === section) return setNotesOpen(false);
    leaveAi();
    setEditing(false);
    setNotesOpen(false);
    setSection(next);
  };
  useEscapeKey(true, close);

  useEffect(() => {
    let live = true;
    getEchoChoices().then((c) => live && setChoices(c)).catch(() => {});
    getProfile().then((p) => live && onProfile(p)).catch(() => {}); // the numbers of now
    getShelfChapters().then((c) => live && setChapters(c)).catch(() => {});
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when it opens
  }, []);

  const choose = (aiAuto: boolean) => {
    setChoices((c) => (c ? { ...c, ai_auto: aiAuto } : c));
    saveEchoChoices({ ai_auto: aiAuto }).then(setChoices).catch(() => {});
  };

  const radio = (value: boolean, label: string) => (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input
        type="radio"
        name="prepare-chapters"
        className="accent-[var(--ink)]"
        checked={choices?.ai_auto === value}
        disabled={!choices}
        onChange={() => choose(value)}
      />
      {label}
    </label>
  );

  const number = (value: string, label: string, hint?: string) => (
    <div title={hint} className="py-3 [&+&]:border-l [&+&]:border-hairline [&+&]:pl-3 sm:[&+&]:pl-5">
      <p className="whitespace-nowrap text-base font-semibold leading-tight sm:text-2xl">{value}</p>
      <p className="text-xs text-muted">{label}</p>
    </div>
  );

  const pages: Record<Section, () => React.ReactNode> = {
    Profile: () => (
      <>
        {editing ? (
          <div className="pb-6">
            <ProfileForm
              profile={profile}
              button="Save"
              onCancel={() => setEditing(false)}
              onSaved={(p) => {
                onProfile(p);
                setEditing(false);
              }}
            />
          </div>
        ) : (
          <div className="flex items-center gap-4 pb-6">
            <Avatar id={profile.avatar} className="h-20 w-20" />
            <div className="min-w-0">
              <p className="break-words text-xl font-semibold leading-tight">{profile.name || 'No name yet'}</p>
              <button type="button" onClick={() => setEditing(true)} className={`${LINK} mt-1`}>
                {profile.name ? 'Change name or avatar' : 'Add your name'}
              </button>
            </div>
          </div>
        )}
        <div className="grid grid-cols-3 border-y border-hairline">
          {number(String(profile.books_finished), finishedLabel(profile.books_finished, profile.books_this_year))}
          {number(listenedText(profile.listened_seconds), 'listened in total')}
          {number(listenedText(profile.daily_seconds), 'average a day', 'Over the last 7 days')}
        </div>
        {readingNow && (
          <ReadingNow
            book={readingNow}
            chapters={chapters[readingNow.id]}
            rate={listenRate}
            dailySeconds={profile.daily_seconds}
            onOpen={() => {
              close();
              onOpenBook(readingNow.id);
            }}
          />
        )}
        <FavouriteBooks
          books={favourites}
          onOpen={(id) => {
            close();
            onOpenBook(id);
          }}
        />
        <NotesLine count={notes.reduce((n, b) => n + b.items.length, 0)} onOpen={() => setNotesOpen(true)} />
        <p className="mt-5">
          <button
            type="button"
            onClick={() => {
              close();
              onTour();
            }}
            className={LINK}
          >
            See the tour again
          </button>
        </p>
      </>
    ),
    Achievements: () => <AchievementsSection profile={profile} onProfile={onProfile} />,
    'AI models': () => (
      <>
        <p className="mb-4 text-xs leading-relaxed text-muted">Your AI prepares new chapters. Chapters already prepared stay as they are.</p>
        <AiSetup ai={ai} config={config} first={AI_IDS.find((id) => id === config?.active_provider)} />
        <fieldset className="mt-5 space-y-1.5">
          <legend className="mb-1.5 text-sm font-semibold">Prepare chapters</legend>
          {radio(true, 'By itself, for the open chapter and the next one')}
          {radio(false, 'Only when I ask')}
        </fieldset>
      </>
    ),
    Listening: () => <ListeningSection {...listening} />,
    Colours: () => <ColoursSection {...colours} />,
    Storage: () => <StorageSection onCleared={onVoicesCleared} />,
  };

  return (
    <div onClick={close} className="fixed inset-0 z-50 flex items-center justify-center bg-[color-mix(in_srgb,var(--ink)_35%,transparent)] p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Your profile"
        onClick={(e) => e.stopPropagation()}
        className="relative flex h-[36rem] max-h-[92vh] w-full max-w-3xl flex-col overflow-hidden rounded border border-line bg-paper font-sans text-ink sm:flex-row"
      >
        <nav aria-label="Sections" className="shrink-0 border-b border-hairline bg-page p-3 sm:w-48 sm:border-b-0 sm:border-r sm:py-5">
          <div className="mb-4 hidden items-center gap-2.5 px-2.5 sm:flex">
            <Avatar id={profile.avatar} className="h-9 w-9" />
            <span className="min-w-0 truncate text-sm font-semibold">{profile.name || 'You'}</span>
          </div>
          <div className="flex flex-wrap gap-1 pr-8 sm:flex-col sm:pr-0">
            {SECTIONS.map((name) => (
              <button
                key={name}
                type="button"
                onClick={() => open(name)}
                aria-current={section === name ? 'page' : undefined}
                className={`rounded border px-2.5 py-1.5 text-left text-sm outline-offset-2 transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ink)] ${
                  section === name ? 'border-hairline bg-paper font-semibold' : 'border-transparent hover:bg-paper'
                }`}
              >
                {name}
              </button>
            ))}
          </div>
        </nav>
        <div className="min-h-0 min-w-0 flex-1 overflow-y-auto p-6">
          <h2 className="mb-4 pr-10 font-serif text-2xl font-semibold leading-tight">{notesOpen ? 'Notes and highlights' : section}</h2>
          {notesOpen ? (
            <AllNotes
              books={notes}
              onBack={() => setNotesOpen(false)}
              onOpen={(id, note) => {
                close();
                onOpenNote(id, note);
              }}
            />
          ) : (
            pages[section]()
          )}
        </div>
        <button type="button" onClick={close} aria-label="Close" className="absolute right-3 top-3 rounded p-1.5 text-ink transition hover:bg-page">
          <X className="h-5 w-5" />
        </button>
      </div>
    </div>
  );
};
