"""Contents pages rebuilt from positions: titles on the left, page numbers on the right."""
from docling_core.types.doc import (
    BoundingBox,
    CoordOrigin,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)

from app.services.contents_layout import (
    CONTENTS_END,
    CONTENTS_START,
    ContentsEntry,
    contents_markdown,
    parse_contents_markdown,
    rebuild_contents,
)
from app.services.docling_service import post_process_docling_markdown
from app.services.tts_service import TTSService

PAGE_H = 842.0
ROW_H = 12.0


def _row_top(row: int) -> float:
    return 140.0 + row * 24.0


def _cell(row: int, col: int, text: str, left: float, right: float, top: float = None) -> TableCell:
    top = _row_top(row) if top is None else top
    return TableCell(
        bbox=BoundingBox(l=left, t=top, r=right, b=top + ROW_H, coord_origin=CoordOrigin.TOPLEFT),
        row_span=1, col_span=1,
        start_row_offset_idx=row, end_row_offset_idx=row + 1,
        start_col_offset_idx=col, end_col_offset_idx=col + 1,
        text=text,
    )


def _prov(left, top, right, bottom):
    """Docling stores item boxes with a bottom-left origin; tests give top-left numbers."""
    return ProvenanceItem(
        page_no=1,
        bbox=BoundingBox(l=left, t=PAGE_H - top, r=right, b=PAGE_H - bottom, coord_origin=CoordOrigin.BOTTOMLEFT),
        charspan=(0, 1),
    )


def _doc(cells, n_rows, loose=()):
    """A one-page document: a 'Contents' heading, a document_index table and loose text items."""
    doc = DoclingDocument(name="t")
    doc.add_page(page_no=1, size=Size(width=595.0, height=PAGE_H))
    doc.add_heading("Contents", level=1, prov=_prov(57, 100, 140, 118))
    data = TableData(table_cells=cells, num_rows=n_rows, num_cols=2)
    doc.add_table(data=data, label=DocItemLabel.DOCUMENT_INDEX,
                  prov=_prov(56, _row_top(0) - 2, 538, _row_top(n_rows - 1) + ROW_H + 2))
    for row, text, left, right in loose:
        top = _row_top(row)
        doc.add_text(label=DocItemLabel.TEXT, text=text, prov=_prov(left, top, right, top + ROW_H))
    doc.add_text(label=DocItemLabel.TEXT, text="After the contents.", prov=_prov(57, 700, 400, 712))
    return doc


def _book_like_doc():
    """Like the real book: some numbers inside the table, some dropped out as loose text."""
    cells = [
        _cell(0, 0, "Introduction\xa0____________________________ i", 57, 534),
        _cell(1, 0, "Chapter\xa01: Men Are from Mars\xa0 \xa0 \xa0", 57, 377),
        _cell(1, 1, "1\xa0", 525, 535),
        _cell(2, 0, "Chapter\xa02: Mr. Fix-\xad--It and the Committee ", 57, 406),
        _cell(2, 1, "4\xa0", 525, 535),
        _cell(3, 0, "Chapter\xa03: Men Go to Their Caves\xa0 \xa0", 57, 360),
        _cell(4, 0, "Chapter\xa04: How to Motivate\xa0 \xa0", 57, 324),
        _cell(5, 0, "Chapter\xa05: Keeping the Magic Alive", 57, 313),
        _cell(5, 1, " \xa0 \xa0 \xa0122\xa0", 490, 541),
    ]
    loose = [(3, "12", 525, 541), (4, "18", 525, 544)]
    return _doc(cells, 6, loose)


def _export(doc):
    blocks = rebuild_contents(doc)
    md = doc.export_to_markdown()
    for marker, block in blocks.items():
        md = md.replace(marker, block)
    return post_process_docling_markdown(md)


# ---------------------------------------------------------------------------
# Pairing titles and numbers by position
# ---------------------------------------------------------------------------
def test_loose_numbers_are_paired_with_the_title_on_the_same_line():
    md = _export(_book_like_doc())

    assert parse_contents_markdown(md) == [
        ContentsEntry("Introduction", "i"),
        ContentsEntry("Chapter 1: Men Are from Mars", "1"),
        ContentsEntry("Chapter 2: Mr. Fix-It and the Committee", "4"),
        ContentsEntry("Chapter 3: Men Go to Their Caves", "12"),
        ContentsEntry("Chapter 4: How to Motivate", "18"),
        ContentsEntry("Chapter 5: Keeping the Magic Alive", "122"),
    ]


