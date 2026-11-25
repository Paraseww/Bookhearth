"""Deciding a fix: the guess rules (pure code) and the three Claude calls (fake replies, no network)."""
import json

import pytest

from app.services.claude_code import ClaudeCodeError, ContentFilterBlocked
from app.services.fixing import decide
from app.services.llm_service import UniversalAIGateway

GUIDE = {"summary": "A chapter about Maria Okonkwo and the harbour.", "names": ["Okonkwo"], "terms": ["breakwater"]}
CHAPTER = "The breakwater held. Maria spoke to Okonkwo about the harbour.\n"


def spot(start=0, end=0, kind="word", **extra):
    return {"start": start, "end": end, "kind": kind, "detector": "d", "reason": "r", **extra}


def prop(wrong, right, **kw):
    base = {"wrong": wrong, "right": right, "proof": "the guide says so", "alternatives": ["other"], "sure": True}
    return {**base, **kw}


def place(wrong, text=CHAPTER):
    i = text.index(wrong)
    return spot(i, i + len(wrong))


# ---- rules, one helper each ----

def test_no_proof_rule():
    assert decide.lacks_proof(prop("a", "b", proof="  "))
    assert decide.lacks_proof(prop("a", "b", alternatives=[]))
    assert decide.lacks_proof(prop("a", "b", sure=False))
    assert not decide.lacks_proof(prop("a", "b"))


def test_layout_rule():
    assert decide.is_layout_or_quote(spot(kind="layout"), prop("a", "b"))
    assert decide.is_layout_or_quote(spot(page=3), prop("a", "b"))
    assert decide.is_layout_or_quote(spot(), prop('"hello', "hello"))
    assert decide.is_layout_or_quote(spot(), prop("Chapter", "# Chapter"))
    assert not decide.is_layout_or_quote(spot(), prop("harbor", "harbour"))
    assert not decide.is_layout_or_quote(spot(), prop("don't", "dont"))


def test_inserts_words_rule():
    assert decide.changes_word_count(prop("the harbour", "the old harbour"))
    assert not decide.changes_word_count(prop("thecat", "the cat"))  # a lost space is a slip
    assert not decide.changes_word_count(prop("harbor", "harbour"))


def test_number_rule():
    assert decide.touches_number(prop("in 1999", "in 1998"))
    assert decide.touches_number(prop("12", "I2"))
    assert not decide.touches_number(prop("harbor", "harbour"))


def test_unknown_name_rule():
    text = "He saw Marla come."
    assert decide.unknown_name(prop("Marla", "Maria"), place("Marla", text), GUIDE, text)  # not in guide
    assert not decide.unknown_name(prop("Okonkw0", "Okonkwo"), spot(), GUIDE, CHAPTER)  # guide name
    assert not decide.unknown_name(prop("tbe", "The"), spot(0, 3), GUIDE, "tbe harbour")  # sentence start


def test_unknown_name_mid_sentence_capital():
    text = "we saw tbe harbour"
    assert decide.unknown_name(prop("tbe", "Tbe"), place("tbe", text), GUIDE, text)
    assert not decide.unknown_name(prop("tbe", "the"), place("tbe", text), GUIDE, text)


def test_typical_slip_rule():
    for wrong, right in [("Iike", "like"), ("tbe", "the"), ("rnay", "may"), ("cloor", "door"), ("vvas", "was"),
                         ("harb0ur", "harbour"), ("harbor", "harbour"), ("thecat", "the cat"),
                         ("the cat", "thecat"), ("l", "I"), ("1t", "It"), ("hou se", "house")]:
        assert decide.typical_slip(wrong, right), (wrong, right)
    for wrong, right in [("big", "huge"), ("harbour", "market"), ("tbe sea", "a lake")]:
        assert not decide.typical_slip(wrong, right), (wrong, right)


def test_known_word_rule():
    assert decide.new_words_known("harb0ur", "harbour", GUIDE, CHAPTER)  # dictionary
    assert decide.new_words_known("brekwater", "breakwater", GUIDE, CHAPTER)  # guide term
    assert decide.new_words_known("Okonkw0", "Okonkwo", GUIDE, CHAPTER)  # guide name
    assert decide.new_words_known("spoek", "spoke", GUIDE, "x")  # dictionary
    assert not decide.new_words_known("harbour", "hrabour", GUIDE, CHAPTER)
    assert decide.new_words_known("zzq", "zzqq", GUIDE, "a zzqq b")  # the chapter itself has it


# ---- guess_check as a whole ----

def test_guess_check_apply():
    text = "The harb0ur was calm."
    assert decide.guess_check(prop("harb0ur", "harbour"), place("harb0ur", text), GUIDE, text) == "apply"


def test_guess_check_blind_when_not_a_typical_slip():
    text = "The big ship was calm."
    assert decide.guess_check(prop("big", "huge"), place("big", text), GUIDE, text) == "blind"


@pytest.mark.parametrize("p", [
    prop("harb0ur", "harbour", sure=False),
    prop("harb0ur", "harbour", proof=""),
    prop("harb0ur", "harbour", alternatives=[]),
    prop("harb0ur", "Harb0ur.", proof=""),  # same text, nothing proven: still a picture
    prop("harb0ur", "the harbour"),
    prop("harb0ur", "hrabour"),
    prop("", "harbour"),
    prop("elsewhere", "harbour"),  # not where the spot is
])
def test_guess_check_picture(p):
    text = "The harb0ur was calm."
    assert decide.guess_check(p, place("harb0ur", text), GUIDE, text) == "picture"


