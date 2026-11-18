"""AI fixes: only broken paragraphs reach the AI, results are checked, can be prepared ahead."""
import re

import pytest

from app import deps
from app.models import BookMetadata, Chapter
from app.services.llm_service import UniversalAIGateway
from app.services.quality_check import find_issues

BOOK_ID = "aifix_book"
CH = f"{BOOK_ID}_ch_1"
BLOCKS = [f"Paragraph number {n} is perfectly fine and ends well." for n in range(10)]
BLOCKS[4] = "The cafÃ© on the corner was closed that day."
TEXT = "\n\n".join(BLOCKS)
FIXED_4 = "The café on the corner was closed that day."


class FakeAI:
    """Answers every block with ``answer(block)``; records the prompts it saw."""

    def __init__(self, answer=lambda block: block.replace("cafÃ©", "café")):
        self.prompts = []
        self.answer = answer

    def __call__(self, model, system_prompt, user_prompt, json_mode=False):
        self.prompts.append(user_prompt)
        out = []
        for n, block in re.findall(r"<<<B(\d+)>>>\n(.*?)\n<<<END B\1>>>", user_prompt, re.S):
            out.append(f"<<<B{n}>>>\n{self.answer(block)}")
        return "\n".join(out)


@pytest.fixture
def ai(monkeypatch):
    fake = FakeAI()
    monkeypatch.setattr(deps.llm_service, "_complete", fake)
    monkeypatch.setattr(deps.llm_service, "is_configured", lambda: True)
    return fake


