import hashlib
import logging
import os
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Iterator, List, Optional, Tuple

from app.models import BookMetadata, Chapter
from app.services import chapter_detector
from app.services.chapter_detector import KIND_CHAPTER, PageLines
from app.services.docling_service import pdfium_page_texts
from app.services.scanned_layout import ocr_section_lines
from app.services.structure_agent import DocumentStructureAgent
from app.services.text_layer import pages_needing_ocr

logger = logging.getLogger(__name__)

# (page number, normalised page text, heading sample) for one page
PageText = Tuple[int, str, str]

# Bumped whenever chapter detection changes in a way that makes stored chapter
# lists (and the text cached for them) out of date.
# 3: scanned books without bookmarks are detected from OCR'd page tops.
STRUCTURE_VERSION = 3

WORDS_PER_MINUTE = 150.0


def _normalise_page_text(raw: str) -> str:
    norm = (
        raw.replace("\xa0", " ").replace("\xad", "-").replace("\u2011", "-").replace("\u2012", "-")
        .replace("\u2013", "-").replace("\u2014", "-").replace("\u200b", "")
    )
    norm = re.sub(r"-{2,}", "-", norm)
    return re.sub(r"\s+", " ", norm).strip()


class _DoclingPageSource:
    """Page access through docling-parse's native threaded backend (slow to open; the fallback)."""

    name = "docling-parse"

    def __init__(self, path: Path):
        # Imported lazily: on some Windows machines Application Control blocks the
        # docling-parse native DLL, and that must not break importing this module.
        from docling.backend.docling_parse_backend import ThreadedDoclingParseDocumentBackend
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.document import InputDocument

        in_doc = InputDocument(path_or_stream=path, format=InputFormat.PDF, backend=ThreadedDoclingParseDocumentBackend)
        self._backend = ThreadedDoclingParseDocumentBackend(in_doc=in_doc, path_or_stream=path)

    def page_count(self) -> int:
        return self._backend.page_count()

    def outline(self) -> list:
        return list(self._backend.get_document_outline())

    def iter_pages(self, max_pages: Optional[int] = None) -> Iterator[PageText]:
        for idx, pg in enumerate(self._backend.iter_pages()):
            if max_pages is not None and idx >= max_pages:
                break
            cells = pg.get_text_cells()
            if not cells:
                continue
            clean = _normalise_page_text(" ".join(c.text for c in cells))
            heading = " ".join(c.text for c in cells[:35]).strip()
            yield idx + 1, clean, heading

    def close(self) -> None:
        self._backend.unload()


class _PdfiumPageSource:
    """Page access through pypdfium2: instant to open, pages always in order."""

    name = "pypdfium2"

    def __init__(self, path: Path):
        import pypdfium2 as pdfium

        from app.services.finding.page_pictures import _pdfium_lock

        self._lock = _pdfium_lock  # pdfium is not thread-safe
        self._path = str(path)
        with self._lock:
            self._pdf = pdfium.PdfDocument(self._path)

    def page_count(self) -> int:
        with self._lock:
            return len(self._pdf)

    def outline(self) -> list:
        with self._lock:
            return self._outline()

    def _outline(self) -> list:
        items = []
        for bm in self._pdf.get_toc():
            dest = bm.get_dest()
            index = dest.get_index() if dest is not None else None
            items.append(SimpleNamespace(
                title=bm.get_title(),
                level=bm.level,
                page_no=(index + 1) if index is not None else 0,
            ))
        return items

    def iter_pages(self, max_pages: Optional[int] = None) -> Iterator[PageText]:
        last = None if max_pages is None else max_pages
        for p_num, raw in pdfium_page_texts(self._path, 1, last):
            clean = _normalise_page_text(raw)
            if not clean:
                continue
            heading = " ".join(raw.split()[:35])
            yield p_num, clean, heading

    def close(self) -> None:
        with self._lock:
            self._pdf.close()


