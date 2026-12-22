import difflib
import json
import logging
import os
import re
import sys
import threading
import time
import types
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app import config

from app.services.contents_layout import contents_only, rebuild_contents
from app.services.docling_export import structured_markdown
from app.services.formula_images import formula_writer
from app.services.heading_check import label_fixes, split_titles
from app.services.ocr_patch import PieceReader, patch_scrambled
from app.services.finding.spots import blocks_with_spans
from app.services.fixing.layout_fix import Edit, apply_edit as layout_apply_edit
from app.services.quality_check import find_issues, is_too_short, split_blocks
from app.services.text_layer import pages_needing_ocr, pages_with_broken_text
from app.services.chapter_detector import apply_chapter_heading, clean_text, trim_to_markers

logger = logging.getLogger(__name__)

_READER_ENV = "ECHO_PDF_READER"


@lru_cache(maxsize=1)
def pdf_reader_backend() -> Optional[type]:
    """The PDF reader Docling should use: ``None`` for its own (docling-parse), else pypdfium2's.

    Windows Smart App Control blocks docling-parse's native file on many PCs. Docling's pypdfium2
    reader still gives the full layout (pictures, contents pages, tables), so it is used instead of
    falling back to plain text. ``ECHO_PDF_READER=pypdfium2`` or ``docling-parse`` forces a reader.
    """
    forced = (os.environ.get(_READER_ENV) or "").strip().lower()
    if forced not in ("", "pypdfium2", "docling-parse"):
        logger.warning(f"{_READER_ENV}={forced!r} is not 'pypdfium2' or 'docling-parse': ignoring it.")
        forced = ""
    if forced == "docling-parse":
        return None
    if not forced:
        try:
            import docling_parse.pdf_parsers  # noqa: F401
            # docling-parse may load and still be a version Docling can't use (desktop copy,
            # 2026-12-21: docling 2.157 with docling-parse 5.6): Docling then refuses every PDF.
            from docling.backend import docling_parse_backend

            unusable = getattr(docling_parse_backend, "_DOCLING_PARSE_IMPORT_ERROR", None)
            if unusable is not None:
                raise ImportError(f"Docling can't use this docling-parse: {unusable}")
            return None
        except (ImportError, OSError) as e:
            logger.warning(f"docling-parse cannot load ({e}): Docling reads PDFs with pypdfium2.")
    from app.services.pdfium_lock import share_pdfium_lock
    from app.services.pdfium_reader import EchoPdfiumBackend

    share_pdfium_lock()  # Docling's pypdfium2 module was just imported: it must take Echo's pdfium lock
    return EchoPdfiumBackend

# Docling's models that Echo uses: page layout, table structure and RapidOCR. Folder names are
# the ones docling.utils.model_downloader writes.
MODEL_FOLDERS = ("docling-project--docling-layout-heron", "docling-project--docling-models", "RapidOcr")


def models_complete(folder: Path) -> bool:
    """True when every model folder Echo needs is there and holds files."""
    return all((folder / name).is_dir() and any(p.is_file() for p in (folder / name).rglob("*"))
               for name in MODEL_FOLDERS)


@lru_cache(maxsize=1)
def docling_models_dir() -> Optional[Path]:
    """Echo's own models folder when it holds every model, else ``None`` (Docling downloads them).

    With the folder, Docling never goes online: reading PDFs works without the internet.
    """
    folder = Path(config.MODELS_DIR)
    if models_complete(folder):
        os.environ["HF_HUB_OFFLINE"] = "1"
        logger.info(f"Docling reads its models from {folder} (no internet needed).")
        return folder
    logger.warning(
        f"Docling models not found in {folder}: Docling will download them when first needed. "
        "Run backend/scripts/download_models.py to read PDFs without the internet."
    )
    return None


# Shimming regex and pypdfium2 before importing docling / transformers to prevent
# Windows Defender / Smart App Control / WDAC policies from blocking unsigned binary extensions.
if "regex" not in sys.modules:
    try:
        import regex  # noqa: F401
    except ImportError:
        import re as _std_re
        sys.modules["regex"] = _std_re
        sys.modules["regex._regex"] = _std_re
        sys.modules["regex._main"] = _std_re
        sys.modules["regex._regex_core"] = _std_re

if "pypdfium2" not in sys.modules:
    try:
        import pypdfium2  # noqa: F401
    except ImportError:
        mock_pdfium = types.ModuleType("pypdfium2")
        mock_pdfium.raw = types.ModuleType("pypdfium2.raw")
        mock_pdfium.PdfTextPage = type("PdfTextPage", (), {})
        mock_pdfium._helpers = types.ModuleType("pypdfium2._helpers")
        mock_pdfium._helpers.misc = types.ModuleType("pypdfium2._helpers.misc")
        mock_pdfium._helpers.misc.PdfiumError = Exception
        sys.modules["pypdfium2"] = mock_pdfium
        sys.modules["pypdfium2.raw"] = mock_pdfium.raw
        sys.modules["pypdfium2._helpers"] = mock_pdfium._helpers
        sys.modules["pypdfium2._helpers.misc"] = mock_pdfium._helpers.misc

PLAIN_TEXT_ENGINE = "Plain text (pypdfium2)"

# Part of every cache file name. Bump it when the extracted text changes shape:
# old files are then ignored and each chapter is extracted once more.
# 2: chapter markdown built from Docling structure labels (docling_export).
# 3: broken characters (U+FFFD) are kept so the reader can mark them.
# 4: pages with scrambled stored text are read with OCR (text_layer.pages_with_broken_text).
# 5: headings and page headers checked against the PDF's fonts and positions (heading_check).
# 6: sentences cut by a page break joined when the line fills the column, and list items continued.
# 7: scrambled pieces read again from the page picture instead of OCR-ing whole pages (ocr_patch).
# 8: side-by-side two-column charts written as tables (side_by_side).
# 9: a bullet list printed in two columns is written as one list.
# 10: a chart running on to the next page continues the table above.
# 11: charts in any number of columns of any width, columns found from the gaps on the page; cells
#     Docling glued together cut apart with the PDF text; a chart continued by a Docling table joins it.
# 12: an item with one box per part becomes a piece per box; a chart continued as a list on the next
#     page joins it; charts never take part of an item (pages 81-82 "Women Need To Receive").
# 13: equations Docling leaves without text come back as pictures cut from the page (formula_images);
#     fixes made on the v12 text carry over (``_load_fixes``).
# 14: figures, pictures, tables, Echo's charts and contents pages shown as pictures cut from the page;
#     text Docling finds inside a picture or table is no longer repeated (user, 2026-12-02).
# 15: a heading printed at the top of a page but listed after its text by Docling goes back to the top, so
#     the chapter cut no longer drops that page (Karafyllidis ch 1, page 19; user, 2026-12-03).
# 16: the completeness guard checks every chapter against the PDF's own words and puts lost text back.
# 17: every chapter read again with 2026-12-22's rules (charts kept whole across pages, paired lists, panels,
#     code lines, tables printed without lines, two-row tables, forms): those changes left this number at 16, so
#     chapters read earlier that day kept the old text (Mars ch 10: a caption between the two halves of a table).
# 18: a caption printed under a contents-like table stays under it (boxes measured from the page's top and
#     bottom were compared as if alike, so it moved between the two halves of a table; Mars p119-120).
EXPORT_VERSION = 18


