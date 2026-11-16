"""Books stored by an older chapter detector are re-detected once, and their stale text is cleared."""
import json
import os
import shutil

from app.services.docling_service import DoclingService, finish_chapter_text, post_process_docling_markdown
from app.services.pdf_service import STRUCTURE_VERSION, PDFService
from app.store import BookStore


def _store(tmp_path, sample_pdf):
    storage = tmp_path / "storage"
    uploads = storage / "uploads"
    uploads.mkdir(parents=True)
    shutil.copy(sample_pdf, uploads / "abc.pdf")
    pdf_service = PDFService(storage_dir=str(storage))
    docling = DoclingService(storage_dir=str(storage))
    return storage, uploads, pdf_service, docling


def test_old_manifest_entry_is_redetected_and_cache_purged(tmp_path, sample_pdf):
    storage, uploads, pdf_service, docling = _store(tmp_path, sample_pdf)
    manifest = storage / "library.json"
    old_chapter = {
        "id": "abc_ch_1", "index": 1, "title": "Chapter 1 (Pages 1-15)", "start_page": 1, "end_page": 3,
        "word_count": 840, "estimated_listening_minutes": 5.6, "preview_text": "old",
    }
    manifest.write_text(json.dumps({
        "abc": {
            "metadata": {"book_id": "abc", "filename": "sample_book.pdf", "title": "My Refined Title",
                         "author": "A. Writer", "total_pages": 3, "total_chapters": 1},
            "chapters": [old_chapter], "file_name": "abc.pdf", "added_at": 1.0,
        }
    }), encoding="utf-8")
    stale = os.path.join(docling.cache_dir, "abc_abc_ch_1.md")
    other = os.path.join(docling.cache_dir, "zzz_zzz_ch_1.md")
    for path in (stale, other):
        with open(path, "w", encoding="utf-8") as f:
            f.write("old text cut at the old page range")

    store = BookStore(pdf_service, docling, str(uploads))
    entry = store.get_or_rehydrate("abc")

    titles = [ch.title for ch in entry["chapters"].values()]
    assert titles == ["Introduction", "Chapter 1: The Cosmic Journey", "Chapter 2: Echoes of the Stars"]
    assert entry["metadata"].title == "My Refined Title" and entry["metadata"].author == "A. Writer"
    assert not os.path.exists(stale), "text cached for the old chapter list must be removed"
    assert os.path.exists(other), "other books' caches must be left alone"

    saved = json.loads(manifest.read_text(encoding="utf-8"))["abc"]
    assert saved["structure_version"] == STRUCTURE_VERSION
    assert len(saved["chapters"]) == 3

    # A second load does not re-detect again.
    calls = []
    pdf_service.extract_book = lambda *a, **k: calls.append(a)
    assert BookStore(pdf_service, docling, str(uploads)).get_or_rehydrate("abc") is not None
    assert calls == []


def test_finish_chapter_text_and_cleanup():
    raw = "\n".join([
        "end of the chapter before", "", "## Chapter  2", "", "## Mr.  Fix-­‐‑It", "",
        "He  said,  \"ʺDon'ʹt  worry.\"ʺ", "", "24", "", "1.  First  point", "2.  Second  point",
        "", "", "", "## Chapter  3", "", "next chapter text",
    ])
    cleaned = post_process_docling_markdown(raw)
    assert "\n24\n" not in cleaned and "\n\n\n" not in cleaned
    out = finish_chapter_text(cleaned, "Chapter 2: Mr. Fix-It", "Chapter 2", "Chapter 3")
    assert out == "\n".join([
        "# Chapter 2: Mr. Fix-It", "", 'He said, "Don\'t worry."', "", "1. First point", "2. Second point",
    ])


def test_prefetch_order_follows_the_open_chapter(tmp_path):
    docling = DoclingService(storage_dir=str(tmp_path))
    chapters = [
        {"id": "front", "kind": "front"}, {"id": "c1", "kind": "chapter"}, {"id": "c2", "kind": "chapter"},
        {"id": "c3", "kind": "chapter"}, {"id": "index", "kind": "back"},
    ]

    def order():
        failed = set()
        seen = []
        while (ch := docling._next_to_prefetch("b", chapters, failed)) is not None:
            seen.append(ch["id"])
            failed.add(ch["id"])
        return seen

    assert order() == ["c1", "c2", "c3", "front", "index"]
    docling._focus["b"] = "c2"
    # The chapter after the open one comes first, then the rest of the story, then the extras.
    assert order() == ["c3", "c1", "c2", "index", "front"]
