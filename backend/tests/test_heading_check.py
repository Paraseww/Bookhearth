"""Docling's heading and page-header guesses checked against the PDF's own fonts and positions.

Docling never sees fonts: it guesses "heading" from a line's shape, so a short
left-aligned line in body type can come out as a heading, and a one-off line at
the top of a page as a running header. These tests build small PDFs with
pymupdf and Docling documents whose boxes match the lines on them.
"""
import pymupdf as fitz
import pytest
from docling_core.types.doc import (
    BoundingBox,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
)

from app.services.docling_export import structured_markdown
from app.services.heading_check import label_fixes

W, H = 595, 842
LEFT = 72
BODY = "tiro"  # Times-Roman
BOLD = "tibo"  # Times-Bold
BODY_LINES = [
    "When we are upset it is hard to talk in a loving way with the people we love,",
    "because the feelings we have about the other person get in the way of what we",
    "want to say, and soon a calm talk turns into a fight that neither of us wanted.",
    "Writing our feelings down first gives them room, and the anger soon gets less.",
]


class Page:
    """One PDF page and the Docling items on it."""

    def __init__(self, pdf: "fitz.Document", no: int):
        self.pdf = pdf
        self.page = pdf.new_page(width=W, height=H)
        self.no = no
        self.y = 90.0
        self.items = []  # (label, text, bbox)

    def line(self, text, label=DocItemLabel.TEXT, font=BODY, size=11.0, centred=False, y=None):
        width = fitz.get_text_length(text, fontname=font, fontsize=size)
        x = (W - width) / 2 if centred else LEFT
        y = self.y if y is None else y
        self.pdf[self.no - 1].insert_text((x, y), text, fontname=font, fontsize=size)
        bbox = BoundingBox(
            l=x - 1, t=H - (y - size) + 1, r=x + width + 1, b=H - (y + size * 0.3) - 1,
            coord_origin=CoordOrigin.BOTTOMLEFT,
        )
        self.items.append((label, text, bbox))
        self.y = y + size * 1.6
        return self

    def body(self):
        for text in BODY_LINES:
            self.line(text)
        return self


def build(tmp_path, pages):
    """Saves the PDF and returns (path, Docling document) for ``pages``."""
    doc = DoclingDocument(name="t")
    for p in pages:
        doc.add_page(page_no=p.no, size=Size(width=W, height=H))
    for p in pages:
        for label, text, bbox in p.items:
            prov = ProvenanceItem(page_no=p.no, bbox=bbox, charspan=(0, len(text)))
            if label == DocItemLabel.SECTION_HEADER:
                doc.add_heading(text=text, prov=prov)
            else:
                doc.add_text(label=label, text=text, prov=prov)
    path = tmp_path / "book.pdf"
    pages[0].pdf.save(str(path))
    return str(path), doc


@pytest.fixture
def pdf():
    d = fitz.open()
    yield d
    d.close()


def _new(pdf, count=1):
    return [Page(pdf, n + 1) for n in range(count)]


def _markdown(path, doc):
    return structured_markdown(doc, label_fixes(doc, path))


# --- headings -------------------------------------------------------------


def test_left_aligned_body_type_heading_becomes_text(tmp_path, pdf):
    (p,) = _new(pdf)
    p.body().line("2. For Sadness", DocItemLabel.SECTION_HEADER).body()
    md = _markdown(*build(tmp_path, [p]))
    assert "## 2. For Sadness" not in md
    assert "\n\n2. For Sadness\n\n" in md


def test_centred_heading_in_body_type_stays(tmp_path, pdf):
    (p,) = _new(pdf)
    p.body().line("A Love Letter About Forgetfulness", DocItemLabel.SECTION_HEADER, centred=True).body()
    assert "## A Love Letter About Forgetfulness" in _markdown(*build(tmp_path, [p]))


def test_bigger_heading_stays(tmp_path, pdf):
    (p,) = _new(pdf)
    p.body().line("Getting Started", DocItemLabel.SECTION_HEADER, size=16).body()
    assert "## Getting Started" in _markdown(*build(tmp_path, [p]))


def test_bold_heading_in_regular_body_stays(tmp_path, pdf):
    (p,) = _new(pdf)
    p.body().line("Getting Started", DocItemLabel.SECTION_HEADER, font=BOLD).body()
    assert "## Getting Started" in _markdown(*build(tmp_path, [p]))


def test_all_caps_heading_stays(tmp_path, pdf):
    (p,) = _new(pdf)
    p.body().line("MINI LOVE LETTERS", DocItemLabel.SECTION_HEADER).body()
    assert "## MINI LOVE LETTERS" in _markdown(*build(tmp_path, [p]))


