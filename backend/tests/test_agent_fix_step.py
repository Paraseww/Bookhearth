"""The agent's fix step end to end: a small generated PDF, cached text, a find sidecar, a scripted Claude."""
import json
import os
import re
import threading

import pymupdf
import pytest

from app import deps
from app.models import BookMetadata, Chapter
from app.services import guide as guide_service
from app.services.book_agent import ORDER, BookAgent
from app.services.claude_code import ClaudeCodeError
from app.services.finding import chapter as fc
from app.services.fixing import step as fix_step
from tests.test_layout_fix import SPLIT, build, spot_over

SENTENCE = "The {} stood near the old harbour wall"
GOOD = {"shorc": "shore", "ocaen": "ocean", "wlaked": "walked", "harbuor": "harbour", "lampp": "lamp",
        "bootz": "boats", "tidc": "tide", "Maria": "Maria"}


def sure(wrong, right, proof="the guide says so"):
    return {"wrong": wrong, "right": right, "proof": proof, "alternatives": ["other"], "sure": True}


def unsure(wrong, right):
    return {"wrong": wrong, "right": right, "proof": "", "alternatives": [], "sure": False}


class Claude:
    """Stands in for Claude: scripted answers per suspect word; remembers every call."""

    def __init__(self):
        self.propose, self.blind, self.picture = {}, None, {}
        self.calls, self.fail_on = [], None  # fail_on: call number that raises a usage-limit error

    def __call__(self, model, system, user, json_mode=False, images=None):
        kind = re.search(r"Reply type: (\w+)", user).group(1)
        self.calls.append({"kind": kind, "user": user, "images": len(images or [])})
        if self.fail_on == len(self.calls):
            raise ClaudeCodeError("Usage limit reached. Resets at 5pm.")
        if kind == "PROPOSE_BATCH":
            out = []
            for sid, suspect in re.findall(r"\[(\d+)\] .*?SUSPECT: (.*?)\n", user, re.S):
                out.append({"id": sid, **self.propose[suspect]})
            return json.dumps(out)
        if kind == "BLIND":
            return json.dumps({"word": self.blind})
        if kind == "PICTURE_BATCH":
            out = []
            for sid, line in re.findall(r"^\[(\d+)\] (.*)$", user, re.M):
                for bad, reply in self.picture.items():
                    if f">> {bad} <<" in line:
                        out.append({"id": sid, **reply})
            out.append({"id": "999", "wrong": "x", "right": "y", "sure": True})  # an unknown id: ignored
            return json.dumps(out)
        raise AssertionError(kind)


@pytest.fixture
def claude(monkeypatch):
    fake = Claude()
    monkeypatch.setattr(deps.llm_service, "_complete", fake)
    return fake


@pytest.fixture
def make(books_db, tmp_path):
    cache = deps.docling_service.cache_dir

    def build(pages, guide=True):
        """``pages``: per PDF page, a list of bad words; one paragraph (one PDF line) each, 150 pt apart."""
        doc = pymupdf.open()
        paragraphs, spots, pos = [], [], 0
        for words in pages:
            page = doc.new_page()
            for k, bad in enumerate(words):
                bads = bad if isinstance(bad, tuple) else (bad,)
                line = SENTENCE.format(bads[0]) if len(bads) == 1 else f"The {bads[0]} stood near the old {bads[1]} wall"
                page.insert_text((72, 100 + k * 150), line, fontsize=12)
                at = 0
                for b in bads:
                    at = line.index(b, at)
                    spots.append({"start": pos + at, "end": pos + at + len(b), "kind": "word", "detector": "d",
                                  "reason": "odd word"})
                    at += len(b)
                paragraphs.append(line)
                pos += len(line) + 2
        pdf = str(tmp_path / "b.pdf")
        doc.save(pdf)
        text = "\n\n".join(paragraphs)
        chapter = Chapter(id="bk_ch_1", index=1, title="One", start_page=1, end_page=len(pages), word_count=4,
                          estimated_listening_minutes=1.0, preview_text="p")
        meta = BookMetadata(book_id="bk", filename="a.pdf", title="A", total_pages=len(pages), total_chapters=1)
        books_db["bk"] = {"metadata": meta, "chapters": {chapter.id: chapter}, "file_path": pdf, "owner_id": "test-user"}
        with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
            f.write(text)
        if guide:
            with open(guide_service.guide_path(cache, "bk", "bk_ch_1"), "w", encoding="utf-8") as f:
                json.dump({"summary": "A harbour tale.", "names": ["Maria"], "terms": []}, f)
        fc.write_sidecar(fc.spots_path(cache, "bk", "bk_ch_1"), text, [1], {"spots": spots, "pages": []})
        return text, spots

    yield build
    for name in os.listdir(cache):
        if name.startswith("bk_"):
            os.remove(os.path.join(cache, name))


