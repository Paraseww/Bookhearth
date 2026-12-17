"""Book details from the cover: Claude reads the first pages and names the author.

Upload only knows the file name, so every book starts as author "Unknown". After
upload (and for older books when the shelf is listed) this runs once per book in
the background, on the owner's Claude. The shelf title is left alone: it was
cleaned for display already and changing it would surprise the reader.
"""
import logging
import os
import threading
from typing import Callable, Set

from app.services import epub_ingest
from app.services.usage_ledger import label as usage_label

logger = logging.getLogger("echo.book_details")

UNKNOWN = "Unknown"


class BookDetails:
    def __init__(self, store, pdf_service, ai_for_book: Callable[[str], object]):
        self.store = store
        self.pdf_service = pdf_service
        self.ai_for_book = ai_for_book
        self._lock = threading.Lock()
        self._busy: Set[str] = set()
        self._tried: Set[str] = set()  # failed this run: wait for a restart, never loop on errors

    @staticmethod
    def needs_fill(entry) -> bool:
        meta = entry["metadata"]
        return not meta.details_checked and (meta.author or UNKNOWN) == UNKNOWN

    def fill(self, book_id: str) -> bool:
        """Reads the cover with Claude and stores author and details. True when Claude answered."""
        entry = self.store.get_or_rehydrate(book_id)
        if entry is None or not self.needs_fill(entry):
            return False
        path = entry.get("file_path")
        cover = ""
        if path and os.path.exists(path):
            if entry["metadata"].format == "epub":
                cover = epub_ingest.cover_text(path)
            else:
                cover = self.pdf_service.get_cover_text(path, max_pages=4)
        meta = entry["metadata"]
        result = self.ai_for_book(book_id).refine_book_metadata(cover, default_title=meta.title, default_author=UNKNOWN)
        if not result.get("ai_enhanced"):
            logger.info(f"Book details for {book_id} not read: {result.get('error')}")
            return False
        author = (result.get("author") or "").strip()
        if author and author != UNKNOWN:
            meta.author = author
        if result.get("subtitle") and not meta.subtitle:
            meta.subtitle = result["subtitle"]
        if result.get("genre") and meta.genre in (None, "", "General"):
            meta.genre = result["genre"]
        if result.get("one_sentence_description") and not meta.description:
            meta.description = result["one_sentence_description"]
        meta.details_checked = True
        self.store.save()
        return True

    def start(self, book_id: str) -> None:
        """Runs ``fill`` in the background once (no-op while running or after a failure this run)."""
        with self._lock:
            if book_id in self._busy or book_id in self._tried:
                return
            self._busy.add(book_id)

        def _work():
            ok = False
            try:
                with usage_label(book_id, "", "details"):
                    ok = self.fill(book_id)
            except Exception as e:
                logger.warning(f"Book details for {book_id} failed: {e}")
            finally:
                with self._lock:
                    self._busy.discard(book_id)
                    if not ok:
                        self._tried.add(book_id)

        threading.Thread(target=_work, name=f"book-details-{book_id}", daemon=True).start()
