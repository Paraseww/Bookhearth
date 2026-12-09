"""Checks Docling's heading and page-header guesses against the PDF's own type and positions.

Docling's layout model never sees fonts. It guesses "heading" from a line's
shape, so a short left-aligned line in body type ("2. For Sadness", "Dear Tom,")
can come out as a heading, while an identical line next to it does not. It also
calls any line at the very top of a page a running header, so a one-off title
there ("A Love Letter") is dropped with the real running headers.

This module reads the letters' fonts, sizes and positions from the PDF's text
layer and corrects those two guesses:

- a heading is kept only when it stands out from the page's body text: bigger,
  in another font (bold in a regular book), ALL CAPS, or centred;
- a page header is dropped only when it is a page number or repeats near the
  top of nearby pages (a real running header); otherwise it is kept as text, or
  as a heading when it stands out.

Pages without stored text (scans), and pieces whose letters come through a
broken font map (scrambled), are left as Docling made them: there is nothing
reliable to measure. The rest of such a page is still checked.
"""
import logging
import re
import statistics
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from docling_core.types.doc import ContentLayer, DocItemLabel, DoclingDocument

from app.services.text_layer import _SCRAMBLED

from app.services.pdfium_lock import PDFIUM_LOCK

logger = logging.getLogger("echo.heading_check")

# Share of a line's letters that must be in another font for the line to stand
# out by font: one italic word ("For *Sadness*") is emphasis, not a heading.
OTHER_FONT_SHARE = 0.8
# A heading this much taller than body text stands out by size.
BIGGER = 1.12
# Centred: starts this far (share of the column width) right of the column's left
# edge, with its middle this close to the column's middle.
CENTRED_INDENT = 0.08
CENTRED_SLACK = 0.06
# Fewer letters than this inside a box: nothing to measure, Docling's guess stands.
MIN_LETTERS = 2
# Pages either side searched for a repeat of a page header.
NEARBY_PAGES = 4
# Lines from the top of a nearby page compared with a page header.
TOP_LINES = 3

_NUMBER_ONLY = re.compile(r"^[\divxlcdmIVXLCDM.\s\-–—]*$")


@dataclass
class _Char:
    x0: float
    y0: float
    x1: float
    y1: float
    height: float  # loose box height: follows the font size, not the letter's shape
    font: str
    ch: str
    bad: bool = False  # set in a font with a broken letter map: not to be trusted


@dataclass
class _PageStyle:
    font: str
    height: float
    col_left: float
    col_right: float
    page_width: float


def _norm(text: str) -> str:
    """Letters only, lower case: running headers differ in page numbers and spacing."""
    return re.sub(r"[^a-z]", "", text.lower())


class _Pdf:
    """Lazily read letters and top lines of a PDF's pages."""

    def __init__(self, path: str):
        import pypdfium2

        with PDFIUM_LOCK:
            self.pdf = pypdfium2.PdfDocument(path)
        self._chars: Dict[int, Optional[List[_Char]]] = {}
        self._tops: Dict[int, List[str]] = {}

    def close(self) -> None:
        with PDFIUM_LOCK:
            self.pdf.close()

    def chars(self, page_no: int) -> Optional[List[_Char]]:
        """Letters on a page (1-based), or None when the page has no usable text."""
        if page_no in self._chars:
            return self._chars[page_no]
        with PDFIUM_LOCK:  # pdfium is not thread-safe; Docling may be reading with it in another thread
            result = self._read_chars(page_no)
        self._chars[page_no] = result
        return result

    def _read_chars(self, page_no: int) -> Optional[List[_Char]]:
        result: Optional[List[_Char]] = None
        if 1 <= page_no <= len(self.pdf):
            import ctypes

            import pypdfium2.raw as pdfium_c

            page = self.pdf[page_no - 1]
            tp = page.get_textpage()
            text = tp.get_text_range()
            if text.strip():
                result = []
                buf = ctypes.create_string_buffer(128)
                flags = ctypes.c_int()
                for i in range(tp.count_chars()):
                    ch = chr(pdfium_c.FPDFText_GetUnicode(tp, i))
                    bad = bool(_SCRAMBLED.match(ch)) or ch == "\ufffd"
                    if not (ch.isalnum() or bad):
                        continue
                    x0, y0, x1, y1 = tp.get_charbox(i, loose=True)
                    pdfium_c.FPDFText_GetFontInfo(tp, i, buf, 128, ctypes.byref(flags))
                    font = buf.value.decode("utf-8", "ignore")
                    result.append(_Char(x0, y0, x1, y1, y1 - y0, font, ch, bad))
            tp.close()
            page.close()
        return result

    def top_lines(self, page_no: int) -> List[str]:
        """The first few non-number lines of a page, normalised."""
        if page_no in self._tops:
            return self._tops[page_no]
        lines: List[str] = []
        if 1 <= page_no <= len(self.pdf):
            with PDFIUM_LOCK:
                page = self.pdf[page_no - 1]
                tp = page.get_textpage()
                text = tp.get_text_range()
                tp.close()
                page.close()
            for raw in re.split(r"[\r\n]+", text):
                norm = _norm(raw)
                if norm:
                    lines.append(norm)
                if len(lines) >= TOP_LINES:
                    break
        self._tops[page_no] = lines
        return lines