def pdfium_page_texts(pdf_path: str, first_page: int = 1, last_page: Optional[int] = None) -> List[Tuple[int, str]]:
    """Raw text of pages ``first_page..last_page`` (1-based, inclusive) using pypdfium2.

    This is the fallback reader for machines where the docling-parse native
    extension cannot load (for example when Windows Application Control blocks it).
    """
    import pypdfium2 as pdfium

    from app.services.finding.page_pictures import _pdfium_lock

    # pdfium is not thread-safe: reading a book's pages while a background extraction uses it could fail,
    # and chapter detection then fell back to a cruder reader (and to asking Claude).
    with _pdfium_lock:
        pdf = pdfium.PdfDocument(pdf_path)
        try:
            total = len(pdf)
            last = total if last_page is None else min(last_page, total)
            out: List[Tuple[int, str]] = []
            for p_num in range(max(1, first_page), last + 1):
                page = pdf[p_num - 1]
                try:
                    textpage = page.get_textpage()
                    try:
                        text = textpage.get_text_range() or ""
                    finally:
                        textpage.close()
                finally:
                    page.close()
                out.append((p_num, text.replace("\r\n", "\n").replace("\r", "\n")))
            return out
        finally:
            pdf.close()


def reflow_plain_text(text: str) -> str:
    """Turns hard-wrapped PDF page text into paragraphs separated by blank lines."""
    text = re.sub(r"(\w)-\n(?=[a-z])", r"\1", text)  # re-join words hyphenated across lines
    paragraphs = []
    for block in re.split(r"\n\s*\n", text):
        joined = " ".join(line.strip() for line in block.split("\n") if line.strip())
        if joined:
            paragraphs.append(joined)
    return "\n\n".join(paragraphs)


def decode_shifted_font_text(text: str) -> str:
    """
    Universally decodes PDF subset fonts that have shifted CMap encodings (e.g. Palatino Linotype subset).
    This operates universally at the character/codepoint level across any page without
    needing hardcoded text or table regexes.
    """
    # 1. Normalize spaces first so \xa0 never maps to 'w'
    text = text.replace("\xa0", " ").replace("\u202f", " ").replace("\u2007", " ")

    if "ȱ" not in text and not any(c in text for c in ("\x92", "\x9c", "\x8a", "\x94", "\x8e", "Ȃ", "ȇ", "ǯ")):
        return text

    res = []
    for c in text:
        code = ord(c)
        if code == 561:  # shifted space
            res.append(" ")
        elif code in (514, 519):  # shifted apostrophe
            res.append("'")
        elif code in (520, 522):  # shifted quotes
            res.append('"')
        elif code == 559:  # shifted period
            res.append(".")
        elif code == 560:  # shifted comma
            res.append(",")
        elif code == 563:  # shifted question mark
            res.append("?")
        elif code == 27:  # shifted 'Y'
            res.append("Y")
        elif 138 <= code <= 165 and code != 160:  # shifted lowercase a-z
            res.append(chr(code - 41))
        elif 1 <= code <= 26 and code not in (9, 10, 13):  # shifted uppercase A-Z
            res.append(chr(code + 62))
        else:
            res.append(c)
    return "".join(res)


def post_process_docling_markdown(md: str) -> str:
    """
    Universal post-processing for Docling Markdown output:
    1. Decodes shifted font encodings across any pages.
    2. Normalizes non-breaking spaces and typography.
    3. Strips unmapped control characters and empty header artifacts.
    """
    # 1. Decode shifted font characters universally
    md = decode_shifted_font_text(md)

    # 2. Normalize non-breaking and thin spaces
    md = md.replace("\xa0", " ").replace("\u202f", " ").replace("\u2007", " ").replace("\u200b", "")

    # 3. Clean stray control characters. Replacement glyphs (U+FFFD) stay: they mark
    #    text that could not be read, which the reader underlines for fixing.
    md = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", md)

    # 4. Remove empty heading artifacts (e.g. # **** or bare # )
    md = re.sub(r"#{1,6}\s*[\*_\s]+(?:\n|$)", "", md)

    # 5. Repair broken-font artefacts (doubled quotes, hyphen runs, padded spaces)
    #    line by line, keeping the indentation that nested lists rely on.
    lines = []
    for line in md.split("\n"):
        if _PAGE_NUMBER_LINE.match(line):
            continue  # a printed page number that ended up as its own paragraph
        if _HTML_COMMENT_LINE.match(line):
            lines.append(line.strip())  # markers such as <!-- image -->: hyphen repair would break them
            continue
        body = line.lstrip(" ")
        lines.append(line[: len(line) - len(body)] + clean_text(body).rstrip())
    md = "\n".join(lines)

    # 6. Never more than one blank line in a row
    return re.sub(r"\n{3,}", "\n\n", md).strip("\n")


_PAGE_NUMBER_LINE = re.compile(r"^\s*\d{1,4}\s*$")
_HTML_COMMENT_LINE = re.compile(r"^\s*<!--.*-->\s*$")


def finish_chapter_text(text: str, title: str = "", start_marker: str = "", end_marker: str = "") -> str:
    """Cuts extracted text to the chapter's own edges and gives it one title heading."""
    text = trim_to_markers(text, start_marker or "", end_marker or "")
    if title:
        text = apply_chapter_heading(text, title)
    return text


# A block that an earlier word fix changed still looks this much like its extracted text.
BLOCK_SIMILARITY = 0.8


CODE_LINE_PT = 3.0
"""Letters whose middles are this close in height sit on one line of a code sample."""
CODE_STEP_SLACK = 0.2
"""A code font's letters start a whole number of steps apart, give or take this share of a step."""
CODE_OFF_SHARE = 0.1
"""More letters than this share off the steps: not a code font."""
CODE_WORD_GAP = 0.25
"""In an ordinary-font line inside a code box, a gap wider than this share of a code step is a space."""


LINE_PT = 3.0
"""Letters whose middles are this close (points) share a printed line."""
RUN_GAP = 0.8
"""A gap this wide (share of the line's height) splits a printed line into runs (table cells); word
spaces, even in justified text, are far narrower."""
WORD_GAP = 0.15
"""A gap this wide (share of the line's height) between two letters of a run is a space."""


