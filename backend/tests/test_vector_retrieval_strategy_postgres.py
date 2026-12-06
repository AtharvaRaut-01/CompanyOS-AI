"""Parity against the production SQL retriever in an isolated PostgreSQL schema."""

from datetime import UTC, datetime
from math import sqrt
import uuid
from unittest.mock import patch

import pytest
from sqlalchemy.orm import Session

from app.models import Conversation, DocumentVersion, Message
from app.services.benchmark_executor import (
    BenchmarkAuthorizationError, BenchmarkExecutionRequest, BenchmarkExecutor,
)
from app.services.document_retrieval import DocumentRetrievalService
from app.services.embedding_service import EMBEDDING_DIMENSIONS
from app.services.llm_service import GroundedGeneration
from app.services.retrieval_contracts import RetrievalRequest
from app.services.vector_retrieval_strategy import VectorRetrievalStrategy
import test_document_retrieval_postgres as pg_fixture


MODEL = "gemini-embedding-2"
QUERY_VECTOR = [1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1)


class FixedEmbeddings:
    def embed_texts(self, texts, *, document_title):
        assert texts == ["synthetic query"] and document_title == ""
        return [QUERY_VECTOR]


@pytest.fixture
def corpus():
    if pg_fixture.POSTGRES_TEST_URL is None:
        pytest.skip("Set DOCUMENT_RETRIEVAL_TEST_DATABASE_URL for PostgreSQL parity tests")
    fixture = pg_fixture.PostgreSQLDocumentRetrievalTests(methodName="test_pgvector_orders_by_exact_cosine_distance_and_applies_top_k")
    fixture.setUp()
    try:
        session = Session(fixture.connection, expire_on_commit=False)
        fixture._test_session = session
        yield fixture, session
    finally:
        fixture.tearDown()


def compare(session, user, top_k):
    provider = FixedEmbeddings()
    original = DocumentRetrievalService(provider, top_k=top_k, embedding_model=MODEL).retrieve(
        session, query="synthetic query", user=user,
    )
    adapted = VectorRetrievalStrategy(provider, embedding_model=MODEL).retrieve(
        session, request=RetrievalRequest(query="synthetic query", user=user, top_k=top_k),
    )
    assert len(adapted.evidence) == len(original) <= top_k
    assert [e.evidence_id for e in adapted.evidence] == [str(r.source.chunk_id) for r in original]
    for rank, (evidence, result) in enumerate(zip(adapted.evidence, original), 1):
        assert evidence.rank == rank
        assert evidence.text == result.text
        assert evidence.passages[0].source == result.source
        assert evidence.passages[0].text == result.text
        assert evidence.score.value == pytest.approx(result.cosine_distance, abs=1e-9)
    return original, adapted


def test_empty_eligible_corpus_parity(corpus):
    fixture, session = corpus
    employee = fixture._new_user(session, "Employee")
    admin = fixture._new_user(session, "Admin", role_name="admin")
    fixture._add_document(session, owner=admin, title="Private", visibility="PRIVATE",
                          text_content="private", embedding=QUERY_VECTOR)
    session.commit()
    original, adapted = compare(session, employee, 5)
    assert original == [] and adapted.evidence == ()


