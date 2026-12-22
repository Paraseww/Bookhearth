"""Chapter markdown built from Docling's structure labels instead of its flat export."""
from docling_core.types.doc import BoundingBox, DocItemLabel, DoclingDocument, ProvenanceItem

from app.services.docling_export import structured_markdown


def _prov(page: int, text: str) -> ProvenanceItem:
    return ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, len(text)))


def _text(doc: DoclingDocument, text: str, page: int = 1, label: DocItemLabel = DocItemLabel.TEXT) -> None:
    doc.add_text(label=label, text=text, prov=_prov(page, text))


def _paragraphs(md: str) -> list:
    return [b for b in md.split("\n\n") if b.strip()]


def test_headers_and_footers_dropped():
    doc = DoclingDocument(name="t")
    _text(doc, "THE GREAT NOVEL", 1, DocItemLabel.PAGE_HEADER)
    _text(doc, "The story begins here.", 1)
    _text(doc, "47", 1, DocItemLabel.PAGE_FOOTER)
    md = structured_markdown(doc)
    assert "THE GREAT NOVEL" not in md
    assert "47" not in md
    assert md.strip() == "The story begins here."


def test_paragraph_split_across_pages_is_joined():
    doc = DoclingDocument(name="t")
    _text(doc, "he walked to the", 1)
    _text(doc, "store", 2)
    assert _paragraphs(structured_markdown(doc)) == ["he walked to the store"]


def test_paragraph_joined_across_dropped_header_and_footer():
    doc = DoclingDocument(name="t")
    _text(doc, "he walked to the", 1)
    _text(doc, "12", 1, DocItemLabel.PAGE_FOOTER)
    _text(doc, "THE GREAT NOVEL", 2, DocItemLabel.PAGE_HEADER)
    _text(doc, "store", 2)
    assert _paragraphs(structured_markdown(doc)) == ["he walked to the store"]


def test_hyphenated_word_across_pages_is_joined():
    doc = DoclingDocument(name="t")
    _text(doc, "an exam-", 1)
    _text(doc, "ple of it", 2)
    assert _paragraphs(structured_markdown(doc)) == ["an example of it"]


def test_finished_sentence_not_joined():
    doc = DoclingDocument(name="t")
    _text(doc, "The end.", 1)
    _text(doc, "next", 2)
    assert _paragraphs(structured_markdown(doc)) == ["The end.", "next"]


def test_same_page_paragraphs_not_joined():
    doc = DoclingDocument(name="t")
    _text(doc, "a line with no stop", 1)
    _text(doc, "another one", 1)
    assert _paragraphs(structured_markdown(doc)) == ["a line with no stop", "another one"]


def test_footnotes_move_to_notes():
    doc = DoclingDocument(name="t")
    _text(doc, "Body text one.", 1)
    _text(doc, "1 A footnote about it.", 1, DocItemLabel.FOOTNOTE)
    _text(doc, "Body text two.", 1)
    md = structured_markdown(doc)
    body, _, notes = md.partition("**Notes**")
    assert "A footnote" not in body
    assert "- 1 A footnote about it." in notes
    assert "Body text one." in body and "Body text two." in body
    assert "\n\n---\n\n**Notes**\n\n" in md


def test_section_header_levels():
    doc = DoclingDocument(name="t")
    doc.add_heading("Part", level=1, prov=_prov(1, "Part"))
    doc.add_heading("Sub", level=2, prov=_prov(1, "Sub"))
    lines = structured_markdown(doc).splitlines()
    assert "## Part" in lines
    assert "### Sub" in lines


def test_title_is_level_one():
    doc = DoclingDocument(name="t")
    doc.add_title("Book", prov=_prov(1, "Book"))
    assert structured_markdown(doc).strip() == "# Book"


def test_enumerated_and_bulleted_lists():
    doc = DoclingDocument(name="t")
    doc.add_list_item("first", enumerated=True, marker="1.", prov=_prov(1, "first"))
    doc.add_list_item("second", enumerated=True, marker="2.", prov=_prov(1, "second"))
    _text(doc, "Between.", 1)
    doc.add_list_item("apple", enumerated=False, prov=_prov(1, "apple"))
    doc.add_list_item("pear", enumerated=False, prov=_prov(1, "pear"))
    assert _paragraphs(structured_markdown(doc)) == ["1. first\n2. second", "Between.", "- apple\n- pear"]


