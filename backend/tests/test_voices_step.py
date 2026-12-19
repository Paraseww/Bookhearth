"""The voices step: code numbers the quotes, Claude (fake here) says who speaks, the chapter's cast is saved."""
import json
import os
import re
from unittest.mock import patch

import pytest

from app import deps
from app.services.dialogue import chapter_cast
from tests.test_epub_upload import build, page, upload

GUIDE = {"summary": "A short guide.", "names": [], "terms": []}
DIALOGUE = ('<h1>One</h1><p>"Let me in!" cried Tom.</p><p>"Go away," said the guard.</p>'
            '<p>Nan smiled. "He will come back."</p><p>"I am cold," said Tom.</p><p>"Then run," said Nan.</p>')
FEW = ('<h1>One</h1><p>The author writes, "Men are different." Later: "So are women."</p>'
       '<p>"Listen," she said. "Please."</p>')


@pytest.fixture
def book(user_client, tmp_path):
    made = []

    def make(body=DIALOGUE, email="voices@example.com"):
        with patch.object(deps.book_details, "start"):
            c = user_client(email)
            r = upload(c, build(tmp_path, files={"c1.xhtml": page(body), "c2.xhtml": page("<h1>Two</h1><p>x</p>")}))
        assert r.status_code == 200, r.text
        b = r.json()["book"]["book_id"]
        made.append(b)
        return c, b, f"{b}_ch_1"

    yield make
    for b in made:
        deps.book_agent.stop(b)
        deps.store.delete(b)


class _Calls(list):
    fail = None
    reply = None


@pytest.fixture
def claude(monkeypatch):
    calls = _Calls()
    reply = {"characters": [{"name": "Tom", "gender": "male"}, {"name": "Guard", "gender": "male"},
                            {"name": "Nan", "gender": "female"}],
             "quotes": [{"q": 1, "speaker": "Tom"}, {"q": 2, "speaker": "Guard"}, {"q": 3, "speaker": "Nan"},
                        {"q": 4, "speaker": "Tom"}, {"q": 5, "speaker": "Nan"}]}

    def fake(model, system, user, json_mode=False, images=None):
        if "who speaks" in system:
            calls.append(user)
            if isinstance(calls.fail, Exception):
                raise calls.fail
            return json.dumps(calls.reply or reply)
        return json.dumps(GUIDE)

    monkeypatch.setattr(deps.llm_service, "_complete", fake)
    return calls


def _run(b, ch):
    deps.book_agent.focus(b, [ch])
    assert deps.book_agent.wait_idle(b, timeout=10)
    return deps.book_agent.state(b, ch)


def test_voices_step_saves_chapter_cast(book, claude):
    _, b, ch = book()
    state = _run(b, ch)
    assert state["steps"]["voices"]["status"] == "done"
    assert len(claude) == 1
    assert "Q1" in claude[0] and "cried Tom" in claude[0]
    who = chapter_cast.read(deps.voices_cast_path(b, ch), deps.narration_paragraphs_for(b, ch))
    assert who == {1: "Tom", 2: "Guard", 3: "Nan", 4: "Tom", 5: "Nan"}
    cast = deps.book_cast(b)
    tom, nan = cast["characters"]["Tom"], cast["characters"]["Nan"]
    assert tom["voice"].startswith("am_") and nan["voice"].startswith("af_")


def test_no_quotes_no_claude_call(book, claude):
    _, b, ch = book(body="<h1>One</h1><p>Nobody says a word here.</p>")
    assert _run(b, ch)["steps"]["voices"]["status"] == "done"
    assert claude == []


def test_few_quotes_read_by_the_narrator_without_claude(book, claude):
    """Men Are from Mars ch 1: Claude spent 2.6k tokens to say its 4 quotes were all the narrator's (2026-12-17).
    Under MIN_QUOTES_FOR_CLAUDE quotes the narrator reads them and Claude is never asked."""
    _, b, ch = book(body=FEW)
    assert _run(b, ch)["steps"]["voices"]["status"] == "done"
    assert claude == []
    who = chapter_cast.read(deps.voices_cast_path(b, ch), deps.narration_paragraphs_for(b, ch))
    assert who == {1: "narrator", 2: "narrator", 3: "narrator", 4: "narrator"}


