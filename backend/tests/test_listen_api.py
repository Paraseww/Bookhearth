"""The listen API: start a session, ask for its parts and their audio (fake speech, no model)."""
import os
import numpy as np
import pytest

from app import deps
from app.models import BookMetadata, Chapter
from app.services.kokoro.engine import SAMPLE_RATE, VoicesNotReady
from app.services.listening.sessions import SessionManager
from app.services.listening.units import UnitStore

TEXT = "First paragraph here.\n\nSecond paragraph here.\n\nThird paragraph here."


class FakeSpeak:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def __call__(self, text, voice, first_limit):
        self.calls.append((text, voice))
        return self._chunks(text)

    def _chunks(self, text):
        if self.error:
            raise self.error
        yield np.full(SAMPLE_RATE, 0.1, dtype=np.float32), [[0, 500, text.split()[0]]]


@pytest.fixture
def speak():
    return FakeSpeak()


@pytest.fixture
def manager(tmp_path, speak, monkeypatch):
    m = SessionManager(UnitStore(str(tmp_path / "units")), speak, str(tmp_path / "sessions"))
    monkeypatch.setattr(deps, "listening", m)
    return m


@pytest.fixture
def book(books_db):
    def chapter(cid, text):
        return Chapter(id=cid, index=1, title=cid, start_page=1, end_page=1, word_count=3,
                       estimated_listening_minutes=0.1, preview_text=text, text=text, clean_script=text)

    books_db["lk_book"] = {
        "metadata": BookMetadata(book_id="lk_book", filename="x.pdf", title="X", total_pages=1, total_chapters=2),
        "chapters": {"ch_1": chapter("ch_1", TEXT), "ch_2": chapter("ch_2", "Next one.\n\nAnd more."),
                     "ch_empty": chapter("ch_empty", "   ")},
        "cast_cache": {
            "ch_1": {"segments": [{"speaker": "Narrator", "gender": "neutral", "text": "He came."},
                                  {"speaker": "Anna", "gender": "female", "text": "Hello there."}],
                     "characters": [{"name": "Anna", "gender": "female"}]},
        },
        "file_path": None,
    }
    return "lk_book"


def listen(client, book, chapter="ch_1", **body):
    return client.post(f"/api/books/{book}/chapters/{chapter}/listen", json=body)


def test_listen_starts_at_snippet(manager, client, book):
    res = listen(client, book, voice="af_heart", from_snippet="Third paragraph here.", from_fraction=0.9)
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["start_unit"], body["unit_count"]) == (2, 3)
    assert body["start_fraction"] == pytest.approx(4 / 6)
    assert manager.sessions[body["session_id"]].start == 2


def test_listen_starts_at_a_sentence_inside_the_paragraph(manager, client, book, books_db):
    book_entry = books_db[book]
    text = "First paragraph here.\n\nSecond one starts. Then it goes on here.\n\nThird paragraph here."
    book_entry["chapters"]["ch_1"].text = book_entry["chapters"]["ch_1"].clean_script = text
    res = listen(client, book, from_snippet="Second one starts.", from_fraction=0.2, from_sentence="Then it goes")
    assert res.status_code == 200, res.text
    session = manager.sessions[res.json()["session_id"]]
    assert session.units[session.start].text == "Then it goes on here."


def test_part_waits_then_returns_words_on_session_time(manager, client, book):
    sid = listen(client, book, from_snippet="Second paragraph here.").json()["session_id"]
    res = client.get(f"/api/listen/{sid}/parts/0?heard_ms=0")
    assert res.status_code == 200, res.text
    part = res.json()
    assert part["n"] == 0 and part["start_ms"] == 0 and part["duration_ms"] > 0
    assert part["words"][0][2] == "Second"
    assert part["audio_url"] == f"/api/listen/{sid}/parts/0/audio"
    audio = client.get(part["audio_url"])
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg"
    assert len(audio.content) > 0


