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
    pieces._dpi_cache.clear()
    yield
    pieces._cache.clear()
    pieces._dpi_cache.clear()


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


# ------------------------------------------------------------ the crop shows the right place

def _two_paragraph_page(dpi, tmp_path, as_extra_object=False):
    """A page with paragraph A (3 lines), a gap, paragraph B (2 lines); returns (path, lines, text)."""
    items = [("text", s) for s in LINES_A] + [("gap",)] + [("text", s) for s in LINES_B]
    image, lines = render_page(items, dpi=dpi)
    path = tmp_path / f"two_{dpi}.pdf"
    if as_extra_object:  # picture plus a second page object: pdfium renders it at 300 dpi
        doc = pymupdf.open()
        page = doc.new_page(width=612, height=792)
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="PNG")
        page.insert_image(page.rect, stream=buffer.getvalue())
        page.draw_rect(pymupdf.Rect(1, 1, 3, 3), color=(1, 1, 1), fill=(1, 1, 1))
        doc.save(str(path))
    else:
        image.convert("RGB").save(str(path), "PDF", resolution=dpi)
    text = " ".join(LINES_A) + "\n\n" + " ".join(LINES_B)
    return str(path), lines, text


def _paragraph_pars(lines):
    return {n: (1, 1) if n < 3 else (2, 1) for n in range(len(lines))}


def _pt(box_px, dpi):
    left, top, w, h = box_px
    f = 72 / dpi
    return left * f, top * f, (left + w) * f, (top + h) * f


def _check_crop(tmp_path, monkeypatch, dpi, extra_object):
    path, lines, text = _two_paragraph_page(dpi, tmp_path, extra_object)
    assert 1 in scanned_pages_of(path)
    _patch(monkeypatch, {1: _tsv(lines, pars=_paragraph_pars(lines))})
    start = text.index("train")
    spot = {"start": start, "end": start + 5, "kind": "word", "detector": "d", "reason": "r"}
    piece = piece_for(spot, text, path, [1])
    left, top, right, bottom = piece["bbox"]
    for n in (0, 1, 2):  # paragraph A is inside the crop
        for _w, box in lines[n]:
            bl, bt, br, bb = _pt(box, dpi)
            assert left <= bl and top <= bt and br <= right and bb <= bottom
    for n in (4, 5):  # paragraph B is outside it
        for _w, box in lines[n]:
            assert _pt(box, dpi)[1] >= bottom
    image = Image.open(io.BytesIO(piece["image"]))
    pixels = image.load()
    dark = [(x, y) for y in range(image.height) for x in range(image.width) if pixels[x, y] < 100]
    assert dark  # ink inside the crop
    # the ink reaches the crop's inner area but the bottom padding strip (6 pt = 12 px) is blank
    assert max(y for _x, y in dark) < image.height - 8
    assert min(y for _x, y in dark) > 8


def scanned_pages_of(path):
    from app.services.finding.page_pictures import scanned_pages
    return scanned_pages({"pdf_path": path, "pages": [1]})


def test_crop_shows_paragraph_a_not_b_single_picture(tmp_path, monkeypatch):
    _check_crop(tmp_path, monkeypatch, 150, False)


def test_crop_at_300_dpi_rendered_page(tmp_path, monkeypatch):
    from app.services.finding.page_pictures import page_pictures
    path, _l, _t = _two_paragraph_page(300, tmp_path, True)
    assert [dpi for _p, _i, dpi in page_pictures(path, [1])] == [300]
    _check_crop(tmp_path, monkeypatch, 300, True)


def test_cache_has_lock_and_separate_dpi_dict():
    assert hasattr(pieces, "_cache_lock") and isinstance(pieces._dpi_cache, dict)


def test_unreadable_character_matches_the_pdf_word_it_stands_for(tmp_path):
    # The chapter has "v�" where the PDF's broken letter map says "v8" (a math subscript). Page 1 has a
    # bare "v" in similar words; the spot is on page 2, where the PDF word only starts with "v".
    path = _text_pdf(tmp_path, [["Take the basis v and the vector w today"],
                                ["from the basis v8 to the basis u8 obtaining the form"]])
    text = "Take the basis v and the vector w today\n\nfrom the basis v� to the basis u� obtaining the form"
    start = text.index("v�")
    spot = {"start": start, "end": start + 2, "kind": "word", "detector": "text_rules", "reason": "unreadable"}
    assert piece_for(spot, text, path, [1, 2])["page"] == 2


def test_unreadable_spot_without_letters_is_found_by_its_neighbours(tmp_path):
    # "phi = ��": the spot has no letters, the PDF holds some made-up word there ("88").
    path = _text_pdf(tmp_path, [["the gate with phi in the basis today"],
                                ["the gate with phi = 88 in the basis"]])
    text = "the gate with phi in the basis today\n\nthe gate with phi = �� in the basis"
    start = text.index("��")
    spot = {"start": start, "end": start + 2, "kind": "word", "detector": "text_rules", "reason": "unreadable"}
    piece = piece_for(spot, text, path, [1, 2])
    assert piece is not None and piece["page"] == 2


def test_unreadable_spot_without_letters_uses_both_sides_with_some_slack(tmp_path):
    # Page 1 only shares the words after the spot; page 2 shares the words before it, and its PDF
    # text lost a word after the spot ("s the basis" for "�� in the basis").
    path = _text_pdf(tmp_path, [["we find the form of q in the basis now"],
                                ["the quantum gate with phi s the basis here"]])
    text = "we find the form of q in the basis now\n\nthe quantum gate with phi = �� in the basis here"
    start = text.index("��")
    spot = {"start": start, "end": start + 2, "kind": "word", "detector": "text_rules", "reason": "unreadable"}
    assert piece_for(spot, text, path, [1, 2])["page"] == 2
