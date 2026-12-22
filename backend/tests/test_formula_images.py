"""Equations come back as pictures cut from the page (Docling leaves their text empty)."""
import io
import os

import pymupdf
import pytest
from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem
from PIL import Image

from app.services import formula_images as fi
from app.services.docling_export import structured_markdown


@pytest.mark.parametrize("orig, label", [
    ("|q⟩= U |q⟩ (11.2)", "11.2"),
    ("x = y (3)", "3"),
    ("a + b (4.1a)", "4.1a"),
    ("|B00⟩ = (|00⟩ + |11⟩) (11.16𝑎)", "11.16a"),  # a maths-italic letter, read as a plain one
    ("a = b", ""),
    ("f(x) = (x + 1)", ""),
    ("", ""),
])
def test_equation_label(orig, label):
    assert fi.equation_label(orig) == label


def test_marker_round_trip():
    block = fi.formula_marker("bk_formula_0123456789abcdef.png", "11.2")
    assert block == "<!-- echo:formula bk_formula_0123456789abcdef.png 11.2 -->"
    assert fi.parse_marker(block) == ("bk_formula_0123456789abcdef.png", "11.2")
    assert fi.parse_marker(fi.formula_marker("bk_formula_0123456789abcdef.png", "")) == ("bk_formula_0123456789abcdef.png", "")
    assert fi.parse_marker("Some text") is None


