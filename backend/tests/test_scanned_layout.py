"""Chapter detection for scanned books: find section openings by layout, OCR only those."""
from pathlib import Path

import pytest
from PIL import Image

from app.services.scanned_layout import TextLine, group_lines, section_start_pages

LEFT, RIGHT = 40.0, 400.0  # the text column
LINE_H = 13.0


def _body_lines(start_top: float = 30.0, n: int = 30):
    """A page of ordinary text: full-width lines, a short last line."""
    lines = [TextLine(start_top + i * 20, start_top + i * 20 + LINE_H, LEFT, RIGHT) for i in range(n)]
    last = lines[-1]
    lines[-1] = TextLine(last.top, last.bottom, LEFT, 180.0)
    return lines


def _book(**special):
    """Twenty body pages; ``special`` replaces some pages' lines."""
    layouts = {p: _body_lines() for p in range(1, 21)}
    for key, lines in special.items():
        layouts[int(key[1:])] = lines
    return layouts


# ---------------------------------------------------------------------------
# group_lines
# ---------------------------------------------------------------------------
def test_group_lines_merges_boxes_on_the_same_line():
    boxes = [
        (50.0, 63.0, 200.0, 300.0),   # (top, bottom, left, right), right half of line 2
        (10.0, 23.0, 40.0, 400.0),    # line 1
        (51.0, 64.0, 40.0, 190.0),    # left half of line 2
    ]
    assert group_lines(boxes) == [
        TextLine(10.0, 23.0, 40.0, 400.0),
        TextLine(50.0, 64.0, 40.0, 300.0),
    ]


def test_group_lines_keeps_separate_lines_apart():
    boxes = [(10.0, 23.0, 40.0, 400.0), (30.0, 43.0, 40.0, 400.0)]
    assert len(group_lines(boxes)) == 2


# ---------------------------------------------------------------------------
# section_start_pages
# ---------------------------------------------------------------------------
def test_body_pages_are_not_section_starts():
    assert section_start_pages(_book()) == {}


def test_big_heading_at_top_is_a_section_start():
    page = [TextLine(34, 56, LEFT, 140)] + _body_lines(start_top=80, n=25)  # "Chapter 1", 22 px tall
    assert section_start_pages(_book(p17=page)) == {17: "big"}


def test_short_centred_line_at_top_is_a_section_start():
    centre = (LEFT + RIGHT) / 2
    page = [TextLine(33, 46, centre - 40, centre + 40)] + _body_lines(start_top=70, n=25)  # "Introduction"
    assert section_start_pages(_book(p18=page)) == {18: "centred"}


def test_small_label_then_centred_title_is_a_section_start():
    centre = (LEFT + RIGHT) / 2
    page = [
        TextLine(32, 45, LEFT, 100),                        # "Chapter 12", small, left
        TextLine(60, 73, centre - 50, centre + 50),         # "How to Ask for"
        TextLine(76, 89, centre - 60, centre + 60),         # "Support and Get It"
    ] + _body_lines(start_top=110, n=25)
    assert section_start_pages(_book(p19=page)) == {19: "centred"}


def test_paragraph_tail_at_top_is_not_a_section_start():
    page = [TextLine(30, 43, LEFT, 150)] + _body_lines(start_top=50, n=29)  # end of a sentence from the page before
    assert section_start_pages(_book(p17=page)) == {}


def test_centred_line_further_down_is_ignored():
    centre = (LEFT + RIGHT) / 2
    page = _body_lines(n=10) + [TextLine(240, 253, centre - 50, centre + 50)] + _body_lines(start_top=260, n=10)
    assert section_start_pages(_book(p17=page)) == {}


def test_contents_page_in_front_matter():
    page = [TextLine(30 + i * 20, 43 + i * 20, LEFT, 200 + (i % 3) * 10) for i in range(12)]
    assert section_start_pages(_book(p2=page)) == {2: "contents"}


def test_sparse_front_page_with_full_width_entries_is_contents():
    # "Chapter 1: Title ........ 11": title and page number merge into one full-width line,
    # but a contents page has far fewer lines than a page of text.
    page = [TextLine(30 + i * 40, 43 + i * 40, LEFT, RIGHT) for i in range(12)]
    assert section_start_pages(_book(p2=page)) == {2: "contents"}


