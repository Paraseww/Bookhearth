import json
import os

import pytest

from app.models import BookMetadata, Chapter
from app.store import BookStore


class _SpyPDFService:
    def __init__(self):
        self.calls = []

    def extract_book(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        raise AssertionError("the store must never parse PDFs")


@pytest.fixture
def dirs(tmp_path):
    upload_dir = tmp_path / "storage" / "uploads"
    upload_dir.mkdir(parents=True)
    return upload_dir


def _entry(upload_dir, book_id, title="A Book"):
    path = upload_dir / f"{book_id}.pdf"
    path.write_bytes(b"%PDF-1.4 fake")
    meta = BookMetadata(book_id=book_id, filename="a.pdf", title=title, total_pages=3, total_chapters=1)
    ch = Chapter(
        id=f"{book_id}_ch_1", index=1, title="Chapter 1", start_page=1, end_page=3,
        word_count=840, estimated_listening_minutes=5.6, preview_text="p",
        enhanced_layout_text="big layout text that must not be persisted",
    )
    return {"metadata": meta, "chapters": {ch.id: ch}, "file_path": str(path)}


def test_manifest_round_trip(dirs):
    spy = _SpyPDFService()
    store = BookStore(spy, None, str(dirs))
    store.put("b1", _entry(dirs, "b1"), "u")

    manifest = dirs.parent / "library.json"
    assert manifest.exists()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["b1"]["file_name"] == "b1.pdf"
    assert "enhanced_layout_text" not in data["b1"]["chapters"][0]

    fresh = BookStore(spy, None, str(dirs))
    entry = fresh.get_or_rehydrate("b1")
    assert entry is not None
    assert entry["metadata"].title == "A Book"
    assert list(entry["chapters"]) == ["b1_ch_1"]
    assert entry["file_path"] == os.path.join(str(dirs), "b1.pdf")
    assert entry["cast_cache"] == {}
    assert fresh.get_or_rehydrate("b1") is entry
    assert spy.calls == []


def test_unknown_id_does_not_parse(dirs):
    spy = _SpyPDFService()
    (dirs / "stray.pdf").write_bytes(b"%PDF-1.4")
    store = BookStore(spy, None, str(dirs))
    assert store.get_or_rehydrate("nope") is None
    assert spy.calls == []


def test_missing_pdf_is_not_rehydrated_or_listed(dirs):
    store = BookStore(_SpyPDFService(), None, str(dirs))
    store.put("b1", _entry(dirs, "b1"), "u")
    os.remove(dirs / "b1.pdf")

    fresh = BookStore(_SpyPDFService(), None, str(dirs))
    assert fresh.get_or_rehydrate("b1") is None
    assert fresh.list_books("u") == []


def test_list_books_newest_first_and_save_persists_mutation(dirs):
    store = BookStore(_SpyPDFService(), None, str(dirs))
    store.put("new", _entry(dirs, "new", title="New"), "u")
    store.put("old", _entry(dirs, "old", title="Old"), "u")
    store._records["new"]["added_at"] = 200.0
    store._records["old"]["added_at"] = 100.0
    assert [m.book_id for m in store.list_books("u")] == ["new", "old"]

    store.get("old")["metadata"].title = "Refined"
    store.save()
    fresh = BookStore(_SpyPDFService(), None, str(dirs))
    assert [m.title for m in fresh.list_books("u")] == ["New", "Refined"]


def test_corrupt_manifest_is_ignored(dirs):
    (dirs.parent / "library.json").write_text("{not json", encoding="utf-8")
    store = BookStore(_SpyPDFService(), None, str(dirs))
    assert store.list_books("u") == []
    store.put("b1", _entry(dirs, "b1"), "u")
    assert [m.book_id for m in BookStore(_SpyPDFService(), None, str(dirs)).list_books("u")] == ["b1"]
