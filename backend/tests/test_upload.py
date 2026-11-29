import hashlib
import os

import pytest

from app import config, deps
from app.routers import books as books_router
from app.store import BookStore
from conftest import TEST_USER


@pytest.fixture
def upload_env(tmp_path, monkeypatch):
    """A fresh store and upload dir so uploads never touch the shared session store."""
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    store = BookStore(deps.pdf_service, deps.docling_service, str(upload_dir))
    monkeypatch.setattr(deps, "store", store)
    monkeypatch.setattr(books_router, "store", store)
    monkeypatch.setattr(books_router, "UPLOAD_DIR", str(upload_dir))
    return upload_dir, store


def _post(client, name, content):
    return client.post("/api/upload", files={"file": (name, content, "application/pdf")})


def _files(upload_dir):
    return sorted(os.listdir(upload_dir))


def _other_pdf(path):
    import pymupdf

    doc = pymupdf.open()
    doc.new_page().insert_text((50, 72), "A completely different book", fontsize=18)
    doc.save(str(path))
    doc.close()
    return path.read_bytes()


def test_traversal_filename_is_stored_by_hash_only(client, upload_env, sample_pdf):
    upload_dir, _ = upload_env
    data = open(sample_pdf, "rb").read()
    res = _post(client, "../../evil.pdf", data)
    assert res.status_code == 200, res.text
    body = res.json()
    book_id = hashlib.sha256(f"{TEST_USER.id}:{hashlib.sha256(data).hexdigest()}".encode()).hexdigest()[:16]
    assert body["success"] is True
    assert body["book"]["book_id"] == book_id
    assert body["book"]["filename"] == "evil.pdf"
    assert len(body["chapters"]) == 3
    assert _files(upload_dir) == [f"{book_id}.pdf"]
    assert not os.path.exists(os.path.join(os.path.dirname(os.path.dirname(upload_dir)), "evil.pdf"))


def test_non_pdf_body_rejected(client, upload_env):
    upload_dir, _ = upload_env
    res = _post(client, "notes.pdf", b"hello, I am not a PDF")
    assert res.status_code == 400
    assert res.json()["detail"] == "File is not a PDF"
    assert _files(upload_dir) == []


def test_wrong_extension_rejected(client, upload_env, sample_pdf):
    upload_dir, _ = upload_env
    res = _post(client, "book.txt", open(sample_pdf, "rb").read())
    assert res.status_code == 400
    assert "detail" in res.json()
    assert _files(upload_dir) == []


def test_oversized_upload_rejected(client, upload_env, sample_pdf, monkeypatch):
    upload_dir, _ = upload_env
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 100)
    res = _post(client, "big.pdf", open(sample_pdf, "rb").read())
    assert res.status_code == 413
    assert "detail" in res.json()
    assert _files(upload_dir) == []


def test_same_content_twice_is_deduplicated(client, upload_env, sample_pdf, monkeypatch):
    upload_dir, _ = upload_env
    data = open(sample_pdf, "rb").read()
    first = _post(client, "one.pdf", data).json()

    calls = []
    monkeypatch.setattr(deps.pdf_service, "extract_book", lambda *a, **k: calls.append(1))
    second = _post(client, "two.pdf", data).json()

    assert first["book"]["book_id"] == second["book"]["book_id"]
    assert calls == []
    assert len(_files(upload_dir)) == 1


def test_same_filename_different_content_gets_different_ids(client, upload_env, sample_pdf, tmp_path):
    upload_dir, _ = upload_env
    a = _post(client, "book.pdf", open(sample_pdf, "rb").read()).json()
    b = _post(client, "book.pdf", _other_pdf(tmp_path / "other.pdf")).json()
    assert a["book"]["book_id"] != b["book"]["book_id"]
    assert len(_files(upload_dir)) == 2


def test_parse_failure_leaves_no_file(client, upload_env, sample_pdf, monkeypatch):
    upload_dir, store = upload_env

    def _boom(*args, **kwargs):
        raise RuntimeError("secret internal path C:/x/y")

    monkeypatch.setattr(deps.pdf_service, "extract_book", _boom)
    res = _post(client, "book.pdf", open(sample_pdf, "rb").read())
    assert res.status_code == 500
    assert "secret" not in res.json()["detail"]
    assert _files(upload_dir) == []
    assert store.list_books("u") == []


def test_upload_works_when_docling_parse_is_blocked(client, upload_env, sample_pdf, monkeypatch):
    def _blocked(path):
        raise ImportError("DLL load failed while importing pdf_parsers: An Application Control policy has blocked this file.")

    monkeypatch.setattr(deps.pdf_service, "_open_docling_source", _blocked)
    res = _post(client, "book.pdf", open(sample_pdf, "rb").read())
    assert res.status_code == 200, res.text
    book_id = res.json()["book"]["book_id"]
    chapter_id = res.json()["chapters"][1]["id"]

    # Layout enhancement degrades to plain text instead of a 500 (conftest disables Docling).
    res = client.post(f"/api/books/{book_id}/chapters/{chapter_id}/enhance-layout")
    assert res.status_code == 200, res.text
    assert "Cosmic Journey" in res.json()["enhanced_layout_text"]


def test_library_listing_and_restart(client, upload_env, sample_pdf, monkeypatch):
    upload_dir, _ = upload_env
    res = _post(client, "My_Book.pdf", open(sample_pdf, "rb").read())
    book_id = res.json()["book"]["book_id"]

    listing = client.get("/api/books")
    assert listing.status_code == 200
    assert [b["book_id"] for b in listing.json()] == [book_id]

    # Simulate a server restart: a new store built from the manifest on disk.
    restarted = BookStore(deps.pdf_service, deps.docling_service, str(upload_dir))
    monkeypatch.setattr(deps, "store", restarted)
    monkeypatch.setattr(books_router, "store", restarted)
    monkeypatch.setattr(deps.pdf_service, "extract_book", lambda *a, **k: pytest.fail("must not re-parse"))

    got = client.get(f"/api/books/{book_id}")
    assert got.status_code == 200
    body = got.json()
    assert body["book"]["book_id"] == book_id
    assert len(body["chapters"]) == 3
    assert [b["book_id"] for b in client.get("/api/books").json()] == [book_id]