def test_loose_numbers_and_the_old_table_are_gone():
    md = _export(_book_like_doc())

    assert "|" not in md
    assert "____" not in md
    assert "\n12\n" not in f"\n{md}\n" and "\n18\n" not in f"\n{md}\n"
    assert md.count(CONTENTS_START) == 1 and md.count(CONTENTS_END) == 1


def test_text_around_the_contents_is_kept_in_order():
    md = _export(_book_like_doc())

    assert md.index("Contents") < md.index(CONTENTS_START) < md.index("After the contents.")


def test_title_that_wraps_onto_two_lines_is_joined():
    cells = [
        _cell(0, 0, "Chapter 1: A Very Long Title That", 57, 400),
        _cell(1, 0, "keeps going on the next line", 57, 300),
        _cell(1, 1, "7", 525, 535),
        _cell(2, 0, "Chapter 2: Short", 57, 200),
        _cell(2, 1, "15", 525, 541),
    ]
    md = _export(_doc(cells, 3))

    assert parse_contents_markdown(md) == [
        ContentsEntry("Chapter 1: A Very Long Title That keeps going on the next line", "7"),
        ContentsEntry("Chapter 2: Short", "15"),
    ]


def test_part_without_a_number_becomes_a_group_heading():
    cells = [
        _cell(0, 0, "Part One", 57, 150),
        _cell(1, 0, "Chapter 1: Beginnings", 57, 250),
        _cell(1, 1, "3", 525, 535),
        _cell(2, 0, "Chapter 2: Middles", 57, 250),
        _cell(2, 1, "20", 525, 541),
    ]
    md = _export(_doc(cells, 3))

    assert parse_contents_markdown(md) == [
        ContentsEntry("Part One", None, group=True),
        ContentsEntry("Chapter 1: Beginnings", "3"),
        ContentsEntry("Chapter 2: Middles", "20"),
    ]


def test_dot_leaders_in_one_cell_are_split():
    cells = [
        _cell(0, 0, "Preface . . . . . . . . . . . . xi", 57, 534),
        _cell(1, 0, "Chapter 1: Start .............. 1", 57, 534),
    ]
    md = _export(_doc(cells, 2))

    assert parse_contents_markdown(md) == [ContentsEntry("Preface", "xi"), ContentsEntry("Chapter 1: Start", "1")]


def test_a_number_that_belongs_to_the_title_is_not_taken_as_the_page():
    cells = [
        _cell(0, 0, "Chapter 1", 57, 120),
        _cell(0, 1, "9", 525, 535),
        _cell(1, 0, "Chapter 2", 57, 120),
        _cell(1, 1, "30", 525, 541),
    ]
    md = _export(_doc(cells, 2))

    assert parse_contents_markdown(md) == [ContentsEntry("Chapter 1", "9"), ContentsEntry("Chapter 2", "30")]


def test_falls_back_to_docling_when_pairing_is_unclear():
    """Mostly numberless rows: not confident, so the block is left as Docling made it."""
    cells = [_cell(i, 0, f"Some line {chr(65 + i)} of text", 57, 300) for i in range(5)]
    cells += [_cell(5, 0, "Chapter 1: Only one with a page", 57, 300), _cell(5, 1, "9", 525, 535)]
    doc = _doc(cells, 6)

    assert rebuild_contents(doc) == {}
    assert CONTENTS_START not in _export(_doc(cells, 6))


# ---------------------------------------------------------------------------
# Markdown format, reading it back, narration
# ---------------------------------------------------------------------------
def test_markdown_round_trip_keeps_brackets_and_braces():
    entries = [
        ContentsEntry("Part [One]", None, group=True),
        ContentsEntry("Chapter 1: (Begin) {x}", "5"),
        ContentsEntry("1.1 Sub {y}", "6", level=1),
        ContentsEntry("No page here", None, level=2),
    ]

    assert parse_contents_markdown(contents_markdown(entries)) == entries


def test_narration_reads_titles_but_not_page_numbers():
    md = _export(_book_like_doc())

    spoken = TTSService.strip_markdown(md)

    assert "Chapter 3: Men Go to Their Caves" in spoken
    assert "page" not in spoken.lower()
    assert "12" not in spoken and "122" not in spoken
    assert "echo:contents" not in spoken