def current():
    return deps.docling_service.get_cached_markdown("bk", "bk_ch_1")


def log():
    return fix_step.read_log(fix_step.log_path(deps.docling_service.cache_dir, "bk", "bk_ch_1"))


def by_word(text, entries):
    return {text[e["start"]:e["end"]]: e for e in entries}


def test_apply_and_keep_in_one_batch(make, claude):
    text, _ = make([["shorc", "Maria"]])
    claude.propose = {"shorc": sure("shorc", "shore"), "Maria": sure("Maria", "Maria", "the guide names her")}
    deps._fix_step("bk", "bk_ch_1")
    assert [c["kind"] for c in claude.calls] == ["PROPOSE_BATCH"]  # one call for both spots
    assert "The shore stood" in current() and "The Maria stood" in current()
    entries = by_word(text, log()["spots"])
    assert (entries["shorc"]["status"], entries["shorc"]["layer"], entries["shorc"]["right"]) == ("fixed", "1", "shore")
    assert (entries["Maria"]["status"], entries["Maria"]["layer"]) == ("kept", "1")
    assert log()["calls"] == 1 and log()["usage_total"]["calls"] == 1
    assert log()["text_hash_before"] == fc.text_hash(text) and log()["version"] == fix_step.FIX_VERSION


def test_blind_agrees_then_applies(make, claude):
    text, _ = make([["ocaen"]])
    claude.propose = {"ocaen": sure("ocaen", "ocean")}
    claude.blind = "ocean"
    deps._fix_step("bk", "bk_ch_1")
    assert [c["kind"] for c in claude.calls] == ["PROPOSE_BATCH", "BLIND"]
    assert "ocaen" not in claude.calls[1]["user"].split("SENTENCE:")[1] and "ocean" not in claude.calls[1]["user"].split("SENTENCE:")[1]
    assert "The ocean stood" in current()
    assert log()["spots"][0]["layer"] == "blind" and log()["spots"][0]["status"] == "fixed"


def test_blind_mismatch_goes_to_picture_then_fixed(make, claude):
    text, _ = make([["wlaked"]])
    claude.propose = {"wlaked": sure("wlaked", "walked")}
    claude.blind = "wandered"
    claude.picture = {"wlaked": {"wrong": "wlaked", "right": "walked", "sure": True, "unclear": False}}
    deps._fix_step("bk", "bk_ch_1")
    assert [c["kind"] for c in claude.calls] == ["PROPOSE_BATCH", "BLIND", "PICTURE_BATCH"]
    assert claude.calls[2]["images"] == 1
    assert "The walked stood" in current()
    assert (log()["spots"][0]["layer"], log()["spots"][0]["status"]) == ("2", "fixed")


def test_picture_unclear_is_unsure_and_text_unchanged(make, claude):
    text, _ = make([["harbuor"]])
    claude.propose = {"harbuor": unsure("harbuor", "harbour")}
    claude.picture = {"harbuor": {"wrong": "", "right": "", "sure": False, "unclear": True}}
    deps._fix_step("bk", "bk_ch_1")
    assert current() == text
    assert (log()["spots"][0]["status"], log()["spots"][0]["layer"]) == ("unsure", "2")


def test_five_spots_on_a_page_send_the_whole_page_once(make, claude):
    words = ["shorc", "ocaen", "wlaked", "lampp", "bootz"]
    text, _ = make([words])
    claude.propose = {w: unsure(w, GOOD[w]) for w in words}
    claude.picture = {w: {"wrong": w, "right": GOOD[w], "sure": True, "unclear": False} for w in words}
    deps._fix_step("bk", "bk_ch_1")
    pictures = [c for c in claude.calls if c["kind"] == "PICTURE_BATCH"]
    assert len(pictures) == 1 and pictures[0]["images"] == 1
    assert all(f"[{i}]" in pictures[0]["user"] for i in range(5))
    assert all(GOOD[w] in current() for w in words)
    assert all(e["status"] == "fixed" for e in log()["spots"])


