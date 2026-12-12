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
}

export type StreamDeps = {
  getPart(n: number, heardMs: number): Promise<PartInfo | null>;
  fetchAudio(url: string): Promise<ArrayBuffer>;
  heardMs(): number;
  /** null: no MediaSource MP3 here, use the Blob fallback. */
  media: MediaLike | null;
};

export function supportsParts(): boolean {
  return typeof MediaSource !== 'undefined' && MediaSource.isTypeSupported('audio/mpeg');
}

/** A MediaLike over a real MediaSource with one 'audio/mpeg' SourceBuffer. */
export function createMediaSourceMedia(): MediaLike {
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
    this.cancelled = true;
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
      for (let n = 1; !this.cancelled; ) {
        const part = await this.deps.getPart(n, this.deps.heardMs());
        if (this.cancelled) return;
        if (!part) {
          if (n > 1) this.setState('waiting');
          continue;
        }
        const data = await this.deps.fetchAudio(part.audio_url);
        if (this.cancelled) return;
        if (media) await media.append(data);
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
      this.setState((e as { status?: number })?.status === 404 ? 'gone' : 'error');
    }
  }
}
