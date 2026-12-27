'use client';

import React, { useEffect, useState } from 'react';
import { clearSavedVoices, getSavedVoices } from '@/lib/api';
import type { ReaderDisplaySettings } from '@/lib/settings';
import { timeOf } from '@/lib/wallpapers';
import { WallpaperChoice } from './WallpaperChoice';
import { SLEEP_CHOICES, sleepLabel } from '@/lib/sleepTimer';
import { sizeText } from '@/lib/storageText';
import type { VoiceInfo } from '@/lib/types';
import { PRIMARY, QUIET } from './AiSignIn';
import { ChoiceButtons } from './ChoiceButtons';
import { Switch } from './Switch';
import { ThemeSwatches } from './ThemeSwatches';

export interface ListeningProps {
  voices: VoiceInfo[];
  narrator: string;
  onNarrator: (voiceId: string) => void;
  /** A voice is being made ready: the narrator can't change just now. */
  busy: boolean;
  characterVoices: boolean;
  onCharacterVoices: (on: boolean) => void;
  sleep: number;
  onSleep: (minutes: number) => void;
}

/** The same choices as in the Voices panel and the player, here also without opening a book. */
export const ListeningSection: React.FC<ListeningProps> = (p) => (
  <div className="space-y-7">
    <ChoiceButtons
      label="Narrator"
      hint="The main voice of every book."
      options={p.voices.map((v) => ({ value: v.id, name: v.name }))}
      value={p.narrator}
      onChange={p.onNarrator}
      disabled={p.busy}
    />
    <Switch label="Character voices" hint="The people in the story speak in their own voices." checked={p.characterVoices} onChange={p.onCharacterVoices} />
    <ChoiceButtons
      label="Sleep timer"
      hint="Stops the voice after this long, every time you listen. For one night only, use the moon in the player."
      options={SLEEP_CHOICES.map((m) => ({ value: m, name: sleepLabel(m) }))}
      value={p.sleep}
      onChange={p.onSleep}
    />
  </div>
);

export interface ColoursProps {
  settings: ReaderDisplaySettings;
  onChange: (updated: ReaderDisplaySettings) => void;
  /** Windows is set to dark now. */
  windowsIsDark: () => boolean;
}

export const ColoursSection: React.FC<ColoursProps> = ({ settings, onChange, windowsIsDark }) => (
  <div className="space-y-7">
    <ThemeSwatches theme={settings.theme} onPick={(theme) => onChange({ ...settings, theme, sameAsWindows: false })} />
    <Switch
      label="Same as Windows"
      hint="Night when Windows is dark, Cream when it is light."
      checked={settings.sameAsWindows}
      onChange={(on) => onChange({ ...settings, sameAsWindows: on, theme: on ? (windowsIsDark() ? 'dark' : 'cream') : settings.theme })}
    />
    <WallpaperChoice
      time={timeOf(settings.theme)}
      picks={settings.wallpapers}
      onPick={(wallpapers) => onChange({ ...settings, wallpapers })}
    />
  </div>
);

export const StorageSection: React.FC<{ onCleared: () => void }> = ({ onCleared }) => {
  const [bytes, setBytes] = useState<number | null>(null);
  const [step, setStep] = useState<'shown' | 'asking' | 'clearing'>('shown');
  const [note, setNote] = useState('');

  useEffect(() => {
    let live = true;
    getSavedVoices().then((s) => live && setBytes(s.bytes)).catch(() => {});
    return () => {
      live = false;
    };
  }, []);

  const clear = async () => {
    setStep('clearing');
    setNote('');
    try {
      const before = bytes ?? 0;
      onCleared();
      const { bytes: left } = await clearSavedVoices();
      setBytes(left);
      setNote(`Freed ${sizeText(Math.max(0, before - left))}.`);
    } catch {
      setNote('Echo could not do that. Try again.');
    }
    setStep('shown');
  };

  return (
    <div>
      <div className="flex items-center justify-between gap-4">
        <div className="min-w-0">
          <p className="text-sm">Saved voices</p>
          <p className="text-2xl font-semibold leading-tight">{bytes === null ? '…' : bytes === 0 ? 'Nothing saved' : sizeText(bytes)}</p>
        </div>
        {step === 'shown' && bytes !== null && bytes > 0 && (
          <button type="button" onClick={() => setStep('asking')} className={`${QUIET} shrink-0`}>
            Free up space
          </button>
        )}
      </div>
      <p className="mt-2 text-xs leading-relaxed text-muted">Echo keeps the voices it has made, so you can listen again without waiting.</p>
      {step !== 'shown' && (
        <div role="group" aria-label="Free up space" className="mt-4 rounded border border-hairline bg-page p-4">
          <p className="text-sm leading-relaxed">Your books, notes and places stay. Echo makes a voice again when you listen, so it needs a short wait then.</p>
          <div className="mt-3 flex gap-2">
            <button type="button" onClick={clear} disabled={step === 'clearing'} className={PRIMARY}>
              {step === 'clearing' ? 'One moment…' : 'Free up space'}
            </button>
            <button type="button" onClick={() => setStep('shown')} disabled={step === 'clearing'} className={QUIET}>
              Cancel
            </button>
          </div>
        </div>
      )}
      <p role="status" className="mt-3 text-sm">
        {note}
      </p>
    </div>
  );
};
