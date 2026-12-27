'use client';

import React, { useEffect, useState } from 'react';
import { ArrowLeft, ChevronRight, X } from 'lucide-react';
import { getEchoChoices, getProfile, saveEchoChoices, type EchoChoices } from '@/lib/api';
import { AI_IDS, AI_NAMES } from '@/lib/ai';
import { useEscapeKey } from '@/lib/hooks';
import { finishedLabel, listenedText, type Profile } from '@/lib/profile';
import { useAi } from '@/lib/useAi';
import type { ModelConfigResponse } from '@/lib/types';
import { AiLogo } from './AiLogo';
import { AiSetup } from './AiSetup';
import { LINK } from './AiSignIn';
import { Avatar } from './Avatar';
import { ProfileForm } from './ProfileForm';

interface ProfileWindowProps {
  onClose: () => void;
  profile: Profile;
  onProfile: (profile: Profile) => void;
  config: ModelConfigResponse | null;
  onConfigUpdated: (updated: ModelConfigResponse) => void;
}

/** The reader's own small window (user, 2026-12-27): name and avatar, what they finished and listened to, and under them
 * one row for each section. A section opens as its own page in the window, so more of them can be added. */
export const ProfileWindow: React.FC<ProfileWindowProps> = ({ onClose, profile, onProfile, config, onConfigUpdated }) => {
  const ai = useAi(onConfigUpdated);
  const [choices, setChoices] = useState<EchoChoices | null>(null);
  const [editing, setEditing] = useState(false);
  const inUse = AI_IDS.find((id) => id === config?.active_provider) ?? null;
  const trouble = Boolean(config && !config.configured);
  // "Check your AI" on the button leads straight to it.
  const [section, setSection] = useState<'ai' | null>(trouble ? 'ai' : null);

  // A sign-in nobody watches any more must not change the AI later.
  const leaveAi = () => {
    if (ai.signIn) void ai.cancel();
  };
  const close = () => {
    leaveAi();
    onClose();
  };
  const back = () => {
    leaveAi();
    setSection(null);
  };
  useEscapeKey(true, close);

  useEffect(() => {
    let live = true;
    getEchoChoices().then((c) => live && setChoices(c)).catch(() => {});
    getProfile().then((p) => live && onProfile(p)).catch(() => {}); // the numbers of now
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

  const number = (value: string, label: string) => (
    <div className="py-3 [&+&]:border-l [&+&]:border-hairline [&+&]:pl-5">
      <p className="text-2xl font-semibold leading-tight">{value}</p>
      <p className="text-xs text-muted">{label}</p>
    </div>
  );

  return (
    <div onClick={close} className="fixed inset-0 z-50 flex items-center justify-center bg-[color-mix(in_srgb,var(--ink)_35%,transparent)] p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Your profile"
        onClick={(e) => e.stopPropagation()}
        className="relative max-h-[92vh] w-full max-w-lg overflow-y-auto rounded border border-line bg-paper p-6 font-serif text-ink"
      >
        <button type="button" onClick={close} aria-label="Close" className="absolute right-4 top-4 rounded p-1 text-ink transition hover:bg-page">
          <X className="h-5 w-5" />
        </button>
        {section === 'ai' ? (
          <>
            <div className="mb-1 flex items-center gap-2 pr-10">
              <button type="button" autoFocus onClick={back} aria-label="Back to your profile" className="-ml-1.5 rounded p-1.5 text-ink transition hover:bg-page">
                <ArrowLeft className="h-5 w-5" />
              </button>
              <h2 className="text-2xl font-semibold leading-tight">AI models</h2>
            </div>
            <p className="mb-4 text-xs leading-relaxed text-muted">Your AI prepares new chapters. Chapters already prepared stay as they are.</p>
            <AiSetup ai={ai} config={config} first={inUse} />
            <fieldset className="mt-5 space-y-1.5">
              <legend className="mb-1.5 text-sm font-semibold">Prepare chapters</legend>
              {radio(true, 'By itself, for the open chapter and the next one')}
              {radio(false, 'Only when I ask')}
            </fieldset>
          </>
        ) : (
          <>
            {editing ? (
              <div className="pb-6 pr-0 pt-6">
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
              <div className="flex items-center gap-4 pb-5 pr-10">
                <Avatar id={profile.avatar} className="h-16 w-16" />
                <div className="min-w-0">
                  <h2 className="break-words text-2xl font-semibold leading-tight">{profile.name || 'Your profile'}</h2>
                  <button type="button" onClick={() => setEditing(true)} className={`${LINK} mt-1`}>
                    {profile.name ? 'Change name or avatar' : 'Add your name'}
                  </button>
                </div>
              </div>
            )}
            <div className="grid grid-cols-2 border-y border-hairline">
              {number(String(profile.books_finished), finishedLabel(profile.books_finished))}
              {number(listenedText(profile.listened_seconds), 'listened')}
            </div>
            <button
              type="button"
              onClick={() => setSection('ai')}
              className="-mx-2 -mb-2 mt-2 flex w-[calc(100%+1rem)] items-center gap-3 rounded px-2 py-3 text-left transition hover:bg-page"
            >
              {inUse && <AiLogo id={inUse} className="h-6 w-6 shrink-0" />}
              <span className="min-w-0 flex-1 text-base font-semibold">AI models</span>
              <span className="text-sm text-muted">{trouble ? 'Check your AI' : inUse && `${AI_NAMES[inUse]} in use`}</span>
              <ChevronRight aria-hidden="true" className="h-4 w-4 shrink-0 text-muted" />
            </button>
          </>
        )}
      </div>
    </div>
  );
};
