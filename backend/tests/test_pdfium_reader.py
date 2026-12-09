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


def test_page_picture_is_drawn_directly_at_scale(tmp_path, monkeypatch):
    import pypdfium2 as pdfium

    scales = []
    real = pdfium.PdfPage.render

    def spy(self, *a, **k):
        scales.append(k.get("scale"))
        return real(self, *a, **k)

    monkeypatch.setattr(pdfium.PdfPage, "render", spy)
    _page(_pdf(tmp_path, [])).get_page_image(scale=2.0)
    assert scales == [2.0]


def test_page_picture_crop(tmp_path):
    from docling_core.types.doc import BoundingBox, CoordOrigin

    page = _page(_pdf(tmp_path, []))
    box = BoundingBox(l=100, t=100, r=300, b=250, coord_origin=CoordOrigin.TOPLEFT)
    img = page.get_page_image(scale=2.0, cropbox=box)
    assert abs(img.size[0] - 400) <= 1 and abs(img.size[1] - 300) <= 1
