"""Pieces printed side by side in two columns, with rows that line up, are a chart.

Docling reads such a chart piece by piece in a mixed order (left 1, right 1,
left 2, left 3, right 2, ...). Positions show what belongs together: pieces on
both sides that start at the same height form one row.
"""
from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem, Size

from app.services.docling_export import structured_markdown
from app.services.side_by_side import continue_table

LEFT = (75, 295)
RIGHT = (303, 523)


def _add(doc, text, side, top, bottom, label=DocItemLabel.LIST_ITEM, page=1, marker=None):
    left, right = side
    box = BoundingBox(l=left, t=top, r=right, b=bottom, coord_origin=CoordOrigin.BOTTOMLEFT)
    prov = ProvenanceItem(page_no=page, bbox=box, charspan=(0, len(text)))
    if label == DocItemLabel.LIST_ITEM:
        doc.add_list_item(text, enumerated=marker is not None, marker=marker or "", prov=prov)
    elif label == DocItemLabel.SECTION_HEADER:
        doc.add_heading(text=text, prov=prov)
    else:
        doc.add_text(label=label, text=text, prov=prov)


def _page(doc, page=1):
    doc.add_page(page_no=page, size=Size(width=595, height=842))


def _body(doc, text, top, page=1):
    _add(doc, text, (58, 540), top, top - 40, DocItemLabel.TEXT, page)


def _paragraphs(md):
    return [b for b in md.split("\n\n") if b.strip()]


def test_chart_with_lined_up_rows_becomes_a_table():
    """Page 140 of "Men Are from Mars", in the order Docling reads it."""
    doc = DoclingDocument(name="t")
    _page(doc)
    _body(doc, "The following chart shows how men and women deny their true feelings.", 500)
    _add(doc, "WAYS WE COVER UP OUR REAL FEELINGS", (181, 418), 424, 413, DocItemLabel.SECTION_HEADER)
    _add(doc, "How Men Hide Their Pain (This process is generally unconscious)", (86, 285), 394, 368,
         DocItemLabel.SECTION_HEADER)
    _add(doc, "Men may use anger to avoid sadness.", LEFT, 357, 320, marker="1.")
    _add(doc, "How Women Hide their Pain", (303, 448), 394, 383, DocItemLabel.SECTION_HEADER)
    _add(doc, "(This process is generally unconscious)", (314, 513), 372, 361, DocItemLabel.SECTION_HEADER)
    _add(doc, "Women may use worry to avoid anger.", RIGHT, 357, 320, marker="1.")
    _add(doc, "Men may use indifference to avoid anger.", LEFT, 317, 280, marker="2.")
    _add(doc, "Men may use feeling offended to avoid hurt.", LEFT, 276, 253, marker="3.")
    _add(doc, "Women may fall into confusion.", RIGHT, 317, 293, marker="2.")
    _add(doc, "Women may use feeling bad", RIGHT, 276, 239, marker="3.")
    _add(doc, "HEALING NEGATIVE FEELINGS", (58, 238), 72, 61, DocItemLabel.SECTION_HEADER)
    _body(doc, "Understanding another's feelings is difficult.", 50)

    assert _paragraphs(structured_markdown(doc)) == [
        "The following chart shows how men and women deny their true feelings.",
        "## WAYS WE COVER UP OUR REAL FEELINGS",
        "| How Men Hide Their Pain (This process is generally unconscious) "
        "| How Women Hide their Pain (This process is generally unconscious) |\n"
        "| --- | --- |\n"
        "| 1. Men may use anger to avoid sadness. | 1. Women may use worry to avoid anger. |\n"
        "| 2. Men may use indifference to avoid anger. | 2. Women may fall into confusion. |\n"
        "| 3. Men may use feeling offended to avoid hurt. | 3. Women may use feeling bad |",
        "## HEALING NEGATIVE FEELINGS",
        "Understanding another's feelings is difficult.",
    ]


def test_short_lines_on_one_side_only_stay_as_they_are():
    """A list of short lines (all on the left) is not a chart."""
    doc = DoclingDocument(name="t")
    _page(doc)
    for n, top in enumerate((400, 385, 370, 355)):
        _add(doc, f"I want {n}...", (76, 200), top, top - 11)
    md = structured_markdown(doc)
    assert "|" not in md
    assert md == "- I want 0...\n- I want 1...\n- I want 2...\n- I want 3..."


def test_two_column_page_whose_paragraphs_do_not_line_up_is_not_a_chart():
    doc = DoclingDocument(name="t")
    _page(doc)
    _add(doc, "Left column first paragraph.", LEFT, 700, 600, DocItemLabel.TEXT)
    _add(doc, "Left column second paragraph.", LEFT, 590, 450, DocItemLabel.TEXT)
    _add(doc, "Right column first paragraph.", RIGHT, 660, 520, DocItemLabel.TEXT)
    _add(doc, "Right column second paragraph.", RIGHT, 505, 400, DocItemLabel.TEXT)
    assert "|" not in structured_markdown(doc)


