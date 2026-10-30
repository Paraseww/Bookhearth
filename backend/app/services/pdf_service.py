import pymupdf as fitz
import re
import uuid
import os
from typing import List, Dict, Any, Tuple
from app.models import Chapter, BookMetadata

class PDFService:
    def __init__(self, storage_dir: str = "storage"):
        self.storage_dir = storage_dir
        os.makedirs(self.storage_dir, exist_ok=True)

    def extract_book(self, file_path: str, original_filename: str) -> Tuple[BookMetadata, List[Chapter]]:
        """
        Parses a PDF file, extracts metadata, identifies chapter boundaries,
        and extracts the text for each chapter.
        """
        doc = fitz.open(file_path)
        book_id = str(uuid.uuid4())[:8]
        total_pages = doc.page_count

        # Default title is the clean filename; author & metadata are refined by Gemini LLM
        clean_name = os.path.splitext(original_filename)[0]
        title = clean_name.replace("-", " ").replace("_", " ").title()
        author = "Unknown"

        # Attempt extraction via Table of Contents (TOC / Outlines)
        toc = doc.get_toc() # format: [[lvl, title, page], ...]
        raw_sections = []

        if toc and len(toc) > 0:
            raw_sections = self._parse_toc(toc, total_pages)

        # Fallback 1: Heading pattern scan across pages if no valid TOC was found
        if not raw_sections:
            raw_sections = self._scan_for_chapter_headings(doc)

        # Fallback 2: Page chunking if still no sections found
        if not raw_sections:
            raw_sections = self._fallback_page_chunks(total_pages)

        # Now extract text for each identified section and build Chapter objects
        chapters: List[Chapter] = []
        for idx, sec in enumerate(raw_sections):
            start_p = sec["start_page"]
            end_p = sec["end_page"]
            
            # Extract text from page range (1-indexed to 0-indexed)
            chapter_text = self._extract_text_for_range(doc, start_p, end_p)
            word_count = len(chapter_text.split())
            
            # Average narration speed is ~150 words per minute
            est_minutes = round(word_count / 150.0, 1)
            preview = chapter_text[:250].strip() + ("..." if len(chapter_text) > 250 else "")

            chapter = Chapter(
                id=f"{book_id}_ch_{idx + 1}",
                index=idx + 1,
                title=sec["title"],
                start_page=start_p,
                end_page=end_p,
                word_count=word_count,
                estimated_listening_minutes=est_minutes,
                preview_text=preview,
                text=chapter_text
            )
            chapters.append(chapter)

        # Count actual numbered chapters for the book badge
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

        doc.close()
        return book_meta, chapters

    def _parse_toc(self, toc: List[List[Any]], total_pages: int) -> List[Dict[str, Any]]:
        """
        Parses PyMuPDF TOC outline entries.
        Filters for top-level entries (level 1 or 2).
        """
        sections = []
        # Filter for major sections (level 1, or level 2 if few level 1 items exist)
        lvl1 = [entry for entry in toc if entry[0] == 1 and entry[2] > 0]
        entries = lvl1 if len(lvl1) >= 2 else [entry for entry in toc if entry[0] <= 2 and entry[2] > 0]

        if not entries:
            return []

        for i, entry in enumerate(entries):
            title = entry[1].strip()
            start_page = max(1, entry[2])
            
            # Next entry determines the end page
            if i + 1 < len(entries):
                next_start = entries[i + 1][2]
                end_page = max(start_page, next_start - 1)
            else:
                end_page = total_pages

            sections.append({
                "title": title,
                "start_page": start_page,
                "end_page": min(end_page, total_pages)
            })

        return sections

    def _clean_string(self, text: str) -> str:
        """Normalizes unicode hyphens, spaces, and quotes to standard ASCII-friendly characters."""
        # Normalize soft hyphens and unicode dashes/hyphens first so consecutive hyphens become a single '-'
        text = re.sub(r'[-\xad\u2010\u2011\u2012\u2013\u2014\u2015\u2212]+', '-', text)
        # Normalize non-breaking and invisible whitespace to regular space
        text = re.sub(r'[\xa0\u200b\u202f\u200e\u200f]', ' ', text)
        # Normalize curly quotes
        text = re.sub(r'[\u2018\u2019\u201a\u201b]', "'", text)
        text = re.sub(r'[\u201c\u201d\u201e\u201f]', '"', text)
        return text

    def _scan_for_chapter_headings(self, doc: fitz.Document) -> List[Dict[str, Any]]:
        """
        Scans pages for common chapter heading patterns (Chapter 1, Introduction, etc.).
        Filters out Table of Contents pages and intelligently captures multi-line subtitles.
        """
        chapter_pattern = re.compile(
            r'^\s*(chapter\s+\d+|part\s+[ivx\d]+|introduction|prologue|epilogue|preface|foreword|acknowledgements|acknowledgments|dedication|conclusion|afterword|about the author)\b', 
            re.IGNORECASE
        )
        found_sections = []

        for page_num in range(doc.page_count):
            text = doc[page_num].get_text("text")
            # Normalize whitespace, hyphens, and quotes
            text = self._clean_string(text)
            lines = [re.sub(r'\s+', ' ', l).strip() for l in text.split("\n") if l.strip()]
            
            if not lines:
                continue

            # 1. Skip Table of Contents / Contents pages
            is_toc_page = any(re.match(r'^(contents|table of contents)\b', l, re.I) for l in lines[:5])
            chapter_mentions = [l for l in lines if chapter_pattern.match(l)]
            if is_toc_page or len(chapter_mentions) >= 3:
                continue

            # 2. Inspect first 6 lines of the page for chapter heading
            for i, line in enumerate(lines[:6]):
                # Skip isolated page numbers (e.g. "1", "11", "24")
                if line.isdigit() and len(line) <= 4:
                    continue

                m = chapter_pattern.match(line)
                if m and len(line) < 100:
                    title = line

                    # Check for subtitles on subsequent lines (e.g., Chapter 1 \n Men Are from Mars \n Women Are from Venus)
                    subtitles = []
                    for j in range(i + 1, min(i + 4, len(lines))):
                        sub = lines[j]
                        if chapter_pattern.match(sub) or len(sub) > 65 or sub.endswith('.'):
                            break
                        subtitles.append(sub)

                    if subtitles:
                        sub_text = ' '.join(subtitles)
                        sub_text = re.sub(r'-\s+', '-', sub_text)
                        # If title doesn't already contain a colon, add it
                        if ':' not in title:
                            title = f"{title}: {sub_text}"
                        else:
                            title = f"{title} {sub_text}"

                    found_sections.append({
                        "title": title.strip(),
                        "start_page": page_num + 1
                    })
                    break

        if not found_sections:
            return []

        # Fix end pages
        sections = []
        for i, sec in enumerate(found_sections):
            start_p = sec["start_page"]
            if i + 1 < len(found_sections):
                end_p = max(start_p, found_sections[i + 1]["start_page"] - 1)
            else:
                end_p = doc.page_count
            sections.append({
                "title": sec["title"],
                "start_page": start_p,
                "end_page": end_p
            })

        return sections

    def _fallback_page_chunks(self, total_pages: int, chunk_size: int = 10) -> List[Dict[str, Any]]:
        """
        Divides the document into fixed page intervals when no headings or TOC exist.
        """
        sections = []
        part = 1
        for start in range(1, total_pages + 1, chunk_size):
            end = min(start + chunk_size - 1, total_pages)
            sections.append({
                "title": f"Section {part} (Pages {start}–{end})",
                "start_page": start,
                "end_page": end
            })
            part += 1
        return sections

    def _extract_text_for_range(self, doc: fitz.Document, start_page: int, end_page: int) -> str:
        """
        Extracts clean text across a page range (1-indexed).
        """
        extracted_text = []
        for p in range(start_page - 1, min(end_page, doc.page_count)):
            page_text = doc[p].get_text("text")
            if page_text:
                extracted_text.append(page_text.strip())

        raw_joined = "\n\n".join(extracted_text)
        cleaned = self._clean_string(raw_joined)
        cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
        return cleaned.strip()
