"""Figures, pictures and tables are shown as pictures cut from the page (user, 2026-12-02)."""
import os

import pymupdf
from docling_core.types.doc import BoundingBox, ContentLayer, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem, TableData
from PIL import Image

from app.services import formula_images as fi
from app.services.docling_export import structured_markdown


def _box(top, bottom, left, right):
    """Top-left points on an 800 pt page -> Docling's bottom-left box."""
    return BoundingBox(l=left, t=800 - top, r=right, b=800 - bottom, coord_origin=CoordOrigin.BOTTOMLEFT)


def _prov(top, bottom, left, right, page=1):
    return ProvenanceItem(page_no=page, bbox=_box(top, bottom, left, right), charspan=(0, 1))


def _pdf(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 100), "Some text before the figure.", fontsize=11)
    page.draw_rect(pymupdf.Rect(100, 150, 400, 300), color=(0, 0, 0), width=2)  # the figure
    page.insert_text((150, 230), "Sender -> Receiver", fontsize=11)  # a label inside it
    page.insert_text((150, 320), "Figure 1.1 A simple system.", fontsize=9)
    page.draw_rect(pymupdf.Rect(100, 400, 450, 500), color=(0, 0, 0), width=1)  # the table
    page.insert_text((110, 420), "q   a   state", fontsize=11)
    page.draw_rect(pymupdf.Rect(105, 440, 117, 452), color=(0, 0, 0), width=1)  # a tiny icon inside the table
    page.insert_text((150, 520), "Table 1.1 Steps.", fontsize=9)
    page.draw_rect(pymupdf.Rect(500, 700, 512, 712), color=(0, 0, 0), width=1)  # a tiny picture on its own
    path = tmp_path / "fig.pdf"
    doc.save(str(path))
    return str(path)


def _doc():
    d = DoclingDocument(name="t")
    d.add_text(label=DocItemLabel.TEXT, text="Some text before the figure.", prov=_prov(90, 103, 72, 300))
    pic = d.add_picture(prov=_prov(148, 302, 98, 402))
    d.add_text(label=DocItemLabel.TEXT, text="Sender -> Receiver", prov=_prov(220, 233, 150, 260), parent=pic)
    d.add_text(label=DocItemLabel.CAPTION, text="Figure 1.1 A simple system.", prov=_prov(312, 323, 150, 300), parent=pic)
    d.add_picture(prov=_prov(440, 452, 105, 117))  # an icon inside the table: comes before it in reading order
    table = d.add_table(data=TableData(num_rows=1, num_cols=3), prov=_prov(398, 502, 98, 452))
    d.add_text(label=DocItemLabel.CAPTION, text="Table 1.1 Steps.", prov=_prov(512, 523, 150, 260), parent=table)
    d.add_picture(prov=_prov(700, 712, 500, 512))  # tiny, on its own
    d.add_text(label=DocItemLabel.TEXT, text="Text after.", prov=_prov(600, 613, 72, 300))
    return d


def _blocks(tmp_path):
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    d = _doc()
    write = fi.formula_writer("bk", _pdf(tmp_path), page_offset=0, out_dir=str(out), doc=d)
    md = structured_markdown(d, formula=write)
    return [b for b in md.split("\n\n") if b.strip()], out


def test_pictures_and_tables_become_page_pictures_with_their_captions(tmp_path):
    blocks, out = _blocks(tmp_path)
    assert blocks[0] == "Some text before the figure."
    figure = fi.parse_figure(blocks[1])
    assert figure is not None and figure[1] == "picture"
    assert blocks[2] == "*Figure 1.1 A simple system.*"
    table = fi.parse_figure(blocks[3])
    assert table is not None and table[1] == "table"
    assert blocks[4] == "*Table 1.1 Steps.*"
    assert blocks[5:] == ["Text after."]
    for name, _ in (figure, table):
        assert name.startswith("bk_figure_") and os.path.exists(out / name)
    assert not any(b.startswith("|") for b in blocks)  # no table rebuilt as text


def test_text_inside_a_picture_is_not_repeated(tmp_path):
    blocks, _ = _blocks(tmp_path)
    assert not any("Sender -> Receiver" in b for b in blocks)


def test_tiny_pictures_and_icons_inside_a_table_are_left_out(tmp_path):
    blocks, _ = _blocks(tmp_path)
    assert sum(1 for b in blocks if fi.parse_figure(b)) == 2