def test_role_version_deletion_and_top_k_parity(corpus):
    fixture, session = corpus
    employee = fixture._new_user(session, "Employee")
    hr = fixture._new_user(session, "HR", role_name="hr")
    admin = fixture._new_user(session, "Admin", role_name="admin")
    fixtures = (
        ("Company", "COMPANY", employee, [0.8, 0.6]),
        ("HR", "HR_ONLY", hr, [0.9, sqrt(1 - 0.9**2)]),
        ("Private", "PRIVATE", admin, [1.0, 0.0]),
    )
    documents = {}
    for title, visibility, owner, prefix in fixtures:
        document, _, chunk = fixture._add_document(
            session, owner=owner, title=title, visibility=visibility,
            text_content=title, embedding=prefix + [0.0] * (EMBEDDING_DIMENSIONS - 2),
        )
        documents[title] = chunk.id
    deleted, _, _ = fixture._add_document(session, owner=employee, title="Deleted",
        visibility="COMPANY", text_content="deleted", embedding=QUERY_VECTOR)
    deleted.deleted_at = datetime.now(UTC)
    inactive, _, _ = fixture._add_document(session, owner=employee, title="Inactive",
        visibility="COMPANY", text_content="inactive", embedding=QUERY_VECTOR)
    inactive.active_version = DocumentVersion(
        id=uuid.uuid4(), document=inactive, version_number=2,
        content_hash="1" * 64, storage_key="synthetic/inactive-v2.txt", file_size=1,
        extraction_status="complete", embedding_status="complete",
        embedding_model=MODEL, embedding_dimensions=EMBEDDING_DIMENSIONS,
    )
    session.commit()
    expected = {
        "employee": [documents["Company"]],
        "hr": [documents["HR"], documents["Company"]],
        "admin": [documents["Private"], documents["HR"], documents["Company"]],
    }
    for role, user in (("employee", employee), ("hr", hr), ("admin", admin)):
        for top_k in (1, 2, 5, 100):
            original, adapted = compare(session, user, top_k)
            expected_ids = expected[role][:top_k]
            assert [r.source.chunk_id for r in original] == expected_ids
            assert [e.passages[0].source.chunk_id for e in adapted.evidence] == expected_ids
            again = VectorRetrievalStrategy(FixedEmbeddings(), embedding_model=MODEL).retrieve(
                session, request=RetrievalRequest(query="synthetic query", user=user, top_k=top_k),
            )
            assert [e.evidence_id for e in again.evidence] == [e.evidence_id for e in adapted.evidence]


def test_equal_distance_uuid_tie_breaking_parity(corpus):
    fixture, session = corpus
    employee = fixture._new_user(session, "Employee")
    equal_vector = [0.0, 1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 2)
    for chunk_id in (uuid.UUID(int=2), uuid.UUID(int=1)):
        fixture._add_document(session, owner=employee, title=str(chunk_id),
            visibility="COMPANY", text_content="equal distance", embedding=equal_vector,
            chunk_id=chunk_id)
    session.commit()
    original, adapted = compare(session, employee, 2)
    assert [r.source.chunk_id for r in original] == [uuid.UUID(int=1), uuid.UUID(int=2)]
    assert [e.evidence_id for e in adapted.evidence] == [str(uuid.UUID(int=1)), str(uuid.UUID(int=2))]


def test_benchmark_executor_retrieval_only_respects_all_roles_and_nearest_exclusion(corpus):
    fixture, session = corpus
    employee = fixture._new_user(session, "Employee")
    hr = fixture._new_user(session, "HR", role_name="hr")
    admin = fixture._new_user(session, "Admin", role_name="admin")
    expected = {}
    for title, owner, visibility, similarity in (
        ("Company", employee, "COMPANY", 0.8),
        ("HR", hr, "HR_ONLY", 0.9),
        ("Private", admin, "PRIVATE", 1.0),
    ):
        _, _, chunk = fixture._add_document(
            session, owner=owner, title=title, visibility=visibility,
            text_content=f"synthetic {title}",
            embedding=[similarity, sqrt(1 - similarity**2)] + [0.0] * (EMBEDDING_DIMENSIONS - 2),
        )
        expected[title] = str(chunk.id)
    session.commit()
    executor = BenchmarkExecutor(
        VectorRetrievalStrategy(FixedEmbeddings(), embedding_model=MODEL),
        generate=lambda *_: pytest.fail("retrieval-only must not generate"),
    )
    for user, titles in (
        (employee, ("Company",)),
        (hr, ("HR", "Company")),
        (admin, ("Private", "HR", "Company")),
    ):
        result = executor.execute(session, request=BenchmarkExecutionRequest(
            query="synthetic query", user=user, top_k=5,
        ))
        assert [item.evidence_id for item in result.retrieved_evidence] == [expected[title] for title in titles]
        assert result.supplied_evidence == () and result.answer is None
        assert result.generation_ns is None
    assert session.query(Conversation).count() == 0
    assert session.query(Message).count() == 0


