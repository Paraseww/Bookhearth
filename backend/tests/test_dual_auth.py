import unittest


from app.services.llm_service import UniversalAIGateway


class TestDualAuth(unittest.TestCase):
    def setUp(self):
        self.gateway = UniversalAIGateway()

    def test_dual_connection_methods_account_and_key(self):
        # 1. Test connecting via Account (OpenMaus-style)
        status = self.gateway.connect_account("gemini", account_name="user@example.com")
        gemini_info = next(p for p in status["providers"] if p["id"] == "gemini")
        self.assertEqual(gemini_info["status"], "connected")
        self.assertEqual(gemini_info["auth_method"], "account")
        self.assertEqual(gemini_info["connected_account"], "user@example.com")
        self.assertTrue(gemini_info["configured"])

        # 2. Test verify_connection with connected account
        verify_res = self.gateway.verify_connection("gemini")
        self.assertTrue(verify_res["success"])
        self.assertIn("user@example.com", verify_res["message"])

        # 3. Test disconnecting account
        status_after_disc = self.gateway.disconnect_account("gemini")
        gemini_info_after = next(p for p in status_after_disc["providers"] if p["id"] == "gemini")
        self.assertIsNone(gemini_info_after.get("connected_account"))

        # 4. Test manual API key connection
        self.gateway.set_api_key("AIzaSyExampleKey1234567890abcd", "gemini")
        status_key = self.gateway.get_status()
        gemini_key_info = next(p for p in status_key["providers"] if p["id"] == "gemini")
        self.assertEqual(gemini_key_info["status"], "connected")
        self.assertEqual(gemini_key_info["auth_method"], "api_key")
        self.assertTrue(gemini_key_info["configured"])


if __name__ == "__main__":
    unittest.main()

