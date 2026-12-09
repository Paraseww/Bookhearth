"""Echo's pypdfium2 reader for Docling: a line pdfium joins across a wide gap is split, as docling-parse does."""
import pytest

pymupdf = pytest.importorskip("pymupdf")  # only makes the test files


def _pdf(tmp_path, runs, rotate=0, size=(612, 792)):
    """One page; each run is raw TJ content ``(x, y, tj)`` in one text object."""
    doc = pymupdf.open()
    page = doc.new_page(width=size[0], height=size[1])
    page.insert_text((131, 200), "Body text of the page goes here.", fontsize=10)
    font = page.get_fonts()[0][4]
    xref = page.get_contents()[0]
    extra = "".join(f"\nBT /{font} 9 Tf {x} {y} Td {tj} TJ ET\n" for x, y, tj in runs)
    doc.update_stream(xref, doc.xref_stream(xref) + extra.encode())
    if rotate:
        page.set_rotation(rotate)
    path = tmp_path / "page.pdf"
    doc.save(str(path))
    return path


def _cells(path):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.document import InputDocument

    from app.services.pdfium_reader import EchoPdfiumBackend

    in_doc = InputDocument(path_or_stream=path, format=InputFormat.PDF, backend=EchoPdfiumBackend)
    backend = EchoPdfiumBackend(in_doc=in_doc, path_or_stream=path)
    try:
        page = backend.load_page(0)
        return [c.text.strip() for c in page.get_text_cells()]
    finally:
        backend.unload()


def test_header_and_page_number_become_two_cells(tmp_path):
    cells = _cells(_pdf(tmp_path, [(130, 720, "[(2.4. Script mode) -35000 (11)]")]))
    assert "2.4. Script mode" in cells
    assert "11" in cells
    assert not any("Script mode" in c and "11" in c for c in cells)


def test_two_chart_columns_become_two_cells(tmp_path):
    cells = _cells(_pdf(tmp_path, [(100, 600, "[(Men need to feel) -20000 (Women need to feel)]")]))
    assert "Men need to feel" in cells
    assert "Women need to feel" in cells


def test_ordinary_line_stays_one_cell(tmp_path):
    cells = _cells(_pdf(tmp_path, [(100, 600, "[(A normal) -300 (line with) -250 (word gaps.)]")]))
    assert "Body text of the page goes here." in cells
    assert any(c.replace("  ", " ") == "A normal line with word gaps." for c in cells), cells


def test_rotated_page_still_splits(tmp_path):
    cells = _cells(_pdf(tmp_path, [(130, 720, "[(2.4. Script mode) -35000 (11)]")], rotate=90))
    assert not any("Script mode" in c and "11" in c for c in cells), cells


@pytest.mark.parametrize("rise", ["-1", "-3"])
def test_lowered_comma_stays_with_its_word(tmp_path, rise):
    cells = _cells(_pdf(tmp_path, [(100, 600, f"[(Here)] TJ {rise} Ts [(,)] TJ 0 Ts [( it becomes clear)]")]))
    joined = " ".join(cells)
    assert "Here," in joined, cells
    assert "Here ," not in joined and "," not in cells, cells


def test_subscript_stays_with_its_letter(tmp_path):
    cells = _cells(_pdf(tmp_path, [(100, 600, "[(state q)] TJ -3 Ts [(1)] TJ 0 Ts [( of the register)]")]))
    assert any("q1" in c for c in cells), cells
    assert "1" not in cells, cells


def test_next_line_is_never_attached(tmp_path):
    cells = _cells(_pdf(tmp_path, [(100, 600, "[(First line)]"), (100, 588, "[(second line)]")]))
    assert "First line" in cells and "second line" in cells, cells


def _page(path):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.document import InputDocument

    from app.services.pdfium_reader import EchoPdfiumBackend

    in_doc = InputDocument(path_or_stream=path, format=InputFormat.PDF, backend=EchoPdfiumBackend)
    return EchoPdfiumBackend(in_doc=in_doc, path_or_stream=path).load_page(0)


def test_page_picture_size_matches_docling_parse(tmp_path):
    """Drawn at the asked scale like docling-parse (not drawn larger and shrunk), so Docling's layout
    model sees the same picture size and labels the page the same way."""
    import math

    path = _pdf(tmp_path, [(130, 720, "[(2.4. Script mode) -35000 (11)]")], size=(595.44, 841.68))
    page = _page(path)
    size = page.get_size()
    for scale in (1.0, 2.0):
        img = page.get_page_image(scale=scale)
        assert img.size == (math.ceil(size.width * scale), math.ceil(size.height * scale))


