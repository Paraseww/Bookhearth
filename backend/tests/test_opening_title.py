"""A book's opening part is named like a book names it: "Contents" or "Title page", never "Front Matter"."""
import json
import os
import shutil

from app.services import chapter_detector
from app.services.chapter_detector import CONTENTS_TITLE, TITLE_PAGE_TITLE, opening_title
from app.services.docling_service import DoclingService
from app.services.epub_book import read_epub
from app.services.pdf_service import STRUCTURE_VERSION, PDFService
from app.store import BookStore
from tests.epub_samples import make_epub

CONTENTS_LINES = [
    "Contents",
    "Introduction ........ 1",
    "Chapter 1: Beginnings ........ 5",
    "Chapter 2: Middles ........ 19",
    "Chapter 3: Endings ........ 33",
]


def test_opening_title_with_contents_page():
    pages = [(1, ["My Book", "A. Writer"]), (2, CONTENTS_LINES)]
    assert opening_title(pages) == CONTENTS_TITLE == "Contents"


def test_opening_title_without_contents_is_title_page():
    assert opening_title([(1, ["My Book", "A. Writer"]), (2, ["Copyright 2020", "All rights reserved."])]) == "Title page"


def test_opening_title_without_text_is_title_page():
    assert opening_title([]) == TITLE_PAGE_TITLE
    assert opening_title([(1, []), (2, ["", "  "])]) == TITLE_PAGE_TITLE


def test_new_pdf_opening_block_named(tmp_path):
    service = PDFService(storage_dir=str(tmp_path))
    pages = [(1, ["My Book"]), (2, CONTENTS_LINES), (3, ["Chapter 1", "Text"]), (4, ["more"])]
    sections = [
        {"title": "Front Matter", "start_page": 1, "end_page": 2, "kind": "front"},
        {"title": "Chapter 1", "start_page": 3, "end_page": 4, "kind": "chapter", "chapter_number": 1},
    ]
    chapters = service._build_chapters("b", sections, pages, 4)
    assert [c.title for c in chapters] == ["Contents", "Chapter 1"]
    assert chapters[0].kind == "front"

    no_contents = [{**sections[0], "end_page": 1}, {**sections[1], "start_page": 2}]
    assert service._build_chapters("b", no_contents, pages[:1] + pages[2:], 4)[0].title == "Title page"


def _epub(tmp_path, lead_html):
    files = {
        "lead.xhtml": f"<html><body>{lead_html}</body></html>",
        "one.xhtml": "<html><body><h1 id='one'>One</h1><p>Text of one.</p></body></html>",
        "two.xhtml": "<html><body><h1 id='two'>Two</h1><p>Text of two.</p></body></html>",
        "three.xhtml": "<html><body><h1 id='three'>Three</h1><p>Text of three.</p></body></html>",
    }
    nav = ("<nav epub:type='toc'><ol><li><a href='one.xhtml'>One</a></li><li><a href='two.xhtml'>Two</a></li>"
           "<li><a href='three.xhtml'>Three</a></li></ol></nav>")
    return make_epub(str(tmp_path / "b.epub"), files=files, nav=nav, ncx=None,
                     spine=["lead.xhtml", "one.xhtml", "two.xhtml", "three.xhtml"])


def test_epub_lead_named_title_page_or_contents(tmp_path):
    plain = read_epub(_epub(tmp_path, "<h1>My Book</h1><p>By A. Writer</p>"))
    assert (plain.sections[0].title, plain.sections[0].kind) == ("Title page", "front")

    links = "<ul><li><a href='one.xhtml'>One</a></li><li><a href='two.xhtml'>Two</a></li>" \
            "<li><a href='three.xhtml'>Three</a></li></ul>"
    with_contents = read_epub(_epub(tmp_path, f"<h2>Contents</h2>{links}"))
    assert (with_contents.sections[0].title, with_contents.sections[0].kind) == ("Contents", "front")


def _stored_book(tmp_path, sample_pdf, title="Front Matter"):
    storage = tmp_path / "storage"
    uploads = storage / "uploads"
    uploads.mkdir(parents=True)
    shutil.copy(sample_pdf, uploads / "abc.pdf")
    pdf_service = PDFService(storage_dir=str(storage))
    docling = DoclingService(storage_dir=str(storage))
    chapters = [
        {"id": "abc_ch_1", "index": 1, "title": title, "kind": "front", "start_page": 1, "end_page": 1,
         "word_count": 10, "estimated_listening_minutes": 0.1, "preview_text": "p"},
        {"id": "abc_ch_2", "index": 2, "title": "Chapter 1: The Cosmic Journey", "kind": "chapter",
         "chapter_number": 1, "start_page": 2, "end_page": 3, "word_count": 10,
         "estimated_listening_minutes": 0.1, "preview_text": "p"},
    ]
    (storage / "library.json").write_text(json.dumps({
        "abc": {
            "metadata": {"book_id": "abc", "filename": "sample_book.pdf", "title": "T", "author": "A",
                         "total_pages": 3, "total_chapters": 2},
            "chapters": chapters, "file_name": "abc.pdf", "added_at": 1.0,
            "structure_version": STRUCTURE_VERSION,
        }
    }), encoding="utf-8")
    return storage, uploads, pdf_service, docling


def test_stored_opening_block_renamed_with_cached_heading(tmp_path, sample_pdf):
    storage, uploads, pdf_service, docling = _stored_book(tmp_path, sample_pdf)
    text_path = docling._cache_path("abc", "abc_ch_1")
    plain_path = docling._plain_cache_path("abc", "abc_ch_1")
    for path in (text_path, plain_path):
        with open(path, "w", encoding="utf-8") as f:
            f.write("# Front Matter\n\nWelcome to the book.\n")

    entry = BookStore(pdf_service, docling, str(uploads)).get_or_rehydrate("abc")

    assert [c.title for c in entry["chapters"].values()] == ["Title page", "Chapter 1: The Cosmic Journey"]
    for path in (text_path, plain_path):
        with open(path, encoding="utf-8") as f:
            assert f.read() == "# Title page\n\nWelcome to the book.\n"
    saved = json.loads((storage / "library.json").read_text(encoding="utf-8"))["abc"]
    assert saved["chapters"][0]["title"] == "Title page"


def test_stored_book_rename_keeps_fixes_and_ids(tmp_path, sample_pdf):
    storage, uploads, pdf_service, docling = _stored_book(tmp_path, sample_pdf)
    fixes = docling._fixes_path("abc", "abc_ch_2")
    with open(fixes, "w", encoding="utf-8") as f:
        f.write("{}")
    calls = []
    pdf_service.extract_book = lambda *a, **k: calls.append(a)

    entry = BookStore(pdf_service, docling, str(uploads)).get_or_rehydrate("abc")

    assert list(entry["chapters"]) == ["abc_ch_1", "abc_ch_2"]
    assert os.path.exists(fixes), "renaming must not clear the book's fixes"
    assert calls == [], "renaming must not re-cut the book"


def test_stored_book_with_new_names_is_left_alone(tmp_path, sample_pdf):
    storage, uploads, pdf_service, docling = _stored_book(tmp_path, sample_pdf, title="Preface")
    before = (storage / "library.json").read_text(encoding="utf-8")
    entry = BookStore(pdf_service, docling, str(uploads)).get_or_rehydrate("abc")
    assert next(iter(entry["chapters"].values())).title == "Preface"
    assert (storage / "library.json").read_text(encoding="utf-8") == before


def test_old_titles_listed():
    assert chapter_detector.OLD_FRONT_TITLES == ("Front Matter", "Front matter")
