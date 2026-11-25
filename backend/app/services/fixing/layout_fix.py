"""Decide layout fixes from the real page (no Claude, no network).

``decide(spot, text, layout)`` compares a layout spot with where its words sit on the page
(``page_layout.chapter_layout``, one entry per ``align.text_words`` word) and answers with a
``Decision``: an ``Edit`` (an operation on block numbers of ``spots.blocks_with_spans``; applying it
is a later task), or ``kept`` (the page shows our text is right) or ``unsure`` (the page cannot say).
Every edit needs evidence for all the words it relies on; a missing word is ``unsure``.

Edit ops (``first``..``last`` are block numbers):
- ``join``: blocks first..last into one; ``sep`` is " " or "" (``exam-`` + ``ple``).
- ``join_heading``: two headings into one, level of the first.
- ``plain``: strip the heading marks of block ``first``; ``join_prev`` joins it onto block ``first - 1``.
- ``to_list``: headings first..last become one numbered-list block ``1. ...``.
- ``remove``: ``text`` is removed once from block ``first`` (``at`` is its offset in the block), then double spaces collapse.
- ``move`` (block ``first`` to after block ``to``) and ``reorder`` (``order``) belong to Task G3L2b.
"""
import re
import statistics
from collections import Counter
from functools import lru_cache
from typing import Dict, List, NotRequired, Optional, Tuple, TypedDict

from app.services.docling_export import FULL_LINE_SLACK
from app.services.finding.align import text_words
from app.services.finding.layout_rules import _SENTENCE_END
from app.services.finding.spots import Spot, blocks_with_spans
from app.services.fixing.page_layout import PageWord, body_size, page_columns
from app.services.fixing.pieces import LINE_GAP
from app.services.heading_check import BIGGER, CENTRED_INDENT, CENTRED_SLACK

Layout = List[Optional[PageWord]]

STATUS_FIXED, STATUS_KEPT, STATUS_UNSURE = "fixed", "kept", "unsure"
UNREAD = "the page could not be read at this spot"
HANDLED = ("split_paragraph", "heading_split", "false_heading", "numbered_heading", "stray_number")
# A number whose gap to its neighbour is this many times the line's usual word gap is set apart (a page number in a header).
SET_APART = 2.0
_HYPHENS = "-‐­"


class _EditBase(TypedDict):
    op: str
    first: int
    last: int


class Edit(_EditBase):
    sep: NotRequired[str]
    join_prev: NotRequired[bool]
    text: NotRequired[str]
    at: NotRequired[int]
    to: NotRequired[int]
    order: NotRequired[List[int]]


class _DecisionBase(TypedDict):
    status: str
    reason: str


class Decision(_DecisionBase):
    edit: NotRequired[Optional[Edit]]


def spot_kinds(spot: Spot) -> List[str]:
    """Reason prefixes of every ``; ``-joined part, plus ``page`` for a whole-page spot."""
    kinds = []
    for part in spot["reason"].split("; "):
        if ":" in part:
            kind = part.split(":", 1)[0].strip()
            if kind and kind not in kinds:
                kinds.append(kind)
    if spot.get("page") and "page" not in kinds:
        kinds.append("page")
    return kinds


def is_layout_spot(spot: Spot) -> bool:
    return spot["kind"] == "layout" or bool(spot.get("page")) or "stray_number" in spot_kinds(spot)


def _unsure(reason: str) -> Decision:
    return {"status": STATUS_UNSURE, "reason": reason}


def _kept(reason: str) -> Decision:
    return {"status": STATUS_KEPT, "reason": reason}


def _fixed(reason: str, edit: Edit) -> Decision:
    return {"status": STATUS_FIXED, "reason": reason, "edit": edit}


@lru_cache(maxsize=4)
def _blocks(text: str) -> Tuple[List[Tuple[int, int, str]], Dict[int, List[int]]]:
    """Blocks with spans, and block number -> indices of its words in ``text_words(text)``."""
    by_block: Dict[int, List[int]] = {}
    for i, w in enumerate(text_words(text)):
        by_block.setdefault(w.block, []).append(i)
    return list(blocks_with_spans(text)), by_block


def _touched(spot: Spot, blocks: List[Tuple[int, int, str]]) -> List[int]:
    s, e = spot["start"], spot["end"]
    return [i for i, (bs, be, _) in enumerate(blocks) if (bs <= e and s <= be if s == e else bs < e and s < be)]


def _evidence(layout: Layout, indices: List[int]) -> Optional[List[PageWord]]:
    """The words' layout entries, ``None`` when there are no words or one has no evidence."""
    got = [layout[i] if i < len(layout) else None for i in indices]
    if not indices or any(w is None for w in got):
        return None
    return got  # type: ignore[return-value]


def _line_right(layout: Layout, line: Tuple[int, int]) -> float:
    return max(w.box[2] for w in layout if w is not None and w.line == line)


