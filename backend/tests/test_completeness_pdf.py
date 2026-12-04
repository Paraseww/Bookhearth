"""The completeness guard on real PDF pages: page words, picture regions, and every chapter extraction."""
import json
import os

import pytest

from app.services import page_words
from app.services.docling_service import DoclingService

fitz = pytest.importorskip("pymupdf")

LOST = ("Let us suppose that we have a coin on a table. This coin, like all coins, has two sides "
        "which are completely identical except for the letters printed on them.")
KEPT = ("The state vector of the quantum coin exists in a two-dimensional space whose two axes "
        "correspond to the states of the coin.")


def _pdf(path, pages):
    doc = fitz.open()
    for lines in pages:
        page = doc.new_page()
        y = 72
        for line in lines:
            page.insert_textbox(fitz.Rect(50, y, 545, y + 60), line, fontsize=11)
            y += 70
    doc.save(str(path))
    doc.close()
    return str(path)


def test_page_lines_read_every_word(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf", [["Chapter 1 Elements", LOST]])
    (page, lines), = page_words.page_lines(pdf, 1, 1)
    words = " ".join(lines).split()
    assert page == 1 and "Elements" in words and "coin," in words


def test_words_inside_a_picture_region_are_not_source(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf", [["Chapter 1 Elements", LOST]])
    # The picture region covers the second text box (y 142..202 from the top), not the heading.
    (_, lines), = page_words.page_lines(pdf, 1, 1, regions=[(1, (40.0, 135.0, 560.0, 210.0))])
    text = " ".join(lines)
    assert "Elements" in text and "coin" not in text


def test_book_running_lines(tmp_path):
    pdf = _pdf(tmp_path / "a.pdf", [[f"Quantum Computing {n}", f"Body {n} text goes here."] for n in range(1, 7)])
    assert "quantum computing #" in page_words.book_running_lines(pdf)


def _service(tmp_path, monkeypatch, markdown):
    svc = DoclingService(storage_dir=str(tmp_path / "s"))
    monkeypatch.setattr(svc, "_docling_markdown", lambda *a, **k: (markdown, markdown))
    return svc


def test_enhance_chapter_puts_back_a_lost_page(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "b.pdf", [["Chapter 1 Elements", LOST], [KEPT]])
    svc = _service(tmp_path, monkeypatch, "## Chapter 1 Elements\n\n" + KEPT)  # Docling lost page 1's text
    res = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 2, title="Chapter 1: Elements",
                              start_marker="Chapter 1 Elements")
    text = res["enhanced_layout_text"]
    assert "Let us suppose that we have a coin" in text
    assert text.index("Let us suppose") < text.index("The state vector")
    with open(svc._cache_path("bk", "bk_ch_1"), encoding="utf-8") as f:
        assert f.read() == text
    record = json.loads(open(svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")).read())
    assert record["gaps_repaired"] == 1 and record["coverage"] == 1.0


def test_guard_failure_keeps_text(tmp_path, monkeypatch):
    import app.services.completeness as completeness
    pdf = _pdf(tmp_path / "c.pdf", [["Chapter 1 Elements", LOST]])
    svc = _service(tmp_path, monkeypatch, "## Chapter 1 Elements\n\n" + LOST)

    def boom(*a, **k):
        raise RuntimeError("guard broke")

    monkeypatch.setattr(completeness, "guard", boom)
    res = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1: Elements")
    assert "Let us suppose" in res["enhanced_layout_text"]
    record = json.loads(open(svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")).read())
    assert "guard broke" in record["error"]


def test_front_contents_not_guarded(tmp_path, monkeypatch):
    import app.services.docling_service as ds
    pdf = _pdf(tmp_path / "d.pdf", [["My Book", "Contents", "Chapter 1 ..... 5", "Chapter 2 ..... 9"]])
    svc = _service(tmp_path, monkeypatch, "## Contents\n\n- Chapter 1 {{page:5}}")
    monkeypatch.setattr(ds, "contents_only", lambda md: md)
    res = svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Contents", kind="front")
    assert "My Book" not in res["enhanced_layout_text"]
    record = json.loads(open(svc._cache_path("bk", "bk_ch_1").replace(".md", ".complete.json")).read())
    assert "contents page only" in record["notes"]


def test_guard_files_are_purged_with_the_book(tmp_path, monkeypatch):
    pdf = _pdf(tmp_path / "e.pdf", [["Chapter 1 Elements", LOST]])
    svc = _service(tmp_path, monkeypatch, "## Chapter 1 Elements\n\n" + LOST)
    svc.enhance_chapter("bk", "bk_ch_1", pdf, 1, 1, title="Chapter 1: Elements")
    svc.purge_book("bk")
    assert not [n for n in os.listdir(svc.cache_dir) if n.startswith("bk_")]


def test_a_region_edge_never_splits_a_word(tmp_path):
    pdf = _pdf(tmp_path / "f.pdf", [["Chapter 1 Elements", LOST]])
    (_, full), = page_words.page_lines(pdf, 1, 1)
    # A box ending in the middle of the second text box's first line: words are kept or dropped whole.
    (_, cut), = page_words.page_lines(pdf, 1, 1, regions=[(1, (40.0, 135.0, 200.0, 160.0))])
    kept = " ".join(cut).split()
    assert all(w in " ".join(full).split() for w in kept)
