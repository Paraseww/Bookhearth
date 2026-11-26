"""Page evidence: where each chapter word sits on the real page (generated scans, mocked TSV, generated PDFs)."""
import pymupdf
import pytest

from app.services.finding.align import text_words
from app.services.fixing import page_layout, pieces
from app.services.fixing.page_layout import body_size, chapter_layout, page_columns
from tests.test_fixing_pieces import DPI, LINES_A, PARA_1, PARA_2, _patch, _scan, _tsv


@pytest.fixture(autouse=True)
def _fresh_cache():
    for cache in (pieces._cache, pieces._dpi_cache, page_layout._cache):
        cache.clear()
    yield
    for cache in (pieces._cache, pieces._dpi_cache, page_layout._cache):
        cache.clear()


def test_scanned_words_get_tesseract_paragraphs(tmp_path, monkeypatch):
    path, lines = _scan(tmp_path, [LINES_A])
    _patch(monkeypatch, {1: _tsv(lines[0], pars={0: (1, 1), 1: (2, 1), 2: (2, 1)})})
    text = LINES_A[0] + "\n\n" + LINES_A[1] + " " + LINES_A[2]
    layout = chapter_layout(text, path, [1])
    assert len(layout) == len(text_words(text))
    assert all(w is not None and w.font is None for w in layout)
    first, second, third = layout[0], layout[6], layout[-1]
    assert first.para != second.para and second.para == third.para
    assert first.line != second.line and second.line != third.line
    # px -> pt: the first word's box
    left, top, width, height = lines[0][0][0][1]
    f = 72 / DPI
    assert first.box == pytest.approx((left * f, top * f, (left + width) * f, (top + height) * f))
    assert first.size == pytest.approx(height * f)
    assert first.page == 1 and first.para[0] == 1


def test_unmatched_word_is_none(tmp_path, monkeypatch):
    path, lines = _scan(tmp_path, [LINES_A])
    _patch(monkeypatch, {1: _tsv(lines[0])})
    text = "\n".join(LINES_A).replace("hummed", "zxqvw")
    words = text_words(text)
    layout = chapter_layout(text, path, [1])
    odd = [i for i, w in enumerate(words) if w.norm == "zxqvw"][0]
    assert layout[odd] is None
    assert sum(w is None for w in layout) == 1


def test_edge_lines_marked(tmp_path, monkeypatch):
    path, lines = _scan(tmp_path, [LINES_A])
    _patch(monkeypatch, {1: _tsv(lines[0])})
    text = "\n".join(LINES_A)
    layout = chapter_layout(text, path, [1])
    assert [w.edge for w in layout[:1]] == [True] and layout[-1].edge is True
    middle = [w for w, tw in zip(layout, text_words(text), strict=True) if tw.norm == "hummed"][0]
    assert middle.edge is False


def _text_pdf(tmp_path, pages, indent_first=False):
    doc = pymupdf.open()
    for items in pages:
        page = doc.new_page()
        y, first = 100, True
        for item in items:
            if item is None:
                y += 30
                first = True
                continue
            x = 72 + (14 if indent_first and first else 0)
            page.insert_text((x, y), item, fontsize=12, fontname="helv")
            first = False
            y += 16
    path = tmp_path / "text.pdf"
    doc.save(str(path))
    return str(path)


def test_pdf_words_grouped_into_paragraphs(tmp_path):
    path = _text_pdf(tmp_path, [PARA_1 + [None] + PARA_2], indent_first=True)
    text = " ".join(PARA_1) + "\n\n" + " ".join(PARA_2)
    layout = chapter_layout(text, path, [1])
    assert all(w is not None for w in layout)
    n1 = len(" ".join(PARA_1).split())
    assert {w.para for w in layout[:n1]} == {layout[0].para}  # indented first line stays in its paragraph
    assert {w.para for w in layout[n1:]} == {layout[n1].para}
    assert layout[0].para != layout[n1].para
    assert len({w.line for w in layout[:n1]}) == 3
    assert layout[0].font and "elv" in layout[0].font
    assert layout[0].size == pytest.approx(12, abs=0.5) and layout[0].edge is True
    assert layout[n1].edge is False and layout[-1].edge is True
    assert layout[0].box[0] < layout[0].box[2] and layout[0].box[1] < layout[-1].box[1]


def test_page_columns_and_body_size(tmp_path):
    path = _text_pdf(tmp_path, [PARA_1 + [None] + PARA_2])
    text = " ".join(PARA_1) + "\n\n" + " ".join(PARA_2)
    layout = chapter_layout(text, path, [1])
    left, right = page_columns(layout, 1)
    assert left == pytest.approx(72, abs=2) and 150 < right < 400
    assert body_size(layout) == pytest.approx(layout[0].line_size, rel=0.12)
    assert page_columns(layout, 9) == (0.0, 0.0)
    assert body_size([None]) == 0.0


def test_line_size_same_for_words_with_and_without_ascenders(tmp_path):
    path = _text_pdf(tmp_path, [["an ox is the lazy dog", "a nun can jump to the hill"]])
    text = "an ox is the lazy dog a nun can jump to the hill"
    layout = chapter_layout(text, path, [1])
    by_norm = {tw.norm: w for tw, w in zip(text_words(text), layout, strict=True)}
    first = [w for w in layout[:6]]
    assert len({w.line_size for w in first}) == 1 and first[0].line_size >= by_norm["the"].size
    assert body_size(layout) == pytest.approx(first[0].line_size, rel=0.12)


def test_line_size_same_without_descenders(tmp_path):
    path = _text_pdf(tmp_path, [["the yoga gym", "the man on"]])
    text = "the yoga gym the man on"
    layout = chapter_layout(text, path, [1])
    assert all(w is not None for w in layout)
    assert {w.line_size for w in layout} == {layout[0].line_size}
    assert layout[0].line_size == pytest.approx(12, abs=0.5)


def _scaled_pdf(tmp_path, lines):
    """Text written at font size 1 and scaled up by the page's matrix, as some books are made."""
    doc = pymupdf.open()
    page = doc.new_page()
    y = 100
    for text, size in lines:
        page.insert_text((72, y), text, fontsize=1, fontname="helv", morph=(pymupdf.Point(72, y), pymupdf.Matrix(size, size)))
        y += size * 1.6
    path = tmp_path / "scaled.pdf"
    doc.save(str(path))
    return str(path)


def test_size_follows_the_text_matrix(tmp_path):
    path = _scaled_pdf(tmp_path, [("A Big Title", 18), ("the body text runs on here", 12), ("and more body text here", 12)])
    text = "## A Big Title\n\nthe body text runs on here and more body text here"
    layout = chapter_layout(text, path, [1])
    assert all(w is not None for w in layout)
    assert layout[0].size == pytest.approx(18, abs=0.5)
    assert layout[3].size == pytest.approx(12, abs=0.5)
    assert body_size(layout) == pytest.approx(12, abs=0.5)
