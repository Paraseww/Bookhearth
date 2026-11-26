"""Layout decisions from hand-made page evidence (no PDFs)."""
from app.services.finding.align import text_words
from app.services.finding.spots import blocks_with_spans
from app.services.fixing.layout_fix import decide, decide_region, is_layout_spot, spot_kinds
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
    text = f"{TEN}\n\n{TEN}\n\n12\n\none two 7 more words"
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
    d = decide(spot, text, layout)
    assert d["status"] == "fixed" and d["edit"]["text"] == "12" and d["edit"]["at"] == 0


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
    other = spot_over(text, 0, 0, "repeated_text: x")
    assert decide(other, text, layout) == {"status": "unsure", "reason": "not handled yet"}
    both = spot_over(text, 0, 1, f"{SPLIT}; stray_number: y", start_at_last_word=True)
    assert decide(both, text, layout)["status"] == "unsure"


def test_combined_kinds_agreeing_use_the_edit():
    text = "The cat sat on the\n\nmat today."
    spot = spot_over(text, 0, 1, f"{SPLIT}; {SPLIT}", start_at_last_word=True)
    layout = build(text, {0: {"para": 1}, 1: {"para": 1}})
    assert decide(spot, text, layout)["status"] == "fixed"


def _heading_layout(text, **head):
    """Two body lines, a body line the heading follows, then the heading (block 3) with ``head`` overrides."""
    specs = {0: {"font": "Body", "line": 1}, 1: {"font": "Body", "line": 2}, 2: {"font": "Body", "line": 3},
             3: {"font": "Body", "line": 4, **head}}
    return build(text, specs)


def test_centred_heading_kept():
    text, _ = _false_text()
    layout = _heading_layout(text)
    # move the heading's words to the middle of the column (50..150), narrower than the column
    for i, w in enumerate(layout):
        if w is not None and w.line == (1, 4):
            layout[i] = PageWord(**{**w.__dict__, "box": (80 + (w.box[0] - 50), w.box[1], 88 + (w.box[0] - 50), w.box[3])})
    d = decide(spot_over(text, 2, 3, FALSE, start_at_last_word=True), text, layout)
    assert d["status"] == "kept" and "centred" in d["reason"]


def test_caps_heading_kept():
    text = f"{TEN}\n\n{TEN}\n\nthe tree went from one\n\n## TREE TO NEXT\n\nDone."
    layout = _heading_layout(text)
    d = decide(spot_over(text, 2, 3, FALSE, start_at_last_word=True), text, layout)
    assert d["status"] == "kept" and "capitals" in d["reason"]


def test_numbered_bold_points_become_a_list():
    # Bold numbered points at body size are list items (the book prints "1. Be direct." in bold):
    # another font alone does not make them headings.
    text = f"{TEN}\n\n{TEN}\n\n# 1. Rest\n\n# 2. Food"
    spot = spot_over(text, 2, 3, "numbered_heading: 2 numbered points read as headings")
    layout = build(text, {0: {"font": "Body"}, 1: {"font": "Body", "line": 2}, 2: {"font": "Bold", "line": 3},
                          3: {"font": "Bold", "line": 4}})
    assert decide(spot, text, layout)["status"] == "fixed"


def test_numbered_bigger_bold_heading_kept():
    text = f"{TEN}\n\n{TEN}\n\n# 1. Rest\n\n# 2. Food"
    spot = spot_over(text, 2, 3, "numbered_heading: 2 numbered points read as headings")
    layout = build(text, {0: {"font": "Body"}, 1: {"font": "Body", "line": 2},
                          2: {"font": "Bold", "line": 3, "size": 18}, 3: {"font": "Bold", "line": 4, "size": 18}})
    assert decide(spot, text, layout)["status"] == "kept"


def test_non_adjacent_headings_unsure():
    text = f"{TEN}\n\n{TEN}\n\n# 1. Rest\n\nSome text between.\n\n# 2. Food"
    spot = spot_over(text, 2, 4, "numbered_heading: 2 numbered points read as headings")
    layout = build(text, {2: {"line": 3}, 3: {"line": 4}, 4: {"line": 5}})
    assert decide(spot, text, layout)["status"] == "unsure"
    text = "# The Long\n\nbody words here\n\n# Road Home"
    spot = spot_over(text, 0, 2, "heading_split: x")
    assert decide(spot, text, build(text, {}))["status"] == "unsure"


def test_edge_line_start_number_kept():
    text = f"1990 was the year it began and went on\n\n{TEN}\n\n{TEN}"
    spot = {"start": 0, "end": 4, "kind": "word", "detector": "x", "reason": "stray_number: x"}
    layout = build(text, {0: {"line": 1, "edge": True}, 1: {"line": 2}, 2: {"line": 3}})
    assert decide(spot, text, layout)["status"] == "kept"
    gapped = list(layout)
    gapped[0] = PageWord(**{**gapped[0].__dict__, "box": (0.0, 20.0, 8.0, 30.0)})  # set apart, left of the column
    assert decide(spot, text, gapped)["status"] == "fixed"


