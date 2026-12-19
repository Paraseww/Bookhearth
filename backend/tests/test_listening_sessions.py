"""Listening sessions made in parts by one background worker (fake speech, fake clock: no model)."""
import asyncio
import gc
import os
import weakref

import numpy as np
import pytest

from app.services.kokoro.engine import SAMPLE_RATE, VoicesNotReady
from app.services.listening.encoder import ENCODER_DELAY_MS
from app.services.listening.script import Unit
from app.services.listening.sessions import SessionManager
from app.services.listening.units import UnitStore


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FakeSpeak:
    """Each ' / '-separated piece of a text is one chunk of ``chunk_s`` seconds with one word at 0-500 ms."""

    def __init__(self, chunk_s=1.0, error=None):
        self.chunk_s = chunk_s
        self.error = error
        self.calls = []
        self.chunks = []  # weak references to every chunk's samples

    def __call__(self, text, voice, first_limit):
        self.calls.append((text, voice, first_limit))
        return self._chunks(text)

    def _chunks(self, text):
        if self.error:
            raise self.error
        for piece in text.split(" / "):
            samples = np.full(int(SAMPLE_RATE * self.chunk_s), 0.1, dtype=np.float32)
            self.chunks.append(weakref.ref(samples))
            yield samples, [[0, 500, piece]]


def unit(text, gap=0.0, key=None):
    return Unit(text, "af_heart", gap, key or ("k" + "".join(c for c in text if c.isalnum())))


def chapter(n, chunks=1, gap=0.0, prefix="u"):
    return [unit(" / ".join(f"{prefix}{i}c{j}" for j in range(chunks)), gap) for i in range(n)]


def make(tmp_path, speak=None, clock=None):
    store = UnitStore(str(tmp_path / "units"))
    manager = SessionManager(store, speak or FakeSpeak(), str(tmp_path / "sessions"), clock=clock or Clock())
    return manager, store


async def steps_until(manager, session, parts):
    while len(session.parts) < parts:
        assert await manager.step()


def run(coro):
    return asyncio.run(coro)


def test_first_part_is_one_sentence(tmp_path):
    speak = FakeSpeak()
    manager, _ = make(tmp_path, speak)
    units = [unit("First. / More words here / and more", 0.35), unit("Next one")]

    async def go():
        s = manager.start("ann", "b1", "c1", units, 0, None)
        assert await manager.step()
        part = await manager.wait_part(s.id, 0, 0, timeout_s=0)
        return s, part

    s, part = run(go())
    assert speak.calls == [(units[0].text, "af_heart", 160)]
    assert part.n == 0 and not part.last
    assert part.start_ms == 0 and part.duration_ms == 1000
    assert part.words == [[ENCODER_DELAY_MS, 500 + ENCODER_DELAY_MS, "First."]]
    assert os.path.getsize(part.path) > 0
    assert part.path == os.path.join(str(tmp_path / "sessions"), s.id, "part-0.mp3")


def test_first_part_of_cached_unit_is_the_whole_unit(tmp_path):
    speak = FakeSpeak()
    manager, store = make(tmp_path, speak)
    units = chapter(3, chunks=2, gap=0.35)
    store.put(units[1].key, np.zeros(2 * SAMPLE_RATE, dtype=np.float32), [[0, 500, "a"], [1000, 1500, "b"]])

    async def go():
        s = manager.start("ann", "b1", "c1", units, 1, None)
        assert await manager.step()
        return s

    s = run(go())
    assert speak.calls == []
    assert s.parts[0].duration_ms == 2350
    assert [w[0] for w in s.parts[0].words] == [ENCODER_DELAY_MS, 1000 + ENCODER_DELAY_MS]


def test_parts_grow_with_lead(tmp_path):
    manager, _ = make(tmp_path)
    units = chapter(30, chunks=10)

    async def go():
        s = manager.start("ann", "b1", "c1", units, 0, None)
        await steps_until(manager, s, 2)
        assert s.parts[1].duration_ms == 6000  # lead 1 s -> at least 6 s
        await manager.wait_part(s.id, 1, heard_ms=1000, timeout_s=0)  # made 7 s, heard 1 s: lead 6 s
        await steps_until(manager, s, 3)
        assert s.parts[2].duration_ms <= 6000
        while len(s.parts) < 9:
            assert await manager.step()
        return s

    s = run(go())
    assert max(p.duration_ms for p in s.parts) == 90000
    assert all(p.duration_ms <= 90000 for p in s.parts)
    for before, after in zip(s.parts, s.parts[1:], strict=False):
        assert after.start_ms == before.start_ms + before.duration_ms


