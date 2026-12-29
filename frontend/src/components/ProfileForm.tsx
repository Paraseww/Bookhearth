'use client';

import React, { useState } from 'react';
import { saveProfile } from '@/lib/api';
import { REWARDS } from '@/lib/achievements';
import { AVATARS, MAX_NAME, type Profile } from '@/lib/profile';
import { PRIMARY, QUIET } from './AiSignIn';
import { Avatar } from './Avatar';

interface ProfileFormProps {
  profile: Profile;
  button: string;
  onSaved: (profile: Profile) => void;
  onCancel?: () => void;
}

interface AvatarPickerProps {
  value: string;
  onChange: (id: string) => void;
  /** Avatars won with achievements. */
  rewards?: string[];
  className: string;
}

export const AvatarPicker: React.FC<AvatarPickerProps> = ({ value, onChange, rewards = [], className }) => (
  <div className={`grid ${className}`}>
    {[...AVATARS, ...REWARDS.filter((r) => rewards.includes(r.id))].map((a) => (
      <label key={a.id} title={a.name} className="cursor-pointer">
        <input
          type="radio"
          name="avatar"
          value={a.id}
          checked={value === a.id}
          onChange={() => onChange(a.id)}
          aria-label={a.name}
          className="peer sr-only"
        />
        <span className="block rounded-full border-2 border-transparent p-1 transition hover:border-hairline peer-checked:border-ink peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[var(--accent)]">
          <Avatar id={a.id} className="h-auto w-full" />
        </span>
      </label>
    ))}
  </div>
);

/** The reader's name and avatar, in the profile window; a new reader fills in a card (ReaderCard). */
export const ProfileForm: React.FC<ProfileFormProps> = ({ profile, button, onSaved, onCancel }) => {
  const [name, setName] = useState(profile.name);
  const [avatar, setAvatar] = useState(profile.avatar);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState(false);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setProblem(false);
    try {
      onSaved(await saveProfile({ name, avatar }));
    } catch {
      setProblem(true);
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save} className="text-ink">
      <div className="flex items-center gap-5">
        <Avatar id={avatar} className="h-20 w-20" />
        <label className="min-w-0 flex-1 text-sm font-semibold">
          Your name
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={MAX_NAME}
            autoComplete="off"
            spellCheck={false}
            className="mt-1.5 block w-full rounded border border-line bg-paper px-3 py-2 text-lg font-normal text-ink focus:border-ink focus:outline-none"
          />
        </label>
      </div>
      <fieldset className="mt-6">
        <legend className="mb-2 text-sm font-semibold">Your avatar</legend>
        <AvatarPicker value={avatar} onChange={setAvatar} rewards={profile.rewards} className="grid-cols-4 gap-3 sm:grid-cols-6" />
      </fieldset>
      {problem && (
        <p role="alert" className="mt-4 text-sm">
          Bookhearth could not save that. Try again.
        </p>
      )}
      <div className="mt-6 flex items-center justify-between gap-3">
        <span className="text-xs text-muted">This stays on your computer.</span>
        <span className="flex items-center gap-2">
          {onCancel && (
            <button type="button" onClick={onCancel} className={QUIET}>
              Cancel
            </button>
          )}
          <button type="submit" disabled={saving} className={PRIMARY}>
            {saving ? 'One moment…' : button}
          </button>
        </span>
      </div>
    </form>
  );
};
