import uuid
from unittest.mock import Mock, patch

import pytest

from app.models import Role, User
from app.services.document_retrieval import RetrievalResult, RetrievalSource
from app.services.retrieval_contracts import RetrievalRequest, RetrievalStrategy
from app.services.vector_retrieval_strategy import VECTOR_STRATEGY_ID, VectorRetrievalStrategy


def _source(chunk_id):
    return RetrievalSource(
        document_id=uuid.uuid4(), document_title="Synthetic", original_filename="x.txt",
        document_version_id=uuid.uuid4(), version_number=2, chunk_id=chunk_id,
        chunk_ordinal=3, page_number=4, paragraph_number=5, heading="Policy",
        structural_metadata={"section": "a"},
    )


def test_delegation_order_provenance_and_score():
    user = User(id=uuid.uuid4(), role=Role(name="employee"))
    session = Mock()
    provider = Mock()
    ids = (uuid.UUID(int=2), uuid.UUID(int=1))
    old = [RetrievalResult("first", 0.2, _source(ids[0])), RetrievalResult("second", 0.2, _source(ids[1]))]
    with patch("app.services.vector_retrieval_strategy.DocumentRetrievalService") as service_class:
        service_class.return_value.retrieve.return_value = old
        strategy = VectorRetrievalStrategy(provider, embedding_model="synthetic")
        def use_strategy(value: RetrievalStrategy) -> RetrievalStrategy:
            return value

        assert use_strategy(strategy) is strategy
        request = RetrievalRequest(query="  unchanged query  ", user=user, top_k=2)
        first = strategy.retrieve(session, request=request)
        second = strategy.retrieve(session, request=request)
        service_class.assert_any_call(provider, top_k=2, embedding_model="synthetic")
        assert service_class.return_value.retrieve.call_count == 2
        service_class.return_value.retrieve.assert_called_with(session, query=request.query, user=user)

    assert first == second
    assert first.strategy_id == VECTOR_STRATEGY_ID == "exact_pgvector_cosine"
    assert first.metadata is None
    assert [item.evidence_id for item in first.evidence] == [str(value) for value in ids]
    assert [item.rank for item in first.evidence] == [1, 2]
    assert [item.text for item in first.evidence] == ["first", "second"]
    for evidence, original in zip(first.evidence, old):
        assert evidence.passages[0].source is original.source
        assert evidence.passages[0].text == original.text
        assert evidence.score.value == original.cosine_distance
        assert evidence.score.score_type == "cosine_distance"
        assert evidence.score.direction == "lower_is_better"


def test_empty_results_and_error_propagation():
    user = User(id=uuid.uuid4(), role=Role(name="employee"))
    request = RetrievalRequest(query="unknown", user=user, top_k=1)
    with patch("app.services.vector_retrieval_strategy.DocumentRetrievalService") as service_class:
        strategy = VectorRetrievalStrategy(Mock())
        service_class.return_value.retrieve.return_value = []
        assert strategy.retrieve(Mock(), request=request).evidence == ()
        error = RuntimeError("retrieval failed")
        service_class.return_value.retrieve.side_effect = error
        with pytest.raises(RuntimeError) as raised:
            strategy.retrieve(Mock(), request=request)
        assert raised.value is error


@pytest.mark.parametrize("top_k", [1, 5, 100])
def test_requested_top_k_is_passed_to_existing_service(top_k):
    user = User(id=uuid.uuid4(), role=Role(name="employee"))
    with patch("app.services.vector_retrieval_strategy.DocumentRetrievalService") as service_class:
        service_class.return_value.retrieve.return_value = []
        VectorRetrievalStrategy(Mock()).retrieve(Mock(), request=RetrievalRequest(query="q", user=user, top_k=top_k))
        assert service_class.call_args.kwargs["top_k"] == top_k
