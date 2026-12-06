"""Security checks use independent PostgreSQL connections and bounded lock waits."""
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import OperationalError

from app.models import Document, DocumentChunk, DocumentVersion, Role, User
from app.services.benchmark_executor import BenchmarkExecutionRequest, BenchmarkExecutor
from app.services.benchmark_runner import serialize_result
from app.services.embedding_service import EmbeddingServiceError
from app.services.hybrid_retrieval_strategy import HybridRetrievalStrategy, OrHybridRetrievalStrategy
from app.services.retrieval_contracts import RetrievalRequest
from app.services.retrieval_revalidation import RetrievalAuthorizationError, current_retrieval_user
from test_hybrid_retrieval_strategy_postgres import hybrid
from test_vector_retrieval_strategy_postgres import corpus, QUERY_VECTOR, MODEL


def seed(corpus):
    fixture, session = corpus
    user = fixture._new_user(session, "Employee")
    doc, version, _ = fixture._add_document(
        session, owner=user, title="Candidate", visibility="COMPANY",
        text_content="rare", embedding=[0.0, 1.0] + [0.0] * 766, chunk_id=UUID(int=1))
    # UUID 2 ranks first in both branches; UUID 1 remains in diagnostics.
    other, _, _ = fixture._add_document(
        session, owner=user, title="Winner", visibility="COMPANY",
        text_content="rare rare rare", embedding=QUERY_VECTOR, chunk_id=UUID(int=2))
    session.commit()
    fixture.connection.commit()
    return fixture, session, user, doc, version, other


def writer(fixture):
    conn = fixture.engine.connect().execution_options(schema_translate_map={None: fixture.schema})
    conn.execute(text("SET LOCAL lock_timeout = '200ms'"))
    conn.execute(text("SET LOCAL statement_timeout = '3s'"))
    return conn


@pytest.mark.parametrize("when", ["between", "after"])
@pytest.mark.parametrize("change", ["visibility", "deletion", "version", "extraction", "embedding", "model", "dimensions"])
@pytest.mark.parametrize('strategy_class', [HybridRetrievalStrategy, OrHybridRetrievalStrategy])
def test_committed_change_rejected_even_for_diagnostics(corpus, when, change, strategy_class):
    fixture, session, user, doc, version, _ = seed(corpus)
    strategy, _ = hybrid(strategy_class)
    request = RetrievalRequest(user=user, query="rare", top_k=1)
    baseline = strategy.retrieve(session, request=request)
    assert [item.evidence_id for item in baseline.evidence] == [str(UUID(int=2))]
    assert baseline.evidence[0].score.value == pytest.approx(2 / 61)
    for component in baseline.metadata["components"].values():
        assert component["ranking"] == [str(UUID(int=2)), str(UUID(int=1))]
    assert 2 / 62 < baseline.evidence[0].score.value
    # End the baseline's document locks before the independent writer commits.
    session.rollback()
    fixture.connection.rollback()
    retrieve = strategy.lexical.retrieve

    def mutate():
        with writer(fixture) as conn:
            if change == "visibility":
                statement = update(Document).where(Document.id == doc.id).values(visibility="PRIVATE")
            elif change == "deletion":
                statement = update(Document).where(Document.id == doc.id).values(deleted_at=datetime.now(UTC))
            elif change == "version":
                new_id = uuid4()
                conn.execute(DocumentVersion.__table__.insert().values(
                    id=new_id, document_id=doc.id, version_number=2, content_hash="b"*64,
                    storage_key=str(new_id), file_size=1, extraction_status="complete",
                    embedding_status="complete", embedding_model=MODEL, embedding_dimensions=768))
                statement = update(Document).where(Document.id == doc.id).values(active_version_id=new_id)
            else:
                values = {"extraction": {"extraction_status": "running"},
                          "embedding": {"embedding_status": "pending"},
                          "model": {"embedding_model": "other"},
                          "dimensions": {"embedding_dimensions": None}}[change]
                statement = update(DocumentVersion).where(DocumentVersion.id == version.id).values(**values)
            conn.execute(statement)
            conn.commit()

    def interleave(db, *, request):
        if when == "between":
            mutate()
        result = retrieve(db, request=request)
        if when == "after":
            # Candidate 1 is below final top_k after fusion, but still must be checked.
            mutate()
        return result
    strategy.lexical.retrieve = interleave
    with pytest.raises(RetrievalAuthorizationError):
        strategy.retrieve(session, request=RetrievalRequest(user=user, query="rare", top_k=1))


@pytest.mark.parametrize("operation", ["retrieval", "deactivation", "role", "password"])
@pytest.mark.parametrize("provider_fails", [False, True])
def test_user_lock_during_embedding_and_release(corpus, operation, provider_fails):
    fixture, session, user, doc, _, _ = seed(corpus)
    role = Role(name="hr")
    session.add(role)
    session.commit()
    fixture.connection.commit()
    strategy, provider = hybrid()
    user_id, role_id = user.id, role.id

    def attempted_update(conn):
        if operation == "retrieval":
            return conn.execute(select(User.id).where(User.id == user_id).with_for_update())
        values = {"deactivation": {"is_active": False}, "role": {"role_id": role_id},
                  "password": {"password_hash": "changed"}}
        return conn.execute(update(User).where(User.id == user_id).values(**values[operation]))

    def embedding(*args, **kwargs):
        # Executed after the first FOR UPDATE and before the candidate SELECT.
        with writer(fixture) as conn:
            with pytest.raises(OperationalError) as error:
                attempted_update(conn)
            assert error.value.orig.sqlstate == "55P03"
            conn.rollback()
        if provider_fails:
            raise EmbeddingServiceError("timeout", "Synthetic timeout", retriable=True)
        return [QUERY_VECTOR]

    provider.embed_texts.side_effect = embedding
    request = RetrievalRequest(user=user, query="rare")
    if provider_fails:
        with pytest.raises(EmbeddingServiceError):
            strategy.retrieve(session, request=request)
    else:
        strategy.retrieve(session, request=request)
    # The caller's transaction, including its lock, survives the return/exception.
    with writer(fixture) as conn:
        with pytest.raises(OperationalError):
            attempted_update(conn)
        conn.rollback()
    session.close()
    fixture.connection.rollback()  # Fixture owns the outer connection transaction.
    with writer(fixture) as conn:
        attempted_update(conn)
        conn.rollback()