def test_two_far_apart_spots_send_two_cut_outs_in_one_call(make, claude):
    text, _ = make([["shorc", "ocaen"]])
    claude.propose = {w: unsure(w, GOOD[w]) for w in ("shorc", "ocaen")}
    claude.picture = {w: {"wrong": w, "right": GOOD[w], "sure": True, "unclear": False} for w in ("shorc", "ocaen")}
    deps._fix_step("bk", "bk_ch_1")
    pictures = [c for c in claude.calls if c["kind"] == "PICTURE_BATCH"]
    assert len(pictures) == 1 and pictures[0]["images"] == 2


def test_spots_on_two_pages_make_one_call_per_page(make, claude):
    text, _ = make([["shorc"], ["ocaen"]])
    claude.propose = {w: unsure(w, GOOD[w]) for w in ("shorc", "ocaen")}
    claude.picture = {w: {"wrong": w, "right": GOOD[w], "sure": True, "unclear": False} for w in ("shorc", "ocaen")}
    deps._fix_step("bk", "bk_ch_1")
    assert len([c for c in claude.calls if c["kind"] == "PICTURE_BATCH"]) == 2


def test_usage_error_stops_keeps_applied_fixes_and_logs(make, claude):
    text, _ = make([["shorc", "ocaen"]])
    claude.propose = {"shorc": sure("shorc", "shore"), "ocaen": unsure("ocaen", "ocean")}
    claude.fail_on = 2  # the picture call
    with pytest.raises(ClaudeCodeError, match="Usage limit"):
        deps._fix_step("bk", "bk_ch_1")
    assert len(claude.calls) == 2  # no more calls after the error
    assert "The shore stood" in current() and "ocaen" in current()
    data = log()
    assert data["complete"] is False
    states = {text[e["start"]:e["end"]]: e["status"] for e in data["spots"]}
    assert states == {"shorc": "fixed", "ocaen": "skipped"}


def test_retry_after_a_stop_continues_without_asking_again(make, claude):
    text, _ = make([["shorc", "ocaen"]])
    claude.propose = {"shorc": sure("shorc", "shore"), "ocaen": unsure("ocaen", "ocean")}
    claude.picture = {"ocaen": {"wrong": "ocaen", "right": "ocean", "sure": True, "unclear": False}}
    claude.fail_on = 2
    with pytest.raises(ClaudeCodeError):
        deps._fix_step("bk", "bk_ch_1")
    claude.fail_on, claude.calls = None, []
    deps._fix_step("bk", "bk_ch_1")
    assert "shore" in current() and "ocean" in current()
    assert [c["kind"] for c in claude.calls] == ["PICTURE_BATCH"]  # nobody is asked at layer 1 again
    assert log()["complete"] is True


def test_skips_when_log_is_current(make, claude):
    make([["shorc"]])
    claude.propose = {"shorc": sure("shorc", "shore")}
    deps._fix_step("bk", "bk_ch_1")
    deps._fix_step("bk", "bk_ch_1")
    assert len(claude.calls) == 1


def test_reruns_when_rules_change(make, claude, monkeypatch, tmp_path):
    make([["shorc"]])
    claude.propose = {"shorc": sure("shorc", "shore")}
    deps._fix_step("bk", "bk_ch_1")
    monkeypatch.setattr(deps, "rules_version", lambda: "other")
    monkeypatch.setattr(deps, "find_chapter", lambda t, pdf, pages: {"spots": [], "pages": []})
    # The log is for other rules and the text was fixed since: a fresh list on the fixed text, nothing redone.
    deps._fix_step("bk", "bk_ch_1")
    assert "The shore stood" in current() and len(claude.calls) == 1


def test_undo_restores_the_original(make, claude):
    text, _ = make([["shorc"]])
    claude.propose = {"shorc": sure("shorc", "shore")}
    deps._fix_step("bk", "bk_ch_1")
    assert current() != text
    applied = deps.docling_service._load_fixes("bk", "bk_ch_1")["applied"]
    assert len(applied) == 1 and applied[0]["by"] == "ai"
    deps.docling_service.undo_fix("bk", "bk_ch_1", applied[0]["id"])
    assert current() == text


def test_wrong_not_in_the_spot_is_skipped(make, claude):
    text, _ = make([["shorc"]])
    claude.propose = {"sh": sure("shorc", "shore")}
    # shrink the sidecar's spot so "shorc" is no longer inside it
    path = fc.spots_path(deps.docling_service.cache_dir, "bk", "bk_ch_1")
    data = fc.read_sidecar(path)
    data["spots"][0]["end"] = data["spots"][0]["start"] + 2
    json.dump(data, open(path, "w", encoding="utf-8"))
    deps._fix_step("bk", "bk_ch_1")
    assert current() == text
    assert log()["spots"][0]["status"] == "skipped"


