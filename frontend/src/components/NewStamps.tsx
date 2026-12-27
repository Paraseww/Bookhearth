'use client';

import React, { useState } from 'react';
import { X } from 'lucide-react';
import { saveProfile } from '@/lib/api';
import { rewardOf, stampById } from '@/lib/achievements';
import type { Profile } from '@/lib/profile';
import { PRIMARY, QUIET } from './AiSignIn';
import { Avatar } from './Avatar';
import { StampMark } from './StampMark';

/** On "The End": the stamps this book brought, and the new avatar when there is one. */
export const EndStamps: React.FC<{ ids: string[]; profile: Profile; onProfile: (profile: Profile) => void }> = ({ ids, profile, onProfile }) => {
  const [busy, setBusy] = useState(false);
  const stamps = ids.flatMap((id) => stampById(id) ?? []);
  const reward = ids.map(rewardOf).find(Boolean);
  if (stamps.length === 0) return null;
  const use = () => {
    if (!reward) return;
    setBusy(true);
    saveProfile({ avatar: reward.id }).then(onProfile).catch(() => {}).finally(() => setBusy(false));
  };
  return (
    <div data-end-stamps role="status" className="mt-8">
      <ul className="!m-0 flex list-none flex-wrap justify-center gap-6 !p-0">
        {stamps.map((s) => (
          <li key={s.id} className="!m-0 text-center">
            <StampMark stamp={s} earned className="echo-stamp-press mx-auto h-32 w-32" />
            <span className="mt-2 block text-base font-semibold text-ink">{s.name}</span>
          </li>
        ))}
      </ul>
      {reward && (
        <div className="mx-auto mt-6 flex w-fit items-center gap-4 rounded border border-hairline px-5 py-4 text-left">
          <Avatar id={reward.id} className="h-16 w-16" />
          <div>
            <span className="block text-sm font-semibold text-ink">A new avatar: the {reward.name.toLowerCase()}</span>
            {profile.avatar === reward.id ? (
              <span className="mt-1 block text-sm text-muted">It’s your avatar now.</span>
            ) : (
              <button type="button" onClick={use} disabled={busy} className={`${PRIMARY} mt-2`}>
                Use the {reward.name.toLowerCase()}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

/** Anywhere else: one small card, only while no voice plays, until it is opened or closed. */
export const StampNote: React.FC<{ ids: string[]; raised: boolean; onOpen: () => void; onClose: () => void }> = ({ ids, raised, onOpen, onClose }) => {
  const stamps = ids.flatMap((id) => stampById(id) ?? []);
  if (stamps.length === 0) return null;
  const last = stamps[stamps.length - 1];
  return (
    <div
      role="status"
      data-stamp-note
      className={`fixed right-4 z-40 flex max-w-[calc(100vw-2rem)] items-center gap-3 rounded border border-line bg-paper py-3 pl-3 pr-9 font-serif text-ink ${raised ? 'bottom-32' : 'bottom-4'}`}
    >
      <StampMark stamp={last} earned className="h-16 w-16 shrink-0" />
      <div>
        <p className="text-xs text-muted">{stamps.length === 1 ? 'You earned a stamp' : `You earned ${stamps.length} stamps`}</p>
        <p className="text-sm font-semibold">{stamps.length === 1 ? last.name : stamps.slice(-3).map((s) => s.name).join(', ')}</p>
        <button type="button" onClick={onOpen} className={`${QUIET} mt-1.5`}>
          See your achievements
        </button>
      </div>
      <button type="button" onClick={onClose} aria-label="Close" className="absolute right-1.5 top-1.5 rounded p-1 hover:bg-page">
        <X className="h-4 w-4" />
      </button>
    </div>
  );
};