def test_part_not_made_yet_is_204_and_past_the_end_is_404(manager, client, book, monkeypatch):
    sid = listen(client, book).json()["session_id"]

    async def never(*a, **k):
        return None

    monkeypatch.setattr(manager, "wait_part", never)
    assert client.get(f"/api/listen/{sid}/parts/0").status_code == 204
    manager.sessions[sid].done = True
    assert client.get(f"/api/listen/{sid}/parts/5").status_code == 404
    assert client.get(f"/api/listen/{sid}/parts/5/audio").status_code == 404


def test_part_of_other_users_session_is_404(manager, client, book):
    other = manager.start("someone-else", book, "ch_1", [], 0, None)
    assert client.get(f"/api/listen/{other.id}/parts/0").status_code == 404
    assert client.get(f"/api/listen/{other.id}/parts/0/audio").status_code == 404
    assert client.get("/api/listen/nope/parts/0").status_code == 404


def test_voices_not_set_up_is_503(manager, speak, client, book):
    speak.error = VoicesNotReady("Set up voices first.")
    sid = listen(client, book).json()["session_id"]
    res = client.get(f"/api/listen/{sid}/parts/0")
    assert res.status_code == 503 and "Set up voices" in res.json()["detail"]


def test_no_text_is_400(manager, client, book):
    assert listen(client, book, "ch_empty").status_code == 400


def test_next_chapter_builds_same_voice_units(manager, client, book):
    res = listen(client, book, voice="am_eric", next_chapter_id="ch_2")
    session = manager.sessions[res.json()["session_id"]]
    units = session.next_chapter()
    assert [u.text for u in units] == ["Next one.", "And more."] and {u.voice for u in units} == {"am_eric"}


def test_negative_part_number_is_rejected(manager, client, book):
    sid = listen(client, book).json()["session_id"]
    assert client.get(f"/api/listen/{sid}/parts/-1").status_code == 422
    assert client.get(f"/api/listen/{sid}/parts/-1/audio").status_code == 422


def _cast(book, chapter="ch_1", who=None):
    from app.services.dialogue import chapter_cast

    paras = deps.narration_paragraphs_for(book, chapter)
    chapter_cast.write(deps.voices_cast_path(book, chapter), paras, who or {1: "Anna"})
    deps._save_book_cast(book, {"characters": {"Anna": {"gender": "female", "voice": "af_bella", "lines": 1,
                                                        "chapters": [chapter]}}})


@pytest.fixture
def dialogue(book, books_db):
    ch = books_db[book]["chapters"]["ch_1"]
    ch.text = ch.clean_script = 'He came in.\n\n"Hello there," said Anna.'
    yield book
    for path in (deps.voices_cast_path(book, "ch_1"), deps._book_cast_path(book)):
        if os.path.exists(path):
            os.remove(path)


def test_narrator_mode_reads_quotes_in_character_voices(manager, client, dialogue):
    _cast(dialogue)
    res = listen(client, dialogue, voice="am_michael")
    units = manager.sessions[res.json()["session_id"]].units
    assert units[0].pieces == ()
    assert [(units[1].text[a:b], v) for a, b, v in units[1].pieces] == [
        ('"Hello there,"', "af_bella"), ("said Anna.", "am_michael")]


def test_cast_not_ready_starts_with_narrator_and_is_taken_later(manager, client, dialogue, monkeypatch):
    monkeypatch.setattr(deps, "character_voices_coming", lambda b, c: False)
    res = listen(client, dialogue, voice="am_michael")
    session = manager.sessions[res.json()["session_id"]]
    assert all(not u.pieces for u in session.units)
    assert session.recast() is None
    _cast(dialogue)
    later = session.recast()
    assert later[1].pieces


def test_character_voices_off_reads_all_in_narrator(manager, client, dialogue, monkeypatch):
    _cast(dialogue)
    monkeypatch.setattr(deps.accounts, "get_prefs", lambda uid: {"ai_auto": True, "character_voices": False})
    res = listen(client, dialogue, voice="am_michael")
    session = manager.sessions[res.json()["session_id"]]
    assert all(not u.pieces for u in session.units) and session.recast is None