def test_needs_a_guide(make, claude):
    make([["shorc"]], guide=False)
    with pytest.raises(RuntimeError, match="guide"):
        deps._fix_step("bk", "bk_ch_1")
    assert claude.calls == []


def test_no_write_after_stop(make, claude, monkeypatch, tmp_path):
    text, _ = make([["shorc"]])
    started, release = threading.Event(), threading.Event()

    def slow(model, system, user, json_mode=False, images=None):
        started.set()
        assert release.wait(5)
        return json.dumps([{"id": "0", **sure("shorc", "shore")}])

    monkeypatch.setattr(deps.llm_service, "_complete", slow)
    rules = tmp_path / "rules.md"
    rules.write_text("## General\nx\n## Fix\ny\n", encoding="utf-8")
    monkeypatch.setenv("ECHO_RULES_PATH", str(rules))
    agent = BookAgent({"extract": lambda b, c: None, "layout": lambda b, c: None, "guide": lambda b, c: None, "find": lambda b, c: None,
                       "fix": deps._fix_step}, deps.docling_service.cache_dir)
    monkeypatch.setattr(deps, "book_agent", agent)
    agent.focus("bk", ["bk_ch_1"])
    assert started.wait(5)
    agent.stop("bk")
    release.set()
    assert agent.wait_idle("bk", 5)
    assert current() == text and log() is None


def test_two_spots_in_one_paragraph_with_length_changing_fixes(make, claude):
    make([[("lampp", "shorre")]])
    claude.propose = {"lampp": sure("lampp", "lamp"), "shorre": sure("shorre", "shore")}
    deps._fix_step("bk", "bk_ch_1")
    assert current() == "The lamp stood near the old shore wall"
    assert [e["status"] for e in log()["spots"]] == ["fixed", "fixed"]


def test_overlapping_spots_second_is_refused_safely(make, claude):
    text, _ = make([["shorc"]])
    cache = deps.docling_service.cache_dir
    path = fc.spots_path(cache, "bk", "bk_ch_1")
    data = fc.read_sidecar(path)
    first = data["spots"][0]
    data["spots"].append({**first, "end": first["end"] + 6})  # "shorc stood"
    json.dump(data, open(path, "w", encoding="utf-8"))
    claude.propose = {"shorc": sure("shorc", "shore"), "shorc stood": sure("shorc", "shore")}
    deps._fix_step("bk", "bk_ch_1")
    assert current() == "The shore stood near the old harbour wall"
    assert sorted(e["status"] for e in log()["spots"]) == ["fixed", "skipped"]


def test_resume_applies_a_later_spot_after_a_length_changing_fix_in_its_paragraph(make, claude):
    make([[("lampp", "shorre")]])
    claude.propose = {"lampp": sure("lampp", "lamp"), "shorre": unsure("shorre", "shore")}
    claude.picture = {"shorre": {"wrong": "shorre", "right": "shore", "sure": True, "unclear": False}}
    claude.fail_on = 2
    with pytest.raises(ClaudeCodeError):
        deps._fix_step("bk", "bk_ch_1")
    assert current() == "The lamp stood near the old shorre wall"
    claude.fail_on, claude.calls = None, []
    deps._fix_step("bk", "bk_ch_1")
    assert current() == "The lamp stood near the old shore wall"
    assert [c["kind"] for c in claude.calls] == ["PICTURE_BATCH"]  # layer 1 is not asked again
    assert [e["status"] for e in log()["spots"]] == ["fixed", "fixed"]


def test_picture_says_the_text_is_right_is_kept_never_applied(make, claude):
    text, _ = make([["harbuor"]])
    claude.propose = {"harbuor": unsure("harbuor", "harbour")}
    claude.picture = {"harbuor": {"wrong": "harbuor", "right": "harbuor", "sure": True, "unclear": False}}
    deps._fix_step("bk", "bk_ch_1")
    assert current() == text
    assert (log()["spots"][0]["status"], log()["spots"][0]["layer"]) == ("kept", "2")


def test_picture_batch_asks_for_an_answer_per_spot(make, claude):
    assert "Answer every spot" in deps_rules()


def deps_rules():
    from app.agent.rules import rules_for
    return rules_for("fix")


def test_apply_error_still_writes_an_incomplete_log(make, claude, monkeypatch):
    make([["shorc"]])
    claude.propose = {"shorc": sure("shorc", "shore")}

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(deps.docling_service, "apply_correction", boom)
    with pytest.raises(OSError):
        deps._fix_step("bk", "bk_ch_1")
    assert log()["complete"] is False and log()["spots"][0]["status"] == "skipped"


