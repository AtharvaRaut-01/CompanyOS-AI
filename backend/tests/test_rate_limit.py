import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from app.middleware.rate_limit import ProcessLocalRateLimitMiddleware


class RateLimitTests(unittest.TestCase):
    def make_client(self, clock):
        app = FastAPI()
        app.add_middleware(ProcessLocalRateLimitMiddleware, clock=clock)

        @app.post("/api/auth/login")
        async def login():
            # Same response shape regardless of email/account existence.
            return JSONResponse({"detail": "Invalid email or password."}, status_code=401)

        @app.post("/api/chat")
        async def chat():
            return {"ok": True}

        @app.get("/api/auth/login")
        async def login_health():
            return {"ok": True}

        return TestClient(app)

    def test_login_limit_returns_retry_after_and_resets(self):
        now = [100.0]
        env = {
            "RATE_LIMIT_LOGIN_REQUESTS": "1",
            "RATE_LIMIT_LOGIN_WINDOW_SECONDS": "10",
        }
        with patch.dict("os.environ", env):
            from app.config import get_settings
            get_settings.cache_clear()
            try:
                client = self.make_client(lambda: now[0])
                first = client.post("/api/auth/login", json={"email": "first@example.com"})
                limited = client.post("/api/auth/login", json={"email": "unknown@example.com"})
                self.assertEqual(first.status_code, 401)
                self.assertEqual(limited.status_code, 429)
                self.assertEqual(limited.headers["retry-after"], "10")
                self.assertEqual(limited.json()["detail"], "Too many requests. Please try again later.")
                now[0] += 10
                reset = client.post("/api/auth/login", json={"email": "another@example.com"})
                self.assertEqual(reset.status_code, 401)
            finally:
                get_settings.cache_clear()

    def test_limits_are_route_scoped_and_forwarded_ip_is_not_trusted(self):
        now = [100.0]
        with patch.dict("os.environ", {
            "RATE_LIMIT_LOGIN_REQUESTS": "1",
            "RATE_LIMIT_LOGIN_WINDOW_SECONDS": "30",
            "RATE_LIMIT_CHAT_REQUESTS": "1",
        }):
            from app.config import get_settings
            get_settings.cache_clear()
            try:
                client = self.make_client(lambda: now[0])
                login = client.post("/api/auth/login", headers={"X-Forwarded-For": "203.0.113.1"})
                chat = client.post("/api/chat", headers={"X-Forwarded-For": "203.0.113.2"})
                login_limited = client.post("/api/auth/login", headers={"X-Forwarded-For": "198.51.100.7"})
                self.assertEqual(login.status_code, 401)
                self.assertEqual(chat.status_code, 200)
                self.assertEqual(login_limited.status_code, 429)
                self.assertEqual(client.get("/api/auth/login").status_code, 200)
            finally:
                get_settings.cache_clear()

    def test_bucket_count_is_bounded_after_cleanup(self):
        middleware = ProcessLocalRateLimitMiddleware(lambda _scope, _receive, _send: None)

        for client_number in range(10_240):
            retry_after = middleware._consume(
                ("chat", f"198.18.{client_number >> 8}.{client_number & 0xff}"),
                2,
                60,
                float(client_number),
            )
            self.assertIsNone(retry_after)

        self.assertLessEqual(len(middleware._windows), 10_000)


if __name__ == "__main__":
    unittest.main()
