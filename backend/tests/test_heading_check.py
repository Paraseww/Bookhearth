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


def test_page_header_repeating_a_heading_nearby_is_dropped(tmp_path, pdf):
    """Think Python: each page's header names its section ("8.4. String slices  73"), so a short section's
    header is on one page only. It repeats the real heading close by, so it is a running header, not a
    second heading ("## 8.4. String slices" then "## 8.4 String slices")."""
    pages = _new(pdf, 3)
    pages[0].body().line("8.4 String slices", DocItemLabel.SECTION_HEADER, font=BOLD, size=14).body()
    pages[1].line("8.4. String slices   73", DocItemLabel.PAGE_HEADER, centred=True, y=50).body()
    pages[2].body()
    md = _markdown(*build(tmp_path, pages))
    assert md.count("String slices") == 1
    assert "## 8.4 String slices" in md


def test_centred_short_text_mid_page_stays_text(tmp_path, pdf):
    """Docling's text label on a centred short line is kept: in Think Python these are code lines
    (">>> os.path.isdir('memo.txt')", "True"), in BERT the authors. Only a title Docling joined to the
    next page's paragraph is split back off (split_titles)."""
    (p,) = _new(pdf)
    p.body().line("Google AI Language", DocItemLabel.TEXT, centred=True).body()
    assert "## Google" not in _markdown(*build(tmp_path, [p]))


def test_centred_sentence_read_as_text_stays_text(tmp_path, pdf):
    (p,) = _new(pdf)
    p.body().line("We all forget things now and then.", DocItemLabel.TEXT, centred=True).body()
    md = _markdown(*build(tmp_path, [p]))
    assert "## We all" not in md and "We all forget things now and then." in md


def test_centred_two_line_text_stays_text(tmp_path, pdf):
    """A centred piece of two lines (a verse, an address) is not a one-line title."""
    (p,) = _new(pdf)
    p.body()
    top = p.y
    p.line("Roses are red and violets blue", centred=True).line("Sugar is sweet and so are you", centred=True)
    _first, _second = p.items[-2], p.items[-1]
    box = BoundingBox(l=min(_first[2].l, _second[2].l), t=_first[2].t, r=max(_first[2].r, _second[2].r),
                      b=_second[2].b, coord_origin=CoordOrigin.BOTTOMLEFT)
    p.items[-2:] = [(DocItemLabel.TEXT, "Roses are red and violets blue Sugar is sweet and so are you", box)]
    assert top < p.y
    assert "## Roses" not in _markdown(*build(tmp_path, [p]))


def test_short_left_aligned_text_stays_text(tmp_path, pdf):
    (p,) = _new(pdf)
    p.body().line("A Love Letter About Forgetfulness", DocItemLabel.TEXT).body()
    assert "## A Love Letter" not in _markdown(*build(tmp_path, [p]))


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


# --- pages with some scrambled pieces ------------------------------------


class _FakePdf:
    """Stands in for the PDF reader: letters of page 1 with a scrambled run."""

    def __init__(self, chars):
        self._chars = chars

    def chars(self, page_no):
        return self._chars if page_no == 1 else None

    def top_lines(self, page_no):
        return []


def _letters(text, x, y, bad=False):
    from app.services.heading_check import _Char

    out = []
    for n, ch in enumerate(text):
        if ch != " ":
            out.append(_Char(x + n * 6, y, x + n * 6 + 6, y + 11, 11.0, "Body", ch, bad))
    return out


def test_page_with_a_scrambled_piece_still_checks_its_clean_headings():
    """Page 132: one scrambled bullet must not stop the check of 'Dear Paul,'."""
    from app.services.heading_check import _label_fixes

    doc = DoclingDocument(name="t")
    doc.add_page(page_no=1, size=Size(width=W, height=H))

    def box(y, width):
        return BoundingBox(l=71, t=y + 12, r=72 + width, b=y - 1, coord_origin=CoordOrigin.BOTTOMLEFT)

    chars = []
    for y in (700, 680, 660):
        line = "When we are upset it is hard to talk in a loving way with the people"
        chars += _letters(line, 72, y)
        doc.add_text(label=DocItemLabel.TEXT, text=line, prov=ProvenanceItem(page_no=1, bbox=box(y, 6 * len(line)), charspan=(0, 1)))
    chars += _letters("Dear Paul,", 72, 600)
    dear = doc.add_heading(text="Dear Paul,", prov=ProvenanceItem(page_no=1, bbox=box(600, 60), charspan=(0, 1)))
    chars += _letters("xx garbled xx", 72, 560, bad=True)
    garbled = doc.add_heading(text="xx garbled xx", prov=ProvenanceItem(page_no=1, bbox=box(560, 80), charspan=(0, 1)))

    fixes = _label_fixes(doc, _FakePdf(chars), 0)
    assert fixes.get(dear.self_ref) == DocItemLabel.TEXT
    assert garbled.self_ref not in fixes  # its letters can't be trusted: Docling's guess stands


def _joined_across_pages(tmp_path, pdf, title, centred=True):
    """Page 1 ends with ``title``; page 2 starts with a paragraph. Docling joined them into one text
    item with a box on each page (it joins text over a page break when the first part has no full stop)."""
    p1, p2 = _new(pdf, 2)
    p1.body().line(title, DocItemLabel.TEXT, centred=centred)
    p2.line("When Tom napped longer than he had planned, his wife was furious.", DocItemLabel.TEXT, y=90)
    path, doc = build(tmp_path, [p1, p2])
    first, second = doc.texts[-2], doc.texts[-1]
    rest = second.text
    joined = f"{title} {rest}"
    first.text = first.orig = joined
    first.prov[0].charspan = (0, len(title))
    first.prov.append(ProvenanceItem(page_no=2, bbox=second.prov[0].bbox, charspan=(len(title) + 1, len(joined))))
    doc.delete_items(node_items=[second])
    return path, doc


def test_title_docling_joined_to_the_next_pages_paragraph_is_split_back(tmp_path, pdf):
    """Mars p126-127 (Windows reader): "A Love Letter About Forgetfulness" ends page 126 and was joined
    to page 127's first paragraph."""
    from app.services.heading_check import split_titles

    path, doc = _joined_across_pages(tmp_path, pdf, "A Love Letter About Forgetfulness")
    assert split_titles(doc, path) == 1
    blocks = [b for b in _markdown(path, doc).split("\n\n") if b.strip()]
    i = blocks.index("## A Love Letter About Forgetfulness")
    assert blocks[i + 1] == "When Tom napped longer than he had planned, his wife was furious."


def test_left_aligned_line_joined_over_a_page_break_stays_joined(tmp_path, pdf):
    """An ordinary sentence running over the page break is one paragraph."""
    from app.services.heading_check import split_titles

    path, doc = _joined_across_pages(tmp_path, pdf, "and so the story goes on", centred=False)
    assert split_titles(doc, path) == 0
    assert "## and so" not in _markdown(path, doc)


def test_code_line_joined_over_a_page_break_is_not_split(tmp_path, pdf):
    from app.services.heading_check import split_titles

    path, doc = _joined_across_pages(tmp_path, pdf, ">>> os.path.isdir('memo.txt')")
    assert split_titles(doc, path) == 0


def test_one_word_joined_over_a_page_break_is_not_split(tmp_path, pdf):
    """Think Python p140: a code result 'True' ends the page and Docling joined it to the next page's
    paragraph; one word is never taken for a title."""
    from app.services.heading_check import split_titles

    path, doc = _joined_across_pages(tmp_path, pdf, "True")
    assert split_titles(doc, path) == 0