def test_chart_cells_with_a_bar_are_escaped():
    doc = DoclingDocument(name="t")
    _page(doc)
    _add(doc, "Says | means", LEFT, 300, 290, DocItemLabel.TEXT)
    _add(doc, "Hears", RIGHT, 300, 290, DocItemLabel.TEXT)
    _add(doc, "Yes", LEFT, 280, 270, DocItemLabel.TEXT)
    _add(doc, "No", RIGHT, 280, 270, DocItemLabel.TEXT)
    assert "| Says / means | Hears |" in structured_markdown(doc)


def test_chart_whose_headers_both_wrap_at_different_heights_is_one_table():
    """Page 140 of "Men Are from Mars" as pdfium reads it (Windows): each header in two pieces, the
    second lines at different heights (379 and 372). A line between two rows, under its own cell, is
    that cell wrapping, though the other column's cell has already ended at its height."""
    doc = DoclingDocument(name="t")
    _page(doc)
    _body(doc, "The following chart shows how men and women deny their true feelings.", 500)
    _add(doc, "WAYS WE COVER UP OUR REAL FEELINGS", (181, 414), 424, 415, DocItemLabel.SECTION_HEADER)
    _add(doc, "How Men Hide Their Pain", (119, 247), 394, 386, DocItemLabel.SECTION_HEADER)
    _add(doc, "(This process is generally unconscious)", (86, 281), 379, 368, DocItemLabel.SECTION_HEADER)
    _add(doc, "Men may use anger to avoid sadness.", LEFT, 357, 323, marker="1.")
    _add(doc, "How Women Hide their Pain", (303, 445), 394, 386, DocItemLabel.SECTION_HEADER)
    _add(doc, "(This process is generally unconscious)", (314, 509), 372, 361, DocItemLabel.SECTION_HEADER)
    _add(doc, "Women may use worry to avoid anger.", RIGHT, 357, 320, marker="1.")
    _add(doc, "Men may use indifference to avoid anger.", LEFT, 317, 280, marker="2.")
    _add(doc, "Women may fall into confusion.", RIGHT, 317, 293, marker="2.")
    _add(doc, "HEALING NEGATIVE FEELINGS", (58, 234), 72, 64, DocItemLabel.SECTION_HEADER)

    assert _paragraphs(structured_markdown(doc))[2:4] == [
        "| How Men Hide Their Pain (This process is generally unconscious) "
        "| How Women Hide their Pain (This process is generally unconscious) |\n"
        "| --- | --- |\n"
        "| 1. Men may use anger to avoid sadness. | 1. Women may use worry to avoid anger. |\n"
        "| 2. Men may use indifference to avoid anger. | 2. Women may fall into confusion. |",
        "## HEALING NEGATIVE FEELINGS",
    ]


def test_a_lone_line_below_the_last_row_still_ends_the_chart():
    """A short line under one column after the last row is not a wrapped cell: no row follows it."""
    doc = DoclingDocument(name="t")
    _page(doc)
    _add(doc, "Men may use confidence.", LEFT, 141, 130, marker="7.")
    _add(doc, "Women may use happiness.", RIGHT, 141, 130, marker="7.")
    _add(doc, "Men may use aggression.", LEFT, 114, 103, marker="8.")
    _add(doc, "Women may use love.", RIGHT, 114, 103, marker="8.")
    _add(doc, "A note on the left after the chart.", (75, 250), 95, 85, DocItemLabel.TEXT)
    blocks = _paragraphs(structured_markdown(doc))
    assert blocks[-1] == "A note on the left after the chart."


def test_heading_just_below_the_chart_is_not_part_of_it():
    """'HEALING NEGATIVE FEELINGS' sits 19 pt under the last row: below both columns, so after the chart."""
    doc = DoclingDocument(name="t")
    _page(doc)
    _add(doc, "Men may use confidence.", LEFT, 141, 118, marker="7.")
    _add(doc, "Women may use happiness.", RIGHT, 141, 118, marker="7.")
    _add(doc, "Men may use aggression.", LEFT, 114, 91, marker="8.")
    _add(doc, "Women may use love.", RIGHT, 114, 91, marker="8.")
    _add(doc, "HEALING NEGATIVE FEELINGS", (58, 238), 72, 61, DocItemLabel.SECTION_HEADER)
    blocks = _paragraphs(structured_markdown(doc))
    assert blocks[-1] == "## HEALING NEGATIVE FEELINGS"
    assert "HEALING" not in blocks[0]


