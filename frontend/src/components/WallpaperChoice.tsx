import React from 'react';
import { wallpapersFor, type WallpaperPicks } from '@/lib/wallpapers';
import { WallpaperPicture } from './WindowLight';

interface WallpaperChoiceProps {
  /** The colours in use are light ones, or Night. */
  time: keyof WallpaperPicks;
  picks: WallpaperPicks;
  onPick: (picks: WallpaperPicks) => void;
}

/** What stands behind the shelf, each shown as a small picture of itself in the colours in use. */
export const WallpaperChoice: React.FC<WallpaperChoiceProps> = ({ time, picks, onPick }) => (
  <fieldset>
    <legend className="text-sm font-semibold">Wallpaper</legend>
    <p className="mb-2.5 text-xs text-muted">{time === 'night' ? 'Behind your shelf in Night.' : 'Behind your shelf in Cream and Sepia.'}</p>
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {wallpapersFor(time).map((w) => (
        <label key={w.id} className="cursor-pointer">
          <input type="radio" name="wallpaper" value={w.id} checked={picks[time] === w.id} onChange={() => onPick({ ...picks, [time]: w.id })} className="peer sr-only" />
          <span className="block h-24 overflow-hidden rounded border border-hairline bg-page transition hover:border-line peer-checked:border-ink peer-checked:ring-1 peer-checked:ring-ink peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-[var(--accent)]">
            <WallpaperPicture wallpaper={w.id} small className="h-full w-full" />
          </span>
          <span className="mt-1 block text-xs peer-checked:font-semibold">{w.name}</span>
        </label>
      ))}
    </div>
  </fieldset>
);
