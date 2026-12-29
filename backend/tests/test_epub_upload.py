import os
from unittest.mock import patch

import pytest

from app import deps
from app.config import UPLOAD_DIR
from app.services.docling_service import DoclingService
from app.services.epub_book import EPUB_VERSION
from tests.epub_samples import make_epub

NS = 'xmlns="http://www.w3.org/1999/xhtml"'


def page(body):
    return f'<?xml version="1.0"?><html {NS}><head></head><body>{body}</body></html>'


FILES = {
    "c1.xhtml": page("<h1>One</h1><p>alpha beta gamma</p>"),
    "c2.xhtml": page("<h1>Two</h1><p>delta epsilon</p>"),
}


def build(tmp_path, name="b.epub", **kw):
    kw.setdefault("files", FILES)
    kw.setdefault("spine", list(kw["files"]))
    return make_epub(tmp_path / name, **kw)


def upload(c, path, name="book.epub"):
    with open(path, "rb") as f:
        return c.post("/api/upload", files={"file": (name, f, "application/epub+zip")})


@pytest.fixture
def started():
    with patch.object(deps.book_details, "start") as start:
        yield start


@pytest.fixture
def cleanup():
    ids = []
    yield ids
    for i in ids:
        deps.store.delete(i)


def test_upload_epub_end_to_end(user_client, tmp_path, started, cleanup):
    c = user_client("epub1@example.com")
    r = upload(c, build(tmp_path, title="My Book"))
    assert r.status_code == 200, r.text
    body = r.json()
    book = body["book"]
    cleanup.append(book["book_id"])
    assert book["format"] == "epub" and book["author"] == "Jane Doe" and book["title"] == "My Book"
    assert book["details_checked"] is True and book["total_pages"] == 2
    ids = [ch["id"] for ch in body["chapters"]]
    assert ids == [f"{book['book_id']}_ch_1", f"{book['book_id']}_ch_2"]
    assert [ch["extraction_status"] for ch in body["chapters"]] == ["ready", "ready"]
    got = c.get(f"/api/books/{book['book_id']}/chapters/{ids[0]}").json()
    assert got["enhanced_layout_text"] == "## One\n\nalpha beta gamma"
    assert got["html_blocks"] == ["<h2>One</h2>", "<p>alpha beta gamma</p>"]  # the book's own HTML, cleaned
    assert got["extraction_status"] == "ready" and got["start_page"] == got["end_page"] == 1
    assert os.path.isfile(os.path.join(UPLOAD_DIR, f"{book['book_id']}.epub"))
    started.assert_not_called()


def test_upload_epub_without_author_starts_cover_read(user_client, tmp_path, started, cleanup):
    c = user_client("epub2@example.com")
    r = upload(c, build(tmp_path, creators=()))
    book = r.json()["book"]
    cleanup.append(book["book_id"])
    assert book["author"] == "Unknown" and book["details_checked"] is False
    started.assert_called_once_with(book["book_id"])


def test_drm_epub_rejected_with_message(user_client, tmp_path, started):
    enc = (b'<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
           b'<EncryptedData xmlns="http://www.w3.org/2001/04/xmlenc#"><EncryptionMethod Algorithm="http://www.w3.org/2001/04/xmlenc#aes128-cbc"/>'
           b'<CipherData><CipherReference URI="OEBPS/c1.xhtml"/></CipherData></EncryptedData></encryption>')
    path = build(tmp_path, extra={"META-INF/encryption.xml": enc})
    r = upload(user_client("epub3@example.com"), path, name="d.epub")
    assert r.status_code == 400
    assert r.json()["detail"] == "This EPUB is copy-protected (DRM), so Bookhearth can't read it."


def test_failed_epub_upload_leaves_nothing(user_client, tmp_path, started):
    before = set(os.listdir(UPLOAD_DIR)) if os.path.isdir(UPLOAD_DIR) else set()
    records = dict(deps.store._records)
    bad = tmp_path / "bad.epub"
    bad.write_bytes(b"PK\x03\x04 not really a zip")
    r = upload(user_client("epub4@example.com"), bad)
    assert r.status_code == 400 and r.json()["detail"] == "This file is not a readable EPUB."
    r = upload(user_client("epub4@example.com"), build(tmp_path, files={"c.xhtml": page("<p> </p>")}))
    assert r.status_code == 400 and r.json()["detail"] == "This EPUB has no text Bookhearth can read."
    assert set(os.listdir(UPLOAD_DIR)) == before
    assert deps.store._records == records