def test_benchmark_executor_generation_and_lifecycle_revalidation(corpus):
    fixture, session = corpus
    employee = fixture._new_user(session, "Employee")
    admin = fixture._new_user(session, "Admin", role_name="admin")
    active, _, active_chunk = fixture._add_document(
        session, owner=employee, title="Active", visibility="COMPANY",
        text_content="synthetic active", embedding=QUERY_VECTOR,
    )
    private, _, _ = fixture._add_document(
        session, owner=admin, title="Private", visibility="PRIVATE",
        text_content="synthetic private", embedding=QUERY_VECTOR,
    )
    deleted, _, _ = fixture._add_document(
        session, owner=employee, title="Deleted", visibility="COMPANY",
        text_content="synthetic deleted", embedding=QUERY_VECTOR,
    )
    deleted.deleted_at = datetime.now(UTC)
    inactive, _, _ = fixture._add_document(
        session, owner=employee, title="Inactive", visibility="COMPANY",
        text_content="synthetic inactive", embedding=QUERY_VECTOR,
    )
    inactive.active_version = DocumentVersion(
        id=uuid.uuid4(), document=inactive, version_number=2,
        content_hash="2" * 64, storage_key="synthetic/inactive-v2.txt", file_size=1,
        extraction_status="complete", embedding_status="complete",
        embedding_model=MODEL, embedding_dimensions=EMBEDDING_DIMENSIONS,
    )
    session.commit()
    seen = []

    def generate(_query, evidence):
        seen.extend(evidence)
        return GroundedGeneration(answer="synthetic answer", citation_ids=[evidence[0].source_id])

    executor = BenchmarkExecutor(VectorRetrievalStrategy(FixedEmbeddings(), embedding_model=MODEL), generate=generate)
    result = executor.execute(session, request=BenchmarkExecutionRequest(
        query="synthetic query", user=employee, mode="retrieval_and_generation",
    ))
    assert [item.evidence_id for item in result.retrieved_evidence] == [str(active_chunk.id)]
    assert [item.source_id for item in seen] == [str(active_chunk.id)]
    assert result.status == "grounded" and result.citations[0].chunk_id == active_chunk.id
    assert session.query(Conversation).count() == 0 and session.query(Message).count() == 0

    def revoke(_query, evidence):
        active.visibility = "PRIVATE"
        session.flush()
        return GroundedGeneration(answer="must not escape", citation_ids=[evidence[0].source_id])

    with pytest.raises(BenchmarkAuthorizationError):
        BenchmarkExecutor(VectorRetrievalStrategy(FixedEmbeddings(), embedding_model=MODEL), generate=revoke).execute(
            session, request=BenchmarkExecutionRequest(
                query="synthetic query", user=employee, mode="retrieval_and_generation",
            ),
        )
    assert private.visibility == "PRIVATE"
    assert session.query(Conversation).count() == 0 and session.query(Message).count() == 0

    active.visibility = "COMPANY"
    session.flush()
    strategy = VectorRetrievalStrategy(FixedEmbeddings(), embedding_model=MODEL)
    retrieve = strategy.retrieve

    def invalidate_after_retrieval(db_session, *, request):
        result = retrieve(db_session, request=request)
        active.deleted_at = datetime.now(UTC)
        db_session.flush()
        return result

    with patch.object(strategy, "retrieve", side_effect=invalidate_after_retrieval):
        with pytest.raises(BenchmarkAuthorizationError):
            BenchmarkExecutor(strategy).execute(session, request=BenchmarkExecutionRequest(
                query="synthetic query", user=employee,
            ))
