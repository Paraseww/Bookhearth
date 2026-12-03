"""EPUB books in the agent and routes: only extract and guide run, no Claude for finding or fixing."""
import json
import os
from unittest.mock import patch

import pytest

from app import deps
from app.main import app
from app.services import guide as guide_service
from tests.test_epub_upload import build, page, upload  # noqa: F401  (helpers)

NOT_NEEDED = "Not needed for EPUB books."
REPLY = {"summary": "A short summary.", "names": ["Ann"], "terms": ["tide"]}


@pytest.fixture
def epub_book(user_client, tmp_path):
    made = []

    def make(words=None, email="agent@example.com"):
        body = "<h1>One</h1><p>alpha beta gamma</p>"
        if words:
            body = "<h1>One</h1>" + "".join(f"<p>{' '.join(['word'] * 100)}</p>" for _ in range(words // 100))
        with patch.object(deps.book_details, "start"):
            c = user_client(email)
            r = upload(c, build(tmp_path, files={"c1.xhtml": page(body), "c2.xhtml": page("<h1>Two</h1><p>delta</p>")}))
        assert r.status_code == 200, r.text
        book = r.json()["book"]["book_id"]
        made.append(book)
        return c, book, f"{book}_ch_1"

    yield make
    for b in made:
        deps.book_agent.stop(b)
        deps.store.delete(b)


@pytest.fixture
def fake_claude(monkeypatch):
    calls = []

    def fake(model, system, user, json_mode=False, images=None):
        calls.append({"user": user, "images": images})
        return json.dumps(REPLY)

    monkeypatch.setattr(deps.llm_service, "_complete", fake)
    return calls


def run_agent(book, chapter):
    deps.book_agent.focus(book, [chapter])
    assert deps.book_agent.wait_idle(book, timeout=10)
    return deps.book_agent.state(book, chapter)


def test_agent_on_epub_runs_only_extract_and_guide(epub_book, fake_claude, monkeypatch):
    c, book, ch = epub_book()
    forbidden = []
    for name in ("check_against_guide", "fix_words", "fix_spot"):
        if hasattr(deps.llm_service, name):
            monkeypatch.setattr(deps.llm_service, name, lambda *a, _n=name, **k: forbidden.append(_n))
    monkeypatch.setattr(deps, "find_chapter", lambda *a, **k: forbidden.append("find_chapter"))
    monkeypatch.setattr(deps.fix_step, "run_fix", lambda *a, **k: forbidden.append("run_fix"))
    monkeypatch.setattr(deps.fix_step, "run_layout", lambda *a, **k: forbidden.append("run_layout"))
    makes = []
    real = deps.llm_service.make_guide
    monkeypatch.setattr(deps.llm_service, "make_guide",
                        lambda title, pages, pictures=None, text=None, **k: makes.append((pictures, text)) or real(title, pages, pictures, text, **k))

    state = run_agent(book, ch)

    assert {k: v["status"] for k, v in state["steps"].items()
            if k in ("extract", "layout", "guide", "find", "fix")} == {k: "done" for k in ("extract", "layout", "guide", "find", "fix")}
    assert forbidden == []
    assert len(makes) == 1 and makes[0][0] is None and "alpha beta gamma" in makes[0][1]
    cache = deps.docling_service.cache_dir
    guide = guide_service.read_guide(guide_service.guide_path(cache, book, ch))
    assert guide["source"] == "text" and guide["summary"] == "A short summary." and guide["page_range"] == [1, 1]
    assert not [n for n in os.listdir(cache) if n.startswith(f"{book}_{ch}") and n.endswith((".spots.json", ".fixes-log.json", ".layout-log.json"))]
    assert all(call["images"] is None for call in fake_claude)


def test_long_epub_chapter_guide_in_parts(epub_book, fake_claude, monkeypatch):
    c, book, ch = epub_book(words=7000)
    makes, joins = [], []
    real_make, real_join = deps.llm_service.make_guide, deps.llm_service.join_guides
    monkeypatch.setattr(deps.llm_service, "make_guide",
                        lambda title, pages, pictures=None, text=None, **k: makes.append(text) or real_make(title, pages, pictures, text, **k))
    monkeypatch.setattr(deps.llm_service, "join_guides", lambda title, parts: joins.append(parts) or real_join(title, parts))

    state = run_agent(book, ch)

    assert state["steps"]["guide"]["status"] == "done"
    assert len(makes) == 3 and len(joins) == 1
    assert all(len(t.split()) <= guide_service.GUIDE_PART_WORDS for t in makes)


def test_guide_from_text_single_part():
    made = []

    def make(title, pages, text=None, pictures=None, **k):
        made.append((pages, text))
        return {"summary": "s", "names": [], "terms": []}, {}

    out = guide_service.build_guide_from_text("a\n\nb", "T", [4], make, lambda *a: 1 / 0, lambda u, x: u)
    assert made == [([4], "a\n\nb")] and out["source"] == "text" and out["summary"] == "s" and out["usage"] == {}


def test_no_quality_marks_on_epub(epub_book):
    c, book, ch = epub_book()
    got = c.get(f"/api/books/{book}/chapters/{ch}").json()
    assert got["issues"] == [] and got["fixes"] == [] and got["too_short"] is False
    for chapter in c.get(f"/api/books/{book}").json()["chapters"]:
        assert chapter["issues"] == [] and chapter["fixes"] == [] and chapter["too_short"] is False


def _pdf_only_routes():
    out = []
    for path, operations in app.openapi()["paths"].items():
        if "{book_id}/chapters/{chapter_id}" not in path:
            continue
        for m in sorted(x.upper() for x in operations):
            if path.endswith(("/extract-again", "/fixes/prepare", "/spots")) or (path.endswith("/fixes") and m == "POST"):
                out.append((m, path))
    return out


def test_pdf_only_route_list_is_complete():
    paths = sorted(p for _, p in _pdf_only_routes())
    assert [p.rsplit("/chapters/{chapter_id}", 1)[1] for p in paths] == ["/extract-again", "/fixes", "/fixes/prepare", "/spots"]


@pytest.mark.parametrize("method,path", _pdf_only_routes())
def test_pdf_only_routes_409_for_epub(epub_book, method, path):
    c, book, ch = epub_book()
    url = path.replace("{book_id}", book).replace("{chapter_id}", ch)
    r = c.request(method, url, json={"all": True} if method == "POST" else None)
    assert r.status_code == 409 and r.json()["detail"] == NOT_NEEDED


def test_enhance_layout_returns_epub_text(epub_book, monkeypatch):
    c, book, ch = epub_book()
    monkeypatch.setattr(deps.docling_service, "enhance_chapter", lambda **k: 1 / 0)
    r = c.post(f"/api/books/{book}/chapters/{ch}/enhance-layout")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["enhanced_layout_text"] == "## One\n\nalpha beta gamma"
    assert body["issues"] == [] and body["too_short"] is False
    # The reader loads chapter text from this route: the book's own HTML must come with it.
    assert body["html_blocks"] == ["<h2>One</h2>", "<p>alpha beta gamma</p>"]


def test_deleted_book_gets_no_cache_files_from_a_rebuild(epub_book, monkeypatch):
    c, book, ch = epub_book()
    cache = deps.docling_service.cache_dir
    deps.docling_service.purge_book(book)  # the cache files are gone: the next read rebuilds them
    entry = deps.store.get(book)
    chapter = deps._find_chapter(entry["chapters"], ch)
    real = deps.epub_ingest.build_book

    def build_then_delete(*a, **k):
        out = real(*a, **k)
        deps.store.delete(book)  # the reader deletes the book while it is being rebuilt
        return out

    monkeypatch.setattr(deps.epub_ingest, "build_book", build_then_delete)
    before = set(os.listdir(cache))
    assert deps.ensure_epub_text(book, entry, chapter) is None
    assert not [n for n in set(os.listdir(cache)) - before if n.startswith(f"{book}_ch_")]


def test_epub_guide_prompt_names_the_chapter_not_pages(epub_book, fake_claude):
    c, book, ch = epub_book()
    run_agent(book, ch)
    assert fake_claude[0]["user"].startswith('This is the text of the chapter "One" (part 1 of 1). Write the guide.')
    assert "pages" not in fake_claude[0]["user"].split("\n")[0]


def test_pdf_guide_prompts_are_unchanged(monkeypatch):
    seen = []
    monkeypatch.setattr(deps.llm_service, "_complete", lambda m, s, u, json_mode=False, images=None: seen.append(u) or json.dumps(REPLY))
    deps.llm_service.make_guide("T", [3, 4], text="abc")
    deps.llm_service.make_guide("T", [3], text="abc")
    deps.llm_service.make_guide("T", [3, 4], pictures=[b"x"])
    assert seen == ['This is the raw text of pages 3 to 4 of the chapter "T". Write the guide.\n\nabc',
                    'This is the raw text of pages 3 of the chapter "T". Write the guide.\n\nabc',
                    'These pictures are pages 3 to 4 of the chapter "T". Write the guide.']
