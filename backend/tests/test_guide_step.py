"""The agent's guide step: pictures for scanned pages, the PDF's stored text for the rest, parts, sidecar."""
import json
import os

import pymupdf
import pytest
from finding_scans import make_scan

from app import deps
from app.models import BookMetadata, Chapter
from app.services import guide as guide_service

CACHED = "CACHED-MARKDOWN-MUST-NOT-BE-SENT"
REPLY = {"summary": "A short summary.", "names": ["Ann"], "terms": ["tide"]}


def computer_pdf(path, pages=3):
    doc = pymupdf.open()
    for n in range(1, pages + 1):
        doc.new_page().insert_text((72, 100), f"RAWPDFTEXT page {n}")
    doc.save(str(path))
    return str(path)


@pytest.fixture
def make_book(books_db, tmp_path, monkeypatch):
    cache = deps.docling_service.cache_dir
    made = []

    def make(pdf, pages, previous_guide=None):
        chapters = {}
        if previous_guide:
            chapters["bk_ch_0"] = Chapter(id="bk_ch_0", index=0, title="Zero", start_page=1, end_page=1, word_count=1,
                                          estimated_listening_minutes=1.0, preview_text="p")
            with open(os.path.join(cache, "bk_bk_ch_0.guide.json"), "w", encoding="utf-8") as f:
                json.dump({"summary": previous_guide}, f)
        chapters["bk_ch_1"] = Chapter(id="bk_ch_1", index=1, title="One", start_page=1, end_page=pages, word_count=4,
                                      estimated_listening_minutes=1.0, preview_text="p")
        meta = BookMetadata(book_id="bk", filename="a.pdf", title="A", total_pages=pages, total_chapters=1)
        books_db["bk"] = {"metadata": meta, "chapters": chapters, "file_path": pdf, "owner_id": "test-user"}
        with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
            f.write(CACHED)
        made.append(1)
        return os.path.join(cache, "bk_bk_ch_1.guide.json")

    calls = []

    def fake(model, system, user, json_mode=False, images=None):
        calls.append({"system": system, "user": user, "images": images})
        return json.dumps(REPLY)

    monkeypatch.setattr(deps.llm_service, "_complete", fake)
    yield make, calls
    for name in os.listdir(cache):
        if name.startswith("bk_"):
            os.remove(os.path.join(cache, name))


def test_guide_uses_pictures_for_scanned_pages(make_book, tmp_path):
    make, calls = make_book
    path = make_scan(tmp_path / "s.pdf", [["one two three"], ["four five six"]])
    sidecar = make(path, 2)
    deps._guide_step("bk", "bk_ch_1")
    assert len(calls) == 1 and len(calls[0]["images"]) == 2
    assert all(img[:2] == b"\xff\xd8" for img in calls[0]["images"])  # JPEG
    from PIL import Image
    import io
    assert Image.open(io.BytesIO(calls[0]["images"][0])).width <= 800
    assert "## Guide" in calls[0]["system"]
    data = json.load(open(sidecar, encoding="utf-8"))
    assert data["source"] == "pictures" and data["summary"] == "A short summary."
    assert data["names"] == ["Ann"] and data["terms"] == ["tide"] and data["previous"] is None


def test_guide_uses_stored_text_for_computer_pages(make_book, tmp_path):
    make, calls = make_book
    sidecar = make(computer_pdf(tmp_path / "c.pdf"), 3, previous_guide="Before. It went on.")
    deps._guide_step("bk", "bk_ch_1")
    assert len(calls) == 1 and not calls[0]["images"]
    assert "RAWPDFTEXT page 2" in calls[0]["user"]
    assert CACHED not in calls[0]["user"] and CACHED not in calls[0]["system"]
    data = json.load(open(sidecar, encoding="utf-8"))
    assert data["source"] == "text" and data["previous"] == "Before"