NOTE = "notes_item: text under Notes without a footnote mark"


def _notes_text(items=("see the source here",)):
    # blocks: 0 and 1 paragraphs, 2 rule, 3 Notes heading, 4.. items
    return "Para one here.\n\nPara two here.\n\n---\n\n**Notes**\n\n" + "\n\n".join(items)


def _notes_specs(item_y, n_items=1):
    specs = {0: {"y": 100.0, "line": 1}, 1: {"y": 200.0, "line": 2}, 3: {"y": 900.0, "line": 4}}
    for k in range(n_items):
        specs[4 + k] = {"y": item_y + 50 * k, "line": 5 + k}
    return specs


def test_notes_item_moved_under_its_paragraph():
    text = _notes_text(("see the source here", "another item here"))
    layout = build(text, _notes_specs(150.0, 2))  # the first item sits between paragraph 0 and 1
    d = decide(spot_over(text, 4, 4, NOTE), text, layout)
    assert d["status"] == "fixed"
    assert d["edit"] == {"op": "move", "first": 4, "last": 4, "to": 0, "drop_notes": False}


def test_notes_heading_dropped_when_empty():
    text = _notes_text()
    d = decide(spot_over(text, 4, 4, NOTE), text, build(text, _notes_specs(250.0)))
    assert d["edit"] == {"op": "move", "first": 4, "last": 4, "to": 1, "drop_notes": True}


def test_notes_item_not_on_page_unsure():
    text = _notes_text()
    layout = build(text, _notes_specs(250.0))
    for j in range(len(layout)):
        if text_words(text)[j].block == 4:
            layout[j] = None
    d = decide(spot_over(text, 4, 4, NOTE), text, layout)
    assert d["status"] == "unsure" and "not found" in d["reason"]


def test_notes_item_sharing_its_block_unsure():
    text = _notes_text(("first item here\nsecond item here",))
    spot = spot_over(text, 4, 4, NOTE)
    d = decide(spot, text, build(text, _notes_specs(250.0)))
    assert d == {"status": "unsure", "reason": "the item shares its block"}


PAGE = "jumbled_page: 30% of the words are not in the text"


def _page_spot(text, first, last, page=1):
    s = spot_over(text, first, last, "page: x")
    return {**s, "page": page, "reason": PAGE.replace("jumbled_page", "page")}


def test_reorder_two_columns():
    # text order: right column top, left column top, left column bottom, right column bottom
    text = "r1 words here\n\nl1 words here\n\nl2 words here\n\nr2 words here"
    specs = {0: {"x": 400, "y": 100}, 1: {"x": 50, "y": 100}, 2: {"x": 50, "y": 300}, 3: {"x": 400, "y": 300}}
    layout = _column_layout(text, specs)
    d = decide(_page_spot(text, 0, 3), text, layout)
    assert d["status"] == "fixed"
    assert d["edit"] == {"op": "reorder", "first": 0, "last": 2, "order": [1, 2, 0]}


def _column_layout(text, specs):
    out = []
    for w in text_words(text):
        s = specs[w.block]
        x = s["x"] + 10 * sum(1 for p in out if p.para == (1, w.block + 1))
        out.append(PageWord(page=1, para=(1, w.block + 1), line=(1, w.block + 1), box=(x, s["y"], x + 8, s["y"] + 10),
                            size=10.0, line_size=10.0, font=None, edge=False))
    return out


def test_reorder_kept_when_in_order():
    text = "a1 words here\n\na2 words here\n\na3 words here"
    specs = {0: {"x": 50, "y": 100}, 1: {"x": 50, "y": 200}, 2: {"x": 50, "y": 300}}
    d = decide(_page_spot(text, 0, 2), text, _column_layout(text, specs))
    assert d["status"] == "kept"


def test_reorder_leaves_tables():
    text = "c words here\n\n| a | b |\n\nb words here\n\na words here"
    specs = {0: {"x": 50, "y": 300}, 2: {"x": 50, "y": 200}, 3: {"x": 50, "y": 100}}
    d = decide(_page_spot(text, 0, 3), text, _column_layout(text, specs))
    # blocks 0 | table 1 | 2, 3: only the run 2..3 is reordered, the table and block 0 stay
    assert d["edit"] == {"op": "reorder", "first": 2, "last": 3, "order": [3, 2]}