def _pdf_lines_in(pdf_path: str, page_offset: int):
    """``lines_in(page, box)``: the printed lines inside a box (points, bottom-left origin) of a Docling
    page, top to bottom, each split into runs at wide gaps (see ``lineless_tables``). Empty when the
    page has no letters there (a scan)."""
    from app.services.lineless_tables import Line

    opened: Dict[str, Any] = {}

    def lines_in(page_no: int, box) -> List[Line]:
        import pypdfium2

        from app.services.finding.page_pictures import _pdfium_lock

        left, top, right, bottom = box
        letters = []  # (middle height, left, right, bottom, top, char)
        with _pdfium_lock:
            if "pdf" not in opened:
                opened["pdf"] = pypdfium2.PdfDocument(pdf_path)
            page = opened["pdf"][page_no + page_offset - 1]
            try:
                textpage = page.get_textpage()
                try:
                    for i in range(textpage.count_chars()):
                        char = textpage.get_text_range(i, 1)
                        if not char.strip():
                            continue
                        x0, y0, x1, y1 = textpage.get_charbox(i, loose=True)
                        middle = (y0 + y1) / 2
                        if left - 1 <= (x0 + x1) / 2 <= right + 1 and bottom - 1 <= middle <= top + 1:
                            letters.append((middle, x0, x1, y0, y1, char))
                finally:
                    textpage.close()
            finally:
                page.close()
        rows: List[List[Tuple[float, float, float, float, float, str]]] = []
        for letter in sorted(letters, key=lambda c: -c[0]):
            if rows and abs(rows[-1][0][0] - letter[0]) <= LINE_PT:
                rows[-1].append(letter)
            else:
                rows.append([letter])
        out: List[Line] = []
        for row in rows:
            row.sort(key=lambda c: c[1])
            height = max(1.0, max(c[4] for c in row) - min(c[3] for c in row))
            runs: List[Tuple[float, float, str]] = []
            start, text = row[0][1], row[0][5]
            for a, b in zip(row, row[1:], strict=False):
                gap = b[1] - a[2]
                if gap >= RUN_GAP * height:
                    runs.append((start, a[2], text))
                    start, text = b[1], b[5]
                else:
                    text += (" " if gap > WORD_GAP * height else "") + b[5]
            runs.append((start, row[-1][2], text))
            out.append(Line(top=max(c[4] for c in row), bottom=min(c[3] for c in row), runs=runs))
        return out

    return lines_in


