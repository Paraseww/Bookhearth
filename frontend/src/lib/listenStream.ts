// The chapter's audio arrives in parts; this feeds them, in order, into one <audio> (MediaSource), or, in a
// browser without MP3 in MediaSource, joins them into one Blob once all are made. Words arrive per part,
// already on the session's timeline.

import type { Word } from './readalong.ts';

export type PartInfo = {
  n: number;
  audio_url: string;
  words: Word[];
  start_ms: number;
  duration_ms: number;
  last: boolean;
};

export type StreamState = 'starting' | 'playing' | 'waiting' | 'done' | 'gone' | 'error';

/** The small part of MediaSource/SourceBuffer the stream needs (tests use a fake). */
export interface MediaLike {
  url(): string;
  /** Resolves once the media source is open and ready for parts. */
  open(): Promise<void>;
  /** Appends one part; resolves after the buffer has taken it (updateend). */
  append(data: ArrayBuffer): Promise<void>;
  end(): void;
  /** How many ms of audio are buffered beyond the listener. */
  aheadMs(): number;
  /** Lets go of the media source and its object URL. */
  dispose(): void;
}

export type StreamDeps = {
  getPart(n: number, heardMs: number): Promise<PartInfo | null>;
  fetchAudio(url: string): Promise<ArrayBuffer>;
  heardMs(): number;
  /** null: no MediaSource MP3 here, use the Blob fallback. */
  media: MediaLike | null;
  /** Waits (ms); tests inject a fast one. */
  sleep?(ms: number): Promise<void>;
};

const MAX_AHEAD_MS = 600000;
const HOLD_MS = 5000;
const KEEPALIVE_MS = 30000;

/** The state a failed ask ends the stream in: a vanished session or a signed-out person stops quietly. */
export function stateForError(status: number | undefined): StreamState {
  return status === 404 || status === 401 ? 'gone' : 'error';
}

export function supportsParts(): boolean {
  return typeof MediaSource !== 'undefined' && MediaSource.isTypeSupported('audio/mpeg');
}

/** A MediaLike over a real MediaSource with one 'audio/mpeg' SourceBuffer. */
export function createMediaSourceMedia(currentTime: () => number = () => 0): MediaLike {
  const ms = new MediaSource();
  const objectUrl = URL.createObjectURL(ms);
  let sb: SourceBuffer | null = null;
  const opened = new Promise<void>((resolve) => {
    ms.addEventListener(
      'sourceopen',
      () => {
        sb = ms.addSourceBuffer('audio/mpeg');
        resolve();
      },
      { once: true },
    );
  });
  return {
    url: () => objectUrl,
    open: () => opened,
    append: (data) =>
      new Promise<void>((resolve, reject) => {
        if (!sb) return reject(new Error('not open'));
        const b = sb;
        b.addEventListener('updateend', () => resolve(), { once: true });
        b.addEventListener('error', () => reject(new Error('append failed')), { once: true });
        b.appendBuffer(data);
      }),
    end: () => {
      if (ms.readyState === 'open') ms.endOfStream();
    },
    aheadMs: () => {
      const r = sb?.buffered;
      if (!r || r.length === 0) return 0;
      return Math.max(0, (r.end(r.length - 1) - currentTime()) * 1000);
    },
    dispose: () => {
      try {
        if (ms.readyState === 'open' && !(sb && sb.updating)) ms.endOfStream();
      } catch {
        // already closed or in a state that cannot end
      }
      URL.revokeObjectURL(objectUrl);
    },
  };
}

export class ListenStream {
  private words: Word[] = [];
  private wordCbs: Array<(all: Word[]) => void> = [];
  private stateCbs: Array<(s: StreamState) => void> = [];
  private cancelled = false;
  private madeUntil = 0;
  private blobUrl = '';
  private state: StreamState = 'starting';

  readonly sessionId: string;
  private deps: StreamDeps;

  constructor(sessionId: string, deps: StreamDeps) {
    this.sessionId = sessionId;
    this.deps = deps;
    void this.run();
  }

  url(): string {
    return this.deps.media ? this.deps.media.url() : this.blobUrl;
  }

  onWords(cb: (all: Word[]) => void): void {
    this.wordCbs.push(cb);
  }

  onState(cb: (s: StreamState) => void): void {
    this.stateCbs.push(cb);
  }

  madeUntilMs(): number {
    return this.madeUntil;
  }

