"""Picture pieces: cut-outs of the real page around a spot (generated neutral pages, mocked TSV)."""
import io
import shutil

import pymupdf
import pytest
from PIL import Image

from app.services.finding import second_reader
from app.services.fixing import pieces
from app.services.fixing.pieces import piece_for
from tests.finding_scans import TSV_HEADER, render_page

DPI = 150
LINES_A = ["Green hills rolled past the window", "while the train hummed along slowly",
           "and nobody spoke about the weather"]
LINES_B = ["Lamps were lit along the harbour", "as small boats came home at dusk"]


@pytest.fixture(autouse=True)
def _fresh_cache():
    pieces._cache.clear()
    yield
    pieces._cache.clear()


def _scan(tmp_path, pages, name="scan.pdf"):
    """A picture-only PDF of the pages; returns (path, [word lines per page])."""
    images, all_lines = [], []
    for items in pages:
        image, lines = render_page([("text", s) for s in items], dpi=DPI)
        images.append(image.convert("RGB"))
        all_lines.append(lines)
    path = tmp_path / name
    images[0].save(str(path), "PDF", resolution=DPI, save_all=True, append_images=images[1:])
    return str(path), all_lines


def _tsv(lines, pars=None):
    """TSV for render_page lines; ``pars[n]`` = (block, par) of line n (default: all one paragraph)."""
    rows = [TSV_HEADER, "1\t1\t0\t0\t0\t0\t0\t0\t100\t100\t-1\t"]
    for n, words in enumerate(lines):
        block, par = (pars or {}).get(n, (1, 1))
        for k, (word, (left, top, w, h)) in enumerate(words, 1):
            rows.append(f"5\t1\t{block}\t{par}\t{n + 1}\t{k}\t{left}\t{top}\t{w}\t{h}\t96\t{word}")
    return "\n".join(rows) + "\n"


def _patch(monkeypatch, tsvs):
    monkeypatch.setattr(second_reader, "tesseract_path", lambda: "/fake/tesseract")
    monkeypatch.setattr(second_reader, "page_tsv", lambda pdf, page, image, dpi: tsvs[page])


def _size(piece):
    return Image.open(io.BytesIO(piece["image"])).size


def test_scanned_spot_is_cut_around_its_paragraph(tmp_path, monkeypatch):
    path, lines = _scan(tmp_path, [LINES_A])
    _patch(monkeypatch, {1: _tsv(lines[0])})
    text = "\n".join(LINES_A)
    start = text.index("train")
    spot = {"start": start, "end": start + 5, "kind": "word", "detector": "d", "reason": "r"}
    piece = piece_for(spot, text, path, [1])
    assert piece["page"] == 1
    left, top, right, bottom = piece["bbox"]
    # the paragraph is all three lines: box covers them (points = pixels * 72 / dpi), plus 6 pt
    first_left = lines[0][0][0][1][0] * 72 / DPI
    first_top = min(b[1] for _, b in lines[0][0]) * 72 / DPI
    assert left == pytest.approx(first_left - 6, abs=0.2)
    assert top == pytest.approx(first_top - 6, abs=0.2)
    last_bottom = max(b[1] + b[3] for _, b in lines[0][2]) * 72 / DPI
    assert bottom == pytest.approx(last_bottom + 6, abs=0.2)
    image = Image.open(io.BytesIO(piece["image"]))
    assert image.format == "JPEG" and image.mode == "L"
    assert image.size == (pytest.approx((right - left) * 2, abs=2), pytest.approx((bottom - top) * 2, abs=2))


def test_other_paragraph_stays_out(tmp_path, monkeypatch):
    path, lines = _scan(tmp_path, [LINES_A])
    _patch(monkeypatch, {1: _tsv(lines[0], pars={0: (1, 1), 1: (2, 1), 2: (2, 1)})})
    text = LINES_A[0] + "\n\n" + LINES_A[1] + " " + LINES_A[2]
    spot = {"start": 0, "end": 5, "kind": "word", "detector": "d", "reason": "r"}
    piece = piece_for(spot, text, path, [1])
    # only the first line: bottom is near the first line's bottom, well above the third line
    third_top = lines[0][2][0][1][1] * 72 / DPI
    assert piece["bbox"][3] < third_top


def test_missing_text_point_uses_neighbouring_words(tmp_path, monkeypatch):
    path, lines = _scan(tmp_path, [LINES_A])
    _patch(monkeypatch, {1: _tsv(lines[0])})
    text = "\n".join(LINES_A).replace("slowly", "")  # chapter lacks a word
    pos = text.index("along") + len("along ")
    spot = {"start": pos, "end": pos, "kind": "word", "detector": "d", "reason": "r"}
    assert piece_for(spot, text, path, [1]) is not None


