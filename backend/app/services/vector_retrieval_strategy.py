"""Contract adapter for the existing permission-filtered exact vector retriever."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.services.document_retrieval import DocumentRetrievalService
from app.services.embedding_service import GeminiEmbeddingService
from app.services.retrieval_contracts import (
    RetrievalRequest,
    RetrievalScore,
    RetrievedEvidence,
    SourcePassage,
    StrategyRetrievalResult,
)


VECTOR_STRATEGY_ID = "exact_pgvector_cosine"


class VectorRetrievalStrategy:
    """Adapt the production retriever without changing its query or result order."""

    strategy_id = VECTOR_STRATEGY_ID

    def __init__(
        self,
        embedding_service: GeminiEmbeddingService | None = None,
        *,
        embedding_model: str | None = None,
        retrieval_service: DocumentRetrievalService | None = None,
    ) -> None:
        self.embedding_service = embedding_service
        self.embedding_model = embedding_model
        self.retrieval_service = retrieval_service

    def retrieve(
        self, session: Session, *, request: RetrievalRequest
    ) -> StrategyRetrievalResult:
        # The existing service owns query embedding, authorization SQL, lifecycle
        # predicates, exact cosine ordering, UUID tie breaking, and error behavior.
        service = self.retrieval_service
        if service is None or service.top_k != request.top_k:
            service = DocumentRetrievalService(
                self.embedding_service if service is None else service.embedding_service,
                top_k=request.top_k,
                embedding_model=self.embedding_model if service is None else service.embedding_model,
            )
        results = service.retrieve(session, query=request.query, user=request.user)
        return StrategyRetrievalResult(
            strategy_id=self.strategy_id,
            evidence=tuple(
                RetrievedEvidence(
                    evidence_id=str(item.source.chunk_id),
                    text=item.text,
                    rank=rank,
                    passages=(SourcePassage(source=item.source, text=item.text),),
                    score=RetrievalScore(
                        value=item.cosine_distance,
                        score_type="cosine_distance",
                        direction="lower_is_better",
                    ),
                )
                for rank, item in enumerate(results, 1)
            ),
        )