def test_cached_units_cost_no_speech(tmp_path):
    speak = FakeSpeak()
    manager, store = make(tmp_path, speak)
    units = chapter(4)
    for u in units[1:3]:
        store.put(u.key, np.zeros(SAMPLE_RATE, dtype=np.float32), [[0, 500, u.text]])

    async def go():
        s = manager.start("ann", "b1", "c1", units, 0, None)
        while not (s.parts and s.parts[-1].last):
            assert await manager.step()
        return s

    s = run(go())
    assert [c[0] for c in speak.calls] == [units[0].text, units[3].text]
    assert s.parts[-1].last
    words = [w for p in s.parts for w in p.words]
    assert [w[2] for w in words] == [u.text for u in units]
    assert [w[0] for w in words] == [i * 1000 + ENCODER_DELAY_MS for i in range(4)]
    assert store.get(units[3].key) is not None


def test_pause_from_script_not_chunk(tmp_path):
    manager, _ = make(tmp_path)
    units = [unit("Lead in"), unit("Heading / still heading", gap=0.6), unit("Body text")]

    async def go():
        s = manager.start("ann", "b1", "c1", units, 0, None)
        await steps_until(manager, s, 2)
        return s

    s = run(go())
    words = {w[2]: w[0] for p in s.parts for w in p.words}
    assert words["Heading"] == 1000 + ENCODER_DELAY_MS
    assert words["still heading"] == 2000 + ENCODER_DELAY_MS  # no pause between chunks of one unit
    assert words["Body text"] == 3600 + ENCODER_DELAY_MS  # 0.6 s after the heading unit
    assert s.parts[-1].last and s.parts[-1].duration_ms == 3600  # 3 s of speech + the heading's 0.6 s


def test_new_session_replaces_old(tmp_path):
    manager, store = make(tmp_path)
    units = chapter(20)

    async def go():
        old = manager.start("ann", "b1", "c1", units, 0, None)
        await steps_until(manager, old, 2)
        waiter = asyncio.create_task(manager.wait_part(old.id, 5, 0, timeout_s=5))
        await asyncio.sleep(0)
        new = manager.start("ann", "b1", "c2", chapter(3, prefix="n"), 0, None)
        with pytest.raises(KeyError):
            await waiter
        with pytest.raises(KeyError):
            await manager.wait_part(old.id, 0, 0, timeout_s=0)
        assert await manager.step()
        part = await manager.wait_part(new.id, 0, 0, timeout_s=0)
        return old, new, part

    old, new, part = run(go())
    assert [w[2] for w in part.words] == ["n0c0"]
    assert store.get(units[0].key) is not None  # finished units of the old session stay cached
    assert manager.sessions == {new.id: new}


def test_spare_time_makes_next_chapter(tmp_path):
    speak = FakeSpeak(chunk_s=100)
    manager, store = make(tmp_path, speak)
    units = chapter(5)
    following = chapter(2, prefix="next")
    built = []

    def next_chapter():
        built.append(1)
        return following

    async def go():
        s = manager.start("ann", "b1", "c1", units, 0, next_chapter)
        await steps_until(manager, s, 2)  # 200 s made, nothing heard: lead 200 s
        assert built == []
        assert await manager.step()
        assert built == [1]
        assert speak.calls[-1][0] == following[0].text
        assert await manager.step()  # finishes that unit (into the store), speaks the next one
        assert speak.calls[-1][0] == following[1].text
        assert store.get(following[0].key) is not None
        assert built == [1]  # built once
        assert len(s.parts) == 2  # spare steps make no parts
        await manager.wait_part(s.id, 2, heard_ms=100000, timeout_s=0)  # lead 100 s
        assert await manager.step()
        assert speak.calls[-1][0] == units[2].text

    run(go())


def test_idle_session_dropped_after_60s(tmp_path):
    clock = Clock()
    manager, _ = make(tmp_path, clock=clock)

    async def go():
        s = manager.start("ann", "b1", "c1", chapter(3), 0, None)
        assert await manager.step()
        clock.t += 30
        await manager.wait_part(s.id, 0, 0, timeout_s=0)
        clock.t += 59
        manager.cleanup()
        assert s.id in manager.sessions
        clock.t += 2
        manager.cleanup()
        with pytest.raises(KeyError):
            await manager.wait_part(s.id, 0, 0, timeout_s=0)
        folder = os.path.dirname(s.parts[0].path)
        assert os.path.isdir(folder)
        clock.t += 9 * 60
        manager.cleanup()
        assert os.path.isdir(folder)
        clock.t += 61
        manager.cleanup()
        assert not os.path.exists(folder)

    run(go())


def test_memory_one_part(tmp_path):
    speak = FakeSpeak()
    manager, _ = make(tmp_path, speak)

    async def go():
        s = manager.start("ann", "b1", "c1", chapter(20), 0, None)
        await steps_until(manager, s, 3)
        return s

    run(go())
    gc.collect()
    first_part_chunks = speak.chunks[:1]
    assert first_part_chunks[0]() is None