def test_span_over_page_break_gives_two_images(tmp_path, monkeypatch):
    path, lines = _scan(tmp_path, [LINES_A, LINES_B])
    _patch(monkeypatch, {1: _tsv(lines[0]), 2: _tsv(lines[1])})
    text = "\n".join(LINES_A) + " " + "\n".join(LINES_B)
    start = text.index("weather")
    end = text.index("Lamps") + 5
    spot = {"start": start, "end": end, "kind": "layout", "detector": "d", "reason": "r"}
    piece = piece_for(spot, text, path, [1, 2])
    assert [p["page"] for p in piece["pieces"]] == [1, 2]
    assert len(piece["images"]) == 2 and piece["image"] == piece["images"][0]


def test_page_spot_gives_whole_page_about_1000_px(tmp_path, monkeypatch):
    path, lines = _scan(tmp_path, [LINES_A, LINES_B])
    _patch(monkeypatch, {1: _tsv(lines[0]), 2: _tsv(lines[1])})
    spot = {"start": 0, "end": 10, "kind": "layout", "detector": "jumbled_page", "reason": "page: x", "page": 2}
    piece = piece_for(spot, "x " * 50, path, [1, 2])
    assert piece["page"] == 2 and piece["bbox"] == [0.0, 0.0, 612.0, 792.0]
    assert _size(piece)[1] == pytest.approx(1000, abs=3)


def test_words_not_found_gives_none(tmp_path, monkeypatch):
    path, lines = _scan(tmp_path, [LINES_A])
    _patch(monkeypatch, {1: _tsv(lines[0])})
    spot = {"start": 400, "end": 410, "kind": "word", "detector": "d", "reason": "r"}
    assert piece_for(spot, "\n".join(LINES_A), path, [1]) is None


# ------------------------------------------------------------ computer-made pages

def _text_pdf(tmp_path, pages):
    doc = pymupdf.open()
    for items in pages:
        page = doc.new_page()
        y = 100
        for item in items:
            if item is None:
                y += 30
                continue
            page.insert_text((72, y), item, fontsize=12)
            y += 16
    path = tmp_path / "text.pdf"
    doc.save(str(path))
    return str(path)


PARA_1 = ["Copper kettles hung above the stove", "and a warm smell of bread drifted", "through the narrow hallway"]
PARA_2 = ["Rivers wander through the valley", "past old stone bridges and mills", "toward the open sea"]


def test_text_page_spot_is_cut_around_its_paragraph(tmp_path):
    path = _text_pdf(tmp_path, [PARA_1 + [None] + PARA_2])
    text = " ".join(PARA_1) + "\n\n" + " ".join(PARA_2)
    start = text.index("bread")
    spot = {"start": start, "end": start + 5, "kind": "word", "detector": "d", "reason": "r"}
    piece = piece_for(spot, text, path, [1])
    assert piece["page"] == 1
    left, top, right, bottom = piece["bbox"]
    # paragraph 1 spans y 100..132ish; paragraph 2 starts 30 pt lower and stays out
    assert top < 100 and bottom < 100 + 3 * 16 + 20
    assert left < 72
    assert Image.open(io.BytesIO(piece["image"])).mode == "L"


def test_repeated_quote_picks_occurrence_by_surrounding_words(tmp_path):
    first = ["The red door stood open at dawn", "Quiet steps crossed the garden"]
    second = ["Then the red door stood open at dusk", "Bells rang across the garden"]
    path = _text_pdf(tmp_path, [first + [None] + second])
    text = " ".join(first) + "\n\n" + " ".join(second)
    start = text.rindex("red door stood open")
    spot = {"start": start, "end": start + len("red door stood open"), "kind": "word", "detector": "d", "reason": "r"}
    piece = piece_for(spot, text, path, [1])
    assert piece["bbox"][1] > 100 + 2 * 16  # the second paragraph, not the first


def test_text_spot_on_second_page(tmp_path):
    path = _text_pdf(tmp_path, [PARA_1, PARA_2])
    text = " ".join(PARA_1) + "\n\n" + " ".join(PARA_2)
    start = text.index("wander")
    spot = {"start": start, "end": start + 6, "kind": "word", "detector": "d", "reason": "r"}
    assert piece_for(spot, text, path, [1, 2])["page"] == 2


def test_text_spot_not_on_pages_gives_none(tmp_path):
    path = _text_pdf(tmp_path, [PARA_1])
    text = "Entirely different words appear in this chapter text only"
    spot = {"start": 0, "end": 10, "kind": "word", "detector": "d", "reason": "r"}
    assert piece_for(spot, text, path, [1]) is None


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract not installed")
def test_real_tesseract_scan(tmp_path):
    path, _lines = _scan(tmp_path, [LINES_A])
    text = " ".join(LINES_A)
    start = text.index("hummed")
    spot = {"start": start, "end": start + 6, "kind": "word", "detector": "d", "reason": "r"}
    piece = piece_for(spot, text, path, [1])
    assert piece is not None and piece["page"] == 1
    assert piece["bbox"][2] - piece["bbox"][0] > 100
