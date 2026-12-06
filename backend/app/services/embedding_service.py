from __future__ import annotations

import math
import httpx
import time
from collections.abc import Callable, Sequence
from functools import lru_cache
from typing import TypeVar

from google import genai
from google.genai import errors, types

from app.config import Settings, get_settings


EMBEDDING_DIMENSIONS = 768
_TRANSIENT_HTTP_CODES = frozenset({408, 429})
_Result = TypeVar("_Result")


class EmbeddingServiceError(Exception):
    def __init__(
        self,
        code: str,
        safe_message: str,
        *,
        retriable: bool,
    ) -> None:
        super().__init__(safe_message)
        self.code = code
        self.safe_message = safe_message
        self.retriable = retriable


@lru_cache
def _get_client(api_key: str) -> genai.Client:
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=30_000, retry_options=types.HttpRetryOptions(attempts=1)),
    )


class GeminiEmbeddingService:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        client: genai.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings or get_settings()
        self._client = client
        self._sleep = sleep

    def count_tokens(self, text: str) -> int:
        if not text.strip():
            return 0
        response = self._invoke(
            lambda client: client.models.count_tokens(
                model=self.settings.GEMINI_EMBEDDING_MODEL,
                contents=text,
            )
        )
        if response.total_tokens is None or response.total_tokens < 0:
            raise EmbeddingServiceError(
                "invalid_token_count_response",
                "The embedding provider returned an invalid token count.",
                retriable=False,
            )
        return response.total_tokens

    def embed_texts(
        self,
        texts: Sequence[str],
        *,
        document_title: str,
    ) -> list[list[float]]:
        if not texts:
            return []
        if any(not text.strip() for text in texts):
            raise EmbeddingServiceError(
                "empty_embedding_input",
                "Empty document chunks cannot be embedded.",
                retriable=False,
            )

        vectors: list[list[float]] = []
        for text in texts:
            prepared_text = f"title: {document_title or 'none'} | text: {text}"
            response = self._invoke(
                lambda client, content=prepared_text: client.models.embed_content(
                    model=self.settings.GEMINI_EMBEDDING_MODEL,
                    contents=content,
                    config=types.EmbedContentConfig(
                        output_dimensionality=EMBEDDING_DIMENSIONS,
                    ),
                )
            )
            embeddings = response.embeddings or []
            if len(embeddings) != 1 or embeddings[0].values is None:
                raise EmbeddingServiceError(
                    "invalid_embedding_response",
                    "The embedding provider returned an invalid response.",
                    retriable=False,
                )
            try:
                vector = [float(value) for value in embeddings[0].values]
            except (TypeError, ValueError, OverflowError):
                raise EmbeddingServiceError("invalid_embedding_values", "Invalid embedding values.", retriable=False) from None
            if len(vector) != EMBEDDING_DIMENSIONS:
                raise EmbeddingServiceError(
                    "invalid_embedding_dimensions",
                    "The embedding provider returned an unexpected vector dimension.",
                    retriable=False,
                )
            if not all(math.isfinite(value) for value in vector):
                raise EmbeddingServiceError(
                    "invalid_embedding_values",
                    "The embedding provider returned invalid vector values.",
                    retriable=False,
                )
            vectors.append(vector)
        return vectors

    def _invoke(self, operation: Callable[[genai.Client], _Result]) -> _Result:
        client = self._configured_client()
        for attempt in range(self.settings.DOCUMENT_EMBEDDING_MAX_RETRIES + 1):
            try:
                return operation(client)
            except (errors.APIError, httpx.TransportError) as error:
                retriable = isinstance(error, httpx.TransportError) or (
                    error.code in _TRANSIENT_HTTP_CODES
                    or (error.code is not None and error.code >= 500)
                )
                if not retriable:
                    code = (
                        "embedding_authentication"
                        if error.code in {401, 403}
                        else "embedding_request_rejected"
                    )
                    message = (
                        "Gemini embedding authentication failed."
                        if error.code in {401, 403}
                        else "Gemini rejected the embedding request."
                    )
                    raise EmbeddingServiceError(
                        code,
                        message,
                        retriable=False,
                    ) from None
                if attempt >= self.settings.DOCUMENT_EMBEDDING_MAX_RETRIES:
                    raise EmbeddingServiceError(
                        "embedding_provider_unavailable",
                        "Gemini embedding is temporarily unavailable.",
                        retriable=True,
                    ) from None
                delay = min(
                    self.settings.DOCUMENT_EMBEDDING_RETRY_BACKOFF_SECONDS
                    * (2**attempt),
                    self.settings.DOCUMENT_EMBEDDING_MAX_RETRY_BACKOFF_SECONDS,
                )
                self._sleep(delay)
        raise AssertionError("Embedding retry loop exited unexpectedly.")

    def _configured_client(self) -> genai.Client:
        if self._client is not None:
            return self._client
        api_key = self.settings.GEMINI_API_KEY
        if api_key is None or not api_key.get_secret_value().strip():
            raise EmbeddingServiceError(
                "embedding_not_configured",
                "Gemini embedding is not configured.",
                retriable=False,
            )
        self._client = _get_client(api_key.get_secret_value())
        return self._client
