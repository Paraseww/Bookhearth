"""Applied fixes: free fixes, the fix store with undo, and the chapter payload."""
import os

import pytest

from app import deps
from app.models import BookMetadata, Chapter
from app.services.docling_service import EXPORT_VERSION, DoclingService, post_process_docling_markdown
from app.services.quality_check import find_issues, free_fix, split_blocks
from app.services.tts_service import TTSService

BASE = (
    "# Chapter One\n\n"
    "They were together.Though apart, they talked.\n\n"
    "So many times a woman wants to share her day, and her husband,\n\n"
    "thinking he is helping, interrupts her.\n\n"
    "The cafÃ© was closed."
)


def _issue(text, code):
    return next(i for i in find_issues(text) if i["code"] == code)


# ---------------------------------------------------------------------------
# Broken characters stay visible (so they can be marked); narration drops them
# ---------------------------------------------------------------------------
def test_export_version_is_3():
    assert EXPORT_VERSION >= 3


def test_cleanup_keeps_replacement_char_but_drops_control_codes():
    assert post_process_docling_markdown("stor�y a\x01b") == "stor�y ab"


def test_narration_drops_replacement_char():
    assert "�" not in TTSService.strip_markdown("stor�y")


# ---------------------------------------------------------------------------
# Free fixes (pure)
# ---------------------------------------------------------------------------
def test_free_fix_missing_space():
    blocks = split_blocks(BASE)
    span, after = free_fix(_issue(BASE, "missing_space"), blocks)
    assert (span, after) == (1, ["They were together. Though apart, they talked."])


def test_free_fix_missing_space_after_comma():
    text = "Through their telescopes,discovered the Venusians."
    span, after = free_fix(_issue(text, "missing_space"), split_blocks(text))
    assert after == ["Through their telescopes, discovered the Venusians."]


def test_free_fix_joins_split_sentence():
    blocks = split_blocks(BASE)
    span, after = free_fix(_issue(BASE, "broken_lines"), blocks)
    assert span == 2
    assert after == ["So many times a woman wants to share her day, and her husband, thinking he is helping, interrupts her."]


def test_free_fix_joins_hyphenated_word():
    text = "It was an exam-\n\nple of it."
    _, after = free_fix(_issue(text, "broken_lines"), split_blocks(text))
    assert after == ["It was an example of it."]


def test_free_fix_refuses_ai_issues():
    with pytest.raises(ValueError):
        free_fix(_issue(BASE, "garbled"), split_blocks(BASE))


# ---------------------------------------------------------------------------
# Fix store
# ---------------------------------------------------------------------------
@pytest.fixture
def svc(tmp_path):
    service = DoclingService(storage_dir=str(tmp_path))
    with open(service._cache_path("b", "b_ch_1"), "w", encoding="utf-8") as f:
        f.write(BASE)
    return service


def _apply_free(svc, code):
    text = svc.get_cached_markdown("b", "b_ch_1")
    issue = _issue(text, code)
    span, after = free_fix(issue, split_blocks(text))
    return issue, svc.apply_fix("b", "b_ch_1", issue["id"], after, by="free")


def test_apply_fix_changes_the_text_and_clears_the_issue(svc):
    issue, text = _apply_free(svc, "missing_space")
    assert "together. Though" in text
    assert svc.get_cached_markdown("b", "b_ch_1") == text
    assert issue["id"] not in [i["id"] for i in find_issues(text)]


def test_fixes_are_stored_next_to_the_cache(svc, tmp_path):
    _apply_free(svc, "missing_space")
    assert os.path.exists(svc._fixes_path("b", "b_ch_1"))
    assert svc._fixes_path("b", "b_ch_1").endswith(f"b_b_ch_1.v{EXPORT_VERSION}.fixes.json")


def test_two_fixes_that_change_block_count(svc):
    _apply_free(svc, "broken_lines")  # joins two blocks into one
    _, text = _apply_free(svc, "missing_space")  # then a fix in an earlier block
    assert "together. Though" in text
    assert "husband, thinking he is helping" in text
    assert len(split_blocks(text)) == 4


def test_undo_restores_the_original_and_keeps_later_fixes(svc):
    first, _ = _apply_free(svc, "broken_lines")
    _apply_free(svc, "missing_space")
    text = svc.undo_fix("b", "b_ch_1", first["id"])
    assert "her husband,\n\nthinking he is helping" in text
    assert "together. Though" in text


def test_unknown_issue_raises(svc):
    with pytest.raises(KeyError):
        svc.apply_fix("b", "b_ch_1", "nope", ["x"], by="free")
    with pytest.raises(KeyError):
        svc.undo_fix("b", "b_ch_1", "nope")