# ---- layout spots: decided from the page, never sent to Claude


@pytest.fixture
def layout_case(make, monkeypatch):
    """A chapter with the given text and spots; ``specs`` is the hand-made page layout (see test_layout_fix.build)."""
    def go(text, spots, specs, layout=None):
        make([["shorc"]])  # the book, PDF and guide
        cache = deps.docling_service.cache_dir
        with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
            f.write(text)
        fc.write_sidecar(fc.spots_path(cache, "bk", "bk_ch_1"), text, [1], {"spots": spots, "pages": []})
        calls = []

        def fake(t, pdf, pages):
            calls.append(1)
            if layout == "boom":
                raise RuntimeError("no tesseract")
            return build(t, specs)

        monkeypatch.setattr(deps, "chapter_layout", fake)
        return calls
    return go


def word_spot(text, word):
    at = text.index(word)
    return {"start": at, "end": at + len(word), "kind": "word", "detector": "d", "reason": "odd word"}


JOIN_TEXT = "The shorc stood near the\n\nold harbour wall today.\n\nAnother block here."
JOIN_SPECS = {0: {"para": 1, "line": 1}, 1: {"para": 1, "line": 2}, 2: {"para": 2, "line": 3}}


def test_layout_spots_never_sent_to_claude(layout_case, claude):
    spot = spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)
    calls = layout_case(JOIN_TEXT, [spot], JOIN_SPECS)
    deps._fix_step("bk", "bk_ch_1")
    assert claude.calls == [] and len(calls) == 1
    assert current().startswith("The shorc stood near the old harbour wall today.")


def test_word_fix_then_join_same_block(layout_case, claude):
    spots = [word_spot(JOIN_TEXT, "shorc"), spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)]
    layout_case(JOIN_TEXT, spots, JOIN_SPECS)
    claude.propose = {"shorc": sure("shorc", "shore")}
    deps._fix_step("bk", "bk_ch_1")
    assert current().startswith("The shore stood near the old harbour wall today.\n\nAnother")
    assert {e["status"] for e in log()["spots"]} == {"fixed"}


def test_overlapping_edits(layout_case, claude):
    text = "One two three four\n\nfive six seven eight\n\nnine ten eleven twelve.\n\nEnd block."
    specs = {0: {"para": 1, "line": 1}, 1: {"para": 1, "line": 2}, 2: {"para": 1, "line": 3}, 3: {"para": 2, "line": 4}}
    a = spot_over(text, 0, 1, SPLIT, start_at_last_word=True)
    b = spot_over(text, 1, 2, SPLIT, start_at_last_word=True)
    layout_case(text, [a, b], specs)
    deps._fix_step("bk", "bk_ch_1")
    assert current() == "One two three four five six seven eight\n\nnine ten eleven twelve.\n\nEnd block."
    first, second = log()["spots"]
    assert first["status"] == "fixed"
    assert (second["status"], second["reason"]) == ("unsure", "overlaps another fix")


def test_layout_log_records(layout_case, claude):
    text = "The cat sat on the\n\nmat today.\n\nTwo more words here.\n\nThe dog ran to the\n\nfield today."
    specs = {0: {"para": 1, "line": 1}, 1: {"para": 1, "line": 2}, 2: {"para": 2, "line": 3},
             3: {"para": 3, "line": 4}, 4: {"para": 4, "line": 5}}
    fixed = spot_over(text, 0, 1, SPLIT, start_at_last_word=True)
    kept = spot_over(text, 3, 4, SPLIT, start_at_last_word=True)
    layout_case(text, [fixed, kept], specs)
    deps._fix_step("bk", "bk_ch_1")
    a, b = log()["spots"]
    assert (a["layer"], a["status"]) == ("layout", "fixed") and a["reason"]
    assert (b["layer"], b["status"]) == ("layout", "kept") and "two paragraphs" in b["reason"]
    assert log()["calls"] == 0 and log()["version"] == 2
    ids = [f["id"] for f in deps.docling_service._load_fixes("bk", "bk_ch_1")["applied"]]
    assert ids == [f"layout-{fixed['start']}-{fixed['end']}"]


def test_region_record_has_parts(layout_case, claude):
    spot = spot_over(JOIN_TEXT, 0, 1, "region: a messy stretch", start_at_last_word=True)
    part = spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)
    spot["parts"] = [{"start": part["start"], "end": part["end"], "reason": SPLIT}]
    layout_case(JOIN_TEXT, [spot], JOIN_SPECS)
    deps._fix_step("bk", "bk_ch_1")
    (rec,) = log()["spots"]
    assert rec["status"] == "fixed" and rec["parts"] == [{"status": "fixed", "reason": rec["parts"][0]["reason"]}]
    assert [f["id"] for f in deps.docling_service._load_fixes("bk", "bk_ch_1")["applied"]] == [f"layout-{part['start']}-{part['end']}"]


