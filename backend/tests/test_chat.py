import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.routes import chat as chat_route
from app.services.llm_service import LLMProviderError, LLMRateLimitError


class ChatRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_rejects_empty_message(self):
        with patch.object(chat_route, "generate_response") as generate_response:
            response = self.client.post("/api/chat", json={"message": "  "})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "Message cannot be empty.")
        generate_response.assert_not_called()

    def test_returns_generated_response(self):
        with patch.object(
            chat_route,
            "generate_response",
            return_value="Hello",
        ) as generate_response:
            response = self.client.post("/api/chat", json={"message": "Hi"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"response": "Hello"})
        generate_response.assert_called_once_with("Hi")

    def test_maps_provider_failure_without_exposing_details(self):
        with (
            patch.object(
                chat_route,
                "generate_response",
                side_effect=LLMProviderError("internal provider details"),
            ),
            self.assertLogs("app.routes.chat", level="ERROR"),
        ):
            response = self.client.post("/api/chat", json={"message": "Hi"})

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("internal provider details", response.text)

    def test_maps_rate_limit(self):
        with (
            patch.object(
                chat_route,
                "generate_response",
                side_effect=LLMRateLimitError("internal rate-limit details"),
            ),
            self.assertLogs("app.routes.chat", level="WARNING"),
        ):
            response = self.client.post("/api/chat", json={"message": "Hi"})

        self.assertEqual(response.status_code, 429)
        self.assertIn("rate limited", response.json()["detail"])
        self.assertNotIn("internal rate-limit details", response.text)


if __name__ == "__main__":
    unittest.main()
