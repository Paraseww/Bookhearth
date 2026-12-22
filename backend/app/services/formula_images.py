"""Equations shown as pictures cut from the page.

Docling marks display equations and matrices as ``formula`` items but leaves their text empty (its formula
reader is off), and the PDF's own text for them is often unusable (math fonts with a broken letter map). So
each such formula is cut from the page as a picture and the chapter text gets a marker block:

    <!-- echo:formula <book>_formula_<sha16>.png 11.2 -->

The last part is the equation number printed beside it (may be absent). The reader shows the picture; the
narration says "Equation 11.2." (user's pick, 2026-12-02). Pictures live in the cache folder with the book's
prefix, so deleting the book deletes them.
"""
import hashlib
import io
import logging
import os
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

from docling_core.types.doc import ContentLayer, DocItemLabel

logger = logging.getLogger("echo.formulas")

SCALE = 3.0  # render scale (216 dpi): sharp on high-density screens
PAD_PT = 3.0
GROW_STEP_PT = 2.0  # a box whose ink runs into an edge grows this much at a time...
GROW_MAX_PT = 40.0  # ...up to this far up or down, until that edge is blank
NEAR_PT = 6.0  # sideways, ink this close outside the box means the line goes on
WALL_SLACK_PT = 3.0  # a neighbour's box grows this much up and down (letter tails and accents)
GAP_PT = 30.0  # sideways, ink within this gap still belongs to the line (word gaps, the equation number)
OVERLAP = 0.5  # a piece this much inside an equation already shown is a copy Docling returned twice
_LABEL = re.compile(r"\((\d+(?:\.\d+)*[^\W\d_]?)\)\s*$")
_MARKER = re.compile(r"^<!-- echo:formula (\S+\.png)(?: (\S+))? -->$")
NAME = re.compile(r"^[0-9a-f]{16}_(?:formula_[0-9a-f]{16}\.png|figure_[0-9a-f]{16}\.(?:png|jpg|gif|webp|svg))$")
# Figures, pictures, tables, Echo's charts and contents pages, cut from the page the same way (user, 2026-12-02).
FIGURE_KINDS = ("picture", "table", "chart", "contents")
_FIGURE = re.compile(r"^<!-- echo:figure (\S+\.(?:png|jpg|gif|webp|svg)) (picture|table|chart|contents) -->$")
STACKED_KINDS = ("table", "chart", "contents")  # page pieces of one run on following pages make one picture
STACK_GAP_PT = 6.0  # space between the stacked page pieces
TINY_PT = 30.0  # a picture smaller than this both ways is an icon or a bullet, not a figure


Box = Tuple[float, float, float, float]  # left, top, right, bottom in points from the page's top left


def equation_label(orig: str) -> str:
    """The equation number printed at the end of a formula (``(11.2)`` -> ``11.2``), or ``""``."""
    m = _LABEL.search(orig or "")
    return unicodedata.normalize("NFKC", m.group(1)) if m else ""  # "11.16𝑎" -> "11.16a"


def formula_marker(name: str, label: str) -> str:
    return f"<!-- echo:formula {name} {label} -->" if label else f"<!-- echo:formula {name} -->"


def parse_marker(block: str) -> Optional[Tuple[str, str]]:
    """``(picture name, label)`` of a marker block, else None."""
    m = _MARKER.match(block.strip())
    return (m.group(1), m.group(2) or "") if m else None


def picture_name(book_id: str, png: bytes, kind: str = "formula") -> str:
    prefix = "formula" if kind == "formula" else "figure"
    return f"{book_id}_{prefix}_{hashlib.sha256(png).hexdigest()[:16]}.png"


def save_picture(out_dir: str, book_id: str, png: bytes, kind: str) -> str:
    """Writes a cut picture into the cache (once: its name is its content's hash) and returns its name."""
    name = picture_name(book_id, png, kind)
    path = os.path.join(out_dir, name)
    if not os.path.exists(path):
        tmp = f"{path}.tmp"
        with open(tmp, "wb") as f:
            f.write(png)
        os.replace(tmp, path)
    return name


def figure_marker(name: str, kind: str) -> str:
    return f"<!-- echo:figure {name} {kind} -->"


def parse_figure(block: str) -> Optional[Tuple[str, str]]:
    """``(picture name, kind)`` of a figure marker block, else None."""
    m = _FIGURE.match(block.strip())
    return (m.group(1), m.group(2)) if m else None