def test_bullet_list_printed_in_two_columns_is_one_list():
    """Page 50: '• Read a book   • Call a girlfriend ...' is a list, not a chart."""
    doc = DoclingDocument(name="t")
    _page(doc)
    _body(doc, "These are some examples:", 300)
    for n, (left, right) in enumerate([("Read a book", "Call a girlfriend"), ("Listen to music", "Write in a journal"),
                                       ("Exercise", "Go shopping")]):
        top = 240 - 15 * n
        _add(doc, left, (76, 200), top, top - 11)
        _add(doc, right, (310, 450), top, top - 11)
    _body(doc, "The Martians also recommended that the Venusians do something enjoyable.", 150)
    assert _paragraphs(structured_markdown(doc)) == [
        "These are some examples:",
        "- Read a book\n- Listen to music\n- Exercise\n- Call a girlfriend\n- Write in a journal\n- Go shopping",
        "The Martians also recommended that the Venusians do something enjoyable.",
    ]


def test_chart_continued_on_the_next_page_is_one_table():
    """Row 2 is cut by the page break: 'need' / 'empathy.' and 'how' / 'you would feel...'."""
    doc = DoclingDocument(name="t")
    _page(doc, 1)
    _page(doc, 2)
    _add(doc, "What To Remember", LEFT, 300, 289, DocItemLabel.SECTION_HEADER)
    _add(doc, "What To Do", RIGHT, 300, 289, DocItemLabel.SECTION_HEADER)
    _add(doc, "Remember anger comes from not understanding.", LEFT, 280, 260, marker="1.")
    _add(doc, "Take responsibility to understand.", RIGHT, 280, 260, marker="1.")
    _add(doc, "Remember that feelings are valid and need", LEFT, 250, 230, marker="2.")
    _add(doc, "Breathe deeply. Try to imagine how", RIGHT, 250, 230, marker="2.")
    _add(doc, "empathy.", LEFT, 780, 769, DocItemLabel.TEXT, page=2)
    _add(doc, "you would feel in her place.", RIGHT, 780, 769, DocItemLabel.TEXT, page=2)
    _add(doc, "Remember you don't have to agree.", LEFT, 760, 740, marker="3.", page=2)
    _add(doc, "Wait until she is finished.", RIGHT, 760, 740, marker="3.", page=2)
    assert _paragraphs(structured_markdown(doc)) == [
        "| What To Remember | What To Do |\n"
        "| --- | --- |\n"
        "| 1. Remember anger comes from not understanding. | 1. Take responsibility to understand. |\n"
        "| 2. Remember that feelings are valid and need empathy. "
        "| 2. Breathe deeply. Try to imagine how you would feel in her place. |\n"
        "| 3. Remember you don't have to agree. | 3. Wait until she is finished. |",
    ]


def test_charts_with_a_list_between_them_stay_apart():
    doc = DoclingDocument(name="t")
    _page(doc, 1)
    _page(doc, 2)
    for page, word in ((1, "first"), (2, "second")):
        _add(doc, f"Left {word}", LEFT, 300, 289, DocItemLabel.SECTION_HEADER, page=page)
        _add(doc, f"Right {word}", RIGHT, 300, 289, DocItemLabel.SECTION_HEADER, page=page)
        _add(doc, "a", LEFT, 280, 269, DocItemLabel.TEXT, page=page)
        _add(doc, "b", RIGHT, 280, 269, DocItemLabel.TEXT, page=page)
        if page == 1:
            _add(doc, "A list item between the charts", (58, 540), 200, 189, page=1)
    tables = [b for b in _paragraphs(structured_markdown(doc)) if b.startswith("|")]
    assert len(tables) == 2


def test_chart_with_uneven_columns_becomes_a_table():
    """Page 152 of "Men Are from Mars": a narrow left column (76-244) and a wide right one (252-527),
    so the gap between them is far left of the page's middle (299)."""
    doc = DoclingDocument(name="t")
    _page(doc)
    _body(doc, "It's best not to be too indirect, too lengthy, or to use could.", 676)
    _add(doc, "Say", (150, 171), 617, 606, DocItemLabel.SECTION_HEADER)
    _add(doc, "Don't Say", (364, 416), 617, 606, DocItemLabel.SECTION_HEADER)
    _add(doc, '"Would you empty the trash?"', (77, 213), 602, 592, DocItemLabel.TEXT)
    _add(doc, '"Would you help me move this table?"', (77, 244), 562, 538, DocItemLabel.TEXT)
    _add(doc, '"This kitchen is a mess. Could you do it?" (This is too long.)', (252, 527), 602, 566, DocItemLabel.TEXT)
    _add(doc, '"I can\'t move this table. Could you please help?"', (252, 527), 562, 525, DocItemLabel.TEXT)
    _body(doc, "As you have probably noticed by now, what you say matters.", 132)

    assert _paragraphs(structured_markdown(doc)) == [
        "It's best not to be too indirect, too lengthy, or to use could.",
        "| Say | Don't Say |\n"
        "| --- | --- |\n"
        '| "Would you empty the trash?" | "This kitchen is a mess. Could you do it?" (This is too long.) |\n'
        '| "Would you help me move this table?" | "I can\'t move this table. Could you please help?" |',
        "As you have probably noticed by now, what you say matters.",
    ]


