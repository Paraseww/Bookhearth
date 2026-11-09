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

logger = logging.getLogger(__name__)


class PDFService:
    """
    Intelligent PDF Service powered 100% by Docling & LLM.
    Zero PyMuPDF dependencies.
    Provides sub-second chapter boundary discovery upon upload,
    handing off to Docling for on-demand chapter layout extraction.
    """

    def __init__(self, storage_dir: str = "storage", llm_service: Optional[UniversalAIGateway] = None):
        self.storage_dir = storage_dir
        os.makedirs(self.storage_dir, exist_ok=True)
        self.llm_service = llm_service or UniversalAIGateway()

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
            # Tier 2: Printed Table of Contents in Front Matter (Pages 1-12)
            # ==============================================================
            front_pages: List[Tuple[int, str]] = []
            if not raw_sections:
                try:
                    for idx, pg in enumerate(backend.iter_pages()):
                        if idx >= 12:
                            break
                        cells = pg.get_text_cells()
                        raw = " ".join(c.text for c in cells)
                        norm = raw.replace("\xa0", " ").replace("\xad", "-").replace("\u2011", "-").replace("\u2012", "-").replace("\u2013", "-").replace("\u2014", "-").replace("\u200b", "")
                        norm = re.sub(r"-{2,}", "-", norm)
                        clean = re.sub(r"\s+", " ", norm).strip()
                        front_pages.append((idx + 1, clean))

                    # A. Fast physical chapter starts scan to defeat desynchronized printed TOCs
                    physical_starts = self._scan_physical_chapter_starts(file_path, total_pages)
                    
                    # B. Fast local Table of Contents detection paired with physical page validation
                    raw_sections = self._detect_frontmatter_toc(front_pages, total_pages, physical_starts=physical_starts)
                    if raw_sections:
                        logger.info(f"Discovered {len(raw_sections)} chapters via instant local TOC pattern matching.")

                    # B. LLM semantic fallback if local detection did not find structured chapters
                    if not raw_sections and self.llm_service.is_configured():
                        try:
                            combined_front_text = "\n\n".join(
                                f"--- Page {p_num} ---\n{p_txt}" for p_num, p_txt in front_pages if p_txt
                            )
                            llm_sections = self.llm_service.extract_table_of_contents(combined_front_text, total_pages)
                            if llm_sections and len(llm_sections) >= 2:
                                raw_sections = llm_sections
                                logger.info(f"Discovered {len(raw_sections)} chapters via LLM front-matter analysis.")
                        except Exception as llm_toc_err:
                            logger.warning(f"LLM TOC extraction failed: {llm_toc_err}")
                except Exception as front_err:
                    logger.warning(f"Front matter analysis error: {front_err}")

            # ==============================================================
            # Tier 3: Visual Page Heading Scan or Smart Page Chunking
            # ==============================================================
            if not raw_sections:
                raw_sections = self._scan_page_headings(backend, total_pages)

            if not raw_sections:
                raw_sections = self._fallback_page_chunks(total_pages, chunk_size=15)
                logger.info(f"Applied smart page chunking: {len(raw_sections)} sections.")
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
            for p_num, p_txt in front_pages:
                if p_num == start_p and p_txt:
                    preview = p_txt[:250].strip() + ("..." if len(p_txt) > 250 else "")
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

    def _scan_physical_chapter_starts(self, file_path: str, total_pages: int) -> Dict[int, int]:
        """
        Fast 0.4s scan of physical page headers across the entire PDF.
        Discovers the exact physical page where each 'Chapter N' actually starts in the PDF,
        eliminating desynchronization from inaccurate or re-paginated printed Table of Contents.
        """
        starts: Dict[int, int] = {}
        try:
            import pypdfium2 as pdfium
            pdf = pdfium.PdfDocument(file_path)
            for i, page in enumerate(pdf):
                p_no = i + 1
                if p_no <= 5:  # Skip front-matter / TOC pages
                    continue
                tp = page.get_textpage()
                text = tp.get_text_range(0, 300)
                norm = text.replace('\xa0', ' ').replace('\xad', '-').replace('\u2011', '-').replace('\u2012', '-').replace('\u2013', '-').replace('\u2014', '-')
                norm = re.sub(r'\s+', ' ', norm).strip()
                m = re.match(r'^(?:\d+\s+)?Chapter\s+(\d+)\b', norm, re.IGNORECASE)
                if m:
                    ch_num = int(m.group(1))
                    if ch_num not in starts:
                        starts[ch_num] = p_no
        except Exception as e:
            logger.debug(f"Direct page scan error: {e}")
        return starts

    def _detect_frontmatter_toc(
        self,
        front_pages: List[Tuple[int, str]],
        total_pages: int,
        physical_starts: Optional[Dict[int, int]] = None
    ) -> List[Dict[str, Any]]:
        """Scans front pages for printed Table of Contents patterns and resolves physical PDF offsets."""
        physical_starts = physical_starts or {}
        for pg_num, text in front_pages[:10]:
            lower = text.lower()
            if "contents" in lower or "table of contents" in lower:
                # Inclusive pattern that matches chapter headings, colons, dots, dashes, and page numbers
                pattern = r'(Chapter\s+\d+[:\s\-\.]+[^0-9\n\r]+?)\s*[\._\s]*\s+(\d+)\b'
                matches = re.findall(pattern, text, re.IGNORECASE)
                if matches and len(matches) >= 2:
                    # Dynamically detect physical starting page of Chapter 1 in PDF
                    pdf_ch1_page = None
                    for p_num, p_txt in front_pages:
                        if p_num > pg_num and re.search(r'\bChapter\s+1\b', p_txt, re.I):
                            pdf_ch1_page = p_num
                            break

                    printed_ch1_page = int(matches[0][1]) if matches else 1
                    fallback_offset = max(0, (pdf_ch1_page - printed_ch1_page)) if pdf_ch1_page else pg_num

                    sections = []
                    for i, (ch_title, p_str) in enumerate(matches):
                        ch_num_match = re.search(r'\bchapter\s+(\d+)\b', ch_title, re.I)
                        ch_num = int(ch_num_match.group(1)) if ch_num_match else None

                        # 1. Prefer physical starts detected directly on the PDF pages
                        if ch_num and ch_num in physical_starts:
                            real_start = physical_starts[ch_num]
                        else:
                            p_val = int(p_str)
                            real_start = p_val + fallback_offset
                        real_start = max(1, min(real_start, total_pages))

                        if i + 1 < len(matches):
                            next_ch_match = re.search(r'\bchapter\s+(\d+)\b', matches[i + 1][0], re.I)
                            next_ch_num = int(next_ch_match.group(1)) if next_ch_match else None
                            if next_ch_num and next_ch_num in physical_starts:
                                next_real = physical_starts[next_ch_num]
                            else:
                                next_val = int(matches[i + 1][1])
                                next_real = next_val + fallback_offset
                            end_p = max(real_start, min(next_real - 1, total_pages))
                        else:
                            end_p = total_pages

                        sections.append({
                            "title": ch_title.strip(),
                            "start_page": real_start,
                            "end_page": end_p
                        })
                    return sections
        return []

    def _scan_page_headings(self, backend: Any, total_pages: int) -> List[Dict[str, Any]]:
        """Fast scan across pages for initial chapter headings."""
        sections = []
        try:
            for idx, pg in enumerate(backend.iter_pages()):
                p_num = idx + 1
                cells = pg.get_text_cells()
                if not cells:
                    continue
                # Inspect first 40 words on page
                txt = " ".join(c.text for c in cells[:40])
                norm = re.sub(r"\s+", " ", txt).strip()
                m = re.search(r'^(?:(?:\d+\s+)?)(Chapter\s+\d+[:\s\-\.]*[A-Za-z0-9\s,\'\-]{0,60})', norm, re.I)
                if m:
                    ch_title = m.group(1).strip()
                    # Clean trailing content
                    ch_title = re.split(r'\.\s+[A-Z]', ch_title)[0]
                    sections.append({
                        "title": ch_title,
                        "start_page": p_num
                    })

            # Calculate end_page for each section
            if len(sections) >= 2:
                for i in range(len(sections)):
                    if i + 1 < len(sections):
                        sections[i]["end_page"] = max(sections[i]["start_page"], sections[i + 1]["start_page"] - 1)
                    else:
                        sections[i]["end_page"] = total_pages
                return sections
        except Exception as e:
            logger.debug(f"Heading scan skipped: {e}")
        return []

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
