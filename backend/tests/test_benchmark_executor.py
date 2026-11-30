"""Stateless executor tests with synthetic evidence and mocked generation."""

from __future__ import annotations

from unittest.mock import Mock, patch
import uuid

import pytest
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Conversation, Document, DocumentChunk, DocumentVersion, Message, Role, User
from app.services.benchmark_executor import (
    BenchmarkAuthorizationError, BenchmarkExecutionRequest, BenchmarkExecutor,
)
from app.services.document_retrieval import RetrievalSource
from app.services.embedding_service import EmbeddingServiceError
from app.services.llm_service import GroundedGeneration, LLMProviderError
from app.services.retrieval_contracts import (
    RetrievedEvidence, RetrievalScore, SourcePassage, StrategyRetrievalResult,
)


@pytest.fixture
def corpus():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        role = Role(name="employee")
        user = User(name="Synthetic User", email="benchmark@example.test", password_hash="unused", role=role, is_verified=True)
        document = Document(owner=user, title="Synthetic Policy", original_filename="policy.txt", visibility="COMPANY")
        version = DocumentVersion(
            document=document, version_number=1, content_hash="a" * 64,
            storage_key="synthetic/policy.txt", file_size=30,
            extraction_status="complete", embedding_status="complete",
            embedding_model="gemini-embedding-2", embedding_dimensions=768,
        )
        document.active_version = version
        chunk = DocumentChunk(ordinal=0, text="Synthetic policy states 20 days.", embedding=[1.0] + [0.0] * 767)
        version.chunks.append(chunk)
        session.add(document)
        session.commit()
        source = RetrievalSource(
            document_id=document.id, document_title=document.title,
            original_filename=document.original_filename, document_version_id=version.id,
            version_number=1, chunk_id=chunk.id, chunk_ordinal=0,
            page_number=1, paragraph_number=2, heading="Leave", structural_metadata={},
        )
        evidence = RetrievedEvidence(
            evidence_id=str(chunk.id), text=chunk.text, rank=1,
            passages=(SourcePassage(source=source, text=chunk.text),),
            score=RetrievalScore(value=0.1, score_type="cosine_distance", direction="lower_is_better"),
        )
        yield session, user, document, evidence
    engine.dispose()


def strategy_with(*evidence):
    strategy = Mock()
    strategy.retrieve.return_value = StrategyRetrievalResult(
        strategy_id="exact_pgvector_cosine", evidence=tuple(evidence),
    )
    return strategy


def request(user, *, query="Independent query", mode="retrieval_only", top_k=5):
    return BenchmarkExecutionRequest(query=query, user=user, top_k=top_k, mode=mode)


def test_retrieval_only_forwards_context_once_without_generation_or_commit(corpus):
    session, user, _, evidence = corpus
    strategy = strategy_with(evidence)
    generate = Mock(side_effect=AssertionError("generation must not run"))
    with patch.object(session, "commit", side_effect=AssertionError("executor committed")):
        result = BenchmarkExecutor(strategy, generate=generate).execute(
            session, request=request(user, top_k=3),
        )
    strategy.retrieve.assert_called_once()
    forwarded = strategy.retrieve.call_args.kwargs["request"]
    assert forwarded.query == "Independent query" and forwarded.user is user and forwarded.top_k == 3
    assert result.status == "retrieved" and result.retrieved_evidence == (evidence,)
    assert result.supplied_evidence == () and result.answer is None
    assert result.citations == () and result.abstained is None
    assert result.preparation_ns is None and result.generation_ns is None
    assert 0 <= result.retrieval_ns <= result.total_ns
    generate.assert_not_called()
    assert session.scalar(select(func.count()).select_from(Conversation)) == 0
    assert session.scalar(select(func.count()).select_from(Message)) == 0


def test_generation_uses_original_chunk_citation_and_prompt_evidence(corpus):
    session, user, _, evidence = corpus
    blank = RetrievedEvidence(
        evidence_id=str(uuid.uuid4()), text=" ", rank=2,
        passages=(SourcePassage(source=RetrievalSource(
            **{**evidence.passages[0].source.__dict__, "chunk_id": uuid.uuid4()}
        ), text=" "),),
    )
    # A blank candidate is retrieved but excluded from the generation prompt.
    blank_source = blank.passages[0].source
    blank = RetrievedEvidence(evidence_id=str(blank_source.chunk_id), text=" ", rank=2, passages=blank.passages)
    strategy = strategy_with(evidence, blank)
    generate = Mock(return_value=GroundedGeneration(answer="20 days", citation_ids=[evidence.evidence_id, evidence.evidence_id]))
    # The synthetic blank candidate needs a real backing chunk for revalidation.
    session.add(DocumentChunk(
        id=blank_source.chunk_id, document_version_id=blank_source.document_version_id,
        ordinal=1, text=" ", embedding=[1.0] + [0.0] * 767,
    ))
    session.flush()
    result = BenchmarkExecutor(strategy, generate=generate).execute(
        session, request=request(user, mode="retrieval_and_generation"),
    )
    assert result.status == "grounded" and result.answer == "20 days"
    assert result.retrieved_evidence == (evidence, blank)
    assert len(result.supplied_evidence) == 1
    assert result.supplied_evidence[0].source_id == str(evidence.passages[0].source.chunk_id)
    assert result.supplied_evidence[0].text == evidence.passages[0].text
    assert result.citations == (evidence.passages[0].source,)
    assert result.abstained is False and result.generation_ns is not None
    assert 0 <= result.preparation_ns <= result.total_ns
    generate.assert_called_once()
    assert generate.call_args.args[0] == "Independent query"