def test_no_layout_evidence_all_unsure(layout_case, claude):
    spot = spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)
    calls = layout_case(JOIN_TEXT, [spot, spot_over(JOIN_TEXT, 1, 2, SPLIT)], JOIN_SPECS, layout="boom")
    deps._fix_step("bk", "bk_ch_1")
    assert len(calls) == 1 and current() == JOIN_TEXT
    data = log()
    assert data["complete"] is True
    assert {(e["status"], e["reason"]) for e in data["spots"]} == {("unsure", "the page could not be read (RuntimeError)")}


def test_lost_book_writes_nothing(layout_case, claude, monkeypatch):
    spot = spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)
    layout_case(JOIN_TEXT, [spot], JOIN_SPECS)
    monkeypatch.setattr(deps.book_agent, "write_if_owned", lambda book_id, write: False)
    deps._fix_step("bk", "bk_ch_1")
    assert current() == JOIN_TEXT and log() is None


def test_resume_applies_layout_after_store_failure(layout_case, claude, monkeypatch):
    spots = [word_spot(JOIN_TEXT, "shorc"), spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)]
    layout_case(JOIN_TEXT, spots, JOIN_SPECS)
    claude.propose = {"shorc": sure("shorc", "shore")}
    real = deps.docling_service.apply_correction

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(deps.docling_service, "apply_correction", boom)
    with pytest.raises(OSError):
        deps._fix_step("bk", "bk_ch_1")
    assert current() == JOIN_TEXT and log()["complete"] is False
    assert log()["spots"][1]["status"] == "skipped" and log()["spots"][1]["retry"] is True
    monkeypatch.setattr(deps.docling_service, "apply_correction", real)
    deps._fix_step("bk", "bk_ch_1")
    assert current().startswith("The shore stood near the old harbour wall today.\n\nAnother")
    assert log()["complete"] is True and {e["status"] for e in log()["spots"]} == {"fixed"}


def test_layout_apply_error_still_logs(layout_case, claude, monkeypatch):
    spots = [word_spot(JOIN_TEXT, "shorc"), spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)]
    layout_case(JOIN_TEXT, spots, JOIN_SPECS)
    claude.propose = {"shorc": sure("shorc", "shore")}

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(deps.docling_service, "apply_edit", boom)
    with pytest.raises(OSError):
        deps._fix_step("bk", "bk_ch_1")
    data = log()
    assert data["complete"] is False
    assert [e["status"] for e in data["spots"]] == ["fixed", "skipped"] and data["spots"][1]["retry"] is True
    assert "The shore stood" in current()


def test_apply_edit_false_is_skipped(layout_case, claude, monkeypatch):
    layout_case(JOIN_TEXT, [spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)], JOIN_SPECS)
    monkeypatch.setattr(deps.docling_service, "apply_edit", lambda *a, **k: False)
    deps._fix_step("bk", "bk_ch_1")
    (rec,) = log()["spots"]
    assert (rec["status"], rec["reason"]) == ("skipped", "the text changed here") and not rec.get("retry")


def test_region_with_a_fixed_and_an_unsure_part(layout_case, claude):
    region = spot_over(JOIN_TEXT, 0, 2, "region: a messy stretch")
    good = spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)
    bad = spot_over(JOIN_TEXT, 1, 2, "unknown_kind: x")
    region["parts"] = [{"start": s["start"], "end": s["end"], "reason": s["reason"]} for s in (good, bad)]
    layout_case(JOIN_TEXT, [region], JOIN_SPECS)
    deps._fix_step("bk", "bk_ch_1")
    (rec,) = log()["spots"]
    assert rec["status"] == "fixed" and [p["status"] for p in rec["parts"]] == ["fixed", "unsure"]
    assert current().startswith("The shorc stood near the old harbour wall today.\n\nAnother")


REORDER_TEXT = "cc words here\n\nbb shorc here\n\naa words here"
REORDER_SPECS = {0: {"y": 300.0}, 1: {"y": 200.0}, 2: {"y": 100.0}}


def _reorder_spots():
    page = {**spot_over(REORDER_TEXT, 0, 2, "page: x"), "page": 1}
    return [page, word_spot(REORDER_TEXT, "shorc")]