def _cache_files(prefix):
    return [n for n in os.listdir(deps.docling_service.cache_dir) if n.startswith(prefix)]


def test_unexpected_failure_after_texts_is_500_and_cleans_up(user_client, tmp_path, started):
    c = user_client("epub13@example.com")
    before = set(os.listdir(UPLOAD_DIR))
    records = dict(deps.store._records)
    seen = []
    real_write = deps.docling_service._write
    with patch.object(deps.store, "put", side_effect=OSError("disk full")):
        with patch.object(DoclingService, "_write", staticmethod(lambda p, t: (seen.append(p), real_write(p, t))[1])):
            r = upload(c, build(tmp_path))
    assert r.status_code == 500
    assert seen  # texts were written before the failure
    assert set(os.listdir(UPLOAD_DIR)) == before
    assert deps.store._records == records
    assert not [n for n in _cache_files("") if os.path.join(deps.docling_service.cache_dir, n) in seen]


def test_rebuild_removes_fixes_file(user_client, tmp_path, started, cleanup):
    c = user_client("epub14@example.com")
    bid, ids = _first(c, tmp_path)
    cleanup.append(bid)
    fixes = deps.docling_service._fixes_path(bid, ids[0])
    with open(fixes, "w") as f:
        f.write("{}")
    deps.store._records[bid]["epub_version"] = 0
    deps.store.books.pop(bid)
    deps.store.get_or_rehydrate(bid)
    assert not os.path.exists(fixes)


def test_chapter_count_change_purges_caches(user_client, tmp_path, started, cleanup):
    c = user_client("epub15@example.com")
    bid, ids = _first(c, tmp_path)
    cleanup.append(bid)
    stray = os.path.join(deps.docling_service.cache_dir, f"{bid}_ch_9.guide.json")
    with open(stray, "w") as f:
        f.write("{}")
    rec = deps.store._records[bid]
    rec["epub_version"] = 0
    rec["chapters"] = rec["chapters"][:1]
    deps.store.books.pop(bid)
    deps.store.get_or_rehydrate(bid)
    assert not os.path.exists(stray)


def test_epub_with_wrong_header_rejected(user_client, tmp_path, started):
    bad = tmp_path / "x.epub"
    bad.write_bytes(b"hello world")
    r = upload(user_client("epub5@example.com"), bad)
    assert r.status_code == 400 and r.json()["detail"] == "This file is not a readable EPUB."


def test_other_extension_rejected(user_client, tmp_path):
    f = tmp_path / "a.mobi"
    f.write_bytes(b"x")
    r = upload(user_client("epub6@example.com"), f, name="a.mobi")
    assert r.status_code == 400 and r.json()["detail"] == "Bookhearth reads PDF and EPUB files."


def test_same_epub_twice_same_book(user_client, tmp_path, started, cleanup):
    c = user_client("epub7@example.com")
    path = build(tmp_path)
    a = upload(c, path).json()["book"]["book_id"]
    cleanup.append(a)
    assert upload(c, path).json()["book"]["book_id"] == a


def _first(c, tmp_path):
    book = upload(c, build(tmp_path)).json()
    return book["book"]["book_id"], [ch["id"] for ch in book["chapters"]]


def test_missing_cache_rebuilt_from_epub(user_client, tmp_path, started, cleanup):
    c = user_client("epub8@example.com")
    bid, ids = _first(c, tmp_path)
    cleanup.append(bid)
    cache = deps.docling_service._cache_path(bid, ids[1])
    os.remove(cache)
    with patch.object(DoclingService, "enhance_chapter", side_effect=AssertionError("docling used")):
        got = c.get(f"/api/books/{bid}/chapters/{ids[1]}").json()
        assert got["enhanced_layout_text"] == "## Two\n\ndelta epsilon"
        os.remove(cache)
        deps._extract_step(bid, ids[1])
    assert os.path.isfile(cache)


