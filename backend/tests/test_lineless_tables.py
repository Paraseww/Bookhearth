"""Tables printed without lines that Docling took into a paragraph (user, 2026-12-22).

Lines are given as Echo reads them from the PDF: (top, bottom, runs), runs = (left, right, text) pieces of
the line split at wide gaps. Coordinates in points, bottom-left origin (top > bottom)."""
from app.services.lineless_tables import Line, find_block


def _line(y, *runs):
    return Line(top=y + 10, bottom=y, runs=list(runs))


PROSE = [_line(700, (72, 523, "Most people never notice how much of daily life is arranged in lists and")),
         _line(686, (72, 523, "columns, from the menu on the wall of a cafe to the notice board outside a")),
         _line(672, (72, 400, "school, and yet they read them without any trouble at all."))]


def test_a_small_table_inside_a_paragraph_is_found_and_cut_as_a_picture():
    lines = PROSE + [_line(656, (90, 125, "Monday"), (165, 210, "Swimming")),
                     _line(642, (90, 138, "Wednesday"), (165, 205, "Football")),
                     _line(628, (90, 120, "Friday"), (165, 215, "Chess club"))] + PROSE
    block = find_block(lines)
    assert block is not None and block.kind == "picture"
    assert (block.first, block.last) == (3, 5)
    assert block.box[0] <= 90 and block.box[2] >= 215 and block.box[1] >= 666 and block.box[3] <= 628


def test_number_columns_in_a_small_font():
    rows = [("Year", "Sales", "Costs", "Profit"), ("2021", "1,204", "980", "224"), ("2022", "1,388", "1,040", "348")]
    lines = [_line(600 - 12 * k, *[(x, x + 22, c) for x, c in zip((72, 112, 152, 192), r, strict=True)]) for k, r in enumerate(rows)]
    block = find_block(lines)
    assert block is not None and block.kind == "picture" and (block.first, block.last) == (0, 2)


def test_cells_that_wrap_keep_the_table_together():
    lines = [_line(600, (72, 288, "Keep the room warm and dry, and open a window"), (310, 500, "Damp air lets mould grow on")),
             _line(588, (72, 200, "for a few minutes each morning."), (310, 420, "walls and in cupboards.")),
             _line(568, (72, 280, "Water the plants only when the top of the"), (310, 510, "Too much water rots the roots")),
             _line(556, (72, 220, "soil feels dry to the touch."), (310, 400, "faster than too little.")),
             _line(536, (72, 260, "Wipe the shelves once a week with a cloth."), (310, 505, "Dust hides small scratches."))]
    block = find_block(lines)
    assert block is not None and (block.first, block.last) == (0, 4)
    # Full sentences in its cells: read aloud row by row, not cut as a picture.
    assert block.kind == "rows"
    assert block.rows == ["Keep the room warm and dry, and open a window for a few minutes each morning. "
                          "Damp air lets mould grow on walls and in cupboards.",
                          "Water the plants only when the top of the soil feels dry to the touch. "
                          "Too much water rots the roots faster than too little.",
                          "Wipe the shelves once a week with a cloth. Dust hides small scratches."]


def test_dialogue_set_out_like_a_play_stays_words_read_aloud():
    lines = [_line(600, (72, 100, "MARY"), (130, 300, "Where have you been all day?")),
             _line(586, (72, 92, "TOM"), (130, 330, "Out by the river, watching the boats.")),
             _line(572, (72, 100, "MARY"), (130, 290, "You might have told someone."))]
    block = find_block(lines)
    assert block is not None and block.kind == "rows"
    assert block.rows == ["MARY Where have you been all day?", "TOM Out by the river, watching the boats.",
                          "MARY You might have told someone."]


def test_running_text_is_never_a_table():
    assert find_block(PROSE * 3) is None


