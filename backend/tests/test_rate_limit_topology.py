"""Executable evidence for the supported single-process quota boundary."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from app.middleware.rate_limit import ProcessLocalRateLimitMiddleware
from uvicorn import Config

ROOT = Path(__file__).resolve().parents[2]


class RateLimitTopologyTests(unittest.TestCase):
    def test_two_processes_each_admit_the_full_quota(self):
        script = """
import json
from app.middleware.rate_limit import ProcessLocalRateLimitMiddleware
m = ProcessLocalRateLimitMiddleware(None)
print(json.dumps([m._consume(('chat', '192.0.2.1'), 2, 60, 100.0) for _ in range(3)]))
"""
        results = []
        for _ in range(2):
            result = subprocess.run(
                [sys.executable, "-c", script], cwd=ROOT / "backend",
                env={**os.environ, "DATABASE_URL": "", "GEMINI_API_KEY": ""},
                capture_output=True, text=True, check=True, timeout=15,
            )
            results.append(json.loads(result.stdout))
        self.assertEqual(results, [[None, None, 60], [None, None, 60]])
        self.assertEqual(sum(value is None for row in results for value in row), 4)

    def test_concurrent_admission_does_not_exceed_quota(self):
        middleware = ProcessLocalRateLimitMiddleware(None)
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(
                lambda _: middleware._consume(("chat", "192.0.2.1"), 5, 60, 100.0),
                range(100),
            ))
        self.assertEqual(results.count(None), 5)
        self.assertEqual(results.count(60), 95)

    def test_restart_resets_quota_and_expiration_restores_it(self):
        original = ProcessLocalRateLimitMiddleware(None)
        key = ("chat", "192.0.2.1")
        self.assertIsNone(original._consume(key, 1, 60, 100.0))
        self.assertEqual(original._consume(key, 1, 60, 159.0), 1)
        restarted = ProcessLocalRateLimitMiddleware(None)
        self.assertIsNone(restarted._consume(key, 1, 60, 159.0))
        self.assertIsNone(original._consume(key, 1, 60, 160.0))

    def test_compose_enforces_one_worker_and_rejects_replica_scaling(self):
        source = (ROOT / "compose.yaml").read_text()
        backend = source.split("  backend:\n", 1)[1].split("  worker:\n", 1)[0]
        command = json.loads(re.search(r"command: (\[.*\])", backend).group(1))
        self.assertEqual(command[command.index("--workers") + 1], "1")
        self.assertIn("--no-proxy-headers", command)
        self.assertRegex(backend, r"(?m)^    container_name: companyos-ai-api$")
        self.assertIn("ipv4_address: 172.30.42.3", backend)
        with patch.dict(os.environ, WEB_CONCURRENCY="8"):
            config = Config("app.main:app", workers=int(command[command.index("--workers") + 1]), proxy_headers=False)
            self.assertEqual(config.workers, 1)
            self.assertFalse(config.proxy_headers)
