'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { SLEEP_KEY, SleepTimer, parseSleep } from './sleepTimer';

export interface Sleep {
  /** The reader's usual choice, in minutes (0: off). */
  usual: number;
  /** The choice for now. */
  minutes: number;
  /** Whole minutes to go, or null when off. */
  left: number | null;
  setUsual: (minutes: number) => void;
  choose: (minutes: number) => void;
}

export function useSleepTimer(playing: boolean, stopVoice: () => void): Sleep {
  const timer = useRef(new SleepTimer(0));
  const stop = useRef(stopVoice);
  const [usual, setUsualState] = useState(0);
  const [shown, setShown] = useState<{ minutes: number; left: number | null }>({ minutes: 0, left: null });
  useEffect(() => {
    stop.current = stopVoice;
  });

  const show = useCallback(() => {
    const { minutes } = timer.current;
    const left = timer.current.minutesLeft();
    setShown((s) => (s.minutes === minutes && s.left === left ? s : { minutes, left }));
  }, []);

  useEffect(() => {
    try {
      const saved = parseSleep(localStorage.getItem(SLEEP_KEY));
      setUsualState(saved);
      timer.current.setUsual(saved);
      show();
    } catch {
      // stays off
    }
  }, [show]);

  useEffect(() => {
    if (!playing) return;
    const t = timer.current;
    const look = () => {
      if (t.run(Date.now(), true)) stop.current();
      show();
    };
    look();
    const every = window.setInterval(look, 1000);
    return () => {
      window.clearInterval(every);
      t.run(Date.now(), false);
      show();
    };
  }, [playing, show]);

  return {
    usual,
    ...shown,
    setUsual: (minutes) => {
      setUsualState(minutes);
      timer.current.setUsual(minutes);
      show();
      try {
        localStorage.setItem(SLEEP_KEY, String(minutes));
      } catch {
        // only for this time then
      }
    },
    choose: (minutes) => {
      timer.current.choose(minutes);
      show();
    },
  };
}
