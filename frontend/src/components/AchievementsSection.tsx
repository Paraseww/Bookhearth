'use client';

import React, { useEffect, useState } from 'react';
import { getAchievements, seeAchievements } from '@/lib/api';
import { GROUPS, REWARDS, STAMPS, dayText, nextUp, progressText, stampById, toGoText, type Progress } from '@/lib/achievements';
import type { Profile } from '@/lib/profile';
import { Avatar } from './Avatar';
import { StampMark } from './StampMark';

/** The reader's stamps, the nearest one to go, and the avatars they bring. */
export const AchievementsSection: React.FC<{ profile: Profile; onProfile: (profile: Profile) => void }> = ({ profile, onProfile }) => {
  const [all, setAll] = useState<Progress[] | null>(null);
  const [problem, setProblem] = useState(false);

  useEffect(() => {
    let live = true;
    getAchievements()
      .then((list) => {
        if (!live) return;
        setAll(list);
        const fresh = list.filter((a) => a.at !== null).map((a) => a.id);
        if (profile.new_achievements.length) seeAchievements(fresh).then((p) => live && onProfile(p)).catch(() => {});
      })
      .catch(() => live && setProblem(true));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when it opens
  }, []);

  if (!all) return <p className="text-sm text-muted">{problem ? 'Bookhearth could not load your achievements. Try again in a moment.' : 'One moment…'}</p>;
  const next = nextUp(all);
  const byId = new Map(all.map((a) => [a.id, a]));

  return (
    <div>
      {next && (
        <div className="mb-6 rounded border border-hairline bg-page px-4 py-3.5">
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span>
              Next: <b className="font-semibold">{next.stamp.name}</b>
            </span>
            <span className="text-xs text-muted">{toGoText(next.stamp, next.progress)}</span>
          </div>
          <div aria-hidden="true" className="mt-2.5 h-1 overflow-hidden rounded-full bg-hairline">
            <div className="h-full bg-accent" style={{ width: `${Math.min(100, (next.progress.now / next.progress.goal) * 100)}%` }} />
          </div>
        </div>
      )}
      {GROUPS.map((g) => (
        <section key={g.id} aria-label={g.title} className="mb-7">
          <h3 className={`text-sm font-semibold ${g.id === 'books' ? 'mb-1' : 'mb-3'}`}>{g.title}</h3>
          {g.id === 'books' && (
            <p className="mb-3 text-xs leading-relaxed text-muted">
              A book counts when you reach its end in Bookhearth. Marking chapters as read doesn&rsquo;t finish a book.
            </p>
          )}
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {STAMPS.filter((s) => s.group === g.id).map((s) => {
              const a = byId.get(s.id);
              const earned = !!a && a.at !== null;
              return (
                <li key={s.id} className="text-center">
                  <StampMark stamp={s} earned={earned} className="mx-auto h-[88px] w-[88px]" />
                  <p className={`mt-2 text-sm leading-tight ${earned ? 'font-semibold' : 'text-muted'}`}>{s.name}</p>
                  <p className="mt-0.5 text-xs leading-snug text-muted">{a && (a.at !== null ? dayText(a.at) : progressText(s, a))}</p>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
      <section aria-label="New avatars to win">
        <h3 className="mb-3 text-sm font-semibold">New avatars to win</h3>
        <ul className="grid grid-cols-3 gap-3">
          {REWARDS.map((r) => {
            const won = profile.rewards.includes(r.id);
            const stamp = stampById(r.stamp)?.name;
            return (
              <li key={r.id} className="text-center">
                <Avatar id={r.id} className={`mx-auto h-[72px] w-[72px] ${won ? '' : 'opacity-40 grayscale'}`} />
                <p className={`mt-2 text-sm leading-tight ${won ? 'font-semibold' : 'text-muted'}`}>{r.name}</p>
                <p className="mt-0.5 text-xs text-muted">{won ? 'Yours: choose it in Profile' : `At ${stamp}`}</p>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
};
