import unittest
from types import SimpleNamespace

from google.genai import errors

from app.config import Settings
from app.services.embedding_service import (
    EMBEDDING_DIMENSIONS,
    EmbeddingServiceError,
    GeminiEmbeddingService,
)


class FakeModels:
    def __init__(self, *, vectors=None, token_count=12, failures=()):
        self.vectors = list(vectors or [[0.25] * EMBEDDING_DIMENSIONS])
        self.token_count = token_count
        self.failures = list(failures)
        self.embedding_requests = []
        self.token_requests = []

    def count_tokens(self, **kwargs):
        self.token_requests.append(kwargs)
        return SimpleNamespace(total_tokens=self.token_count)

    def embed_content(self, **kwargs):
        self.embedding_requests.append(kwargs)
        if self.failures:
            raise self.failures.pop(0)
        values = self.vectors.pop(0)
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=values)]
        )


class EmbeddingServiceTests(unittest.TestCase):
    def make_service(self, models, *, settings=None, sleep=None):
        client = SimpleNamespace(models=models)
        return GeminiEmbeddingService(
            settings=settings or Settings(GEMINI_API_KEY="test-key"),
            client=client,
            sleep=sleep or (lambda _delay: None),
        )

    def test_counts_tokens_and_requests_one_768_dimension_vector_per_text(self):
        models = FakeModels(vectors=[[0.1] * 768, [0.2] * 768])
        service = self.make_service(models)

        self.assertEqual(service.count_tokens("policy text"), 12)
        vectors = service.embed_texts(
            ["first chunk", "second chunk"],
            document_title="Employee Guide",
        )

        self.assertEqual(len(vectors), 2)
        self.assertEqual([len(vector) for vector in vectors], [768, 768])
        self.assertEqual(len(models.embedding_requests), 2)
        first_request = models.embedding_requests[0]
        self.assertEqual(first_request["model"], "gemini-embedding-2")
        self.assertEqual(
            first_request["contents"],
            "title: Employee Guide | text: first chunk",
        )
        self.assertEqual(
            first_request["config"].output_dimensionality,
            EMBEDDING_DIMENSIONS,
        )

    def test_retries_transient_provider_error_with_bounded_retry(self):
        models = FakeModels(
            failures=[errors.APIError(code=429, response_json={})],
        )
        delays = []
        service = self.make_service(
            models,
            settings=Settings(
                GEMINI_API_KEY="test-key",
                DOCUMENT_EMBEDDING_MAX_RETRIES=1,
                DOCUMENT_EMBEDDING_RETRY_BACKOFF_SECONDS=0.25,
            ),
            sleep=delays.append,
        )

        vectors = service.embed_texts(["chunk"], document_title="Policy")

        self.assertEqual(len(vectors), 1)
        self.assertEqual(len(models.embedding_requests), 2)
        self.assertEqual(delays, [0.25])

    def test_rejects_invalid_dimension_and_non_finite_values(self):
        for values in ([0.1, 0.2], [float("nan")] * 768):
            with self.subTest(vector_size=len(values)):
                service = self.make_service(FakeModels(vectors=[values]))
                with self.assertRaises(EmbeddingServiceError):
                    service.embed_texts(["chunk"], document_title="Policy")

    def test_transport_failure_exhausts_exact_budget(self):
        import httpx
        models = FakeModels(failures=[httpx.ReadTimeout("private")] * 2)
        service = self.make_service(models, settings=Settings(DOCUMENT_EMBEDDING_MAX_RETRIES=1))
        with self.assertRaises(EmbeddingServiceError) as caught:
            service.embed_texts(["fixture"], document_title="fixture")
        self.assertTrue(caught.exception.retriable)
        self.assertEqual(len(models.embedding_requests), 2)
        self.assertNotIn("private", str(caught.exception))

    def test_rejects_provider_authentication_error_without_retry(self):
        models = FakeModels(
            failures=[errors.APIError(code=403, response_json={})],
        )
        service = self.make_service(
            models,
            settings=Settings(
                GEMINI_API_KEY="test-key",
                DOCUMENT_EMBEDDING_MAX_RETRIES=2,
            ),
        )

        with self.assertRaises(EmbeddingServiceError) as context:
            service.embed_texts(["chunk"], document_title="Policy")

        self.assertEqual(context.exception.code, "embedding_authentication")
        self.assertEqual(len(models.embedding_requests), 1)


if __name__ == "__main__":
    unittest.main()