def test_pictures_dropped_and_captions_kept():
    doc = DoclingDocument(name="t")
    doc.add_picture(prov=_prov(1, "x"))
    _text(doc, "Figure 1: a map", 1, DocItemLabel.CAPTION)
    md = structured_markdown(doc)
    assert "<!-- image -->" not in md
    assert md.strip() == "*Figure 1: a map*"


# ---------------------------------------------------------------------------
# Wired into DoclingService
# ---------------------------------------------------------------------------
def _fake_converter(doc):
    result = type("R", (), {"document": doc})()
    return type("C", (), {"convert": lambda self, *a, **k: result})()


def test_cache_names_are_versioned(tmp_path):
    from app.services.docling_service import EXPORT_VERSION, DoclingService

    svc = DoclingService(storage_dir=str(tmp_path))
    assert EXPORT_VERSION >= 2
    assert svc._cache_path("b", "b_ch_1").endswith(f"b_b_ch_1.v{EXPORT_VERSION}.md")
    assert svc._plain_cache_path("b", "b_ch_1").endswith(f"b_b_ch_1.v{EXPORT_VERSION}.plain.md")


def test_old_unversioned_cache_is_ignored(tmp_path):
    from app.services.docling_service import DoclingService

    svc = DoclingService(storage_dir=str(tmp_path))
    (tmp_path / "docling_cache" / "b_b_ch_1.md").write_text("old flat export", encoding="utf-8")
    (tmp_path / "docling_cache" / "b_b_ch_1.plain.md").write_text("old plain", encoding="utf-8")

    assert svc.get_chapter_status("b", "b_ch_1") == "queued"
    assert svc.get_cached_markdown("b", "b_ch_1") is None


def test_purge_removes_every_file_of_the_book(tmp_path):
    from app.services.docling_service import DoclingService

    svc = DoclingService(storage_dir=str(tmp_path))
    cache = tmp_path / "docling_cache"
    for name in ("b_b_ch_1.md", "b_b_ch_1.v2.md", "b_b_ch_1.v2.quality.json", "z_z_ch_1.v2.md"):
        (cache / name).write_text("x", encoding="utf-8")

    svc.purge_book("b")

    assert sorted(p.name for p in cache.iterdir()) == ["z_z_ch_1.v2.md"]


def test_docling_markdown_uses_structure_and_returns_raw_and_cleaned(tmp_path, monkeypatch):
    from app.services import docling_service as ds

    doc = DoclingDocument(name="t")
    _text(doc, "RUNNING HEAD", 1, DocItemLabel.PAGE_HEADER)
    _text(doc, "he walked to the�", 1)
    _text(doc, "store", 2)
    svc = ds.DoclingService(storage_dir=str(tmp_path))
    monkeypatch.setattr(svc, "_get_converter", lambda ocr=False: _fake_converter(doc))
    monkeypatch.setattr(ds, "pages_needing_ocr", lambda *a, **k: [])

    raw, cleaned = svc._docling_markdown("book.pdf", 1, 2)

    assert "�" in raw  # the raw text keeps what clean-up removes (needed by the quality check)
    assert cleaned == ds.post_process_docling_markdown(raw)
    assert "RUNNING HEAD" not in cleaned
    assert cleaned.startswith("he walked to the")


def test_inline_formatting_stays_in_one_paragraph():
    # Docling stores a paragraph with bold or italic words as an inline group of pieces.
    doc = DoclingDocument(name="t")
    group = doc.add_inline_group()
    for piece in ("He said", "very", "loudly."):
        doc.add_text(label=DocItemLabel.TEXT, text=piece, parent=group, prov=_prov(1, piece))
    _text(doc, "Next paragraph.", 1)
    assert _paragraphs(structured_markdown(doc)) == ["He said very loudly.", "Next paragraph."]


def test_inline_paragraph_continues_on_next_page():
    doc = DoclingDocument(name="t")
    _text(doc, "he walked to the", 1)
    group = doc.add_inline_group()
    for piece in ("store", "quickly."):
        doc.add_text(label=DocItemLabel.TEXT, text=piece, parent=group, prov=_prov(2, piece))
    assert _paragraphs(structured_markdown(doc)) == ["he walked to the store quickly."]


# --- sentences cut by a page break ------------------------------------------
# A paragraph's box (prov.bbox) shows whether it fills the text column: a
# multi-line paragraph reaches the right edge, a short closing line does not.