class PDFService:
    """
    Finds a book's chapters on upload and hands exact page ranges to Docling
    for on-demand layout extraction. Chapter detection tries, in order:

    1. the PDF's own bookmarks,
    2. headings found in the page text (``chapter_detector``, no AI),
    3. the AI structure agent, when an AI engine is connected,
    4. fixed-size page blocks as a last resort.

    pypdfium2 reads the bookmarks and page text (fast); docling-parse is the
    fallback when pypdfium2 is unavailable or fails on a file.
    """

    def __init__(self, storage_dir: str = "storage"):
        self.storage_dir = storage_dir
        os.makedirs(self.storage_dir, exist_ok=True)

    # ------------------------------------------------------------------
    # Page sources
    # ------------------------------------------------------------------
    def _open_docling_source(self, path: Path) -> _DoclingPageSource:
        return _DoclingPageSource(path)

    def _open_pdfium_source(self, path: Path) -> _PdfiumPageSource:
        return _PdfiumPageSource(path)

    def _open_source(self, path: Path):
        """pypdfium2 first: it opens a book instantly, while docling-parse needs
        around 20 seconds just to open and close a 170-page file."""
        try:
            return self._open_pdfium_source(path)
        except Exception as e:
            logger.warning(f"pypdfium2 unavailable for {path.name}, using docling-parse fallback: {e}")
            return self._open_docling_source(path)

    def get_cover_text(self, file_path: str, max_pages: int = 4) -> str:
        """Fast extraction of front-matter text for the cover & metadata detective."""
        p = Path(file_path)
        for opener in (self._open_pdfium_source, self._open_docling_source):
            try:
                source = opener(p)
            except Exception as e:
                logger.warning(f"Cover text: could not open {p.name} with {opener.__name__}: {e}")
                continue
            try:
                return "\n\n".join(text for _, text, _ in source.iter_pages(max_pages=max_pages))
            except Exception as e:
                logger.warning(f"Cover text extraction via {source.name} failed: {e}")
            finally:
                source.close()
        return ""

    # ------------------------------------------------------------------
    # Book extraction
    # ------------------------------------------------------------------
    def _read_outline(self, source) -> Tuple[int, List[Dict[str, Any]]]:
        """Page count and the sections listed in the PDF's bookmarks (may be empty)."""
        total_pages = max(1, source.page_count())
        raw_sections: List[Dict[str, Any]] = []
        try:
            outline = source.outline()
            if outline:
                raw_sections = self._parse_docling_outline(outline, total_pages)
        except Exception as outline_err:
            logger.debug(f"Could not read outline metadata: {outline_err}")
        return total_pages, raw_sections

    def _read_page_lines(self, path: Path) -> List[PageLines]:
        """Every page as a list of text lines, in page order.

        pypdfium2 is used for this even when docling-parse is available: it is
        about ten times faster and always returns pages in order.
        """
        try:
            return [(p_num, text.split("\n")) for p_num, text in pdfium_page_texts(str(path))]
        except Exception as e:
            logger.warning(f"pypdfium2 could not read page text of {path.name}: {e}")
        pages: List[PageLines] = []
        try:
            source = self._open_docling_source(path)
            try:
                pages = [(p_num, [clean]) for p_num, clean, _ in source.iter_pages()]
            finally:
                source.close()
        except Exception as e:
            logger.warning(f"docling-parse could not read page text of {path.name}: {e}")
        return sorted(pages, key=lambda item: item[0])

    def extract_book(
        self,
        file_path: str,
        original_filename: str,
        book_id: Optional[str] = None,
        llm: Optional[Any] = None,
    ) -> Tuple[BookMetadata, List[Chapter]]:
        """
        Parses a PDF into book metadata and a chapter list with exact page ranges.

        ``book_id`` defaults to the first 16 hex chars of the file's SHA-256. ``llm`` is the
        uploader's own AI gateway for the AI structure step; ``None`` = rules only.
        """
        p = Path(file_path)
        if not p.exists():
            raise FileNotFoundError(f"Source PDF not found: {file_path}")

        if not book_id:
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(block)
            book_id = h.hexdigest()[:16]

        source = self._open_source(p)
        try:
            total_pages, outline_sections = self._read_outline(source)
        except Exception as e:
            if isinstance(source, _DoclingPageSource):
                raise
            logger.warning(f"pypdfium2 failed while reading {p.name}, retrying with docling-parse: {e}")
            source.close()
            source = self._open_docling_source(p)
            total_pages, outline_sections = self._read_outline(source)
        finally:
            source.close()

        pages = self._read_page_lines(p)
        detect_pages = pages
        if len(outline_sections) < 2:
            detect_pages = self._with_scanned_headings(p, pages)
        sections, method = self._detect_sections(detect_pages, total_pages, outline_sections, original_filename, llm)
        logger.info(f"Chapter detection for {p.name}: {len(sections)} sections via {method}.")

        clean_name = os.path.splitext(original_filename)[0]
        title = clean_name.replace("-", " ").replace("_", " ").title()

        chapters = self._build_chapters(book_id, sections, pages, total_pages)
        narrated = [ch for ch in chapters if ch.kind == KIND_CHAPTER]
        numbered = [ch for ch in narrated if ch.chapter_number is not None]

        book_meta = BookMetadata(
            book_id=book_id,
            filename=original_filename,
            title=title.strip(),
            author="Unknown",
            total_pages=total_pages,
            total_chapters=len(numbered) or len(narrated) or len(chapters),
            structure_method=method,
        )
        return book_meta, chapters

    @staticmethod
    def _with_scanned_headings(path: Path, pages: List[PageLines]) -> List[PageLines]:
        """``pages`` with OCR'd lines for scanned pages, for chapter detection only.

        A scanned page has no text layer, so headings can't be found in it.
        ``ocr_section_lines`` reads just the likely section openings. Chapters
        are still built from ``pages``: the OCR'd lines are partial (page tops)
        and would make word counts and previews wrong.
        """
        scanned = pages_needing_ocr(str(path))
        if not scanned:
            return pages
        logger.info(f"{path.name}: {len(scanned)} scanned pages and no bookmarks; reading their headings with OCR.")
        ocr_lines = ocr_section_lines(str(path), scanned)
        if not ocr_lines:
            return pages
        by_page = dict(pages)
        for page_no, lines in ocr_lines.items():
            if lines:
                by_page[page_no] = lines
        return sorted(by_page.items())

    def _detect_sections(
        self,
        pages: List[PageLines],
        total_pages: int,
        outline_sections: List[Dict[str, Any]],
        filename: str,
        llm: Optional[Any] = None,
    ) -> Tuple[List[Dict[str, Any]], str]:
        """Runs the detection tiers in order and returns (sections, method name)."""
        # Tier 1: bookmarks stored in the PDF
        if len(outline_sections) >= 2:
            refined = chapter_detector.refine_sections(outline_sections, pages, total_pages)
            if len(refined) >= 2:
                return refined, "bookmarks"

        # Tier 2: headings in the page text (no AI)
        try:
            detected = chapter_detector.detect_sections(pages, total_pages)
        except Exception as e:  # a detector bug must never block an upload
            logger.exception(f"Heading detection failed: {e}")
            detected = []
        if detected:
            return detected, "headings"

        # Tier 3: AI structure agent
        agent = DocumentStructureAgent(llm)
        if agent.is_available():
            try:
                agent_sections = agent.inspect_and_extract_chapters(
                    front_pages=self._front_pages(pages),
                    page_samples=self._page_samples(pages),
                    total_pages=total_pages,
                    filename=filename,
                )
                if agent_sections:
                    refined = chapter_detector.refine_sections(agent_sections, pages, total_pages)
                    if len(refined) >= 2:
                        return refined, "ai"
            except Exception as agent_err:
                logger.warning(f"Document Structure Agent processing error: {agent_err}")

        # Tier 4: fixed-size page blocks
        chunks = self._fallback_page_chunks(total_pages, chunk_size=15)
        for chunk in chunks:
            chunk.update({"kind": KIND_CHAPTER, "chapter_number": None, "start_marker": "", "end_marker": ""})
        return chunks, "page-blocks"

    @staticmethod
    def _front_pages(pages: List[PageLines], limit: int = 15) -> List[Dict[str, Any]]:
        out = []
        for p_num, lines in pages[:limit]:
            text = _normalise_page_text(" ".join(lines))
            if text:
                out.append({"page": p_num, "text": text})
        return out

    @staticmethod
    def _page_samples(pages: List[PageLines]) -> List[Dict[str, Any]]:
        """The first few lines of every page: what a reader sees at the top of the page."""
        out = []
        for p_num, lines in chapter_detector.prepare_pages(pages):
            sample = " / ".join(lines[:3])
            if sample:
                out.append({"page": p_num, "sample": sample})
        return out

    def opening_title_for(self, file_path: str, start_page: int, end_page: int) -> str:
        """"Contents" or "Title page" for a stored book's opening block (pages ``start_page``..``end_page``)."""
        pages = [pg for pg in self._read_page_lines(Path(file_path)) if start_page <= pg[0] <= end_page]
        return chapter_detector.opening_title(pages)

    def _build_chapters(
        self,
        book_id: str,
        sections: List[Dict[str, Any]],
        pages: List[PageLines],
        total_pages: int,
    ) -> List[Chapter]:
        page_text = {
            p_num: chapter_detector.clean_text(" ".join(ln.strip() for ln in lines if ln.strip()))
            for p_num, lines in chapter_detector.prepare_pages(pages)
        }
        chapters: List[Chapter] = []
        for idx, sec in enumerate(sections):
            start_p = max(1, min(int(sec["start_page"]), total_pages))
            end_p = max(start_p, min(int(sec["end_page"]), total_pages))
            title = chapter_detector.clean_line(str(sec["title"])) or f"Section {idx + 1}"
            if sec.get("kind") == chapter_detector.KIND_FRONT and chapter_detector.is_generic_opener(title):
                # "Front Matter" (Echo's old name) or a generic name Claude gave the opening pages ("Title page"):
                # called "Contents" when they hold the contents page, so it heads the chapter list.
                named = chapter_detector.opening_title([pg for pg in pages if start_p <= pg[0] <= end_p])
                if title in chapter_detector.OLD_FRONT_TITLES or named == chapter_detector.CONTENTS_TITLE:
                    title = named

            ch_num = sec.get("chapter_number")
            if ch_num is None:
                ch_match = re.search(r"\bchapter\s+(\d+)\b", title, re.IGNORECASE)
                ch_num = int(ch_match.group(1)) if ch_match else None

            # Preview: the start page's text, without the heading it opens with.
            first_page = page_text.get(start_p, "")
            body = first_page
            marker = chapter_detector.clean_line(sec.get("start_marker") or "")
            if marker and marker in body:
                body = body.split(marker, 1)[1]
            for piece in title.split(": "):
                if body.lstrip().startswith(piece):
                    body = body.lstrip()[len(piece):]
            body = body.strip()
            if body:
                preview = body[:250].strip() + ("..." if len(body) > 250 else "")
            else:
                preview = f"Starts on page {start_p}."

            words = sum(len(page_text.get(p_num, "").split()) for p_num in range(start_p, end_p + 1))
            if words == 0:
                words = (end_p - start_p + 1) * 280  # scanned pages: typical words per page

            chapters.append(Chapter(
                id=f"{book_id}_ch_{idx + 1}",
                index=idx + 1,
                chapter_number=ch_num,
                title=title,
                kind=sec.get("kind") or KIND_CHAPTER,
                start_page=start_p,
                end_page=end_p,
                start_marker=sec.get("start_marker") or None,
                end_marker=sec.get("end_marker") or None,
                word_count=words,
                estimated_listening_minutes=round(words / WORDS_PER_MINUTE, 1),
                preview_text=preview,
                text=preview,
                clean_script=None,
                enhanced_layout_text=None,
                images=[],
            ))
        return chapters

    def _parse_docling_outline(self, outline: list, total_pages: int) -> List[Dict[str, Any]]:
        """Parses outline bookmarks into non-overlapping chapter sections."""
        valid = [item for item in outline if (getattr(item, "page_no", 0) or 0) > 0]
        if not valid:
            return []

        # Prefer level 0 items if there are multiple
        lvl0 = [item for item in valid if getattr(item, "level", 0) == 0]
        entries = lvl0 if len(lvl0) >= 2 else valid

        sections = []
        for i, item in enumerate(entries):
            title = str(getattr(item, "title", None) or f"Section {i+1}").strip()
            start_p = max(1, getattr(item, "page_no", 1))

            if i + 1 < len(entries):
                next_start = max(1, getattr(entries[i + 1], "page_no", total_pages))
                end_p = max(start_p, next_start - 1)
            else:
                end_p = total_pages

            sections.append({
                "title": title,
                "start_page": start_p,
                "end_page": min(end_p, total_pages)
            })

        return sections

    def _fallback_page_chunks(self, total_pages: int, chunk_size: int = 15) -> List[Dict[str, Any]]:
        """Splits the book into 15-page blocks when no chapter structure can be found."""
        chunks = []
        start = 1
        idx = 1
        while start <= total_pages:
            end = min(start + chunk_size - 1, total_pages)
            chunks.append({
                "title": f"Part {idx} (Pages {start}-{end})",
                "start_page": start,
                "end_page": end
            })
            start = end + 1
            idx += 1
        return chunks