def _split_pair(a: int, b: int, text: str, layout: Layout) -> Tuple[Decision, str]:
    blocks, by_block = _blocks(text)
    if not by_block.get(a) or not by_block.get(b):
        return _kept("a table or comment is never joined"), " "
    la, lb = layout[by_block[a][-1]] if by_block[a][-1] < len(layout) else None, \
        layout[by_block[b][0]] if by_block[b][0] < len(layout) else None
    if la is None or lb is None:
        return _unsure(UNREAD), " "
    last = blocks[a][2].rstrip()
    sep = "" if last[-1:] in _HYPHENS and blocks[b][2][:1].islower() else " "
    edit: Edit = {"op": "join", "first": a, "last": b, "sep": sep}
    if la.page == lb.page:
        if la.para == lb.para:
            return _fixed("the page shows one paragraph", edit), sep
        return _kept("the page shows two paragraphs"), sep
    if lb.page != la.page + 1:
        return _unsure("the paragraphs are not on neighbouring pages"), sep
    left, right = page_columns(layout, la.page)
    if right <= left:
        return _unsure(UNREAD), sep
    if lb.para != (lb.page, 1):
        return _unsure("the next page does not start with this paragraph"), sep
    if _line_right(layout, la.line) < right - FULL_LINE_SLACK * (right - left):
        return _unsure("the line before the page break is not full"), sep
    return _fixed("the paragraph carries over the page break", edit), sep


def _split_paragraph(blocks_hit: List[int], text: str, layout: Layout) -> Decision:
    if len(blocks_hit) < 2:
        return _unsure("not two blocks")
    pairs = [_split_pair(a, b, text, layout) for a, b in zip(blocks_hit, blocks_hit[1:], strict=False)]
    decisions = [d for d, _ in pairs]
    for status in (STATUS_UNSURE, STATUS_KEPT):
        if any(d["status"] == status for d in decisions) and not all(d["status"] == status for d in decisions):
            return _unsure("the pairs of this spot differ")
        if all(d["status"] == status for d in decisions):
            return decisions[0]
    if len({s for _, s in pairs}) > 1:
        return _unsure("the pairs of this spot differ")
    return _fixed(decisions[0]["reason"], {"op": "join", "first": blocks_hit[0], "last": blocks_hit[-1], "sep": pairs[0][1]})


def _heading_blocks(blocks_hit: List[int], blocks: List[Tuple[int, int, str]]) -> List[int]:
    return [i for i in blocks_hit if blocks[i][2].startswith("#")]


def _heading_split(blocks_hit: List[int], text: str, layout: Layout) -> Decision:
    blocks, by_block = _blocks(text)
    heads = _heading_blocks(blocks_hit, blocks)
    if len(heads) != 2:
        return _unsure("not two headings")
    if not _contiguous(heads):
        return _unsure("the headings are not next to each other")
    one, two = (_evidence(layout, by_block.get(h, [])) for h in heads)
    if one is None or two is None:
        return _unsure(UNREAD)
    a, b = one[-1], two[0]
    sizes = max(w.line_size for w in one), max(w.line_size for w in two)
    if a.page != b.page or max(sizes) > BIGGER * min(sizes):
        return _kept("the page shows two headings")
    height = max(a.box[3] - a.box[1], 1.0)
    if a.line != b.line and b.box[1] - a.box[1] > LINE_GAP * height:
        return _kept("the page shows two headings")
    return _fixed("the page shows one title", {"op": "join_heading", "first": heads[0], "last": heads[1]})


def _body_font(layout: Layout, body: float) -> Optional[str]:
    fonts = Counter(w.font for w in layout if w is not None and w.font and w.line_size <= BIGGER * body)
    return fonts.most_common(1)[0][0] if fonts else None


def _centred(words: List[PageWord], layout: Layout) -> bool:
    """Every line of ``words`` is centred on its page's column or on the page (the rule of ``heading_check``)."""
    for line in {w.line for w in words}:
        mine = [w for w in words if w.line == line]
        left, right = page_columns(layout, mine[0].page)
        width = right - left
        if width <= 0:
            continue
        lo, hi = min(w.box[0] for w in mine), max(w.box[2] for w in mine)
        if lo - left < CENTRED_INDENT * width:
            return False
        middle = (lo + hi) / 2
        on_page = [w for w in layout if w is not None and w.page == mine[0].page]
        page_middle = (min(w.box[0] for w in on_page) + max(w.box[2] for w in on_page)) / 2
        if min(abs(middle - (left + right) / 2), abs(middle - page_middle)) > CENTRED_SLACK * width:
            return False
    return True


def _looks_like_heading(block: str, words: List[PageWord], layout: Layout, body: float) -> Optional[str]:
    """Why the page shows a real heading (size, ALL CAPS, centred, another font than the body), else ``None``."""
    if max(w.line_size for w in words) >= BIGGER * body:
        return "the page shows a real heading"
    letters = re.sub(r"[^A-Za-z]", "", block)
    if len(letters) >= 2 and letters.isupper():
        return "the heading is in capitals"
    if _centred(words, layout):
        return "the heading is centred"
    font = _body_font(layout, body)
    if font and any(w.font and w.font != font for w in words):
        return "the heading is set in another font than the body"
    return None