def _boxed(doc: DoclingDocument, text: str, page: int, right: float, label: DocItemLabel = DocItemLabel.TEXT) -> None:
    prov = ProvenanceItem(page_no=page, bbox=BoundingBox(l=58, t=100, r=right, b=80), charspan=(0, len(text)))
    doc.add_text(label=label, text=text, prov=prov)


def test_full_width_paragraph_continues_with_capital_on_next_page():
    """'...his own Love' / 'Letter. Sometimes...': the next page starts with a capital."""
    doc = DoclingDocument(name="t")
    _boxed(doc, "If a man is upset he could also respond with his own Love", 1, right=537)
    _boxed(doc, "Letter. Sometimes I don't know what is bothering me.", 2, right=537)
    assert _paragraphs(structured_markdown(doc)) == [
        "If a man is upset he could also respond with his own Love Letter. Sometimes I don't know what is bothering me."
    ]


def test_short_closing_line_is_not_joined_to_next_page():
    """'I love you, Virginia' ends without a full stop but is a whole line of its own."""
    doc = DoclingDocument(name="t")
    _boxed(doc, "A long paragraph that fills the whole line of the column and ends here.", 1, right=537)
    _boxed(doc, "I love you, Virginia", 1, right=170)
    _boxed(doc, "P.S. The response I would like to hear.", 2, right=537)
    assert _paragraphs(structured_markdown(doc)) == [
        "A long paragraph that fills the whole line of the column and ends here.",
        "I love you, Virginia",
        "P.S. The response I would like to hear.",
    ]


def test_list_item_continues_on_next_page():
    """Question 18 of a numbered list runs over the page break."""
    doc = DoclingDocument(name="t")
    doc.add_list_item("How do you forgive?", enumerated=True, marker="17.", prov=_prov(1, "x"))
    doc.add_list_item("How are you supposed to talk lovingly if you", enumerated=True, marker="18.", prov=_prov(1, "x"))
    _text(doc, "haven't had eighteen years of practice?", 2)
    _text(doc, "The answer is the same.", 2)
    assert _paragraphs(structured_markdown(doc)) == [
        "17. How do you forgive?\n18. How are you supposed to talk lovingly if you haven't had eighteen years of practice?",
        "The answer is the same.",
    ]


def test_finished_list_item_is_not_joined_to_next_page():
    doc = DoclingDocument(name="t")
    doc.add_list_item("How do you forgive?", enumerated=True, marker="1.", prov=_prov(1, "x"))
    _text(doc, "and then the story goes on.", 2)
    assert _paragraphs(structured_markdown(doc)) == ["1. How do you forgive?", "and then the story goes on."]


def test_text_starting_with_a_bullet_sign_is_a_list_item():
    """Docling sometimes labels a bulleted line as text; the printed bullet says what it is."""
    doc = DoclingDocument(name="t")
    _text(doc, "Sharing your letters is important for the following reasons:", 1)
    _text(doc, "• It gives your partner an opportunity to support you.", 1)
    doc.add_list_item("It allows you to get the understanding you need.", enumerated=False, prov=_prov(2, "x"))
    assert _paragraphs(structured_markdown(doc)) == [
        "Sharing your letters is important for the following reasons:",
        "- It gives your partner an opportunity to support you.\n- It allows you to get the understanding you need.",
    ]


# --- a page-top heading Docling lists after the page's text ----------------------------------------------
# Real Docling output (Karafyllidis, page 19): "Chapter 1 Elements of Quantum Mechanics" is printed at the top
# of the page but comes last in reading order; the chapter cut then dropped the whole page before it.

from docling_core.types.doc import CoordOrigin  # noqa: E402


def _at(doc: DoclingDocument, text: str, page: int, top: float, bottom: float,
        label: DocItemLabel = DocItemLabel.TEXT) -> None:
    box = BoundingBox(l=54, t=top, r=542, b=bottom, coord_origin=CoordOrigin.BOTTOMLEFT)
    doc.add_text(label=label, text=text, prov=ProvenanceItem(page_no=page, bbox=box, charspan=(0, len(text))))