def formula_writer(book_id: str, pdf_path: str, page_offset: int, out_dir: str,
                   doc: Any = None) -> Callable[..., List[str]]:
    """``write(items, kind="formula")`` for ``structured_markdown``: a run of consecutive items becomes marker
    blocks. ``kind`` is "formula" (equations without text) or one of ``FIGURE_KINDS``. For "chart" and
    "contents" every piece of the run on a page is one picture (cells in columns never overlap); a "picture"
    that is tiny or lies inside a table is left out (icons the table's picture already shows).

    Docling often cuts one tall equation (a derivation, a matrix) into strips whose boxes overlap, each cut
    off on its own; pieces of the run that overlap on a page are joined and cut as one picture. A piece
    mostly covered by equations already shown on its page is a copy and is left out. ``page_offset`` maps
    Docling's page numbers to the PDF's (see ``DoclingService._docling_markdown``). ``doc`` gives the boxes
    of everything else on each page, which a picture whose box was too tight never grows into."""

    shown: Dict[int, List[Box]] = {}  # page -> top-left boxes (points) of equations already written
    regions: List[Tuple[int, Box, str]] = []  # (PDF page, box, marker) of every picture written (completeness guard)
    walls: Dict[int, List[Box]] = {}  # page -> boxes of every item Docling found there
    tables: Dict[int, List[Box]] = {}  # page -> boxes of its tables
    if doc is not None:
        for other, _level in doc.iterate_items(included_content_layers=set(ContentLayer)):
            for prov in getattr(other, "prov", None) or []:
                try:
                    wall = _top_left(pdf_path, prov.page_no + page_offset, prov.bbox)
                except Exception:
                    wall = None
                if wall is not None:
                    walls.setdefault(prov.page_no, []).append(wall)
                    if getattr(other, "label", None) in (DocItemLabel.TABLE, DocItemLabel.DOCUMENT_INDEX):
                        tables.setdefault(prov.page_no, []).append(wall)

    def write(items: List[Any], kind: str = "formula") -> List[str]:
        groups: List[Tuple[int, Box, str]] = []  # (page, joined box, label), in reading order
        extra: Dict[int, List[Box]] = {}  # page -> walls an item brought (the text lines around a table in a paragraph)

        def add_box(item: Any, page: int, box: Optional[Box]) -> None:
            if box is None or _covered(box, shown.get(page, [])) >= OVERLAP:
                return
            if kind == "picture" and ((box[2] - box[0] < TINY_PT and box[3] - box[1] < TINY_PT)
                                      or _covered(box, tables.get(page, [])) >= OVERLAP):
                return
            label = equation_label(getattr(item, "orig", "") or "") if kind == "formula" else ""
            if kind in ("chart", "contents"):
                # One picture of the whole chart per page, whatever order its pieces come in (a cell
                # going on to the next page can come before the last cells of this one).
                same = [k for k, g in enumerate(groups) if g[0] == page]
                if same:
                    groups[same[-1]] = (page, _union(groups[same[-1]][1], box), "")
                    return
            groups.append((page, box, label))

        for item in items:
            provs = getattr(item, "prov", None) or []
            if not provs:
                continue
            for wall in getattr(item, "walls", None) or []:
                try:
                    top_left = _top_left(pdf_path, provs[0].page_no + page_offset, wall)
                except Exception:
                    top_left = None
                if top_left is not None:
                    extra.setdefault(provs[0].page_no, []).append(top_left)
            # A piece Docling gave a box per part on a page (a chart's two headers read as one line)
            # puts every part in the picture, or the later ones are cut off. A chart cell going on at
            # the top of the next page also has its part there cut, with that page's picture.
            pages = [provs[0].page_no]
            if kind in ("chart", "contents"):
                pages += [pr.page_no for pr in provs if pr.page_no not in pages]
            for page in pages:
                try:
                    box = None
                    for prov in provs:
                        if prov.page_no == page:
                            part = _top_left(pdf_path, page + page_offset, prov.bbox)
                            if part is not None:
                                box = part if box is None else _union(box, part)
                except Exception as e:  # a broken page: leave the equation out, as before
                    logger.warning(f"Could not read page {page + page_offset} for an equation: {e}")
                    continue
                add_box(item, page, box)
        # Join overlapping pieces until no two groups on a page overlap (a joined box can reach a group
        # that started earlier: line 1, line 2, then a piece straddling both).
        joined = True
        while joined:
            joined = False
            for k in range(len(groups)):
                for m in range(k + 1, len(groups)):
                    (p1, b1, l1), (p2, b2, l2) = groups[k], groups[m]
                    if p1 == p2 and _overlap(b1, b2):
                        groups[k] = (p1, _union(b1, b2), l2 or l1)
                        del groups[m]
                        joined = True
                        break
                if joined:
                    break
        blocks: List[str] = []
        # A table, chart or contents block running on to the next page (nothing between, so in one run) is shown
        # as one picture, its page pieces stacked as printed (user, 2026-12-22: Mars p119-120, a row cut by the
        # page break read as two pictures). Each page keeps its own area in ``regions``.
        stack: List[Tuple[int, bytes, Box]] = []

        def flush_stack() -> None:
            if not stack:
                return
            png = stack[0][1] if len(stack) == 1 else _stack_pictures([(p, b) for _pg, p, b in stack])
            name = save_picture(out_dir, book_id, png, kind)
            block = figure_marker(name, kind)
            for pg, _png, grown in stack:
                regions.append((pg + page_offset, grown, block))
            blocks.append(block)
            stack.clear()

        for page, box, label in groups:
            # Its own pieces overlap it; everything else on the page is a wall.
            page_walls = [w for w in walls.get(page, []) if not _overlap(w, box)] + extra.get(page, [])
            try:
                cut = _cut(pdf_path, page + page_offset, box, page_walls)
            except Exception as e:
                logger.warning(f"Could not cut an equation from page {page + page_offset}: {e}")
                continue
            if cut is None:
                continue
            png, grown = cut
            shown.setdefault(page, []).append(grown)  # the picture's real extent, after growing
            if kind in STACKED_KINDS:
                if stack and stack[-1][0] != page - 1:
                    flush_stack()
                stack.append((page, png, grown))
                continue
            name = save_picture(out_dir, book_id, png, kind)
            block = formula_marker(name, label) if kind == "formula" else figure_marker(name, kind)
            regions.append((page + page_offset, grown, block))
            blocks.append(block)
        flush_stack()
        return blocks

    write.regions = regions  # type: ignore[attr-defined]
    return write


