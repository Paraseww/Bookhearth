'use client';

import React, { useState } from 'react';
import { AI_NAMES } from '@/lib/ai';
import type { Profile } from '@/lib/profile';
import { AI_PAGE, CARD_PAGE, TOUR_WINDOWS, footText } from '@/lib/tour';
import type { ModelConfigResponse } from '@/lib/types';
import { useAi } from '@/lib/useAi';
import { useEscapeKey } from '@/lib/hooks';
import { useAiSetup } from './AiSetup';
import { ReaderCard, ReaderCardForm, type CardDraft } from './ReaderCard';
import { Storybook, type ColourChoice } from './Storybook';
import { TourPicture, TourText } from './TourPages';

interface WelcomeProps {
  profile: Profile;
  onProfile: (profile: Profile) => void;
  config: ModelConfigResponse | null;
  onConfigUpdated: (updated: ModelConfigResponse) => void;
  /** An AI is chosen: the shelf can open. */
  ready: boolean;
  onShelf: () => void;
  colours: ColourChoice;
}

/** The first screens, one book (user, 2026-12-27): the tour, the reader's card, and the one AI that Echo needs before
 * anything else. A reader who only has to choose an AI again finds the book open at that page. */
export const Welcome: React.FC<WelcomeProps> = ({ profile, onProfile, config, onConfigUpdated, ready, onShelf, colours }) => {
  const [isNew] = useState(!profile.saved);
  const [page, setPage] = useState(isNew ? 1 : AI_PAGE);
  const [draft, setDraft] = useState<CardDraft>({ name: profile.name, avatar: profile.avatar, made: false });
  const ai = useAi(onConfigUpdated);
  const { picked, pick, notices, logos, panel } = useAiSetup({ ai, config });

  const active = config?.active_provider;
  const name = profile.name && `, ${profile.name}`;
  const allSet = ready && config?.configured && (picked === null || picked === active);

  const aiText = () => {
    if (allSet && active) {
      return (
        <div role="status">
          <h1 className="tour-h1-small">You’re all set{name}!</h1>
          <p className="tour-say">{AI_NAMES[active as keyof typeof AI_NAMES] ?? 'Your AI'} is ready to help.</p>
          <p className="tour-small">Your shelf is waiting for its first book. You can change your AI at any time in your profile.</p>
          <div className="tour-buttons">
            <button type="button" autoFocus data-tour-main className="tour-go" onClick={onShelf}>
              Go to my shelf
            </button>
          </div>
        </div>
      );
    }
    if (picked) {
      return (
        <section aria-label={AI_NAMES[picked]} className="tour-setup">
          {notices}
          {panel}
          <div className="tour-buttons">
            <button type="button" className="tour-back" onClick={() => pick(null)}>
              Back
            </button>
            {ready && (
              <button type="button" className="tour-skip" onClick={onShelf}>
                Go to my shelf
              </button>
            )}
          </div>
        </section>
      );
    }
    return (
      <>
        <h1 className="tour-h1-small">Choose your AI</h1>
        <p className="tour-say">You need only one{name}.</p>
        {notices}
        <p className="tour-small">
          It writes the summaries, finds out who is speaking, and fixes misread words. Pick one of the four to see how to set it up.
        </p>
        <p className="tour-small">
          Already pay for one? Pick that. If not, <b>ChatGPT</b> and <b>Gemini</b> also work with a free account.
        </p>
        {isNew && (
          <div className="tour-buttons">
            <button type="button" className="tour-back" onClick={() => setPage(CARD_PAGE)}>
              Back
            </button>
          </div>
        )}
      </>
    );
  };

  const back = () => setPage((p) => p - 1);
  const next = () => setPage((p) => p + 1);
  return (
    <Storybook
      page={page}
      colours={colours}
      foot={(n) => (isNew ? footText(n, false) : '')}
      onBack={isNew && page > 1 && page <= CARD_PAGE ? back : undefined}
      onNext={page <= TOUR_WINDOWS ? next : undefined}
      left={(n) =>
        n <= TOUR_WINDOWS ? (
          <TourPicture page={n} />
        ) : n === CARD_PAGE ? (
          <ReaderCard draft={draft} />
        ) : (
          <div className="tour-ais">{logos('bg-paper px-2 pb-4 pt-5', 'h-10 w-10')}</div>
        )
      }
      right={(n) =>
        n <= TOUR_WINDOWS ? (
          <TourText page={n} onBack={back} onNext={next} onSkip={() => setPage(CARD_PAGE)} />
        ) : n === CARD_PAGE ? (
          <ReaderCardForm draft={draft} onDraft={setDraft} onSaved={onProfile} onBack={back} onNext={next} />
        ) : (
          aiText()
        )
      }
    />
  );
};

/** The tour once more, over the shelf: from the profile. */
export const TourAgain: React.FC<{ colours: ColourChoice; onClose: () => void }> = ({ colours, onClose }) => {
  const [page, setPage] = useState(1);
  useEscapeKey(true, onClose);
  const back = () => setPage((p) => p - 1);
  const next = () => (page < TOUR_WINDOWS ? setPage(page + 1) : onClose());
  return (
    <div role="dialog" aria-modal="true" aria-label="The tour of Bookhearth" className="fixed inset-0 z-50 overflow-y-auto">
      <Storybook
        page={page}
        colours={colours}
        foot={(n) => footText(n, true)}
        onBack={page > 1 ? back : undefined}
        onNext={page < TOUR_WINDOWS ? next : undefined}
        left={(n) => <TourPicture page={n} />}
        right={(n) => <TourText page={n} again onBack={back} onNext={next} onSkip={onClose} />}
      />
    </div>
  );
};
