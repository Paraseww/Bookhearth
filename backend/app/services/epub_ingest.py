"""EPUB books for the library: chapters from the book's own sections, text ready at once.

Unlike a PDF there is nothing to extract later: each section's markdown is written
straight into the chapter-text cache, where the reader and the agent steps find it.
"""
import hashlib
import io
import logging
import os
import json
import re
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote

from app.models import BookMetadata, Chapter
from app.services.chapter_detector import KIND_BACK, KIND_CHAPTER, KIND_FRONT, is_numbered_title, named_heading_kind
from app.services.epub_book import EpubError, open_epub, read_epub
from app.services.epub_markdown import HTML_BLOCK_SEP, IMAGE_MARK_RE
from app.services.formula_images import figure_marker
from app.services.pdf_service import WORDS_PER_MINUTE

PREVIEW_CHARS = 250
TINY_PX = 40  # a picture smaller than this both ways is a spacer, bullet or ornament, not a figure
PICTURE_TYPES = {".png": "png", ".jpg": "jpg", ".jpeg": "jpg", ".gif": "gif", ".webp": "webp", ".svg": "svg"}
_COMMENTS = re.compile(r"<!--.*?-->", re.S)
logger = logging.getLogger("echo.epub")


class ChapterText(str):
    """A chapter's markdown (narration, guide, word counts) that also carries its cleaned HTML for the reader."""

    html: str = ""
    record: Optional[dict] = None  # the completeness guard's record

    def __new__(cls, markdown: str, html: str = "", record: Optional[dict] = None) -> "ChapterText":
        obj = super().__new__(cls, markdown)
        obj.html = html
        obj.record = record
        return obj


def _title(book_title: str, display_name: str) -> str:
    title = " ".join((book_title or "").split())
    if title:
        return title
    clean_name = os.path.splitext(display_name)[0]
    return clean_name.replace("-", " ").replace("_", " ").title().strip()


def build_book(path: str, book_id: str, display_name: str, tidy: bool = True) -> Tuple[BookMetadata, List[Chapter], List[str]]:
    """Reads the EPUB. Returns its metadata, chapters and each chapter's markdown (same order)."""
    book = read_epub(path, tidy)
    chapters: List[Chapter] = []
    texts: List[str] = []
    number = 0
    first_chapter = next((i for i, s in enumerate(book.sections) if s.kind == KIND_CHAPTER), len(book.sections))
    # Where the book numbers its chapters itself, a part before its first one ("Note to the Third Edition") takes none.
    own = [i for i, s in enumerate(book.sections) if s.kind == KIND_CHAPTER and is_numbered_title(s.title)]
    counted_from = own[0] if len(own) >= 2 else 0
    for n, section in enumerate(book.sections, start=1):
        if section.kind == KIND_BACK and n - 1 < first_chapter:
            section.kind = KIND_FRONT  # "About the authors" before the first chapter is front matter
        words = len(_COMMENTS.sub(" ", section.markdown).split())  # picture placeholders are not words
        chapter_number = None
        # Named sections (Preface, Introduction, Epilogue...) are read in place but carry no number, as in PDFs.
        if section.kind == KIND_CHAPTER and n - 1 >= counted_from and named_heading_kind(section.title) is None:
            number += 1
            chapter_number = number
        body = " ".join(_COMMENTS.sub(" ", section.markdown).split())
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
        texts.append(ChapterText(section.markdown, section.html, section.record))
    meta = BookMetadata(
        book_id=book_id,
        filename=display_name,
        title=_title(book.title, display_name),
        author=book.author or "Unknown",
        total_pages=len(chapters),
        total_chapters=number or len(chapters),
        structure_method="epub",
        format="epub",
        details_checked=bool(book.author),
    )
    return meta, chapters, texts