def _pdf(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((200, 300), "E = m c2      (1.1)", fontsize=14)
    path = tmp_path / "eq.pdf"
    doc.save(str(path))
    return str(path)


def _formula_doc(orig, bbox, page=1):
    doc = DoclingDocument(name="t")
    doc.add_text(label=DocItemLabel.TEXT, text="The famous equation is:",
                 prov=ProvenanceItem(page_no=page, bbox=BoundingBox(l=72, t=700, r=500, b=690, coord_origin=CoordOrigin.BOTTOMLEFT),
                                     charspan=(0, 5)))
    doc.add_text(label=DocItemLabel.FORMULA, text="", orig=orig,
                 prov=ProvenanceItem(page_no=page, bbox=bbox, charspan=(0, len(orig))))
    doc.add_text(label=DocItemLabel.TEXT, text="It changed physics.",
                 prov=ProvenanceItem(page_no=page, bbox=BoundingBox(l=72, t=400, r=500, b=390, coord_origin=CoordOrigin.BOTTOMLEFT),
                                     charspan=(0, 5)))
    return doc


# The inserted line sits at y 300 from the top (baseline), so about 286..304 from the top = 514..496 from the bottom.
EQ_BOX = BoundingBox(l=195, t=516, r=420, b=494, coord_origin=CoordOrigin.BOTTOMLEFT)


def test_writer_cuts_the_equation_and_names_it_for_the_book(tmp_path):
    out = tmp_path / "cache"
    out.mkdir()
    write = fi.formula_writer("bk", _pdf(tmp_path), page_offset=0, out_dir=str(out))
    md = structured_markdown(_formula_doc("E = m c� (1.1)", EQ_BOX), formula=write)
    blocks = [b for b in md.split("\n\n") if b.strip()]
    assert blocks[0] == "The famous equation is:" and blocks[2] == "It changed physics."
    name, label = fi.parse_marker(blocks[1])
    assert label == "1.1" and name.startswith("bk_formula_") and name.endswith(".png")
    image = Image.open(io.BytesIO((out / name).read_bytes()))
    assert image.mode == "RGBA"
    assert image.getpixel((0, 0))[3] == 0  # transparent paper, so the reader's page colour shows
    assert min(p[3] for p in image.getdata()) == 0 and max(p[3] for p in image.getdata()) > 0  # ink is there
    # Same picture, same name: extracting again writes nothing new.
    write = fi.formula_writer("bk", _pdf(tmp_path), page_offset=0, out_dir=str(out))  # a new extraction
    again = structured_markdown(_formula_doc("E = m c� (1.1)", EQ_BOX), formula=write)
    assert again == md and os.listdir(out) == [name]


def test_writer_gives_nothing_without_a_usable_box(tmp_path):
    write = fi.formula_writer("bk", _pdf(tmp_path), page_offset=0, out_dir=str(tmp_path))
    off_page = BoundingBox(l=0, t=0, r=0, b=0, coord_origin=CoordOrigin.BOTTOMLEFT)
    md = structured_markdown(_formula_doc("x (2)", off_page), formula=write)
    assert "echo:formula" not in md
    md = structured_markdown(_formula_doc("x (2)", EQ_BOX, page=9), formula=write)  # no such page
    assert "echo:formula" not in md


def test_empty_formula_without_writer_is_still_left_out():
    md = structured_markdown(_formula_doc("x (2)", EQ_BOX))
    assert "echo:formula" not in md and "$$" not in md


def test_formula_with_text_keeps_its_text(tmp_path):
    doc = DoclingDocument(name="t")
    doc.add_text(label=DocItemLabel.FORMULA, text="E = mc^2", orig="E = mc2",
                 prov=ProvenanceItem(page_no=1, bbox=EQ_BOX, charspan=(0, 7)))
    write = fi.formula_writer("bk", _pdf(tmp_path), page_offset=0, out_dir=str(tmp_path))
    assert structured_markdown(doc, formula=write).strip() == "$$E = mc^2$$"


# ---------------------------------------------------------------- the picture route and narration
def test_formula_picture_is_served_to_its_owner_only(tmp_path, monkeypatch, user_client, sample_pdf):
    from tests.test_private_books import _upload, shelf
    shelf.__wrapped__(tmp_path, monkeypatch)  # a fresh store, as in the privacy tests

    a, b = user_client("a@example.com"), user_client("b@example.com")
    body, _ = _upload(a, sample_pdf)
    book_id = body["book"]["book_id"]
    other, _ = _upload(b, sample_pdf)
    name = f"{book_id}_formula_0123456789abcdef.png"
    path = os.path.join(fi_cache(), name)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\nfake")
    try:
        res = a.get(f"/api/books/{book_id}/formulas/{name}")
        assert res.status_code == 200 and res.headers["content-type"] == "image/png"
        assert res.content.startswith(b"\x89PNG")
        assert b.get(f"/api/books/{book_id}/formulas/{name}").status_code == 404  # not B's book
        # B's own book id cannot reach A's picture either.
        assert b.get(f"/api/books/{other['book']['book_id']}/formulas/{name}").status_code == 404
        for bad in ("x.png", "..%2Faccounts.db", f"{book_id}_formula_0123456789abcdef.txt"):
            assert a.get(f"/api/books/{book_id}/formulas/{bad}").status_code == 404
        assert a.get(f"/api/books/{book_id}/formulas/{book_id}_formula_ffffffffffffffff.png").status_code == 404
        figure = f"{book_id}_figure_0123456789abcdef.png"  # tables and figures use the same route
        with open(os.path.join(fi_cache(), figure), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\nfake")
        try:
            assert a.get(f"/api/books/{book_id}/formulas/{figure}").status_code == 200
            assert b.get(f"/api/books/{book_id}/formulas/{figure}").status_code == 404
        finally:
            os.remove(os.path.join(fi_cache(), figure))
    finally:
        os.remove(path)


def fi_cache():
    from app import deps
    return deps.docling_service.cache_dir


def test_narration_says_the_equation_number():
    from app.services.tts_service import TTSService
    text = "It is:\n\n<!-- echo:formula bk_formula_0123456789abcdef.png 11.2 -->\n\nSo it holds."
    spoken = TTSService.strip_markdown(text)
    assert "Equation 11.2." in spoken and "formula" not in spoken and ".png" not in spoken
    unnumbered = TTSService.strip_markdown("<!-- echo:formula bk_formula_0123456789abcdef.png -->")
    assert unnumbered.strip() == ""


def test_a_formula_piece_inside_one_already_shown_is_left_out(tmp_path):
    # Docling sometimes returns overlapping copies of an equation (a sliver, or the right half again).
    write = fi.formula_writer("bk", _pdf(tmp_path), page_offset=0, out_dir=str(tmp_path))
    doc = _formula_doc("E = m c� (1.1)", EQ_BOX)
    inside = BoundingBox(l=300, t=512, r=420, b=496, coord_origin=CoordOrigin.BOTTOMLEFT)
    doc.add_text(label=DocItemLabel.FORMULA, text="", orig="c� (1.1)",
                 prov=ProvenanceItem(page_no=1, bbox=inside, charspan=(0, 3)))
    md = structured_markdown(doc, formula=write)
    assert md.count("echo:formula") == 1


def test_a_piece_straddling_two_equations_joins_them_into_one_picture(tmp_path):
    # Docling's straddling piece ties the two lines together: one picture, both lines whole, no copies.
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((200, 300), "a = b + c      (1.1)", fontsize=14)
    page.insert_text((200, 340), "d = e + f      (1.2)", fontsize=14)
    path = tmp_path / "two.pdf"
    doc.save(str(path))
    write = fi.formula_writer("bk", str(path), page_offset=0, out_dir=str(tmp_path))
    d = DoclingDocument(name="t")
    for orig, box in (("a = b + c (1.1)", BoundingBox(l=195, t=516, r=420, b=494, coord_origin=CoordOrigin.BOTTOMLEFT)),
                      ("d = e + f (1.2)", BoundingBox(l=195, t=476, r=420, b=454, coord_origin=CoordOrigin.BOTTOMLEFT)),
                      # the lower half of the first line and the upper half of the second
                      ("b c e f", BoundingBox(l=230, t=503, r=400, b=466, coord_origin=CoordOrigin.BOTTOMLEFT))):
        d.add_text(label=DocItemLabel.FORMULA, text="", orig=orig, prov=ProvenanceItem(page_no=1, bbox=box, charspan=(0, 1)))
    md = structured_markdown(d, formula=write)
    assert md.count("echo:formula") == 1
    name, label = fi.parse_marker(md.strip())
    assert label == "1.2"
    w, h = Image.open(tmp_path / name).size
    assert h >= (516 - 454) * fi.SCALE  # from the top of the first line to the bottom of the second


def test_overlapping_strips_of_one_derivation_become_one_picture(tmp_path):
    # Docling cuts a tall derivation into strips whose boxes overlap; each strip alone is cut off.
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((200, 300), "x = a + b", fontsize=14)
    page.insert_text((200, 318), "  = c + d      (2.1)", fontsize=14)
    path = tmp_path / "tall.pdf"
    doc.save(str(path))
    out = tmp_path / "out"
    out.mkdir()
    write = fi.formula_writer("bk", str(path), page_offset=0, out_dir=str(out))
    d = DoclingDocument(name="t")
    d.add_text(label=DocItemLabel.TEXT, text="We get:", prov=ProvenanceItem(
        page_no=1, bbox=BoundingBox(l=72, t=600, r=300, b=590, coord_origin=CoordOrigin.BOTTOMLEFT), charspan=(0, 1)))
    for orig, box in (("x = a + b", BoundingBox(l=195, t=516, r=300, b=496, coord_origin=CoordOrigin.BOTTOMLEFT)),
                      ("= c + d (2.1)", BoundingBox(l=200, t=500, r=420, b=476, coord_origin=CoordOrigin.BOTTOMLEFT))):
        d.add_text(label=DocItemLabel.FORMULA, text="", orig=orig, prov=ProvenanceItem(page_no=1, bbox=box, charspan=(0, 1)))
    d.add_text(label=DocItemLabel.TEXT, text="Done.", prov=ProvenanceItem(
        page_no=1, bbox=BoundingBox(l=72, t=400, r=300, b=390, coord_origin=CoordOrigin.BOTTOMLEFT), charspan=(0, 1)))
    blocks = [b for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    assert blocks[0] == "We get:" and blocks[2] == "Done." and len(blocks) == 3
    name, label = fi.parse_marker(blocks[1])
    assert label == "2.1"
    w, h = Image.open(out / name).size
    assert w >= (420 - 195) * fi.SCALE and h >= (516 - 476) * fi.SCALE  # the whole of both strips


def test_separate_equations_close_together_stay_separate(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    write = fi.formula_writer("bk", _pdf(tmp_path), page_offset=0, out_dir=str(out))
    d = DoclingDocument(name="t")
    for orig, box in (("a (1.1)", BoundingBox(l=195, t=516, r=420, b=500, coord_origin=CoordOrigin.BOTTOMLEFT)),
                      ("b (1.2)", BoundingBox(l=195, t=498, r=420, b=484, coord_origin=CoordOrigin.BOTTOMLEFT))):
        d.add_text(label=DocItemLabel.FORMULA, text="", orig=orig, prov=ProvenanceItem(page_no=1, bbox=box, charspan=(0, 1)))
    labels = [fi.parse_marker(b)[1] for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    assert labels == ["1.1", "1.2"]


def test_a_box_too_tight_for_its_ink_grows_until_blank_space(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((200, 300), "E = m c2 + p q r s t      (1.1)", fontsize=14)
    page.insert_text((72, 360), "A paragraph well below the equation.", fontsize=11)
    path = tmp_path / "tight.pdf"
    doc.save(str(path))
    end = 200 + pymupdf.get_text_length("E = m c2 + p q r s t      (1.1)", fontsize=14)
    out = tmp_path / "out"
    out.mkdir()
    write = fi.formula_writer("bk", str(path), page_offset=0, out_dir=str(out))
    d = DoclingDocument(name="t")
    tight = BoundingBox(l=200, t=512, r=300, b=500, coord_origin=CoordOrigin.BOTTOMLEFT)  # cuts the line at x 300
    d.add_text(label=DocItemLabel.FORMULA, text="", orig="E = m c2 (1.1)", prov=ProvenanceItem(page_no=1, bbox=tight, charspan=(0, 1)))
    name, _ = fi.parse_marker(structured_markdown(d, formula=write).strip())
    image = Image.open(out / name)
    w, h = image.size
    assert w >= (end - 200) * fi.SCALE  # the whole line
    assert h <= 30 * fi.SCALE  # not the paragraph 60 pt below
    alpha = image.getchannel("A")
    assert alpha.crop((w - 2, 0, w, h)).getbbox() is None  # nothing cut at the right edge any more


def test_growing_never_takes_in_a_neighbouring_line(tmp_path):
    # Tight line spacing: a text line right above, the next equation right below. Each picture keeps to itself.
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 286), "and we can easily verify that this holds:", fontsize=12)
    page.insert_text((200, 302), "a = b + c      (1.1)", fontsize=14)
    page.insert_text((200, 318), "d = e + f      (1.2)", fontsize=14)
    path = tmp_path / "close.pdf"
    doc.save(str(path))
    out = tmp_path / "out"
    out.mkdir()
    d = DoclingDocument(name="t")

    def box(top, bottom, left=195, right=420):  # top-left points -> Docling's bottom-left box
        return BoundingBox(l=left, t=800 - top, r=right, b=800 - bottom, coord_origin=CoordOrigin.BOTTOMLEFT)
    d.add_text(label=DocItemLabel.TEXT, text="and we can easily verify that this holds:",
               prov=ProvenanceItem(page_no=1, bbox=box(276, 289, 72, 330), charspan=(0, 1)))
    # Both equation boxes are a little too short (cut through the letters), so growing is needed.
    d.add_text(label=DocItemLabel.FORMULA, text="", orig="a = b + c (1.1)", prov=ProvenanceItem(page_no=1, bbox=box(293, 300), charspan=(0, 1)))
    d.add_text(label=DocItemLabel.FORMULA, text="", orig="d = e + f (1.2)", prov=ProvenanceItem(page_no=1, bbox=box(309, 316), charspan=(0, 1)))
    write = fi.formula_writer("bk", str(path), page_offset=0, out_dir=str(out), doc=d)
    blocks = [b for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    pictures = [fi.parse_marker(b) for b in blocks if fi.parse_marker(b)]
    assert [label for _, label in pictures] == ["1.1", "1.2"]
    for name, _ in pictures:
        h = Image.open(out / name).size[1]
        assert h <= 19 * fi.SCALE  # one line of the equation, not the text above or the other equation


def test_a_later_piece_inside_an_equation_grown_over_it_is_left_out(tmp_path):
    # Docling's box for a matrix stops short; a piece of its last row comes later in reading order (after a
    # text item). The matrix picture grows over that row, so the piece is a copy.
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((200, 300), "M = 1 0 0 1", fontsize=14)
    page.insert_text((200, 318), "    0 1 1 0      (3.1)", fontsize=14)
    page.insert_text((72, 400), "Some words further down.", fontsize=11)
    path = tmp_path / "late.pdf"
    doc.save(str(path))
    out = tmp_path / "out"
    out.mkdir()
    d = DoclingDocument(name="t")

    def box(top, bottom, left, right):
        return BoundingBox(l=left, t=800 - top, r=right, b=800 - bottom, coord_origin=CoordOrigin.BOTTOMLEFT)
    d.add_text(label=DocItemLabel.FORMULA, text="", orig="M = 1 0 0 1 (3.1)", prov=ProvenanceItem(page_no=1, bbox=box(288, 312, 195, 400), charspan=(0, 1)))
    d.add_text(label=DocItemLabel.TEXT, text="Some words further down.", prov=ProvenanceItem(page_no=1, bbox=box(390, 403, 72, 300), charspan=(0, 1)))
    d.add_text(label=DocItemLabel.FORMULA, text="", orig="0 1 1 0", prov=ProvenanceItem(page_no=1, bbox=box(308, 321, 220, 300), charspan=(0, 1)))
    write = fi.formula_writer("bk", str(path), page_offset=0, out_dir=str(out), doc=d)
    assert structured_markdown(d, formula=write).count("echo:formula") == 1


def test_a_picture_on_a_coloured_panel_does_not_grow_into_the_panel_text(tmp_path):
    """Research Methods p38: a QR code on a light-blue panel. The panel's colour is not ink, so the
    picture must not grow over the lines of text above and below it (they were cut in half)."""
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.draw_rect(pymupdf.Rect(50, 100, 550, 700), color=None, fill=(0.80, 0.87, 0.90))
    page.insert_text((80, 300), "Reading in print? Go to the link or scan this code with your phone:", fontsize=10)
    page.draw_rect(pymupdf.Rect(84, 314, 156, 386), color=None, fill=(1, 1, 1))  # the code's white margin
    page.draw_rect(pymupdf.Rect(90, 320, 150, 380), color=None, fill=(0, 0, 0))
    page.insert_text((80, 410), "Discussion: consider the following psychological claim.", fontsize=10)
    pdf = tmp_path / "panel.pdf"
    doc.save(str(pdf))
    lines = [(80, 291, 420, 300), (80, 401, 360, 410)]  # Docling's boxes for the two lines
    cut = fi._cut(str(pdf), 1, (92, 322, 148, 378), lines)  # Docling's box, inside the white margin
    assert cut is not None
    left, top, right, bottom = cut[1]
    assert top > 302 and bottom < 400  # neither text line is taken in
    assert right < 200  # nor the panel's width


def test_a_picture_keeps_clear_of_the_letter_tails_of_the_line_above(tmp_path):
    """Research Methods p38: the line above a QR code ends 6 pt over it; its g/p/y tails hang below
    Docling's box for the line, and the picture took them in (half a line at the top of the picture)."""
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.draw_rect(pymupdf.Rect(84, 294, 156, 372), color=None, fill=(1, 1, 1))  # the code's white margin
    page.insert_text((80, 300), "Reading in print? Go to the page, or simply copy the typed link", fontsize=10)
    page.draw_rect(pymupdf.Rect(90, 306, 150, 366), color=None, fill=(0, 0, 0))
    pdf = tmp_path / "tails.pdf"
    doc.save(str(pdf))
    line = (80, 292, 420, 300)  # Docling's box for the line: down to the baseline only
    cut = fi._cut(str(pdf), 1, (90, 306, 150, 366), [line])
    assert cut is not None
    assert cut[1][1] >= 303  # below the tails of g, p and y


def _figure_with_labels(tmp_path, background):
    """A chart on its own background with an axis label and a scale well outside Docling's tight box
    (Quantum p93), and no text line of the page beside it."""
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.draw_rect(pymupdf.Rect(100, 100, 500, 400), color=None, fill=background)
    page.draw_rect(pymupdf.Rect(180, 140, 420, 340), color=(0, 0, 0), fill=(0.6, 0.6, 0.6))
    page.insert_text((115, 250), "Qubits", fontsize=9)  # the axis label, 50 pt left of the box
    page.draw_rect(pymupdf.Rect(450, 140, 465, 340), color=None, fill=(0, 0, 0))  # the scale bar
    page.insert_text((250, 380), "Computation Steps", fontsize=9)
    pdf = tmp_path / "figure.pdf"
    doc.save(str(pdf))
    return str(pdf)


@pytest.mark.parametrize("background", [(1, 1, 1), (0.95, 0.92, 0.80)], ids=["white", "tinted"])
def test_a_figure_on_its_own_background_still_takes_in_its_labels(tmp_path, background):
    """The panel rule must not stop a tight box from growing over a figure's own background:
    with no text line of the page beside it, the background belongs to the figure."""
    pdf = _figure_with_labels(tmp_path, background)
    cut = fi._cut(pdf, 1, (180, 140, 420, 340), [(72, 430, 520, 440)])  # a paragraph well below
    assert cut is not None
    left, top, right, bottom = cut[1]
    assert left <= 116 and right >= 465 and bottom >= 380


def _two_page_table(tmp_path):
    doc = pymupdf.open()
    for n, rows in ((1, ("1. He makes a mistake      10-20", "7. When she has hurt him and apologizes and   10-40")),
                    (2, ("gives him the love he needs.", "8. She asks for his support    10-20"))):
        page = doc.new_page(width=600, height=800)
        y = 680 if n == 1 else 60
        for row in rows:
            page.insert_text((80, y), row, fontsize=12)
            y += 30
    path = tmp_path / "two_pages.pdf"
    doc.save(str(path))
    return str(path)


def _piece(page, top_from_top, bottom_from_top, kind=DocItemLabel.TEXT):
    d = DoclingDocument(name="t")
    box = BoundingBox(l=75, t=800 - top_from_top, r=520, b=800 - bottom_from_top, coord_origin=CoordOrigin.BOTTOMLEFT)
    d.add_text(label=kind, text="x", prov=ProvenanceItem(page_no=page, bbox=box, charspan=(0, 1)))
    return d.texts[0]


@pytest.mark.parametrize("kind", ["contents", "chart", "table"])
def test_a_table_running_on_to_the_next_page_is_one_picture(tmp_path, kind):
    """Mars p119-120 (user, 2026-12-22): item 7 starts at the foot of page 119 and ends at the top of page 120;
    shown as two pictures, its end looked like it belonged to the next part. The page pieces are stacked."""
    pdf = _two_page_table(tmp_path)
    write = fi.formula_writer("bk", pdf, page_offset=0, out_dir=str(tmp_path))
    blocks = write([_piece(1, 665, 720), _piece(2, 45, 100)], kind=kind)
    assert len(blocks) == 1
    name, got_kind = fi.parse_figure(blocks[0])
    assert got_kind == kind
    w, h = Image.open(tmp_path / name).size
    assert h >= (55 + 55) * fi.SCALE  # both pieces, one above the other
    assert [p for p, _box, _b in write.regions] == [1, 2]  # each page's area still known
    assert {b for _p, _box, b in write.regions} == {blocks[0]}


def test_figures_on_following_pages_stay_separate_pictures(tmp_path):
    pdf = _two_page_table(tmp_path)
    write = fi.formula_writer("bk", pdf, page_offset=0, out_dir=str(tmp_path))
    assert len(write([_piece(1, 665, 720), _piece(2, 45, 100)], kind="picture")) == 2
