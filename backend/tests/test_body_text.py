"""The size of a book's ordinary text, so pictures cut from its pages show their letters at the
reader's text size (user, 2026-12-22: charts read smaller or bigger than the text around them).

Measured as the height of the small letters (a, e, o, n...): a PDF's stated font size can be 1 with
the size set elsewhere (Men Are from Mars, the Quantum book), while the letters' height is about half
the font size in every book checked."""

import pymupdf

from app.services.body_text import body_x_height
from tests.test_private_books import _upload, shelf  # noqa: F401  (fixture)


def _pdf(tmp_path, size=10.0, pages=2, text=True):
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page(width=600, height=800)
        if text:
            for n in range(30):
                page.insert_text((72, 80 + 20 * n), "a common line of ordinary book text sits here", fontname="tiro", fontsize=size)
    path = tmp_path / f"b{size}{pages}{text}.pdf"
    doc.save(str(path))
    return str(path)


def test_small_letter_height_follows_the_font_size(tmp_path):
    ten, fourteen = body_x_height(_pdf(tmp_path, 10), 1, 2), body_x_height(_pdf(tmp_path, 14), 1, 2)
    assert 4.0 < ten < 5.5
    assert abs(fourteen / ten - 1.4) < 0.05


def test_no_text_gives_none(tmp_path):
    assert body_x_height(_pdf(tmp_path, text=False), 1, 2) is None


def test_pages_past_the_end_are_skipped(tmp_path):
    assert body_x_height(_pdf(tmp_path, 10, pages=1), 1, 5) is not None


def test_the_chapter_carries_its_text_size(shelf, user_client, tmp_path):  # noqa: F811
    c = user_client("a@example.com")
    body, _ = _upload(c, _pdf(tmp_path, 12, pages=3))
    book = body["book"]["book_id"]
    chapter = body["chapters"][0]["id"]
    got = c.get(f"/api/books/{book}/chapters/{chapter}").json()
    assert 5.0 < got["body_x_pt"] < 6.5


def test_the_reader_text_answer_carries_its_text_size(shelf, user_client, tmp_path):  # noqa: F811
    """The reader loads a chapter's text through enhance-layout: the size must come with it."""
    c = user_client("a@example.com")
    body, _ = _upload(c, _pdf(tmp_path, 12, pages=3))
    book, chapter = body["book"]["book_id"], body["chapters"][0]["id"]
    got = c.post(f"/api/books/{book}/chapters/{chapter}/enhance-layout")
    assert got.status_code == 200, got.text
    assert 5.0 < got.json()["body_x_pt"] < 6.5