def test_heading_without_stored_text_is_left_alone(tmp_path, pdf):
    """A scanned page has no letters to measure: Docling's guess stands."""
    (p,) = _new(pdf)
    p.body()
    path, doc = build(tmp_path, [p])
    box = BoundingBox(l=LEFT, t=200, r=300, b=188, coord_origin=CoordOrigin.BOTTOMLEFT)
    doc.add_heading(text="Ghost Heading", prov=ProvenanceItem(page_no=1, bbox=box, charspan=(0, 13)))
    assert "## Ghost Heading" in _markdown(path, doc)


def test_missing_pdf_changes_nothing(tmp_path, pdf):
    (p,) = _new(pdf)
    p.body().line("2. For Sadness", DocItemLabel.SECTION_HEADER)
    _, doc = build(tmp_path, [p])
    assert label_fixes(doc, str(tmp_path / "missing.pdf")) == {}


# --- page headers ---------------------------------------------------------


def test_running_header_repeated_on_other_pages_is_dropped(tmp_path, pdf):
    pages = _new(pdf, 3)
    for p in pages:
        p.line("Men Are from Mars", DocItemLabel.PAGE_HEADER, y=50).body()
    md = _markdown(*build(tmp_path, pages))
    assert "Men Are from Mars" not in md


def test_one_off_line_at_page_top_is_kept(tmp_path, pdf):
    pages = _new(pdf, 3)
    pages[0].body()
    pages[1].line("A Love Letter", DocItemLabel.PAGE_HEADER, y=50).body()
    pages[2].body()
    md = _markdown(*build(tmp_path, pages))
    assert "\n\nA Love Letter\n\n" in md


def test_one_off_centred_line_at_page_top_is_a_heading(tmp_path, pdf):
    pages = _new(pdf, 2)
    pages[0].body()
    pages[1].line("MINI LOVE LETTERS", DocItemLabel.PAGE_HEADER, centred=True, y=50).body()
    assert "## MINI LOVE LETTERS" in _markdown(*build(tmp_path, pages))


def test_page_number_header_is_dropped(tmp_path, pdf):
    pages = _new(pdf, 2)
    pages[0].body()
    pages[1].line("126", DocItemLabel.PAGE_HEADER, y=50).body()
    assert "126" not in _markdown(*build(tmp_path, pages))


def test_running_header_with_page_number_is_dropped(tmp_path, pdf):
    pages = _new(pdf, 3)
    for n, p in enumerate(pages):
        p.line(f"{40 + n}   How to Communicate", DocItemLabel.PAGE_HEADER, y=50).body()
    assert "How to Communicate" not in _markdown(*build(tmp_path, pages))


def test_heading_with_one_italic_word_is_not_a_heading(tmp_path, pdf):
    """'2. For *Sadness*': emphasis on a word does not make the line a heading."""
    (p,) = _new(pdf)
    p.body()
    y = p.y
    p.line("2. For ", DocItemLabel.TEXT, y=y)
    x = LEFT + fitz.get_text_length("2. For ", fontname=BODY, fontsize=11)
    pdf[0].insert_text((x, y), "Sadness", fontname="tiit", fontsize=11)
    p.items.pop()
    width = fitz.get_text_length("2. For Sadness", fontname=BODY, fontsize=11)
    box = BoundingBox(l=LEFT - 1, t=H - (y - 11) + 1, r=LEFT + width + 1, b=H - (y + 3.3) - 1,
                      coord_origin=CoordOrigin.BOTTOMLEFT)
    p.items.append((DocItemLabel.SECTION_HEADER, "2. For Sadness", box))
    p.body()
    md = _markdown(*build(tmp_path, [p]))
    assert "## 2. For Sadness" not in md


def test_page_numbers_shifted_by_joining_are_mapped_back(tmp_path, pdf):
    """A chapter read in pieces is joined with pages renumbered from 1."""
    pages = _new(pdf, 3)
    pages[0].body()
    pages[1].body()
    pages[2].body().line("2. For Sadness", DocItemLabel.SECTION_HEADER).body()
    # The Docling document holds only PDF page 3, numbered as page 1.
    path, doc = build(tmp_path, [pages[2]])
    for item, _ in doc.iterate_items():
        item.prov[0].page_no = 1
    doc.pages = {1: doc.pages[3]}
    doc.pages[1].page_no = 1
    assert label_fixes(doc, path) != label_fixes(doc, path, page_offset=2)
    assert "## 2. For Sadness" not in structured_markdown(doc, label_fixes(doc, path, page_offset=2))