def test_cast_step_failure_leaves_narrator(book, claude):
    from app.services.claude_code import ClaudeCodeError

    claude.fail = ClaudeCodeError("Your Claude plan's usage limit was reached.")
    _, b, ch = book()
    state = _run(b, ch)
    assert state["steps"]["voices"]["status"] == "failed"
    assert "usage limit" in state["steps"]["voices"]["error"]
    assert chapter_cast.read(deps.voices_cast_path(b, ch), deps.narration_paragraphs_for(b, ch)) is None


def test_long_chapter_split_into_calls(book, claude, monkeypatch):
    from app.services.dialogue import step as voices_step

    monkeypatch.setattr(voices_step, "QUOTES_PER_CALL", 3)
    claude.reply = {"characters": [{"name": "Tom", "gender": "male"}],
                    "quotes": [{"q": q, "speaker": "Tom"} for q in range(1, 6)]}
    _, b, ch = book()
    _run(b, ch)
    assert len(claude) == 2
    assert "Q4" in claude[1] and "Q1" not in claude[1]
    assert '"Tom"' in claude[1]  # known characters travel to the next call


def test_voices_switched_off_spends_nothing(book, claude):
    c, b, ch = book()
    c.put("/api/settings/echo", json={"character_voices": False})
    assert _run(b, ch)["steps"]["voices"]["status"] == "done"
    assert claude == []
    # Switched on again: opening the chapter makes its voices.
    c.put("/api/settings/echo", json={"character_voices": True})
    c.post(f"/api/books/{b}/chapters/{ch}/agent/focus")
    assert deps.book_agent.wait_idle(b, timeout=10)
    assert len(claude) == 1


def test_stale_chapter_cast_is_redone_on_open(book, claude):
    import json as _json

    c, b, ch = book()
    _run(b, ch)
    path = deps.voices_cast_path(b, ch)
    data = _json.load(open(path))
    data["text"] = "old-text-hash"  # the text changed since (a fix)
    _json.dump(data, open(path, "w"))
    c.post(f"/api/books/{b}/chapters/{ch}/agent/focus")
    assert deps.book_agent.wait_idle(b, timeout=10)
    assert len(claude) == 2
    assert deps.book_cast(b)["characters"]["Tom"]["lines"] == 2  # this chapter's 2 lines counted once, not twice


def test_cast_lock_is_per_book():
    assert deps._cast_lock_for("a") is deps._cast_lock_for("a")
    assert deps._cast_lock_for("a") is not deps._cast_lock_for("b")


def test_few_quotes_still_cast_once_the_book_has_characters():
    """A story keeps its voices: Elizabeth must not switch to the narrator in a chapter with 3 quotes (user,
    2026-12-17). The skip is only for books with no characters yet (non-fiction)."""
    from app.services.dialogue.cast import new_cast
    from app.services.dialogue.step import cast_chapter

    paras = ['"Listen," said Tom.', '"No," said Nan.']
    asked = []

    def ask(title, known, batch, **_):
        asked.append(known)
        return {"characters": [], "quotes": [{"q": 1, "speaker": "Tom"}, {"q": 2, "speaker": "Nan"}]}, {}

    cast = new_cast()
    who, _ = cast_chapter(paras, "Two", "c2", cast, ask, ["af_bella"], ["am_puck"], lambda a, b: a)
    assert asked == [] and who == {1: "narrator", 2: "narrator"}  # no characters yet: skipped

    cast["characters"] = {"Tom": {"name": "Tom", "gender": "male", "voice": "am_puck", "lines": 9, "chapters": ["c1"]},
                          "Nan": {"name": "Nan", "gender": "female", "voice": "af_bella", "lines": 4, "chapters": ["c1"]}}
    who, _ = cast_chapter(paras, "Two", "c2", cast, ask, ["af_bella"], ["am_puck"], lambda a, b: a)
    assert len(asked) == 1 and who == {1: "Tom", 2: "Nan"}