def test_parts_skipped_inside_reordered_page(layout_case, claude):
    layout_case(REORDER_TEXT, _reorder_spots(), REORDER_SPECS)
    deps._fix_step("bk", "bk_ch_1")
    assert current() == "aa words here\n\nbb shorc here\n\ncc words here"
    page, word = log()["spots"]
    assert page["status"] == "fixed"
    assert (word["status"], word["reason"]) == ("skipped", "inside a reordered page") and not word.get("retry")
    assert claude.calls == []


def test_parts_not_skipped_when_reorder_fails(layout_case, claude, monkeypatch):
    layout_case(REORDER_TEXT, _reorder_spots(), REORDER_SPECS)
    monkeypatch.setattr(deps.docling_service, "apply_edit", lambda *a, **k: False)
    deps._fix_step("bk", "bk_ch_1")
    page, word = log()["spots"]
    assert page["status"] == "skipped"
    assert word["status"] == "skipped" and word["retry"] is True and "not reordered" in word["reason"]


@pytest.mark.xfail(reason="undo replays fixes by their stored 'before'; the join's before holds the word-fixed text, so it no longer matches and is dropped", strict=True)
def test_undo_word_fix_keeps_layout_fix(layout_case, claude):
    spots = [word_spot(JOIN_TEXT, "shorc"), spot_over(JOIN_TEXT, 0, 1, SPLIT, start_at_last_word=True)]
    layout_case(JOIN_TEXT, spots, JOIN_SPECS)
    claude.propose = {"shorc": sure("shorc", "shore")}
    deps._fix_step("bk", "bk_ch_1")
    applied = deps.docling_service._load_fixes("bk", "bk_ch_1")["applied"]
    word_id = next(f["id"] for f in applied if f["code"] != "layout_fix")
    text = deps.docling_service.undo_fix("bk", "bk_ch_1", word_id)
    assert text.startswith("The shorc stood near the old harbour wall today.\n\nAnother")


# ---------------------------------------------------------------- the free layout step


def _find(monkeypatch, spots, calls):
    def fake(text, pdf, pages):
        calls.append(text)
        return {"spots": spots, "pages": []}
    monkeypatch.setattr(deps, "find_chapter", fake)


def _log():
    path = fix_step.layout_log_path(deps.docling_service.cache_dir, "bk", "bk_ch_1")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def test_layout_runs_before_any_claude_step():
    assert ORDER.index("layout") == ORDER.index("extract") + 1
    assert ORDER.index("layout") < ORDER.index("guide") < ORDER.index("find") < ORDER.index("fix")


def test_layout_step_joins_without_claude(layout_case, claude, monkeypatch):
    layout_case(JOIN_TEXT, [], JOIN_SPECS)
    finds = []
    _find(monkeypatch, [spot_over(JOIN_TEXT, 0, 1, SPLIT)], finds)
    deps._layout_step("bk", "bk_ch_1")
    text = deps.docling_service.get_cached_markdown("bk", "bk_ch_1")
    assert text.startswith("The shorc stood near the old harbour wall today.\n\nAnother block here.")
    assert claude.calls == []
    log = _log()
    assert [r["status"] for r in log["spots"]] == ["fixed"] and log["error"] is None


def test_layout_step_runs_once_per_extraction(layout_case, claude, monkeypatch):
    layout_case(JOIN_TEXT, [], JOIN_SPECS)
    finds = []
    _find(monkeypatch, [spot_over(JOIN_TEXT, 0, 1, SPLIT)], finds)
    deps._layout_step("bk", "bk_ch_1")
    deps._layout_step("bk", "bk_ch_1")  # same extraction: nothing to do, even after an Undo
    assert len(finds) == 1


def test_layout_step_failure_never_stops_the_chain(layout_case, claude, monkeypatch):
    layout_case(JOIN_TEXT, [], JOIN_SPECS)

    def boom(text, pdf, pages):
        raise RuntimeError("no tesseract")
    monkeypatch.setattr(deps, "find_chapter", boom)
    deps._layout_step("bk", "bk_ch_1")  # does not raise
    assert "no tesseract" in _log()["error"]
    assert deps.docling_service.get_cached_markdown("bk", "bk_ch_1") == JOIN_TEXT
    finds = []
    _find(monkeypatch, [spot_over(JOIN_TEXT, 0, 1, SPLIT)], finds)
    deps._layout_step("bk", "bk_ch_1")  # a failed run is tried again
    assert len(finds) == 1 and _log()["error"] is None