# ---------------------------------------------------------------------------
# Wired into the Docling extraction
# ---------------------------------------------------------------------------
def test_docling_extraction_outputs_the_rebuilt_contents(tmp_path, monkeypatch):
    from app.services.docling_service import DoclingService

    svc = DoclingService(storage_dir=str(tmp_path))
    doc = _book_like_doc()
    fake_converter = type("C", (), {"convert": lambda self, *a, **k: type("R", (), {"document": doc})()})()
    monkeypatch.setattr(svc, "_get_converter", lambda ocr=False: fake_converter)

    _raw, md = svc._docling_markdown("book.pdf", 1, 1)

    assert ContentsEntry("Chapter 4: How to Motivate", "18") in parse_contents_markdown(md)
    assert "|" not in md


# ---------------------------------------------------------------------------
# Front sections with a contents page show only the contents
# ---------------------------------------------------------------------------
def _with_cover_text(doc):
    doc.add_text(label=DocItemLabel.TEXT, text="Scanned by Some Scanner, proofed by someone.",
                 prov=_prov(57, 40, 500, 52))
    return doc


def test_contents_only_keeps_just_the_contents():
    from app.services.contents_layout import contents_only

    md = _export(_with_cover_text(_book_like_doc()))

    only = contents_only(md)

    assert only.startswith("## Contents\n\n" + CONTENTS_START)
    assert only.endswith(CONTENTS_END)
    assert "Scanned by" not in only and "After the contents." not in only
    assert len(parse_contents_markdown(only)) == 6


def test_contents_only_without_a_contents_block_returns_none():
    from app.services.contents_layout import contents_only

    assert contents_only("# Cover\n\nJust a cover page.") is None


def _fake_docling(svc, monkeypatch, doc):
    conv = type("C", (), {"convert": lambda self, *a, **k: type("R", (), {"document": doc})()})()
    monkeypatch.setattr(svc, "_get_converter", lambda ocr=False: conv)


def test_front_section_with_contents_shows_only_contents(tmp_path, monkeypatch):
    from app.services.docling_service import DoclingService

    svc = DoclingService(storage_dir=str(tmp_path))
    _fake_docling(svc, monkeypatch, _with_cover_text(_book_like_doc()))
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4")

    res = svc.enhance_chapter(book_id="b1", chapter_id="b1_ch_1", pdf_path=str(pdf),
                              start_page=1, end_page=1, title="Front Matter", kind="front")

    text = res["enhanced_layout_text"]
    assert text.startswith("# Front Matter\n\n## Contents\n\n" + CONTENTS_START)
    assert "Scanned by" not in text
    assert len(parse_contents_markdown(text)) == 6


def test_normal_chapter_keeps_all_its_text(tmp_path, monkeypatch):
    from app.services.docling_service import DoclingService

    svc = DoclingService(storage_dir=str(tmp_path))
    _fake_docling(svc, monkeypatch, _with_cover_text(_book_like_doc()))
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4")

    res = svc.enhance_chapter(book_id="b1", chapter_id="b1_ch_2", pdf_path=str(pdf),
                              start_page=1, end_page=1, title="Chapter 1", kind="chapter")

    assert "Scanned by" in res["enhanced_layout_text"]
    assert "After the contents." in res["enhanced_layout_text"]


def test_callers_pass_the_section_kind(tmp_path, monkeypatch):
    """The background worker tells enhance_chapter which sections are front matter."""
    from app.services.docling_service import DoclingService

    svc = DoclingService(storage_dir=str(tmp_path))
    monkeypatch.setattr("app.services.docling_service.time.sleep", lambda s: None)
    seen = []
    monkeypatch.setattr(svc, "enhance_chapter", lambda **kw: seen.append((kw["chapter_id"], kw.get("kind"))))
    started = []
    monkeypatch.setattr(
        "app.services.docling_service.threading.Thread",
        lambda target, **kw: started.append(target) or type("T", (), {"start": lambda self: None})(),
    )
    chapters = [{"id": "b1_ch_1", "start_page": 1, "end_page": 1, "kind": "front"},
                {"id": "b1_ch_2", "start_page": 2, "end_page": 2}]

    svc._start_prefetch("b1", chapters, "x.pdf")
    started[0]()

    assert sorted(seen) == [("b1_ch_1", "front"), ("b1_ch_2", "chapter")]


# ---------------------------------------------------------------------------
# More contents formats (positions decide, not wording)
# ---------------------------------------------------------------------------
def _pairs(md):
    return [(e.title, e.page) for e in parse_contents_markdown(md)]


