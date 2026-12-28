"""book_details: the author (and other cover details) are read from the cover by Claude, once per book."""
from types import SimpleNamespace

from app.models import BookMetadata
from app.services.book_details import BookDetails


def _entry(author="Unknown", **meta):
    return {
        "metadata": BookMetadata(book_id="b1", filename="b.pdf", title="Men Are From Mars", author=author,
                                 total_pages=1, total_chapters=1, **meta),
        "file_path": __file__,  # any existing file; cover text is faked
    }


class _Store:
    def __init__(self, entry):
        self.entry = entry
        self.saves = 0

    def get_or_rehydrate(self, book_id):
        return self.entry

    def save(self):
        self.saves += 1


class _AI:
    def __init__(self, result):
        self.result = result
        self.calls = 0

    def refine_book_metadata(self, cover_text, default_title, default_author):
        self.calls += 1
        return dict(self.result)


def _details(entry, result):
    store, ai = _Store(entry), _AI(result)
    pdf = SimpleNamespace(get_cover_text=lambda path, max_pages=4: "MEN ARE FROM MARS\nJohn Gray, Ph.D.")
    return BookDetails(store, pdf, lambda book_id: ai), store, ai


OK = {"title": "Men Are from Mars, Women Are from Venus", "subtitle": "A Practical Guide",
      "author": "John Gray, Ph.D.", "genre": "Relationships", "one_sentence_description": "About couples.",
      "ai_enhanced": True}


def test_fills_author_and_details_but_keeps_title():
    entry = _entry()
    details, store, _ = _details(entry, OK)
    assert details.fill("b1") is True
    meta = entry["metadata"]
    assert meta.author == "John Gray, Ph.D."
    assert meta.subtitle == "A Practical Guide"
    assert meta.genre == "Relationships"
    assert meta.description == "About couples."
    assert meta.title == "Men Are From Mars"  # the shelf's title is not changed
    assert meta.details_checked is True
    assert store.saves == 1


def test_checked_once_even_when_cover_names_no_author():
    entry = _entry()
    details, _, ai = _details(entry, {**OK, "author": "Unknown"})
    details.fill("b1")
    assert entry["metadata"].author == "Unknown"
    assert entry["metadata"].details_checked is True
    assert details.needs_fill(entry) is False
    details.fill("b1")
    assert ai.calls == 1


def test_failed_ai_call_is_not_marked_checked():
    entry = _entry()
    details, store, _ = _details(entry, {**OK, "ai_enhanced": False, "error": "offline"})
    assert details.fill("b1") is False
    assert entry["metadata"].author == "Unknown"
    assert entry["metadata"].details_checked is False
    assert store.saves == 0


def test_known_author_needs_no_fill():
    details, _, _ = _details(_entry(author="Jane Doe"), OK)
    assert details.needs_fill(_entry(author="Jane Doe")) is False
    assert details.needs_fill(_entry()) is True


def test_shelf_listing_starts_cover_read_for_unknown_authors(client, books_db, monkeypatch):
    from app import deps

    started = []
    monkeypatch.setattr(deps.book_details, "start", started.append)
    monkeypatch.setattr(deps.store, "list_books", lambda uid: [
        BookMetadata(book_id="u1", filename="a.pdf", title="A", total_pages=1, total_chapters=1),
        BookMetadata(book_id="k1", filename="b.pdf", title="B", author="Jane", total_pages=1, total_chapters=1),
        BookMetadata(book_id="c1", filename="c.pdf", title="C", details_checked=True, total_pages=1, total_chapters=1),
    ])
    monkeypatch.setattr(deps.llm_service, "is_configured", lambda: True)
    res = client.get("/api/books")
    assert res.status_code == 200
    assert started == ["u1"]


def test_a_known_shelf_never_asks_the_ai(client, monkeypatch):
    from app import deps

    def never():
        raise AssertionError("the shelf asked the AI")

    monkeypatch.setattr(deps.store, "list_books", lambda uid: [
        BookMetadata(book_id="k1", filename="b.pdf", title="B", author="Jane", total_pages=1, total_chapters=1)])
    monkeypatch.setattr(deps.llm_service, "is_configured", never)
    assert client.get("/api/books").status_code == 200


def test_upload_starts_cover_read(client, sample_pdf, monkeypatch):
    from app import deps

    started = []
    monkeypatch.setattr(deps.book_details, "start", started.append)
    with open(sample_pdf, "rb") as f:
        res = client.post("/api/upload", files={"file": ("sample_book.pdf", f, "application/pdf")})
    assert res.status_code == 200, res.text
    assert started == [res.json()["book"]["book_id"]]


def test_details_claude_call_is_labelled_for_the_book(monkeypatch):
    from app.services.usage_ledger import current_label

    seen = []
    details = BookDetails.__new__(BookDetails)
    details._lock, details._busy, details._tried = __import__("threading").Lock(), set(), set()
    done = __import__("threading").Event()
    details.fill = lambda book_id: (seen.append(current_label()), done.set(), True)[-1]
    details.start("b1")
    assert done.wait(5)
    assert seen == [{"book_id": "b1", "chapter_id": "", "task": "details"}]