def test_a_skipped_quiet_chapter_is_cast_once_the_book_has_characters(book, claude):
    # Fix 3: a story first prepared at a quiet chapter (few quotes, no characters yet) is cast on a later open.
    c, b, ch = book(body=FEW)
    _run(b, ch)
    assert claude == []
    with deps._cast_lock_for(b):
        cast = deps.book_cast(b)
        cast["characters"]["Tom"] = {"gender": "male", "voice": "am_puck", "lines": 5, "chapters": ["x"]}
        deps._save_book_cast(b, cast)
    c.post(f"/api/books/{b}/chapters/{ch}/agent/focus")
    assert deps.book_agent.wait_idle(b, timeout=10)
    assert len(claude) == 1


def test_a_chapter_cast_by_claude_is_not_redone_on_open(book, claude):
    c, b, ch = book()
    _run(b, ch)
    c.post(f"/api/books/{b}/chapters/{ch}/agent/focus")
    assert deps.book_agent.wait_idle(b, timeout=10)
    assert len(claude) == 1


def test_casting_request_carries_the_saved_chapter_summary(book, claude):
    _, b, ch = book()
    _run(b, ch)
    assert len(claude) == 1
    assert "Chapter summary: A short guide." in claude[0]


def test_summary_is_made_before_casting_when_missing(book, claude, monkeypatch):
    import os

    from app.services import guide as guide_service

    _, b, ch = book()
    _run(b, ch)
    path = guide_service.guide_path(deps.docling_service.cache_dir, b, ch)
    os.remove(path)
    os.remove(deps.voices_cast_path(b, ch))
    deps.book_agent.redo(b, ch, "voices")  # only the voices step runs again
    state = _run(b, ch)
    assert state["steps"]["voices"]["status"] == "done"
    assert os.path.exists(path)
    assert len(claude) == 2 and "Chapter summary: A short guide." in claude[1]


def test_guide_characters_give_the_right_voice_from_the_first_line(book, claude, monkeypatch):
    """One lane: the guide call (the only extra one) names the characters' genders; casting uses them."""
    guide = {**GUIDE, "characters": [{"name": "Tom", "gender": "male"}, {"name": "Guard", "gender": "male"},
                                     {"name": "Nan", "gender": "female"}]}
    monkeypatch.setattr(deps.llm_service, "_complete", _with_guide(claude, guide))
    claude.reply = {"characters": [{"name": "Tom", "gender": "unknown"}, {"name": "Guard", "gender": "unknown"},
                                   {"name": "Nan", "gender": "unknown"}],
                    "quotes": [{"q": 1, "speaker": "Tom"}, {"q": 2, "speaker": "Guard"}, {"q": 3, "speaker": "Nan"},
                               {"q": 4, "speaker": "Tom"}, {"q": 5, "speaker": "Nan"}]}
    _, b, ch = book()
    _run(b, ch)
    assert claude.guides == 1 and len(claude) == 1  # one guide call and one casting call
    assert "Characters in this chapter:" in claude[0]
    chars = deps.book_cast(b)["characters"]
    assert chars["Nan"]["gender"] == "female" and chars["Nan"]["voice"].startswith("af_")
    assert chars["Tom"]["voice"].startswith("am_") and chars["Guard"]["voice"].startswith("am_")