def _contiguous(heads: List[int]) -> bool:
    return bool(heads) and heads == list(range(heads[0], heads[-1] + 1))


def _false_heading(blocks_hit: List[int], text: str, layout: Layout) -> Decision:
    blocks, by_block = _blocks(text)
    heads = _heading_blocks(blocks_hit, blocks)
    if len(heads) != 1:
        return _unsure("not one heading")
    words = _evidence(layout, by_block.get(heads[0], []))
    body = body_size(layout)
    if words is None or body <= 0:
        return _unsure(UNREAD)
    why = _looks_like_heading(blocks[heads[0]][2], words, layout, body)
    if why:
        return _kept(why)
    prev = heads[0] - 1
    join_prev = prev >= 0 and prev in blocks_hit and not _SENTENCE_END.search(blocks[prev][2])
    return _fixed("the page shows body text", {"op": "plain", "first": heads[0], "last": heads[0], "join_prev": join_prev})


def _numbered_heading(blocks_hit: List[int], text: str, layout: Layout) -> Decision:
    blocks, by_block = _blocks(text)
    heads = _heading_blocks(blocks_hit, blocks)
    if not heads:
        return _unsure("no headings")
    body = body_size(layout)
    words = [_evidence(layout, by_block.get(h, [])) for h in heads]
    if body <= 0 or any(w is None for w in words):
        return _unsure(UNREAD)
    for h, w in zip(heads, words, strict=True):
        why = _looks_like_heading(blocks[h][2], w, layout, body)  # type: ignore[arg-type]
        if why:
            return _kept(why)
    if not _contiguous(heads):
        return _unsure("the headings are not next to each other")
    return _fixed("the page shows body text", {"op": "to_list", "first": heads[0], "last": heads[-1]})


def _stray_number(spot: Spot, blocks_hit: List[int], text: str, layout: Layout) -> Decision:
    blocks, _ = _blocks(text)
    hit = [(i, w) for i, w in enumerate(text_words(text)) if w.start >= spot["start"] and w.end <= spot["end"]]
    if len(hit) != 1:
        return _unsure("not one number")
    index, word = hit[0]
    w = layout[index] if index < len(layout) else None
    if w is None:
        return _unsure(UNREAD)
    block_start = blocks[word.block][0]
    edit: Edit = {"op": "remove", "first": word.block, "last": word.block,
                  "text": text[word.start:word.end], "at": word.start - block_start}
    same_line = sorted((x for x in layout if x is not None and x.line == w.line), key=lambda x: x.box[0])
    if w.edge and len(same_line) <= 1:
        return _fixed("the number stands alone on the page's first or last line", edit)
    body = body_size(layout)
    rows = [x for x in layout if x is not None and x.page == w.page and x.line != w.line
            and (body <= 0 or x.line_size <= BIGGER * body)]
    if rows:
        left, right = min(x.box[0] for x in rows), max(x.box[2] for x in rows)
        top, bottom = min(x.box[1] for x in rows), max(x.box[3] for x in rows)
        outside_rows = w.box[3] < top or w.box[1] > bottom if len(same_line) <= 1 else False
        if w.box[2] < left or w.box[0] > right or outside_rows:
            return _fixed("the number stands outside the page's text", edit)
    if len(same_line) > 1:
        gaps = [(b.box[0] - a.box[2], a, b) for a, b in zip(same_line, same_line[1:], strict=False)]
        others = [g for g, a, b in gaps if a is not w and b is not w]
        near = [g for g, a, b in gaps if a is w or b is w]
        if others and max(near) >= SET_APART * statistics.median(others):
            return _fixed("the number is set apart from the words of its line", edit)
    return _kept("the number is inside a line of the page")


def _decide_kind(kind: str, spot: Spot, text: str, layout: Layout) -> Optional[Decision]:
    blocks, _ = _blocks(text)
    hit = _touched(spot, blocks)
    if kind == "split_paragraph":
        return _split_paragraph(hit, text, layout)
    if kind == "heading_split":
        return _heading_split(hit, text, layout)
    if kind == "false_heading":
        return _false_heading(hit, text, layout)
    if kind == "numbered_heading":
        return _numbered_heading(hit, text, layout)
    if kind == "stray_number":
        return _stray_number(spot, hit, text, layout)
    return None


def decide(spot: Spot, text: str, layout: Layout) -> Decision:
    """The decision for one layout spot. Kinds not handled yet (notes_item, page, region) are ``unsure``."""
    kinds = [k for k in spot_kinds(spot) if k in HANDLED]
    if not kinds:
        return _unsure("not handled yet")
    decisions = [d for d in (_decide_kind(k, spot, text, layout) for k in kinds) if d is not None]
    first = decisions[0]
    if any(d["status"] != first["status"] or d.get("edit") != first.get("edit") for d in decisions[1:]):
        return _unsure("the kinds of this spot disagree")
    return first
