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
    lines = [_line(700, (72, 250, "a b c"), (266, 523, "d e f")), _line(686, (72, 380, "g h i"), (396, 523, "j k")),
             _line(672, (72, 150, "l m"), (166, 523, "n o p")), _line(658, (72, 523, "q r s t"))]
    assert find_block(lines) is None


def test_two_lines_are_not_enough():
    lines = PROSE + [_line(656, (90, 125, "Monday"), (165, 210, "Swimming")),
                     _line(642, (90, 138, "Wednesday"), (165, 205, "Football"))] + PROSE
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