@pytest.mark.parametrize("change", ["role", "deactivation"])
def test_committed_user_change_before_refresh(corpus, change):
    fixture, session, user, _, _, _ = seed(corpus)
    user_id = user.id
    unknown = Role(name="unknown")
    session.add(unknown)
    session.commit()
    fixture.connection.commit()
    with writer(fixture) as conn:
        values = {"role_id": unknown.id} if change == "role" else {"is_active": False}
        conn.execute(update(User).where(User.id == user_id).values(**values))
        conn.commit()
    strategy, _ = hybrid()
    if change == "deactivation":
        with pytest.raises(RetrievalAuthorizationError):
            strategy.retrieve(session, request=RetrievalRequest(user=user, query="rare"))
    else:
        result = strategy.retrieve(session, request=RetrievalRequest(user=user, query="rare"))
        assert result.evidence == ()


def test_ownership_and_legacy_grants_do_not_authorize(corpus):
    fixture, session = corpus
    employee = fixture._new_user(session, "Employee")
    hr = fixture._new_user(session, "HR", role_name="hr")
    fixture._add_document(session, owner=employee, title="Private", visibility="PRIVATE",
                          text_content="rare "*40, embedding=QUERY_VECTOR, read_users=(employee, hr))
    session.commit()
    strategy, _ = hybrid()
    for user in (employee, hr):
        result = strategy.retrieve(session, request=RetrievalRequest(user=user, query="rare", top_k=1))
        assert result.evidence == ()
        assert all(c["ranking"] == [] for c in result.metadata["components"].values())

def test_role_definition_change_before_final_refresh_fails_closed(corpus):
    fixture, session, user, _, _, _ = seed(corpus)
    strategy, _ = hybrid()
    retrieve = strategy.lexical.retrieve
    role_id = user.role_id
    def revoke(db, *, request):
        result = retrieve(db, request=request)
        with writer(fixture) as conn:
            conn.execute(update(Role).where(Role.id == role_id).values(name="unknown"))
            conn.commit()
        return result
    strategy.lexical.retrieve = revoke
    with pytest.raises(RetrievalAuthorizationError):
        strategy.retrieve(session, request=RetrievalRequest(user=user, query="rare"))


def test_postvalidation_document_lock_and_unlocked_version_window(corpus):
    fixture, session, user, doc, version, _ = seed(corpus)
    strategy, _ = hybrid()
    result = strategy.retrieve(session, request=RetrievalRequest(user=user, query="rare"))
    assert result.evidence
    with writer(fixture) as conn:
        with pytest.raises(OperationalError) as error:
            conn.execute(update(Document).where(Document.id == doc.id).values(visibility="PRIVATE"))
        assert error.value.orig.sqlstate == "55P03"
        conn.rollback()
    # Version readiness must remain stable through caller consumption.
    with writer(fixture) as conn:
        with pytest.raises(OperationalError) as error:
            conn.execute(update(DocumentVersion).where(DocumentVersion.id == version.id)
                         .values(embedding_status="pending"))
        assert error.value.orig.sqlstate == "55P03"
        conn.rollback()


def test_executor_serialization_keeps_source_rows_locked(corpus):
    fixture, session, user, _, version, _ = seed(corpus)
    strategy, _ = hybrid()
    result = BenchmarkExecutor(strategy).execute(
        session, request=BenchmarkExecutionRequest(user=user, query="rare", top_k=1),
    )
    mappings = {
        str(item.passages[0].source.chunk_id): {
            "runtime_document_id": str(item.passages[0].source.document_id),
            "runtime_version_id": str(item.passages[0].source.document_version_id),
        }
        for item in result.retrieved_evidence
    }
    serialized = serialize_result(result, mappings)
    assert [item["evidence_id"] for item in serialized["retrieved_evidence"]] == [str(UUID(int=2))]
    assert "metadata" not in serialized and "components" not in serialized
    with writer(fixture) as conn:
        with pytest.raises(OperationalError) as error:
            conn.execute(update(DocumentChunk).where(DocumentChunk.document_version_id == version.id)
                         .values(text="rewritten source text"))
        assert error.value.orig.sqlstate == "55P03"
        conn.rollback()


def test_role_definition_cannot_change_before_serialization(corpus):
    fixture, session, user, _, _, _ = seed(corpus)
    strategy, _ = hybrid()
    result = BenchmarkExecutor(strategy).execute(
        session, request=BenchmarkExecutionRequest(user=user, query="rare"),
    )
    assert result.retrieved_evidence
    with writer(fixture) as conn:
        with pytest.raises(OperationalError) as error:
            conn.execute(update(Role).where(Role.id == user.role_id).values(name="unknown"))
        assert error.value.orig.sqlstate == "55P03"
        conn.rollback()
