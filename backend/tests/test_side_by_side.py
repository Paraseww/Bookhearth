"""Pieces printed side by side in two columns, with rows that line up, are a chart.

Docling reads such a chart piece by piece in a mixed order (left 1, right 1,
left 2, left 3, right 2, ...). Positions show what belongs together: pieces on
both sides that start at the same height form one row.
"""
from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem, Size

from app.services.docling_export import structured_markdown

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
