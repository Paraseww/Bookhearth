"""The PDF's own words, page by page, for the completeness guard.

Lines come from pypdfium2's stored text. A word whose characters sit inside a region the chapter shows
as a picture (an equation, figure, table, chart or contents page cut from the page) is left out: the
picture shows it. Running headers and footers are found over the whole book, once per file.
"""
import json
import os
import threading
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from app.services.chapter_detector import PageLines
from app.services.completeness import running_lines

Box = Tuple[float, float, float, float]  # left, top, right, bottom in points from the page's top left
Region = Tuple  # (PDF page number, box[, marker of the picture shown there])

_running_cache: Dict[Tuple[str, int, int], Set[str]] = {}
_cache_lock = threading.Lock()


def _inside(x: float, y: float, boxes: Sequence[Box]) -> bool:
    return any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in boxes)


def page_lines(pdf_path: str, first: int, last: int, regions: Optional[Sequence[Region]] = None) -> List[PageLines]:
    """``[(page, lines)]`` for pages ``first..last``; characters inside a region of their page are blanked."""
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    by_page: Dict[int, List[Box]] = {}
    for region in regions or []:
        by_page.setdefault(region[0], []).append(tuple(region[1]))
    out: List[PageLines] = []
    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            for number in range(max(1, first), min(last, len(pdf)) + 1):
                page = pdf[number - 1]
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_range()
                    boxes = by_page.get(number)
                    if boxes:
                        text = _blank_words_in(text, textpage, page.get_height(), boxes)
                finally:
                    textpage.close()
                    page.close()
                out.append((number, [ln for ln in text.replace("\r", "").split("\n")]))
        finally:
            pdf.close()
    return out


def _blank_words_in(text: str, textpage, height: float, boxes: Sequence[Box]) -> str:
    """Blanks every word whose middle lies inside a box. Whole words only: a box edge never splits one."""
    chars = list(text)
    count = min(textpage.count_chars(), len(chars))
    i = 0
    while i < count:
        if chars[i].isspace():
            i += 1
            continue
        j = i
        left = top = float("inf")
        right = bottom = float("-inf")
        while j < count and not chars[j].isspace():
            l_, b_, r_, t_ = textpage.get_charbox(j)
            if r_ > l_ or t_ > b_:  # pdfium gives made-up characters an empty box
                left, right = min(left, l_), max(right, r_)
                top, bottom = min(top, height - t_), max(bottom, height - b_)
            j += 1
        if right >= left and _inside((left + right) / 2, (top + bottom) / 2, boxes):
            chars[i:j] = [" "] * (j - i)
        i = j
    return "".join(chars)


def book_running_lines(pdf_path: str) -> Set[str]:
    """Running headers and footers of the whole book (digit-masked), remembered per file."""
    try:
        stat = os.stat(pdf_path)
        key = (os.path.abspath(pdf_path), stat.st_size, stat.st_mtime_ns)
    except OSError:
        return set()
    with _cache_lock:
        if key in _running_cache:
            return _running_cache[key]
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            pages: List[PageLines] = []
            for i in range(len(pdf)):
                page = pdf[i]
                textpage = page.get_textpage()
                try:
                    pages.append((i + 1, textpage.get_text_range().replace("\r", "").split("\n")))
                finally:
                    textpage.close()
                    page.close()
        finally:
            pdf.close()
    found = running_lines(pages)
    with _cache_lock:
        _running_cache[key] = found
    return found


OcrWords = List[List[Tuple[str, Box]]]  # lines of (word, box in points from the page's top left)


def _tesseract_words(pdf_path: str, page: int) -> Optional[OcrWords]:
    """Tesseract's reading of one page as lines of words with boxes, or None without Tesseract."""
    from app.services.finding.page_pictures import page_pictures
    from app.services.finding.second_reader import page_tsv, tesseract_path, tsv_lines

    if not tesseract_path():
        return None
    out: OcrWords = []
    for number, image, dpi in page_pictures(pdf_path, [page]):
        scale = 72.0 / dpi
        for words, _info in tsv_lines(page_tsv(pdf_path, number, image, dpi), number):
            out.append([(w, (b[0] * scale, b[1] * scale, (b[0] + b[2]) * scale, (b[1] + b[3]) * scale))
                        for w, meta in words for b in [meta["box"]]])
    return out


