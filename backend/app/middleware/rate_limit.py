from __future__ import annotations

import json
import math
import threading
import time
from collections import deque
from collections.abc import Callable

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import get_settings


Policy = tuple[str, int, int]


def _policy(scope: Scope) -> tuple[str, int, int] | None:
    if scope.get("type") != "http" or scope.get("method") != "POST":
        return None
    settings = get_settings()
    path = scope.get("path", "")
    policies: dict[str, tuple[str, int, int]] = {
        "/api/auth/login": (
            "login",
            settings.RATE_LIMIT_LOGIN_REQUESTS,
            settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
        ),
        "/api/auth/change-password": (
            "password-change",
            settings.RATE_LIMIT_PASSWORD_CHANGE_REQUESTS,
            settings.RATE_LIMIT_PASSWORD_CHANGE_WINDOW_SECONDS,
        ),
        "/api/chat": (
            "chat",
            settings.RATE_LIMIT_CHAT_REQUESTS,
            settings.RATE_LIMIT_CHAT_WINDOW_SECONDS,
        ),
        "/api/admin/users": (
            "admin-provision",
            settings.RATE_LIMIT_ADMIN_PROVISION_REQUESTS,
            settings.RATE_LIMIT_ADMIN_PROVISION_WINDOW_SECONDS,
        ),
        "/api/documents": (
            "document-upload",
            settings.RATE_LIMIT_DOCUMENT_UPLOAD_REQUESTS,
            settings.RATE_LIMIT_DOCUMENT_UPLOAD_WINDOW_SECONDS,
        ),
    }
    return policies.get(path)


class ProcessLocalRateLimitMiddleware:
    """Sliding-window, per-process limits using the resolved ASGI client identity."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self._clock = clock
        self._lock = threading.Lock()
        self._windows: dict[tuple[str, str], deque[float]] = {}
        self._request_count = 0

    def _consume(
        self,
        key: tuple[str, str],
        limit: int,
        window_seconds: int,
        now: float,
    ) -> int | None:
        with self._lock:
            events = self._windows.setdefault(key, deque())
            cutoff = now - window_seconds
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                return max(1, math.ceil(window_seconds - (now - events[0])))
            events.append(now)
            self._request_count += 1
            if self._request_count % 256 == 0:
                stale = [bucket for bucket, times in self._windows.items() if not times or times[-1] <= now - 86400]
                for bucket in stale:
                    self._windows.pop(bucket, None)
                if len(self._windows) > 10_000:
                    oldest = sorted(
                        self._windows,
                        key=lambda bucket: self._windows[bucket][-1],
                    )[: len(self._windows) - 8_000]
                    for bucket in oldest:
                        self._windows.pop(bucket, None)
            return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        policy = _policy(scope)
        if policy is None:
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        client_ip = client[0] if client else "unknown"
        bucket, limit, window_seconds = policy
        retry_after = self._consume(
            (bucket, client_ip), limit, window_seconds, self._clock()
        )
        if retry_after is None:
            await self.app(scope, receive, send)
            return
        body = json.dumps({"detail": "Too many requests. Please try again later."}).encode()
        await send({
            "type": "http.response.start",
            "status": 429,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"retry-after", str(retry_after).encode("ascii")),
            ],
        })
        await send({"type": "http.response.body", "body": body, "more_body": False})