def test_justified_lines_with_a_wide_gap_here_and_there_are_not_a_table():
    # Justified text can leave a wide gap, but never at the same place three lines running.
    lines = [_line(700, (72, 250, "the long road wound slowly over"), (266, 523, "the hills toward the distant town")),
             _line(686, (72, 380, "where the old market still opened every"), (396, 523, "morning at dawn")),
             _line(672, (72, 150, "and closed"), (166, 523, "again when the church bell rang for the evening")),
             _line(658, (72, 523, "prayers and the traders packed their carts for home"))]
    assert find_block(lines) is None


def test_a_two_row_table_with_short_cells_and_a_wide_gap_is_a_table():
    lines = PROSE + [_line(656, (90, 125, "Monday"), (165, 210, "Swimming")),
                     _line(642, (90, 138, "Wednesday"), (165, 205, "Football"))] + PROSE
    block = find_block(lines)
    assert block is not None and block.kind == "picture" and (block.first, block.last) == (3, 4)


def test_two_lines_of_sentences_sharing_a_gap_stay_text():
    lines = [_line(656, (72, 100, "MARY"), (130, 300, "Where have you been all day?")),
             _line(642, (72, 92, "TOM"), (130, 330, "Out by the river, watching the boats."))]
    assert find_block(lines) is None


def test_two_lines_with_a_narrow_gap_stay_text():
    # A letter's heading: "Dear Tom" and a date, but the gap is only one line height wide.
    lines = [_line(656, (72, 120, "Dear Tom,"), (130, 200, "12 May")),
             _line(642, (72, 110, "Yours,"), (130, 190, "Anne"))]
    assert find_block(lines) is None


def test_a_line_crossing_the_gap_ends_the_table():
    lines = [_line(656, (90, 125, "Monday"), (165, 210, "Swimming")),
             _line(642, (90, 138, "Wednesday"), (165, 205, "Football")),
             _line(628, (90, 120, "Friday"), (165, 215, "Chess club")),
             _line(614, (72, 523, "and then a sentence runs right across the place where the gap was"))]
    block = find_block(lines)
    assert block is not None and (block.first, block.last) == (0, 2)


def test_a_poem_with_indented_lines_is_not_a_table():
    lines = [_line(700, (110, 300, "The night was cold, the road was long,")),
             _line(686, (130, 320, "and still the traveller sang his song;")),
             _line(672, (110, 300, "the stars came out, the wind grew still,")),
             _line(658, (130, 310, "and morning found him on the hill."))]
    assert find_block(lines) is None


# The exporter: a paragraph holding such a table is written as text before, the table, text after.
from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem, Size  # noqa: E402

from app.services.docling_export import structured_markdown  # noqa: E402

BEFORE = "Most people never notice how much of daily life is arranged in columns."
AFTER = "And yet they read them without any trouble at all."
TABLE = [_line(656, (90, 125, "Monday"), (165, 210, "Swimming")),
         _line(642, (90, 138, "Wednesday"), (165, 205, "Football")),
         _line(628, (90, 120, "Friday"), (165, 215, "Chess club"))]


def _doc(text):
    doc = DoclingDocument(name="t")
    doc.add_page(page_no=1, size=Size(width=600, height=800))
    box = BoundingBox(l=72, t=700, r=523, b=600, coord_origin=CoordOrigin.BOTTOMLEFT)
    doc.add_text(label=DocItemLabel.TEXT, text=text, prov=ProvenanceItem(page_no=1, bbox=box, charspan=(0, len(text))))
    return doc


def _cut(items, kind="formula"):
    _cut.boxes.append((kind, items[0].prov[0].page_no, items[0].prov[0].bbox))
    return ["<!-- echo:figure t_figure_1.png table -->"]


def test_the_exporter_cuts_the_table_out_of_the_paragraph():
    text = f"{BEFORE} Monday Swimming Wednesday Football Friday Chess club {AFTER}"
    lines = [_line(700, (72, 500, BEFORE))] + TABLE + [_line(612, (72, 400, AFTER))]
    _cut.boxes = []
    md = structured_markdown(_doc(text), formula=_cut, lines_in=lambda page, box: lines)
    assert md.split("\n\n") == [BEFORE, "<!-- echo:figure t_figure_1.png table -->", AFTER]
    kind, page, box = _cut.boxes[0]
    assert kind == "table" and page == 1 and box.l <= 90 and box.r >= 215


