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
from typing import Any, Dict, List, Optional, Tuple

from app.models import BookMetadata, Chapter
from app.services import epub_ingest
from app.services.chapter_detector import KIND_FRONT, OLD_FRONT_TITLES
from app.services.epub_book import EPUB_VERSION, read_epub
from app.services.pdf_service import STRUCTURE_VERSION

logger = logging.getLogger("echo.store")

BookEntry = Dict[str, Any]
SETTLED_EPUB_VERSION = 10  # texts stored since this version are cut the same way by today's reader with tidy=False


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
            "structure_version": entry.get("structure_version", STRUCTURE_VERSION),
            "owner_id": entry.get("owner_id"),
            **({"epub_old_cut": True} if entry.get("epub_old_cut") else {}),
            **({"epub_version": entry.get("epub_version", EPUB_VERSION)} if entry["metadata"].format == "epub" else {}),
        }

    def save(self) -> None:
        """Writes the manifest atomically, refreshing records of books loaded in memory.

        Call after mutating an entry's metadata or chapters (e.g. refine-metadata).
        """
        with self._lock:
            for book_id, rec in self._records.items():
                entry = self.books.get(book_id)
                if entry is not None:
                    new = self._record_from_entry(entry, rec.get("added_at", time.time()))
                    if not new.get("owner_id"):
                        new["owner_id"] = rec.get("owner_id")  # never lose the owner
                    self._records[book_id] = new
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

    def owner_of(self, book_id: str) -> Optional[str]:
        """The account that owns the book, or ``None`` when unknown or unowned."""
        with self._lock:
            rec = self._records.get(book_id)
        entry = self.books.get(book_id)
        owner = (rec or {}).get("owner_id") or (entry or {}).get("owner_id")
        return owner or None

    def author_and_words(self, book_id: str) -> Tuple[Optional[str], Optional[int]]:
        """The book's author and the words of its real chapters (not its notes or index); None when unknown."""
        entry = self.books.get(book_id)
        if entry is not None:
            author, chapters = entry["metadata"].author, [(c.kind, c.word_count) for c in entry["chapters"].values()]
        else:
            with self._lock:
                rec = self._records.get(book_id) or {}
            author = (rec.get("metadata") or {}).get("author")
            chapters = [(c.get("kind", "chapter"), c.get("word_count")) for c in rec.get("chapters") or []]
        return author, sum(words or 0 for kind, words in chapters if kind == "chapter") or None

    def shelf_chapters(self, user_id: str) -> Dict[str, List[Dict[str, Any]]]:
        """Name, number, kind and length of every chapter of the reader's books, without opening the books."""
        with self._lock:
            records = {k: r.get("chapters") or [] for k, r in self._records.items() if r.get("owner_id") == user_id}
        out: Dict[str, List[Dict[str, Any]]] = {}
        for book_id, saved in records.items():
            entry = self.books.get(book_id)
            chapters = [c.model_dump() for c in entry["chapters"].values()] if entry is not None else saved
            out[book_id] = [{"id": c["id"], "title": c.get("title") or "", "chapter_number": c.get("chapter_number"),
                             "kind": c.get("kind") or "chapter", "word_count": c.get("word_count") or 0} for c in chapters if c.get("id")]
        return out

    def put(self, book_id: str, entry: BookEntry, owner_id: str) -> None:
        """Registers a book in memory and in the persisted manifest, owned by ``owner_id``."""
        entry["owner_id"] = owner_id
        entry.setdefault("cast_cache", {})
        entry.setdefault("structure_version", STRUCTURE_VERSION)
        self.books[book_id] = entry
        with self._lock:
            # save() fills in the record from the in-memory entry
            self._records.setdefault(book_id, {"added_at": time.time()})["owner_id"] = owner_id
        self.save()

    def all_entries(self) -> List[BookEntry]:
        return list(self.books.values())

    def list_books(self, user_id: str) -> List[BookMetadata]:
        """Metadata of the user's persisted books whose PDF still exists, newest first."""
        with self._lock:
            records = sorted(
                (kv for kv in self._records.items() if kv[1].get("owner_id") == user_id),
                key=lambda kv: kv[1].get("added_at", 0),
                reverse=True,
            )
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

        An unknown id is simply not found. A known book whose chapter list was
        made by an older detector is re-detected once (see ``_redetect``).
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
                "structure_version": rec.get("structure_version", 1),
                "owner_id": rec.get("owner_id"),
            }
            if entry["metadata"].format == "epub":
                entry["epub_version"] = rec.get("epub_version", 0)
                entry["epub_old_cut"] = bool(rec.get("epub_old_cut"))
        except Exception as e:
            logger.warning(f"Could not rebuild book {book_id} from manifest: {e}")
            return None
        if entry["metadata"].format == "epub":
            if entry["epub_version"] != EPUB_VERSION:
                entry = self._rebuild_epub(book_id, entry)
        elif entry["structure_version"] < STRUCTURE_VERSION:
            entry = self._redetect(book_id, entry)
        elif entry["metadata"].structure_method == "ai":
            entry = self._retry_rules(book_id, entry)
        self._rename_opening(book_id, entry)
        # setdefault: a concurrent request may have rebuilt it first
        stored = self.books.setdefault(book_id, entry)
        if stored is entry and entry.pop("_needs_save", False):
            self.save()
        return stored

    def _rename_opening(self, book_id: str, entry: BookEntry) -> None:
        """A book stored before parts got book names: its opening block "Front Matter" becomes "Contents" or
        "Title page". Only the name changes (and the title line of its cached text): no re-cutting, fixes kept."""
        for chapter in entry["chapters"].values():
            if chapter.kind != KIND_FRONT or chapter.title not in OLD_FRONT_TITLES:
                continue
            try:
                if entry["metadata"].format == "epub":
                    sections = read_epub(entry["file_path"]).sections
                    if not sections or sections[0].kind != KIND_FRONT:
                        continue
                    new = sections[0].title
                else:
                    new = self.pdf_service.opening_title_for(entry["file_path"], chapter.start_page, chapter.end_page)
            except Exception as e:
                logger.warning(f"Could not rename the opening part of {book_id}: {e}")
                continue
            self.docling_service.retitle_cached(book_id, chapter.id, chapter.title, new)
            chapter.title = new
            entry["_needs_save"] = True

    def _rebuild_epub(self, book_id: str, old: BookEntry) -> BookEntry:
        """Reads an EPUB stored by an older reader again: new texts, and new chapters when they changed."""
        old_meta: BookMetadata = old["metadata"]
        settled = old["epub_version"] >= SETTLED_EPUB_VERSION
        try:
            meta, chapters, texts = epub_ingest.build_book(old["file_path"], book_id, old_meta.filename)
            if settled:
                # Highlights, notes, reading places, summaries and voices belong to a chapter's place in the list:
                # when the tidier cut would move a chapter, this book keeps the cut it has.
                as_stored = epub_ingest.build_book(old["file_path"], book_id, old_meta.filename, tidy=False)
                if old.get("epub_old_cut") or as_stored[2] != texts:
                    meta, chapters, texts = as_stored
                    old["epub_old_cut"] = True
        except Exception as e:
            logger.warning(f"Could not re-read EPUB {book_id}; keeping the stored list: {e}")
            return old
        # Per-chapter summaries, spots and casts are keyed by chapter id: they stay only when every chapter's text is
        # unchanged (then the narration scripts carry over too); otherwise the book's caches are cleared.
        before = [self.docling_service.get_cached_markdown(book_id, ch.id) for ch in chapters]
        if not settled and (len(chapters) != len(old["chapters"]) or before != texts):
            removed = self.docling_service.purge_book(book_id)
            logger.info(f"Re-read EPUB {book_id}: {len(chapters)} sections, new text ({removed} cached files cleared).")
            old["cast_cache"] = {}
        else:
            for ch in chapters:
                prev = old["chapters"].get(ch.id)
                if prev is not None:
                    ch.clean_script = prev.clean_script
        # Same ids (numbered by order) either way: titles, kinds, numbers and word counts are always the new reader's.
        old["chapters"] = {ch.id: ch for ch in chapters}
        old_meta.total_pages, old_meta.total_chapters = meta.total_pages, meta.total_chapters
        if not settled:
            epub_ingest.write_texts(self.docling_service, book_id, chapters, texts, epub_path=old["file_path"])
        old["epub_version"] = EPUB_VERSION
        old["_needs_save"] = True
        return old

    def _retry_rules(self, book_id: str, old: BookEntry) -> BookEntry:
        """A book whose chapters came from Claude (the fallback when Echo's own rules found none at upload, e.g.
        a page read that failed) gets the rules once more: when they find the chapters (bookmarks or headings),
        the book is cut again with them, like a re-detection; otherwise Claude's chapters stay and are marked
        checked, so this runs once."""
        try:
            meta, chapters = self.pdf_service.extract_book(old["file_path"], old["metadata"].filename, book_id=book_id,
                                                           llm=None)
        except Exception as e:
            logger.warning(f"Could not retry chapter rules for {book_id}: {e}")
            meta, chapters = None, []
        if meta is None or meta.structure_method not in ("bookmarks", "headings", "contents") or len(chapters) < 2:
            old["metadata"] = old["metadata"].model_copy(update={"structure_method": "ai-checked"})
            old["_needs_save"] = True
            return old
        old_meta: BookMetadata = old["metadata"]
        meta = meta.model_copy(update={
            "title": old_meta.title, "subtitle": old_meta.subtitle, "author": old_meta.author,
            "genre": old_meta.genre, "description": old_meta.description, "details_checked": old_meta.details_checked,
        })
        removed = self.docling_service.purge_book(book_id)
        logger.info(f"Re-cut {book_id} with the chapter rules ({meta.structure_method}): {len(chapters)} sections, "
                    f"{removed} cached files cleared.")
        return {**old, "metadata": meta, "chapters": {ch.id: ch for ch in chapters}, "cast_cache": {},
                "_needs_save": True}

    def _redetect(self, book_id: str, old: BookEntry) -> BookEntry:
        """Rebuilds the chapter list of a book stored by an older version.

        The old chapter texts were cut at the old page ranges, so they are
        deleted. Title, author and the other refined details are kept.
        """
        old_meta: BookMetadata = old["metadata"]
        try:
            # No AI here: re-detecting is rare and has no user at hand (rules only).
            meta, chapters = self.pdf_service.extract_book(old["file_path"], old_meta.filename, book_id=book_id, llm=None)
        except Exception as e:
            logger.warning(f"Could not re-detect chapters of {book_id}; keeping the stored list: {e}")
            return old
        meta = meta.model_copy(update={
            "title": old_meta.title, "subtitle": old_meta.subtitle, "author": old_meta.author,
            "genre": old_meta.genre, "description": old_meta.description,
        })
        removed = self.docling_service.purge_book(book_id)
        logger.info(f"Re-detected chapters of {book_id}: {len(chapters)} sections ({removed} cached texts cleared).")
        return {
            "metadata": meta,
            "chapters": {ch.id: ch for ch in chapters},
            "file_path": old["file_path"],
            "cast_cache": {},
            "structure_version": STRUCTURE_VERSION,
            "owner_id": old.get("owner_id"),
            "_needs_save": True,
        }

    # ------------------------------------------------------------------
    # Removal
    # ------------------------------------------------------------------
    def delete(self, book_id: str) -> bool:
        """Removes a book from the library and deletes its PDF and cached chapter texts.

        Returns ``False`` when the id is unknown. Audio files are removed by the caller.
        """
        with self._lock:
            rec = self._records.pop(book_id, None)
            entry = self.books.pop(book_id, None)
        if rec is None and entry is None:
            return False
        self.save()

        upload_root = os.path.realpath(self.upload_dir) + os.sep
        candidates = {os.path.basename((rec or {}).get("file_name") or "")}
        if entry is not None:
            candidates.add(os.path.basename(entry.get("file_path") or ""))
        for name in filter(None, candidates):
            path = os.path.realpath(os.path.join(self.upload_dir, name))
            if path.startswith(upload_root) and os.path.isfile(path):
                try:
                    os.remove(path)
                except OSError as e:
                    logger.warning(f"Could not delete {path}: {e}")

        if self.docling_service is not None:
            self.docling_service.forget_book(book_id)
        logger.info(f"Deleted book {book_id} from the library.")
        return True
