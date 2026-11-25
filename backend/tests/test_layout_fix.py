"""Layout decisions from hand-made page evidence (no PDFs)."""
from app.services.finding.align import text_words
from app.services.finding.spots import blocks_with_spans
from app.services.fixing.layout_fix import decide, is_layout_spot, spot_kinds
from app.services.fixing.page_layout import PageWord

TEN = "one two three four five six seven eight nine ten"


def build(text, specs):
    """Layout for ``text``: each block's words sit on one line; ``specs[block]`` holds page, para, line,
    y, size, font, edge (defaults: page 1, own paragraph and line, size 10, no font, no edge)."""
    out = []
    for w in text_words(text):
        s = specs.get(w.block, {})
        page, line = s.get("page", 1), s.get("line", w.block + 1)
        x = 50.0 + 10 * sum(1 for p in out if p is not None and p.line == (page, line))
        y = s.get("y", 20.0 * line)
        out.append(PageWord(page=page, para=(page, s.get("para", w.block + 1)), line=(page, line),
                            box=(x, y, x + 8, y + 10), size=s.get("size", 10.0), line_size=s.get("size", 10.0),
                            font=s.get("font"), edge=s.get("edge", False)))
    return out


def spot_over(text, first, last, reason, kind="layout", start_at_last_word=False):
    blocks = list(blocks_with_spans(text))
    start, end = blocks[first][0], blocks[last][1]
    if start_at_last_word:
        start = blocks[first][0] + blocks[first][2].rindex(" ") + 1
    return {"start": start, "end": end, "kind": kind, "detector": "layout_rules", "reason": reason}


SPLIT = "split_paragraph: the sentence carries on in the next paragraph"


def test_spot_kinds_and_is_layout_spot():
    s = {"start": 0, "end": 5, "kind": "layout", "detector": "x",
         "reason": "split_paragraph: a; false_heading: b", "page": 3}
    assert spot_kinds(s) == ["split_paragraph", "false_heading", "page"]
    assert is_layout_spot(s)
    word = {"start": 0, "end": 1, "kind": "word", "detector": "x", "reason": "stray_number: a page number on its own"}
    assert is_layout_spot(word)
    assert not is_layout_spot({**word, "reason": "glued_number: x"})


def test_split_joined_when_same_paragraph():
    text = "The cat sat on the\n\nmat today."
    spot = spot_over(text, 0, 1, SPLIT, start_at_last_word=True)
    layout = build(text, {0: {"para": 1, "line": 1}, 1: {"para": 1, "line": 2}})
    d = decide(spot, text, layout)
    assert d["status"] == "fixed"
    assert d["edit"] == {"op": "join", "first": 0, "last": 1, "sep": " "}


def test_split_kept_when_page_shows_two_paragraphs():
    text = "The cat sat on the\n\nmat today."
    spot = spot_over(text, 0, 1, SPLIT, start_at_last_word=True)
    d = decide(spot, text, build(text, {0: {"para": 1}, 1: {"para": 2}}))
    assert d["status"] == "kept" and "edit" not in d


def _across_pages(last_line_words, second_para=1, page_b=2):
    full = TEN
    text = f"{full}\n\n{full}\n\n{last_line_words} carries\n\nover here. {full}"
    # blocks: 0,1 filler lines of full width on page 1; 2 = A (ends mid-sentence); 3 = B on next page
    specs = {0: {"line": 1}, 1: {"line": 2}, 2: {"line": 3}, 3: {"page": page_b, "para": second_para, "line": 1}}
    return text, build(text, specs)


def test_split_over_page_break_needs_full_last_line():
    text, layout = _across_pages(TEN)
    spot = spot_over(text, 2, 3, SPLIT, start_at_last_word=True)
    assert decide(spot, text, layout)["status"] == "fixed"
    text, layout = _across_pages("one two")
    spot = spot_over(text, 2, 3, SPLIT, start_at_last_word=True)
    d = decide(spot, text, layout)
    assert d["status"] == "unsure" and "full" in d["reason"]
    text, layout = _across_pages(TEN, second_para=2)  # B is not the first paragraph of its page
    assert decide(spot_over(text, 2, 3, SPLIT, start_at_last_word=True), text, layout)["status"] == "unsure"


def test_hyphen_join_has_no_space():
    text = "A long exam-\n\nple of it."
    spot = spot_over(text, 0, 1, SPLIT, start_at_last_word=True)
    d = decide(spot, text, build(text, {0: {"para": 1}, 1: {"para": 1}}))
    assert d["status"] == "fixed" and d["edit"]["sep"] == ""


def test_heading_split_joined():
    text = "# The Long\n\n# Road Home"
    spot = spot_over(text, 0, 1, "heading_split: one title split into two headings")
    layout = build(text, {0: {"size": 20, "line": 1, "y": 100}, 1: {"size": 20, "line": 2, "y": 112}})
    d = decide(spot, text, layout)
    assert d["edit"] == {"op": "join_heading", "first": 0, "last": 1}
    far = build(text, {0: {"size": 20, "line": 1, "y": 100}, 1: {"size": 20, "line": 2, "y": 300}})
    assert decide(spot, text, far)["status"] == "kept"
    other = build(text, {0: {"size": 20, "line": 1, "y": 100}, 1: {"size": 10, "line": 2, "y": 112}})
    assert decide(spot, text, other)["status"] == "kept"


