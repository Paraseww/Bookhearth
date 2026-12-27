'use client';

import React, { useEffect, useRef, useState } from 'react';
import { STAMPS, stampById } from '@/lib/achievements';
import { clock, wordAt } from '@/lib/tour';
import { LISTEN_WORDS, VOICES_WORDS, type ClipWord, type Speaker } from '@/lib/tourClips';
import { Avatar } from './Avatar';
import { StampMark } from './StampMark';
import { TourPortrait } from './TourPortraits';

const Icon: React.FC<{ d: string }> = ({ d }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={d} />
  </svg>
);

const ring = (cx: number, cy: number, r: number) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`;

const WORD_MS = 330;
const REST_WORDS = 5;

/** The line under a title, lit word by word like a book that is read aloud. */
export const Tagline: React.FC<{ text: string; still?: boolean }> = ({ text, still = false }) => {
  const words = text.split(' ');
  const [at, setAt] = useState(-1);
  useEffect(() => {
    if (still || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const timer = window.setInterval(() => setAt((i) => (i + 1) % (words.length + REST_WORDS)), WORD_MS);
    return () => window.clearInterval(timer);
  }, [still, words.length]);
  return (
    <p className="tour-say">
      {words.map((w, i) => (
        <React.Fragment key={i}>
          <span className={i === at ? 'tour-lit' : undefined}>{w}</span>{' '}
        </React.Fragment>
      ))}
    </p>
  );
};

/** One of the two short voices: where it is, and the button that starts and stops it. */
function useClip(src: string) {
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [ms, setMs] = useState(-1);
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const look = () => {
      if (audio.current) setMs(audio.current.currentTime * 1000);
      frame = requestAnimationFrame(look);
    };
    look();
    return () => cancelAnimationFrame(frame);
  }, [playing]);
  // The page turns away: the voice stops with it.
  useEffect(() => {
    const a = audio.current;
    return () => a?.pause();
  }, []);
  const player = (
    <>
      <audio
        ref={audio}
        src={src}
        preload="auto"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => {
          setPlaying(false);
          setMs(-1);
        }}
      />
      <button
        type="button"
        aria-label={playing ? 'Pause' : 'Hear it'}
        className={`tour-play ${playing ? 'tour-playing' : ''}`}
        onClick={() => {
          const a = audio.current;
          if (a?.paused) void a.play().catch(() => setPlaying(false));
          else a?.pause();
        }}
      >
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d={playing ? 'M6 5h4v14H6zM14 5h4v14h-4z' : 'M7 4.5v15l12-7.5z'} />
        </svg>
        {!playing && (ms > 0 ? 'Go on' : 'Hear it')}
      </button>
    </>
  );
  return { ms, player };
}

const ReadWords: React.FC<{ words: readonly ClipWord[]; at: number }> = ({ words, at }) => (
  <p>
    {words.map((w, i) => (
      <React.Fragment key={i}>
        {w.opens && <br />}
        <span className={i === at ? 'tour-word' : at >= 0 && w.part === words[at].part ? 'tour-part' : undefined}>{w.text} </span>
      </React.Fragment>
    ))}
  </p>
);

const HelloPicture: React.FC = () => (
  <>
    {/* The Echo logo comes here when there is one (user, 2026-12-27). */}
    <Avatar id="fox" className="tour-fox" />
    <div className="tour-wave" aria-hidden="true">
      {Array.from({ length: 13 }, (_, i) => (
        <i key={i} style={{ animationDelay: `${-i * 0.27}s` }} />
      ))}
    </div>
  </>
);

const AddPicture: React.FC = () => (
  <div className="tour-shelf" aria-hidden="true">
    <div className="tour-vol" style={{ left: 14, background: '#549BBE' }}>
      Jane Eyre<small>Charlotte Brontë</small>
    </div>
    <div className="tour-vol" style={{ left: 124, background: '#3E9F94' }}>
      Treasure Island<small>R. L. Stevenson</small>
    </div>
    <div className="tour-spot">
      <span>
        Your next book<u>+</u>
      </span>
    </div>
    <div className="tour-vol tour-vol-new" style={{ background: '#7D90CE' }}>
      The Secret Garden<small>F. H. Burnett</small>
    </div>
    <div className="tour-ledge" />
    <div className="tour-file">
      PDF
      <svg viewBox="0 0 24 24">
        <path d="M4 2l15 11-7 1.2L8.5 21z" fill="currentColor" stroke="var(--paper)" strokeWidth="1.5" />
      </svg>
    </div>
    <div className="tour-found">27 chapters found ✓</div>
  </div>
);

const ListenPicture: React.FC = () => {
  const { ms, player } = useClip('/tour/listen.ogg');
  const length = LISTEN_WORDS[LISTEN_WORDS.length - 1].to;
  return (
    <div className="tour-reader">
      <div className="tour-sheet">
        <em>Chapter nine</em>
        <b>The Secret Garden</b>
        <ReadWords words={LISTEN_WORDS} at={wordAt(LISTEN_WORDS, ms)} />
      </div>
      <div className="tour-bar">
        <div className="tour-line">
          <span>{clock(ms)}</span>
          <u>
            <i style={{ width: `${Math.min(100, (Math.max(0, ms) / length) * 100)}%` }} />
          </u>
          <span>{clock(length)}</span>
        </div>
        <div className="tour-controls">
          <Icon d="M20 14.5A8 8 0 1 1 9.5 4 6.5 6.5 0 0 0 20 14.5z" />
          {player}
          <span>1×</span>
        </div>
      </div>
    </div>
  );
};

const SPEAKERS: readonly { id: Speaker; name: string }[] = [
  { id: 'narrator', name: 'Narrator' },
  { id: 'alice', name: 'Alice' },
  { id: 'cat', name: 'The Cat' },
];

const VoicesPicture: React.FC = () => {
  const { ms, player } = useClip('/tour/voices.ogg');
  const at = wordAt(VOICES_WORDS, ms);
  return (
    <div className="tour-voices">
      <div className="tour-who">
        {SPEAKERS.map((s) => (
          <div key={s.id} className={at >= 0 && VOICES_WORDS[at].who === s.id ? 'tour-speaking' : undefined}>
            <TourPortrait who={s.id} />
            {s.name}
          </div>
        ))}
      </div>
      <div className="tour-sheet">
        <ReadWords words={VOICES_WORDS} at={at} />
      </div>
      <div className="tour-hear">{player}</div>
      <div className="tour-summary">
        <b>Chapter summary</b>
        <p>Alice meets the Cheshire Cat and asks which way to go. The Cat explains, quite calmly, that everyone here is mad.</p>
      </div>
    </div>
  );
};

const NotesPicture: React.FC = () => (
  <div className="tour-notes">
    <div className="tour-sheet">
      <p>
        “That is very true,” replied Elizabeth, “and <mark>I could easily forgive his pride, if he had not mortified mine.</mark>”
      </p>
      <div className="tour-inks" aria-hidden="true">
        {['yellow', 'green', 'blue', 'pink'].map((c) => (
          <i key={c} style={{ background: `var(--hl-${c})` }} />
        ))}
        Note
      </div>
    </div>
    <div className="tour-bubble">Best line in the book!</div>
    <div className="tour-list">
      <b>
        Notes and highlights<span>all your books</span>
      </b>
      <div className="tour-list-new">
        <u style={{ background: '#CD7B86' }} />
        <span>
          <q>I could easily forgive his pride…</q>
          <small>Pride and Prejudice · Chapter 5</small>
        </span>
      </div>
      <div>
        <u style={{ background: '#549BBE' }} />
        <span>
          <q>I am no bird; and no net ensnares me.</q>
          <small>Jane Eyre · Chapter 23</small>
        </span>
      </div>
    </div>
  </div>
);

/** The stamps on the page, and how each one leans. */
const PRESSED: readonly [string, number][] = [
  ['book_1', -6],
  ['hour_10', 4],
  ['note_taker', -3],
  ['night_owl', 5],
  ['explorer', -5],
  ['book_5', 3],
];

const ProgressPicture: React.FC = () => (
  <div className="tour-progress">
    <div className="tour-stamps">
      {PRESSED.map(([id, lean], i) => {
        const stamp = stampById(id);
        return (
          stamp && (
            <div key={id} style={{ '--lean': `${lean}deg`, animationDelay: `${0.5 + i * 0.75}s` } as React.CSSProperties}>
              <StampMark stamp={stamp} earned className="tour-stamp" />
              {stamp.name}
              {id === 'book_5' && <Avatar id="dragon" className="tour-prize" />}
            </div>
          )
        );
      })}
    </div>
    <div className="tour-numbers">
      {[
        ['5', 'books finished'],
        ['42 h', 'listened in total'],
        ['25 min', 'average a day'],
      ].map(([n, what]) => (
        <div key={what}>
          <b>{n}</b>
          <small>{what}</small>
        </div>
      ))}
    </div>
    <div className="tour-now">
      <u />
      <span>
        <b>Jane Eyre</b>
        <i />
        <small>
          <em>3 h 20 min left</em> · about 8 days at your pace
        </small>
      </span>
    </div>
  </div>
);

interface TourWindow {
  picture: React.FC;
  title: string;
  say: string;
  /** The page has its own voice: the line under the title stays still. */
  still?: boolean;
  points: readonly (readonly [icon: string, text: (again: boolean) => React.ReactNode])[];
}

const WINDOWS: readonly TourWindow[] = [
  { picture: HelloPicture, title: 'Welcome to Echo', say: 'Your own books, read aloud to you.', points: [] },
  {
    picture: AddPicture,
    title: 'Add a book',
    say: 'Drop a book on your shelf, and Echo does the rest.',
    points: [
      ['M6 3h8l4 4v14H6zM14 3v4h4', () => <>Any <b>PDF or EPUB</b> you have. Drag it in, or click the{'\u00a0'}<b>+</b>.</>],
      ['M5 6h14M5 12h14M5 18h9', () => <>Echo finds the title and the <b>chapters</b> by itself.</>],
      ['M4 5h16v14H4zM8 10h8M8 14h5', () => <><b>Scanned books</b> work too. They only need a little longer.</>],
    ],
  },
  {
    picture: ListenPicture,
    title: 'Listen',
    say: 'Press play, and follow along word by word.',
    still: true,
    points: [
      ['M5 5v14l11-7zM20 6v12', () => <>Click <b>any line</b> to hear it from there. Echo remembers where you stopped.</>],
      [`M12 7v5l3 2${ring(12, 12, 8.5)}`, () => <>Make it <b>faster or slower</b>, or set the <b>sleep timer</b> for bedtime.</>],
      [`M4 9.5a12 12 0 0 1 16 0M7 13a7.5 7.5 0 0 1 10 0${ring(12, 17, 1)}M4 4l16 16`, () => <>The voice works <b>without internet</b>.</>],
    ],
  },
  {
    picture: VoicesPicture,
    title: 'Voices and summaries',
    say: 'Every character gets a voice of their own.',
    still: true,
    points: [
      [`${ring(9, 8, 3.4)}M3.5 19a5.6 5.6 0 0 1 11 0M16 5.5a3.4 3.4 0 0 1 0 5M17.5 14.5a5.6 5.6 0 0 1 3 4.5`, () => <>An AI finds out <b>who is speaking</b>, and gives each one a voice that fits.</>],
      ['M5 5h14v11l-4 4H5zM8.5 9.5h7M8.5 13h5', () => <>Read or hear a <b>short summary</b> of any chapter.</>],
      ['M12 4l1.8 5.2L19 11l-5.2 1.8L12 18l-1.8-5.2L5 11l5.2-1.8z', (again) => <>You use <b>your own AI</b>: Claude, ChatGPT, Gemini or Grok. {again ? 'You can change it in your profile.' : 'You choose it after this tour.'}</>],
    ],
  },
  {
    picture: NotesPicture,
    title: 'Highlights and notes',
    say: 'Keep the lines you love.',
    points: [
      ['M4 20h7M14.5 4.5l5 5L10 19H5v-5z', () => <>Select some words and pick one of <b>four colours</b>.</>],
      ['M4 5h16v11H10l-4 4v-4H4z', () => <>Write a <b>note</b> on a line, or on a whole chapter.</>],
      ['M5 6h2M10 6h9M5 12h2M10 12h9M5 18h2M10 18h9', () => <>Find them all in <b>your profile</b>. A click takes you back to the line.</>],
    ],
  },
  {
    picture: ProgressPicture,
    title: 'Your progress',
    say: 'See how far your books have taken you.',
    points: [
      [`${ring(12, 12, 8)}${ring(12, 12, 5)}M10 12l1.5 1.5 3-3`, () => <>Finish books and listen to collect <b>{STAMPS.length} stamps</b>. Some bring a <b>new avatar</b>.</>],
      [`M12 7v5l3 2${ring(12, 12, 8.5)}`, () => <>See your listening time, and <b>when you will finish</b> your book.</>],
      ['M12 4l2.4 5 5.5.7-4 3.8 1 5.5-4.9-2.7L7.1 19l1-5.5-4-3.8 5.5-.7z', () => <>Mark your <b>favourite books</b> with a star.</>],
    ],
  },
];

export const TourPicture: React.FC<{ page: number }> = ({ page }) => {
  const Picture = WINDOWS[page - 1].picture;
  return <Picture />;
};

interface TourTextProps {
  page: number;
  /** Seen again from the profile. */
  again?: boolean;
  onBack: () => void;
  onNext: () => void;
  onSkip: () => void;
}

export const TourText: React.FC<TourTextProps> = ({ page, again = false, onBack, onNext, onSkip }) => {
  const { title, say, still, points } = WINDOWS[page - 1];
  const last = again && page === WINDOWS.length;
  return (
    <>
      <h1>{title}</h1>
      <Tagline text={say} still={still} />
      {page === 1 && <p className="tour-small">A short look around, about one minute.</p>}
      {points.length > 0 && (
        <ul className="tour-points">
          {points.map(([icon, text]) => (
            <li key={icon}>
              <Icon d={icon} />
              <span>{text(again)}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="tour-buttons">
        {page > 1 && (
          <button type="button" className="tour-back" onClick={onBack}>
            Back
          </button>
        )}
        <button type="button" data-tour-main className="tour-go" onClick={onNext}>
          {last ? 'Done' : page === 1 ? 'Show me around' : 'Next'}
        </button>
        {!last && (
          <button type="button" className="tour-skip" onClick={onSkip}>
            {again ? 'Close the tour' : 'Skip the tour'}
          </button>
        )}
      </div>
    </>
  );
};
