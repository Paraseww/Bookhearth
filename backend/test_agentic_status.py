import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.models import Chapter, BookStatusResponse
from app.services.docling_service import DoclingService

class TestAgenticStatus(unittest.TestCase):
    def setUp(self):
        self.docling_service = DoclingService(storage_dir="storage")
        self.test_book = "book_test_123"
        self.test_ch = "ch_test_456"

    def tearDown(self):
        cache_file = os.path.join(self.docling_service.cache_dir, f"{self.test_book}_{self.test_ch}.md")
        if os.path.exists(cache_file):
            try:
                os.remove(cache_file)
            except Exception:
                pass

    def test_chapter_status_lifecycle(self):
        # 1. Initially queued
        self.assertEqual(self.docling_service.get_chapter_status(self.test_book, self.test_ch), "queued")

        # 2. Extracting
        self.docling_service._active_extractions.add((self.test_book, self.test_ch))
        self.assertEqual(self.docling_service.get_chapter_status(self.test_book, self.test_ch), "extracting")

        # 3. Ready
        self.docling_service._active_extractions.discard((self.test_book, self.test_ch))
        cache_file = os.path.join(self.docling_service.cache_dir, f"{self.test_book}_{self.test_ch}.md")
        with open(cache_file, "w", encoding="utf-8") as f:
            f.write("# Chapter Test Content")

        self.assertEqual(self.docling_service.get_chapter_status(self.test_book, self.test_ch), "ready")

    def test_book_status_model(self):
        status_resp = BookStatusResponse(
            book_id=self.test_book,
            total_chapters=3,
            ready_chapters=1,
            is_complete=False,
            chapters_status={
                "ch_1": "ready",
                "ch_2": "extracting",
                "ch_3": "queued"
            }
        )
        self.assertEqual(status_resp.total_chapters, 3)
        self.assertEqual(status_resp.ready_chapters, 1)
        self.assertFalse(status_resp.is_complete)
        self.assertEqual(status_resp.chapters_status["ch_2"], "extracting")

if __name__ == "__main__":
    unittest.main()