FALSE = "false_heading: the paragraph carries on in a block marked as a heading"


def _false_text():
    text = f"{TEN}\n\n{TEN}\n\nthe tree went from one\n\n## tree to the next.\n\nDone."
    body = {0: {"font": "Body", "line": 1}, 1: {"font": "Body", "line": 2}, 2: {"font": "Body", "line": 3}}
    return text, body


def test_false_heading_made_plain_and_joined():
    text, specs = _false_text()
    specs[3] = {"font": "Body", "line": 4, "size": 10}
    d = decide(spot_over(text, 2, 3, FALSE, start_at_last_word=True), text, build(text, specs))
    assert d["edit"] == {"op": "plain", "first": 3, "last": 3, "join_prev": True}
    specs[3] = {"font": "Bold", "line": 4, "size": 10}  # same size, other font
    assert decide(spot_over(text, 2, 3, FALSE, start_at_last_word=True), text, build(text, specs))["status"] == "kept"


def test_real_heading_kept():
    text, specs = _false_text()
    specs[3] = {"font": "Body", "line": 4, "size": 14}
    d = decide(spot_over(text, 2, 3, FALSE, start_at_last_word=True), text, build(text, specs))
    assert d["status"] == "kept"


def test_numbered_headings_become_list():
    text = f"{TEN}\n\n{TEN}\n\n# 1. Rest\n\n# 2. Food"
    reason = "numbered_heading: 2 numbered points read as headings"
    spot = spot_over(text, 2, 3, reason)
    d = decide(spot, text, build(text, {2: {"line": 3}, 3: {"line": 4}}))
    assert d["edit"] == {"op": "to_list", "first": 2, "last": 3}
    big = build(text, {2: {"line": 3}, 3: {"line": 4, "size": 16}})
    assert decide(spot, text, big)["status"] == "kept"


def test_stray_page_number_removed_only_at_edge():
    text = f"{TEN}\n\n{TEN}\n\n12\n\n{TEN} 7 more"
    reason = "stray_number: a page number on its own"
    spot = spot_over(text, 2, 2, reason, kind="word")
    layout = build(text, {2: {"line": 3, "edge": True, "y": 700}})
    d = decide(spot, text, layout)
    assert d["edit"] == {"op": "remove", "first": 2, "last": 2, "text": "12", "at": 0}
    inside = build(text, {2: {"line": 3, "edge": False, "y": 30}})  # between body lines, not at the page edge
    assert decide(spot, text, inside)["status"] == "kept"
    # a number inside a body line is kept even when that line is the page's first
    blocks = list(blocks_with_spans(text))
    at = blocks[3][0] + blocks[3][2].index("7")
    inner = {"start": at, "end": at + 1, "kind": "word", "detector": "x", "reason": "stray_number: x"}
    assert decide(inner, text, build(text, {3: {"line": 4, "edge": True}}))["status"] == "kept"


def test_stray_number_outside_column():
    text = f"{TEN}\n\n{TEN}\n\n12"
    spot = spot_over(text, 2, 2, "stray_number: a page number on its own", kind="word")
    layout = build(text, {0: {"line": 1, "y": 100}, 1: {"line": 2, "y": 120}, 2: {"line": 3, "y": 400}})
    assert decide(spot, text, layout)["status"] == "fixed"


def test_no_evidence_is_unsure():
    text = "The cat sat on the\n\nmat today."
    spot = spot_over(text, 0, 1, SPLIT, start_at_last_word=True)
    layout = build(text, {0: {"para": 1}, 1: {"para": 1}})
    layout[-3] = None
    layout[-1] = None
    d = decide(spot, text, layout)
    assert d["status"] == "unsure" and d["reason"] == "the page could not be read at this spot"
    assert decide(spot, text, [None] * len(layout))["status"] == "unsure"


def test_unhandled_and_conflicting_kinds():
    text = "The cat sat on the\n\nmat today."
    layout = build(text, {})
    notes = spot_over(text, 0, 0, "notes_item: x")
    assert decide(notes, text, layout) == {"status": "unsure", "reason": "not handled yet"}
    page = {**notes, "reason": "jumbled_page: x", "page": 2}
    assert decide(page, text, layout)["reason"] == "not handled yet"
    both = spot_over(text, 0, 1, f"{SPLIT}; stray_number: y", start_at_last_word=True)
    assert decide(both, text, layout)["status"] == "unsure"


def test_combined_kinds_agreeing_use_the_edit():
    text = "The cat sat on the\n\nmat today."
    spot = spot_over(text, 0, 1, f"{SPLIT}; {SPLIT}", start_at_last_word=True)
    layout = build(text, {0: {"para": 1}, 1: {"para": 1}})
    assert decide(spot, text, layout)["status"] == "fixed"