def test_chapter_quality(svc):
    _apply_free(svc, "missing_space")
    quality = svc.chapter_quality("b", "b_ch_1", expected_words=20, kind="chapter")
    assert sorted(i["code"] for i in quality["issues"]) == ["broken_lines", "garbled"]
    assert quality["fixes"] == [{"id": quality["fixes"][0]["id"], "code": "missing_space", "by": "free",
                                 "anchor": "They were together. Though apart, they talked."}]
    assert quality["too_short"] is False


def test_chapter_quality_too_short(svc):
    assert svc.chapter_quality("b", "b_ch_1", expected_words=5000, kind="chapter")["too_short"] is True


def test_chapter_quality_when_not_extracted(tmp_path):
    service = DoclingService(storage_dir=str(tmp_path))
    assert service.chapter_quality("b", "x", 500, "chapter") == {"issues": [], "fixes": [], "too_short": False}


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
BOOK_ID = "fixes_book"
CH = f"{BOOK_ID}_ch_1"


@pytest.fixture
def book(books_db):
    chapter = Chapter(id=CH, index=1, title="Chapter One", start_page=1, end_page=1, word_count=30,
                      estimated_listening_minutes=0.2, preview_text="x", text="x", clean_script="old script")
    entry = {
        "metadata": BookMetadata(book_id=BOOK_ID, filename="f.pdf", title="F", total_pages=1, total_chapters=1),
        "chapters": {CH: chapter}, "file_path": None, "cast_cache": {CH: {"old": True}},
    }
    books_db[BOOK_ID] = entry
    path = deps.docling_service._cache_path(BOOK_ID, CH)
    with open(path, "w", encoding="utf-8") as f:
        f.write(BASE)
    yield entry
    deps.docling_service.purge_book(BOOK_ID)


def test_book_payload_has_issues(client, book):
    ch = client.get(f"/api/books/{BOOK_ID}").json()["chapters"][0]
    assert sorted(i["code"] for i in ch["issues"]) == ["broken_lines", "garbled", "missing_space"]
    assert ch["fixes"] == [] and ch["too_short"] is False


def test_fix_by_id_then_undo(client, book):
    issue = _issue(BASE, "missing_space")
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes", json={"issue_ids": [issue["id"]]})
    assert r.status_code == 200
    body = r.json()
    assert "together. Though" in body["enhanced_layout_text"]
    assert issue["id"] not in [i["id"] for i in body["issues"]]
    assert [f["code"] for f in body["fixes"]] == ["missing_space"]
    # The text changed: the old script and dialogue casting no longer match it.
    assert book["chapters"][CH].clean_script is None
    assert CH not in book["cast_cache"]

    r = client.delete(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes/{body['fixes'][0]['id']}")
    assert r.status_code == 200
    assert "together.Though" in r.json()["enhanced_layout_text"]
    assert r.json()["fixes"] == []


def test_fix_all_free_only(client, book):
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes", json={"all": True, "use_ai": False})
    body = r.json()
    assert sorted(f["code"] for f in body["fixes"]) == ["broken_lines", "missing_space"]
    assert [i["code"] for i in body["issues"]] == ["garbled"]


def test_fix_unknown_issue_is_404(client, book):
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/fixes", json={"issue_ids": ["nope"]})
    assert r.status_code == 404


def test_fixes_carry_over_from_the_previous_extraction_version(svc):
    # A new EXPORT_VERSION extracts the chapter again; fixes made on the old text replay where they
    # still match (equations added as their own blocks change no other paragraph).
    _apply_free(svc, "missing_space")
    old = svc._fixes_path("b", "b_ch_1").replace(f".v{EXPORT_VERSION}.", f".v{EXPORT_VERSION - 1}.")
    os.replace(svc._fixes_path("b", "b_ch_1"), old)
    with open(svc._cache_path("b", "b_ch_1"), "w", encoding="utf-8") as f:
        f.write(BASE.replace("\n\nSo many", "\n\n<!-- echo:formula b_formula_0123456789abcdef.png 1.1 -->\n\nSo many"))
    text = svc.get_cached_markdown("b", "b_ch_1")
    assert "together. Though" in text and "echo:formula" in text


def test_fixes_carry_over_from_an_older_version_when_the_last_one_was_skipped(svc):
    # A chapter never opened at version N-1 still has its fixes stored under N-2.
    _apply_free(svc, "missing_space")
    old = svc._fixes_path("b", "b_ch_1").replace(f".v{EXPORT_VERSION}.", f".v{EXPORT_VERSION - 2}.")
    os.replace(svc._fixes_path("b", "b_ch_1"), old)
    assert "together. Though" in svc.get_cached_markdown("b", "b_ch_1")