def test_a_saved_guide_is_not_remade_for_casting_when_only_other_rules_changed(book, claude, monkeypatch):
    from app.services import guide as guide_service

    _, b, ch = book()
    _run(b, ch)
    path = guide_service.guide_path(deps.docling_service.cache_dir, b, ch)
    saved = guide_service.read_guide(path)
    saved["rules_version"] = "older"  # e.g. the Voices rules were edited
    with open(path, "w") as f:
        json.dump(saved, f)
    import os
    os.remove(deps.voices_cast_path(b, ch))
    monkeypatch.setattr(deps.llm_service, "_complete", _with_guide(claude, GUIDE))
    deps.book_agent.redo(b, ch, "voices")
    _run(b, ch)
    assert claude.guides == 0 and len(claude) == 2


def _with_guide(calls, guide):
    calls.guides = 0

    def fake(model, system, user, json_mode=False, images=None):
        if "who speaks" in system:
            calls.append(user)
            return json.dumps(calls.reply) if calls.reply else json.dumps(
                {"characters": [], "quotes": [{"q": n, "speaker": "narrator"} for n in range(1, 6)]})
        calls.guides += 1
        return json.dumps(guide)

    return fake


def test_the_whole_character_voices_trip(user_client, tmp_path, monkeypatch):
    """End to end, with fake Claude: the guide call gives the summary and the characters' genders; casting gets
    that summary and list, and an untagged run of dialogue as one exchange block; voices come out of the right
    gender at once; then the same file uploaded again is the same book (its fingerprint) and opening the chapter
    makes no new Claude call."""
    body = ('<h1>One</h1><p>Maya came in. "Where were you?" asked Maya.</p><p>"Out."</p><p>"Where?"</p>'
            '<p>"Nowhere."</p><p>Tom turned away. "Fine," he said.</p>')
    guide = {"summary": "Maya asks Tom where he was, and he will not say.", "names": ["Maya", "Tom"], "terms": [],
             "characters": [{"name": "Maya", "gender": "female"}, {"name": "Tom", "gender": "male"}]}
    calls = {"guide": [], "cast": []}  # guide: the chapter title of each guide call

    def fake(model, system, user, json_mode=False, images=None):
        if "who speaks" in system:
            calls["cast"].append(user)
            # From the quotes alone Claude cannot tell the genders: the guide's list must fill them in.
            return json.dumps({"characters": [{"name": "Maya", "gender": "unknown"},
                                              {"name": "Tom", "gender": "unknown"}],
                               "quotes": [{"q": 1, "speaker": "Maya"}, {"q": 2, "speaker": "Tom"},
                                          {"q": 3, "speaker": "Maya"}, {"q": 4, "speaker": "Tom"},
                                          {"q": 5, "speaker": "Tom"}]})
        calls["guide"].append(re.search(r'chapter "([^"]+)"', user).group(1))
        return json.dumps(guide)

    monkeypatch.setattr(deps.llm_service, "_complete", fake)
    path = build(tmp_path, files={"c1.xhtml": page(body), "c2.xhtml": page("<h1>Two</h1><p>x</p>")})
    with patch.object(deps.book_details, "start"):
        c = user_client("trip@example.com")
        first = upload(c, path)
        assert first.status_code == 200, first.text
        b = first.json()["book"]["book_id"]
        ch = f"{b}_ch_1"
        try:
            state = _run(b, ch)
            assert state["steps"]["guide"]["status"] == "done" and state["steps"]["voices"]["status"] == "done"

            # One guide call and one casting call for the chapter.
            assert calls["guide"] == ["One"] and len(calls["cast"]) == 1
            prompt = calls["cast"][0]
            assert "Chapter summary: Maya asks Tom where he was, and he will not say." in prompt
            assert ('Characters in this chapter: [{"name": "Maya", "gender": "female"}, '
                    '{"name": "Tom", "gender": "male"}]') in prompt
            assert "Exchange Q1-Q4 (no speaker tags after Q1):" in prompt
            assert '\n  Q2: "Out."\n  Q3: "Where?"\n  Q4: "Nowhere."\n' in prompt
            assert 'Q5 | before: Tom turned away. | quote: "Fine," | after: he said.' in prompt

            # Who speaks is saved for the chapter; genders from the guide, voices of the right gender at once.
            who = chapter_cast.read(deps.voices_cast_path(b, ch), deps.narration_paragraphs_for(b, ch))
            assert who == {1: "Maya", 2: "Tom", 3: "Maya", 4: "Tom", 5: "Tom"}
            chars = deps.book_cast(b)["characters"]
            assert chars["Maya"]["gender"] == "female" and chars["Maya"]["voice"].startswith("af_")
            assert chars["Tom"]["gender"] == "male" and chars["Tom"]["voice"].startswith("am_")

            # The same file again: its fingerprint gives the same book, and reopening spends nothing on chapter
            # One. (Opening a chapter also prepares the next one: chapter Two gets its first guide, and has no
            # quotes, so no casting call.)
            again = upload(c, path)
            assert again.status_code == 200 and again.json()["book"]["book_id"] == b
            assert c.post(f"/api/books/{b}/chapters/{ch}/agent/focus").status_code == 200
            assert deps.book_agent.wait_idle(b, timeout=10)
            assert calls["guide"] == ["One", "Two"] and len(calls["cast"]) == 1
            assert chapter_cast.read(deps.voices_cast_path(b, ch), deps.narration_paragraphs_for(b, ch)) == who
            assert deps.book_cast(b)["characters"]["Maya"]["voice"] == chars["Maya"]["voice"]
        finally:
            deps.book_agent.stop(b)
            deps.store.delete(b)


