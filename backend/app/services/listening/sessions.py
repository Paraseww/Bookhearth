"""Listening sessions: a chapter's audio made in parts, behind the listener, by one background worker.

A session starts at one unit of the script. The worker makes its audio one Kokoro chunk per ``step``
(units already in the ``UnitStore`` are taken whole, at no Kokoro cost), feeds every sample into the
session's one MP3 encoder and closes a part when it is long enough: part 0 after the first chunk (about one
sentence), later parts at the first chunk end at or past clamp(seconds made ahead of the listener, 6, 90).
Pauses come from the script (each unit's ``gap_after_s``), never from where a chunk or part ends.

Session time 0 is the start unit. Part times are on the plain sample timeline; word times also carry the
encoder's delay (``ENCODER_DELAY_MS``), so they match what the joined MP3 plays.
"""
import asyncio
import logging
import os
import shutil
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterator, List, Optional, Tuple

from app.services.kokoro.engine import SAMPLE_RATE, join_chunks
from app.services.listening.encoder import ENCODER_DELAY_MS, StreamEncoder
from app.services.listening.script import PIECE_GAP_S, Unit
from app.services.listening.units import UnitStore
from app.services.tts_service import SpokenChunk, Word, silence

logger = logging.getLogger("echo.listening")

FIRST_LIMIT = 160  # phonemes: part 0 ends at the first sentence end within this many
FAST_LEAD_S = 10.0  # while the listener is less than this far behind, each new unit starts with a short chunk
PART_MIN_S = 6.0
PART_MAX_S = 90.0
SPARE_LEAD_S = 180.0  # made this far ahead of the listener: spare time goes to the next chapter
IDLE_DROP_S = 60.0
FILES_KEEP_S = 600.0
IDLE_WAKE_S = 30.0
SPARE_SKIPS_PER_STEP = 50  # cached units of the next chapter passed over in one step (a cheap exists check each)  # the idle worker still wakes now and then, so cleanup runs

RECAST_EVERY_S = 5.0  # how often a playing (or waiting) chapter looks for its character voices
VOICES_WAIT_S = 180.0  # a session waits at most this long for character voices on their way, then the narrator reads
Speak = Callable[[str, str, Optional[int]], Iterator[SpokenChunk]]


def _ms(samples: int) -> int:
    return round(samples * 1000 / SAMPLE_RATE)


@dataclass
class Part:
    n: int
    path: str
    words: List[Word]
    start_ms: int
    duration_ms: int
    last: bool


