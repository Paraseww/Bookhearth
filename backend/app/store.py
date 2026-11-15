"""In-memory book library.

Entries are plain dicts: ``{"metadata", "chapters", "file_path", "cast_cache"}``
where ``chapters`` maps chapter id -> ``Chapter``.
"""
import logging
import os
from typing import Any, Dict, List, Optional

logger = logging.getLogger("echo.store")

BookEntry = Dict[str, Any]


class BookStore:
    def __init__(self, pdf_service, docling_service, upload_dir: str):
        self.pdf_service = pdf_service
        self.docling_service = docling_service
        self.upload_dir = upload_dir
        self.books: Dict[str, BookEntry] = {}

    def get(self, book_id: str) -> Optional[BookEntry]:
        return self.books.get(book_id)

    def put(self, book_id: str, entry: BookEntry) -> None:
        entry.setdefault("cast_cache", {})
        self.books[book_id] = entry

    def all_entries(self) -> List[BookEntry]:
        return list(self.books.values())

    def get_or_rehydrate(self, book_id: str) -> Optional[BookEntry]:
        """Returns the book from memory, or rehydrates it by re-parsing PDFs in the upload dir."""
        if book_id in self.books:
            return self.books[book_id]
        if os.path.exists(self.upload_dir):
            for fname in os.listdir(self.upload_dir):
                if fname.lower().endswith(".pdf"):
                    fpath = os.path.join(self.upload_dir, fname)
                    try:
                        b_meta, b_chs = self.pdf_service.extract_book(fpath, fname)
                        entry = {
                            "metadata": b_meta,
                            "chapters": {ch.id: ch for ch in b_chs},
                            "file_path": fpath,
                            "cast_cache": {},
                        }
                        self.books[b_meta.book_id] = entry
                        if b_meta.book_id == book_id:
                            return entry
                    except Exception as e:
                        logger.debug(f"Rehydration skip for {fname}: {e}")
        return None