def test_page_picture_is_drawn_large_and_shrunk_by_averaging(tmp_path, monkeypatch):
    """Drawn at 4x and shrunk by averaging, the picture is closest to docling-parse's, and Docling's
    layout model labels pages the same (a scanned book's "Chapter 3", Mars p81's title and chart)."""
    import pypdfium2 as pdfium
    from PIL import Image

    scales, filters = [], []
    real_render, real_resize = pdfium.PdfPage.render, Image.Image.resize

    def render(self, *a, **k):
        scales.append(k.get("scale"))
        return real_render(self, *a, **k)

    def resize(self, size, resample=None, *a, **k):
        filters.append(resample)
        return real_resize(self, size, resample, *a, **k)

    monkeypatch.setattr(pdfium.PdfPage, "render", render)
    monkeypatch.setattr(Image.Image, "resize", resize)
    page = _page(_pdf(tmp_path, []))
    page.get_page_image(scale=1.0)
    page.get_page_image(scale=2.0)
    page.get_page_image(scale=5.0)
    assert scales == [4.0, 4.0, 5.0]
    assert filters == [Image.BOX, Image.BOX]


def test_page_picture_crop(tmp_path):
    from docling_core.types.doc import BoundingBox, CoordOrigin

    page = _page(_pdf(tmp_path, []))
    box = BoundingBox(l=100, t=100, r=300, b=250, coord_origin=CoordOrigin.TOPLEFT)
    img = page.get_page_image(scale=2.0, cropbox=box)
    assert abs(img.size[0] - 400) <= 1 and abs(img.size[1] - 300) <= 1


def _cell(text, left, b, r, t, page_height=792.0):
    from docling_core.types.doc import BoundingBox, CoordOrigin
    from docling_core.types.doc.page import BoundingRectangle, TextCell

    box = BoundingBox(l=left, b=b, r=r, t=t, coord_origin=CoordOrigin.BOTTOMLEFT).to_top_left_origin(page_height)
    return TextCell(index=0, text=text, orig=text, from_ocr=False, rect=BoundingRectangle.from_bounding_box(box))


def _page_text(chars):
    """``text_in`` over ``(char, left, right)`` on one line: the chars whose centre is in the box, as pdfium joins them."""
    def text_in(box):
        return "".join(c for c, left, r in chars if box[0] <= (left + r) / 2 <= box[2])
    return text_in


def test_pieces_with_no_space_between_them_are_one_word():
    """Think Python p64: ``'a':`` in a code font; the quotes' ink is thin, so pdfium returns four pieces
    with gaps between them although the PDF has no space there."""
    from app.services.pdfium_reader import _attach

    chars = [("'", 156.4, 157.3), ("a", 160.1, 164.7), ("'", 166.9, 167.8), (":", 171.9, 173.2)]
    cells = [_cell(c, left, 583.5 if c == "'" else 580.2, r, 586.4 if c == "'" else 584.6) for c, left, r in chars]
    out = _attach(cells, 792.0, _page_text(chars))
    assert [c.text for c in out] == ["'a':"]


def test_pieces_with_a_space_between_them_stay_apart():
    from app.services.pdfium_reader import _attach

    chars = [("i", 100.0, 102.0), ("f", 102.5, 105.0), (" ", 105.0, 108.0), ("x", 108.5, 112.0)]
    cells = [_cell("if", 100.0, 580.0, 105.0, 586.0), _cell("x", 108.5, 580.0, 112.0, 584.0)]
    out = _attach(cells, 792.0, _page_text(chars))
    assert [c.text for c in out] == ["if", "x"]


def test_a_huge_page_is_drawn_no_larger_than_the_pixel_cap(tmp_path, monkeypatch):
    """An A0 poster (2384 x 3370 pt) at 4x would be ~130 million pixels (~1 GB with the copy) while
    holding the pdfium lock; the drawing scale is capped so a page stays under DRAW_MAX_PIXELS."""

    import pypdfium2 as pdfium

    from app.services.pdfium_reader import DRAW_MAX_PIXELS

    scales = []
    real = pdfium.PdfPage.render

    def spy(self, *a, **k):
        scales.append(k.get("scale"))
        return real(self, *a, **k)

    monkeypatch.setattr(pdfium.PdfPage, "render", spy)
    page = _page(_pdf(tmp_path, [], size=(2384, 3370)))
    img = page.get_page_image(scale=1.0)
    assert scales[0] * scales[0] * 2384 * 3370 <= DRAW_MAX_PIXELS
    assert img.size == (2384, 3370)
    assert DRAW_MAX_PIXELS >= 4 * 4 * 612 * 792  # an ordinary book page is still drawn at 4x
