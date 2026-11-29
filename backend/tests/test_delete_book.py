"""Removing a book from the library: store, Docling cache, audio files and the API."""
import hashlib
import json
import os

import pytest

from app import deps
from app.routers import books as books_router
from app.services.docling_service import DoclingService
from app.store import BookStore
from conftest import TEST_USER


def _meta_entry(upload_dir, book_id):
    from app.models import BookMetadata, Chapter

    path = upload_dir / f"{book_id}.pdf"
    path.write_bytes(b"%PDF-1.4 fake")
    meta = BookMetadata(book_id=book_id, filename="a.pdf", title="A Book", total_pages=3, total_chapters=1)
    ch = Chapter(
        id=f"{book_id}_ch_1", index=1, title="Chapter 1", start_page=1, end_page=3,
        word_count=10, estimated_listening_minutes=1.0, preview_text="p",
    )
    return {"metadata": meta, "chapters": {ch.id: ch}, "file_path": str(path)}


# ---------------------------------------------------------------------------
# DoclingService.forget_book
# ---------------------------------------------------------------------------
def test_forget_book_clears_cache_and_focus(tmp_path):
    svc = DoclingService(storage_dir=str(tmp_path))
    for name in ("b1_b1_ch_1.md", "b1_b1_ch_2.md", "b2_b2_ch_1.md"):
        (tmp_path / "docling_cache" / name).write_text("text", encoding="utf-8")
    svc._focus["b1"] = "b1_ch_1"

    svc.forget_book("b1")

    assert sorted(os.listdir(tmp_path / "docling_cache")) == ["b2_b2_ch_1.md"]
    assert "b1" not in svc._focus


def test_prefetch_stops_for_a_forgotten_book(tmp_path, monkeypatch):
    """A worker that is running when the book is deleted extracts nothing more."""
    svc = DoclingService(storage_dir=str(tmp_path))
    monkeypatch.setattr("app.services.docling_service.time.sleep", lambda s: None)
    calls = []

    def fake_enhance(**kwargs):
        calls.append(kwargs["chapter_id"])
        svc.forget_book("b1")  # the user deletes the book during the first chapter
        svc._write(svc._cache_path("b1", kwargs["chapter_id"]), "late text")

    monkeypatch.setattr(svc, "enhance_chapter", fake_enhance)
    chapters = [{"id": f"b1_ch_{i}", "start_page": i, "end_page": i, "title": f"C{i}"} for i in (1, 2, 3)]

    started = []
    monkeypatch.setattr(
        "app.services.docling_service.threading.Thread",
        lambda target, **kw: started.append(target) or type("T", (), {"start": lambda self: None})(),
    )
    svc._start_prefetch("b1", chapters, "x.pdf")
    started[0]()  # run the worker inline

    assert calls == ["b1_ch_1"]
    assert os.listdir(tmp_path / "docling_cache") == []  # the late write is cleaned up too


def test_reuploaded_book_prefetches_again(tmp_path, monkeypatch):
    svc = DoclingService(storage_dir=str(tmp_path))
    svc.forget_book("b1")
    started = []
    monkeypatch.setattr(
        "app.services.docling_service.threading.Thread",
        lambda target, **kw: started.append(target) or type("T", (), {"start": lambda self: None})(),
    )
    monkeypatch.setattr("app.services.docling_service.time.sleep", lambda s: None)
    calls = []
    monkeypatch.setattr(svc, "enhance_chapter", lambda **kw: calls.append(kw["chapter_id"]))

    svc._start_prefetch("b1", [{"id": "b1_ch_1", "start_page": 1, "end_page": 1}], "x.pdf")
    started[0]()

    assert calls == ["b1_ch_1"]


# ---------------------------------------------------------------------------
# BookStore.delete
# ---------------------------------------------------------------------------
class _NullDocling:
    def __init__(self):
        self.forgotten = []

    def forget_book(self, book_id):
        self.forgotten.append(book_id)


