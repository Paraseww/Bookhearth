import hashlib
import logging
import os
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, Iterator, List, Optional, Tuple

from app.models import BookMetadata, Chapter
from app.services.docling_service import pdfium_page_texts
from app.services.structure_agent import DocumentStructureAgent

logger = logging.getLogger(__name__)

# (page number, normalised page text, heading sample) for one page
PageText = Tuple[int, str, str]


def _normalise_page_text(raw: str) -> str:
    norm = (
        raw.replace("\xa0", " ").replace("\xad", "-").replace("\u2011", "-").replace("\u2012", "-")
        .replace("\u2013", "-").replace("\u2014", "-").replace("\u200b", "")
    )
    norm = re.sub(r"-{2,}", "-", norm)
    return re.sub(r"\s+", " ", norm).strip()


class _DoclingPageSource:
    """Page access through docling-parse's native threaded backend (fast, accurate)."""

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
    """Fallback page access through pypdfium2 when docling-parse cannot load or parse."""

    name = "pypdfium2"

    def __init__(self, path: Path):
        import pypdfium2 as pdfium

        self._path = str(path)
        self._pdf = pdfium.PdfDocument(self._path)

    def page_count(self) -> int:
        return len(self._pdf)

    def outline(self) -> list:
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
        self._pdf.close()