def _page_style(chars: List[_Char], doc: DoclingDocument, page_no: int, page_size) -> Optional[_PageStyle]:
    letters = [c for c in chars if c.ch.isalpha() and not c.bad]
    if not letters:
        return None
    font = Counter(c.font for c in letters).most_common(1)[0][0]
    height = statistics.median(c.height for c in letters if c.font == font)
    # The text column: the widest spread of Docling's body items on the page.
    lefts, rights = [], []
    for item, _ in doc.iterate_items():
        if getattr(item, "label", None) not in (DocItemLabel.TEXT, DocItemLabel.PARAGRAPH, DocItemLabel.LIST_ITEM):
            continue
        for prov in getattr(item, "prov", None) or []:
            if prov.page_no == page_no:
                box = prov.bbox.to_bottom_left_origin(page_size.height)
                lefts.append(box.l)
                rights.append(box.r)
    if not lefts:
        lefts = [c.x0 for c in letters]
        rights = [c.x1 for c in letters]
    return _PageStyle(font, height, min(lefts), max(rights), page_size.width)


def _chars_in(chars: List[_Char], box) -> List[_Char]:
    return [
        c for c in chars
        if box.l <= (c.x0 + c.x1) / 2 <= box.r and box.b <= (c.y0 + c.y1) / 2 <= box.t
    ]


def _stands_out(inside: List[_Char], text: str, style: _PageStyle) -> bool:
    letters = [c for c in inside if c.ch.isalpha()]
    if sum(1 for c in letters if c.font != style.font) >= OTHER_FONT_SHARE * len(letters):
        return True
    if statistics.median(c.height for c in letters) >= BIGGER * style.height:
        return True
    words = re.sub(r"[^A-Za-z]", "", text)
    if len(words) >= 3 and words.isupper():
        return True
    width = style.col_right - style.col_left
    if width <= 0:
        return False
    left = min(c.x0 for c in inside)
    right = max(c.x1 for c in inside)
    if left - style.col_left < CENTRED_INDENT * width:
        return False
    # Centred on the text column, or on the page (ragged-right text makes the
    # column look narrower than it is).
    middle = (left + right) / 2
    return min(
        abs(middle - (style.col_left + style.col_right) / 2),
        abs(middle - style.page_width / 2),
    ) <= CENTRED_SLACK * width


# A text piece may be a title Docling missed when it is this short and does not end like a sentence.
TITLE_MAX_WORDS = 12
_SENTENCE_END = re.compile(r"[.!?,;:\"\u201d]$")
# A piece no taller than this many letter heights is one line.
ONE_LINE = 1.6


def _maybe_title(text: str) -> bool:
    text = text.strip()
    return bool(text) and len(text.split()) <= TITLE_MAX_WORDS and not _SENTENCE_END.search(text)


def _is_running_header(text: str, page_no: int, pdf: _Pdf, other_headers: Dict[int, List[str]],
                       headings: Optional[Dict[int, List[str]]] = None) -> bool:
    if _NUMBER_ONLY.match(text):
        return True
    norm = _norm(text)
    if not norm:
        return True
    for p in range(page_no - NEARBY_PAGES, page_no + NEARBY_PAGES + 1):
        # The section's own heading close by: a header naming the section it is in (Think Python).
        if headings and norm in headings.get(p, []):
            return True
        if p == page_no:
            continue
        if norm in other_headers.get(p, []) or norm in pdf.top_lines(p):
            return True
    return False


def label_fixes(doc: DoclingDocument, pdf_path: str, page_offset: int = 0) -> Dict[str, DocItemLabel]:
    """Returns item reference -> corrected label for headings and page headers Docling got wrong.

    ``page_offset`` is added to the document's page numbers to get the PDF's:
    a chapter read in pieces is joined with its pages renumbered from 1.
    Items not in the result keep Docling's label. Any failure returns ``{}``.
    """
    try:
        pdf = _Pdf(pdf_path)
    except Exception as e:
        logger.warning(f"Could not open {pdf_path} to check headings: {e}")
        return {}
    try:
        return _label_fixes(doc, pdf, page_offset)
    except Exception as e:
        logger.warning(f"Heading check failed, keeping Docling's labels: {e}")
        return {}
    finally:
        pdf.close()