def test_voices_not_ready_reaches_waiter(tmp_path):
    manager, _ = make(tmp_path, FakeSpeak(error=VoicesNotReady()))

    async def go():
        s = manager.start("ann", "b1", "c1", chapter(3), 0, None)
        waiter = asyncio.create_task(manager.wait_part(s.id, 0, 0, timeout_s=5))
        await asyncio.sleep(0)
        await manager.step()
        with pytest.raises(VoicesNotReady):
            await waiter
        with pytest.raises(VoicesNotReady):
            await manager.wait_part(s.id, 0, 0, timeout_s=0)
        assert not await manager.step()  # a stopped session gives the worker nothing to do

    run(go())


def test_wait_part_times_out_with_none(tmp_path):
    manager, _ = make(tmp_path)

    async def go():
        s = manager.start("ann", "b1", "c1", chapter(3), 0, None)
        return await manager.wait_part(s.id, 0, 0, timeout_s=0.01)

    assert run(go()) is None


def test_worker_loop_makes_parts_until_cancelled(tmp_path):
    manager, _ = make(tmp_path)

    async def go():
        worker = asyncio.create_task(manager.run())
        await asyncio.sleep(0)  # the worker goes idle
        s = manager.start("ann", "b1", "c1", chapter(3), 0, None)
        part = await manager.wait_part(s.id, 0, 0, timeout_s=5)
        last = await manager.wait_part(s.id, 1, 0, timeout_s=5)
        worker.cancel()
        with pytest.raises(asyncio.CancelledError):
            await worker
        return part, last

    part, last = run(go())
    assert part.n == 0 and last.last


def test_part_times_join_exactly_with_odd_lengths(tmp_path):
    manager, _ = make(tmp_path, FakeSpeak(chunk_s=0.7371))
    units = chapter(40, gap=0.35)

    async def go():
        s = manager.start("ann", "b1", "c1", units, 0, None)
        while not (s.parts and s.parts[-1].last):
            assert await manager.step()
        return s

    s = run(go())
    for before, after in zip(s.parts, s.parts[1:], strict=False):
        assert after.start_ms == before.start_ms + before.duration_ms
    total = sum(p.duration_ms for p in s.parts)
    assert total == round(40 * (round(SAMPLE_RATE * 0.7371) + round(SAMPLE_RATE * 0.35)) * 1000 / SAMPLE_RATE)


def test_spare_skips_cached_units_cheaply_and_briefly(tmp_path):
    speak = FakeSpeak(chunk_s=100)
    manager, store = make(tmp_path, speak)
    following = chapter(200, prefix="next")
    for u in following[:150]:
        store.put(u.key, np.zeros(10, dtype=np.float32), [])
    loads = []
    real_get = store.get
    store.get = lambda key: loads.append(key) or real_get(key)

    async def go():
        s = manager.start("ann", "b1", "c1", chapter(5), 0, lambda: following)
        await steps_until(manager, s, 2)  # lead 200 s
        loads.clear()
        spare_calls = len(speak.calls)
        assert await manager.step()  # spare: skips cached units, but only a capped number per step
        assert len(speak.calls) == spare_calls  # no speech yet: still skipping
        while len(speak.calls) == spare_calls:
            assert await manager.step()
        assert speak.calls[-1][0] == following[150].text
        assert not [k for k in loads if k.startswith("knext")]  # never decoded just to learn it exists

    run(go())


def test_session_kept_by_repeat_asks(tmp_path):
    clock = Clock()
    manager, _ = make(tmp_path, clock=clock)

    async def go():
        s = manager.start("ann", "b1", "c1", chapter(3), 0, None)
        assert await manager.step()
        for _ in range(6):  # every 30 s for 3 minutes, for the part already made
            clock.t += 30
            assert await manager.wait_part(s.id, 0, 0, timeout_s=0) is not None
            manager.cleanup()
        assert s.id in manager.sessions

    run(go())


def test_short_first_chunks_while_lead_small(tmp_path):
    speak = FakeSpeak()
    manager, _ = make(tmp_path, speak)
    units = [unit("Chapter 4", gap=0.6)] + chapter(40)
    leads = []
    plain = speak.__call__

    def watching(text, voice, first_limit):
        leads.append(session.lead_ms)
        return plain(text, voice, first_limit)

    manager.speak = watching

    async def go():
        while not (session.parts and session.parts[-1].last):
            assert await manager.step()

    session = manager.start("ann", "b1", "c1", units, 0, None)
    run(go())
    limits = [c[2] for c in speak.calls]
    assert limits[0] == 160 and limits[1] == 160  # the heading, then the next paragraph also starts short
    assert any(lead >= 10000 for lead in leads)
    for lead, limit in zip(leads, limits, strict=True):
        assert limit == (160 if lead < 10000 else None)


