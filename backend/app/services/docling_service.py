import logging
import os
import re
import sys
import threading
import time
import types
from typing import Any, Dict, List, Optional, Tuple

from app.services.contents_layout import contents_only, rebuild_contents
from app.services.docling_export import structured_markdown
from app.services.text_layer import pages_needing_ocr
from app.services.chapter_detector import apply_chapter_heading, clean_text, trim_to_markers

logger = logging.getLogger(__name__)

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
EXPORT_VERSION = 2


def pdfium_page_texts(pdf_path: str, first_page: int = 1, last_page: Optional[int] = None) -> List[Tuple[int, str]]:
    """Raw text of pages ``first_page..last_page`` (1-based, inclusive) using pypdfium2.

    This is the fallback reader for machines where the docling-parse native
    extension cannot load (for example when Windows Application Control blocks it).
    """
    import pypdfium2 as pdfium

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

    # 3. Clean stray control characters and replacement glyphs
    md = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]", "", md)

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

    def get_cached_markdown(self, book_id: str, chapter_id: str) -> Optional[str]:
        """Cached text for this chapter: Docling layout first, then the plain-text fallback."""
        return self._read(self._cache_path(book_id, chapter_id)) or self._read(
            self._plain_cache_path(book_id, chapter_id)
        )

    # ------------------------------------------------------------------
    # Conversion
    # ------------------------------------------------------------------
    def _get_converter(self, ocr: bool = False):
        """Thread-safe lazy Docling converter.

        The default skips OCR, which is 5-10x faster and right for computer-made
        PDFs. ``ocr=True`` returns a second converter that also reads text from
        pictures; it is used only for page ranges that contain scanned pages.
        """
        attr = "_ocr_converter" if ocr else "_converter"
        if getattr(self, attr, None) is None:
            with self._lock:
                if getattr(self, attr, None) is None:
                    logger.info(f"Initializing Docling DocumentConverter (do_ocr={ocr})...")
                    from docling.datamodel.base_models import InputFormat
                    from docling.datamodel.pipeline_options import PdfPipelineOptions
                    from docling.document_converter import DocumentConverter, PdfFormatOption

                    # TableFormer table reconstruction stays on either way.
                    pipeline_options = PdfPipelineOptions(do_ocr=ocr, do_table_structure=True)
                    format_options = {
                        InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
                    }
                    setattr(self, attr, DocumentConverter(format_options=format_options))
                    logger.info(f"Docling DocumentConverter ready (do_ocr={ocr}).")
        return getattr(self, attr)

    def _docling_markdown(self, pdf_path: str, p_from: int, p_to: int) -> Tuple[str, str]:
        """Runs the Docling layout conversion. Caller holds ``self._lock``.

        Returns ``(raw, cleaned)``: the exporter's own output, and the same text
        after ``post_process_docling_markdown``. The raw text still holds the
        broken characters that clean-up deletes, so they can be counted.
        """
        try:
            scanned = pages_needing_ocr(pdf_path, p_from, p_to)
            converter = self._get_converter(ocr=bool(scanned))
            if scanned:
                logger.info(f"Pages {scanned} of {pdf_path} are scanned: reading them with OCR.")
            logger.info(f"Running Docling native conversion on {pdf_path} (pages {p_from}..{p_to})...")
            conv_result = converter.convert(pdf_path, page_range=(p_from, p_to))
        except (ImportError, OSError) as e:
            # Native extension blocked or missing (e.g. "DLL load failed"): stop retrying.
            self._docling_unavailable = str(e) or e.__class__.__name__
            raise
        doc = conv_result.document
        try:
            contents_blocks = rebuild_contents(doc)
        except Exception as e:  # never lose the Docling text over the contents grid
            logger.warning(f"Could not rebuild the contents layout, keeping Docling's: {e}")
            contents_blocks = {}
        md = structured_markdown(doc)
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
                        _raw, docling_md = self._docling_markdown(pdf_path, p_from, p_to)
                        if kind == "front":
                            docling_md = contents_only(docling_md) or docling_md
                        markdown_text = finish_chapter_text(docling_md, title, start_marker, end_marker)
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