def test_words_that_do_not_match_the_page_leave_the_paragraph_alone():
    text = f"{BEFORE} Monday Swimming Wednesday Football Friday Chess club {AFTER}"
    lines = [_line(700, (72, 500, "Something else printed here entirely."))] + TABLE + [_line(612, (72, 400, AFTER))]
    _cut.boxes = []
    md = structured_markdown(_doc(text), formula=_cut, lines_in=lambda page, box: lines)
    assert md == text and _cut.boxes == []


def test_a_table_of_sentences_becomes_one_paragraph_per_row():
    rows = [("MARY", "Where have you been all day?"), ("TOM", "Out by the river, watching the boats."),
            ("MARY", "You might have told someone.")]
    lines = [_line(656 - 14 * k, (72, 100, who), (130, 330, said)) for k, (who, said) in enumerate(rows)]
    text = " ".join(f"{w} {s}" for w, s in rows)
    _cut.boxes = []
    md = structured_markdown(_doc(text), formula=_cut, lines_in=lambda page, box: lines)
    assert md.split("\n\n") == [f"{w} {s}" for w, s in rows] and _cut.boxes == []


def test_formulas_inside_sentences_leave_gaps_but_not_a_table():
    # Inline maths leaves wide gaps, but they fall at different places on each line (Quantum p187).
    lines = [_line(700, (51, 300, "Its form in the basis is"), (312, 545, "The matrix U was calculated")),
             _line(686, (51, 280, "given by equation (11.7), and"), (304, 380, "U = U'."), (464, 545, "Therefore, the form")),
             _line(672, (51, 330, "of the quantum gate X in the basis"), (342, 545, "is given by:"))]
    assert find_block(lines) is None


def test_gaps_that_share_a_band_but_whose_words_start_at_different_places_are_not_a_table():
    # Each line has a wide gap over x 300-310, but the words after it start at 312, 340 and 371.
    lines = [_line(700, (51, 300, "first part of a sentence"), (312, 545, "rest of the line")),
             _line(686, (51, 290, "another line with maths"), (340, 545, "and more words")),
             _line(672, (51, 295, "a third line of prose"), (371, 545, "ending here."))]
    assert find_block(lines) is None


# Rows Docling left out of a table it recognised (user, 2026-12-22).
from app.services.lineless_tables import find_blocks  # noqa: E402

COLUMNS = [(90, 138), (165, 215)]


def test_rows_under_a_recognised_table_are_cut_with_it():
    lines = [_line(656, (90, 120, "Friday"), (165, 215, "Chess club")),
             _line(642, (90, 128, "Saturday"), (165, 200, "Tennis"))] + PROSE
    blocks = find_blocks(lines, above=COLUMNS)
    assert [(b.first, b.last, b.kind) for b in blocks] == [(0, 1, "picture")]


def test_a_single_leftover_row_counts():
    lines = [_line(656, (90, 120, "Friday"), (165, 215, "Chess club"))] + PROSE
    assert [(b.first, b.last) for b in find_blocks(lines, above=COLUMNS)] == [(0, 0)]


def test_rows_above_a_recognised_table_are_cut_with_it():
    lines = PROSE + [_line(600, (90, 120, "Day"), (165, 205, "Club"))]
    assert [(b.first, b.last) for b in find_blocks(lines, below=COLUMNS)] == [(3, 3)]


def test_prose_after_a_table_is_not_a_row():
    assert find_blocks(PROSE, above=COLUMNS) == []