def test_epub_version_bump_rebuilds_text(user_client, tmp_path, started, cleanup):
    c = user_client("epub9@example.com")
    bid, ids = _first(c, tmp_path)
    cleanup.append(bid)
    cache = deps.docling_service._cache_path(bid, ids[0])
    with open(cache, "w") as f:
        f.write("stale")
    deps.store._records[bid]["epub_version"] = 0
    deps.store.books.pop(bid)
    entry = deps.store.get_or_rehydrate(bid)
    assert entry["epub_version"] == EPUB_VERSION and len(entry["chapters"]) == 2
    assert deps.docling_service.get_cached_markdown(bid, ids[0]) == "## One\n\nalpha beta gamma"
    assert deps.store._records[bid]["epub_version"] == EPUB_VERSION


def test_epub_version_bump_refreshes_chapter_details_when_the_count_is_unchanged(user_client, tmp_path, started, cleanup):
    c = user_client("epub9b@example.com")
    bid, ids = _first(c, tmp_path)
    cleanup.append(bid)
    rec = deps.store._records[bid]
    rec["epub_version"] = 0
    rec["chapters"][0].update(title="Old name", kind="front", chapter_number=None, word_count=1)
    deps.store.books.pop(bid)
    ch = deps.store.get_or_rehydrate(bid)["chapters"][ids[0]]
    assert (ch.title, ch.kind, ch.chapter_number, ch.word_count) == ("One", "chapter", 1, 5)


def _guide_file(bid, ch_id):
    return os.path.join(deps.docling_service.cache_dir, f"{bid}_{ch_id}.guide.json")


def test_rebuild_with_new_text_drops_old_summaries(user_client, tmp_path, started, cleanup):
    c = user_client("epub9c@example.com")
    bid, ids = _first(c, tmp_path)
    cleanup.append(bid)
    with open(_guide_file(bid, ids[0]), "w") as f:
        f.write("{}")
    with open(deps.docling_service._cache_path(bid, ids[0]), "w") as f:
        f.write("text made by the older reader")
    deps.store._records[bid]["epub_version"] = 0
    deps.store.books.pop(bid)
    deps.store.get_or_rehydrate(bid)
    assert not os.path.exists(_guide_file(bid, ids[0]))
    assert deps.docling_service.get_cached_markdown(bid, ids[0]) == "## One\n\nalpha beta gamma"


def test_rebuild_with_the_same_text_keeps_summaries_and_scripts(user_client, tmp_path, started, cleanup):
    c = user_client("epub9d@example.com")
    bid, ids = _first(c, tmp_path)
    cleanup.append(bid)
    with open(_guide_file(bid, ids[0]), "w") as f:
        f.write("{}")
    rec = deps.store._records[bid]
    rec["chapters"][0]["clean_script"] = "A tidy script."
    rec["epub_version"] = 0
    deps.store.books.pop(bid)
    entry = deps.store.get_or_rehydrate(bid)
    assert os.path.exists(_guide_file(bid, ids[0]))
    assert entry["chapters"][ids[0]].clean_script == "A tidy script."


def test_epub_version_bump_with_changed_chapter_count_replaces_chapters(user_client, tmp_path, started, cleanup):
    c = user_client("epub10@example.com")
    bid, ids = _first(c, tmp_path)
    cleanup.append(bid)
    rec = deps.store._records[bid]
    rec["epub_version"] = 0
    rec["chapters"] = rec["chapters"][:1]
    deps.store.books.pop(bid)
    entry = deps.store.get_or_rehydrate(bid)
    assert len(entry["chapters"]) == 2
    assert entry["metadata"].total_pages == 2
    assert deps.docling_service.get_cached_markdown(bid, ids[1]) == "## Two\n\ndelta epsilon"


def test_delete_epub_book_removes_file(user_client, tmp_path, started):
    c = user_client("epub11@example.com")
    bid, ids = _first(c, tmp_path)
    path = os.path.join(UPLOAD_DIR, f"{bid}.epub")
    assert os.path.isfile(path)
    assert c.delete(f"/api/books/{bid}").status_code == 204
    assert not os.path.exists(path)
    assert not os.path.exists(deps.docling_service._cache_path(bid, ids[0]))


def test_old_record_without_format_is_pdf(client, sample_pdf, books_db):
    with open(sample_pdf, "rb") as f:
        r = client.post("/api/upload", files={"file": ("s.pdf", f, "application/pdf")})
    bid = r.json()["book"]["book_id"]
    try:
        assert r.json()["book"]["format"] == "pdf"
        rec = deps.store._records[bid]
        assert "epub_version" not in rec
        rec["metadata"].pop("format", None)
        deps.store.books.pop(bid)
        entry = deps.store.get_or_rehydrate(bid)
        assert entry["metadata"].format == "pdf" and "epub_version" not in entry
    finally:
        deps.store.delete(bid)