def _label_fixes(doc: DoclingDocument, pdf: _Pdf, offset: int) -> Dict[str, DocItemLabel]:
    fixes: Dict[str, DocItemLabel] = {}
    styles: Dict[int, Optional[_PageStyle]] = {}
    headers: Dict[int, List[str]] = {}
    headings: Dict[int, List[str]] = {}  # PDF page -> normalised text of the headings Docling found there
    candidates: List[Tuple[object, DocItemLabel]] = []
    for item, _ in doc.iterate_items(included_content_layers=set(ContentLayer)):
        label = getattr(item, "label", None)
        if label == DocItemLabel.TEXT and _maybe_title(getattr(item, "text", "") or ""):
            if len(getattr(item, "prov", None) or []) == 1:
                candidates.append((item, label))
            continue
        if label not in (DocItemLabel.SECTION_HEADER, DocItemLabel.PAGE_HEADER):
            continue
        provs = getattr(item, "prov", None) or []
        if label == DocItemLabel.SECTION_HEADER:
            for prov in provs:
                headings.setdefault(prov.page_no + offset, []).append(_norm(getattr(item, "text", "") or ""))
        if len(provs) != 1:
            continue
        if label == DocItemLabel.PAGE_HEADER:
            headers.setdefault(provs[0].page_no + offset, []).append(_norm(getattr(item, "text", "") or ""))
        candidates.append((item, label))

    for item, label in candidates:
        prov = item.prov[0]
        text = (getattr(item, "text", "") or "").strip()
        page = doc.pages.get(prov.page_no)
        pdf_page = prov.page_no + offset
        chars = pdf.chars(pdf_page)
        if page is None or not chars or not text:
            continue
        if pdf_page not in styles:
            styles[pdf_page] = _page_style(chars, doc, prov.page_no, page.size)
        style = styles[pdf_page]
        if style is None:
            continue
        inside = _chars_in(chars, prov.bbox.to_bottom_left_origin(page.size.height))
        if sum(1 for c in inside if c.ch.isalpha()) < MIN_LETTERS or any(c.bad for c in inside):
            continue
        if label == DocItemLabel.TEXT:
            # A centred title on one line that Docling called text: at a page foot it would be glued onto
            # the next page's first paragraph.
            box = prov.bbox.to_bottom_left_origin(page.size.height)
            if box.t - box.b <= ONE_LINE * style.height and _stands_out(inside, text, style):
                fixes[item.self_ref] = DocItemLabel.SECTION_HEADER
        elif label == DocItemLabel.SECTION_HEADER:
            if not _stands_out(inside, text, style):
                fixes[item.self_ref] = DocItemLabel.TEXT
        elif not _is_running_header(text, pdf_page, pdf, headers, headings):
            fixes[item.self_ref] = DocItemLabel.SECTION_HEADER if _stands_out(inside, text, style) else DocItemLabel.TEXT
    return fixes


def split_titles(doc: DoclingDocument, pdf_path: str, page_offset: int = 0) -> int:
    """Splits titles Docling joined to the next page's first paragraph; returns how many.

    Docling joins text over a page break when the first part has no full stop. A centred one-line title
    at a page foot that Docling called text (the Windows reader, Mars p126) thus became the start of the
    next page's paragraph. Each such title is put back as a heading of its own, in place, before the
    rest. Any failure leaves the document as it is.
    """
    try:
        pdf = _Pdf(pdf_path)
    except Exception as e:
        logger.warning(f"Could not open {pdf_path} to check joined titles: {e}")
        return 0
    split = 0
    try:
        styles: Dict[int, Optional[_PageStyle]] = {}
        for item, _ in list(doc.iterate_items()):
            if getattr(item, "label", None) != DocItemLabel.TEXT:
                continue
            provs = list(getattr(item, "prov", None) or [])
            if len(provs) < 2 or provs[1].page_no <= provs[0].page_no or not provs[0].charspan:
                continue
            text = getattr(item, "text", "") or ""
            start, end = provs[0].charspan
            title = text[start:end].strip()
            rest = text[end:].strip()
            page = doc.pages.get(provs[0].page_no)
            if not _maybe_title(title) or not rest or page is None:
                continue
            pdf_page = provs[0].page_no + page_offset
            chars = pdf.chars(pdf_page)
            if not chars:
                continue
            if pdf_page not in styles:
                styles[pdf_page] = _page_style(chars, doc, provs[0].page_no, page.size)
            style = styles[pdf_page]
            box = provs[0].bbox.to_bottom_left_origin(page.size.height)
            inside = _chars_in(chars, box)
            if (style is None or sum(1 for c in inside if c.ch.isalpha()) < MIN_LETTERS or any(c.bad for c in inside)
                    or box.t - box.b > ONE_LINE * style.height or not _stands_out(inside, title, style)):
                continue
            doc.insert_heading(sibling=item, text=title, orig=title, level=1, prov=provs[0].model_copy(), after=False)
            cut = len(text) - len(text[end:].lstrip())
            moved = []
            for prov in provs[1:]:
                p = prov.model_copy()
                if p.charspan:
                    p.charspan = (max(0, p.charspan[0] - cut), max(0, p.charspan[1] - cut))
                moved.append(p)
            item.text = rest
            item.orig = rest
            item.prov = moved
            split += 1
    except Exception as e:
        logger.warning(f"Checking joined titles failed: {e}")
    finally:
        pdf.close()
    return split