def test_the_figure_picture_holds_the_whole_figure(tmp_path):
    blocks, out = _blocks(tmp_path)
    name, _ = fi.parse_figure(blocks[1])
    w, h = Image.open(out / name).size
    assert w >= 300 * fi.SCALE and h >= 150 * fi.SCALE


def test_without_a_writer_tables_stay_text_and_pictures_are_dropped():
    md = structured_markdown(_doc())
    assert "echo:figure" not in md and "Figure 1.1 A simple system." in md


def test_figure_marker_round_trip():
    block = fi.figure_marker("bk_figure_0123456789abcdef.png", "table")
    assert block == "<!-- echo:figure bk_figure_0123456789abcdef.png table -->"
    assert fi.parse_figure(block) == ("bk_figure_0123456789abcdef.png", "table")
    assert fi.parse_figure("<!-- echo:formula bk_formula_0123456789abcdef.png 1.1 -->") is None
    assert fi.NAME.match("0123456789abcdef_figure_0123456789abcdef.png")


def test_narration_skips_the_picture_and_reads_the_caption():
    from app.services.tts_service import TTSService
    text = "Before.\n\n<!-- echo:figure bk_figure_0123456789abcdef.png picture -->\n\n*Figure 1.1 A simple system.*"
    spoken = TTSService.strip_markdown(text)
    assert "figure_" not in spoken and ".png" not in spoken and "Figure 1.1 A simple system." in spoken