def test_cover_text_for_epub_details(tmp_path):
    from app.services import epub_ingest

    words = " ".join(f"w{i}" for i in range(2000))
    path = build(tmp_path, files={"c1.xhtml": page(f"<h1>One</h1><p>{words}</p>")})
    text = epub_ingest.cover_text(path)
    assert len(text.split()) == 1500
    assert text.startswith("## One w0")


def test_book_details_reads_epub_cover(user_client, tmp_path, started, cleanup):
    c = user_client("epub12@example.com")
    path = build(tmp_path, creators=())
    bid = upload(c, path).json()["book"]["book_id"]
    cleanup.append(bid)
    seen = {}

    class Fake:
        def refine_book_metadata(self, cover, default_title, default_author):
            seen["cover"] = cover
            return {"ai_enhanced": True, "author": "Found Author"}

    details = deps.book_details.__class__(deps.store, deps.pdf_service, lambda _id: Fake())
    assert details.fill(bid) is True
    assert "alpha beta gamma" in seen["cover"]
    assert deps.store.get(bid)["metadata"].author == "Found Author"


def _gutenberg(tmp_path):
    from tests.test_epub_sections import link, nav, page
    story = "<p>" + "The rabbit ran and nobody saw it. " * 40 + "</p>"
    files = {"t.xhtml": page("<h1>Tidy Book</h1><p>by Jane Doe</p>"), "c1.xhtml": page(f"<h2>Chapter I</h2>{story}"),
             "c2.xhtml": page(f"<h2>Chapter II</h2>{story}<p>*** END OF THE PROJECT GUTENBERG EBOOK TIDY BOOK ***</p><p>Terms.</p>")}
    return make_epub(tmp_path / "g.epub", title="Tidy Book", files=files, spine=list(files), nav=nav(
        link("Tidy Book", "t.xhtml") + link("Chapter I", "c1.xhtml") + link("Chapter II", "c2.xhtml")))


def test_a_book_on_the_shelf_keeps_its_chapters_and_what_was_made_for_them(user_client, tmp_path, started, cleanup, monkeypatch):
    """Highlights, notes and summaries belong to a chapter's place: the tidier cut is only for books added after it."""
    from app import deps as d
    from app.services import epub_ingest
    build = epub_ingest.build_book
    monkeypatch.setattr(epub_ingest, "build_book", lambda *a, **k: build(*a, tidy=False))  # Bookhearth before version 11
    r = upload(user_client("epub20@example.com"), _gutenberg(tmp_path)).json()
    bid = r["book"]["book_id"]
    cleanup.append(bid)
    monkeypatch.undo()
    guide, fixes = _guide_file(bid, f"{bid}_ch_2"), d.docling_service._fixes_path(bid, f"{bid}_ch_2")
    for made in (guide, fixes):
        with open(made, "w") as f:
            f.write("{}")
    d.store._records[bid]["epub_version"] = 10
    d.store.books.pop(bid)
    kept = list(d.store.get_or_rehydrate(bid)["chapters"].values())
    assert [c.title for c in kept] == ["Tidy Book", "Chapter I", "Chapter II"]
    assert [c.chapter_number for c in kept] == [None, 1, 2]
    assert os.path.exists(guide) and os.path.exists(fixes)
    # A text lost from the cache comes back cut the same way, also after a restart.
    d.store.books.pop(bid)
    os.remove(d.docling_service._cache_path(bid, f"{bid}_ch_3"))
    d._extract_step(bid, f"{bid}_ch_3")
    assert d.docling_service.get_cached_markdown(bid, f"{bid}_ch_3").endswith("Terms.")


def test_a_book_added_now_is_tidy(user_client, tmp_path, started, cleanup):
    r = upload(user_client("epub21@example.com"), _gutenberg(tmp_path)).json()
    cleanup.append(r["book"]["book_id"])
    assert [(c["title"], c["kind"], c["chapter_number"]) for c in r["chapters"]] == [
        ("Title page", "front", None), ("Chapter I", "chapter", 1), ("Chapter II", "chapter", 2), ("Project Gutenberg License", "back", None)]
