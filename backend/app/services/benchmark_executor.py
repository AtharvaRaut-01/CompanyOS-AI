"""Internal, stateless execution of one authorized RAG benchmark query."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter_ns
from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import User
from app.services.hybrid_retrieval_strategy import HybridRetrievalStrategy
from app.services.retrieval_revalidation import (
    RetrievalAuthorizationError as BenchmarkAuthorizationError,
    current_retrieval_user, revalidate_sources,
)
from app.services.document_retrieval import DEFAULT_TOP_K, RetrievalSource
from app.services.grounded_vector_evidence import (
    INSUFFICIENT_EVIDENCE_RESPONSE,
    cited_vector_evidence,
    prepare_vector_evidence,
    vector_source,
)
from app.services.llm_service import GroundedEvidence, GroundedGeneration, generate_grounded_response
from app.services.retrieval_contracts import RetrievalRequest, RetrievalStrategy, RetrievedEvidence
from app.services.vector_retrieval_strategy import VectorRetrievalStrategy


@dataclass(frozen=True, kw_only=True)
class BenchmarkExecutionRequest:
    query: str
    user: User
    top_k: int = DEFAULT_TOP_K
    mode: Literal["retrieval_only", "retrieval_and_generation"] = "retrieval_only"

    def __post_init__(self) -> None:
        RetrievalRequest(query=self.query, user=self.user, top_k=self.top_k)
        if self.mode not in ("retrieval_only", "retrieval_and_generation"):
            raise ValueError("Unsupported benchmark execution mode")


@dataclass(frozen=True, kw_only=True)
class BenchmarkExecutionResult:
    strategy_id: str
    query: str
    mode: Literal["retrieval_only", "retrieval_and_generation"]
    status: Literal["retrieved", "grounded", "insufficient_evidence"]
    retrieved_evidence: tuple[RetrievedEvidence, ...]
    supplied_evidence: tuple[GroundedEvidence, ...]
    answer: str | None
    citations: tuple[RetrievalSource, ...]
    abstained: bool | None
    retrieval_ns: int
    preparation_ns: int | None
    generation_ns: int | None
    total_ns: int


class BenchmarkExecutor:
    """Caller owns authentication, the Session transaction, and result storage."""

    def __init__(
        self,
        retrieval_strategy: RetrievalStrategy,
        *,
        generate: Callable[[str, tuple[GroundedEvidence, ...]], GroundedGeneration] = generate_grounded_response,
    ) -> None:
        self.retrieval_strategy = retrieval_strategy
        self.generate = generate

    def _revalidate(
        self, session: Session, user_id: UUID,
        candidates: tuple[RetrievedEvidence, ...],
    ) -> None:
        model = None
        if isinstance(self.retrieval_strategy, VectorRetrievalStrategy):
            for candidate in candidates:
                vector_source(candidate)
            service = self.retrieval_strategy.retrieval_service
            model = (
                service.embedding_model if service is not None
                else self.retrieval_strategy.embedding_model
                or getattr(getattr(self.retrieval_strategy.embedding_service, "settings", None), "GEMINI_EMBEDDING_MODEL", None)
                or get_settings().GEMINI_EMBEDDING_MODEL
            )
        elif isinstance(self.retrieval_strategy, HybridRetrievalStrategy):
            model = self.retrieval_strategy.embedding_model
        with session.no_autoflush:
            user = current_retrieval_user(session, user_id)
            revalidate_sources(session, user, candidates, embedding_model=model)

    def execute(
        self, session: Session, *, request: BenchmarkExecutionRequest,
    ) -> BenchmarkExecutionResult:
        if session.new or session.dirty or session.deleted:
            raise ValueError("Benchmark execution requires a session without pending writes")
        started = perf_counter_ns()
        user_id = request.user.id
        retrieval_request = RetrievalRequest(
            query=request.query, user=request.user, top_k=request.top_k,
        )
        retrieval_started = perf_counter_ns()
        with session.no_autoflush:
            retrieval = self.retrieval_strategy.retrieve(
                session,
                request=retrieval_request,
            )
        retrieved_at = perf_counter_ns()
        candidates = retrieval.evidence

        if request.mode == "retrieval_only":
            self._revalidate(session, user_id, candidates)
            return BenchmarkExecutionResult(
                strategy_id=retrieval.strategy_id, query=request.query, mode=request.mode,
                status="retrieved", retrieved_evidence=candidates, supplied_evidence=(),
                answer=None, citations=(), abstained=None,
                retrieval_ns=retrieved_at - retrieval_started, preparation_ns=None,
                generation_ns=None, total_ns=perf_counter_ns() - started,
            )

        supplied, prompt_evidence = prepare_vector_evidence(candidates)
        prepared_at = perf_counter_ns()
        # Lock authorized source rows before handing passages to a provider.
        # The caller must end its transaction after consuming this result.
        self._revalidate(session, user_id, candidates)
        answer = INSUFFICIENT_EVIDENCE_RESPONSE
        cited: tuple[RetrievedEvidence, ...] = ()
        generation_ns: int | None = None
        if prompt_evidence:
            generation_started = perf_counter_ns()
            generated = self.generate(request.query, prompt_evidence)
            generation_ns = perf_counter_ns() - generation_started
            cited = cited_vector_evidence(supplied, generated.citation_ids)
            if cited:
                answer = generated.answer

        self._revalidate(session, user_id, candidates)
        return BenchmarkExecutionResult(
            strategy_id=retrieval.strategy_id, query=request.query, mode=request.mode,
            status="grounded" if cited else "insufficient_evidence",
            retrieved_evidence=candidates, supplied_evidence=prompt_evidence,
            answer=answer, citations=tuple(vector_source(item) for item in cited),
            abstained=not bool(cited), retrieval_ns=retrieved_at - retrieval_started,
            preparation_ns=prepared_at - retrieved_at, generation_ns=generation_ns,
            total_ns=perf_counter_ns() - started,
        )
