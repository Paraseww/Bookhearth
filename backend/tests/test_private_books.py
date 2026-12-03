"""Every book belongs to one account; everyone else gets 404."""
import hashlib
import json
import os

import pytest

from app import deps
from app.main import app
from app.routers import audio as audio_router
from app.routers import books as books_router
from app.store import BookStore


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    """A fresh store, upload dir and audio dir, so tests never touch the shared ones."""
    upload_dir, audio_dir = tmp_path / "uploads", tmp_path / "audio"
    upload_dir.mkdir()
    audio_dir.mkdir()
    store = BookStore(deps.pdf_service, deps.docling_service, str(upload_dir))
    monkeypatch.setattr(deps, "store", store)
    monkeypatch.setattr(books_router, "store", store)
    monkeypatch.setattr(books_router, "UPLOAD_DIR", str(upload_dir))
    monkeypatch.setattr(books_router, "AUDIO_DIR", str(audio_dir))
    monkeypatch.setattr(audio_router, "AUDIO_DIR", str(audio_dir))
    return store, upload_dir, audio_dir


def _upload(c, pdf_path):
    data = open(pdf_path, "rb").read()
    res = c.post("/api/upload", files={"file": ("b.pdf", data, "application/pdf")})
    assert res.status_code == 200, res.text
    return res.json(), hashlib.sha256(data).hexdigest()


def _me(c):
    return c.get("/api/auth/me").json()["id"]


def test_signed_out_gets_401(shelf):
    from fastapi.testclient import TestClient

    with TestClient(app) as c:
        assert c.get("/api/books").status_code == 401
        assert c.post("/api/upload", files={"file": ("b.pdf", b"%PDF-", "application/pdf")}).status_code == 401
        assert c.get("/api/books/0123456789abcdef").status_code == 401
        assert c.get("/api/audio/audio_0123456789abcdef_c_v_k.mp3").status_code == 401


def test_bookshelves_are_separate(shelf, user_client, sample_pdf):
    a, b = user_client("a@example.com"), user_client("b@example.com")
    body, _ = _upload(a, sample_pdf)
    assert [x["book_id"] for x in a.get("/api/books").json()] == [body["book"]["book_id"]]
    assert b.get("/api/books").json() == []


def test_same_pdf_two_people_two_books(shelf, user_client, sample_pdf):
    a, b = user_client("a@example.com"), user_client("b@example.com")
    first, pdf_hex = _upload(a, sample_pdf)
    again, _ = _upload(a, sample_pdf)
    other, _ = _upload(b, sample_pdf)
    assert again["book"]["book_id"] == first["book"]["book_id"]
    assert other["book"]["book_id"] != first["book"]["book_id"]
    expected = hashlib.sha256(f"{_me(a)}:{pdf_hex}".encode()).hexdigest()[:16]
    assert first["book"]["book_id"] == expected


def test_every_book_route_hides_others_books(shelf, user_client, sample_pdf):
    a, b = user_client("a@example.com"), user_client("b@example.com")
    body, _ = _upload(a, sample_pdf)
    book_id, chapter_id = body["book"]["book_id"], body["chapters"][0]["id"]
    swept = 0
    # Newer FastAPI wraps included routers in app.routes, so the flat route table is the OpenAPI one.
    for path, operations in app.openapi()["paths"].items():
        if "{book_id}" not in path:
            continue
        for method in sorted(m.upper() for m in operations if m.upper() not in ("HEAD", "OPTIONS")):
            url = path.replace("{book_id}", book_id).replace("{chapter_id}", chapter_id)
            url = url.replace("{fix_id}", "x").replace("{filename}", "x").replace("{name}", "x")
            assert "{" not in url, url
            res = b.request(method, url, json={})
            assert res.status_code == 404, f"{method} {path}: {res.status_code} {res.text}"
            assert res.json()["detail"] == "Book not found", f"{method} {path}"
            swept += 1
    assert swept >= 15


def test_b_cannot_delete_a_book(shelf, user_client, sample_pdf):
    a, b = user_client("a@example.com"), user_client("b@example.com")
    body, _ = _upload(a, sample_pdf)
    book_id = body["book"]["book_id"]
    assert b.delete(f"/api/books/{book_id}").status_code == 404
    assert a.get(f"/api/books/{book_id}").status_code == 200
    assert a.delete(f"/api/books/{book_id}").status_code == 204


