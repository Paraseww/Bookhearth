import os
import sys
import unittest

# Ensure backend directory is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.models import UpdateModelConfigRequest, VerifyConnectionRequest
from app.services.llm_service import UniversalAIGateway, POPULAR_PROVIDERS


class TestUniversalAIGateway(unittest.TestCase):
    def setUp(self):
        self.gateway = UniversalAIGateway()

    def test_popular_cloud_providers_directory(self):
        """Verifies that only real, popular cloud providers are available."""
        status = self.gateway.get_status()
        self.assertIn("active_provider", status)
        self.assertIn("providers", status)
        
        provider_ids = [p["id"] for p in status["providers"]]
        
        # Must include all popular cloud providers
        self.assertIn("gemini", provider_ids)
        self.assertIn("anthropic", provider_ids)
        self.assertIn("openai", provider_ids)
        self.assertIn("groq", provider_ids)
        self.assertIn("deepseek", provider_ids)
        self.assertIn("openrouter", provider_ids)
        self.assertIn("xai", provider_ids)
        self.assertIn("mistral", provider_ids)
        self.assertIn("moonshot", provider_ids)
        self.assertIn("cerebras", provider_ids)

        # Must NOT include local or offline regex options
        self.assertNotIn("local", provider_ids)
        self.assertNotIn("offline-heuristic", provider_ids)

    def test_model_switching_and_configuration(self):
        """Test switching cloud providers and selecting custom models."""
        # 1. Switch to Groq with Llama 3.3
        self.gateway.update_model_config(
            provider="groq",
            model="llama-3.3-70b-versatile",
            api_key="gsk_test_mock_key"
        )
        self.assertEqual(self.gateway.active_provider_id, "groq")
        self.assertEqual(self.gateway.active_model, "llama-3.3-70b-versatile")
        self.assertIn("api.groq.com", self.gateway.active_base_url)

        # 2. Switch to Anthropic with Claude 3.5 Sonnet
        self.gateway.update_model_config(
            provider="anthropic",
            model="claude-3-5-sonnet-20241022"
        )
        self.assertEqual(self.gateway.active_provider_id, "anthropic")
        self.assertEqual(self.gateway.active_model, "claude-3-5-sonnet-20241022")

        # 3. Switch back to Gemini default
        self.gateway.update_model_config(provider="gemini")
        self.assertEqual(self.gateway.active_provider_id, "gemini")

    def test_connection_verification_missing_key(self):
        """Test that testing connection without an API key produces an informative error."""
        res_missing = self.gateway.verify_connection(provider="openai", api_key="")
        self.assertFalse(res_missing["success"])
        self.assertIn("missing", res_missing["message"].lower())

    def test_unconfigured_provider_error_handling(self):
        """Test that calling cognitive tasks without a key returns clean error messages rather than fake summaries."""
        # Ensure key is cleared
        self.gateway.api_keys["openai"] = ""
        self.gateway.set_provider("openai")

        # 1. Script Doctor without key
        script_res = self.gateway.clean_audio_script("Sample chapter content", "Chapter 1")
        self.assertFalse(script_res["ai_enhanced"])
        self.assertIn("not configured", script_res["error"])

        # 2. Study Companion without key
        sum_res = self.gateway.summarize_chapter("Chapter 1", "Sample chapter content")
        self.assertFalse(sum_res["ai_enhanced"])
        self.assertIn("not configured", sum_res["error"])

        # 3. Metadata Detective without key
        meta_res = self.gateway.refine_book_metadata("Sample cover text", default_title="My Book")
        self.assertFalse(meta_res["ai_enhanced"])
        self.assertIn("not configured", meta_res["error"])

        # Restore default provider
        self.gateway.set_provider("gemini")

    def test_smart_chunking_large_text(self):
        """Test that long chapters are split into chunks for LLM token safety."""
        long_paragraph = "This is a detailed analysis of cosmic exploration. " * 50
        paragraphs = [f"Paragraph {i}: {long_paragraph}" for i in range(12)]
        full_text = "\n\n".join(paragraphs)
        self.assertGreater(len(full_text), 10000)

        chunks = self.gateway._chunk_text(full_text, max_chunk_chars=4000)
        self.assertGreater(len(chunks), 2)
        for c in chunks:
            self.assertLessEqual(len(c), 6000)


if __name__ == "__main__":
    unittest.main()
