import unittest
from unittest.mock import patch
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.config import Settings, get_settings
from app.middleware.trusted_proxy import TrustedProxyMiddleware
from app.middleware.rate_limit import ProcessLocalRateLimitMiddleware


class TrustedProxyTests(unittest.TestCase):
    def client(self, peer="192.0.2.10", trusted=None):
        app = FastAPI()
        app.add_middleware(ProcessLocalRateLimitMiddleware)
        app.add_middleware(TrustedProxyMiddleware, trusted_ips=trusted if trusted is not None else ["192.0.2.10"])

        @app.post("/api/chat")
        @app.post("/api/auth/login")
        async def endpoint(request: Request):
            return {"ip": request.client.host}

        return TestClient(app, client=(peer, 1234))

    def test_distinct_clients_and_repeated_client_quotas(self):
        with patch.dict("os.environ", RATE_LIMIT_CHAT_REQUESTS="1"):
            get_settings.cache_clear()
            try:
                c = self.client()
                for ip in ["203.0.113.1", "203.0.113.2"]:
                    headers = {"X-Forwarded-For": ip}
                    self.assertEqual(c.post("/api/chat", headers=headers).json(), {"ip": ip})
                    r = c.post("/api/chat", headers=headers)
                    self.assertEqual(r.status_code, 429)
                    self.assertIn("retry-after", r.headers)
                    self.assertEqual(r.json()["detail"], "Too many requests. Please try again later.")
                    self.assertEqual(c.post("/api/auth/login", headers=headers).status_code, 200)
            finally:
                get_settings.cache_clear()

    def test_untrusted_direct_peer_ignores_every_forwarding_header(self):
        c = self.client(peer="198.51.100.1")
        for name in ["X-Forwarded-For", "X-Real-IP", "Forwarded"]:
            with self.subTest(header=name):
                self.assertEqual(c.post("/api/chat", headers={name: "203.0.113.1"}).json()["ip"], "198.51.100.1")

    def test_missing_malformed_duplicate_and_multihop_fall_back(self):
        for headers in [{}, {"X-Real-IP": "203.0.113.1"}, {"Forwarded": "for=203.0.113.1"},
                        {"X-Forwarded-For": "garbage"}, {"X-Forwarded-For": ""},
                        {"X-Forwarded-For": "203.0.113.1, 192.0.2.10"},
                        {"X-Forwarded-For": "203.0.113.1:80"}, {"X-Forwarded-For": "fe80::1%eth0"},
                        [("X-Forwarded-For", "203.0.113.1"), ("X-Forwarded-For", "203.0.113.2")]]:
            with self.subTest(headers=headers):
                self.assertEqual(self.client().post("/api/chat", headers=headers).json()["ip"], "192.0.2.10")

    def test_ipv6_canonicalization(self):
        c = self.client(peer="2001:db8::1", trusted=["2001:db8::1"])
        self.assertEqual(c.post("/api/chat", headers={"X-Forwarded-For": "2001:0db8::2"}).json()["ip"], "2001:db8::2")

    def test_empty_trust_is_safe(self):
        c = self.client(trusted=[])
        self.assertEqual(c.post("/api/chat", headers={"X-Forwarded-For": "203.0.113.1"}).json()["ip"], "192.0.2.10")

    def test_invalid_configuration_fails_closed(self):
        for value in ["*", "192.0.2.0/24", "nginx", "bad", "fe80::1%eth0"]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                Settings(_env_file=None, TRUSTED_PROXY_IPS=[value])
