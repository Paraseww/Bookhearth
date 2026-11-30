"""EPUB books for the library: chapters from the book's own sections, text ready at once.

Unlike a PDF there is nothing to extract later: each section's markdown is written
straight into the chapter-text cache, where the reader and the agent steps find it.
"""
import os
from typing import List, Tuple

from app.models import BookMetadata, Chapter
from app.services.chapter_detector import KIND_CHAPTER
from app.services.epub_book import read_epub
from app.services.pdf_service import WORDS_PER_MINUTE

PREVIEW_CHARS = 250


def _title(book_title: str, display_name: str) -> str:
    title = " ".join((book_title or "").split())
    if title:
        return title
    clean_name = os.path.splitext(display_name)[0]
    return clean_name.replace("-", " ").replace("_", " ").title().strip()


def build_book(path: str, book_id: str, display_name: str) -> Tuple[BookMetadata, List[Chapter], List[str]]:
    """Reads the EPUB. Returns its metadata, chapters and each chapter's markdown (same order)."""
    book = read_epub(path)
    chapters: List[Chapter] = []
    texts: List[str] = []
    number = 0
    for n, section in enumerate(book.sections, start=1):
        words = len(section.markdown.split())
        chapter_number = None
        if section.kind == KIND_CHAPTER:
            number += 1
            chapter_number = number
        body = " ".join(section.markdown.split())
        preview = body[:PREVIEW_CHARS].strip() + ("..." if len(body) > PREVIEW_CHARS else "")
        chapters.append(Chapter(
            id=f"{book_id}_ch_{n}",
            index=n,
            chapter_number=chapter_number,
            title=section.title,
            kind=section.kind,
            start_page=n,
            end_page=n,
            word_count=words,
            estimated_listening_minutes=round(words / WORDS_PER_MINUTE, 1),
            preview_text=preview,
            text=preview,
            extraction_status="ready",
        ))
        texts.append(section.markdown)
    narrated = [ch for ch in chapters if ch.kind == KIND_CHAPTER]
    meta = BookMetadata(
        book_id=book_id,
        filename=display_name,
        title=_title(book.title, display_name),
        author=book.author or "Unknown",
        total_pages=len(chapters),
        total_chapters=number or len(narrated) or len(chapters),
        structure_method="epub",
        format="epub",
        details_checked=bool(book.author),
    )
    return meta, chapters, texts


def write_texts(docling_service, book_id: str, chapters: List[Chapter], texts: List[str]) -> None:
    """Writes each chapter's text into the cache and drops its fixes (they belonged to the old text)."""
    for chapter, text in zip(chapters, texts, strict=True):
        docling_service._write(docling_service._cache_path(book_id, chapter.id), text)
        try:
            os.remove(docling_service._fixes_path(book_id, chapter.id))
        except OSError:
            pass


def cover_text(path: str, max_words: int = 1500) -> str:
    """The first sections' markdown joined, cut at ``max_words`` words (for reading the author and genre)."""
    words: List[str] = []
    for section in read_epub(path).sections:
        words.extend(section.markdown.split())
        if len(words) >= max_words:
            break
    return " ".join(words[:max_words])
