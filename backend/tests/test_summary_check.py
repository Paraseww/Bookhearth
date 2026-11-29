"""The summary check: Claude reads the chapter text against the guide (fake Claude, no network)."""
import json
import os

import pytest

from app import config, deps
from app.models import BookMetadata, Chapter
from app.services import guide as guide_service
from app.services.claude_code import ContentFilterBlocked
from app.services.finding import summary_check as sc

GUIDE = {"version": 1, "rules_version": "", "page_range": [1, 2], "source": "text", "summary": "About tides.",
         "names": ["Ann"], "terms": [], "previous": None, "usage": {}}


def para(tag, n=40):
    return " ".join(f"{tag}{i}" for i in range(n))


TEXT = "\n\n".join([para("alpha"), para("beta"), para("gamma")]) + "\n"
FREE = {"spots": [], "pages": []}


@pytest.fixture
def book(books_db, tmp_path, monkeypatch):
    pdf = tmp_path / "b.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    chapter = Chapter(id="bk_ch_1", index=1, title="One", start_page=1, end_page=2, word_count=4,
                      estimated_listening_minutes=1.0, preview_text="p")
    meta = BookMetadata(book_id="bk", filename="a.pdf", title="A", total_pages=2, total_chapters=1)
    books_db["bk"] = {"metadata": meta, "chapters": {chapter.id: chapter}, "file_path": str(pdf), "owner_id": "test-user"}
    cache = deps.docling_service.cache_dir
    with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
        f.write(TEXT)
    with open(os.path.join(cache, "bk_bk_ch_1.guide.json"), "w", encoding="utf-8") as f:
        json.dump(GUIDE, f)
    monkeypatch.setattr(config, "SUMMARY_FINDER", True)  # these tests cover the finder when it is on
    monkeypatch.setattr(sc, "PIECE_WORDS", 40)  # one block per piece
    state = {"free": FREE, "replies": {}, "seen": []}

    def fake_find(text, pdf_path, pages):
        return state["free"]

    def fake_complete(model, system, user, json_mode=False, images=None):
        state["seen"].append((system, user))
        for tag, reply in state["replies"].items():
            if f"PIECE:\n{tag}0 " in user:
                if isinstance(reply, Exception):
                    raise reply
                return reply if isinstance(reply, str) else json.dumps(reply)
        return "[]"

    monkeypatch.setattr(deps, "find_chapter", fake_find)
    monkeypatch.setattr(deps.llm_service, "_complete", fake_complete)
    yield state, os.path.join(cache, "bk_bk_ch_1.spots.json")
    for name in os.listdir(cache):
        if name.startswith("bk_"):
            os.remove(os.path.join(cache, name))


def read(path):
    return json.load(open(path, encoding="utf-8"))


def test_check_quote_must_exist(book):
    state, path = book
    state["replies"]["beta"] = [
        {"quote": "beta3 beta4", "reason": "odd", "kind": "word"},
        {"quote": "never written here", "reason": "made up", "kind": "word"},
        {"quote": " ".join(f"beta{i}" for i in range(14)), "reason": "too long", "kind": "word"},
    ]
    deps._find_step("bk", "bk_ch_1")
    data = read(path)
    assert [(s["detector"], TEXT[s["start"]:s["end"]]) for s in data["spots"]] == [("summary_check", "beta3 beta4")]
    assert "## Find" in state["seen"][0][0] and "About tides." in state["seen"][0][1]
    assert data["check"]["pieces"] == 3


def test_check_skips_jumbled_pages(book):
    state, path = book
    start = TEXT.index("beta0")
    end = TEXT.index("gamma0") - 2
    state["free"] = {"spots": [{"start": start, "end": end, "kind": "layout", "detector": "jumbled_page",
                                "reason": "page: x", "page": 1, "parts": []}], "pages": []}
    state["replies"]["beta"] = [{"quote": "beta3 beta4", "reason": "odd", "kind": "word"}]
    deps._find_step("bk", "bk_ch_1")
    assert all("PIECE:\nbeta0" not in u for _, u in state["seen"])
    assert [s["detector"] for s in read(path)["spots"]] == ["jumbled_page"]


def test_check_merges_with_free_spots(book):
    state, path = book
    a = TEXT.index("alpha5")
    state["free"] = {"spots": [{"start": a, "end": a + 6, "kind": "word", "detector": "text_rules", "reason": "r"}],
                     "pages": []}
    state["replies"]["alpha"] = [{"quote": "alpha5 alpha6", "reason": "odd", "kind": "word"}]
    state["replies"]["gamma"] = [{"quote": "gamma9", "reason": "odd", "kind": "layout"}]
    deps._find_step("bk", "bk_ch_1")
    spots = read(path)["spots"]
    assert [(s["detector"], s["kind"]) for s in spots] == [("text_rules+summary_check", "word"),
                                                          ("summary_check", "layout")]
    assert spots[0]["start"] == a and TEXT[spots[0]["start"]:spots[0]["end"]] == "alpha5 alpha6"