def test_layout_step_ignores_word_spots(layout_case, claude, monkeypatch):
    layout_case(JOIN_TEXT, [], JOIN_SPECS)
    at = JOIN_TEXT.index("shorc")
    word = {"start": at, "end": at + 5, "kind": "word", "detector": "d", "reason": "odd word"}
    _find(monkeypatch, [word], [])
    deps._layout_step("bk", "bk_ch_1")
    assert _log()["spots"] == [] and claude.calls == []


def test_fix_finds_again_when_the_text_changed_since_find(make, claude, monkeypatch):
    # A chapter found before the layout step existed: the layout step then changed the text, so the
    # find sidecar is stale. The fix step makes a fresh list on the current text instead of failing.
    text, _ = make([["shorc"]])
    changed = text + "\n\nA paragraph the layout step joined."
    with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
        f.write(changed)
    at = changed.index("shorc")

    def fresh(t, pdf, pages):
        assert t == changed
        return {"spots": [{"start": at, "end": at + 5, "kind": "word", "detector": "d", "reason": "odd word"}],
                "pages": []}
    monkeypatch.setattr(deps, "find_chapter", fresh)
    claude.propose = {"shorc": sure("shorc", "shore")}
    deps._fix_step("bk", "bk_ch_1")
    assert "The shore stood" in current()
    assert fc.read_sidecar(fc.spots_path(deps.docling_service.cache_dir, "bk", "bk_ch_1"))["text_hash"] == fc.text_hash(changed)


def test_layout_step_applies_the_free_fixes_by_itself(layout_case, claude, monkeypatch):
    # A missing space after a full stop and a sentence split in two (next part starts lowercase):
    # fixed with no click and no Claude, and Undo still works.
    text = "They came together.Though tired, they\n\ncarried on walking home.\n\nThe end."
    layout_case(text, [], {})
    _find(monkeypatch, [], [])
    deps._layout_step("bk", "bk_ch_1")
    fixed = deps.docling_service.get_cached_markdown("bk", "bk_ch_1")
    assert fixed == "They came together. Though tired, they carried on walking home.\n\nThe end."
    assert claude.calls == [] and _log()["free_fixes"] == 2
    applied = deps.docling_service._load_fixes("bk", "bk_ch_1")["applied"]
    assert {f["by"] for f in applied} == {"free"}
    deps._layout_step("bk", "bk_ch_1")  # once per extraction
    assert deps.docling_service.get_cached_markdown("bk", "bk_ch_1") == fixed


def test_unreadable_character_goes_straight_to_the_picture(make, claude):
    # A U+FFFD has no letter the text could hint at (a math subscript): never guessed from words around it.
    text, _ = make([["lam�p"]])
    claude.picture = {"lam�p": {"wrong": "lam�p", "right": "lamp", "sure": True, "unclear": False}}
    deps._fix_step("bk", "bk_ch_1")
    assert [c["kind"] for c in claude.calls] == ["PICTURE_BATCH"]
    assert "The lamp stood" in current()
    assert (log()["spots"][0]["layer"], log()["spots"][0]["status"]) == ("2", "fixed")


def test_unreadable_answer_reaching_past_the_spot_is_applied(make, claude):
    # Claude quotes a little more than the marked spot ("The lam�p" for "lam�p"): still one place.
    text, _ = make([["lam�p"]])
    claude.picture = {"lam�p": {"wrong": "The lam�p", "right": "The lamp", "sure": True, "unclear": False}}
    deps._fix_step("bk", "bk_ch_1")
    assert "The lamp stood" in current()
    assert log()["spots"][0]["status"] == "fixed"


def test_unsure_unreadable_spot_is_asked_once_more(make, claude):
    text, _ = make([["lam�p"]])
    answers = iter([{"wrong": "", "right": "", "sure": False, "unclear": True},
                    {"wrong": "lam�p", "right": "lamp", "sure": True, "unclear": False}])

    class Next(dict):
        def items(self):
            return [("lam�p", next(answers))]
    claude.picture = Next()
    deps._fix_step("bk", "bk_ch_1")
    assert [c["kind"] for c in claude.calls] == ["PICTURE_BATCH", "PICTURE_BATCH"]
    assert "The lamp stood" in current()


def test_picture_answer_quoting_the_spot_markers_is_applied(make, claude):
    # Claude sometimes copies the ">> ... <<" that marks the spot into its "wrong" text.
    text, _ = make([["lam�p"]])
    claude.picture = {"lam�p": {"wrong": ">> lam�p <<", "right": "lamp", "sure": True, "unclear": False}}
    deps._fix_step("bk", "bk_ch_1")
    assert "The lamp stood" in current()