# Scattered short pieces: a form, uneven columns, labels.
def test_a_form_is_cut_as_a_picture():
    lines = [_line(700, (72, 160, "Name ________"), (300, 400, "Date ______")),
             _line(680, (72, 170, "Address ______"), (330, 420, "Phone _____")),
             _line(660, (72, 140, "Signed ____"), (250, 330, "Witness ____"), (400, 480, "Seal"))]
    block = find_block(lines)
    assert block is not None and block.kind == "picture" and (block.first, block.last) == (0, 2)


def test_two_scattered_lines_are_not_enough():
    lines = [_line(700, (72, 160, "Name ________"), (300, 400, "Date ______")),
             _line(680, (72, 170, "Address ______"), (330, 420, "Phone _____"))] + PROSE
    assert find_block(lines) is None


def test_the_exporter_cuts_rows_docling_left_out_of_its_table():
    from docling_core.types.doc import TableCell, TableData

    doc = DoclingDocument(name="t")
    doc.add_page(page_no=1, size=Size(width=600, height=800))
    cells = [TableCell(bbox=BoundingBox(l=left, t=t, r=r, b=t + 10, coord_origin=CoordOrigin.TOPLEFT), text=x,
                       row_span=1, col_span=1, start_row_offset_idx=row, end_row_offset_idx=row + 1,
                       start_col_offset_idx=col, end_col_offset_idx=col + 1)
             for row, (t, a, b) in enumerate([(100, "Monday", "Swimming"), (114, "Wednesday", "Football")])
             for col, (left, r, x) in enumerate([(90, 138, a), (165, 215, b)])]
    doc.add_table(data=TableData(num_rows=2, num_cols=2, table_cells=cells),
                  prov=ProvenanceItem(page_no=1, bbox=BoundingBox(l=90, t=700, r=215, b=672,
                                                                 coord_origin=CoordOrigin.BOTTOMLEFT), charspan=(0, 0)))
    text = f"Friday Chess club {AFTER}"
    doc.add_text(label=DocItemLabel.TEXT, text=text,
                 prov=ProvenanceItem(page_no=1, bbox=BoundingBox(l=72, t=666, r=523, b=600,
                                                                coord_origin=CoordOrigin.BOTTOMLEFT),
                                     charspan=(0, len(text))))
    lines = [_line(656, (90, 120, "Friday"), (165, 215, "Chess club")), _line(612, (72, 400, AFTER))]
    _cut.boxes = []
    md = structured_markdown(doc, formula=_cut, lines_in=lambda page, box: lines)
    assert md.split("\n\n") == ["<!-- echo:figure t_figure_1.png table -->",
                                "<!-- echo:figure t_figure_1.png table -->", AFTER]
    assert [k for k, _, _ in _cut.boxes] == ["table", "table"]


def test_a_sentence_line_above_an_equation_docling_called_a_table_is_not_a_row():
    # Research paper p37: the line ends a paragraph; Docling read the display equation below as a table.
    # Its maths pieces happen to land on the "table's" column edges, but it starts at the text's margin.
    columns = [(150, 300), (330, 520)]
    lines = PROSE + [_line(600, (69, 150, "kt,n. If CO"), (154, 232, "-> Oc > 0, then"))]
    assert find_blocks(lines, below=columns) == []


def test_a_row_sticking_out_past_the_table_is_not_a_row():
    lines = [_line(656, (90, 120, "Friday"), (165, 520, "Chess club and then a long sentence"))] + PROSE
    assert find_blocks(lines, above=COLUMNS) == []


def test_subscripts_and_powers_in_maths_are_not_a_form():
    # Research paper p37: one printed line of maths read as three overlapping "lines" of short pieces.
    lines = [Line(top=420, bottom=410, runs=[(115, 124, "Ω"), (143, 176, "T → Ω"), (186, 193, ">")]),
             Line(top=416, bottom=406, runs=[(88, 104, ". If"), (197, 229, "0, then")]),
             Line(top=411, bottom=404, runs=[(81, 83, ","), (127, 130, ",")])]
    assert find_block(lines) is None