@pytest.mark.parametrize("ids", [[], ["fabricated-id"]])
def test_invalid_or_empty_citations_abstain(corpus, ids):
    session, user, _, evidence = corpus
    result = BenchmarkExecutor(
        strategy_with(evidence), generate=lambda *_: GroundedGeneration(answer="Unsupported", citation_ids=ids),
    ).execute(session, request=request(user, mode="retrieval_and_generation"))
    assert result.status == "insufficient_evidence" and result.abstained is True
    assert result.citations == () and "couldn't find relevant information" in result.answer


def test_empty_retrieval_abstains_without_calling_generation(corpus):
    session, user, _, _ = corpus
    generate = Mock(side_effect=AssertionError("generation must not run"))
    result = BenchmarkExecutor(strategy_with(), generate=generate).execute(
        session, request=request(user, mode="retrieval_and_generation"),
    )
    assert result.status == "insufficient_evidence" and result.abstained is True
    assert result.retrieved_evidence == () and result.supplied_evidence == ()
    assert result.generation_ns is None and result.preparation_ns is not None
    generate.assert_not_called()


def test_provider_and_retrieval_errors_propagate_without_partial_results(corpus):
    session, user, _, evidence = corpus
    strategy = strategy_with(evidence)
    strategy.retrieve.side_effect = EmbeddingServiceError("synthetic", "Synthetic failure", retriable=True)
    with pytest.raises(EmbeddingServiceError):
        BenchmarkExecutor(strategy).execute(session, request=request(user))
    with pytest.raises(LLMProviderError):
        BenchmarkExecutor(strategy_with(evidence), generate=Mock(side_effect=LLMProviderError("synthetic"))).execute(
            session, request=request(user, mode="retrieval_and_generation"),
        )


def test_consecutive_queries_are_independent_and_stateless(corpus):
    session, user, _, evidence = corpus
    strategy = strategy_with(evidence)
    executor = BenchmarkExecutor(strategy)
    first = executor.execute(session, request=request(user, query="first"))
    second = executor.execute(session, request=request(user, query="second"))
    assert first.query == "first" and second.query == "second"
    assert [call.kwargs["request"].query for call in strategy.retrieve.call_args_list] == ["first", "second"]
    assert session.scalar(select(func.count()).select_from(Conversation)) == 0
    assert session.scalar(select(func.count()).select_from(Message)) == 0


def test_stale_strategy_result_is_rejected_before_release(corpus):
    session, user, document, evidence = corpus
    document.visibility = "PRIVATE"
    session.commit()
    with pytest.raises(BenchmarkAuthorizationError):
        BenchmarkExecutor(strategy_with(evidence)).execute(session, request=request(user))


def test_pending_caller_writes_are_not_autoflushed(corpus):
    session, user, document, evidence = corpus
    document.title = "Pending caller edit"
    strategy = strategy_with(evidence)
    with pytest.raises(ValueError, match="pending writes"):
        BenchmarkExecutor(strategy).execute(session, request=request(user))
    strategy.retrieve.assert_not_called()


@pytest.mark.parametrize("change", ["deleted", "private", "inactive", "user_disabled"])
def test_source_or_account_change_during_generation_fails_closed(corpus, change):
    session, user, document, evidence = corpus

    def change_access(*_):
        if change == "deleted":
            session.execute(update(Document).where(Document.id == document.id).values(deleted_at=func.current_timestamp()))
        elif change == "private":
            session.execute(update(Document).where(Document.id == document.id).values(visibility="PRIVATE"))
        elif change == "inactive":
            session.execute(update(Document).where(Document.id == document.id).values(active_version_id=None))
        else:
            session.execute(update(User).where(User.id == user.id).values(is_active=False))
        return GroundedGeneration(answer="Must not escape", citation_ids=[evidence.evidence_id])

    with pytest.raises(BenchmarkAuthorizationError):
        BenchmarkExecutor(strategy_with(evidence), generate=change_access).execute(
            session, request=request(user, mode="retrieval_and_generation"),
        )