def _stack_pictures(pieces: List[Tuple[bytes, Box]]) -> bytes:
    """Page pieces (PNG, box in points) one above the other, each at its printed distance from the left, so the
    columns of a table running over a page break stay lined up."""
    from PIL import Image

    images = [Image.open(io.BytesIO(png)).convert("RGBA") for png, _ in pieces]
    left = min(box[0] for _, box in pieces)
    offsets = [round((box[0] - left) * SCALE) for _, box in pieces]
    gap = round(STACK_GAP_PT * SCALE)
    width = max(o + im.width for o, im in zip(offsets, images, strict=True))
    height = sum(im.height for im in images) + gap * (len(images) - 1)
    canvas = Image.new("RGBA", (width, height), (255, 255, 255, 0))
    y = 0
    for o, im in zip(offsets, images, strict=True):
        canvas.paste(im, (o, y), im)
        y += im.height + gap
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _top_left(pdf_path: str, page_number: int, bbox: Any) -> Optional[Box]:
    """A Docling box as (left, top, right, bottom) points from the top left of the PDF page, or None
    when the page does not exist."""
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            if not 1 <= page_number <= len(pdf):
                return None
            page = pdf[page_number - 1]
            try:
                height = page.get_height()
            finally:
                page.close()
        finally:
            pdf.close()
    b = bbox.to_top_left_origin(page_height=height)
    return (b.l, b.t, b.r, b.b)


def _overlap(a: Box, b: Box) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def _union(a: Box, b: Box) -> Box:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _inked(alpha: Any, box: Tuple[int, int, int, int]) -> bool:
    return alpha.crop(box).getbbox() is not None


def _continues(alpha: Any, x0: int, x1: int, edge: int, beyond: int) -> bool:
    """Whether ink on the box's edge row ``edge`` goes on into the rows towards ``beyond`` in the same
    columns: a glyph the box cuts through, not the next line starting after a gap."""
    inside = alpha.crop((x0, edge - 2, x1, edge) if beyond < edge else (x0, edge, x1, edge + 2))
    outside = alpha.crop((x0, min(edge, beyond), x1, max(edge, beyond)))
    if inside.width == 0 or inside.height == 0 or outside.height == 0:
        return False
    # Per column: any ink at all (the column's average is above zero).
    ink_in = inside.reduce((1, inside.height)).tobytes()
    ink_out = outside.reduce((1, outside.height)).tobytes()
    return any(a and b for a, b in zip(ink_in, ink_out, strict=False))