COL1, COL2, COL3 = (72, 199), (207, 352), (360, 540)


def _three_column_chart(doc):
    """Page 148: a title across the page, a header row and rows of three cells, read in a mixed order."""
    _page(doc)
    _body(doc, "An indirect request implies the request but does not directly make it.", 350)
    _add(doc, "WHAT HE MAY HEAR WHEN SHE IS NONDIRECT", (163, 436), 261, 250, DocItemLabel.SECTION_HEADER)
    _add(doc, "What She Should Say (brief and direct)", (80, 191), 231, 205, DocItemLabel.TEXT)
    _add(doc, "What She Should Not Say (indirect)", (213, 346), 231, 205, DocItemLabel.SECTION_HEADER)
    _add(doc, "What He Hears When She is Indirect", (378, 523), 231, 205, DocItemLabel.TEXT)
    _add(doc, '"Would you pick up the kids?"', COL1, 201, 178, DocItemLabel.TEXT)
    _add(doc, '"The kids need to be picked up and I can\'t do it."', COL2, 201, 178, DocItemLabel.TEXT)
    _add(doc, '"Would you bring in the groceries?"', COL1, 161, 138, DocItemLabel.TEXT)
    _add(doc, '"Would you empty the trash?"', COL1, 134, 111, DocItemLabel.TEXT)
    _add(doc, '"The groceries are in the car."', (207, 339), 161, 151, DocItemLabel.TEXT)
    _add(doc, '"I can\'t fit anything else in the trash can."', COL2, 134, 111, DocItemLabel.TEXT)
    _add(doc, '"If you can pick them up you should (demand)."', COL3, 201, 164, DocItemLabel.TEXT)
    _add(doc, '"It\'s your job to bring them in (expectation)."', COL3, 161, 138, DocItemLabel.TEXT)
    _add(doc, '"You haven\'t emptied the trash (criticism)."', COL3, 134, 111, DocItemLabel.TEXT)


THREE_COLUMN_TABLE = (
    "| What She Should Say (brief and direct) | What She Should Not Say (indirect) | What He Hears When She is Indirect |\n"
    "| --- | --- | --- |\n"
    '| "Would you pick up the kids?" | "The kids need to be picked up and I can\'t do it." '
    '| "If you can pick them up you should (demand)." |\n'
    '| "Would you bring in the groceries?" | "The groceries are in the car." '
    '| "It\'s your job to bring them in (expectation)." |\n'
    '| "Would you empty the trash?" | "I can\'t fit anything else in the trash can." '
    '| "You haven\'t emptied the trash (criticism)." |'
)


def test_chart_with_three_columns_becomes_a_table():
    doc = DoclingDocument(name="t")
    _three_column_chart(doc)
    assert _paragraphs(structured_markdown(doc)) == [
        "An indirect request implies the request but does not directly make it.",
        "## WHAT HE MAY HEAR WHEN SHE IS NONDIRECT",  # the title across the columns stays a heading
        THREE_COLUMN_TABLE,
    ]


def test_cells_docling_glued_together_are_split_with_the_page_text():
    """Docling read the last row's middle and right cells as one piece; the PDF's own text, cut by
    column, splits it again."""
    doc = DoclingDocument(name="t")
    _three_column_chart(doc)
    _add(doc, '"Would you clean up the backyard?"', COL1, 107, 84, DocItemLabel.TEXT)
    _add(doc, '"The backyard is really a mess." "You didn\'t clean up the yard (rejection)."', (207, 540), 107, 57,
         DocItemLabel.TEXT)
    words = {COL2: '"The backyard is really a mess."', COL3: '"You didn\'t clean up the yard (rejection)."'}

    def text_in(page, box):
        left, _top, right, _bottom = box
        return next((t for (lo, hi), t in words.items() if lo - 2 <= left and right <= hi + 2), "")

    md = _paragraphs(structured_markdown(doc, text_in=text_in))
    assert md[-1] == THREE_COLUMN_TABLE + (
        '\n| "Would you clean up the backyard?" | "The backyard is really a mess." '
        '| "You didn\'t clean up the yard (rejection)." |'
    )
    # Without the page text the glued piece is not guessed at: the chart ends before it.
    plain = _paragraphs(structured_markdown(doc))
    assert plain[2] == THREE_COLUMN_TABLE


def test_three_column_chart_continued_by_a_docling_table_on_the_next_page():
    doc = DoclingDocument(name="t")
    _three_column_chart(doc)
    assert continue_table(THREE_COLUMN_TABLE, "| more | rows | here |\n|---|---|---|\n| a | b | c |").split("\n")[1] \
        == "| --- | --- | --- |"


