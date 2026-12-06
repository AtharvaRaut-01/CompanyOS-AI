"""Sequential hybrid retrieval over two SQL-authorized candidate pools."""
from dataclasses import dataclass, replace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Role
from app.services.document_retrieval import MAX_TOP_K
from app.services.embedding_service import GeminiEmbeddingService
from app.services.lexical_retrieval_strategy import LexicalRetrievalStrategy, OrLexicalRetrievalStrategy
from app.services.reciprocal_rank_fusion import DEFAULT_RRF_K, reciprocal_rank_fusion
from app.services.retrieval_contracts import RetrievalRequest, StrategyRetrievalResult
from app.services.retrieval_revalidation import (
    RetrievalAuthorizationError, current_retrieval_user, revalidate_sources,
)
from app.services.vector_retrieval_strategy import VectorRetrievalStrategy


@dataclass(frozen=True, kw_only=True)
class HybridConfig:
    vector_depth: int = 20
    lexical_depth: int = 20
    k: int = DEFAULT_RRF_K

    def __post_init__(self):
        for depth in (self.vector_depth, self.lexical_depth):
            if type(depth) is not int or not 1 <= depth <= MAX_TOP_K:
                raise ValueError(f"candidate depth must be an integer between 1 and {MAX_TOP_K}")
        if type(self.k) is not int or self.k <= 0:
            raise ValueError("k must be a positive integer")


class HybridRetrievalStrategy:
    strategy_id = "hybrid_vector_lexical_rrf"
    lexical_strategy_class = LexicalRetrievalStrategy

    def __init__(self, embedding_service: GeminiEmbeddingService | None = None, *,
                 embedding_model: str | None = None, config: HybridConfig = HybridConfig()):
        self.config = config
        settings = getattr(embedding_service, "settings", None) or get_settings()
        self.embedding_model = embedding_model or settings.GEMINI_EMBEDDING_MODEL
        self.vector = VectorRetrievalStrategy(embedding_service, embedding_model=self.embedding_model)
        self.lexical = self.lexical_strategy_class(embedding_model=self.embedding_model)

    def retrieve(self, session: Session, *, request: RetrievalRequest) -> StrategyRetrievalResult:
        if session.new or session.dirty or session.deleted:
            raise ValueError("hybrid retrieval requires a session without pending writes")
        rankings = []
        components = {}
        with session.no_autoflush:
            user = current_retrieval_user(session, request.user.id)
            for strategy, depth in ((self.vector, self.config.vector_depth),
                                    (self.lexical, self.config.lexical_depth)):
                effective_depth = max(depth, request.top_k)
                child_request = replace(request, user=user, top_k=effective_depth)
                result = strategy.retrieve(session, request=child_request)
                if (not isinstance(result, StrategyRetrievalResult)
                        or result.strategy_id != strategy.strategy_id
                        or len(result.evidence) > effective_depth):
                    raise ValueError("invalid child retrieval result")
                rankings.append(result.evidence)
                components[strategy.strategy_id] = {
                    "configured_depth": depth, "effective_depth": effective_depth,
                    "ranking": [item.evidence_id for item in result.evidence],
                }
            fused = reciprocal_rank_fusion(rankings, k=self.config.k, top_k=request.top_k)
            # READ COMMITTED may expose different snapshots. Check the entire
            # union, including IDs emitted in diagnostics, before returning it.
            current = current_retrieval_user(session, user.id)
            role = session.scalar(
                select(Role).where(Role.id == current.role_id)
                .with_for_update(read=True).execution_options(populate_existing=True)
            )
            if role is None:
                raise RetrievalAuthorizationError("Benchmark user access changed")
            revalidate_sources(session, current, tuple(item for group in rankings for item in group),
                               embedding_model=self.embedding_model)
        return replace(fused, strategy_id=self.strategy_id,
                       metadata={**fused.metadata, "components": components, "top_k": request.top_k})


class OrHybridRetrievalStrategy(HybridRetrievalStrategy):
    """Explicit experimental OR branch; inherits full-union security checks."""

    strategy_id = "hybrid_vector_lexical_or_rrf_v1"
    lexical_strategy_class = OrLexicalRetrievalStrategy