def _grow(alpha: Any, x0: int, y0: int, x1: int, y1: int, walls: Optional[List[Tuple[int, ...]]] = None
          ) -> Tuple[int, int, int, int]:
    """Pixel box widened where ink lies just outside it (Docling's box was too tight). Sideways it takes in
    ink within ``GAP_PT`` (word gaps, the equation number) once ink lies within ``NEAR_PT`` of the edge; up
    and down it grows ``GROW_STEP_PT`` at a time while the strip just outside has ink, at most
    ``GROW_MAX_PT``, so a paragraph after a blank line is never taken in. It never grows into a ``wall``
    (another item on the page: a text line, the next equation). A grown side keeps ``PAD_PT``."""
    walls = walls or []

    def free(x_a: int, y_a: int, x_b: int, y_b: int) -> bool:
        return not any(min(x_b, w[2]) > max(x_a, w[0]) and min(y_b, w[3]) > max(y_a, w[1]) for w in walls)

    step, limit = max(1, round(GROW_STEP_PT * SCALE)), round(GROW_MAX_PT * SCALE)
    near, gap, pad = round(NEAR_PT * SCALE), round(GAP_PT * SCALE), round(PAD_PT * SCALE)
    width, height = alpha.size
    box = [x0, y0, x1, y1]
    if _inked(alpha, (x1, y0, min(width, x1 + near), y1)):  # cut off on the right: take in the rest of the line
        while box[2] < width and (found := alpha.crop((box[2], y0, min(width, box[2] + gap), y1)).getbbox()) \
                and free(box[2], y0, box[2] + found[2], y1):
            box[2] += found[2]
        box[2] = min(width, box[2] + pad)
    if _inked(alpha, (max(0, x0 - near), y0, x0, y1)):
        while box[0] > 0 and (found := alpha.crop((max(0, box[0] - gap), y0, box[0], y1)).getbbox()) \
                and free(max(0, box[0] - gap) + found[0], y0, box[0], y1):
            box[0] = max(0, box[0] - gap) + found[0]
        box[0] = max(0, box[0] - pad)
    grew = False
    while box[1] > 0 and y0 - box[1] < limit and _continues(alpha, box[0], box[2], box[1], max(0, box[1] - step)) \
            and free(box[0], max(0, box[1] - step), box[2], box[1]):
        box[1], grew = max(0, box[1] - step), True
    if grew:
        box[1] = max(0, box[1] - pad)
        while box[1] < y0 and not free(box[0], box[1], box[2], box[1] + 1):
            box[1] += 1
    grew = False
    while box[3] < height and box[3] - y1 < limit and _continues(alpha, box[0], box[2], box[3], min(height, box[3] + step)) \
            and free(box[0], box[3], box[2], min(height, box[3] + step)):
        box[3], grew = min(height, box[3] + step), True
    if grew:
        box[3] = min(height, box[3] + pad)
        while box[3] > y1 and not free(box[0], box[3] - 1, box[2], box[3]):
            box[3] -= 1
    return box[0], box[1], box[2], box[3]


def _covered(box: Box, others: List[Box], steps: int = 20) -> float:
    """Share of ``box`` covered by the union of ``others`` (boxes of one page), on a sample grid."""
    left, top, right, bottom = box
    if not others or right <= left or bottom <= top:
        return 0.0
    hits = 0
    for i in range(steps):
        x = left + (i + 0.5) * (right - left) / steps
        for j in range(steps):
            y = top + (j + 0.5) * (bottom - top) / steps
            hits += any(o[0] <= x <= o[2] and o[1] <= y <= o[3] for o in others)
    return hits / (steps * steps)


PANEL_RING_PT = 18.0
"""Width of the strip around a picture looked at to tell whether it sits on a coloured panel."""
PANEL_SHARE = 0.5
"""Share of that strip in one flat colour that makes it a panel (a shaded box), not ink."""
PANEL_TOLERANCE = 24
"""How far (0-255, per channel) a pixel may be from the panel's colour and still count as panel."""


PANEL_WHITE = 235
"""A background this light in every channel is white paper: a figure's own, never a panel."""


def _has_colour(rgba: Any, box: Tuple[int, ...], colour: Tuple[int, ...]) -> bool:
    """True when most of ``box`` (pixels) is painted ``colour`` (a text line on a panel)."""
    x0, y0, x1, y1 = (max(0, box[0]), max(0, box[1]), min(rgba.width, box[2]), min(rgba.height, box[3]))
    if x1 <= x0 or y1 <= y0:
        return False
    pixels = list(rgba.crop((x0, y0, x1, y1)).getdata())
    same = sum(1 for p in pixels if p[3] > 200 and max(abs(p[k] - colour[k]) for k in range(3)) <= PANEL_TOLERANCE)
    return same >= PANEL_SHARE * len(pixels)