def test_audio_is_private(shelf, user_client, sample_pdf):
    _, _, audio_dir = shelf
    a, b = user_client("a@example.com"), user_client("b@example.com")
    book_id = _upload(a, sample_pdf)[0]["book"]["book_id"]
    names = [f"audio_{book_id}_c_v_k.mp3", f"audio_cinematic_{book_id}_c_k.mp3"]
    for name in names:
        (audio_dir / name).write_bytes(b"mp3")
        assert a.get(f"/api/audio/{name}").status_code == 200
        assert b.get(f"/api/audio/{name}").status_code == 404
    for odd in ("audio_.mp3", "nothex.mp3", "audio_cinematic_.mp3"):
        (audio_dir / odd).write_bytes(b"x")
        assert a.get(f"/api/audio/{odd}").status_code == 404


def test_owner_survives_save_and_reload(shelf, user_client, sample_pdf):
    store, upload_dir, _ = shelf
    a = user_client("a@example.com")
    book_id = _upload(a, sample_pdf)[0]["book"]["book_id"]
    store.save()
    assert json.load(open(store.manifest_path))[book_id]["owner_id"] == _me(a)
    fresh = BookStore(deps.pdf_service, deps.docling_service, str(upload_dir))
    assert fresh.owner_of(book_id) == _me(a)
    fresh.get_or_rehydrate(book_id)
    fresh.save()
    assert BookStore(deps.pdf_service, deps.docling_service, str(upload_dir)).owner_of(book_id) == _me(a)
    assert fresh.books[book_id]["owner_id"] == _me(a)


def test_first_user_claims_old_books_once(shelf, user_client, sample_pdf):
    store, upload_dir, _ = shelf
    a = user_client("a@example.com")
    book_id = _upload(a, sample_pdf)[0]["book"]["book_id"]
    manifest = json.load(open(store.manifest_path))
    del manifest[book_id]["owner_id"]
    json.dump(manifest, open(store.manifest_path, "w"))
    old = BookStore(deps.pdf_service, deps.docling_service, str(upload_dir))
    assert old.owner_of(book_id) is None
    assert old.claim_unowned("first") == 1
    assert old.owner_of(book_id) == "first"
    assert old.claim_unowned("second") == 0
    assert old.owner_of(book_id) == "first"
    assert BookStore(deps.pdf_service, deps.docling_service, str(upload_dir)).owner_of(book_id) == "first"


def test_sign_in_hook_claims_only_for_first_user(shelf, monkeypatch):
    from app.accounts import User
    from app.routers import auth as auth_router

    store, _, _ = shelf
    calls = []
    monkeypatch.setattr(store, "claim_unowned", lambda uid: calls.append(uid) or 0)

    class _Accounts:
        def first_user_id(self):
            return "u1"

    monkeypatch.setattr(deps, "accounts", _Accounts())
    for uid in ("u2", "u1"):
        auth_router.on_sign_in(User(id=uid, google_sub="s", email="e", name="n", picture="", email_verified=True))
    assert calls == ["u1"]


def test_legacy_book_dedupe(shelf, user_client, sample_pdf):
    store, _, _ = shelf
    a = user_client("a@example.com")
    first, pdf_hex = _upload(a, sample_pdf)
    entry = store.books[first["book"]["book_id"]]
    legacy_id = pdf_hex[:16]
    legacy_meta = entry["metadata"].model_copy(update={"book_id": legacy_id})
    store.put(legacy_id, {**entry, "metadata": legacy_meta}, _me(a))
    again, _ = _upload(a, sample_pdf)
    assert again["book"]["book_id"] == legacy_id


def test_delete_removes_cinematic_audio(shelf, user_client, sample_pdf):
    _, _, audio_dir = shelf
    a = user_client("a@example.com")
    book_id = _upload(a, sample_pdf)[0]["book"]["book_id"]
    (audio_dir / f"audio_{book_id}_c_v_k.mp3").write_bytes(b"x")
    (audio_dir / f"audio_cinematic_{book_id}_c_k.mp3").write_bytes(b"x")
    (audio_dir / "audio_cinematic_0123456789abcdef_c_k.mp3").write_bytes(b"x")
    assert a.delete(f"/api/books/{book_id}").status_code == 204
    assert os.listdir(audio_dir) == ["audio_cinematic_0123456789abcdef_c_k.mp3"]
