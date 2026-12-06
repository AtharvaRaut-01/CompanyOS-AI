from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID

import pytest
from sqlalchemy import update

from app.models import Document
from app.services.hybrid_retrieval_strategy import HybridConfig, HybridRetrievalStrategy, OrHybridRetrievalStrategy
from app.services.retrieval_contracts import RetrievalRequest
from app.services.retrieval_revalidation import RetrievalAuthorizationError
from test_vector_retrieval_strategy_postgres import corpus, QUERY_VECTOR, MODEL


def hybrid(strategy_class=HybridRetrievalStrategy, **kw):
    provider = Mock(spec=["embed_texts"])
    provider.embed_texts.return_value = [QUERY_VECTOR]
    return strategy_class(provider, embedding_model=MODEL, config=HybridConfig(**kw)), provider


@pytest.mark.parametrize('strategy_class', [HybridRetrievalStrategy, OrHybridRetrievalStrategy])
def test_real_role_lifecycle_and_fused_order(corpus, strategy_class):
    fixture, session = corpus
    users = [fixture._new_user(session, role, role_name=role) for role in ("employee", "hr", "admin")]
    for n, visibility in enumerate(("COMPANY", "COMPANY", "HR_ONLY", "PRIVATE") + ("COMPANY",)*6, 1):
        doc, version, chunk = fixture._add_document(
            session, owner=users[-1], title=str(n), visibility=visibility,
            text_content="rare " * n if n != 1 else "other",
            embedding=QUERY_VECTOR, chunk_id=UUID(int=n))
        chunk.heading = f"Heading {n}"
        if n == 5:
            doc.deleted_at = datetime.now(UTC)
        elif n == 6:
            doc.active_version = None
        elif n == 7:
            version.extraction_status = "running"
        elif n == 8:
            version.embedding_status = "pending"
        elif n == 9:
            version.embedding_model = "other"
        elif n == 10:
            chunk.embedding = None
    session.commit()
    strategy, provider = hybrid(strategy_class, vector_depth=1, lexical_depth=1)
    query = 'rare absentwordzz' if strategy_class is OrHybridRetrievalStrategy else 'rare'
    for user, strongest in zip(users, (2, 3, 4)):
        result = strategy.retrieve(session, request=RetrievalRequest(user=user, query=query, top_k=1))
        components = result.metadata["components"]
        assert components[strategy.vector.strategy_id]["ranking"] == [str(UUID(int=1))]
        assert components[strategy.lexical.strategy_id]["ranking"] == [str(UUID(int=strongest))]
        assert result.evidence[0].evidence_id == str(UUID(int=1))
        assert result.evidence[0].passages[0].source.heading == "Heading 1"
        result = strategy.retrieve(session, request=RetrievalRequest(user=user, query=query, top_k=10))
        assert {UUID(e.evidence_id).int for e in result.evidence} == set(range(1, strongest+1))
        assert result.evidence[0].evidence_id != str(UUID(int=1))
    assert provider.embed_texts.call_count == 6


@pytest.mark.parametrize('strategy_class', [HybridRetrievalStrategy, OrHybridRetrievalStrategy])
def test_reclassification_committed_between_branches_fails_closed(corpus, strategy_class):
    fixture, session = corpus
    user = fixture._new_user(session, "employee")
    doc, _, _ = fixture._add_document(session, owner=user, title="Original", visibility="COMPANY",
                                       text_content="rare", embedding=QUERY_VECTOR)
    session.commit()
    fixture.connection.commit()  # Publish the fixture schema and rows to the second connection.
    strategy, _ = hybrid(strategy_class)
    retrieve = strategy.lexical.retrieve
    def reclassify(db, *, request):
        with fixture.engine.begin() as writer:
            writer.execution_options(schema_translate_map={None: fixture.schema}).execute(
                update(Document).where(Document.id == doc.id).values(visibility="PRIVATE"))
        return retrieve(db, request=request)
    strategy.lexical.retrieve = reclassify
    with pytest.raises(RetrievalAuthorizationError):
        strategy.retrieve(session, request=RetrievalRequest(user=user, query="rare"))
