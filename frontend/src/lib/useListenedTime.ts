'use client';

import { useEffect, useRef } from 'react';
import { addListened } from './api';
import { ListenClock, type Profile } from './profile';

const SAVE_EVERY_S = 15;

/** Where the sound of Echo's players is, in seconds of real time (at 2x, ten seconds of voice take five). */
function heardSoFar(): number {
  return [...document.querySelectorAll('audio')].reduce((sum, a) => sum + a.currentTime / (a.playbackRate || 1), 0);
}

/** Saves how long the voice played (chapters and summaries), a little at a time, so closing Echo loses almost nothing. */
export function useListenedTime(playing: boolean, onSaved: (profile: Profile) => void) {
  const clock = useRef(new ListenClock());
  const saved = useRef(onSaved);
  useEffect(() => {
    saved.current = onSaved;
  });

  useEffect(() => {
    if (!playing) return;
    const c = clock.current;
    const save = () => {
      if (c.seconds < 1) return;
      const seconds = c.take();
      addListened(seconds).then((p) => saved.current(p)).catch(() => c.giveBack(seconds));
    };
    const stop = () => {
      c.run(Date.now(), false, heardSoFar());
      save();
    };
    c.run(Date.now(), true, heardSoFar());
    const timer = window.setInterval(() => {
      c.run(Date.now(), true, heardSoFar());
      if (c.seconds >= SAVE_EVERY_S) save();
    }, 1000);
    window.addEventListener('pagehide', stop);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('pagehide', stop);
      stop();
    };
  }, [playing]);
}
