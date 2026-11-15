"""Book library: in-memory entries backed by a persisted JSON manifest.

Entries are plain dicts: ``{"metadata", "chapters", "file_path", "cast_cache"}``
where ``chapters`` maps chapter id -> ``Chapter``.

The manifest (``library.json`` next to the upload dir) stores, per book id::

    {"metadata": BookMetadata, "chapters": [Chapter without enhanced_layout_text],
     "file_name": "<book_id>.pdf", "added_at": <unix time>}

so books survive a server restart without re-parsing every PDF.
"""
import json
import logging
import os
import threading
import time
from typing import Any, Dict, List, Optional

from app.models import BookMetadata, Chapter

logger = logging.getLogger("echo.store")

BookEntry = Dict[str, Any]


class BookStore:
    def __init__(self, pdf_service, docling_service, upload_dir: str, manifest_path: Optional[str] = None):
        self.pdf_service = pdf_service
        self.docling_service = docling_service
        self.upload_dir = upload_dir
        self.manifest_path = manifest_path or os.path.join(os.path.dirname(os.path.abspath(upload_dir)), "library.json")
        self.books: Dict[str, BookEntry] = {}
        self._records: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._load()

    # ------------------------------------------------------------------
    # Manifest persistence
    # ------------------------------------------------------------------
    def _load(self) -> None:
        if not os.path.exists(self.manifest_path):
            return
        try:
            with open(self.manifest_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self._records = {k: v for k, v in data.items() if isinstance(v, dict)}
        except Exception as e:
            logger.warning(f"Could not read library manifest {self.manifest_path}: {e}")

    @staticmethod
    def _record_from_entry(entry: BookEntry, added_at: float) -> Dict[str, Any]:
        return {
            "metadata": entry["metadata"].model_dump(),
            "chapters": [
                ch.model_dump(exclude={"enhanced_layout_text"}) for ch in entry["chapters"].values()
            ],
            "file_name": os.path.basename(entry.get("file_path") or ""),
            "added_at": added_at,
        }

    def save(self) -> None:
        """Writes the manifest atomically, refreshing records of books loaded in memory.

        Call after mutating an entry's metadata or chapters (e.g. refine-metadata).
        """
        with self._lock:
            for book_id, rec in self._records.items():
                entry = self.books.get(book_id)
                if entry is not None:
                    self._records[book_id] = self._record_from_entry(entry, rec.get("added_at", time.time()))
            os.makedirs(os.path.dirname(self.manifest_path), exist_ok=True)
            tmp = f"{self.manifest_path}.{os.getpid()}.{threading.get_ident()}.tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self._records, f, ensure_ascii=False, indent=1)
                os.replace(tmp, self.manifest_path)
            except Exception as e:
                logger.error(f"Failed to write library manifest {self.manifest_path}: {e}")
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    # ------------------------------------------------------------------
    # Access
    # ------------------------------------------------------------------
    def get(self, book_id: str) -> Optional[BookEntry]:
        return self.books.get(book_id)

    def put(self, book_id: str, entry: BookEntry) -> None:
        """Registers a book in memory and in the persisted manifest."""
        entry.setdefault("cast_cache", {})
        self.books[book_id] = entry
        with self._lock:
            # save() fills in the record from the in-memory entry
            self._records.setdefault(book_id, {"added_at": time.time()})
        self.save()

    def all_entries(self) -> List[BookEntry]:
        return list(self.books.values())

    def list_books(self) -> List[BookMetadata]:
        """Metadata of every persisted book whose PDF still exists, newest first."""
        with self._lock:
            records = sorted(self._records.items(), key=lambda kv: kv[1].get("added_at", 0), reverse=True)
        out: List[BookMetadata] = []
        for book_id, rec in records:
            entry = self.books.get(book_id)
            if entry is not None:
                out.append(entry["metadata"])
                continue
            if not self._pdf_path(rec):
                continue
            try:
                out.append(BookMetadata(**rec["metadata"]))
            except Exception as e:
                logger.warning(f"Skipping malformed manifest entry {book_id}: {e}")
        return out

    def _pdf_path(self, rec: Dict[str, Any]) -> Optional[str]:
        file_name = os.path.basename(rec.get("file_name") or "")
        if not file_name:
            return None
        path = os.path.join(self.upload_dir, file_name)
        return path if os.path.isfile(path) else None

    def get_or_rehydrate(self, book_id: str) -> Optional[BookEntry]:
        """Returns the book from memory, else rebuilds it from the manifest, else ``None``.

        Never parses PDFs: an unknown id is simply not found.
        """
        entry = self.books.get(book_id)
        if entry is not None:
            return entry
        with self._lock:
            rec = self._records.get(book_id)
        if rec is None:
            return None
        pdf_path = self._pdf_path(rec)
        if pdf_path is None:
            return None
        try:
            chapters = [Chapter(**c) for c in rec.get("chapters", [])]
            entry = {
                "metadata": BookMetadata(**rec["metadata"]),
                "chapters": {ch.id: ch for ch in chapters},
                "file_path": pdf_path,
                "cast_cache": {},
            }
        except Exception as e:
            logger.warning(f"Could not rebuild book {book_id} from manifest: {e}")
            return None
        # setdefault: a concurrent request may have rebuilt it first
        return self.books.setdefault(book_id, entry)