def test_a_short_line_above_the_chart_does_not_join_its_columns():
    """Page 148 starts with "Let's look at each more closely:" (58-215), which reaches across the gap
    between the chart's first two columns."""
    doc = DoclingDocument(name="t")
    _page(doc)
    _add(doc, "Let's look at each more closely:", (58, 215), 795, 784, DocItemLabel.TEXT)
    doc_chart = DoclingDocument(name="t2")
    _three_column_chart(doc_chart)
    for item, _ in doc_chart.iterate_items():
        prov = item.prov[0]
        box = (prov.bbox.l, prov.bbox.r)
        label = item.label if item.label != DocItemLabel.TITLE else DocItemLabel.TEXT
        _add(doc, item.text, box, prov.bbox.t, prov.bbox.b, label)
    assert _paragraphs(structured_markdown(doc))[-1] == THREE_COLUMN_TABLE


def test_chart_continued_by_a_table_docling_found_on_the_next_page():
    """Page 148's chart runs on to page 149, where Docling recognised the rest as a table; the row the
    page break cut ("Would you bring in the" / "mail") is joined again."""
    from docling_core.types.doc import TableCell, TableData

    doc = DoclingDocument(name="t")
    _three_column_chart(doc)
    _add(doc, '"Would you bring in the', COL1, 54, 43, DocItemLabel.TEXT)
    _add(doc, '"The mail hasn\'t been brought', COL2, 54, 43, DocItemLabel.TEXT)
    _add(doc, '"You forgot to bring in the mail. You', COL3, 54, 43, DocItemLabel.TEXT)
    _page(doc, 2)
    rows = [['mail"', 'in."', 'should remember (disapproval)."'],
            ['"Would you take me out this week?"', '"We haven\'t gone out in weeks."', '"You are neglecting me."']]
    cells = [TableCell(text=t, start_row_offset_idx=r, end_row_offset_idx=r + 1, start_col_offset_idx=c,
                       end_col_offset_idx=c + 1) for r, row in enumerate(rows) for c, t in enumerate(row)]
    box = BoundingBox(l=71, t=798, r=539, b=677, coord_origin=CoordOrigin.BOTTOMLEFT)
    doc.add_table(data=TableData(num_rows=2, num_cols=3, table_cells=cells),
                  prov=ProvenanceItem(page_no=2, bbox=box, charspan=(0, 0)))
    md = _paragraphs(structured_markdown(doc))
    assert md[-1] == THREE_COLUMN_TABLE + (
        '\n| "Would you bring in the mail" | "The mail hasn\'t been brought in." '
        '| "You forgot to bring in the mail. You should remember (disapproval)." |'
        '\n| "Would you take me out this week?" | "We haven\'t gone out in weeks." | "You are neglecting me." |'
    )


def test_a_paragraph_after_the_chart_is_never_cut_into_columns():
    """A running paragraph below a chart crosses the column gaps with its letters; only cells Docling
    glued together leave the gaps empty, so only those are cut apart."""
    doc = DoclingDocument(name="t")
    _three_column_chart(doc)
    para = "When a man can listen to a woman's feelings without getting angry and frustrated, he gives her a gift."
    _add(doc, para, (58, 540), 100, 60, DocItemLabel.TEXT)
    _add(doc, "THE ART OF EMPOWERING A MAN", (180, 420), 50, 40, DocItemLabel.SECTION_HEADER)

    def text_in(page, box):  # a paragraph's letters fill the page, gaps included
        return "some words"

    md = _paragraphs(structured_markdown(doc, text_in=text_in))
    assert md[-3:] == [THREE_COLUMN_TABLE, para, "## THE ART OF EMPOWERING A MAN"]


def test_title_read_after_the_first_row_does_not_end_the_chart():
    doc = DoclingDocument(name="t")
    _page(doc)
    _add(doc, "What She Should Say (brief and direct)", (80, 191), 231, 205, DocItemLabel.TEXT)
    _add(doc, "What She Should Not Say (indirect)", (213, 346), 231, 205, DocItemLabel.SECTION_HEADER)
    _add(doc, "What He Hears When She is Indirect", (378, 523), 231, 205, DocItemLabel.TEXT)
    _add(doc, "WHAT HE MAY HEAR WHEN SHE IS NONDIRECT", (163, 436), 261, 250, DocItemLabel.SECTION_HEADER)
    _add(doc, '"Would you pick up the kids?"', COL1, 201, 178, DocItemLabel.TEXT)
    _add(doc, '"The kids need to be picked up and I can\'t do it."', COL2, 201, 178, DocItemLabel.TEXT)
    _add(doc, '"If you can pick them up you should (demand)."', COL3, 201, 164, DocItemLabel.TEXT)
    md = _paragraphs(structured_markdown(doc))
    assert any(b.startswith("| What She Should Say") for b in md)
    assert "## WHAT HE MAY HEAR WHEN SHE IS NONDIRECT" in md