# ---------------------------------------------------------------- contents pages and charts too (user, 2026-12-02)
def test_chart_pieces_on_a_page_become_one_picture(tmp_path, monkeypatch):
    # Echo's side-by-side charts (cells in columns, never overlapping) are cut as one picture per page.
    from app.services import docling_export
    pdf = _pdf(tmp_path)
    d = DoclingDocument(name="t")
    d.add_text(label=DocItemLabel.TEXT, text="Before.", prov=_prov(90, 103, 72, 300))
    cells = [d.add_text(label=DocItemLabel.TEXT, text=t, prov=_prov(top, top + 12, left, left + 120))
             for t, top, left in (("Anger", 150, 100), ("Sadness", 150, 280), ("Fear", 200, 100), ("Sorrow", 200, 280))]
    d.add_text(label=DocItemLabel.TEXT, text="After.", prov=_prov(600, 613, 72, 300))
    refs = [c.self_ref for c in cells]
    monkeypatch.setattr(docling_export, "chart_tables", lambda doc, label_of, text_in: ({refs[0]: "| Anger | Sadness |\n|-|-|\n| Fear | Sorrow |"}, set(refs)))
    out = tmp_path / "out"
    out.mkdir()
    write = fi.formula_writer("bk", pdf, page_offset=0, out_dir=str(out), doc=d)
    blocks = [b for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    assert blocks[0] == "Before." and blocks[-1] == "After." and len(blocks) == 3
    name, kind = fi.parse_figure(blocks[1])
    assert kind == "chart"
    w, h = Image.open(out / name).size
    assert w >= 290 * fi.SCALE and h >= 60 * fi.SCALE  # all four cells


def test_a_list_printed_in_two_columns_stays_text(tmp_path, monkeypatch):
    from app.services import docling_export
    d = DoclingDocument(name="t")
    cells = [d.add_text(label=DocItemLabel.LIST_ITEM, text=t, prov=_prov(150, 162, left, left + 100))
             for t, left in (("Read a book", 100), ("Call a friend", 280))]
    refs = [c.self_ref for c in cells]
    monkeypatch.setattr(docling_export, "chart_tables", lambda doc, label_of, text_in: ({refs[0]: ["- Read a book", "- Call a friend"]}, set(refs)))
    write = fi.formula_writer("bk", _pdf(tmp_path), page_offset=0, out_dir=str(tmp_path), doc=d)
    assert structured_markdown(d, formula=write).strip() == "- Read a book\n- Call a friend"


def test_contents_page_becomes_a_picture_and_front_sections_keep_only_it(tmp_path):
    from app.services.contents_layout import contents_only
    pdf = _pdf(tmp_path)
    d = DoclingDocument(name="t")
    d.add_text(label=DocItemLabel.TEXT, text="A Cover Line", prov=_prov(90, 103, 72, 300))
    d.add_text(label=DocItemLabel.TEXT, text="ECHOCONTENTSBLOCK0", prov=_prov(148, 302, 98, 402))  # placed by rebuild_contents
    write = fi.formula_writer("bk", pdf, page_offset=0, out_dir=str(tmp_path), doc=d)
    md = structured_markdown(d, formula=write)
    assert "ECHOCONTENTSBLOCK0" not in md
    marker = next(b for b in md.split("\n\n") if fi.parse_figure(b))
    assert fi.parse_figure(marker)[1] == "contents"
    assert contents_only(md) == "## Contents\n\n" + marker


def test_rebuilt_contents_placeholder_keeps_the_block_position():
    from docling_core.types.doc import TableCell
    from app.services.contents_layout import rebuild_contents
    d = DoclingDocument(name="t")
    d.add_page(page_no=1, size={"width": 600, "height": 800})
    cells = []
    for row, (title, page) in enumerate((("Chapter One", "1"), ("Chapter Two", "9"), ("Chapter Three", "17"))):
        top = 150 + row * 20
        cells.append(TableCell(text=title, bbox=BoundingBox(l=100, t=top, r=300, b=top + 12, coord_origin=CoordOrigin.TOPLEFT),
                               start_row_offset_idx=row, end_row_offset_idx=row + 1, start_col_offset_idx=0, end_col_offset_idx=1))
        cells.append(TableCell(text=page, bbox=BoundingBox(l=380, t=top, r=400, b=top + 12, coord_origin=CoordOrigin.TOPLEFT),
                               start_row_offset_idx=row, end_row_offset_idx=row + 1, start_col_offset_idx=1, end_col_offset_idx=2))
    d.add_table(data=TableData(num_rows=3, num_cols=2, table_cells=cells), label=DocItemLabel.DOCUMENT_INDEX,
                prov=ProvenanceItem(page_no=1, bbox=BoundingBox(l=98, t=148, r=402, b=204, coord_origin=CoordOrigin.TOPLEFT), charspan=(0, 1)))
    blocks = rebuild_contents(d)
    assert blocks
    placeholder = next(it for it, _ in d.iterate_items() if getattr(it, "text", "") in blocks)
    box = placeholder.prov[0].bbox.to_top_left_origin(page_height=800)
    assert (round(box.l), round(box.t), round(box.r), round(box.b)) == (98, 148, 402, 204)


def test_a_table_that_cannot_be_cut_keeps_its_text(tmp_path):
    # A broken page (or a PDF that will not open) must never lose the table's words.
    d = DoclingDocument(name="t")
    from docling_core.types.doc import TableCell
    cell = TableCell(text="Alice", start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=0, end_col_offset_idx=1)
    d.add_table(data=TableData(num_rows=1, num_cols=1, table_cells=[cell]), prov=_prov(398, 502, 98, 452))
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"%PDF-1.4 not really")
    write = fi.formula_writer("bk", str(bad), page_offset=0, out_dir=str(tmp_path), doc=d)
    md = structured_markdown(d, formula=write)
    assert "Alice" in md and "echo:figure" not in md


