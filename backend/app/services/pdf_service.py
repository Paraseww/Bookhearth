import os
import sys
import re
import uuid
import logging
from typing import List, Dict, Any, Tuple, Optional
from pathlib import Path

# Ensure Windows C++ runtime DLLs in docling_parse are discoverable
if sys.platform == "win32":
    for p in sys.path:
        dp = os.path.join(p, "docling_parse")
        if os.path.isdir(dp):
            try:
                os.add_dll_directory(dp)
            except Exception:
                pass
            os.environ["PATH"] = dp + os.pathsep + os.environ.get("PATH", "")

from docling.datamodel.base_models import InputFormat
from docling.datamodel.document import InputDocument
from docling.backend.docling_parse_v2_backend import ThreadedDoclingParseDocumentBackend

from app.models import Chapter, BookMetadata
from app.services.llm_service import UniversalAIGateway
from app.services.structure_agent import DocumentStructureAgent

logger = logging.getLogger(__name__)


class PDFService:
    """
    Intelligent PDF Service powered 100% by Docling & LLM Agent.
    Zero PyMuPDF dependencies.
    Provides sub-second chapter boundary discovery upon upload,
    handing off to Docling for on-demand chapter layout extraction.
    """

    def __init__(self, storage_dir: str = "storage", llm_service: Optional[UniversalAIGateway] = None):
        self.storage_dir = storage_dir
        os.makedirs(self.storage_dir, exist_ok=True)
        self.llm_service = llm_service or UniversalAIGateway()
        self.structure_agent = DocumentStructureAgent(self.llm_service)

    def get_cover_text(self, file_path: str, max_pages: int = 4) -> str:
        """
        Fast extraction of front-matter text for cover & metadata detective.
        Uses Docling's native threaded backend without loading heavy layout models.
        """
        try:
            p = Path(file_path)
            in_doc = InputDocument(path_or_stream=p, format=InputFormat.PDF, backend=ThreadedDoclingParseDocumentBackend)
            backend = ThreadedDoclingParseDocumentBackend(in_doc=in_doc, path_or_stream=p)

            pages_text = []
            try:
                for idx, pg in enumerate(backend.iter_pages()):
                    if idx >= max_pages:
                        break
                    cells = pg.get_text_cells()
                    raw = " ".join(c.text for c in cells)
                    clean = re.sub(r"\s+", " ", raw).strip()
                    if clean:
                        pages_text.append(clean)
            finally:
                backend.unload()
            return "\n\n".join(pages_text)
        except Exception as e:
            logger.warning(f"Error extracting cover text via Docling backend: {e}")
            return ""

    def extract_book(self, file_path: str, original_filename: str) -> Tuple[BookMetadata, List[Chapter]]:
        """
        Parses a PDF using Docling's native parser:
        1. Reads total pages and digital outline (bookmarks/TOC) in <0.1s.
        2. If no digital bookmarks, inspects front matter via LLM & typography heuristic.
        3. Sets up Chapter models with exact page ranges ready for on-demand Docling enhancement.
        """
        p = Path(file_path)
        if not p.exists():
            raise FileNotFoundError(f"Source PDF not found: {file_path}")

        in_doc = InputDocument(path_or_stream=p, format=InputFormat.PDF, backend=ThreadedDoclingParseDocumentBackend)
        backend = ThreadedDoclingParseDocumentBackend(in_doc=in_doc, path_or_stream=p)

        import hashlib
        book_id = hashlib.md5(original_filename.encode("utf-8")).hexdigest()[:8]
        raw_sections: List[Dict[str, Any]] = []

        try:
            total_pages = max(1, backend.page_count())

            clean_name = os.path.splitext(original_filename)[0]
            title = clean_name.replace("-", " ").replace("_", " ").title()
            author = "Unknown"

            # ==============================================================
            # Tier 1: Embedded Digital Bookmarks / Outline (0.01 seconds)
            # ==============================================================
            try:
                outline = list(backend.get_document_outline())
                if outline and len(outline) > 0:
                    raw_sections = self._parse_docling_outline(outline, total_pages)
                    logger.info(f"Discovered {len(raw_sections)} chapters via embedded PDF outline.")
            except Exception as outline_err:
                logger.debug(f"Could not read outline metadata: {outline_err}")

            # ==============================================================
            # Tier 2: Document Structure Agent (Cognitive LLM Inspection)
            # ==============================================================
            front_pages: List[Dict[str, Any]] = []
            page_samples: List[Dict[str, Any]] = []

            if not raw_sections:
                try:
                    for idx, pg in enumerate(backend.iter_pages()):
                        p_num = idx + 1
                        cells = pg.get_text_cells()
                        if not cells:
                            continue

                        raw = " ".join(c.text for c in cells)
                        norm = raw.replace("\xa0", " ").replace("\xad", "-").replace("\u2011", "-").replace("\u2012", "-").replace("\u2013", "-").replace("\u2014", "-").replace("\u200b", "")
                        norm = re.sub(r"-{2,}", "-", norm)
                        clean = re.sub(r"\s+", " ", norm).strip()

                        if p_num <= 15 and clean:
                            front_pages.append({"page": p_num, "text": clean})

                        # Collect candidate heading samples across the document (first 35 words on each page)
                        heading_snippet = " ".join(c.text for c in cells[:35]).strip()
                        if heading_snippet:
                            page_samples.append({"page": p_num, "sample": heading_snippet})

                    # Dispatch to the Document Structure Agent
                    if self.structure_agent.is_available():
                        agent_sections = self.structure_agent.inspect_and_extract_chapters(
                            front_pages=front_pages,
                            page_samples=page_samples,
                            total_pages=total_pages,
                            filename=original_filename
                        )
                        if agent_sections:
                            raw_sections = agent_sections
                            logger.info(f"Discovered {len(raw_sections)} chapters via Document Structure Agent.")
                except Exception as agent_err:
                    logger.warning(f"Document Structure Agent processing error: {agent_err}")

            # ==============================================================
            # Tier 3: Clean Fallback Chunking (if unconfigured / offline)
            # ==============================================================
            if not raw_sections:
                raw_sections = self._fallback_page_chunks(total_pages, chunk_size=15)
                logger.info(f"Applied smart page chunking fallback: {len(raw_sections)} sections.")
        finally:
            backend.unload()

        # ==============================================================
        # Build Chapter Objects
        # ==============================================================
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

            chapter = Chapter(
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
            )
            chapters.append(chapter)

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
        """Parses Docling outline bookmarks into non-overlapping chapter sections."""
        # Filter for top level entries (level 0 or 1)
        valid = [item for item in outline if getattr(item, "page_no", 0) > 0]
        if not valid:
            return []

        # Prefer level 0 items if there are multiple
        lvl0 = [item for item in valid if getattr(item, "level", 0) == 0]
        entries = lvl0 if len(lvl0) >= 2 else valid

        sections = []
        for i, item in enumerate(entries):
            title = str(getattr(item, "title", f"Section {i+1}")).strip()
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

    @classmethod
    def clean_leading_chapter_title(cls, title: str, ch_num: Optional[int], text: str) -> str:
        """Utility to trim duplicate leading chapter headers from body text."""
        if not text:
            return ""
        trimmed = text.strip()
        t_clean = re.sub(r'[^A-Za-z0-9]', '', title).lower()
        first_line = trimmed.split('\n')[0]
        fl_clean = re.sub(r'[^A-Za-z0-9]', '', first_line).lower()
        if fl_clean and (fl_clean in t_clean or t_clean in fl_clean):
            trimmed = trimmed[len(first_line):].strip()
        return trimmed
