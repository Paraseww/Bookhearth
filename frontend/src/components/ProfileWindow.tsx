'use client';

import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { getEchoChoices, getProfile, saveEchoChoices, type EchoChoices } from '@/lib/api';
import { AI_IDS } from '@/lib/ai';
import { useEscapeKey } from '@/lib/hooks';
import { finishedLabel, listenedText, type Profile } from '@/lib/profile';
import { useAi } from '@/lib/useAi';
import type { ModelConfigResponse } from '@/lib/types';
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

/** The reader's own small window (user, 2026-12-27): name and avatar, what they finished and listened to, their AI, and
 * when Echo prepares chapters. */
export const ProfileWindow: React.FC<ProfileWindowProps> = ({ onClose, profile, onProfile, config, onConfigUpdated }) => {
  const ai = useAi(onConfigUpdated);
  const [choices, setChoices] = useState<EchoChoices | null>(null);
  const [editing, setEditing] = useState(false);

  // A sign-in nobody watches any more must not change the AI later.
  const close = () => {
    if (ai.signIn) void ai.cancel();
    onClose();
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
        <div className="mb-5 grid grid-cols-2 border-y border-hairline">
          {number(String(profile.books_finished), finishedLabel(profile.books_finished))}
          {number(listenedText(profile.listened_seconds), 'listened')}
        </div>
        <h3 className="text-lg font-semibold">Your AI</h3>
        <p className="mb-3 text-xs leading-relaxed text-muted">It prepares new chapters. Chapters already prepared stay as they are.</p>
        <AiSetup ai={ai} config={config} first={AI_IDS.find((id) => id === config?.active_provider)} />
        <fieldset className="mt-5 space-y-1.5">
          <legend className="mb-1.5 text-sm font-semibold">Prepare chapters</legend>
          {radio(true, 'By itself, for the open chapter and the next one')}
          {radio(false, 'Only when I ask')}
        </fieldset>
      </div>
    </div>
  );
};