@pytest.fixture
def no_ai(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("AI must not be called")

    monkeypatch.setattr(deps.llm_service, "_complete", boom)
    monkeypatch.setattr(deps.llm_service, "is_configured", lambda: False)


@pytest.fixture
def book(books_db):
    chapter = Chapter(id=CH, index=1, title="Chapter One", start_page=1, end_page=1, word_count=100,
                      estimated_listening_minutes=0.5, preview_text="x", text="x")
    books_db[BOOK_ID] = {
        "metadata": BookMetadata(book_id=BOOK_ID, filename="f.pdf", title="F", total_pages=1, total_chapters=1),
        "chapters": {CH: chapter}, "file_path": None, "cast_cache": {},
    }
    with open(deps.docling_service._cache_path(BOOK_ID, CH), "w", encoding="utf-8") as f:
        f.write(TEXT)
    yield books_db[BOOK_ID]
    deps.docling_service.purge_book(BOOK_ID)


def _garbled_id():
    return next(i["id"] for i in find_issues(TEXT) if i["code"] == "garbled")


# ---------------------------------------------------------------------------
# Gateway
# ---------------------------------------------------------------------------
def _gateway(monkeypatch, fake, configured=True):
    gw = UniversalAIGateway.__new__(UniversalAIGateway)
    monkeypatch.setattr(gw, "_complete", fake, raising=False)
    monkeypatch.setattr(gw, "is_configured", lambda: configured, raising=False)
    monkeypatch.setattr(gw, "resolve_model_for_task", lambda *a, **k: "m", raising=False)
    monkeypatch.setattr(gw, "_not_configured_error", lambda: "not connected", raising=False)
    return gw


def test_repair_not_configured_makes_no_call(monkeypatch):
    fake = FakeAI()
    gw = _gateway(monkeypatch, fake, configured=False)
    result = gw.repair_blocks(["The cafÃ©."], [("", "")], "T", [["garbled"]])
    assert result == {"blocks": ["The cafÃ©."], "changed": 0, "error": "not connected"}
    assert fake.prompts == []


def test_repair_fixes_and_shows_context_read_only(monkeypatch):
    fake = FakeAI()
    gw = _gateway(monkeypatch, fake)
    result = gw.repair_blocks([BLOCKS[4]], [(BLOCKS[3], BLOCKS[5])], "Chapter One", [["garbled"]])
    assert result["blocks"] == [FIXED_4] and result["changed"] == 1 and result["error"] is None
    prompt = fake.prompts[0]
    assert BLOCKS[3] in prompt and BLOCKS[5] in prompt and "do not return" in prompt
    assert "Broken characters" in prompt


def test_repair_rejects_drifting_block(monkeypatch):
    gw = _gateway(monkeypatch, FakeAI(answer=lambda block: "short"))
    result = gw.repair_blocks([BLOCKS[4]], [("", "")], "T", [["garbled"]])
    assert result["blocks"] == [BLOCKS[4]] and result["changed"] == 0 and result["error"]


def test_repair_rejects_bad_markers(monkeypatch):
    gw = _gateway(monkeypatch, lambda *a, **k: "<<<B1>>>\nfine\n<<<B7>>>\nextra")
    result = gw.repair_blocks([BLOCKS[4]], [("", "")], "T", [["garbled"]])
    assert result["blocks"] == [BLOCKS[4]] and result["changed"] == 0 and result["error"]


def test_repair_error_keeps_originals(monkeypatch):
    def fail(*a, **k):
        raise RuntimeError("network down")

    gw = _gateway(monkeypatch, fail)
    result = gw.repair_blocks([BLOCKS[4]], [("", "")], "T", [["garbled"]])
    assert result["blocks"] == [BLOCKS[4]] and "network down" in result["error"]


def test_repair_batches_of_40(monkeypatch):
    fake = FakeAI()
    gw = _gateway(monkeypatch, fake)
    blocks = [f"The cafÃ© number {n} was open." for n in range(85)]
    result = gw.repair_blocks(blocks, [("", "")] * 85, "T", [["garbled"]] * 85)
    assert len(fake.prompts) == 3
    assert result["changed"] == 85 and result["blocks"][84] == "The café number 84 was open."


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
def test_fix_with_ai_sends_only_the_broken_paragraph_and_neighbours(client, book, ai):
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes", json={"issue_ids": [_garbled_id()], "use_ai": True})
    assert r.status_code == 200
    body = r.json()
    assert FIXED_4 in body["enhanced_layout_text"]
    assert [(f["code"], f["by"]) for f in body["fixes"]] == [("garbled", "ai")]
    prompt = ai.prompts[0]
    assert all(BLOCKS[n] not in prompt for n in (0, 1, 2, 6, 7, 8, 9))
    assert BLOCKS[3] in prompt and BLOCKS[5] in prompt
    # Every other paragraph is byte-identical.
    blocks = body["enhanced_layout_text"].split("\n\n")
    assert [b for n, b in enumerate(blocks) if n != 4] == [b for n, b in enumerate(BLOCKS) if n != 4]


def test_fix_with_ai_needs_ai(client, book, no_ai):
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes", json={"issue_ids": [_garbled_id()], "use_ai": True})
    assert r.status_code == 409
    assert r.json()["detail"] == "Connect AI to fix this."


def test_ai_failure_keeps_the_text(client, book, monkeypatch):
    monkeypatch.setattr(deps.llm_service, "is_configured", lambda: True)
    monkeypatch.setattr(deps.llm_service, "_complete", lambda *a, **k: "nonsense")
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes", json={"issue_ids": [_garbled_id()], "use_ai": True})
    assert r.status_code == 200
    body = r.json()
    assert body["enhanced_layout_text"] == TEXT and body["fixes"] == []
    assert body["fix_error"]


def test_prepare_then_apply_without_another_call(client, book, ai):
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes/prepare")
    assert r.status_code == 200
    assert r.json()["enhanced_layout_text"] == TEXT  # prepared, not applied
    assert [i["prepared"] for i in r.json()["issues"]] == [True]
    calls = len(ai.prompts)

    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes", json={"issue_ids": [_garbled_id()], "use_ai": True})
    assert FIXED_4 in r.json()["enhanced_layout_text"]
    assert len(ai.prompts) == calls

    # Nothing left to prepare: no new call.
    client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes/prepare")
    assert len(ai.prompts) == calls


def test_prepare_without_ai_is_409(client, book, no_ai):
    assert client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes/prepare").status_code == 409


def test_fix_all_with_ai_fixes_everything(client, book, ai):
    with open(deps.docling_service._cache_path(BOOK_ID, CH), "w", encoding="utf-8") as f:
        f.write(TEXT + "\n\nThey were together.Though apart.")
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes", json={"all": True, "use_ai": True})
    assert sorted((f["code"], f["by"]) for f in r.json()["fixes"]) == [("garbled", "ai"), ("missing_space", "free")]
    assert r.json()["issues"] == []


def test_ai_that_leaves_the_spot_unchanged_says_so(client, book, ai):
    ai.answer = lambda block: block  # AI could not work out what belongs there
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes", json={"issue_ids": [_garbled_id()], "use_ai": True})
    assert r.status_code == 200
    assert r.json()["fix_error"] == "AI couldn't work out what belongs there, so it is still marked."
    assert [i["code"] for i in r.json()["issues"]] == ["garbled"]
