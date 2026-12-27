'use client';

import React, { useState } from 'react';
import type { Profile } from '@/lib/profile';
import { useAi } from '@/lib/useAi';
import type { ModelConfigResponse } from '@/lib/types';
import { LINK } from './AiSignIn';
import { AiSetup } from './AiSetup';
import { ProfileForm } from './ProfileForm';

interface WelcomeProps {
  profile: Profile;
  onProfile: (profile: Profile) => void;
  config: ModelConfigResponse | null;
  onConfigUpdated: (updated: ModelConfigResponse) => void;
}

const ChooseAi: React.FC<Pick<WelcomeProps, 'config' | 'onConfigUpdated'>> = ({ config, onConfigUpdated }) => {
  const ai = useAi(onConfigUpdated);
  return <AiSetup ai={ai} config={config} card="bg-paper" />;
};

/** The first screens: who is reading (user, 2026-12-27), then the one AI that Echo needs before anything else. A reader
 * who only has to choose an AI again is not asked for their name again. */
export const Welcome: React.FC<WelcomeProps> = ({ profile, onProfile, config, onConfigUpdated }) => {
  const [isNew] = useState(!profile.saved);
  const [step, setStep] = useState<'who' | 'ai'>(isNew ? 'who' : 'ai');

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-xl flex-col justify-center px-4 py-10 font-serif text-ink">
      {isNew && <p className="mb-2 text-sm text-muted">{step === 'who' ? 'Step 1 of 2' : 'Step 2 of 2'}</p>}
      {step === 'who' ? (
        <>
          <h1 className="text-3xl font-semibold">Welcome to Echo</h1>
          <p className="mb-7 mt-2 text-sm leading-relaxed text-muted">Who’s reading? You can change this later.</p>
          <ProfileForm
            profile={profile}
            button="Continue"
            onSaved={(p) => {
              onProfile(p);
              setStep('ai');
            }}
          />
        </>
      ) : (
        <>
          <h1 className="break-words text-3xl font-semibold">Choose your AI{profile.name && `, ${profile.name}`}</h1>
          <p className="mb-6 mt-2 text-sm leading-relaxed text-muted">
            Echo uses it to prepare your books for listening: summaries, character voices and fixing misread words. Pick one to see how to set it up. You
            need only one, and you can change it later.
          </p>
          <ChooseAi config={config} onConfigUpdated={onConfigUpdated} />
          {isNew && (
            <p className="mt-6">
              <button type="button" onClick={() => setStep('who')} className={LINK}>
                Back
              </button>
            </p>
          )}
        </>
      )}
    </main>
  );
};