def test_dense_front_page_is_not_contents():
    assert section_start_pages(_book(p2=_body_lines(n=30))) == {}


def test_contents_like_page_after_front_matter_is_ignored():
    page = [TextLine(30 + i * 20, 43 + i * 20, LEFT, 200 + (i % 3) * 10) for i in range(12)]
    assert section_start_pages(_book(p17=page), front_limit=15) == {}


def test_empty_pages_are_ignored():
    assert section_start_pages(_book(p5=[])) == {}


def test_no_layouts():
    assert section_start_pages({}) == {}


# ---------------------------------------------------------------------------
# PdfService: a scanned book gets chapters, not 15-page blocks
# ---------------------------------------------------------------------------
BODY = ["Some ordinary sentence that runs across the whole width of the printed page here."] * 3
CHAPTER_PAGES = {1: ["Contents"], 3: ["Chapter 1", "Beginnings"], 9: ["Chapter 2", "Middles"],
                 17: ["Chapter 3", "Endings"]}


def _scanned_pdf(path: Path, pages: int = 20) -> str:
    images = [Image.new("L", (200, 280), color=255) for _ in range(pages)]
    for img in images:
        img.paste(0, (20, 20, 180, 30))  # some ink, so the page holds a picture
    images[0].save(path, save_all=True, append_images=images[1:])
    return str(path)


@pytest.fixture
def pdf_service(tmp_path):
    from app.services.pdf_service import PDFService

    return PDFService(storage_dir=str(tmp_path))


def _fake_ocr(calls):
    def fake(pdf_path, pages):
        calls.append(list(pages))
        return {p: CHAPTER_PAGES.get(p, BODY if p != 1 else []) for p in pages}
    return fake


def test_scanned_book_gets_chapters_from_ocr(pdf_service, tmp_path, monkeypatch):
    from app.services import pdf_service as ps

    calls = []
    monkeypatch.setattr(ps, "ocr_section_lines", _fake_ocr(calls))
    meta, chapters = pdf_service.extract_book(_scanned_pdf(tmp_path / "scan.pdf"), "scan.pdf")

    assert calls == [list(range(1, 21))]
    assert meta.structure_method == "headings"
    titles = [ch.title for ch in chapters if ch.kind == "chapter"]
    assert titles == ["Chapter 1: Beginnings", "Chapter 2: Middles", "Chapter 3: Endings"]
    assert [ch.start_page for ch in chapters if ch.kind == "chapter"] == [3, 9, 17]


def test_scanned_word_counts_stay_estimates(pdf_service, tmp_path, monkeypatch):
    from app.services import pdf_service as ps

    monkeypatch.setattr(ps, "ocr_section_lines", _fake_ocr([]))
    _, chapters = pdf_service.extract_book(_scanned_pdf(tmp_path / "scan.pdf"), "scan.pdf")

    first = next(ch for ch in chapters if ch.title.startswith("Chapter 1"))
    # OCR read only the page tops; counting those words would make a 6-page chapter look tiny.
    assert first.word_count == (first.end_page - first.start_page + 1) * 280


def test_ocr_failure_falls_back_to_page_blocks(pdf_service, tmp_path, monkeypatch):
    from app.services import pdf_service as ps

    monkeypatch.setattr(ps, "ocr_section_lines", lambda pdf_path, pages: {})
    meta, _ = pdf_service.extract_book(_scanned_pdf(tmp_path / "scan.pdf"), "scan.pdf")
    assert meta.structure_method == "page-blocks"


def test_text_pdf_never_runs_ocr(pdf_service, sample_pdf, monkeypatch):
    from app.services import pdf_service as ps

    def boom(*a, **k):
        raise AssertionError("a PDF with a text layer must not be OCR'd")

    monkeypatch.setattr(ps, "ocr_section_lines", boom)
    pdf_service.extract_book(sample_pdf, "sample_book.pdf")


def test_structure_version_bumped_for_scanned_detection():
    from app.services.pdf_service import STRUCTURE_VERSION

    assert STRUCTURE_VERSION >= 3
