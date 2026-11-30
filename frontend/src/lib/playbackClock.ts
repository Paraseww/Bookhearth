/**
 * The narration's current time, shared by the audio bar (which publishes it) and the reader (which highlights the
 * spoken words). A plain listener list, so a new time never re-renders the page.
 */
export type ClockListener = (ms: number, playing: boolean) => void;

const listeners = new Set<ClockListener>();
let last = { ms: 0, playing: false };

export function publishTime(ms: number, playing: boolean): void {
  last = { ms, playing };
  for (const listener of listeners) listener(ms, playing);
}

/** Calls `listener` now with the latest time and then on every new time; returns the unsubscribe. */
export function onTime(listener: ClockListener): () => void {
  listeners.add(listener);
  listener(last.ms, last.playing);
  return () => {
    listeners.delete(listener);
  };
}