def _ink(rgba: Any, px: Tuple[int, ...], walls: Optional[List[Tuple[int, ...]]] = None) -> Any:
    """The page's ink as an alpha mask. On a coloured panel (a shaded box behind a picture and its text)
    the panel's flat colour is background, not ink, so the picture never grows over the panel's text.
    The plain page is see-through already; the strip is wide enough to reach past a picture's own white
    border (a QR code's margin) to the panel."""
    from collections import Counter

    from PIL import Image, ImageChops

    alpha = rgba.getchannel("A")
    ring = round(PANEL_RING_PT * SCALE)
    x0, y0, x1, y1 = px
    left, top = max(0, x0 - ring), max(0, y0 - ring)
    right, bottom = min(rgba.width, x1 + ring), min(rgba.height, y1 + ring)
    strips = [(left, top, right, y0), (left, y1, right, bottom), (left, y0, x0, y1), (x1, y0, right, y1)]
    pixels = [p for box in strips if box[2] > box[0] and box[3] > box[1] for p in rgba.crop(box).getdata()]
    if not pixels:
        return alpha
    shades = Counter((r // 16, g // 16, b // 16) for r, g, b, a in pixels if a > 200)
    if not shades:
        return alpha
    shade, count = shades.most_common(1)[0]
    if count < PANEL_SHARE * len(pixels):
        return alpha
    near = [p[:3] for p in pixels if p[3] > 200 and (p[0] // 16, p[1] // 16, p[2] // 16) == shade]
    colour = tuple(sorted(c[k] for c in near)[len(near) // 2] for k in range(3))
    if min(colour) >= PANEL_WHITE:
        return alpha  # a figure's own white background: part of the figure
    # A panel holds the page's text: a line Docling read (a wall) sits on that colour close beside the
    # picture. A figure's own coloured background holds only the figure (its labels are inside it).
    reach = round(GROW_MAX_PT * SCALE)
    beside = [w for w in walls or [] if min(x1, w[2]) > max(x0, w[0]) and (0 <= y0 - w[3] <= reach or 0 <= w[1] - y1 <= reach)]
    if not any(_has_colour(rgba, w, colour) for w in beside):
        return alpha
    flat = Image.new("RGB", rgba.size, colour)
    diff = ImageChops.difference(rgba.convert("RGB"), flat).convert("L").point(lambda v: 255 if v > PANEL_TOLERANCE else 0)
    return ImageChops.multiply(alpha, diff)


def _cut(pdf_path: str, page_number: int, box: Box, walls: Optional[List[Box]] = None) -> Optional[Tuple[bytes, Box]]:
    """The box (points from the top left) of a PDF page (1-based) as a PNG with a transparent background, and
    the box actually cut (grown where Docling's was too tight). The margin never reaches into a ``wall``."""
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            if not 1 <= page_number <= len(pdf):
                return None
            page = pdf[page_number - 1]
            try:
                width, height = page.get_size()
                left, top = max(0.0, box[0] - PAD_PT), max(0.0, box[1] - PAD_PT)
                right, bottom = min(width, box[2] + PAD_PT), min(height, box[3] + PAD_PT)
                for w in walls or []:  # the margin stops at a neighbour (the next equation's top)
                    if min(right, w[2]) > max(left, w[0]):
                        if w[1] >= box[3]:
                            bottom = min(bottom, w[1])
                        elif w[3] <= box[1]:
                            top = max(top, w[3])
                if right - left < 2 or bottom - top < 2:
                    return None
                image = page.render(scale=SCALE, fill_color=(255, 255, 255, 0)).to_pil()
            finally:
                page.close()
        finally:
            pdf.close()
    px = tuple(round(v * SCALE) for v in (left, top, right, bottom))
    alpha = _ink(image.convert("RGBA"), px, [tuple(round(v * SCALE) for v in w) for w in walls or []])
    if alpha.crop(px).getbbox() is None:
        return None  # nothing drawn there
    # A text line's box stops at its letters' baseline: the tails below it (g, p, y) and accents above it are
    # part of that line too, so the picture keeps clear of them.
    walls_px = [tuple(round(v * SCALE) for v in (w[0], w[1] - WALL_SLACK_PT, w[2], w[3] + WALL_SLACK_PT))
                for w in walls or []]
    grown = _grow(alpha, *px, walls=walls_px)
    crop = image.convert("RGBA").crop(grown)
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue(), tuple(v / SCALE for v in grown)