def test_guide_long_chapter_in_parts(make_book, tmp_path):
    make, calls = make_book
    path = make_scan(tmp_path / "s.pdf", [[f"word{n}"] for n in range(25)])
    sidecar = make(path, 25)
    deps._guide_step("bk", "bk_ch_1")
    assert [len(c["images"] or []) for c in calls] == [20, 5, 0]  # two parts, one short text join
    assert "Part 2" in calls[2]["user"]
    assert json.load(open(sidecar, encoding="utf-8"))["summary"] == "A short summary."


def test_guide_sidecar_current_and_rerun_on_rules_change(make_book, tmp_path, monkeypatch):
    make, calls = make_book
    make(computer_pdf(tmp_path / "c.pdf", 1), 1)
    rules = tmp_path / "rules.md"
    rules.write_text("## General\nx\n\n## Guide\ny\n", encoding="utf-8")
    monkeypatch.setenv("ECHO_RULES_PATH", str(rules))
    deps._guide_step("bk", "bk_ch_1")
    deps._guide_step("bk", "bk_ch_1")
    assert len(calls) == 1
    rules.write_text("## General\nx\n\n## Guide\nchanged\n", encoding="utf-8")
    os.utime(rules, (1, os.stat(rules).st_mtime + 5))
    deps._guide_step("bk", "bk_ch_1")
    assert len(calls) == 2


def test_guide_one_line():
    assert guide_service.one_line({"summary": "First one. Second."}) == "First one"
    assert guide_service.one_line({"summary": "Wow! Next? Last."}) == "Wow"
    assert guide_service.one_line(None) is None


def test_guide_reply_gives_the_chapter_characters_with_genders():
    """One lane: the same guide call lists every character and whether each is a man or a woman."""
    from app.services.llm_service import UniversalAIGateway

    raw = json.dumps({"summary": "Tom meets Nan.", "names": ["Tom"], "terms": [],
                      "characters": [{"name": "Tom Canty", "gender": "Male"}, {"name": "Nan", "gender": "female"},
                                     {"name": "The Voice", "gender": "?"}, {"gender": "male"}, "junk"]})
    guide = UniversalAIGateway._read_guide(raw)
    assert guide["characters"] == [{"name": "Tom Canty", "gender": "male"}, {"name": "Nan", "gender": "female"},
                                   {"name": "The Voice", "gender": "unknown"}]
    old = UniversalAIGateway._read_guide(json.dumps({"summary": "S.", "names": [], "terms": []}))
    assert old["characters"] == []


def test_long_chapter_characters_merged_without_another_call():
    from app.services import guide as guide_service

    calls = []

    def make(title, pages, **kw):
        calls.append("make")
        n = len(calls)
        chars = [{"name": "Tom", "gender": "unknown" if n == 1 else "male"}, {"name": f"P{n}", "gender": "female"}]
        return {"summary": f"Part {n}.", "names": [], "terms": [], "characters": chars}, {}

    def join(title, parts):
        calls.append("join")
        return {"summary": "Whole.", "names": [], "terms": []}, {}

    text = "\n\n".join(["word " * 2000] * 2)
    built = guide_service.build_guide_from_text(text, "One", [1], make, join, lambda u, _: u)
    assert calls == ["make", "make", "join"]  # no extra call for the characters
    assert built["characters"] == [{"name": "Tom", "gender": "male"}, {"name": "P1", "gender": "female"},
                                   {"name": "P2", "gender": "female"}]


def test_guide_characters_keep_a_short_description_for_choosing_a_voice():
    from app.services.dialogue.cast import clean_characters

    got = clean_characters([{"name": "Tom", "gender": "male", "description": "  poor boy, about 15, shy  "},
                            {"name": "Nan", "gender": "female", "description": "x" * 300}, {"name": "Bet"}])
    assert got[0] == {"name": "Tom", "gender": "male", "description": "poor boy, about 15, shy"}
    assert len(got[1]["description"]) <= 120
    assert got[2] == {"name": "Bet", "gender": "unknown"}