def _pdf_code_in(pdf_path: str, page_offset: int):
    """``code_in(page, box)``: the code sample in a box (points, bottom-left origin) of a Docling page
    as the PDF prints it, one line per printed line, indented by its letters' position (a code font's
    letters are all one width). None when the page has no letters there (a scan)."""

    opened: Dict[str, Any] = {}

    def code_in(page_no: int, box) -> Optional[str]:
        import pypdfium2

        from app.services.finding.page_pictures import _pdfium_lock

        left, top, right, bottom = box
        letters = []  # (middle height, left, right, char)
        with _pdfium_lock:
            if "pdf" not in opened:
                opened["pdf"] = pypdfium2.PdfDocument(pdf_path)
            page = opened["pdf"][page_no + page_offset - 1]
            try:
                textpage = page.get_textpage()
                try:
                    for i in range(textpage.count_chars()):
                        char = textpage.get_text_range(i, 1)
                        if not char.strip():
                            continue
                        x0, y0, x1, y1 = textpage.get_charbox(i, loose=True)  # the letter's whole slot
                        middle = (y0 + y1) / 2
                        if left - 1 <= (x0 + x1) / 2 <= right + 1 and bottom - 1 <= middle <= top + 1:
                            letters.append((middle, x0, x1, char))
                finally:
                    textpage.close()
            finally:
                page.close()
        if not letters:
            return None
        lines: List[List[Tuple[float, float, float, str]]] = []
        for letter in sorted(letters, key=lambda c: -c[0]):
            if lines and abs(lines[-1][0][0] - letter[0]) <= CODE_LINE_PT:
                lines[-1].append(letter)
            else:
                lines.append([letter])
        for line in lines:
            line.sort(key=lambda c: c[1])
        # A code font's letters stand one step apart: the usual distance from a letter to the next.
        steps = sorted(b[1] - a[1] for line in lines for a, b in zip(line, line[1:], strict=False) if b[1] > a[1])
        step = steps[len(steps) // 2] if steps else 0
        if step <= 0:
            return None

        def code_font(line) -> bool:  # every letter a whole number of steps after the one before
            pairs = list(zip(line, line[1:], strict=False))
            off = sum(1 for x, y in pairs if abs((y[1] - x[1]) / step - round((y[1] - x[1]) / step)) > CODE_STEP_SLACK)
            return off <= CODE_OFF_SHARE * len(pairs)

        # Only a code font: elsewhere a wide letter would read as a space. A line or two in the book's
        # font (an introduction Docling took into the box) are spaced by their word gaps.
        coded = [code_font(line) for line in lines]
        if sum(coded) < 0.5 * len(lines):
            return None
        start = min(x0 for _, x0, _, _ in letters)
        out = []
        for line, in_code in zip(lines, coded, strict=True):
            pairs = list(zip(line, line[1:], strict=False))
            text = line[0][3]
            for x, y in pairs:
                if in_code:  # spaces by steps
                    text += " " * max(0, round((y[1] - x[1]) / step) - 1)
                elif y[1] - x[2] > CODE_WORD_GAP * step:  # an ordinary line Docling took in: real word gaps
                    text += " "
                text += y[3]
            out.append(" " * max(0, round((line[0][1] - start) / step)) + text)
        return "\n".join(out)

    return code_in


def _pdf_text_in(pdf_path: str, page_offset: int):
    """``text_in(page, box)`` for the chart finder: the PDF's own text in a box (points, bottom-left
    origin) of a Docling page; empty when the page has no usable text (a scan)."""

    opened: Dict[str, Any] = {}  # the PDF, opened once for this chapter on first use

    def text_in(page_no: int, box) -> str:
        import pypdfium2

        from app.services.finding.page_pictures import _pdfium_lock

        left, top, right, bottom = box
        with _pdfium_lock:
            if "pdf" not in opened:
                opened["pdf"] = pypdfium2.PdfDocument(pdf_path)
            page = opened["pdf"][page_no + page_offset - 1]
            try:
                textpage = page.get_textpage()
                try:
                    return textpage.get_text_bounded(left=left, bottom=bottom, right=right, top=top) or ""
                finally:
                    textpage.close()
            finally:
                page.close()

    return text_in


class DoclingService:
    """
    On-demand AI layout and document structure extraction service.
    Processes individual chapters into structured Markdown with headings, tables,
    and cleanly separated list items and paragraphs.

    If Docling cannot run (native extension blocked, models unavailable, conversion
    error) the chapter's plain page text from pypdfium2 is used instead, so callers
    get readable text rather than an error.
    """

    def __init__(self, storage_dir: str):
        self.storage_dir = storage_dir
        self.cache_dir = os.path.join(storage_dir, "docling_cache")
        os.makedirs(self.cache_dir, exist_ok=True)
        self._converter = None
        self._ocr_converter = None  # created only when a scanned page is met
        self._lock = threading.RLock()  # serialises Docling conversions
        self._last_regions: List[Any] = []  # picture regions of the last _docling_markdown run (under _lock)
        self._last_furniture: List[str] = []  # its running headers and footers
        self._state_lock = threading.Lock()  # guards the bookkeeping sets below
        self._active_extractions: set = set()
        self._prefetching: set = set()
        # book id -> chapter id the reader has open; background work continues from there
        self._focus: Dict[str, str] = {}
        # Books removed from the library; a running background worker stops for them
        self._forgotten: set = set()
        # Set once the Docling engine itself fails to load; later calls skip straight
        # to the plain-text fallback instead of retrying a blocked native import.
        self._docling_unavailable: Optional[str] = None

    # ------------------------------------------------------------------
    # Cache helpers
    # ------------------------------------------------------------------
    def _cache_path(self, book_id: str, chapter_id: str) -> str:
        return os.path.join(self.cache_dir, f"{book_id}_{chapter_id}.v{EXPORT_VERSION}.md")

    def _plain_cache_path(self, book_id: str, chapter_id: str) -> str:
        return os.path.join(self.cache_dir, f"{book_id}_{chapter_id}.v{EXPORT_VERSION}.plain.md")

    @staticmethod
    def _read(path: str) -> Optional[str]:
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            logger.warning(f"Error reading docling cache file {path}: {e}")
            return None

    @staticmethod
    def _write(path: str, text: str) -> None:
        tmp = f"{path}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        except Exception as e:
            logger.warning(f"Failed to write docling cache {path}: {e}")

    def get_chapter_status(self, book_id: str, chapter_id: str) -> str:
        """Returns 'ready' if cached, 'extracting' if actively processing, or 'queued'.

        Only checks that a cache file exists; never reads it.
        """
        if os.path.exists(self._cache_path(book_id, chapter_id)) or os.path.exists(
            self._plain_cache_path(book_id, chapter_id)
        ):
            return "ready"
        with self._state_lock:
            if (book_id, chapter_id) in self._active_extractions:
                return "extracting"
        return "queued"

    def _extracted_text(self, book_id: str, chapter_id: str) -> Optional[str]:
        """The extracted text as cached: Docling layout first, then the plain-text fallback."""
        return self._read(self._cache_path(book_id, chapter_id)) or self._read(
            self._plain_cache_path(book_id, chapter_id)
        )

    def get_cached_markdown(self, book_id: str, chapter_id: str) -> Optional[str]:
        """The chapter's text as the reader sees it: the cached extraction with applied fixes."""
        base = self._extracted_text(book_id, chapter_id)
        if base is None:
            return None
        applied = self._load_fixes(book_id, chapter_id)["applied"]
        return self._replay(base, applied)[0] if applied else base

    # ------------------------------------------------------------------
    # Fixes (see quality_check): stored next to the cache, replayed on read
    # ------------------------------------------------------------------
    def _fixes_path(self, book_id: str, chapter_id: str) -> str:
        return os.path.join(self.cache_dir, f"{book_id}_{chapter_id}.v{EXPORT_VERSION}.fixes.json")

    def retitle_cached(self, book_id: str, chapter_id: str, old: str, new: str) -> None:
        """A renamed chapter: its cached texts (every version, plain ones too) that open with ``# old`` open with
        ``# new``. Nothing else in them changes, so fixes made on them still apply."""
        prefix = f"{book_id}_{chapter_id}.v"
        try:
            names = os.listdir(self.cache_dir)
        except OSError:
            return
        for name in names:
            if not (name.startswith(prefix) and name.endswith(".md")):
                continue
            path = os.path.join(self.cache_dir, name)
            text = self._read(path)
            if text is None:
                continue
            first, sep, rest = text.partition("\n")
            if first.strip() == f"# {old}":
                self._write(path, f"# {new}{sep}{rest}")

    def _load_fixes(self, book_id: str, chapter_id: str) -> Dict[str, Any]:
        raw = self._read(self._fixes_path(book_id, chapter_id))
        # The chapter was extracted again for a new EXPORT_VERSION: fixes made on the newest older text are
        # replayed, and ``_replay`` drops those whose paragraph is no longer there.
        for older in range(EXPORT_VERSION - 1, max(0, EXPORT_VERSION - 10), -1):
            if raw is not None:
                break
            raw = self._read(os.path.join(self.cache_dir, f"{book_id}_{chapter_id}.v{older}.fixes.json"))
        data: Dict[str, Any] = {}
        if raw:
            try:
                data = json.loads(raw)
            except ValueError:
                logger.warning(f"Ignoring unreadable fixes file for {book_id}/{chapter_id}")
        return {"applied": list(data.get("applied") or []), "prepared": dict(data.get("prepared") or {})}

    def _save_fixes(self, book_id: str, chapter_id: str, fixes: Dict[str, Any]) -> None:
        self._write(self._fixes_path(book_id, chapter_id), json.dumps(fixes, ensure_ascii=False))

    @staticmethod
    def _replay(base: str, applied: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
        """``base`` with each fix applied in order, and the fixes that still applied.

        A fix replaces the exact run of blocks it was made on (``before``) with
        ``after``. One whose ``before`` is gone (the text was extracted again)
        is skipped.
        """
        blocks = split_blocks(base)
        kept = []
        for fix in applied:
            before, after = fix["before"], [b for b in fix["after"] if b.strip()]
            n = len(before)
            at = next((i for i in range(len(blocks) - n + 1) if blocks[i:i + n] == before), None)
            if at is None:
                continue
            blocks[at:at + n] = after
            kept.append(fix)
        return "\n\n".join(blocks), kept

    def apply_fix(self, book_id: str, chapter_id: str, issue_id: str, after: List[str], by: str) -> str:
        """Replaces the blocks of issue ``issue_id`` with ``after``; returns the new text.

        Raises ``KeyError`` when the chapter has no such issue (any more).
        """
        with self._state_lock:
            text = self.get_cached_markdown(book_id, chapter_id)
            issue = next((i for i in find_issues(text or "") if i["id"] == issue_id), None)
            if issue is None:
                raise KeyError(issue_id)
            blocks = split_blocks(text)
            span = 2 if issue["code"] == "broken_lines" else 1
            fixes = self._load_fixes(book_id, chapter_id)
            fixes["applied"].append({
                "id": issue_id, "code": issue["code"], "by": by,
                "before": blocks[issue["block"]:issue["block"] + span], "after": list(after),
            })
            fixes["prepared"].pop(issue_id, None)
            self._save_fixes(book_id, chapter_id, fixes)
            return self.get_cached_markdown(book_id, chapter_id) or ""

    @staticmethod
    def _locate_block(blocks: List[str], base: str, rel: int, wrong: str) -> Optional[Tuple[List[str], int, int]]:
        """Finds the current block holding the base block's ``wrong`` (at ``rel`` in ``base``), by content.

        Layout edits applied earlier may have joined, moved or removed blocks, so a block number of the
        base text is not trusted. Tried in turn, each accepted only when unique: the block equal to
        ``base``; the block containing ``base`` whole (a join keeps it); the block that still starts
        with ``base`` up to and including ``wrong`` (an earlier word fix changed its end); the block that
        still ends with ``base`` from ``wrong`` on (an earlier word fix changed its start). Else None."""
        def unique(hits: List[int]) -> Optional[int]:
            return hits[0] if len(hits) == 1 else None

        def similar(block: str) -> bool:  # an earlier word fix changes a few words, not the whole block
            return difflib.SequenceMatcher(None, base, block, autojunk=False).ratio() >= BLOCK_SIMILARITY

        n = unique([i for i, b in enumerate(blocks) if b == base])
        if n is not None:
            return blocks, n, rel
        if base:
            n = unique([i for i, b in enumerate(blocks) if b.count(base) == 1])
            if n is not None:
                return blocks, n, blocks[n].index(base) + rel
        head = base[:rel + len(wrong)]
        n = unique([i for i, b in enumerate(blocks) if b.startswith(head) and similar(b)])
        if n is not None:
            return blocks, n, rel
        tail = base[rel:]
        n = unique([i for i, b in enumerate(blocks) if b.endswith(tail) and similar(b)])
        if n is not None:
            return blocks, n, len(blocks[n]) - len(tail)
        return None

    def apply_correction(self, book_id: str, chapter_id: str, text: str, start: int, end: int,
                         wrong: str, right: str, by: str = "ai") -> bool:
        """Replaces ``wrong`` by ``right`` where it stands exactly once inside ``text[start:end]``.

        ``text`` is the chapter text the offsets belong to. Returns False, changing nothing, when
        ``wrong`` is not found exactly once there or its block cannot be told apart in the current
        text. One applied fix per spot (id ``ai-<start>-<end>``), so Undo works on it. Fixes in one
        block must be applied from the end of the text backwards, so earlier offsets stay valid."""
        if not wrong or wrong == right or not 0 <= start <= end <= len(text):
            return False
        span = text[start:end]
        if span.count(wrong) != 1:
            return False
        pos = start + span.index(wrong)
        fix_id = f"ai-{start}-{end}"
        with self._state_lock:
            current = self.get_cached_markdown(book_id, chapter_id)
            fixes = self._load_fixes(book_id, chapter_id)
            if current is None or any(f["id"] == fix_id for f in fixes["applied"]):
                return False
            spans = list(blocks_with_spans(text))
            index = next((n for n, (b0, b1, _) in enumerate(spans) if b0 <= pos and pos + len(wrong) <= b1), None)
            if index is None:
                return False
            located = self._locate_block(split_blocks(current), spans[index][2], pos - spans[index][0], wrong)
            if located is None:
                return False
            blocks, block_no, offset = located
            block = blocks[block_no]
            changed = block[:offset] + right + block[offset + len(wrong):]
            fixes["applied"].append({"id": fix_id, "code": "ai_fix", "by": by, "before": [block], "after": [changed]})
            self._save_fixes(book_id, chapter_id, fixes)
            return True

    def apply_edit(self, book_id: str, chapter_id: str, edit: Edit, fix_id: str) -> bool:
        """Applies a layout edit (block numbers of the current text) as one fix, so Undo works on it.

        Word fixes keep the block count, so the numbers of a spot still match the current text. Returns
        False, changing nothing, when the edit does not fit (``ValueError``), ``fix_id`` exists, or the
        replaced run of blocks is not unique in the current text."""
        with self._state_lock:
            current = self.get_cached_markdown(book_id, chapter_id)
            fixes = self._load_fixes(book_id, chapter_id)
            if current is None or any(f["id"] == fix_id for f in fixes["applied"]):
                return False
            blocks = split_blocks(current)
            try:
                lo, hi, new = layout_apply_edit(blocks, edit)
            except ValueError:
                return False
            before = blocks[lo:hi + 1]
            n = len(before)
            if sum(blocks[i:i + n] == before for i in range(len(blocks) - n + 1)) != 1:
                return False
            fixes["applied"].append({"id": fix_id, "code": "layout_fix", "by": "free", "before": before, "after": new})
            self._save_fixes(book_id, chapter_id, fixes)
            return True

    def undo_fix(self, book_id: str, chapter_id: str, fix_id: str) -> str:
        """Removes one applied fix (later fixes stay); returns the new text. ``KeyError`` if unknown."""
        with self._state_lock:
            fixes = self._load_fixes(book_id, chapter_id)
            remaining = [f for f in fixes["applied"] if f["id"] != fix_id]
            if len(remaining) == len(fixes["applied"]):
                raise KeyError(fix_id)
            base = self._extracted_text(book_id, chapter_id) or ""
            text, fixes["applied"] = self._replay(base, remaining)
            self._save_fixes(book_id, chapter_id, fixes)
            return text

    def prepared_fixes(self, book_id: str, chapter_id: str) -> Dict[str, List[str]]:
        """AI fixes made ahead of time: issue id -> new blocks (not applied yet)."""
        return self._load_fixes(book_id, chapter_id)["prepared"]

    def save_prepared(self, book_id: str, chapter_id: str, prepared: Dict[str, List[str]]) -> None:
        with self._state_lock:
            fixes = self._load_fixes(book_id, chapter_id)
            fixes["prepared"].update(prepared)
            self._save_fixes(book_id, chapter_id, fixes)

    def chapter_quality(self, book_id: str, chapter_id: str, expected_words: int, kind: str) -> Dict[str, Any]:
        """Open issues, applied fixes and the missing-text flag of a chapter's current text."""
        text = self.get_cached_markdown(book_id, chapter_id)
        if text is None:
            return {"issues": [], "fixes": [], "too_short": False}
        fixes = self._load_fixes(book_id, chapter_id)
        _, live = self._replay(self._extracted_text(book_id, chapter_id) or "", fixes["applied"])
        issues = find_issues(text)
        for issue in issues:
            issue["prepared"] = issue["id"] in fixes["prepared"]
        return {
            "issues": issues,
            "fixes": [
                {"id": f["id"], "code": f["code"], "by": f["by"], "anchor": " ".join(" ".join(f["after"]).split()[:8])}
                for f in live
            ],
            "too_short": is_too_short(text, expected_words, kind),
        }

    # ------------------------------------------------------------------
    # Conversion
    # ------------------------------------------------------------------
    def _get_converter(self, ocr: bool = False, full_page: bool = False):
        """Thread-safe lazy Docling converter.

        The default skips OCR, which is 5-10x faster and right for computer-made
        PDFs. ``ocr=True`` returns a second converter that also reads text from
        pictures; it is used only for page ranges that contain scanned pages.
        ``full_page=True`` (with OCR) reads every page as a picture, ignoring the
        text stored in the PDF: for "Extract again" when that text is broken.
        """
        attr = "_full_ocr_converter" if full_page else "_ocr_converter" if ocr else "_converter"
        if getattr(self, attr, None) is None:
            with self._lock:
                if getattr(self, attr, None) is None:
                    logger.info(f"Initializing Docling DocumentConverter (do_ocr={ocr})...")
                    from docling.datamodel.base_models import InputFormat
                    from docling.datamodel.pipeline_options import PdfPipelineOptions
                    from docling.document_converter import DocumentConverter, PdfFormatOption

                    # TableFormer table reconstruction stays on either way.
                    pipeline_options = PdfPipelineOptions(do_ocr=ocr or full_page, do_table_structure=True,
                                                          artifacts_path=docling_models_dir())
                    if full_page:
                        pipeline_options.ocr_options.force_full_page_ocr = True
                    reader = pdf_reader_backend()
                    pdf_option = (PdfFormatOption(pipeline_options=pipeline_options, backend=reader) if reader
                                  else PdfFormatOption(pipeline_options=pipeline_options))
                    format_options = {InputFormat.PDF: pdf_option}
                    setattr(self, attr, DocumentConverter(format_options=format_options))
                    logger.info(f"Docling DocumentConverter ready (do_ocr={ocr}).")
        return getattr(self, attr)

    def _docling_markdown(self, pdf_path: str, p_from: int, p_to: int, force_ocr: bool = False,
                          book_id: Optional[str] = None) -> Tuple[str, str]:
        """Runs the Docling layout conversion. Caller holds ``self._lock``.

        Returns ``(raw, cleaned)``: the exporter's own output, and the same text
        after ``post_process_docling_markdown``. The raw text still holds the
        broken characters that clean-up deletes, so they can be counted.
        """
        try:
            if force_ocr:
                logger.info(f"Running Docling with full-page OCR on {pdf_path} (pages {p_from}..{p_to})...")
                doc = self._get_converter(full_page=True).convert(pdf_path, page_range=(p_from, p_to)).document
            else:
                scanned = pages_needing_ocr(pdf_path, p_from, p_to)
                if scanned:
                    logger.info(f"Pages {scanned} of {pdf_path} are scanned: reading them with OCR.")
                logger.info(f"Running Docling native conversion on {pdf_path} (pages {p_from}..{p_to})...")
                doc = self._get_converter(ocr=bool(scanned)).convert(pdf_path, page_range=(p_from, p_to)).document
                # Pages with scrambled stored text: keep the good pieces (text, columns,
                # fonts) and read only the scrambled ones again from the page picture.
                broken = pages_with_broken_text(pdf_path, p_from, p_to)
                if broken:
                    logger.info(f"Pages {broken} of {pdf_path} have scrambled text: reading those pieces with OCR.")
                    reader = PieceReader(pdf_path)
                    try:
                        patch_scrambled(doc, reader)
                    finally:
                        reader.close()
        except (ImportError, OSError) as e:
            # Native extension blocked or missing (e.g. "DLL load failed"): stop retrying.
            self._docling_unavailable = str(e) or e.__class__.__name__
            raise
        try:
            contents_blocks = rebuild_contents(doc)
        except Exception as e:  # never lose the Docling text over the contents grid
            logger.warning(f"Could not rebuild the contents layout, keeping Docling's: {e}")
            contents_blocks = {}
        # Docling numbers pages as in the PDF; map them back if it ever starts at 1.
        offset = p_from - min(doc.pages) if doc.pages else 0
        formula = formula_writer(book_id, pdf_path, offset, self.cache_dir, doc=doc) if book_id else None
        split_titles(doc, pdf_path, page_offset=offset)  # a page-foot title Docling joined to the next page's text
        md = structured_markdown(doc, label_fixes(doc, pdf_path, page_offset=offset), _pdf_text_in(pdf_path, offset),
                                 formula=formula, code_in=_pdf_code_in(pdf_path, offset),
                                 lines_in=_pdf_lines_in(pdf_path, offset))
        self._last_regions = list(getattr(formula, "regions", []) or [])
        # Running headers and footers Docling recognised: the completeness guard never counts them as lost.
        from docling_core.types.doc import ContentLayer, DocItemLabel

        self._last_furniture = [getattr(item, "text", "") or "" for item, _ in doc.iterate_items(
            included_content_layers=set(ContentLayer)) if getattr(item, "label", None) in (
            DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER)]
        for marker, block in contents_blocks.items():
            md = md.replace(marker, block)
        return md, post_process_docling_markdown(md)

    def _plain_text(self, pdf_path: str, p_from: int, p_to: int) -> str:
        pages = pdfium_page_texts(pdf_path, p_from, p_to)
        return post_process_docling_markdown("\n\n".join(reflow_plain_text(t) for _, t in pages if t.strip()))

    def purge_book(self, book_id: str) -> int:
        """Deletes every cache file of a book (texts and sidecars), e.g. after its chapter list changed."""
        removed = 0
        prefix = f"{book_id}_"
        try:
            names = os.listdir(self.cache_dir)
        except OSError:
            return 0
        for name in names:
            if name.startswith(prefix):
                try:
                    os.remove(os.path.join(self.cache_dir, name))
                    removed += 1
                except OSError:
                    pass
        return removed

    def forget_book(self, book_id: str) -> None:
        """Stops background extraction for a deleted book and deletes its cached texts."""
        with self._state_lock:
            self._forgotten.add(book_id)
            self._focus.pop(book_id, None)
        self.purge_book(book_id)

    def _is_forgotten(self, book_id: str) -> bool:
        with self._state_lock:
            return book_id in self._forgotten

    def enhance_chapter(
        self,
        book_id: str,
        chapter_id: str,
        pdf_path: str,
        start_page: int,
        end_page: int,
        title: str = "",
        start_marker: Optional[str] = None,
        end_marker: Optional[str] = None,
        kind: str = "chapter",
    ) -> Dict[str, Any]:
        """
        Extracts high-fidelity AI layout markdown on demand for a single chapter's page range.
        Caches the result to disk for instant subsequent retrieval. Falls back to the
        plain page text when Docling is unavailable or fails.

        A front-matter section (``kind == "front"``) that contains a contents page
        keeps only the contents.
        """
        # 1. Return cached Docling markdown if present
        cached = self._read(self._cache_path(book_id, chapter_id))
        if cached:
            return self._result(chapter_id, cached, True, "Docling AI (Cached)")

        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"Source PDF file not found: {pdf_path}")

        p_from = max(1, start_page)
        p_to = max(p_from, end_page)
        key = (book_id, chapter_id)
        with self._state_lock:
            self._active_extractions.add(key)

        try:
            # 2. Docling conversion, unless we already know the engine cannot load
            if not self._docling_unavailable:
                try:
                    with self._lock:
                        # A concurrent request or the prefetch worker may have finished it meanwhile.
                        cached = self._read(self._cache_path(book_id, chapter_id))
                        if cached:
                            return self._result(chapter_id, cached, True, "Docling AI (Cached)")
                        self._last_regions, self._last_furniture = [], []
                        _raw, docling_md = self._docling_markdown(pdf_path, p_from, p_to, book_id=book_id)
                        regions = list(self._last_regions)
                        furniture = list(self._last_furniture)
                        contents = contents_only(docling_md) if kind == "front" else None
                        if contents:
                            docling_md = contents
                        markdown_text = finish_chapter_text(docling_md, title, start_marker, end_marker)
                        markdown_text = self._guard(book_id, chapter_id, pdf_path, p_from, p_to, markdown_text,
                                                    start_marker, end_marker, regions, bool(contents), furniture)
                    if markdown_text.strip():
                        self._write(self._cache_path(book_id, chapter_id), markdown_text)
                        return self._result(chapter_id, markdown_text, False, "Docling Layout Engine")
                    logger.warning(f"Docling returned no text for chapter {chapter_id}; using plain text")
                except Exception as docling_err:
                    logger.warning(
                        f"Docling layout extraction failed for chapter {chapter_id}, "
                        f"falling back to plain page text: {docling_err}"
                    )

            # 3. Plain-text fallback, cached separately so a later Docling run can supersede it
            plain_cached = self._read(self._plain_cache_path(book_id, chapter_id))
            if plain_cached:
                return self._result(chapter_id, plain_cached, True, PLAIN_TEXT_ENGINE)
            try:
                text = finish_chapter_text(self._plain_text(pdf_path, p_from, p_to), title, start_marker, end_marker)
            except Exception as plain_err:
                logger.error(f"Plain-text extraction failed for chapter {chapter_id}: {plain_err}")
                raise RuntimeError(f"Failed to extract chapter text: {plain_err}") from plain_err
            if text.strip():
                self._write(self._plain_cache_path(book_id, chapter_id), text)
            return self._result(chapter_id, text, False, PLAIN_TEXT_ENGINE)
        finally:
            with self._state_lock:
                self._active_extractions.discard(key)

    def _guard_paths(self, book_id: str, chapter_id: str) -> Tuple[str, str]:
        base = re.sub(r"\.md$", "", self._cache_path(book_id, chapter_id))
        return f"{base}.complete.json", f"{base}.regions.json"

    def _guard(self, book_id: str, chapter_id: str, pdf_path: str, p_from: int, p_to: int, text: str,
               start_marker: Optional[str], end_marker: Optional[str], regions: List[Any], contents: bool,
               furniture: Optional[List[str]] = None) -> str:
        """The completeness guard (``completeness``): the chapter compared with the PDF's own words, lost
        text put back. Writes its record beside the cache. Never loses text: on any error the text is kept."""
        from app.services import completeness, page_words

        record_path, regions_path = self._guard_paths(book_id, chapter_id)
        record: Dict[str, Any]
        try:
            if contents:
                record = {"version": completeness.VERSION, "notes": ["contents page only"]}
            else:
                pages = page_words.page_lines(pdf_path, p_from, p_to, regions)
                # Pages without usable stored text (scans, scrambled font maps) are compared with Tesseract.
                ocr = sorted(set(pages_needing_ocr(pdf_path, p_from, p_to)) | set(pages_with_broken_text(pdf_path, p_from, p_to)))
                ocr_notes: List[str] = []
                if ocr:
                    read, ocr_notes = page_words.ocr_page_lines(
                        pdf_path, ocr, regions, cache=lambda p: os.path.join(self.cache_dir, f"{book_id}_p{p}.tess.json"))
                    replaced = dict(read)
                    pages = [(p, replaced[p]) if p in replaced else (p, lines) for p, lines in pages
                             if p in replaced or p not in ocr]
                running = set(page_words.book_running_lines(pdf_path))
                if len(pages) >= 2:
                    running |= completeness.running_lines(pages, min_count=2)  # this chapter's own headers
                running |= {completeness.header_key(t) for t in furniture or [] if t.strip()}
                before, own, after, notes = completeness.source_words(
                    pages, running, start_marker or "", end_marker or "", ocr_pages=frozenset(ocr))
                text, record = completeness.guard(text, before, own, after, ocr_notes + notes)
                text, added, picture_notes = self._guard_pictures(book_id, pdf_path, p_from, p_to, text, regions,
                                                                  set(ocr), start_marker, end_marker)
                record["pictures_added"] = added
                record["ocr_pages"] = len(ocr)
                record["notes"] = record.get("notes", []) + picture_notes
                if record.get("gaps_repaired"):
                    logger.info(f"Completeness guard put back {record['gaps_repaired']} lost passage(s) in "
                                f"{chapter_id} (coverage {record['coverage_before']} -> {record['coverage']}).")
        except Exception as e:
            logger.warning(f"Completeness guard failed for {chapter_id}; keeping the extracted text: {e}")
            record = {"version": completeness.VERSION, "error": str(e)}
        try:
            self._write(record_path, json.dumps(record, ensure_ascii=False))
            self._write(regions_path, json.dumps([[r[0], list(r[1])] + list(r[2:]) for r in regions]))
        except Exception as e:
            logger.warning(f"Could not write the completeness record of {chapter_id}: {e}")
        return text

    def _guard_pictures(self, book_id: str, pdf_path: str, p_from: int, p_to: int, text: str, regions: List[Any],
                        ocr_pages: set, start_marker: Optional[str], end_marker: Optional[str]) -> Tuple[str, int, List[str]]:
        """Pictures of the chapter's pages the text does not show: ones cut but lost with their text (their
        marker comes back), and images or drawn charts Docling never found (cut from the page now). Each goes
        after the line printed just above it. Scanned pages are left alone: the whole page is a picture there."""
        from app.services import completeness, page_words
        from app.services.formula_images import _cut, figure_marker, save_picture

        added, notes = 0, []

        def place(page: int, box: Any, marker: str) -> None:
            nonlocal text, added
            earlier = page_words.lines_above(pdf_path, page - 1) if page > p_from else []
            placed, why = completeness.place_picture(
                text, page_words.lines_above(pdf_path, page, box), earlier, marker, start_marker or "",
                end_marker or "", first_page=page == p_from, last_page=page == p_to)
            if placed is None:
                notes.append(f"picture on page {page} not placed: {why}")
            else:
                text, added = placed, added + 1

        for region in regions:
            if len(region) > 2 and region[2] not in text:
                place(region[0], region[1], region[2])
        for page in range(p_from, p_to + 1):
            if page in ocr_pages:
                continue
            for box in page_words.unshown_pictures(pdf_path, page, regions):
                if completeness.text_already_shown(page_words.text_in_box(pdf_path, page, box), text):
                    continue  # a shaded box around text the chapter shows (a definition, a note): not a picture
                cut = _cut(pdf_path, page, box, [])
                if cut is None:
                    continue
                marker = figure_marker(save_picture(self.cache_dir, book_id, cut[0], "picture"), "picture")
                if marker not in text:
                    place(page, box, marker)
        return text, added, notes

    def extract_again(
        self,
        book_id: str,
        chapter_id: str,
        pdf_path: str,
        start_page: int,
        end_page: int,
        title: str = "",
        start_marker: Optional[str] = None,
        end_marker: Optional[str] = None,
        kind: str = "chapter",
        expected_words: int = 0,
    ) -> Dict[str, Any]:
        """Tries other extraction methods for a chapter with missing text.

        First the plain text stored in the PDF (fast); then, if that is still
        too short, OCR of every page (slow: also reads pages whose stored text
        is broken). The version with the most words replaces the cached text,
        and the chapter's old fixes are dropped. When nothing finds more words,
        the text is kept as it is.
        """
        current = self.get_cached_markdown(book_id, chapter_id) or ""
        best_text, best_engine = current, None
        p_from = max(1, start_page)
        p_to = max(p_from, end_page)

        def _plain() -> str:
            return self._plain_text(pdf_path, p_from, p_to)

        def _ocr() -> str:
            with self._lock:
                text = self._docling_markdown(pdf_path, p_from, p_to, force_ocr=True, book_id=book_id)[1]
            return (contents_only(text) or text) if kind == "front" else text

        for engine, run in (("plain", _plain), ("ocr", _ocr)):
            if best_engine is not None and not is_too_short(best_text, expected_words, kind):
                break  # enough text now: skip the slower method
            try:
                text = finish_chapter_text(run(), title, start_marker or "", end_marker or "")
            except Exception as e:
                logger.warning(f"Extract again ({engine}) failed for {book_id}/{chapter_id}: {e}")
                continue
            if len(text.split()) > len(best_text.split()):
                best_text, best_engine = text, engine

        if best_engine is None:
            return {"enhanced_layout_text": current, "engine": None, "improved": False}
        self._write(self._cache_path(book_id, chapter_id), best_text)
        for stale in (self._plain_cache_path(book_id, chapter_id), self._fixes_path(book_id, chapter_id)):
            try:
                os.remove(stale)
            except OSError:
                pass
        logger.info(f"Extract again for {book_id}/{chapter_id}: {len(best_text.split())} words via {best_engine}.")
        return {"enhanced_layout_text": best_text, "engine": best_engine, "improved": True}

    @staticmethod
    def _result(chapter_id: str, text: str, cached: bool, engine: str) -> Dict[str, Any]:
        return {
            "chapter_id": chapter_id,
            "enhanced_layout_text": text,
            "cached": cached,
            "engine": engine,
        }

    def prefetch_remaining_chapters(
        self,
        book_id: str,
        chapters: list,
        pdf_path: str,
        focus_chapter_id: Optional[str] = None,
    ):
        """
        Background worker that extracts the chapters the reader has not opened yet.

        It always works on the chapter right after the one being read
        (``focus_chapter_id``), then the ones after that, then earlier ones;
        front and back matter come last. At most one worker runs per book, and a
        newly opened chapter moves the focus of a worker that is already running.
        """
        if focus_chapter_id:
            with self._state_lock:
                self._focus[book_id] = focus_chapter_id
        self._start_prefetch(book_id, chapters, pdf_path)

    @staticmethod
    def _chapter_field(ch: Any, name: str, default: Any = None) -> Any:
        return ch.get(name, default) if isinstance(ch, dict) else getattr(ch, name, default)

    def _next_to_prefetch(self, book_id: str, chapters: list, failed: set) -> Any:
        """The uncached chapter to extract next, or ``None`` when all are done."""
        with self._state_lock:
            focus_id = self._focus.get(book_id)
        ids = [self._chapter_field(ch, "id") for ch in chapters]
        focus_idx = ids.index(focus_id) if focus_id in ids else -1

        def order(item):
            idx, ch = item
            is_extra = self._chapter_field(ch, "kind", "chapter") != "chapter"
            behind = idx <= focus_idx
            return (is_extra, behind, idx)

        for _, ch in sorted(enumerate(chapters), key=order):
            ch_id = self._chapter_field(ch, "id")
            if ch_id and ch_id not in failed and self.get_chapter_status(book_id, ch_id) != "ready":
                return ch
        return None

    def _start_prefetch(self, book_id: str, chapters: list, pdf_path: str) -> None:
        with self._state_lock:
            self._forgotten.discard(book_id)  # the book was uploaded again
            if book_id in self._prefetching:
                return
            self._prefetching.add(book_id)

        def _worker():
            failed: set = set()
            try:
                # 3-second grace period: gives the reader's own click the CPU first
                time.sleep(3)
                logger.info(f"[Docling Prefetch] Background worker started for book {book_id} ({len(chapters)} chapters)")
                while not self._is_forgotten(book_id):
                    ch = self._next_to_prefetch(book_id, chapters, failed)
                    if ch is None:
                        break
                    ch_id = self._chapter_field(ch, "id")
                    start_p = self._chapter_field(ch, "start_page", 1)
                    end_p = self._chapter_field(ch, "end_page", start_p)
                    ch_title = self._chapter_field(ch, "title", ch_id)
                    try:
                        logger.info(f"[Docling Prefetch] Extracting '{ch_title}' (pages {start_p}..{end_p})...")
                        self.enhance_chapter(
                            book_id=book_id,
                            chapter_id=ch_id,
                            pdf_path=pdf_path,
                            start_page=start_p,
                            end_page=end_p,
                            title=ch_title or "",
                            start_marker=self._chapter_field(ch, "start_marker"),
                            end_marker=self._chapter_field(ch, "end_marker"),
                            kind=self._chapter_field(ch, "kind") or "chapter",
                        )
                        if self.get_chapter_status(book_id, ch_id) != "ready":
                            failed.add(ch_id)  # nothing extractable; do not loop on it
                        # Brief pause between background tasks to prevent CPU starvation
                        time.sleep(0.5)
                    except Exception as err:
                        failed.add(ch_id)
                        logger.warning(f"[Docling Prefetch] Error pre-extracting chapter '{ch_id}': {err}")

                logger.info(f"[Docling Prefetch] Background worker completed for book {book_id}")
            finally:
                with self._state_lock:
                    self._prefetching.discard(book_id)
                if self._is_forgotten(book_id):
                    # The book was deleted mid-extraction: drop what was written since.
                    self.purge_book(book_id)

        t = threading.Thread(target=_worker, daemon=True, name=f"DoclingPrefetch_{book_id}")
        t.start()