def test_page_top_heading_listed_last_moves_to_the_top_of_its_page():
    doc = DoclingDocument(name="t")
    _at(doc, "Quantum Computing 19", 19, 770, 760, DocItemLabel.PAGE_HEADER)
    _at(doc, "Summary", 19, 676, 667, DocItemLabel.SECTION_HEADER)
    _at(doc, "This chapter presents two-state quantum systems.", 19, 661, 606)
    _at(doc, "A classical coin and a quantum coin fall onto the table.", 19, 143, 104)
    _at(doc, "Chapter 1 Elements of Quantum Mechanics", 19, 729, 716, DocItemLabel.SECTION_HEADER)
    assert _paragraphs(structured_markdown(doc)) == [
        "## Chapter 1 Elements of Quantum Mechanics", "## Summary",
        "This chapter presents two-state quantum systems.", "A classical coin and a quantum coin fall onto the table.",
    ]


def test_heading_moves_only_within_its_own_page():
    doc = DoclingDocument(name="t")
    _at(doc, "End of the introduction.", 18, 400, 380)
    _at(doc, "First text of the chapter.", 19, 661, 606)
    _at(doc, "Chapter 1", 19, 729, 716, DocItemLabel.SECTION_HEADER)
    assert _paragraphs(structured_markdown(doc)) == ["End of the introduction.", "## Chapter 1", "First text of the chapter."]


def test_heading_printed_lower_on_the_page_stays_where_it_is():
    doc = DoclingDocument(name="t")
    _at(doc, "The end of section one.", 19, 661, 606)
    _at(doc, "1.2 The next section", 19, 300, 290, DocItemLabel.SECTION_HEADER)
    assert _paragraphs(structured_markdown(doc)) == ["The end of section one.", "## 1.2 The next section"]


def test_heading_beside_text_at_the_same_height_stays_where_it_is():
    doc = DoclingDocument(name="t")
    _at(doc, "Left column text that starts at the top.", 19, 729, 600)
    _at(doc, "Side heading", 19, 729, 716, DocItemLabel.SECTION_HEADER)
    assert _paragraphs(structured_markdown(doc)) == ["Left column text that starts at the top.", "## Side heading"]


def test_a_text_line_starting_with_a_hash_joins_the_code_after_it():
    """Think Python p198: '# inside class Hand:' read as text, then its code. Written as it was, the
    line became a big heading; it is the code's first line (a Python comment)."""
    doc = DoclingDocument(name="t")
    _text(doc, "If we provide an init method in the Hand class, it overrides the one in the Deck class:")
    _text(doc, "# inside class Hand:")
    _text(doc, "def __init__(self, label=''): self.cards = []", label=DocItemLabel.CODE)
    assert _paragraphs(structured_markdown(doc)) == [
        "If we provide an init method in the Hand class, it overrides the one in the Deck class:",
        "```\n# inside class Hand:\ndef __init__(self, label=''): self.cards = []\n```",
    ]


def test_a_text_line_starting_with_a_hash_on_its_own_is_code():
    doc = DoclingDocument(name="t")
    _text(doc, "Before.")
    _text(doc, "# a comment line")
    _text(doc, "After.")
    assert _paragraphs(structured_markdown(doc)) == ["Before.", "```\n# a comment line\n```", "After."]


def test_a_hash_without_a_space_stays_text():
    doc = DoclingDocument(name="t")
    _text(doc, "#1 on the list of best sellers.")
    assert _paragraphs(structured_markdown(doc)) == ["#1 on the list of best sellers."]


def test_caption_under_a_box_measured_from_the_top_stays_under_it():
    """Mars p120 (user, 2026-12-22): the contents step writes its block's box measured from the page's top,
    Docling measures from the bottom. Compared as they were, the caption printed under the table looked like
    a heading above everything and was moved before the table, between the two halves of a table."""
    from docling_core.types.doc import Size

    doc = DoclingDocument(name="t")
    doc.add_page(page_no=120, size=Size(width=595, height=842))
    top_box = BoundingBox(l=74, t=47, r=491, b=632, coord_origin=CoordOrigin.TOPLEFT)  # the table, near the top
    doc.add_text(label=DocItemLabel.TEXT, text="The rest of the table.", prov=ProvenanceItem(page_no=120, bbox=top_box, charspan=(0, 22)))
    _at(doc, "When a Woman Can Score More Points", 120, 189, 181, DocItemLabel.SECTION_HEADER)  # under it
    _at(doc, "Each of the above examples reveals how men score points.", 120, 152, 97)
    assert _paragraphs(structured_markdown(doc)) == [
        "The rest of the table.", "## When a Woman Can Score More Points",
        "Each of the above examples reveals how men score points.",
    ]