def ocr_page_lines(pdf_path: str, pages: Sequence[int], regions: Optional[Sequence[Region]] = None,
                   cache: Optional[Callable[[int], str]] = None) -> Tuple[List[PageLines], List[str]]:
    """Tesseract's lines for pages without usable stored text (scans, scrambled font maps), words inside a
    shown picture left out. Each page's reading is kept in ``cache(page)`` (JSON). Pages Tesseract cannot
    read are left out with a note."""
    by_page: Dict[int, List[Box]] = {}
    for region in regions or []:
        by_page.setdefault(region[0], []).append(tuple(region[1]))
    out: List[PageLines] = []
    notes: List[str] = []
    for page in pages:
        path = cache(page) if cache else None
        words: Optional[OcrWords] = None
        if path and os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    words = [[(w, tuple(b)) for w, b in line] for line in json.load(f)]
            except (OSError, ValueError):
                words = None
        if words is None:
            try:
                words = _tesseract_words(pdf_path, page)
            except Exception as e:  # Tesseract failed on this page: it is not checked
                notes.append(f"page {page} not checked: Tesseract failed ({e})")
                continue
            if words is None:
                notes.append(f"page {page} not checked: no Tesseract")
                continue
            if path:
                tmp = f"{path}.tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump([[[w, list(b)] for w, b in line] for line in words], f)
                os.replace(tmp, path)
        boxes = by_page.get(page, [])
        lines = [" ".join(w for w, b in line if not _inside((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, boxes))
                 for line in words]
        out.append((page, lines))
    return out, notes


MIN_PICTURE_PT = 30  # a picture smaller than this both ways is an icon or a rule
MIN_DRAWING_SHARE = 0.02  # drawn lines and shapes covering at least this share of the page can be a chart
MAX_PICTURE_SHARE = 0.85  # bigger: a page background, a scanned page or a frame around the page
TEXT_BOX_WORDS = 40  # a drawn box holding this many words is a frame around text, not a picture
CLUSTER_GAP_PT = 8.0
MAX_DRAWINGS = 5000


def _near(a: Box, b: Box, gap: float) -> bool:
    return a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]


def _union(a: Box, b: Box) -> Box:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _covered_share(box: Box, others: Sequence[Box]) -> float:
    area = max(1e-6, (box[2] - box[0]) * (box[3] - box[1]))
    best = 0.0
    for o in others:
        w = min(box[2], o[2]) - max(box[0], o[0])
        h = min(box[3], o[3]) - max(box[1], o[1])
        if w > 0 and h > 0:
            best = max(best, w * h / area)
    return best