def test_an_unrelated_table_on_the_same_page_is_not_joined_to_the_chart():
    from docling_core.types.doc import TableCell, TableData

    doc = DoclingDocument(name="t")
    _three_column_chart(doc)
    cells = [TableCell(text=t, start_row_offset_idx=0, end_row_offset_idx=1, start_col_offset_idx=c,
                       end_col_offset_idx=c + 1) for c, t in enumerate(["A", "B", "C"])]
    box = BoundingBox(l=71, t=90, r=539, b=60, coord_origin=CoordOrigin.BOTTOMLEFT)
    doc.add_table(data=TableData(num_rows=1, num_cols=3, table_cells=cells), prov=ProvenanceItem(page_no=1, bbox=box, charspan=(0, 0)))
    md = _paragraphs(structured_markdown(doc))
    assert md[-2] == THREE_COLUMN_TABLE and md[-1].startswith("| A")


def test_a_line_below_the_chart_with_a_wide_space_is_not_cut():
    """A short sentence whose word space happens to sit over a column gap has no cell beside it."""
    doc = DoclingDocument(name="t")
    _three_column_chart(doc)
    _add(doc, "Remember to ask again tomorrow.", (72, 300), 60, 50, DocItemLabel.TEXT)
    md = _paragraphs(structured_markdown(doc, text_in=lambda page, box: "" if box[2] - box[0] < 20 else "x"))
    assert md[-2:] == [THREE_COLUMN_TABLE, "Remember to ask again tomorrow."]


def _needs_chart(doc, two_boxes=False):
    """Pages 81-82 of "Men Are from Mars": the chart starts at the foot of page 81 with its two
    headers glued into one piece (Docling's box covers only the first) and one row; rows 2-6 are on
    page 82."""
    _page(doc)
    _body(doc, "Most of our complex emotional needs can be summarized as love.", 290)
    _add(doc, "The Primary Love Needs of Women and Men", (184, 414), 127, 116, DocItemLabel.SECTION_HEADER)
    _add(doc, "Here are the different kinds of love listed side by side:", (58, 334), 98, 87, DocItemLabel.TEXT)
    if two_boxes:  # as Docling gives it: one piece of text, one box per header
        _add(doc, "Women Need To Receive Men Need To Receive", (112, 234), 68, 57, DocItemLabel.TEXT)
        item = doc.texts[-1]
        item.prov[0].charspan = (0, 21)
        box = BoundingBox(l=318, t=68, r=425, b=57, coord_origin=CoordOrigin.BOTTOMLEFT)
        item.prov.append(ProvenanceItem(page_no=1, bbox=box, charspan=(22, 41)))
    else:  # glued, with a box over the first header only
        _add(doc, "Women Need To Receive Men Need To Receive", (111, 234), 68, 57, DocItemLabel.TEXT)
    _add(doc, "1. Caring", (75, 122), 53, 42, DocItemLabel.TEXT)
    _add(doc, "1. Trust", (279, 319), 53, 42, DocItemLabel.TEXT)
    _page(doc, 2)
    left = ["Understanding", "Respect", "Devotion", "Validation", "Reassurance"]
    right = ["Acceptance", "Appreciation", "Admiration", "Approval", "Encouragement"]
    for k, (a, b) in enumerate(zip(left, right, strict=True)):
        top = 795 - 15 * k
        _add(doc, a, (75, 163), top, top - 11, page=2, marker=f"{k + 2}.")
        _add(doc, b, (279, 370), top, top - 11, page=2, marker=f"{k + 2}.")
    _add(doc, "Understanding Your Primary Needs", (207, 391), 706, 695, DocItemLabel.SECTION_HEADER, page=2)


NEEDS_ROWS = (
    "| --- | --- |\n"
    "| 1. Caring | 1. Trust |\n"
    "| 2. Understanding | 2. Acceptance |\n"
    "| 3. Respect | 3. Appreciation |\n"
    "| 4. Devotion | 4. Admiration |\n"
    "| 5. Validation | 5. Approval |\n"
    "| 6. Reassurance | 6. Encouragement |"
)


def test_chart_starting_at_the_foot_of_a_page_with_a_header_in_two_boxes():
    """Docling gives the two headers as one text with a box for each: the boxes split it."""
    doc = DoclingDocument(name="t")
    _needs_chart(doc, two_boxes=True)
    md = _paragraphs(structured_markdown(doc))
    assert md[-3:] == [
        "Here are the different kinds of love listed side by side:",
        "| Women Need To Receive | Men Need To Receive |\n" + NEEDS_ROWS,
        "## Understanding Your Primary Needs",
    ]


def test_a_paragraph_running_over_a_page_break_is_not_split_by_its_boxes():
    doc = DoclingDocument(name="t")
    _page(doc)
    _page(doc, 2)
    _body(doc, "Men and women get their feelings hurt most easily when", 100)
    item = doc.texts[-1]
    item.prov[0].charspan = (0, 20)
    box = BoundingBox(l=58, t=790, r=536, b=760, coord_origin=CoordOrigin.BOTTOMLEFT)
    item.prov.append(ProvenanceItem(page_no=2, bbox=box, charspan=(21, 54)))
    assert _paragraphs(structured_markdown(doc)) == ["Men and women get their feelings hurt most easily when"]