def test_unit_with_voice_pieces_is_spoken_piece_by_piece(tmp_path):
    speak = FakeSpeak()
    manager, store = make(tmp_path, speak)
    text = '"Hi," said Tom.'
    u = Unit(text, "af_heart", 0.0, "kpieces", ((0, 5, "am_fenrir"), (6, len(text), "af_heart")))

    async def go():
        s = manager.start("ann", "b1", "c1", [u], 0, None)
        while not (s.parts and s.parts[-1].last):
            assert await manager.step()
        return s

    s = run(go())
    assert [(c[0], c[1]) for c in speak.calls] == [('"Hi,"', "am_fenrir"), ("said Tom.", "af_heart")]
    words = [w for p in s.parts for w in p.words]
    assert [w[2] for w in words] == ['"Hi,"', "said Tom."]
    assert store.get("kpieces") is not None


def test_session_takes_cast_for_unmade_units(tmp_path):
    """Character voices arrive while the narrator reads: units already made keep the narrator, later ones change;
    nothing is repeated or skipped."""
    speak = FakeSpeak()
    clock = Clock()
    manager, _ = make(tmp_path, speak, clock)
    units = chapter(4)
    cast = [Unit(u.text, "am_fenrir", u.gap_after_s, u.key + "cast") for u in units]
    ready = {"now": False}

    async def go():
        s = manager.start("ann", "b1", "c1", units, 0, None)
        s.recast = lambda: cast if ready["now"] else None
        await steps_until(manager, s, 1)
        ready["now"] = True
        clock.t += 10
        while not (s.parts and s.parts[-1].last):
            assert await manager.step()
        return s

    s = run(go())
    said = [(c[0], c[1]) for c in speak.calls]
    assert [t for t, _ in said] == [u.text for u in units]  # each unit once, in order
    assert said[0][1] == "af_heart" and said[-1][1] == "am_fenrir"
    assert s.recast is None  # asked no more once taken


def _waiting(manager, units, cast, ready, coming, clock, limit_s=180):
    s = manager.start("ann", "b1", "c1", units, 0, None)
    s.recast = lambda: cast if ready["now"] else None
    s.wait_for_cast = lambda: coming["now"]
    s.wait_until = clock() + limit_s
    return s


def test_a_session_waits_for_the_character_voices_without_reading(tmp_path):
    """Character voices on and on their way (user, 2026-12-19): nothing is read in the narrator's voice meanwhile;
    once the cast comes, the whole chapter is read with it from the first word."""
    speak = FakeSpeak()
    clock = Clock()
    manager, _ = make(tmp_path, speak, clock)
    units = chapter(3)
    cast = [Unit(u.text, "am_fenrir", u.gap_after_s, u.key + "cast") for u in units]
    ready, coming = {"now": False}, {"now": True}

    async def go():
        s = _waiting(manager, units, cast, ready, coming, clock)
        for _ in range(3):
            assert not await manager.step()  # nothing to do while waiting
            clock.t += 5
        assert speak.calls == [] and s.parts == []
        ready["now"] = True
        clock.t += 5
        while not (s.parts and s.parts[-1].last):
            assert await manager.step()
        return s

    s = run(go())
    assert [c[1] for c in speak.calls] == ["am_fenrir"] * 3
    assert s.wait_for_cast is None and s.recast is None


def test_the_narrator_starts_when_the_voices_are_no_longer_coming(tmp_path):
    """Casting failed or will not run (Claude may not prepare): the narrator reads, the cast is still taken later."""
    speak = FakeSpeak()
    clock = Clock()
    manager, _ = make(tmp_path, speak, clock)
    units = chapter(2)
    cast = [Unit(u.text, "am_fenrir", u.gap_after_s, u.key + "cast") for u in units]
    ready, coming = {"now": False}, {"now": False}

    async def go():
        s = _waiting(manager, units, cast, ready, coming, clock)
        await steps_until(manager, s, 1)
        return s

    s = run(go())
    assert speak.calls[0][1] == "af_heart"
    assert s.wait_for_cast is None and s.recast is not None


def test_waiting_for_the_voices_gives_up_after_its_limit(tmp_path):
    speak = FakeSpeak()
    clock = Clock()
    manager, _ = make(tmp_path, speak, clock)
    units = chapter(2)
    ready, coming = {"now": False}, {"now": True}

    async def go():
        s = _waiting(manager, units, units, ready, coming, clock, limit_s=30)  # under the 60 s idle drop
        assert not await manager.step()
        clock.t += 31
        await steps_until(manager, s, 1)
        return s

    s = run(go())
    assert speak.calls[0][1] == "af_heart" and s.wait_for_cast is None