def test_store_delete_removes_record_pdf_and_cache(tmp_path):
    upload_dir = tmp_path / "storage" / "uploads"
    upload_dir.mkdir(parents=True)
    docling = _NullDocling()
    store = BookStore(None, docling, str(upload_dir))
    store.put("b1", _meta_entry(upload_dir, "b1"), "u")
    store.put("b2", _meta_entry(upload_dir, "b2"), "u")

    assert store.delete("b1") is True

    assert store.get("b1") is None
    assert [b.book_id for b in store.list_books("u")] == ["b2"]
    assert not (upload_dir / "b1.pdf").exists()
    assert (upload_dir / "b2.pdf").exists()
    assert docling.forgotten == ["b1"]
    manifest = json.loads((upload_dir.parent / "library.json").read_text(encoding="utf-8"))
    assert list(manifest) == ["b2"]
    # Survives a restart
    assert [b.book_id for b in BookStore(None, docling, str(upload_dir)).list_books("u")] == ["b2"]


def test_store_delete_works_for_a_book_not_loaded_in_memory(tmp_path):
    upload_dir = tmp_path / "storage" / "uploads"
    upload_dir.mkdir(parents=True)
    BookStore(None, _NullDocling(), str(upload_dir)).put("b1", _meta_entry(upload_dir, "b1"), "u")

    fresh = BookStore(None, _NullDocling(), str(upload_dir))
    assert fresh.delete("b1") is True
    assert fresh.list_books("u") == []
    assert not (upload_dir / "b1.pdf").exists()


def test_store_delete_unknown_book(tmp_path):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    store = BookStore(None, _NullDocling(), str(upload_dir))
    assert store.delete("nope") is False


def test_store_delete_never_touches_files_outside_uploads(tmp_path):
    upload_dir = tmp_path / "storage" / "uploads"
    upload_dir.mkdir(parents=True)
    outside = tmp_path / "storage" / "keep.pdf"
    outside.write_bytes(b"%PDF-")
    store = BookStore(None, _NullDocling(), str(upload_dir))
    store.put("b1", _meta_entry(upload_dir, "b1"), "u")
    store._records["b1"]["file_name"] = "../keep.pdf"

    store.delete("b1")

    assert outside.exists()


# ---------------------------------------------------------------------------
# DELETE /api/books/{book_id}
# ---------------------------------------------------------------------------
@pytest.fixture
def api_env(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    store = BookStore(deps.pdf_service, deps.docling_service, str(upload_dir))
    monkeypatch.setattr(deps, "store", store)
    monkeypatch.setattr(books_router, "store", store)
    monkeypatch.setattr(books_router, "UPLOAD_DIR", str(upload_dir))
    monkeypatch.setattr(books_router, "AUDIO_DIR", str(audio_dir))
    return upload_dir, audio_dir, store


def test_delete_endpoint_removes_uploaded_book(client, api_env, sample_pdf):
    upload_dir, audio_dir, store = api_env
    data = open(sample_pdf, "rb").read()
    assert client.post("/api/upload", files={"file": ("s.pdf", data, "application/pdf")}).status_code == 200
    book_id = hashlib.sha256(f"{TEST_USER.id}:{hashlib.sha256(data).hexdigest()}".encode()).hexdigest()[:16]
    (audio_dir / f"audio_{book_id}_{book_id}_ch_1_voice_abc.mp3").write_bytes(b"x")
    (audio_dir / "audio_otherbook_otherbook_ch_1_voice_abc.mp3").write_bytes(b"x")

    res = client.delete(f"/api/books/{book_id}")

    assert res.status_code == 204
    assert client.get("/api/books").json() == []
    assert client.get(f"/api/books/{book_id}").status_code == 404
    assert not (upload_dir / f"{book_id}.pdf").exists()
    assert os.listdir(audio_dir) == ["audio_otherbook_otherbook_ch_1_voice_abc.mp3"]


def test_delete_endpoint_unknown_book(client, api_env):
    assert client.delete("/api/books/0123456789abcdef").status_code == 404
