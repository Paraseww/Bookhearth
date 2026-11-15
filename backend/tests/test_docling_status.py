import os

import pytest

from app.models import BookStatusResponse
from app.services.docling_service import DoclingService

TEST_BOOK = "book_test_123"
TEST_CH = "ch_test_456"


@pytest.fixture
def docling_service(tmp_path):
    return DoclingService(storage_dir=str(tmp_path))


def test_chapter_status_lifecycle(docling_service):
    # 1. Initially queued
    assert docling_service.get_chapter_status(TEST_BOOK, TEST_CH) == "queued"

    # 2. Extracting
    docling_service._active_extractions.add((TEST_BOOK, TEST_CH))
    assert docling_service.get_chapter_status(TEST_BOOK, TEST_CH) == "extracting"

    # 3. Ready
    docling_service._active_extractions.discard((TEST_BOOK, TEST_CH))
    cache_file = os.path.join(docling_service.cache_dir, f"{TEST_BOOK}_{TEST_CH}.md")
    with open(cache_file, "w", encoding="utf-8") as f:
        f.write("# Chapter Test Content")

    assert docling_service.get_chapter_status(TEST_BOOK, TEST_CH) == "ready"


def test_book_status_model():
    status_resp = BookStatusResponse(
        book_id=TEST_BOOK,
        total_chapters=3,
        ready_chapters=1,
        is_complete=False,
        chapters_status={
            "ch_1": "ready",
            "ch_2": "extracting",
            "ch_3": "queued",
        },
    )
    assert status_resp.total_chapters == 3
    assert status_resp.ready_chapters == 1
    assert not status_resp.is_complete
    assert status_resp.chapters_status["ch_2"] == "extracting"