class PDFService:
    """
    Intelligent PDF Service powered by Docling & LLM Agent.
    Provides sub-second chapter boundary discovery upon upload,
    handing off to Docling for on-demand chapter layout extraction.

    docling-parse is preferred for reading pages and the outline; when its native
    extension is unavailable (or fails on a file) pypdfium2 is used instead.
    """

    def __init__(self, storage_dir: str = "storage", llm_service=None):
        self.storage_dir = storage_dir
        os.makedirs(self.storage_dir, exist_ok=True)
        self.llm_service = llm_service
        self.structure_agent = DocumentStructureAgent(llm_service)

    # ------------------------------------------------------------------
    # Page sources
    # ------------------------------------------------------------------
    def _open_docling_source(self, path: Path) -> _DoclingPageSource:
        return _DoclingPageSource(path)

    def _open_pdfium_source(self, path: Path) -> _PdfiumPageSource:
        return _PdfiumPageSource(path)

    def _open_source(self, path: Path):
        try:
            return self._open_docling_source(path)
        except Exception as e:
            logger.warning(f"docling-parse unavailable for {path.name}, using pypdfium2 fallback: {e}")
            return self._open_pdfium_source(path)

    def get_cover_text(self, file_path: str, max_pages: int = 4) -> str:
        """Fast extraction of front-matter text for the cover & metadata detective."""
        p = Path(file_path)
        for opener in (self._open_docling_source, self._open_pdfium_source):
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
    def _read_structure(self, source) -> Tuple[int, List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Reads page count, outline sections and (only without an outline) page texts."""
        total_pages = max(1, source.page_count())

        raw_sections: List[Dict[str, Any]] = []
        try:
            outline = source.outline()
            if outline:
                raw_sections = self._parse_docling_outline(outline, total_pages)
                logger.info(f"Discovered {len(raw_sections)} chapters via embedded PDF outline ({source.name}).")
        except Exception as outline_err:
            logger.debug(f"Could not read outline metadata: {outline_err}")

        front_pages: List[Dict[str, Any]] = []
        page_samples: List[Dict[str, Any]] = []
        if not raw_sections:
            for p_num, clean, heading in source.iter_pages():
                if p_num <= 15 and clean:
                    front_pages.append({"page": p_num, "text": clean})
                if heading:
                    page_samples.append({"page": p_num, "sample": heading})
        return total_pages, raw_sections, front_pages, page_samples

    def extract_book(
        self,
        file_path: str,
        original_filename: str,
        book_id: Optional[str] = None,
    ) -> Tuple[BookMetadata, List[Chapter]]:
        """
        Parses a PDF:
        1. Reads total pages and digital outline (bookmarks/TOC).
        2. If no digital bookmarks, inspects front matter via the LLM structure agent.
        3. Otherwise falls back to fixed-size page chunks.
        Chapters carry exact page ranges ready for on-demand Docling enhancement.

        ``book_id`` defaults to the first 16 hex chars of the file's SHA-256.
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
            structure = self._read_structure(source)
        except Exception as e:
            if isinstance(source, _PdfiumPageSource):
                raise
            logger.warning(f"docling-parse failed while reading {p.name}, retrying with pypdfium2: {e}")
            source.close()
            source = self._open_pdfium_source(p)
            structure = self._read_structure(source)
        finally:
            source.close()
        total_pages, raw_sections, front_pages, page_samples = structure

        # Tier 2: Document Structure Agent (Cognitive LLM Inspection)
        if not raw_sections and self.structure_agent.is_available():
            try:
                agent_sections = self.structure_agent.inspect_and_extract_chapters(
                    front_pages=front_pages,
                    page_samples=page_samples,
                    total_pages=total_pages,
                    filename=original_filename,
                )
                if agent_sections:
                    raw_sections = agent_sections
                    logger.info(f"Discovered {len(raw_sections)} chapters via Document Structure Agent.")
            except Exception as agent_err:
                logger.warning(f"Document Structure Agent processing error: {agent_err}")

        # Tier 3: Clean Fallback Chunking (if unconfigured / offline)
        if not raw_sections:
            raw_sections = self._fallback_page_chunks(total_pages, chunk_size=15)
            logger.info(f"Applied smart page chunking fallback: {len(raw_sections)} sections.")

        clean_name = os.path.splitext(original_filename)[0]
        title = clean_name.replace("-", " ").replace("_", " ").title()
        author = "Unknown"

        # Build Chapter Objects
        chapters: List[Chapter] = []
        for idx, sec in enumerate(raw_sections):
            start_p = max(1, min(sec["start_page"], total_pages))
            end_p = max(start_p, min(sec["end_page"], total_pages))

            ch_match = re.search(r'\bchapter\s+(\d+)\b', sec["title"], re.IGNORECASE)
            ch_num = int(ch_match.group(1)) if ch_match else None

            # Generate preview from start page if available in front_pages
            preview = ""
            for item in front_pages:
                if item["page"] == start_p and item.get("text"):
                    preview = item["text"][:250].strip() + ("..." if len(item["text"]) > 250 else "")
                    break

            if not preview:
                preview = f"Chapter starts on Page {start_p}. Click to extract full Docling layout."

            # Estimate word count based on typical ~280 words per book page
            est_pages = (end_p - start_p) + 1
            est_words = est_pages * 280
            est_minutes = round(est_words / 150.0, 1)

            chapters.append(Chapter(
                id=f"{book_id}_ch_{idx + 1}",
                index=idx + 1,
                chapter_number=ch_num,
                title=sec["title"],
                start_page=start_p,
                end_page=end_p,
                word_count=est_words,
                estimated_listening_minutes=est_minutes,
                preview_text=preview,
                text=preview,
                clean_script=None,
                enhanced_layout_text=None,
                images=[]
            ))

        numbered_chapters = [ch for ch in chapters if re.search(r'\bchapter\s+\d+\b', ch.title, re.I)]
        chapter_count = len(numbered_chapters) if numbered_chapters else len(chapters)

        book_meta = BookMetadata(
            book_id=book_id,
            filename=original_filename,
            title=title.strip(),
            author=author.strip(),
            total_pages=total_pages,
            total_chapters=chapter_count
        )

        return book_meta, chapters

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
        """Splits the book into clean 15-page logical chapter blocks."""
        chunks = []
        start = 1
        idx = 1
        while start <= total_pages:
            end = min(start + chunk_size - 1, total_pages)
            chunks.append({
                "title": f"Chapter {idx} (Pages {start}-{end})",
                "start_page": start,
                "end_page": end
            })
            start = end + 1
            idx += 1
        return chunks
