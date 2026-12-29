'use client';

import React, { useState } from 'react';
import { saveProfile } from '@/lib/api';
import { MAX_NAME, type Profile } from '@/lib/profile';
import { Avatar } from './Avatar';
import { AvatarPicker } from './ProfileForm';

export interface CardDraft {
  name: string;
  avatar: string;
  /** Saved and stamped. */
  made: boolean;
}

const WelcomeStamp: React.FC = () => {
  const today = new Date();
  return (
    <svg className="tour-welcome-stamp" viewBox="-50 -50 100 100" aria-hidden="true">
      <circle r="46" fill="none" stroke="currentColor" strokeWidth="2.2" />
      <circle r="30" fill="none" stroke="currentColor" />
      <defs>
        <path id="tour-stamp-top" d="M-35 0A35 35 0 0 1 35 0" />
        <path id="tour-stamp-foot" d="M-41 0A41 41 0 0 0 41 0" />
      </defs>
      <g fill="currentColor" textAnchor="middle" className="font-serif font-semibold">
        <text fontSize="9" letterSpacing="2">
          <textPath href="#tour-stamp-top" startOffset="50%">
            WELCOME
          </textPath>
        </text>
        <text fontSize="9" letterSpacing="2">
          <textPath href="#tour-stamp-foot" startOffset="50%">
            BOOKHEARTH
          </textPath>
        </text>
        <text y="-3" fontSize="11">
          {today.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }).toUpperCase()}
        </text>
        <text y="12" fontSize="13">
          {today.getFullYear()}
        </text>
      </g>
    </svg>
  );
};

/** The reader's card, filled in while they type (user liked it, 2026-12-27). */
export const ReaderCard: React.FC<{ draft: CardDraft }> = ({ draft }) => (
  <div className="tour-card">
    <div className="tour-card-head">
      <span>
        Bookhearth
      </span>
      <small>Reader’s card</small>
    </div>
    <div className="tour-card-body">
      <Avatar key={draft.avatar} id={draft.avatar} className="tour-card-face" />
      <dl>
        <dt>Name</dt>
        <dd className="tour-hand">{draft.name}</dd>
        <dt>Reading since</dt>
        <dd>{new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })}</dd>
      </dl>
    </div>
    <div className="tour-card-rows" aria-hidden="true">
      <i />
      <i />
      <i />
    </div>
    {draft.made && <WelcomeStamp />}
  </div>
);

interface ReaderCardFormProps {
  draft: CardDraft;
  onDraft: (draft: CardDraft) => void;
  onSaved: (profile: Profile) => void;
  onBack: () => void;
  onNext: () => void;
}

export const ReaderCardForm: React.FC<ReaderCardFormProps> = ({ draft, onDraft, onSaved, onBack, onNext }) => {
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState(false);

  const make = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setProblem(false);
    try {
      const saved = await saveProfile({ name: draft.name, avatar: draft.avatar });
      onSaved(saved);
      onDraft({ name: saved.name, avatar: saved.avatar, made: true });
    } catch {
      setProblem(true);
    } finally {
      setSaving(false);
    }
  };

  if (draft.made) {
    return (
      <div role="status">
        <h1 className="tour-h1-small">Welcome to Bookhearth{draft.name && `, ${draft.name}`}!</h1>
        <p className="tour-say">We’re glad you’re here.</p>
        <p className="tour-small">One last thing: choose the AI that will prepare your books. Then your shelf is ready for its first book.</p>
        <div className="tour-buttons">
          <button type="button" autoFocus data-tour-main className="tour-go" onClick={onNext}>
            Choose my AI
          </button>
          <button type="button" className="tour-skip" onClick={() => onDraft({ ...draft, made: false })}>
            Change my card
          </button>
        </div>
      </div>
    );
  }
  return (
    <form onSubmit={make}>
      <h1 className="tour-h1-small">Now, who’s reading?</h1>
      <p className="tour-small tour-close">This makes your reader’s card. You can change it later.</p>
      <label className="tour-label">
        What should we call you?
        <input
          type="text"
          data-tour-main
          value={draft.name}
          onChange={(e) => onDraft({ ...draft, name: e.target.value })}
          maxLength={MAX_NAME}
          autoComplete="off"
          spellCheck={false}
        />
      </label>
      <fieldset>
        <legend className="tour-label">Pick your avatar</legend>
        <AvatarPicker value={draft.avatar} onChange={(avatar) => onDraft({ ...draft, avatar })} className="grid-cols-6 gap-1" />
      </fieldset>
      {problem && (
        <p role="alert" className="tour-small">
          Bookhearth could not save that. Try again.
        </p>
      )}
      <div className="tour-buttons">
        <button type="button" className="tour-back" onClick={onBack}>
          Back
        </button>
        <button type="submit" disabled={saving} className="tour-go">
          {saving ? 'One moment…' : 'Make my card'}
        </button>
        <span className="tour-stays">Stays on your computer</span>
      </div>
    </form>
  );
};