def write_texts(docling_service, book_id: str, chapters: List[Chapter], texts: List[str],
                epub_path: Optional[str] = None) -> None:
    """Writes each chapter's text into the cache and drops its fixes (they belonged to the old text).

    With ``epub_path``, each picture placeholder becomes the book's own picture: copied out of the EPUB
    into the cache (``<book>_figure_<sha16>.<ext>``, deleted with the book) and shown where it stands.
    The cover picture, tiny pictures (spacers, ornaments) and pictures missing from the file are left out;
    without ``epub_path`` every placeholder is left out."""
    pictures = _picture_writer(docling_service.cache_dir, book_id, epub_path)
    for chapter, text in zip(chapters, texts, strict=True):
        text_record = text
        html = getattr(text, "html", "")
        text = IMAGE_MARK_RE.sub(lambda m: pictures(unquote(m.group(1))), text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        _write_html(docling_service, book_id, chapter.id, html, pictures)
        docling_service._write(docling_service._cache_path(book_id, chapter.id), text)
        record = getattr(text_record, "record", None)
        if record:
            docling_service._write(re.sub(r"\.md$", ".complete.json", docling_service._cache_path(book_id, chapter.id)),
                                   json.dumps(record, ensure_ascii=False))
        try:
            os.remove(docling_service._fixes_path(book_id, chapter.id))
        except OSError:
            pass


def _html_path(docling_service, book_id: str, chapter_id: str) -> str:
    return re.sub(r"\.md$", ".html", docling_service._cache_path(book_id, chapter_id))


def _write_html(docling_service, book_id: str, chapter_id: str, html: str, pictures) -> None:
    """The chapter's cleaned HTML next to its text, pictures in place; no file when there is none."""
    path = _html_path(docling_service, book_id, chapter_id)
    blocks = [IMAGE_MARK_RE.sub(lambda m: pictures(unquote(m.group(1))), b).strip() for b in html.split(HTML_BLOCK_SEP)]
    blocks = [b for b in blocks if b]
    if not blocks:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    docling_service._write(path, HTML_BLOCK_SEP.join(blocks))


def read_html(docling_service, book_id: str, chapter_id: str) -> Optional[List[str]]:
    """The chapter's cleaned HTML blocks for the reader, or None when it has none (a PDF, or not made yet)."""
    try:
        with open(_html_path(docling_service, book_id, chapter_id), encoding="utf-8") as f:
            raw = f.read()
    except OSError:
        return None
    blocks = [b for b in raw.split(HTML_BLOCK_SEP) if b.strip()]
    return blocks or None


def _picture_writer(out_dir: str, book_id: str, epub_path: Optional[str]):
    """``write(zip name) -> marker block or ""`` for one book; each picture is read and saved once."""
    done: Dict[str, str] = {}
    package = None
    if epub_path:
        try:
            package = open_epub(epub_path)
        except EpubError as e:
            logger.warning(f"Could not open {epub_path} for its pictures: {e}")

    def write(name: str) -> str:
        if name in done:
            return done[name]
        done[name] = ""
        ext = PICTURE_TYPES.get(os.path.splitext(name)[1].lower())
        if package is None or ext is None or name == package.cover or not package.has(name):
            return ""
        try:
            data = package.read(name)
        except EpubError:
            return ""
        if ext != "svg":
            try:
                from PIL import Image
                with Image.open(io.BytesIO(data)) as image:
                    if image.width < TINY_PX and image.height < TINY_PX:
                        return ""
            except Exception:
                return ""  # not a picture a browser can show
        file_name = f"{book_id}_figure_{hashlib.sha256(data).hexdigest()[:16]}.{ext}"
        path = os.path.join(out_dir, file_name)
        if not os.path.exists(path):
            tmp = f"{path}.tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
        done[name] = figure_marker(file_name, "picture")
        return done[name]

    return write


def cover_text(path: str, max_words: int = 1500) -> str:
    """The first sections' markdown joined, cut at ``max_words`` words (for reading the author and genre)."""
    words: List[str] = []
    for section in read_epub(path).sections:
        words.extend(section.markdown.split())
        if len(words) >= max_words:
            break
    return " ".join(words[:max_words])