def test_a_glued_header_with_one_box_is_cut_with_the_page_text():
    doc = DoclingDocument(name="t")
    _needs_chart(doc)

    def text_in(page, box):
        left, _top, right, _bottom = box
        if page != 1 or right - left < 6:
            return ""  # the narrow strip just before the second column is empty on the page
        return "Women Need To Receive" if right <= 280 else "Men Need To Receive"

    md = _paragraphs(structured_markdown(doc, text_in=text_in))
    assert md[-3:] == [
        "Here are the different kinds of love listed side by side:",
        "| Women Need To Receive | Men Need To Receive |\n" + NEEDS_ROWS,
        "## Understanding Your Primary Needs",
    ]


def test_without_the_page_text_the_glued_header_stays_text_and_the_rows_join():
    doc = DoclingDocument(name="t")
    _needs_chart(doc)
    md = _paragraphs(structured_markdown(doc))
    assert md[-3:] == [
        "Women Need To Receive Men Need To Receive",
        "| 1. Caring | 1. Trust |\n" + NEEDS_ROWS.split("\n", 2)[2].join(["| --- | --- |\n", ""]),
        "## Understanding Your Primary Needs",
    ]


def test_an_item_in_two_boxes_is_never_half_taken_by_a_chart():
    """Lecture slide: "Early layers" + "Edges and simple textures" is one Docling item with two
    boxes; a chart that takes only one part would drop the other's words."""
    doc = DoclingDocument(name="t")
    _page(doc)
    _add(doc, "Traditional ML", (75, 200), 500, 490, DocItemLabel.TEXT)
    _add(doc, "Deep learning", (300, 420), 500, 490, DocItemLabel.TEXT)
    _add(doc, "Edge patterns", (75, 200), 480, 470, DocItemLabel.TEXT)
    _add(doc, "Early layers Edges and simple textures", (300, 360), 480, 470, DocItemLabel.TEXT)
    item = doc.texts[-1]
    item.prov[0].charspan = (0, 12)
    box = BoundingBox(l=300, t=300, r=420, b=290, coord_origin=CoordOrigin.BOTTOMLEFT)  # far below the chart
    item.prov.append(ProvenanceItem(page_no=1, bbox=box, charspan=(13, 38)))
    _add(doc, "Texture", (75, 200), 460, 450, DocItemLabel.TEXT)
    _add(doc, "Middle layers", (300, 420), 460, 450, DocItemLabel.TEXT)
    md = structured_markdown(doc)
    assert "Edges and simple textures" in md and "Early layers" in md
    assert md.count("Early layers") == 1


def test_glued_cells_read_before_the_rest_of_their_row_still_join_the_chart():
    """Page 148 read with pypdfium2 (desktop copy, 2026-12-22): the last rows' right cells come after a
    piece that glued the next row's left and middle cells; the chart used to end there, cutting off
    the last two rows."""
    doc = DoclingDocument(name="t")
    _three_column_chart(doc)
    _add(doc, '"Would you clean up the backyard?"', COL1, 107, 84, DocItemLabel.TEXT)
    _add(doc, '"The backyard is really a mess."', (208, 346), 107, 97, DocItemLabel.TEXT)
    _add(doc, '"Would you bring in the mail?" "The mail is not in."', (73, 349), 53, 43, DocItemLabel.TEXT)
    _add(doc, '"You didn\'t clean up the yard (rejection)."', COL3, 107, 57, DocItemLabel.TEXT)
    _add(doc, '"You forgot the mail (disapproval)."', COL3, 53, 43, DocItemLabel.TEXT)
    words = {COL1: '"Would you bring in the mail?"', COL2: '"The mail is not in."'}

    def text_in(page, box):
        left, _top, right, _bottom = box
        return next((t for (lo, hi), t in words.items() if lo - 2 <= left and right <= hi + 2), "")

    md = _paragraphs(structured_markdown(doc, text_in=text_in))
    assert md[-1] == THREE_COLUMN_TABLE + (
        '\n| "Would you clean up the backyard?" | "The backyard is really a mess." '
        '| "You didn\'t clean up the yard (rejection)." |'
        '\n| "Would you bring in the mail?" | "The mail is not in." | "You forgot the mail (disapproval)." |'
    )