def test_filter_block_skips_piece(book):
    state, path = book
    state["replies"]["alpha"] = ContentFilterBlocked("blocked")
    state["replies"]["beta"] = [{"quote": "beta3", "reason": "odd", "kind": "word"}]
    deps._find_step("bk", "bk_ch_1")
    data = read(path)
    assert [TEXT[s["start"]:s["end"]] for s in data["spots"]] == ["beta3"]
    assert len(data["check"]["skipped"]) == 1 and "piece 1" in data["check"]["skipped"][0]


def test_claude_error_fails_step_and_unreadable_reply_is_skipped(book):
    state, path = book
    state["replies"]["alpha"] = RuntimeError("Your Claude plan's usage limit was reached.")
    with pytest.raises(RuntimeError, match="usage limit"):
        deps._find_step("bk", "bk_ch_1")
    assert not os.path.exists(path)
    state["replies"]["alpha"] = "not json at all"
    deps._find_step("bk", "bk_ch_1")
    assert "could not be read" in read(path)["check"]["skipped"][0]


def test_usage_recorded(book, monkeypatch):
    state, path = book
    real = deps.llm_service._complete
    monkeypatch.setattr(deps.llm_service, "active_provider_id", "claude_code")

    def with_usage(*a, **k):
        deps.llm_service.claude_code._local.usage = {"input_tokens": 100, "output_tokens": 7, "total_cost_usd": 0.5}
        return real(*a, **k)

    monkeypatch.setattr(deps.llm_service, "_complete", with_usage)
    deps._find_step("bk", "bk_ch_1")
    usage = read(path)["check"]["usage"]
    assert usage["calls"] == 3 and usage["input_tokens"] == 300 and usage["output_tokens"] == 21
    assert usage["total_cost_usd"] == pytest.approx(1.5)


def test_find_reruns_when_guide_changes(book):
    state, path = book
    deps._find_step("bk", "bk_ch_1")
    n = len(state["seen"])
    deps._find_step("bk", "bk_ch_1")
    assert len(state["seen"]) == n
    changed = dict(GUIDE, summary="About ships.")
    with open(guide_service.guide_path(deps.docling_service.cache_dir, "bk", "bk_ch_1"), "w", encoding="utf-8") as f:
        json.dump(changed, f)
    deps._find_step("bk", "bk_ch_1")
    assert len(state["seen"]) == 2 * n


def test_error_stops_remaining_pieces(book, monkeypatch):
    import threading

    state, path = book
    text = "\n\n".join(para(f"p{i}") for i in range(6)) + "\n"
    with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
        f.write(text)
    failed, calls = threading.Event(), []

    def fake(model, system, user, json_mode=False, images=None):
        n = int(user.split("PIECE:\np")[1].split("0 ")[0])
        calls.append(n)
        if n == 1:
            failed.set()
            raise RuntimeError("Your Claude plan's usage limit was reached.")
        assert failed.wait(5)
        return "[]"

    monkeypatch.setattr(deps.llm_service, "_complete", fake)
    with pytest.raises(RuntimeError, match="usage limit"):
        deps._find_step("bk", "bk_ch_1")
    assert len(calls) <= 3


def test_repeated_quote_prefers_uncovered_occurrence(book):
    state, path = book
    text = "one0 two0 three. Then one0 two0 again.\n"
    with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
        f.write(text)
    state["free"] = {"spots": [{"start": 0, "end": 9, "kind": "word", "detector": "text_rules", "reason": "r"}],
                     "pages": []}
    state["replies"]["one"] = [{"quote": "one0 two0", "reason": "odd", "kind": "word"}]
    deps._find_step("bk", "bk_ch_1")
    spots = read(path)["spots"]
    assert [(s["start"], s["detector"]) for s in spots] == [(0, "text_rules"), (22, "summary_check")]


def test_find_step_skips_summary_check_by_default(book, monkeypatch):
    state, path = book
    monkeypatch.setattr(config, "SUMMARY_FINDER", False)
    a = TEXT.index("alpha5")
    free = {"spots": [{"start": a, "end": a + 6, "kind": "word", "detector": "text_rules", "reason": "r"}],
            "pages": []}
    state["free"] = free
    state["replies"]["beta"] = [{"quote": "beta3 beta4", "reason": "odd", "kind": "word"}]
    deps._find_step("bk", "bk_ch_1")
    data = read(path)
    assert state["seen"] == []
    assert [s["detector"] for s in data["spots"]] == ["text_rules"]
    assert data["check"] is None


def test_find_step_runs_summary_check_when_enabled(book):
    state, path = book
    state["replies"]["beta"] = [{"quote": "beta3 beta4", "reason": "odd", "kind": "word"}]
    deps._find_step("bk", "bk_ch_1")
    data = read(path)
    assert len(state["seen"]) == 3
    assert [s["detector"] for s in data["spots"]] == ["summary_check"]
    assert data["check"]["pieces"] == 3


def test_find_reruns_when_setting_changes(book, monkeypatch):
    state, path = book
    deps._find_step("bk", "bk_ch_1")
    monkeypatch.setattr(config, "SUMMARY_FINDER", False)
    n = len(state["seen"])
    deps._find_step("bk", "bk_ch_1")
    assert len(state["seen"]) == n and read(path)["check"] is None
