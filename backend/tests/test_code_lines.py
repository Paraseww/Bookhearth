"""Code samples keep their lines and indentation. Docling joins a code block's lines with spaces
(Think Python p114: '>>> t = [...] >>> t[1:3] [...]' in one line); the PDF's own letters still sit on
their lines, so the lines and their indentation are taken from there."""
import pymupdf
from docling_core.types.doc import BoundingBox, CoordOrigin, DoclingDocument, ProvenanceItem, Size

from app.services.docling_export import structured_markdown
from app.services.docling_service import _pdf_code_in

CODE = ["def double(x):", "    if x > 0:", "        return 2 * x", "    return 0", ">>> double(3)", "6"]


def _pdf(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    for n, line in enumerate(CODE):
        page.insert_text((72, 100 + 14 * n), line, fontname="cour", fontsize=10)
    path = tmp_path / "code.pdf"
    doc.save(str(path))
    return str(path)


def _doc(text):
    doc = DoclingDocument(name="t")
    doc.add_page(page_no=1, size=Size(width=600, height=800))
    box = BoundingBox(l=70, t=800 - 90, r=300, b=800 - 175, coord_origin=CoordOrigin.BOTTOMLEFT)
    doc.add_code(text=text, prov=ProvenanceItem(page_no=1, bbox=box, charspan=(0, len(text))))
    return doc


def test_code_keeps_its_lines_and_indentation(tmp_path):
    pdf = _pdf(tmp_path)
    md = structured_markdown(_doc(" ".join(c.strip() for c in CODE)), code_in=_pdf_code_in(pdf, 0))
    assert md == "```\n" + "\n".join(CODE) + "\n```"


def test_code_whose_words_differ_from_the_page_keeps_doclings_text(tmp_path):
    """A box that does not hold the same words (a wrong box, a scan): Docling's text stays."""
    pdf = _pdf(tmp_path)
    md = structured_markdown(_doc("print('hello')"), code_in=_pdf_code_in(pdf, 0))
    assert md == "```\nprint('hello')\n```"


def test_extra_spaces_docling_adds_before_commas_still_match(tmp_path):
    pdf = _pdf(tmp_path)
    text = " ".join(c.strip() for c in CODE).replace("*", " * ")
    md = structured_markdown(_doc(text), code_in=_pdf_code_in(pdf, 0))
    assert md == "```\n" + "\n".join(CODE) + "\n```"


def test_code_in_an_ordinary_font_keeps_doclings_text(tmp_path):
    """Letters of different widths (not a code font): spaces could not be told from wide letters."""
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    for n, line in enumerate(CODE):
        page.insert_text((72, 100 + 14 * n), line, fontname="helv", fontsize=10)
    path = tmp_path / "plain.pdf"
    doc.save(str(path))
    text = " ".join(c.strip() for c in CODE)
    assert structured_markdown(_doc(text), code_in=_pdf_code_in(str(path), 0)) == f"```\n{text}\n```"


def test_an_ordinary_line_inside_the_code_box_keeps_its_word_spaces(tmp_path):
    """Think Python p41 (docling-parse): 'Here is an example:' in the book's font, read into the code
    box above 'def print_lyrics():'. Spaced as code it became 'H ereisan exam ple:'."""
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 86), "Here is an example:", fontname="tiro", fontsize=10)
    for n, line in enumerate(CODE):
        page.insert_text((72, 100 + 14 * n), line, fontname="cour", fontsize=10)
    path = tmp_path / "mixed.pdf"
    doc.save(str(path))
    d = DoclingDocument(name="t")
    d.add_page(page_no=1, size=Size(width=600, height=800))
    text = "Here is an example: " + " ".join(c.strip() for c in CODE)
    box = BoundingBox(l=70, t=800 - 76, r=300, b=800 - 175, coord_origin=CoordOrigin.BOTTOMLEFT)
    d.add_code(text=text, prov=ProvenanceItem(page_no=1, bbox=box, charspan=(0, len(text))))
    md = structured_markdown(d, code_in=_pdf_code_in(str(path), 0))
    assert md == "```\nHere is an example:\n" + "\n".join(CODE) + "\n```"