def test_a_chapter_cast_by_older_casting_code_is_cast_again_on_open(book, claude):
    # Real check 2026-12-19: a chapter cast on 2026-12-17 kept 43 of 59 quotes on the narrator after the casting
    # improvements, because its text had not changed. Casts saved by older casting code count as out of date.
    c, b, ch = book()
    _run(b, ch)
    path = deps.voices_cast_path(b, ch)
    data = json.load(open(path))
    data["version"] = 1  # saved before the version went up
    json.dump(data, open(path, "w"))
    c.post(f"/api/books/{b}/chapters/{ch}/agent/focus")
    assert deps.book_agent.wait_idle(b, timeout=10)
    assert len(claude) == 2
    assert chapter_cast.read(path, deps.narration_paragraphs_for(b, ch)) is not None
    assert deps.book_cast(b)["characters"]["Tom"]["lines"] == 2  # counted once, not twice


def test_character_voices_coming_follows_the_agent(book, claude, monkeypatch):
    _, b, ch = book()
    monkeypatch.setattr(deps, "_owner_lets_claude_prepare", lambda book_id: True)
    assert deps.character_voices_coming(b, ch)  # not prepared yet: the voices step waits its turn
    _run(b, ch)
    assert not deps.character_voices_coming(b, ch)  # done: nothing more is coming
    state = deps.book_agent.state(b, ch)
    monkeypatch.setattr(deps.book_agent, "state", lambda *_: {**state, "steps": {
        **state["steps"], "guide": {"status": "failed", "error": "limit"}, "voices": {"status": "waiting", "error": None}}})
    assert not deps.character_voices_coming(b, ch)  # a step before it failed: the chain stopped
    monkeypatch.setattr(deps.book_agent, "state", lambda *_: {**state, "steps": {
        **state["steps"], "voices": {"status": "waiting", "error": None}}})
    assert deps.character_voices_coming(b, ch)
    monkeypatch.setattr(deps, "_owner_lets_claude_prepare", lambda book_id: False)
    assert not deps.character_voices_coming(b, ch)  # Claude may not prepare on its own


def test_bad_answers_twice_fail_the_voices_step_without_saving_all_narrator(book, claude):
    claude.reply = {"characters": [{"name": "Tom", "gender": "male"}], "quotes": []}
    _, b, ch = book()
    state = _run(b, ch)
    assert state["steps"]["voices"]["status"] == "failed"
    assert len(claude) == 2  # asked once more before giving up
    assert not os.path.exists(deps.voices_cast_path(b, ch))
    assert deps.book_cast(b)["characters"] == {}