def _clusters(boxes: List[Box]) -> List[Box]:
    """Boxes within ``CLUSTER_GAP_PT`` of each other joined into groups (union-find over a grid of cells, so a
    page of thousands of tiny strokes takes milliseconds). Repeated until no grown group touches another."""
    current = list(boxes)
    while True:
        cell = 64.0
        grid: Dict[Tuple[int, int], List[int]] = {}
        for i, b in enumerate(current):
            for gx in range(int((b[0] - CLUSTER_GAP_PT) // cell), int((b[2] + CLUSTER_GAP_PT) // cell) + 1):
                for gy in range(int((b[1] - CLUSTER_GAP_PT) // cell), int((b[3] + CLUSTER_GAP_PT) // cell) + 1):
                    grid.setdefault((gx, gy), []).append(i)
        parent = list(range(len(current)))

        def find(i: int, parent: List[int] = parent) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for members in grid.values():
            for a in range(len(members)):
                for b in range(a + 1, len(members)):
                    i, j = members[a], members[b]
                    if find(i) != find(j) and _near(current[i], current[j], CLUSTER_GAP_PT):
                        parent[find(i)] = find(j)
        groups: Dict[int, Box] = {}
        for i, b in enumerate(current):
            root = find(i)
            groups[root] = _union(groups[root], b) if root in groups else b
        merged = list(groups.values())
        if len(merged) == len(current):
            return merged
        current = merged


def unshown_pictures(pdf_path: str, page: int, regions: Optional[Sequence[Region]]) -> List[Box]:
    """Pictures on a page that no shown picture covers: embedded images, and charts drawn with lines and
    shapes. Icons, rules, page backgrounds and frames drawn around text are not pictures. Boxes are points
    from the page's top left."""
    import pypdfium2
    import pypdfium2.raw as pdfium_c

    from app.services.finding.page_pictures import _pdfium_lock

    shown = [tuple(r[1]) for r in regions or [] if r[0] == page]
    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            pg = pdf[page - 1]
            width, height = pg.get_width(), pg.get_height()
            images: List[Box] = []
            drawings: List[Box] = []
            for obj in pg.get_objects(max_depth=4):
                kind = obj.type
                if kind not in (pdfium_c.FPDF_PAGEOBJ_IMAGE, pdfium_c.FPDF_PAGEOBJ_PATH):
                    continue
                left, bottom, right, top = obj.get_bounds()
                box = (left, height - top, right, height - bottom)
                (images if kind == pdfium_c.FPDF_PAGEOBJ_IMAGE else drawings).append(box)
            if len(drawings) > MAX_DRAWINGS:
                drawings = []  # a page of countless strokes (a detailed map): drawn charts are not searched
            candidates = [b for b in images] + [c for c in _clusters(drawings)
                                                  if (c[2] - c[0]) * (c[3] - c[1]) >= MIN_DRAWING_SHARE * width * height]
            textpage = pg.get_textpage()
            ink = None
            try:
                found: List[Box] = []
                for box in _clusters(candidates):
                    w, h = box[2] - box[0], box[3] - box[1]
                    if w < MIN_PICTURE_PT or h < MIN_PICTURE_PT or w * h > MAX_PICTURE_SHARE * width * height:
                        continue
                    if _covered_share(box, shown) >= 0.5:
                        continue
                    inside = textpage.get_text_bounded(left=box[0], bottom=height - box[3], right=box[2],
                                                       top=height - box[1])
                    if len(inside.split()) >= TEXT_BOX_WORDS:
                        continue
                    if ink is None:
                        ink = _ink_without_text(pg, textpage)
                    if _ink_share(ink, box) < MIN_PICTURE_INK:
                        continue  # nothing to see but text: a white or clipping box behind the text
                    found.append(box)
            finally:
                textpage.close()
                pg.close()
        finally:
            pdf.close()
    return found


INK_DPI = 50
MIN_PICTURE_INK = 0.01  # a picture has at least this share of its area inked by something other than text


def _ink_without_text(pg, textpage):
    """The page drawn small in grey, with every letter's box painted white: what remains is pictures and lines."""
    from PIL import ImageDraw

    scale = INK_DPI / 72.0
    image = pg.render(scale=scale).to_pil().convert("L")
    draw = ImageDraw.Draw(image)
    height = pg.get_height()
    for i in range(textpage.count_chars()):
        left, bottom, right, top = textpage.get_charbox(i)
        if right > left and top > bottom:
            draw.rectangle([left * scale - 1, (height - top) * scale - 1, right * scale + 1, (height - bottom) * scale + 1],
                           fill=255)
    return image, scale


def _ink_share(ink, box: Box) -> float:
    image, scale = ink
    crop = image.crop((int(box[0] * scale), int(box[1] * scale), int(box[2] * scale) + 1, int(box[3] * scale) + 1))
    pixels = list(crop.getdata())
    return sum(p < 200 for p in pixels) / len(pixels) if pixels else 0.0


def text_in_box(pdf_path: str, page: int, box: Box) -> str:
    """The page's stored text inside a box (points from the top left)."""
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            pg = pdf[page - 1]
            textpage = pg.get_textpage()
            try:
                height = pg.get_height()
                return textpage.get_text_bounded(left=box[0], bottom=height - box[3], right=box[2], top=height - box[1])
            finally:
                textpage.close()
                pg.close()
        finally:
            pdf.close()


def lines_above(pdf_path: str, page: int, box: Optional[Box] = None) -> List[str]:
    """The text lines printed above a box on its page, top to bottom (the whole page without a box)."""
    text = text_in_box(pdf_path, page, (0.0, 0.0, 1e6, box[1] - 1 if box else 1e6))
    return [ln.strip() for ln in text.replace("\r", "").split("\n") if ln.strip()]


def line_above(pdf_path: str, page: int, box: Box) -> str:
    """The text line printed just above a box on its page ("" when nothing is above it)."""
    import pypdfium2

    from app.services.finding.page_pictures import _pdfium_lock

    with _pdfium_lock:
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            pg = pdf[page - 1]
            textpage = pg.get_textpage()
            try:
                height, width = pg.get_height(), pg.get_width()
                above = textpage.get_text_bounded(left=0, bottom=height - box[1] + 1, right=width, top=height)
            finally:
                textpage.close()
                pg.close()
        finally:
            pdf.close()
    lines = [ln.strip() for ln in above.replace("\r", "").split("\n") if ln.strip()]
    return lines[-1] if lines else ""
