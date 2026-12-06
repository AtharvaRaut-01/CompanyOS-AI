"""Budgeted use of the existing Gemini embedding service in isolated benchmarks."""
from __future__ import annotations
import hashlib
from time import perf_counter_ns
import time
from datetime import datetime, UTC
from email.utils import parsedate_to_datetime
import math
import httpx
from google.genai import errors
from app.services.benchmark_embedding_cache import EmbeddingCache, embedding_config

from app.services.embedding_service import GeminiEmbeddingService, EmbeddingServiceError


class _Models:
    def __init__(self, underlying, owner):
        self.underlying, self.owner = underlying, owner

    def embed_content(self, **kwargs):
        owner = self.owner
        if owner.attempted >= owner.maximum_requests:
            owner.prevented += 1
            raise EmbeddingServiceError('benchmark_request_budget_exhausted', 'Embedding request budget exhausted.', retriable=False)
        owner.wait_for_dispatch()
        owner.attempted += 1  # reserve before dispatch
        owner.next_dispatch = owner.clock() + owner.request_interval_seconds
        try:
            response = self.underlying.embed_content(**kwargs)
        except Exception as error:
            owner.failed += 1
            status = error.code if isinstance(error, errors.APIError) else None
            retry_after = None
            if status == 429:
                response = getattr(error, 'response', None)
                headers = getattr(response, 'headers', {}) or {}
                raw = headers.get('retry-after')
                try:
                    retry_after = float(raw)
                except (ValueError, TypeError):
                    try:
                        retry_after = (parsedate_to_datetime(raw)-datetime.now(UTC)).total_seconds()
                    except (ValueError, TypeError, OverflowError):
                        pass
                if retry_after is not None and (not math.isfinite(retry_after) or retry_after < 0):
                    retry_after = None
                delay = max(retry_after or 0, min(60, 5 * 2 ** min(4,owner.attempted-owner.operation_start-1)))
                owner.next_dispatch = max(owner.next_dispatch, owner.clock()+delay)
            owner.diagnostics.append(dict(stage=owner.stage, input_sha256=owner.input_hash,
                document=owner.document_identity, attempt=owner.attempted,
                retry_attempt=owner.attempted-owner.operation_start,
                exception_class=('timeout' if isinstance(error, httpx.TimeoutException) else
                    'transport' if isinstance(error, httpx.TransportError) else
                    'provider_http' if isinstance(error, errors.APIError) else 'sdk_exception'),
                http_status=status, retry_after_seconds=retry_after, retryable=isinstance(error,httpx.TransportError) or
                    (isinstance(status,int) and (status in (408,429) or status>=500))))
            raise
        owner.successful += 1
        return response


class _Client:
    def __init__(self, underlying, owner):
        self.models = _Models(underlying.models, owner)


class BudgetedGeminiEmbeddingService(GeminiEmbeddingService):
    """Count every service attempt; SDK transport retries must be disabled."""

    def __init__(self, *, maximum_requests: int, cache_path=None, document_identities=None,
                 request_interval_seconds=0, clock=time.monotonic, **kwargs):
        if not 1 <= maximum_requests <= 132:
            raise ValueError('live budget must be between one and 132 requests')
        super().__init__(**kwargs)
        self.clock = clock
        self.request_interval_seconds = request_interval_seconds
        self.next_dispatch = clock()
        self.deadline = clock()+900
        self.original_sleep = self._sleep
        self._sleep = self.bounded_sleep
        self.maximum_requests = maximum_requests
        self.attempted = self.successful = self.failed = self.prevented = 0
        self.embedding_inputs = 0
        self.retries = 0
        self.cache = EmbeddingCache(cache_path) if cache_path else None
        self.document_identities = document_identities or {}
        self.stage = 'document'
        self.input_hash = None
        self.document_identity = None
        self.operation_start = 0
        self.diagnostics = []
        self.cached_preparation_ns = self.uncached_preparation_ns = 0

    def reset_deadline(self):
        self.deadline = self.clock()+900

    def bounded_sleep(self, seconds):
        if self.clock()+seconds >= self.deadline:
            raise EmbeddingServiceError('benchmark_elapsed_limit','Benchmark provider time limit reached.',retriable=False)
        self.original_sleep(seconds)

    def wait_for_dispatch(self):
        delay = max(0,self.next_dispatch-self.clock())
        if delay > 60:
            raise EmbeddingServiceError('benchmark_retry_after_limit','Provider requested a delay beyond benchmark policy.',retriable=False)
        self.bounded_sleep(delay)

    def count_tokens(self, text: str) -> int:
        # Fixed offline counter avoids thousands of unbudgeted token-count requests.
        return len(text.split())

    def embed_texts(self, texts, *, document_title):
        self.embedding_inputs += len(texts)
        vectors = []
        for text in texts:
            started = perf_counter_ns()
            config = embedding_config(text, document_title, self.settings.GEMINI_EMBEDDING_MODEL, self.stage)
            self.input_hash = config['input_sha256']
            self.document_identity = self.document_identities.get(document_title)
            use_cache = self.cache is not None and self.stage == 'document'
            vector = self.cache.get(config) if use_cache else None
            hit = vector is not None
            if not hit:
                try:
                    vector = super().embed_texts([text], document_title=document_title)[0]
                    if not any(value != 0 for value in vector):
                        raise EmbeddingServiceError('invalid_embedding_values', 'Embedding vector has zero magnitude.', retriable=False)
                    if use_cache:
                        self.cache.put(config, vector)
                except EmbeddingServiceError as error:
                    self.diagnostics.append(dict(stage=self.stage,input_sha256=self.input_hash,
                        document=self.document_identity,category=error.code,retryable=error.retriable,
                        attempted=self.attempted))
                    raise
                finally:
                    if self.stage == 'document':
                        self.uncached_preparation_ns += perf_counter_ns()-started
            elif self.stage == 'document':
                self.cached_preparation_ns += perf_counter_ns()-started
            vectors.append(vector)
        return vectors

    def _configured_client(self):
        return _Client(super()._configured_client(), self)

    def _invoke(self, operation):
        before = self.attempted
        self.operation_start = before
        try:
            return super()._invoke(operation)
        finally:
            self.retries += max(0, self.attempted - before - 1)

    def budget_metadata(self):
        return dict(embedding_inputs=self.embedding_inputs, maximum_requests=self.maximum_requests,
                    attempted=self.attempted, successful=self.successful, failed=self.failed,
                    prevented=self.prevented, retries=self.retries)

    def recovery_metadata(self):
        return dict(cache=self.cache.metadata() if self.cache else None,
                    cached_preparation_ns=self.cached_preparation_ns,
                    uncached_preparation_ns=self.uncached_preparation_ns, diagnostics=self.diagnostics)
