import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.services.structure_agent import DocumentStructureAgent
from app.services.pdf_service import PDFService


class TestDocumentStructureAgent(unittest.TestCase):
    def setUp(self):
        self.mock_llm = MagicMock()
        self.mock_llm.is_configured.return_value = True
        self.mock_llm.active_provider_id = "gemini"
        self.mock_llm.active_model = "gemini-1.5-flash"
        self.mock_llm.active_base_url = "https://generativelanguage.googleapis.com"
        self.mock_llm.get_api_key.return_value = "dummy_key"

        self.agent = DocumentStructureAgent(self.mock_llm)

    def test_creative_titles_and_offset_resolution(self):
        """Verifies Agent parses creative titles without 'Chapter' and enforces boundary continuity."""
        # Simulated LLM response resolving printed TOC to physical PDF page offset (+11)
        simulated_llm_json = """[
            {"title": "Prologue: The Shadow Falls", "start_page": 5, "end_page": 11},
            {"title": "The Boy Who Lived", "start_page": 12, "end_page": 28},
            {"title": "The Vanishing Glass", "start_page": 29, "end_page": 45},
            {"title": "Letters from No One", "start_page": 46, "end_page": 60}
        ]"""
        self.mock_llm._dispatch_completion.return_value = simulated_llm_json

        front_pages = [
            {"page": 3, "text": "Contents\nPrologue ... 1\nThe Boy Who Lived ... 8\nThe Vanishing Glass ... 25"}
        ]
        page_samples = [
            {"page": 12, "sample": "Mr. and Mrs. Dursley of number four Privet Drive..."},
            {"page": 29, "sample": "Nearly ten years had passed since the Dursleys had woken..."}
        ]

        result = self.agent.inspect_and_extract_chapters(
            front_pages=front_pages,
            page_samples=page_samples,
            total_pages=60,
            filename="HarryPotter.pdf"
        )

        self.assertEqual(len(result), 4)
        self.assertEqual(result[0]["title"], "Prologue: The Shadow Falls")
        self.assertEqual(result[0]["start_page"], 5)
        self.assertEqual(result[0]["end_page"], 11)

        self.assertEqual(result[1]["title"], "The Boy Who Lived")
        self.assertEqual(result[1]["start_page"], 12)
        self.assertEqual(result[1]["end_page"], 28)

        # Final chapter extends to total_pages
        self.assertEqual(result[3]["end_page"], 60)

    def test_unconfigured_fallback(self):
        """When LLM is not configured, agent returns empty list and allows graceful fallback."""
        self.mock_llm.is_configured.return_value = False
        result = self.agent.inspect_and_extract_chapters(
            front_pages=[],
            page_samples=[],
            total_pages=50,
            filename="sample.pdf"
        )
        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()