def test_chapter_number_column_on_the_left_is_not_the_page():
    """'2  Middles' has no page: the 2 on the left is the chapter number, not a page."""
    cells = [
        _cell(0, 0, "1", 57, 65), _cell(0, 1, "Beginnings", 80, 160), _cell(0, 2, "3", 525, 535),
        _cell(1, 0, "2", 57, 65), _cell(1, 1, "Middles", 80, 140),
        _cell(2, 0, "3", 57, 65), _cell(2, 1, "Ends", 80, 120), _cell(2, 2, "20", 525, 541),
        _cell(3, 0, "4", 57, 65), _cell(3, 1, "Afterwards", 80, 170), _cell(3, 2, "31", 525, 541),
    ]
    md = _export(_doc(cells, 4))

    assert _pairs(md) == [("1 Beginnings", "3"), ("2 Middles", None), ("3 Ends", "20"), ("4 Afterwards", "31")]


def test_wrapped_title_whose_second_line_starts_with_a_capital_is_joined():
    """The first line runs almost to the page column, so it wrapped: join it with the next line."""
    cells = [
        _cell(0, 0, "Chapter 1: The Long Road That Goes Through", 57, 470),
        _cell(1, 0, "Home", 57, 100), _cell(1, 1, "12", 525, 541),
        _cell(2, 0, "Chapter 2: Short", 57, 200), _cell(2, 1, "20", 525, 541),
    ]
    md = _export(_doc(cells, 3))

    assert _pairs(md) == [("Chapter 1: The Long Road That Goes Through Home", "12"), ("Chapter 2: Short", "20")]


def test_page_number_on_the_first_line_of_a_wrapped_title():
    """The continuation sits closer to its line than entries sit to each other."""
    cells = [
        _cell(0, 0, "Chapter 1: A Long Title That Wraps", 57, 400, top=140), _cell(0, 1, "5", 525, 535, top=140),
        _cell(1, 0, "Onto Another Line", 57, 200, top=154),
        _cell(2, 0, "Chapter 2: Next", 57, 200, top=188), _cell(2, 1, "9", 525, 535, top=188),
        _cell(3, 0, "Chapter 3: Last", 57, 200, top=212), _cell(3, 1, "14", 525, 541, top=212),
    ]
    md = _export(_doc(cells, 4))

    assert _pairs(md) == [
        ("Chapter 1: A Long Title That Wraps Onto Another Line", "5"),
        ("Chapter 2: Next", "9"),
        ("Chapter 3: Last", "14"),
    ]


def test_indented_sections_get_a_deeper_level():
    cells = [
        _cell(0, 0, "Part One", 57, 130),
        _cell(1, 0, "Chapter 1: Getting Started", 57, 260), _cell(1, 1, "3", 525, 535),
        _cell(2, 0, "1.1 Installing", 80, 200), _cell(2, 1, "4", 525, 535),
        _cell(3, 0, "1.2 First Steps", 80, 200), _cell(3, 1, "9", 525, 535),
        _cell(4, 0, "Chapter 2: Going Further", 57, 260), _cell(4, 1, "15", 525, 541),
    ]
    md = _export(_doc(cells, 5))

    assert parse_contents_markdown(md) == [
        ContentsEntry("Part One", None, group=True),
        ContentsEntry("Chapter 1: Getting Started", "3"),
        ContentsEntry("1.1 Installing", "4", level=1),
        ContentsEntry("1.2 First Steps", "9", level=1),
        ContentsEntry("Chapter 2: Going Further", "15"),
    ]


def test_contents_without_any_page_numbers_becomes_a_plain_list():
    cells = [_cell(i, 0, t, 57, 260) for i, t in enumerate(["Prologue", "The Storm", "The Harbour", "Epilogue"])]
    md = _export(_doc(cells, 4))

    assert parse_contents_markdown(md) == [ContentsEntry(t, None) for t in
                                           ["Prologue", "The Storm", "The Harbour", "Epilogue"]]
    assert "|" not in md


def test_narration_skips_all_contents_tags():
    md = contents_markdown([ContentsEntry("Part One", None, group=True), ContentsEntry("Prologue", None),
                            ContentsEntry("1.1 Sub", "4", level=1)])

    spoken = TTSService.strip_markdown(md)

    assert "{{" not in spoken and "Prologue" in spoken and "Part One" in spoken