@dataclass(eq=False)
class Session:
    id: str
    user: str
    book_id: str
    chapter_id: str
    units: List[Unit]
    start: int
    parts: List[Part] = field(default_factory=list)
    heard_ms: int = 0
    last_seen: float = 0.0
    prefetch: bool = False
    next_chapter: Optional[Callable[[], List[Unit]]] = None
    # Character voices not ready when Play was pressed: asked now and then (RECAST_EVERY_S) for the chapter's units
    # with the cast; once it answers, units not begun yet are replaced (the narrator never waits for Claude).
    recast: Optional[Callable[[], Optional[List[Unit]]]] = None
    _recast_at: float = float("-inf")
    # Character voices on their way (user, 2026-12-19: a man's lines must never be read in a woman's voice): nothing
    # is read until the cast comes, while this says it is still coming and until ``wait_until``; then the narrator.
    wait_for_cast: Optional[Callable[[], bool]] = None
    wait_until: float = 0.0
    spare: Optional["Session"] = None  # the next chapter, made in spare time (prefetch=True)
    error: Optional[BaseException] = None
    done: bool = False
    stopped: bool = False
    # worker state
    _index: int = 0  # next unit to begin
    _it: Optional[Iterator[SpokenChunk]] = None  # the unit being spoken chunk by chunk
    _pieces: List[SpokenChunk] = field(default_factory=list)  # its chunks so far (for the store)
    _encoder: Optional[StreamEncoder] = None
    _made: int = 0  # samples fed to the encoder
    _part_start: int = 0  # samples before the open part
    _part_words: List[Word] = field(default_factory=list)
    _part_bytes: bytearray = field(default_factory=bytearray)
    _changed: asyncio.Event = field(default_factory=asyncio.Event)

    def __post_init__(self):
        self._index = self.start

    @property
    def made_ms(self) -> int:
        """End of the audio the listener can have: the closed parts."""
        return _ms(self._part_start)

    @property
    def lead_ms(self) -> int:
        return self.made_ms - self.heard_ms

    @property
    def active(self) -> bool:
        return not (self.done or self.stopped or self.error)

    @property
    def waiting(self) -> bool:
        return self.wait_for_cast is not None

    def notify(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()


def _encode(encoder: StreamEncoder, chunks: List) -> bytes:
    return b"".join(encoder.add(samples) for samples in chunks)


def _write_part(path: str, data: bytes, finish: Optional[StreamEncoder]) -> None:
    if finish is not None:
        data += finish.finish()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


class SessionManager:
    def __init__(self, store: UnitStore, speak: Speak, folder: str, clock: Callable[[], float] = time.monotonic):
        self.store = store
        self.speak = speak
        self.folder = folder
        self.clock = clock
        self.sessions: Dict[str, Session] = {}
        self._dropped: List[Tuple[str, float]] = []  # (part folder, when dropped)
        self._wake = asyncio.Event()

    # ---- listener side -------------------------------------------------------------------------------

    def start(self, user: str, book_id: str, chapter_id: str, units: List[Unit], start: int,
              next_chapter: Optional[Callable[[], List[Unit]]]) -> Session:
        """A new session for ``user`` at unit ``start``; their old session stops after its current chunk."""
        for old in [s for s in self.sessions.values() if s.user == user]:
            self._drop(old)
        s = Session(uuid.uuid4().hex, user, book_id, chapter_id, units, start, last_seen=self.clock(),
                    next_chapter=next_chapter, _encoder=StreamEncoder())
        if start >= len(units):
            s.done = True
        self.sessions[s.id] = s
        self._wake.set()
        return s

    async def wait_part(self, session_id: str, n: int, heard_ms: int, timeout_s: float = 25) -> Optional[Part]:
        """Part ``n`` once it is made; None on timeout or when the session has no such part. Raises KeyError
        when the session is gone, or the error that stopped it (e.g. VoicesNotReady)."""
        s = self._get(session_id)
        s.heard_ms = max(0, int(heard_ms))
        s.last_seen = self.clock()
        self._wake.set()  # the lead changed: the worker may need to come back to this session
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_s
        while True:
            s = self._get(session_id)
            if n < len(s.parts):
                return s.parts[n]
            if s.error is not None:
                raise s.error
            if s.done:
                return None
            remaining = deadline - loop.time()
            if remaining <= 0:
                return None
            try:
                await asyncio.wait_for(s._changed.wait(), remaining)
            except asyncio.TimeoutError:
                return None

    def _get(self, session_id: str) -> Session:
        s = self.sessions.get(session_id)
        if s is None or s.stopped:
            raise KeyError(session_id)
        return s

    def _drop(self, s: Session) -> None:
        s.stopped = True
        s.spare = None
        s._it, s._pieces, s._encoder = None, [], None
        self.sessions.pop(s.id, None)
        self._dropped.append((os.path.join(self.folder, s.id), self.clock()))
        s.notify()

    def cleanup(self) -> None:
        """Drops sessions nobody asked for parts of in 60 s; deletes dropped sessions' parts 10 min later."""
        now = self.clock()
        for s in [s for s in self.sessions.values() if now - s.last_seen > IDLE_DROP_S]:
            self._drop(s)
        keep = []
        for path, when in self._dropped:
            if now - when > FILES_KEEP_S:
                shutil.rmtree(path, ignore_errors=True)
            else:
                keep.append((path, when))
        self._dropped = keep

    # ---- worker --------------------------------------------------------------------------------------

    async def run(self) -> None:
        """The worker loop: one chunk of work per step; waits for a wake-up when there is nothing to do."""
        self._wake = asyncio.Event()  # an event belongs to one loop: the app may start again on a new one
        while True:
            self._wake.clear()
            try:
                worked = await self.step()
            except asyncio.CancelledError:
                raise
            except Exception:  # never let one bad step stop the worker
                logger.exception("Listening worker step failed")
                worked = False
            if not worked:
                waiting = any(s.active and s.waiting for s in self.sessions.values())
                try:
                    await asyncio.wait_for(self._wake.wait(), RECAST_EVERY_S if waiting else IDLE_WAKE_S)
                except asyncio.TimeoutError:
                    pass

    async def step(self) -> bool:
        """One chunk of work; False when there was nothing to do."""
        self.cleanup()
        for w in [s for s in self.sessions.values() if s.active and s.waiting]:
            await self._check_waiting(w)
        s, spare = self._pick()
        if s is None:
            return False
        if not spare:
            await self._advance(s)
        elif s.spare is None:
            await self._open_spare(s)
        else:
            await self._advance_spare(s.spare)
        return True

    def _pick(self) -> Tuple[Optional[Session], bool]:
        """(session, for its next chapter?): (1) listeners less than 180 s ahead, smallest lead first;
        (2) the next chapter of the most recent session; (3) listeners to their end."""
        live = [s for s in self.sessions.values() if s.active and not s.waiting]
        behind = [s for s in live if s.lead_ms < SPARE_LEAD_S * 1000]
        if behind:
            return min(behind, key=lambda s: s.lead_ms), False
        latest = next(reversed(self.sessions.values()), None)
        if latest is not None and latest.next_chapter is not None and latest.error is None and not latest.waiting \
                and (latest.spare is None or latest.spare.active):
            return latest, True
        if live:
            return min(live, key=lambda s: s.lead_ms), False
        return None, False

    async def _advance(self, s: Session) -> None:
        try:
            await self._make(s)
        except Exception as e:  # VoicesNotReady and anything else: the session stops, its waiters get it
            self._fail(s, e)

    async def _make(self, s: Session) -> None:
        # Close to the listener (the start, or a short heading just made): a unit's first chunk is cut at its
        # first sentence end, so the next sound is ready quickly instead of after a full 510-phoneme chunk.
        short = s.lead_ms < FAST_LEAD_S * 1000
        pieces = await self._work(s, first_limit=FIRST_LIMIT if short else None)
        if s.stopped:
            return  # replaced or dropped while its chunk was made: the chunk is not used
        encoded = await asyncio.to_thread(_encode, s._encoder, [samples for samples, _ in pieces])
        if s.stopped:
            return
        s._part_bytes += encoded
        for samples, words in pieces:
            shift = s._made * 1000 / SAMPLE_RATE + ENCODER_DELAY_MS
            s._part_words += [[round(a + shift), round(b + shift), w] for a, b, w in words]
            s._made += len(samples)
        end = s._index >= len(s.units) and s._it is None
        made = s._made - s._part_start
        target = 1 if not s.parts else SAMPLE_RATE * min(max(s.lead_ms / 1000, PART_MIN_S), PART_MAX_S)
        if end or made >= target:
            await self._close_part(s, last=end)

    async def _open_spare(self, s: Session) -> None:
        """Builds the next chapter's units (lazily, off the event loop) and starts on them."""
        try:
            units = await asyncio.to_thread(s.next_chapter)
        except Exception:
            logger.exception("Could not build the next chapter's units")
            units = []
        if s.stopped:
            return
        s.spare = Session("spare-" + s.id, s.user, s.book_id, "", units, 0, prefetch=True)
        await self._advance_spare(s.spare)

    async def _advance_spare(self, spare: Session) -> None:
        """Spare time only fills the unit store: no parts, no encoder."""
        try:
            await self._work(spare, first_limit=None, skip_cached=True)
        except Exception:
            logger.exception("Spare-time work on the next chapter failed")
            spare.done = True
            return
        if spare._index >= len(spare.units) and spare._it is None:
            spare.done = True

    async def _work(self, s: Session, first_limit: Optional[int], skip_cached: bool = False) -> List[SpokenChunk]:
        """The next pieces of ``s``'s script: at most one Kokoro chunk, plus the end of the unit before it
        (its gap) or one whole cached unit (with its gap). Finished units go into the store."""
        out: List[SpokenChunk] = []
        skipped = 0
        while not s.stopped:
            if s._it is None:
                if s._index >= len(s.units):
                    return out
                if s.recast is not None and not skip_cached:
                    await self._try_recast(s)
                unit = s.units[s._index]
                if skip_cached:  # spare time: only whether it exists matters, never its sound
                    if await asyncio.to_thread(self.store.has, unit.key):
                        s._index += 1
                        skipped += 1
                        if skipped >= SPARE_SKIPS_PER_STEP:
                            return out  # back to the worker's choice: a listener may need it
                        continue
                else:
                    cached = await asyncio.to_thread(self.store.get, unit.key)
                    if s.stopped:
                        break
                    if cached is not None:
                        s._index += 1
                        return out + [cached, (silence(unit.gap_after_s), [])]
                s._it, s._pieces = self._speak_unit(unit, first_limit), []
            chunk = await asyncio.to_thread(next, s._it, None)
            if s.stopped:
                return out
            if chunk is not None:
                s._pieces.append(chunk)
                return out + [chunk]
            unit = s.units[s._index]
            pieces, s._it, s._pieces = s._pieces, None, []
            s._index += 1
            await asyncio.to_thread(self._store_unit, unit.key, pieces)
            del pieces
            out.append((silence(unit.gap_after_s), []))
        return out

    def _speak_unit(self, unit: Unit, first_limit: Optional[int]) -> Iterator[SpokenChunk]:
        """The unit's chunks: its pieces in their voices one after another, with a short breath between."""
        if not unit.pieces:
            return self.speak(unit.text, unit.voice, first_limit)

        def pieces() -> Iterator[SpokenChunk]:
            for n, (a, b, voice) in enumerate(unit.pieces):
                if n:
                    yield silence(PIECE_GAP_S), []
                yield from self.speak(unit.text[a:b], voice, first_limit if n == 0 else None)

        return pieces()

    async def _check_waiting(self, s: Session) -> None:
        """A waiting session: takes the cast for the whole chapter when it has come; stops waiting (the narrator
        reads, the cast is still taken later) when it is no longer coming or the wait is over."""
        now = self.clock()
        if now - s._recast_at < RECAST_EVERY_S:
            return
        s._recast_at = now
        fresh = None
        if s.recast is not None:
            try:
                fresh = await asyncio.to_thread(s.recast)
            except Exception as e:
                logger.warning(f"Character voices for {s.book_id}/{s.chapter_id} could not be read: {e}")
                s.recast = None
        if fresh is not None and len(fresh) == len(s.units):
            s.units, s.recast, s.wait_for_cast = fresh, None, None  # nothing made yet: every unit takes the cast
            return
        coming = False
        if s.recast is not None and now < s.wait_until:
            try:
                coming = await asyncio.to_thread(s.wait_for_cast)
            except Exception as e:
                logger.warning(f"Could not tell whether {s.book_id}/{s.chapter_id}'s voices are coming: {e}")
        if not coming:
            s.wait_for_cast = None  # the narrator reads now

    async def _try_recast(self, s: Session) -> None:
        now = self.clock()
        if now - s._recast_at < RECAST_EVERY_S:
            return
        s._recast_at = now
        try:
            fresh = await asyncio.to_thread(s.recast)
        except Exception as e:  # the narrator goes on
            logger.warning(f"Character voices for {s.book_id}/{s.chapter_id} could not be read: {e}")
            s.recast = None
            return
        if fresh is None:
            return
        s.recast = None
        if len(fresh) == len(s.units):
            keep = max(s._index, s.start + 1)  # the first unit may be cut at the listener's word
            s.units = s.units[:keep] + fresh[keep:]

    def _store_unit(self, key: str, pieces: List[SpokenChunk]) -> None:
        samples, words = join_chunks(pieces)
        self.store.put(key, samples, words)

    async def _close_part(self, s: Session, last: bool) -> None:
        n = len(s.parts)
        path = os.path.join(self.folder, s.id, f"part-{n}.mp3")
        await asyncio.to_thread(_write_part, path, bytes(s._part_bytes), s._encoder if last else None)
        if s.stopped:
            return
        if last:
            s._encoder = None
        start, end = _ms(s._part_start), _ms(s._made)  # so part n+1 starts exactly where part n ends
        s.parts.append(Part(n, path, s._part_words, start, end - start, last))
        s._part_start, s._part_words, s._part_bytes = s._made, [], bytearray()
        s.done = last
        s.notify()

    def _fail(self, s: Session, e: BaseException) -> None:
        if not s.stopped:
            logger.warning("Listening session %s stopped: %s", s.id, e)
        s.error = e
        s._it, s._pieces, s._encoder = None, [], None
        s.notify()