def test_reorder_unsure_when_block_spans_paragraphs():
    text = "a1 a2 b1 b2\n\nc words here"
    layout = _column_layout(text, {0: {"x": 50, "y": 100}, 1: {"x": 50, "y": 300}})
    from dataclasses import replace
    for j in (2, 3):
        layout[j] = replace(layout[j], para=(1, 9), line=(1, 9), box=(50.0 + 10 * j, 500.0, 58.0 + 10 * j, 510.0))
    d = decide(_page_spot(text, 0, 1), text, layout)
    assert d["status"] == "unsure"


def test_region_parts_decided_each():
    text = "The cat sat on the\n\nmat today."
    layout = build(text, {0: {"para": 1, "line": 1}, 1: {"para": 1, "line": 2}})
    start, end = 0, len(text)
    region = {"start": start, "end": end, "kind": "layout", "detector": "regions", "reason": "region: jumbled",
              "parts": [{"start": 14, "end": end, "reason": SPLIT},
                        {"start": 0, "end": 3, "reason": "repeated_text: x"}]}
    assert decide(region, text, layout) == {"status": "unsure", "reason": "decide each part"}
    got = decide_region(region, text, layout)
    assert [d["status"] for d in got] == ["fixed", "unsure"]
    assert got[0]["edit"]["op"] == "join"


def test_centred_heading_single_column_kept():
    text = "title words\n\nb1 words here\n\nb2 words here\n\nb3 words here"
    specs = {0: {"x": 200, "y": 50}, 1: {"x": 50, "y": 100}, 2: {"x": 50, "y": 200}, 3: {"x": 50, "y": 300}}
    assert decide(_page_spot(text, 0, 3), text, _column_layout(text, specs))["status"] == "kept"


def test_full_width_paragraph_on_two_columns_unsure():
    text = ("wide " + "w " * 23 + "end\n\nl1 words here\n\nl2 words here\n\nr1 rr rr rr rr rr rr rr rr rr x\n\nr2 rr rr rr rr rr rr rr rr rr x")
    specs = {0: {"x": 50, "y": 50}, 1: {"x": 50, "y": 100}, 2: {"x": 50, "y": 200},
             3: {"x": 400, "y": 100}, 4: {"x": 400, "y": 200}}
    d = decide(_page_spot(text, 0, 4), text, _column_layout(text, specs))
    assert d == {"status": "unsure", "reason": "a paragraph spans both columns"}


def test_page_spot_without_evidence_unsure():
    text = "a1 words here\n\na2 words here"
    d = decide(_page_spot(text, 0, 1), text, [None] * 6)
    assert d == {"status": "unsure", "reason": "the page could not be read at this spot"}


def test_block_on_two_pages_unsure():
    from dataclasses import replace
    text = "a1 words here\n\na2 words here"
    layout = _column_layout(text, {0: {"x": 50, "y": 100}, 1: {"x": 50, "y": 200}})
    layout[2] = replace(layout[2], page=2)
    assert decide(_page_spot(text, 0, 1), text, layout)["status"] == "unsure"


def test_region_part_page_reason_unsure():
    text = "a1 words here\n\na2 words here"
    region = {"start": 0, "end": len(text), "kind": "layout", "detector": "regions", "reason": "region: x",
              "parts": [{"start": 0, "end": 5, "reason": "page: 40% of the words"}]}
    assert decide_region(region, text, build(text, {}))[0]["status"] == "unsure"


def _spaced_number_layout(text, gap):
    """One line "alpha beta 5 gamma delta" (the 5 pushed ``gap`` points right of beta) above a wide body
    line, so the number stays inside the column and only the gap rule can decide."""
    from dataclasses import replace
    layout = build(text, {0: {"line": 1, "y": 20}, 1: {"line": 2, "y": 40}})
    xs = [50, 60, 70 + gap, 80 + gap, 90 + gap]
    for i, x in enumerate(xs):
        layout[i] = replace(layout[i], box=(x, 20.0, x + 8, 30.0))
    return layout


NUMBER_TEXT = "alpha beta 5 gamma delta\n\nepsilon zeta eta theta iota kappa lambda mu nu xi omicron"


def _number_spot():
    start = NUMBER_TEXT.index("5")
    return {"start": start, "end": start + 1, "kind": "word", "detector": "x", "reason": "stray_number: x"}


def test_stray_number_set_apart_is_removed():
    d = decide(_number_spot(), NUMBER_TEXT, _spaced_number_layout(NUMBER_TEXT, 30))
    assert d["status"] == "fixed" and d["edit"]["text"] == "5"
    assert "set apart" in d["reason"]


def test_stray_number_with_normal_gap_is_kept():
    d = decide(_number_spot(), NUMBER_TEXT, _spaced_number_layout(NUMBER_TEXT, 0))
    assert d["status"] == "kept"