def test_guess_check_keep_when_proven_fine():
    text = "The harb0ur was calm."
    p = prop("harb0ur", "harb0ur", proof="the guide spells it so")
    assert decide.guess_check(p, place("harb0ur", text), GUIDE, text) == "keep"
    # not sure or layout still go to the picture
    assert decide.guess_check({**p, "sure": False}, place("harb0ur", text), GUIDE, text) == "picture"
    assert decide.guess_check(p, spot(0, 7, kind="layout"), GUIDE, "harb0ur") == "picture"


def test_keep_only_when_exactly_unchanged():
    t1, t2 = "The har bour was calm.", "I dont know."
    assert decide.guess_check(prop("har bour", "harbour"), place("har bour", t1), GUIDE, t1) == "apply"
    assert decide.guess_check(prop("dont", "don't"), place("dont", t2), GUIDE, t2) != "keep"
    assert decide.guess_check(prop("dont", "dont"), place("dont", t2), GUIDE, t2) == "keep"


def test_guess_check_sure_never_skips_rules():
    text = "In 1999 it was calm."
    assert decide.guess_check(prop("1999", "1998"), place("1999", text), GUIDE, text) == "picture"
    assert decide.guess_check(prop("harb0ur", "harbour"), spot(0, 7, kind="layout"), GUIDE, "harb0ur") == "picture"


# ---- blind helpers ----

def test_sentence_with_blank():
    text = "First one. The harb0ur was calm. Last one."
    assert decide.sentence_with_blank(text, place("harb0ur", text), "harb0ur") == "The ___ was calm."


def test_blind_agrees():
    assert decide.blind_decision("harbour", "Harbour.") == "apply"
    assert decide.blind_decision("harbour", "harbor") == "picture"
    assert decide.blind_decision("harbour", None) == "picture"
    assert decide.blind_decision("harbour", "") == "picture"


# ---- Claude calls ----

class Fake:
    def __init__(self, gw, reply):
        self.reply, self.calls = reply, []
        gw._complete = self

    def __call__(self, model, system, user, json_mode=False, images=None):
        self.calls.append((system, user, images))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply if isinstance(self.reply, str) else json.dumps(self.reply)


@pytest.fixture
def gw():
    return UniversalAIGateway()


def test_propose(gw):
    fake = Fake(gw, {"wrong": "harb0ur", "right": "harbour", "proof": "p", "alternatives": ["x"], "sure": True})
    got, usage = gw.propose(spot(), "The ", " was calm.", GUIDE, suspect="harb0ur")
    assert got == {"wrong": "harb0ur", "right": "harbour", "proof": "p", "alternatives": ["x"], "sure": True}
    assert isinstance(usage, dict)
    system, user, images = fake.calls[0]
    assert "## Fix" in system and "harb0ur" in user and "Okonkwo" in user and images is None


def test_propose_unreadable_and_blocked(gw):
    Fake(gw, "not json at all")
    got, _ = gw.propose(spot(), "a", "b", GUIDE, suspect="x")
    assert got["sure"] is False and not got["right"]
    Fake(gw, ContentFilterBlocked("no"))
    got, _ = gw.propose(spot(), "a", "b", GUIDE, suspect="x")
    assert got["sure"] is False and got["blocked"] is True


def test_errors_propagate(gw):
    Fake(gw, ClaudeCodeError("usage limit reached"))
    for call in (lambda: gw.propose(spot(), "a", "b", GUIDE, suspect="x"),
                 lambda: gw.blind_check("The ___ ran.", GUIDE),
                 lambda: gw.from_picture("words", [b"x"], GUIDE)):
        with pytest.raises(ClaudeCodeError):
            call()


def test_blind_check_hides_the_proposal(gw):
    fake = Fake(gw, {"word": "harbour"})
    word, usage, status = gw.blind_check("The ___ was calm.", GUIDE)
    assert word == "harbour" and isinstance(usage, dict) and status == "answered"
    assert "The ___ was calm." in fake.calls[0][1] and "Okonkwo" in fake.calls[0][1]
    Fake(gw, {"word": None})
    assert gw.blind_check("The ___ was calm.", GUIDE)[::2] == (None, "unclear")
    Fake(gw, "garbage")
    assert gw.blind_check("The ___ was calm.", GUIDE)[::2] == (None, "unclear")
    Fake(gw, ContentFilterBlocked("no"))
    assert gw.blind_check("The ___ was calm.", GUIDE)[::2] == (None, "blocked")


def test_from_picture(gw):
    fake = Fake(gw, {"wrong": "harb0ur", "right": "harbour", "sure": True, "unclear": False})
    got, usage = gw.from_picture("The harb0ur was calm.", [b"img"], GUIDE)
    assert got == {"wrong": "harb0ur", "right": "harbour", "sure": True, "unclear": False}
    assert fake.calls[0][2] == [b"img"] and "The harb0ur was calm." in fake.calls[0][1]
    Fake(gw, "garbage")
    assert gw.from_picture("t", [b"i"], GUIDE)[0]["unclear"] is True
    Fake(gw, ContentFilterBlocked("no"))
    got, _ = gw.from_picture("t", [b"i"], GUIDE)
    assert got["unclear"] is True and got["blocked"] is True
    Fake(gw, {"wrong": "a", "right": "b", "sure": False, "unclear": False})
    assert gw.from_picture("t", [b"i"], GUIDE)[0]["sure"] is False


def test_picture_outcome():
    assert decide.picture_outcome({"wrong": "a", "right": "b", "sure": True, "unclear": False}) == "apply"
    assert decide.picture_outcome({"wrong": "a", "right": "b", "sure": False, "unclear": False}) == "unsure"
    assert decide.picture_outcome({"wrong": "a", "right": "b", "sure": True, "unclear": True}) == "unsure"
    assert decide.picture_outcome({"wrong": "", "right": "", "sure": True, "unclear": False}) == "unsure"
