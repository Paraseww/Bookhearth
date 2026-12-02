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


def test_a_piece_straddling_two_shown_equations_is_left_out(tmp_path):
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
    assert structured_markdown(d, formula=write).count("echo:formula") == 2