def test_a_letter_just_past_a_tight_column_edge_does_not_stop_the_cut():
    """pypdfium2 gives column boxes a few points tighter than the printed text: the last letter of a
    cell reaches into the gap's edge (page 148, "…bring in the" ends at 199, the column at 195)."""
    doc = DoclingDocument(name="t")
    _three_column_chart(doc)
    _add(doc, '"Would you bring in the mail?" "The mail is not in."', (73, 349), 53, 43, DocItemLabel.TEXT)
    _add(doc, '"You forgot the mail (disapproval)."', COL3, 53, 43, DocItemLabel.TEXT)
    words = {COL1: '"Would you bring in the mail?"', COL2: '"The mail is not in."'}

    def text_in(page, box):
        left, _top, right, _bottom = box
        if 199 <= left < 201 and right <= 207:  # the gap after column 1: its first points hold the "e" of "the"
            return "e"
        return next((t for (lo, hi), t in words.items() if lo - 2 <= left and right <= hi + 2), "")

    md = _paragraphs(structured_markdown(doc, text_in=text_in))
    assert md[-1].endswith('\n| "Would you bring in the mail?" | "The mail is not in." | "You forgot the mail (disapproval)." |')


def _cross_page(doc, parts):
    """One piece Docling read over a page break: ``parts`` = [(text, side, top, bottom, page)], a box each."""
    text = " ".join(t for t, *_ in parts)
    provs, at = [], 0
    for t, (left, right), top, bottom, page in parts:
        box = BoundingBox(l=left, t=top, r=right, b=bottom, coord_origin=CoordOrigin.BOTTOMLEFT)
        provs.append(ProvenanceItem(page_no=page, bbox=box, charspan=(at, at + len(t))))
        at += len(t) + 1
    item = doc.add_text(label=DocItemLabel.TEXT, text=text, prov=provs[0])
    item.prov.extend(provs[1:])
    return item


def test_a_last_row_running_onto_the_next_page_stays_in_the_chart():
    """Mars p101-102 and p102-103: the last row's cells go on at the top of the next page, and Docling
    read a cell with its continuation as one piece with a box on each page. The chart used to end
    before that row, and its words came out mixed as text."""
    doc = DoclingDocument(name="t")
    _page(doc, 1)
    _page(doc, 2)
    _add(doc, "Her Question", LEFT, 300, 289, DocItemLabel.SECTION_HEADER)
    _add(doc, "What He Hears", RIGHT, 300, 289, DocItemLabel.SECTION_HEADER)
    _add(doc, "When he is late she says why.", LEFT, 280, 260, DocItemLabel.TEXT)
    _add(doc, "He hears there is no reason.", RIGHT, 280, 260, DocItemLabel.TEXT)
    _add(doc, "She could say please stop", LEFT, 60, 36, DocItemLabel.TEXT)
    _cross_page(doc, [("He says sorry, take a breath", RIGHT, 60, 36, 1), ("talking to me like that.", LEFT, 795, 760, 2)])
    _add(doc, "and listen to her.", RIGHT, 795, 760, DocItemLabel.TEXT, page=2)
    _body(doc, "A paragraph after the chart runs across the whole page and is not part of it.", 700, page=2)
    md = _paragraphs(structured_markdown(doc))
    assert md == [
        "| Her Question | What He Hears |\n"
        "| --- | --- |\n"
        "| When he is late she says why. | He hears there is no reason. |\n"
        "| She could say please stop talking to me like that. | He says sorry, take a breath and listen to her. |",
        "A paragraph after the chart runs across the whole page and is not part of it.",
    ]


def test_numbered_lists_paired_row_by_row_are_a_chart():
    """Chapter 8: 'She tries to change ...' (4 lines) on the left, 'He feels unloved ...' (2 lines) on
    the right; the right column leaves a gap so item 3 still starts beside item 3. Read as one list,
    each right item would lose the left item it answers."""
    doc = DoclingDocument(name="t")
    _page(doc)
    _add(doc, "Mistakes Woman Commonly Make When He Doesn't Feel Loved", (58, 400), 520, 508,
         DocItemLabel.SECTION_HEADER)
    rows = [("She tries to improve his behavior.", 2, "He feels she doesn't trust him.", 2),
            ("She tries to change his behavior by sharing her upset.", 4, "He feels she doesn't accept him.", 2),
            ("She doesn't acknowledge what he does.", 2, "He feels taken for granted.", 2)]
    top = 495
    for n, (left, l_lines, right, r_lines) in enumerate(rows, start=1):
        _add(doc, left, LEFT, top, top - 13 * l_lines, marker=f"{n}.")
        _add(doc, right, RIGHT, top, top - 13 * r_lines, marker=f"{n}.")
        top -= 13 * max(l_lines, r_lines) + 2
    _body(doc, "When a man feels loved he is able to love in return.", 300)
    assert _paragraphs(structured_markdown(doc))[1:] == [
        "| 1. She tries to improve his behavior. | 1. He feels she doesn't trust him. |\n"
        "| --- | --- |\n"
        "| 2. She tries to change his behavior by sharing her upset. | 2. He feels she doesn't accept him. |\n"
        "| 3. She doesn't acknowledge what he does. | 3. He feels taken for granted. |",
        "When a man feels loved he is able to love in return.",
    ]
