"""PostgreSQL full-text strategy over the existing authorized runtime chunks.

This correctness-first query computes an English tsvector per candidate. A small
corpus needs no GIN index; larger deployments can add a matching expression GIN
index (or a stored tsvector column) using the same ``english`` configuration.
PostgreSQL English stemming and punctuation/token rules can split or discard
parts of identifiers; exact punctuation-sensitive identifier lookup is not
guaranteed by full-text search.
"""

from __future__ import annotations

from sqlalchemy import Text, cast, func, select
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk, DocumentVersion
from app.services.document_retrieval import (
    _retrieval_conditions,
    RetrievalSource,
)
from app.services.retrieval_contracts import (
    RetrievalRequest,
    RetrievalScore,
    RetrievedEvidence,
    SourcePassage,
    StrategyRetrievalResult,
)


LEXICAL_STRATEGY_ID = "postgres_english_ts_rank"
LEXICAL_TEXT_SEARCH_CONFIG = "english"


class LexicalRetrievalStrategy:
    """Rank chunks by PostgreSQL English full-text relevance (higher is better)."""

    strategy_id = LEXICAL_STRATEGY_ID

    def __init__(self, *, embedding_model: str | None = None) -> None:
        self.embedding_model = embedding_model

    def _tsquery(self, query: str):
        return func.plainto_tsquery(LEXICAL_TEXT_SEARCH_CONFIG, query)

    def retrieve(self, session: Session, *, request: RetrievalRequest) -> StrategyRetrievalResult:
        top_k = request.top_k
        # The contract request carries the validated configured candidate limit.
        tsquery = self._tsquery(request.query)
        vector = func.to_tsvector(LEXICAL_TEXT_SEARCH_CONFIG, DocumentChunk.text)
        rank = func.ts_rank(vector, tsquery)
        model = self.embedding_model or _current_embedding_model()
        statement = (
            select(
                DocumentChunk.id.label("chunk_id"),
                DocumentChunk.text.label("chunk_text"),
                DocumentChunk.ordinal.label("chunk_ordinal"),
                DocumentChunk.page_number.label("page_number"),
                DocumentChunk.paragraph_number.label("paragraph_number"),
                DocumentChunk.heading.label("heading"),
                DocumentChunk.structural_metadata.label("structural_metadata"),
                Document.id.label("document_id"),
                Document.title.label("document_title"),
                Document.original_filename.label("original_filename"),
                DocumentVersion.id.label("document_version_id"),
                DocumentVersion.version_number.label("version_number"),
                rank.label("lexical_score"),
            )
            .join(DocumentVersion, DocumentChunk.document_version_id == DocumentVersion.id)
            .join(Document, Document.id == DocumentVersion.document_id)
            # Authorization and all Vector RAG lifecycle/model predicates run
            # inside this candidate SQL, before rank ordering and LIMIT.
            .where(*_retrieval_conditions(request.user, model), vector.op("@@")(tsquery))
            .order_by(rank.desc(), DocumentChunk.id.asc())
            .limit(top_k)
        )
        rows = session.execute(statement).mappings().all()
        evidence = []
        for position, row in enumerate(rows, 1):
            source = RetrievalSource(
                document_id=row["document_id"],
                document_title=row["document_title"],
                original_filename=row["original_filename"],
                document_version_id=row["document_version_id"],
                version_number=row["version_number"],
                chunk_id=row["chunk_id"],
                chunk_ordinal=row["chunk_ordinal"],
                page_number=row["page_number"],
                paragraph_number=row["paragraph_number"],
                heading=row["heading"],
                structural_metadata=row["structural_metadata"],
            )
            evidence.append(RetrievedEvidence(
                evidence_id=str(source.chunk_id),
                text=row["chunk_text"],
                rank=position,
                passages=(SourcePassage(source=source, text=row["chunk_text"]),),
                score=RetrievalScore(
                    value=float(row["lexical_score"]),
                    score_type="postgres_ts_rank_english",
                    direction="higher_is_better",
                ),
            ))
        return StrategyRetrievalResult(strategy_id=self.strategy_id, evidence=tuple(evidence))


class OrLexicalRetrievalStrategy(LexicalRetrievalStrategy):
    """Experimental disjunction of PostgreSQL-normalized plain query lexemes.

    Only PostgreSQL's canonical conjunction separators are changed. Raw input
    is bound to plainto_tsquery, never interpreted as tsquery syntax. English
    parser lexemes contain no whitespace, so the spaced separator cannot occur
    inside one quoted lexeme. Empty queries remain empty, not match-all.
    """

    strategy_id = "postgres_english_ts_rank_or_v1"

    def _tsquery(self, query: str):
        normalized = super()._tsquery(query)
        return cast(func.replace(cast(normalized, Text), " & ", " | "), TSQUERY)


def _current_embedding_model() -> str:
    from app.config import get_settings

    return get_settings().GEMINI_EMBEDDING_MODEL