  cancel(): void {
    if (this.cancelled) return;
    this.cancelled = true;
    this.deps.media?.dispose();
    if (this.blobUrl) URL.revokeObjectURL(this.blobUrl);
  }

  private sleep(ms: number): Promise<void> {
    return this.deps.sleep ? this.deps.sleep(ms) : new Promise((r) => setTimeout(r, ms));
  }

  private setState(s: StreamState): void {
    if (this.cancelled || s === this.state) return;
    this.state = s;
    for (const cb of this.stateCbs) cb(s);
  }

  private async run(): Promise<void> {
    await Promise.resolve(); // let the caller register callbacks first
    const { media } = this.deps;
    const buffers: ArrayBuffer[] = [];
    try {
      if (media) await media.open();
      for (let n = 0; !this.cancelled; ) {
        let held = 0;
        while (media && !this.cancelled && media.aheadMs() > MAX_AHEAD_MS) {
          await this.sleep(HOLD_MS);
          held += HOLD_MS;
          if (held >= KEEPALIVE_MS && !this.cancelled && n > 0) {
            held = 0;
            // The server drops a session nobody asks about: ask for the part we already have (answered at once).
            await this.deps.getPart(n - 1, this.deps.heardMs());
          }
        }
        if (this.cancelled) return;
        // Without MediaSource nothing plays until all is made: the listener counts as caught up with what is made.
        const part = await this.deps.getPart(n, media ? this.deps.heardMs() : this.madeUntil);
        if (this.cancelled) return;
        if (!part) {
          if (n > 0) this.setState('waiting');
          continue;
        }
        const data = await this.deps.fetchAudio(part.audio_url);
        if (this.cancelled) return;
        if (media) {
          for (;;) {
            try {
              await media.append(data);
              break;
            } catch (e) {
              if ((e as { name?: string })?.name !== 'QuotaExceededError') throw e;
              await this.sleep(HOLD_MS); // the buffer is full: wait for the listener to move on
              if (this.cancelled) return;
            }
          }
        }
        else buffers.push(data);
        if (this.cancelled) return;
        this.words = [...this.words, ...part.words];
        this.madeUntil = part.start_ms + part.duration_ms;
        for (const cb of this.wordCbs) cb(this.words);
        if (part.last) {
          if (media) media.end();
          else this.blobUrl = URL.createObjectURL(new Blob(buffers, { type: 'audio/mpeg' }));
          this.setState('done');
          return;
        }
        if (media) this.setState('playing');
        n += 1;
      }
    } catch (e) {
      this.setState(stateForError((e as { status?: number })?.status));
    }
  }
}

/** While a session waits for the chapter's character voices (user, 2026-12-19: no character read in the narrator's
 * voice meanwhile): how long, in plain words, and how full the bar's line is (user, 2026-12-29). `left` and `total`
 * are seconds, from the server's estimate; null when there is none (then the line only moves). */
export function voicesWait(left: number | null, total: number | null): { when: string; share: number | null } {
  if (left == null || !total || total <= 0) return { when: 'getting ready', share: null };
  // Never quite full: only the voice itself ends the wait.
  const share = Math.max(0, Math.min(0.95, 1 - left / total));
  if (left >= 90) return { when: `ready in about ${Math.round(left / 60)} minutes`, share };
  if (left >= 60) return { when: 'ready in about a minute', share };
  if (left >= 20) return { when: `ready in about ${Math.floor(left / 10) * 10} seconds`, share };
  return { when: 'almost ready', share };
}

/** Whether the wait note stays: until the voice plays, ends, fails or the session is gone. */
export function stillWaitingForVoices(waiting: boolean, state: StreamState): boolean {
  return waiting && (state === 'starting' || state === 'waiting');
}

/**
 * Whether the voice carries on after a voice change (narrator voice or Character voices): it does when it is playing,
 * or when a session for this chapter is still starting, i.e. another change just restarted it. Without the second
 * case, two changes at the same moment stopped the voice for good: the later one saw nothing playing yet.
 */
export function voiceCarriesOn(now: {
  chapterId: string | null;
  playing: boolean;
  hasAudio: boolean;
  session: { chapterId: string } | null;
  starting: { chapterId: string } | null;
}): boolean {
  if (!now.chapterId) return false;
  if (now.starting) return now.starting.chapterId === now.chapterId;
  return now.playing && now.hasAudio && now.session?.chapterId === now.chapterId;
}
