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
- ``move``: Notes item block ``first`` (``last == first``) goes to after block ``to``; ``drop_notes`` is true when
  that leaves the Notes section empty (its ``**Notes**`` heading and ``---`` go too).
- ``reorder``: blocks ``first``..``last`` take the order ``order`` (a permutation of ``first``..``last``; tables,
  comments and blocks that stay keep their place).
"""
import re
import statistics
from collections import Counter
from functools import lru_cache
from typing import Dict, List, NotRequired, Optional, Tuple, TypedDict

from app.services.docling_export import FULL_LINE_SLACK
from app.services.finding.align import text_words
from app.services.finding.layout_rules import _NOTES_HEAD, _SENTENCE_END
from app.services.finding.spots import Spot, blocks_with_spans
from app.services.fixing.page_layout import PageWord, body_size, page_columns
from app.services.fixing.pieces import LINE_GAP
from app.services.heading_check import BIGGER, CENTRED_INDENT, CENTRED_SLACK

Layout = List[Optional[PageWord]]

STATUS_FIXED, STATUS_KEPT, STATUS_UNSURE = "fixed", "kept", "unsure"
UNREAD = "the page could not be read at this spot"
HANDLED = ("split_paragraph", "heading_split", "false_heading", "numbered_heading", "stray_number", "notes_item", "page")
# A block belongs to the page paragraph that holds at least this share of its words (jumbled pages).
MAP_SHARE = 0.6
# Two columns: the paragraphs' left edges split into two groups with a gap of more than this share of the page's text width.
COLUMN_GAP = 0.25
COLUMN_MIN_PARAS = 2  # each column holds at least this many paragraphs...
COLUMN_MIN_WORDS = 0.25  # ...and this share of the page's evidenced words,
COLUMN_OVERLAP = 0.5  # and the two columns overlap vertically by this share of the shorter one.
COLUMN_CROSS = 0.1  # a paragraph reaching this share of a column's width past the split line spans both columns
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


def _looks_like_heading(block: str, words: List[PageWord], layout: Layout, body: float,
                        use_font: bool = True) -> Optional[str]:
    """Why the page shows a real heading (size, ALL CAPS, centred, another font than the body), else ``None``.

    ``use_font=False`` for numbered points: books often print list items in bold ("1. Be direct."),
    so another font alone does not make a numbered point a heading.
    """
    if max(w.line_size for w in words) >= BIGGER * body:
        return "the page shows a real heading"
    letters = re.sub(r"[^A-Za-z]", "", block)
    if len(letters) >= 2 and letters.isupper():
        return "the heading is in capitals"
    if _centred(words, layout):
        return "the heading is centred"
    font = _body_font(layout, body) if use_font else None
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
        why = _looks_like_heading(blocks[h][2], w, layout, body, use_font=False)  # type: ignore[arg-type]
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
    if kind == "notes_item":
        return _notes_item(hit, text, layout)
    if kind == "page":
        return _page(spot, text, layout)
    return None


def _is_fixed_block(block: str, by_block: Dict[int, List[int]], number: int) -> bool:
    """Tables, Echo comments and blocks without words (``---``) are never moved."""
    return block.startswith(("|", "<!--")) or not by_block.get(number)


def _notes_item(blocks_hit: List[int], text: str, layout: Layout) -> Decision:
    blocks, by_block = _blocks(text)
    if len(blocks_hit) != 1:
        return _unsure("the item shares its block")
    n = blocks_hit[0]
    if "\n" in blocks[n][2].strip():
        return _unsure("the item shares its block")
    head = next((i for i in range(n - 1, -1, -1) if _NOTES_HEAD.match(blocks[i][2])), None)
    if head is None:
        return _unsure("no Notes heading before the item")
    words = _evidence(layout, by_block.get(n, []))
    if words is None:
        return _unsure("the item is not found on the page")
    page = words[0].page
    if any(w.page != page for w in words):
        return _unsure("the item is spread over pages")
    top = min(w.box[1] for w in words)
    best: Optional[Tuple[float, int]] = None
    for i in range(head):
        if _is_fixed_block(blocks[i][2], by_block, i):
            continue
        mine = [layout[j] for j in by_block[i] if j < len(layout) and layout[j] is not None]
        mine = [w for w in mine if w.page == page]  # type: ignore[union-attr]
        if not mine:
            continue
        bottom = max(w.box[3] for w in mine)  # type: ignore[union-attr]
        if bottom <= top and (best is None or bottom >= best[0]):
            best = (bottom, i)
    if best is None:
        return _unsure("no paragraph above the item on its page")
    end = next((i for i in range(n + 1, len(blocks)) if blocks[i][2].startswith("#")), len(blocks))
    alone = all(i == n or blocks[i][2].strip() == "---" for i in range(head + 1, end))
    return _fixed("the item sits under a paragraph of the page",
                  {"op": "move", "first": n, "last": n, "to": best[1], "drop_notes": alone})


def _column_split(layout: Layout, page: int) -> Tuple[Optional[float], bool]:
    """``(split, spans)``: the left edge between two real columns of ``page`` (else ``None``), and whether a
    paragraph crosses it. Two columns need a gap in the paragraphs' left edges of more than ``COLUMN_GAP`` of the
    text width, at least ``COLUMN_MIN_PARAS`` paragraphs and ``COLUMN_MIN_WORDS`` of the words in each group, and
    groups whose vertical ranges overlap by ``COLUMN_OVERLAP`` of the shorter one (a centred title, a block quote
    or a signature is not a column)."""
    on_page = [w for w in layout if w is not None and w.page == page]
    paras: Dict[Tuple[int, int], List[float]] = {}  # left, top, right, bottom, words
    for w in on_page:
        p = paras.setdefault(w.para, [w.box[0], w.box[1], w.box[2], w.box[3], 0])
        p[0], p[1], p[2], p[3], p[4] = min(p[0], w.box[0]), min(p[1], w.box[1]), max(p[2], w.box[2]), max(p[3], w.box[3]), p[4] + 1
    if len(paras) < 2 * COLUMN_MIN_PARAS:
        return None, False
    width = max(w.box[2] for w in on_page) - min(w.box[0] for w in on_page)
    ordered = sorted(p[0] for p in paras.values())
    gap, split = max((b - a, (a + b) / 2) for a, b in zip(ordered, ordered[1:], strict=False))
    if gap <= COLUMN_GAP * width:
        return None, False
    groups = ([p for p in paras.values() if p[0] < split], [p for p in paras.values() if p[0] >= split])
    if any(len(g) < COLUMN_MIN_PARAS or sum(p[4] for p in g) < COLUMN_MIN_WORDS * len(on_page) for g in groups):
        return None, False
    (t1, b1), (t2, b2) = [(min(p[1] for p in g), max(p[3] for p in g)) for g in groups]
    if min(b1, b2) - max(t1, t2) < COLUMN_OVERLAP * min(b1 - t1, b2 - t2):
        return None, False
    margin = COLUMN_CROSS * width / 2
    return split, any(p[0] < split - margin and p[2] > split + margin for p in paras.values())


def _page(spot: Spot, text: str, layout: Layout) -> Decision:
    blocks, by_block = _blocks(text)
    page = spot.get("page")
    if not page:
        return _unsure("not a page spot")
    inside = [i for i, (bs, be, _) in enumerate(blocks) if bs >= spot["start"] and be <= spot["end"]]
    para_top: Dict[Tuple[int, int], float] = {}
    for w in layout:
        if w is not None and w.page == page:
            para_top[w.para] = min(para_top.get(w.para, w.box[1]), w.box[1])
    split, spans = _column_split(layout, page)
    if spans:
        return _unsure("a paragraph spans both columns")
    para_left: Dict[Tuple[int, int], float] = {}
    for w in layout:
        if w is not None and w.page == page:
            para_left[w.para] = min(para_left.get(w.para, w.box[0]), w.box[0])
    keys: Dict[int, Tuple[int, float, int]] = {}
    for i in inside:
        if _is_fixed_block(blocks[i][2], by_block, i):
            continue
        got = [layout[j] if j < len(layout) else None for j in by_block[i]]
        seen = [w for w in got if w is not None]
        if not seen:
            return _unsure(UNREAD)
        if all(w.page != page for w in seen):
            continue  # another page's block: not ours to move
        if any(w.page != page for w in seen):
            return _unsure("a block's words are on more than one page")
        counts = Counter(w.para for w in seen)
        para, n = counts.most_common(1)[0]
        if n < MAP_SHARE * len(seen):
            return _unsure("a block matches no single paragraph of the page")
        column = 1 if split is not None and para_left[para] > split else 0
        keys[i] = (column, para_top[para], i)
    if not keys:
        return _unsure(UNREAD)
    order = list(range(inside[0], inside[-1] + 1))
    # runs of consecutive movable blocks (a block that is fixed or not ours splits the runs)
    runs: List[List[int]] = []
    for i in order:
        if i in keys:
            if runs and runs[-1][-1] == i - 1:
                runs[-1].append(i)
            else:
                runs.append([i])
    new = list(order)
    for run in runs:
        for slot, b in zip(run, sorted(run, key=lambda b: keys[b]), strict=True):
            new[slot - order[0]] = b
    if new == order:
        return _kept("the blocks already follow the page")
    changed = [i for i, (a, b) in enumerate(zip(order, new, strict=True)) if a != b]
    lo, hi = changed[0], changed[-1]
    return _fixed("the page reads in another order",
                  {"op": "reorder", "first": order[lo], "last": order[hi], "order": new[lo:hi + 1]})


def _fixed_text(block: str) -> bool:
    """Tables and Echo comments are never changed."""
    return block.startswith(("|", "<!--"))


def _run(blocks: List[str], lo: int, hi: int) -> List[str]:
    if lo < 0 or hi >= len(blocks) or lo > hi:
        raise ValueError("block missing")
    run = blocks[lo:hi + 1]
    if any(_fixed_text(b) for b in run):
        raise ValueError("a table or comment is never changed")
    return run


def _bare(block: str) -> str:
    return re.sub(r"^#{1,6}\s*", "", block.strip()).strip()


def _apply_move(blocks: List[str], edit: Edit) -> Tuple[int, int, List[str]]:
    first, to = edit["first"], edit["to"]
    lo, hi = min(first, to), max(first, to)
    _run(blocks, lo, hi)
    gone = {first}
    if edit.get("drop_notes"):
        head = next((i for i in range(first - 1, -1, -1) if _NOTES_HEAD.match(blocks[i])), None)
        if head is None or head < lo:
            raise ValueError("the item is not under a Notes heading inside the run")
        end = next((i for i in range(head + 1, len(blocks)) if blocks[i].startswith("#")), len(blocks))
        if any(i != first and blocks[i].strip() != "---" for i in range(head + 1, end)) or not head < first < end:
            raise ValueError("the Notes section holds more than the item")
        gone |= {head} | {i for i in range(head, first) if blocks[i].strip() == "---"}
        if head - 1 >= lo and blocks[head - 1].strip() == "---":
            gone.add(head - 1)
    new: List[str] = []
    for i in range(lo, hi + 1):
        if i not in gone:
            new.append(blocks[i])
        if i == to:
            new.append(blocks[first])
    return lo, hi, new


def apply_edit(blocks: List[str], edit: Edit) -> Tuple[int, int, List[str]]:
    """``(lo, hi, new)``: the run ``blocks[lo..hi]`` the edit replaces and the blocks that take its place.

    Raises ``ValueError`` when the edit does not fit (a block is missing, ``remove`` text is not in its block
    exactly once, a table or comment would change, ``reorder`` is no permutation)."""
    op, first, last = edit["op"], edit["first"], edit["last"]
    if op == "join":
        run = _run(blocks, first, last)
        if edit.get("sep", " ") == "":
            head = run[0].rstrip()
            run = [head[:-1] if head[-1:] in _HYPHENS else head, *run[1:]]
            return first, last, ["".join(b.strip() for b in run)]
        return first, last, [" ".join(b.strip() for b in run)]
    if op in ("join_heading", "to_list"):
        run = _run(blocks, first, last)
        if not all(b.startswith("#") for b in run):
            raise ValueError("not headings")
        if op == "join_heading":
            level = re.match(r"#+", run[0]).group(0)  # type: ignore[union-attr]
            return first, last, [f"{level} " + " ".join(_bare(b) for b in run)]
        items = []
        for n, b in enumerate(run, 1):
            bare = _bare(b)
            items.append(bare if re.match(r"\d+[.)]\s", bare) else f"{n}. {bare}")
        return first, last, ["\n".join(items)]
    if op == "plain":
        lo = first - 1 if edit.get("join_prev") else first
        run = _run(blocks, lo, first)
        if not blocks[first].startswith("#"):
            raise ValueError("not a heading")
        return lo, first, [" ".join([*run[:-1], _bare(blocks[first])])]
    if op == "remove":
        (block,) = _run(blocks, first, first)
        text, at = edit.get("text", ""), edit.get("at", -1)
        if not text or at < 0 or block[at:at + len(text)] != text:
            raise ValueError("text not found at its place")
        before, after = block[:at], block[at + len(text):]
        if (before[-1:].isalnum() and text[:1].isalnum()) or (after[:1].isalnum() and text[-1:].isalnum()):
            raise ValueError("text is part of a longer word")
        if before.endswith(" ") and after.startswith(" "):
            after = after.lstrip(" ")
        changed = (before + after).strip()
        return first, first, [changed] if changed else []
    if op == "move":
        return _apply_move(blocks, edit)
    if op == "reorder":
        order = edit.get("order", [])
        if first < 0 or last >= len(blocks) or sorted(order) != list(range(first, last + 1)):
            raise ValueError("order is not a permutation of existing blocks")
        for slot, b in zip(range(first, last + 1), order, strict=True):
            if b != slot and (_fixed_text(blocks[b]) or _fixed_text(blocks[slot])):
                raise ValueError("a table or comment would move")
        return first, last, [blocks[b] for b in order]
    raise ValueError(f"unknown op {op}")


def decide(spot: Spot, text: str, layout: Layout) -> Decision:
    """The decision for one layout spot. A region is ``unsure`` here: ``decide_region`` decides its parts."""
    kinds = spot_kinds(spot)
    if "region" in kinds:
        return _unsure("decide each part")
    kinds = [k for k in kinds if k in HANDLED]
    if not kinds:
        return _unsure("not handled yet")
    decisions = [d for d in (_decide_kind(k, spot, text, layout) for k in kinds) if d is not None]
    first = decisions[0]
    if any(d["status"] != first["status"] or d.get("edit") != first.get("edit") for d in decisions[1:]):
        return _unsure("the kinds of this spot disagree")
    return first


def decide_region(spot: Spot, text: str, layout: Layout) -> List[Decision]:
    """One decision per part of a region spot, each part decided as its own spot."""
    parts = spot.get("parts") or []
    if not parts:
        return [_unsure("the region has no parts")]
    return [decide({"start": p["start"], "end": p["end"], "kind": spot["kind"], "detector": spot["detector"],
                    "reason": p["reason"]}, text, layout) for p in parts]
