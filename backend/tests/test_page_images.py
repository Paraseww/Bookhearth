"""Front pages shown as real PDF page images: rendering, caching and the page route."""
import hashlib
import os

import pytest

from app import deps
from app.routers import books as books_router
from app.services.page_images import render_page_png
from app.store import BookStore


# ---------------------------------------------------------------------------
# render_page_png
# ---------------------------------------------------------------------------
def test_render_page_png_caches(sample_pdf, tmp_path):
    out_dir = tmp_path / "page_images"

    path = render_page_png(sample_pdf, page=1, width=800, out_dir=str(out_dir), book_id="b1")

    assert os.path.basename(path) == "b1_1_800.png"
    with open(path, "rb") as f:
        assert f.read(4) == b"\x89PNG"
    mtime = os.stat(path).st_mtime_ns

    again = render_page_png(sample_pdf, page=1, width=800, out_dir=str(out_dir), book_id="b1")

    assert again == path
    assert os.stat(path).st_mtime_ns == mtime  # served from the cache, not rendered again


def test_render_page_png_uses_requested_width(sample_pdf, tmp_path):
    from PIL import Image

    path = render_page_png(sample_pdf, page=2, width=1200, out_dir=str(tmp_path), book_id="b1")

    with Image.open(path) as img:
        assert abs(img.width - 1200) <= 1


@pytest.mark.parametrize("page", [0, 999])
def test_render_page_out_of_range(sample_pdf, tmp_path, page):
    out_dir = tmp_path / "page_images"
    with pytest.raises(ValueError):
        render_page_png(sample_pdf, page=page, width=800, out_dir=str(out_dir), book_id="b1")
    assert not out_dir.exists()  # nothing written for a bad page


# ---------------------------------------------------------------------------
# GET /api/books/{book_id}/pages/{page}.png
# ---------------------------------------------------------------------------
@pytest.fixture
def page_env(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    audio_dir = tmp_path / "audio"
    audio_dir.mkdir()
    pages_dir = tmp_path / "page_images"
    store = BookStore(deps.pdf_service, deps.docling_service, str(upload_dir))
    monkeypatch.setattr(deps, "store", store)
    monkeypatch.setattr(books_router, "store", store)
    monkeypatch.setattr(books_router, "UPLOAD_DIR", str(upload_dir))
    monkeypatch.setattr(books_router, "AUDIO_DIR", str(audio_dir))
    monkeypatch.setattr(books_router, "PAGE_IMAGES_DIR", str(pages_dir))
    return pages_dir


def _upload(client, sample_pdf):
    data = open(sample_pdf, "rb").read()
    assert client.post("/api/upload", files={"file": ("s.pdf", data, "application/pdf")}).status_code == 200
    return hashlib.sha256(data).hexdigest()[:16]


def test_page_route_ok(client, page_env, sample_pdf):
    book_id = _upload(client, sample_pdf)

    res = client.get(f"/api/books/{book_id}/pages/1.png")

    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    assert res.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert res.content[:4] == b"\x89PNG"
    assert os.listdir(page_env) == [f"{book_id}_1_1200.png"]  # default width


def test_page_route_bad_width_and_page(client, page_env, sample_pdf):
    book_id = _upload(client, sample_pdf)

    assert client.get(f"/api/books/{book_id}/pages/1.png?width=999").status_code == 400
    assert client.get(f"/api/books/{book_id}/pages/999.png").status_code == 404
    assert client.get(f"/api/books/{book_id}/pages/0.png").status_code == 404
    assert client.get("/api/books/0123456789abcdef/pages/1.png").status_code == 404


def test_page_route_damaged_pdf(client, page_env, sample_pdf):
    book_id = _upload(client, sample_pdf)
    pdf_path = deps.store.get(book_id)["file_path"]
    with open(pdf_path, "wb") as f:
        f.write(b"%PDF-1.4 not really a pdf")

    res = client.get(f"/api/books/{book_id}/pages/1.png")

    assert res.status_code == 404
    assert res.json()["detail"] == "Could not render this page"


def test_delete_removes_page_images(client, page_env, sample_pdf):
    book_id = _upload(client, sample_pdf)
    assert client.get(f"/api/books/{book_id}/pages/1.png").status_code == 200
    page_env.joinpath("otherbook_1_1200.png").write_bytes(b"x")

    assert client.delete(f"/api/books/{book_id}").status_code == 204

    assert os.listdir(page_env) == ["otherbook_1_1200.png"]