def test_characters_route_lists_the_book_cast(client, dialogue):
    deps._save_book_cast(dialogue, {"characters": {
        "Anna": {"gender": "female", "voice": "af_bella", "lines": 3, "chapters": ["ch_1"]},
        "Tom": {"gender": "male", "voice": "am_fenrir", "lines": 9, "chapters": ["ch_1"]},
        "Voice": {"gender": "unknown", "voice": "", "lines": 1, "chapters": ["ch_1"]}}})
    res = client.get(f"/api/books/{dialogue}/characters")
    assert res.status_code == 200, res.text
    assert res.json() == [
        {"name": "Tom", "gender": "male", "voice": "am_fenrir", "voice_name": "Fenrir", "lines": 9},
        {"name": "Anna", "gender": "female", "voice": "af_bella", "voice_name": "Bella", "lines": 3}]


def test_waiting_for_the_cast_reads_the_chapter_only_when_the_cast_file_changes(tmp_path, monkeypatch):
    # Fix 5: while the agent has not cast the chapter, the 5 s check looks at the file, not the whole chapter.
    from app.routers import listen

    path = tmp_path / "c.cast.json"
    monkeypatch.setattr(deps, "voices_cast_path", lambda b, c: str(path))
    calls = []
    monkeypatch.setattr(listen, "_cast_units", lambda b, c, v: calls.append(1) or None)
    check = listen._recast_when_ready("b", "c", "af_heart")
    assert check() is None and check() is None and calls == []
    path.write_text("{}")
    assert check() is None and calls == [1]
    assert check() is None and calls == [1]  # same file: not read again


def test_listening_waits_while_the_character_voices_are_on_their_way(manager, client, dialogue, monkeypatch):
    monkeypatch.setattr(deps, "character_voices_coming", lambda b, c: True)
    res = listen(client, dialogue, voice="af_heart")
    assert res.json()["waiting_for_voices"] is True
    session = manager.sessions[res.json()["session_id"]]
    assert session.wait_for_cast is not None and session.wait_for_cast() is True
    assert session.recast is not None


def test_listening_does_not_wait_when_the_voices_are_not_coming(manager, client, dialogue, monkeypatch):
    monkeypatch.setattr(deps, "character_voices_coming", lambda b, c: False)
    res = listen(client, dialogue, voice="af_heart")
    assert res.json()["waiting_for_voices"] is False
    assert manager.sessions[res.json()["session_id"]].wait_for_cast is None


def test_listening_does_not_wait_when_the_cast_is_ready(manager, client, dialogue, monkeypatch):
    monkeypatch.setattr(deps, "character_voices_coming", lambda b, c: True)
    _cast(dialogue)
    res = listen(client, dialogue, voice="af_heart")
    assert res.json()["waiting_for_voices"] is False


def test_nothing_is_read_before_the_wait_for_voices_begins(manager, client, dialogue, monkeypatch):
    """Seen 2026-12-27: 3 seconds were read, then the voice was silent for a minute until the characters' voices came."""
    monkeypatch.setattr(deps, "character_voices_coming", lambda b, c: True)

    to_read = []

    def eta(b, c):
        to_read.append(manager._pick()[0])  # what the worker, which goes on meanwhile, would start on
        return 75

    monkeypatch.setattr(deps, "voices_eta_s", eta)
    listen(client, dialogue, voice="af_heart")
    assert to_read == [None] and manager._pick()[0] is None


def test_waiting_tells_roughly_how_long(manager, client, dialogue, monkeypatch):
    monkeypatch.setattr(deps, "character_voices_coming", lambda b, c: True)
    monkeypatch.setattr(deps, "voices_eta_s", lambda b, c: 75)
    assert listen(client, dialogue, voice="af_heart").json()["voices_eta_s"] == 75


def test_no_time_when_not_waiting(manager, client, dialogue, monkeypatch):
    monkeypatch.setattr(deps, "character_voices_coming", lambda b, c: False)
    assert listen(client, dialogue, voice="af_heart").json()["voices_eta_s"] is None
