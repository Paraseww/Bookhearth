import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.services.llm_service import UniversalAIGateway


class TestDualAuth(unittest.TestCase):
    def setUp(self):
        self.gateway = UniversalAIGateway()

    def test_dual_connection_methods_account_and_key(self):
        # 1. Test connecting via Account (OpenMaus-style)
        status = self.gateway.connect_account("gemini", account_name="parami@gmail.com")
        gemini_info = next(p for p in status["providers"] if p["id"] == "gemini")
        self.assertEqual(gemini_info["status"], "connected")
        self.assertEqual(gemini_info["auth_method"], "account")
        self.assertEqual(gemini_info["connected_account"], "parami@gmail.com")
        self.assertTrue(gemini_info["configured"])

        # 2. Test verify_connection with connected account
        verify_res = self.gateway.verify_connection("gemini")
        self.assertTrue(verify_res["success"])
        self.assertIn("parami@gmail.com", verify_res["message"])

        # 3. Test disconnecting account
        status_after_disc = self.gateway.disconnect_account("gemini")
        gemini_info_after = next(p for p in status_after_disc["providers"] if p["id"] == "gemini")
        self.assertIsNone(gemini_info_after.get("connected_account"))

        # 4. Test manual API key connection
        self.gateway.set_api_key("AIzaSyTestMockKey12345", "gemini")
        status_key = self.gateway.get_status()
        gemini_key_info = next(p for p in status_key["providers"] if p["id"] == "gemini")
        self.assertEqual(gemini_key_info["status"], "connected")
        self.assertEqual(gemini_key_info["auth_method"], "api_key")
        self.assertTrue(gemini_key_info["configured"])


if __name__ == "__main__":
    unittest.main()

