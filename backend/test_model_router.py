import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.services.llm_service import UniversalAIGateway


class TestModelRouter(unittest.TestCase):
    def setUp(self):
        self.gateway = UniversalAIGateway()

    def test_autonomous_model_routing_per_task(self):
        # 1. Gemini routing (2.0 Flash for speed/structure, 1.5 Pro for literary script doctor)
        gemini_struct = self.gateway.resolve_model_for_task("structure_detection", "gemini")
        gemini_script = self.gateway.resolve_model_for_task("script_doctor", "gemini")
        self.assertEqual(gemini_struct, "gemini-2.0-flash")
        self.assertEqual(gemini_script, "gemini-1.5-pro")

        # 2. Anthropic routing (Sonnet for script doctor, Haiku for structure)
        anthropic_struct = self.gateway.resolve_model_for_task("structure_detection", "anthropic")
        anthropic_script = self.gateway.resolve_model_for_task("script_doctor", "anthropic")
        self.assertEqual(anthropic_struct, "claude-3-5-haiku-20241022")
        self.assertEqual(anthropic_script, "claude-3-5-sonnet-20241022")

        # 3. OpenAI routing (Mini for structure, 4o for creative script doctoring)
        openai_struct = self.gateway.resolve_model_for_task("structure_detection", "openai")
        openai_script = self.gateway.resolve_model_for_task("script_doctor", "openai")
        self.assertEqual(openai_struct, "gpt-4o-mini")
        self.assertEqual(openai_script, "gpt-4o")

        # 4. Groq routing (8B for ultra-fast structure scanning, 70B for narrative prose)
        groq_struct = self.gateway.resolve_model_for_task("structure_detection", "groq")
        groq_script = self.gateway.resolve_model_for_task("script_doctor", "groq")
        self.assertEqual(groq_struct, "llama-3.1-8b-instant")
        self.assertEqual(groq_script, "llama-3.3-70b-versatile")


if __name__ == "__main__":
    unittest.main()