def test_a_chart_header_read_as_one_piece_with_two_boxes_is_all_in_the_picture(tmp_path, monkeypatch):
    """Mars p81: "Women Need To Receive" and "Men Need To Receive" are one piece with a box per column.
    Every box of a piece belongs in the chart's picture, not only the first, or the right header is cut off."""
    from app.services import docling_export

    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((100, 160), "Women Need To Receive", fontsize=11)
    page.insert_text((350, 160), "Men Need To Receive Here", fontsize=11)
    page.insert_text((100, 180), "1. Caring", fontsize=11)
    page.insert_text((300, 180), "1. Trust", fontsize=11)
    pdf = tmp_path / "chart.pdf"
    doc.save(str(pdf))

    d = DoclingDocument(name="t")
    header = d.add_text(label=DocItemLabel.TEXT, text="Women Need To Receive Men Need To Receive Here",
                        prov=_prov(150, 163, 100, 225))
    header.prov.append(ProvenanceItem(page_no=1, bbox=_box(150, 163, 350, 480), charspan=(22, 46)))
    cells = [d.add_text(label=DocItemLabel.TEXT, text=t, prov=_prov(170, 183, left, left + 45))
             for t, left in (("1. Caring", 100), ("1. Trust", 300))]
    refs = [header.self_ref] + [c.self_ref for c in cells]
    monkeypatch.setattr(docling_export, "chart_tables", lambda doc, label_of, text_in: (
        {refs[0]: "| Women Need To Receive | Men Need To Receive Here |\n|-|-|\n| 1. Caring | 1. Trust |"}, set(refs)))
    out = tmp_path / "out"
    out.mkdir()
    write = fi.formula_writer("bk", str(pdf), page_offset=0, out_dir=str(out), doc=d)
    blocks = [b for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    assert len(blocks) == 1
    name, kind = fi.parse_figure(blocks[0])
    assert kind == "chart"
    (_page, box, _marker), = write.regions
    assert box[2] >= 470  # reaches the end of the right header, which starts right of every cell below


def _diagram_pdf(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=600, height=800)
    page.insert_text((72, 100), "A common way to represent variables on paper is a state diagram.", fontsize=11)
    page.draw_rect(pymupdf.Rect(150, 130, 450, 200), color=(0, 0, 0), width=1)  # the diagram's frame
    page.insert_text((160, 150), "message -> 'And now for something completely different'", fontsize=9)
    page.insert_text((160, 170), "n -> 17", fontsize=9)
    page.insert_text((250, 225), "Figure 2.1: State diagram.", fontsize=9)
    page.insert_text((72, 260), "Text after the figure.", fontsize=11)
    path = tmp_path / "diagram.pdf"
    doc.save(str(path))
    return str(path)


def _diagram_doc(body_label):
    d = DoclingDocument(name="t")
    d.add_text(label=DocItemLabel.TEXT, text="A common way to represent variables on paper is a state diagram.",
               prov=_prov(90, 103, 72, 420))
    d.add_text(label=body_label, text="message -> 'And now for something completely different' n -> 17",
               prov=_prov(140, 175, 158, 445))
    d.add_text(label=DocItemLabel.CAPTION, text="Figure 2.1: State diagram.", prov=_prov(216, 228, 248, 370))
    d.add_text(label=DocItemLabel.TEXT, text="Text after the figure.", prov=_prov(250, 263, 72, 300))
    return d


def test_a_figure_docling_read_as_code_is_shown_as_a_picture(tmp_path):
    """Think Python p31 (Windows reader): Docling missed the state diagram as a picture and read its labels
    as code. A 'Figure N' caption with no picture above it: the piece right above is the figure."""
    out = tmp_path / "out"
    out.mkdir()
    d = _diagram_doc(DocItemLabel.CODE)
    write = fi.formula_writer("bk", _diagram_pdf(tmp_path), page_offset=0, out_dir=str(out), doc=d)
    blocks = [b for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    assert blocks[0].startswith("A common way")
    name, kind = fi.parse_figure(blocks[1])
    assert kind == "picture"
    assert blocks[2] == "*Figure 2.1: State diagram.*"
    assert blocks[3] == "Text after the figure."
    assert "message" not in "\n".join(blocks[2:])
    w, h = Image.open(out / name).size
    assert w >= 280 * fi.SCALE and h >= 30 * fi.SCALE


def test_a_figure_docling_read_as_text_is_shown_as_a_picture(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    d = _diagram_doc(DocItemLabel.TEXT)
    write = fi.formula_writer("bk", _diagram_pdf(tmp_path), page_offset=0, out_dir=str(out), doc=d)
    blocks = [b for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    assert fi.parse_figure(blocks[1])[1] == "picture"


def test_a_paragraph_far_above_a_lone_caption_stays_text(tmp_path):
    """Only a piece right above the caption is the figure; a paragraph further up is never cut."""
    out = tmp_path / "out"
    out.mkdir()
    d = DoclingDocument(name="t")
    d.add_text(label=DocItemLabel.TEXT, text="A paragraph well above the caption.", prov=_prov(90, 103, 72, 420))
    d.add_text(label=DocItemLabel.CAPTION, text="Figure 2.1: State diagram.", prov=_prov(216, 228, 248, 370))
    write = fi.formula_writer("bk", _diagram_pdf(tmp_path), page_offset=0, out_dir=str(out), doc=d)
    blocks = [b for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    assert blocks == ["A paragraph well above the caption.", "*Figure 2.1: State diagram.*"]


def test_without_a_picture_writer_the_figure_text_stays():
    d = _diagram_doc(DocItemLabel.CODE)
    assert "message" in structured_markdown(d)


def test_a_sentence_right_above_a_lone_caption_stays_text(tmp_path):
    """A paragraph ending like a sentence is never a figure's labels, however close to the caption."""
    out = tmp_path / "out"
    out.mkdir()
    d = DoclingDocument(name="t")
    d.add_text(label=DocItemLabel.TEXT, text="The diagram below shows each variable and its value.",
               prov=_prov(180, 193, 72, 420))
    d.add_text(label=DocItemLabel.CAPTION, text="Figure 2.1: State diagram.", prov=_prov(216, 228, 248, 370))
    write = fi.formula_writer("bk", _diagram_pdf(tmp_path), page_offset=0, out_dir=str(out), doc=d)
    blocks = [b for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    assert blocks == ["The diagram below shows each variable and its value.", "*Figure 2.1: State diagram.*"]


def test_a_chart_cell_running_onto_the_next_page_is_cut_on_both_pages(tmp_path, monkeypatch):
    """Mars p101-102: a cell Docling read with its continuation on the next page as one piece. The
    chart gets a picture on each page; the continuation used to be left out."""
    from app.services import docling_export

    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page(width=600, height=800)
    doc[0].insert_text((100, 700), "Her Question", fontsize=11)
    doc[0].insert_text((350, 700), "What He Hears", fontsize=11)
    doc[0].insert_text((100, 760), "She could say stop", fontsize=11)
    doc[0].insert_text((350, 760), "He says sorry", fontsize=11)
    doc[1].insert_text((100, 60), "talking like that.", fontsize=11)
    doc[1].insert_text((350, 60), "and listen.", fontsize=11)
    doc[1].insert_text((72, 200), "A paragraph after the chart.", fontsize=11)
    pdf = tmp_path / "chart.pdf"
    doc.save(str(pdf))

    d = DoclingDocument(name="t")
    cells = [d.add_text(label=DocItemLabel.TEXT, text=t, prov=_prov(top, top + 14, left, left + 150))
             for t, top, left in (("Her Question", 690, 100), ("What He Hears", 690, 350), ("She could say stop", 750, 100))]
    cross = d.add_text(label=DocItemLabel.TEXT, text="He says sorry talking like that.", prov=_prov(750, 764, 350, 500))
    cross.prov[0].charspan = (0, 13)
    cross.prov.append(ProvenanceItem(page_no=2, bbox=_box(50, 64, 100, 250), charspan=(14, 32)))
    # Docling's order: the cell going on to page 2 comes before the last cell of page 1.
    late = d.add_text(label=DocItemLabel.TEXT, text="last words.", prov=_prov(770, 784, 100, 250))
    d.add_text(label=DocItemLabel.PAGE_FOOTER, text="101", prov=_prov(790, 798, 290, 310),
               content_layer=ContentLayer.FURNITURE)  # the page number between the two pages' cells
    tail = d.add_text(label=DocItemLabel.TEXT, text="and listen.", prov=_prov(50, 64, 350, 500, page=2))
    d.add_text(label=DocItemLabel.TEXT, text="A paragraph after the chart.", prov=_prov(190, 204, 72, 400, page=2))
    refs = [c.self_ref for c in cells] + [cross.self_ref, late.self_ref, tail.self_ref]
    monkeypatch.setattr(docling_export, "chart_tables", lambda doc, label_of, text_in: (
        {refs[0]: "| Her Question | What He Hears |\n|-|-|\n| She could say stop talking like that. | He says sorry and listen. |"},
        set(refs)))
    out = tmp_path / "out"
    out.mkdir()
    write = fi.formula_writer("bk", str(pdf), page_offset=0, out_dir=str(out), doc=d)
    blocks = [b for b in structured_markdown(d, formula=write).split("\n\n") if b.strip()]
    # One picture, the two page pieces stacked (user, 2026-12-22); each page's area is still known.
    assert fi.parse_figure(blocks[0])[1] == "chart"
    assert blocks[1] == "A paragraph after the chart."
    pages = {page: box for page, box, _ in write.regions}
    assert sorted(page for page, _, _ in write.regions) == [1, 2]
    assert pages[2][0] <= 100 and pages[2][2] >= 500 and pages[2][3] < 190  # both continued cells, not the paragraph
